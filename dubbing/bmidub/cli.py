import argparse
import glob
import shutil
import sys
from datetime import datetime
from pathlib import Path

from . import __version__
from .config import load_config
from .project import Project, find_srt
from .srt import Cue, read_srt, write_srt

STAGES = ["extract", "separate", "segments", "diarize", "translate", "table"]


def log(msg: str) -> None:
    print(msg, flush=True)


def _progress(label: str):
    def report(done: int, total: int) -> None:
        if done == total or done % 10 == 0:
            log(f"  {label}: {done}/{total}")
    return report


def config_for(project: Project, explicit: Path | None) -> dict:
    return load_config(Path.cwd() / "bmidub.toml", project.config_path, explicit)


def sync_table(project: Project, cfg: dict) -> None:
    """Pull human edits from script.xlsx if it changed since the last export."""
    from .table import read_table

    state = project.load_state()
    if not project.table_path.is_file():
        return
    mtime = project.table_path.stat().st_mtime
    if mtime <= state.get("table_mtime", 0) + 1:
        return
    log(f"Importing edits from {project.table_path.name}")
    project.save_segments(read_table(project.table_path, project.load_segments()))
    state = project.load_state()
    state["table_mtime"] = project.table_path.stat().st_mtime
    project.save_state(state)
    export_srt(project)


def export_table(project: Project, cfg: dict) -> None:
    from .table import write_table

    path = project.table_path
    if path.is_file():
        backup = path.with_name(f"script.{datetime.now():%Y%m%d-%H%M%S}.xlsx")
        shutil.copy2(path, backup)
    write_table(path, project.load_segments(), cfg["translate"]["letters_per_second"], cfg["translate"]["tolerance"])
    state = project.load_state()
    state["table_mtime"] = path.stat().st_mtime
    project.save_state(state)
    export_srt(project)
    log(f"  table: {path}")


def export_srt(project: Project) -> None:
    segments = [s for s in project.load_segments() if not s.skip]
    write_srt(project.root / "ja.refined.srt", [Cue(s.start, s.end, s.ja) for s in segments if s.ja])
    if any(s.ru for s in segments):
        write_srt(project.root / "ru.srt", [Cue(s.start, s.end, s.ru) for s in segments if s.ru])


def run_stage(stage: str, project: Project, cfg: dict, force: bool) -> None:
    state = project.load_state()
    if stage == "extract":
        from .audio import extract_audio

        extract_audio(Path(state["video"]), project.audio)
    elif stage == "separate":
        from .separate import separate

        separate(project, cfg["separate"])
    elif stage == "segments":
        from .asr import WhisperAsr, speech_regions
        from .audio import load_mono
        from .segments import build_segments

        if not state.get("srt"):
            raise RuntimeError("No SRT found: pass --srt or put <video>.srt next to the video")
        if project.segments_path.is_file() and not force:
            raise RuntimeError("segments.json exists; rebuilding drops table edits, speakers and translations. "
                               "Add --force to rebuild")
        seg_cfg = cfg["segments"]
        vocals = load_mono(project.vocals if project.vocals.is_file() else project.audio)
        segments = build_segments(
            read_srt(Path(state["srt"])), vocals, WhisperAsr(cfg["asr"]), seg_cfg,
            vad=lambda audio: speech_regions(audio, seg_cfg["vad_threshold"]),
            progress=_progress("asr"),
        )
        project.save_segments(segments)
        flagged = sum(1 for s in segments if s.flags)
        log(f"  {len(segments)} segments, {flagged} flagged")
    elif stage == "diarize":
        from .audio import load_mono
        from .diarize import SpeechBrainEmbedder, assign_speakers, export_reference_clips

        d_cfg = cfg["diarize"]
        vocals = load_mono(project.vocals if project.vocals.is_file() else project.audio)
        segments = project.load_segments()
        embedder = SpeechBrainEmbedder(d_cfg, vocals, Path.home() / ".cache" / "bmidub")
        assign_speakers(segments, embedder, d_cfg, keep_existing=not force)
        project.save_segments(segments)
        if project.speakers_dir.exists():
            shutil.rmtree(project.speakers_dir)
        export_reference_clips(segments, vocals, project.speakers_dir, d_cfg["reference_clips"])
        log(f"  speakers: {', '.join(sorted({s.speaker for s in segments}))}")
    elif stage == "translate":
        from .translate import OpenAIChat, translate_segments

        segments = project.load_segments()
        translate_segments(segments, OpenAIChat(cfg["translate"]), cfg["translate"], cfg["glossary"],
                           force=force, progress=_progress("translate"))
        project.save_segments(segments)
    elif stage == "table":
        export_table(project, cfg)
    project.mark_done(stage)


