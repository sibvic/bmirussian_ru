import json
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from pathlib import Path

PROJECT_SUFFIX = ".bmidub"


@dataclass
class Segment:
    id: str
    start: float
    end: float
    ja: str = ""
    ja_srt: str = ""
    ja_asr: str = ""
    source: str = "srt"
    asr_logprob: float | None = None
    asr_no_speech: float | None = None
    similarity: float | None = None
    speaker: str = ""
    flags: list[str] = field(default_factory=list)
    ru: str = ""
    direction: str = ""
    comment: str = ""
    skip: bool = False

    @property
    def duration(self) -> float:
        return max(0.0, self.end - self.start)

    def add_flag(self, flag: str) -> None:
        if flag not in self.flags:
            self.flags.append(flag)


class Project:
    def __init__(self, root: Path):
        self.root = Path(root)

    @classmethod
    def for_video(cls, video: Path, root: Path | None = None) -> "Project":
        video = Path(video)
        return cls(root or video.with_name(video.stem + PROJECT_SUFFIX))

    audio = property(lambda self: self.root / "audio.wav")
    vocals = property(lambda self: self.root / "vocals.wav")
    background = property(lambda self: self.root / "background.wav")
    segments_path = property(lambda self: self.root / "segments.json")
    state_path = property(lambda self: self.root / "project.json")
    table_path = property(lambda self: self.root / "script.xlsx")
    speakers_dir = property(lambda self: self.root / "speakers")
    config_path = property(lambda self: self.root / "bmidub.toml")

    def load_state(self) -> dict:
        if self.state_path.is_file():
            return json.loads(self.state_path.read_text(encoding="utf-8"))
        return {"stages": {}}

    def save_state(self, state: dict) -> None:
        self.root.mkdir(parents=True, exist_ok=True)
        self.state_path.write_text(json.dumps(state, ensure_ascii=False, indent=2), encoding="utf-8")

    def belongs_to_other(self, video: Path) -> bool:
        """True if the project was made for a different video (a moved copy of the same file still matches)."""
        state = self.load_state()
        if not state.get("video"):
            return False
        video = Path(video).resolve()
        if Path(state["video"]).name != video.name:
            return True
        return video.is_file() and state.get("video_size", video.stat().st_size) != video.stat().st_size

    def init(self, video: Path, srt: Path | None) -> dict:
        state = self.load_state()
        if self.belongs_to_other(video):
            state = {"stages": {}, "table_mtime": state.get("table_mtime", 0)}
        state["video"] = str(Path(video).resolve())
        if Path(video).is_file():
            state["video_size"] = Path(video).stat().st_size
        if srt:
            state["srt"] = str(Path(srt).resolve())
        self.save_state(state)
        return state

    def is_done(self, stage: str) -> bool:
        return stage in self.load_state().get("stages", {})

    def mark_done(self, stage: str) -> None:
        state = self.load_state()
        state.setdefault("stages", {})[stage] = datetime.now(timezone.utc).isoformat(timespec="seconds")
        self.save_state(state)

    def load_segments(self) -> list[Segment]:
        if not self.segments_path.is_file():
            return []
        data = json.loads(self.segments_path.read_text(encoding="utf-8"))
        return [Segment(**item) for item in data]

    def save_segments(self, segments: list[Segment]) -> None:
        self.root.mkdir(parents=True, exist_ok=True)
        data = [asdict(s) for s in sorted(segments, key=lambda s: s.start)]
        self.segments_path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")


def find_srt(video: Path) -> Path | None:
    video = Path(video)
    for name in (f"{video.stem}.ja.srt", f"{video.stem}.jp.srt", f"{video.stem}.srt"):
        candidate = video.with_name(name)
        if candidate.is_file():
            return candidate
    return None
