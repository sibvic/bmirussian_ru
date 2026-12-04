import json
import os

from bmidub import cli
from bmidub.project import Project, Segment, find_srt


def test_find_srt_prefers_ja(tmp_path):
    video = tmp_path / "ep01.mp4"
    (tmp_path / "ep01.srt").write_text("x")
    assert find_srt(video) == tmp_path / "ep01.srt"
    (tmp_path / "ep01.ja.srt").write_text("x")
    assert find_srt(video) == tmp_path / "ep01.ja.srt"


def test_run_skips_done_stages_and_runs_explicit(tmp_path, monkeypatch):
    video = tmp_path / "ep01.mp4"
    video.write_bytes(b"")
    calls = []
    monkeypatch.setattr(cli, "run_stage", lambda stage, project, cfg, force: (calls.append(stage), project.mark_done(stage)))
    assert cli.main(["run", str(video)]) == 0
    assert calls == cli.STAGES
    calls.clear()
    assert cli.main(["run", str(video)]) == 0
    assert calls == []
    assert cli.main(["run", str(video), "--stages", "translate,table"]) == 0
    assert calls == ["translate", "table"]
    assert cli.main(["run", str(video), "--stages", "bogus"]) == 1
    state = json.loads((tmp_path / "ep01.bmidub" / "project.json").read_text())
    assert state["video"] == str(video.resolve())


def test_table_edits_are_picked_up_on_next_run(tmp_path, monkeypatch):
    video = tmp_path / "ep01.mp4"
    video.write_bytes(b"")
    project = Project.for_video(video)
    project.init(video, None)
    project.save_segments([Segment(id="s0001", start=0, end=2, ja="行くぞ")])
    assert cli.main(["table", str(project.root)]) == 0
    assert (project.root / "ja.refined.srt").is_file()

    from openpyxl import load_workbook
    import os
    wb = load_workbook(project.table_path)
    wb.active["K2"] = "Поехали!"
    wb.save(project.table_path)
    st = project.table_path.stat()
    os.utime(project.table_path, (st.st_atime, st.st_mtime + 10))

    monkeypatch.setattr(cli, "run_stage", lambda *a: None)
    assert cli.main(["run", str(video), "--stages", "translate"]) == 0
    assert project.load_segments()[0].ru == "Поехали!"
    assert "Поехали!" in (project.root / "ru.srt").read_text(encoding="utf-8")


def test_segments_rerun_refuses_to_drop_edits_without_force(tmp_path):
    project = Project(tmp_path / "p")
    state = project.init(tmp_path / "v.mp4", tmp_path / "v.srt")
    project.save_segments([Segment(id="m0001", start=0, end=1, ru="правка")])
    try:
        cli.run_stage("segments", project, {"segments": {}}, force=False)
    except RuntimeError as e:
        assert "--force" in str(e)
    else:
        raise AssertionError("expected RuntimeError")
    assert project.load_segments()[0].ru == "правка"


def test_init_with_another_video_resets_stages(tmp_path):
    project = Project(tmp_path / "p")
    project.init(tmp_path / "a.mp4", tmp_path / "a.srt")
    project.mark_done("extract")
    assert project.init(tmp_path / "a.mp4", None)["stages"]
    state = project.load_state()
    state["table_mtime"] = 123.0
    project.save_state(state)
    state = project.init(tmp_path / "b.mp4", None)
    assert state["stages"] == {} and "srt" not in state and state["table_mtime"] == 123.0


def test_import_with_new_rows_is_not_repeated(tmp_path, monkeypatch):
    from openpyxl import load_workbook

    video = tmp_path / "ep01.mp4"
    video.write_bytes(b"")
    project = Project.for_video(video)
    project.init(video, None)
    project.save_segments([Segment(id="s0001", start=1, end=2, ja="はい")])
    cli.export_table(project, cli.config_for(project, None))
    wb = load_workbook(project.table_path)
    wb.active.append([None, "00:00:06.000", "00:00:07.000", None, None, None, None, "よし"])
    wb.save(project.table_path)
    edited = project.table_path.stat().st_mtime - 100
    os.utime(project.table_path, (edited, edited))
    state = project.load_state()
    state["table_mtime"] = edited - 100
    project.save_state(state)
    cfg = cli.config_for(project, None)
    cli.sync_table(project, cfg)
    segs = project.load_segments()
    segs[1].ru = "Отлично"
    project.save_segments(segs)
    calls = []
    import bmidub.table
    monkeypatch.setattr(bmidub.table, "read_table", lambda *a: calls.append(a))
    cli.sync_table(project, cfg)
    assert not calls and project.load_segments()[1].ru == "Отлично"


def test_run_refuses_project_of_another_video_without_force(tmp_path, monkeypatch):
    monkeypatch.setattr(cli, "run_stage", lambda *a: None)
    a, b = tmp_path / "a.mp4", tmp_path / "b.mp4"
    a.write_bytes(b"")
    b.write_bytes(b"")
    proj = str(tmp_path / "shared")
    assert cli.main(["run", str(a), "--project", proj]) == 0
    assert cli.main(["run", str(b), "--project", proj]) == 1
    assert Project(tmp_path / "shared").load_state()["video"] == str(a.resolve())
    assert cli.main(["run", str(b), "--project", proj, "--force"]) == 0
    assert Project(tmp_path / "shared").load_state()["video"] == str(b.resolve())


def test_moved_video_keeps_its_project(tmp_path, monkeypatch):
    monkeypatch.setattr(cli, "run_stage", lambda *a: None)
    old, new = tmp_path / "old" / "ep01.mp4", tmp_path / "new" / "ep01.mp4"
    for v in (old, new):
        v.parent.mkdir()
        v.write_bytes(b"")
    proj = str(tmp_path / "ep01.bmidub")
    assert cli.main(["run", str(old), "--project", proj]) == 0
    Project(tmp_path / "ep01.bmidub").mark_done("segments")
    assert cli.main(["run", str(new), "--project", proj, "--stages", "translate"]) == 0
    state = Project(tmp_path / "ep01.bmidub").load_state()
    assert state["video"] == str(new.resolve()) and state["stages"]


def test_same_named_different_video_needs_force(tmp_path, monkeypatch):
    monkeypatch.setattr(cli, "run_stage", lambda *a: None)
    a, b = tmp_path / "x" / "ep01.mp4", tmp_path / "y" / "ep01.mp4"
    for v, data in ((a, b"aa"), (b, b"bbbb")):
        v.parent.mkdir()
        v.write_bytes(data)
    proj = str(tmp_path / "p")
    assert cli.main(["run", str(a), "--project", proj]) == 0
    assert cli.main(["run", str(b), "--project", proj]) == 1


def test_offline_or_symlinked_video_keeps_its_project(tmp_path):
    video = tmp_path / "ep01.mp4"
    video.write_bytes(b"abc")
    project = Project(tmp_path / "p")
    project.init(video, None)
    link = tmp_path / "alias.mp4"
    link.symlink_to(video)
    assert not project.belongs_to_other(link)
    video.unlink()
    assert not project.belongs_to_other(video)