def expand_videos(patterns: list[str]) -> list[Path]:
    out = []
    for pattern in patterns:
        matches = glob.glob(pattern) if any(ch in pattern for ch in "*?[") else [pattern]
        out.extend(Path(m) for m in sorted(matches))
    return out


def cmd_run(args) -> int:
    videos = expand_videos(args.videos)
    if not videos:
        log("No videos found")
        return 1
    if args.project and len(videos) > 1:
        log("--project can only be used with a single video")
        return 1
    explicit = [s.strip() for s in args.stages.split(",")] if args.stages else None
    unknown = set(explicit or []) - set(STAGES)
    if unknown:
        log(f"Unknown stages: {', '.join(sorted(unknown))}. Known: {', '.join(STAGES)}")
        return 1

    for video in videos:
        project = Project.for_video(video, Path(args.project) if args.project else None)
        srt = Path(args.srt) if args.srt else find_srt(video)
        owner = project.load_state().get("video")
        if owner and Path(owner).name != video.name and not args.force:
            log(f"{project.root} belongs to {owner}; use another --project or add --force to reuse it")
            return 1
        project.init(video, srt)
        cfg = config_for(project, Path(args.config) if args.config else None)
        log(f"== {video.name} -> {project.root}")
        sync_table(project, cfg)
        for stage in explicit or STAGES:
            if not explicit and project.is_done(stage) and not args.force:
                log(f"[{stage}] done, skipping")
                continue
            log(f"[{stage}]")
            run_stage(stage, project, cfg, args.force)
    return 0


def _project_arg(value: str) -> Project:
    path = Path(value)
    return Project(path) if path.is_dir() and (path / "project.json").is_file() else Project.for_video(path)


def cmd_table(args) -> int:
    project = _project_arg(args.project)
    cfg = config_for(project, Path(args.config) if args.config else None)
    sync_table(project, cfg)
    export_table(project, cfg)
    return 0


def cmd_import(args) -> int:
    from .table import read_table

    project = _project_arg(args.project)
    path = Path(args.table) if args.table else project.table_path
    project.save_segments(read_table(path, project.load_segments()))
    state = project.load_state()
    state["table_mtime"] = path.stat().st_mtime
    project.save_state(state)
    export_srt(project)
    log(f"Imported {path}")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="bmidub", description="BMIRussian voiceover pipeline")
    parser.add_argument("--version", action="version", version=__version__)
    sub = parser.add_subparsers(dest="command", required=True)

    run = sub.add_parser("run", help="Run pipeline stages for one or more videos")
    run.add_argument("videos", nargs="+", help="Video files or glob patterns")
    run.add_argument("--srt", help="Existing Japanese SRT (default: <video>.ja.srt / <video>.srt)")
    run.add_argument("--project", help="Project folder (default: <video>.bmidub next to the video)")
    run.add_argument("--config", help="Extra config TOML")
    run.add_argument("--stages", help=f"Comma-separated subset of: {','.join(STAGES)}")
    run.add_argument("--force", action="store_true", help="Redo finished stages / overwrite speakers and translations")
    run.set_defaults(func=cmd_run)

    table = sub.add_parser("table", help="Re-export script.xlsx and SRT files")
    table.add_argument("project", help="Project folder or video file")
    table.add_argument("--config")
    table.set_defaults(func=cmd_table)

    imp = sub.add_parser("import", help="Import edits from script.xlsx")
    imp.add_argument("project", help="Project folder or video file")
    imp.add_argument("--table", help="Table path (default: <project>/script.xlsx)")
    imp.set_defaults(func=cmd_import)

    args = parser.parse_args(argv)
    try:
        return args.func(args)
    except (RuntimeError, FileNotFoundError) as e:
        log(f"Error: {e}")
        return 1


if __name__ == "__main__":
    sys.exit(main())
