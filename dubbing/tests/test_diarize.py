import numpy as np

from bmidub.diarize import assign_speakers, export_reference_clips
from bmidub.project import Segment


def make(i, start, dur, **kw):
    return Segment(id=f"s{i:04d}", start=start, end=start + dur, **kw)


def test_assign_speakers_clusters_and_orders_by_first_appearance(cfg):
    a, b = np.array([1.0, 0.0, 0.0]), np.array([0.0, 1.0, 0.0])
    segs = [make(1, 0, 2), make(2, 3, 2), make(3, 6, 2), make(4, 9, 0.5), make(5, 11, 0.2)]
    vectors = {"s0001": b, "s0002": a + 0.05, "s0003": b + 0.05, "s0004": a}
    assign_speakers(segs, lambda s: vectors.get(s.id), cfg["diarize"])
    assert [s.speaker for s in segs] == ["SPK1", "SPK2", "SPK1", "SPK2", "?"]


def test_assign_speakers_keeps_manual_labels(cfg):
    segs = [make(1, 0, 2, speaker="Цутия"), make(2, 3, 2)]
    calls = []
    assign_speakers(segs, lambda s: calls.append(s.id) or np.ones(3), cfg["diarize"])
    assert segs[0].speaker == "Цутия" and segs[1].speaker == "SPK1" and calls == ["s0002"]


def test_fixed_number_of_speakers(cfg):
    cfg["diarize"]["num_speakers"] = 1
    segs = [make(1, 0, 2), make(2, 3, 2)]
    vecs = {"s0001": np.array([1.0, 0]), "s0002": np.array([0, 1.0])}
    assign_speakers(segs, lambda s: vecs[s.id], cfg["diarize"])
    assert {s.speaker for s in segs} == {"SPK1"}


def test_export_reference_clips_takes_longest_clean(tmp_path):
    vocals = np.zeros(16000 * 20, dtype=np.float32)
    segs = [make(1, 0, 1, speaker="SPK1", ja="a"), make(2, 2, 3, speaker="SPK1", ja="b"),
            make(3, 6, 5, speaker="SPK1", ja="c", flags=["overlap"]), make(4, 12, 2, speaker="?")]
    export_reference_clips(segs, vocals, tmp_path, per_speaker=1)
    assert sorted(p.name for p in (tmp_path / "SPK1").iterdir()) == ["s0002.txt", "s0002.wav"]
    assert not (tmp_path / "?").exists()


def test_reference_clip_folders_stay_inside_output_dir(tmp_path):
    out = tmp_path / "speakers"
    vocals = np.zeros(16000 * 5, dtype=np.float32)
    export_reference_clips([make(1, 0, 2, speaker="../../evil", ja="a")], vocals, out, per_speaker=1)
    written = [p for p in tmp_path.rglob("*.wav")]
    assert len(written) == 1 and out in written[0].parents
