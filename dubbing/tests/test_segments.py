import numpy as np

from bmidub.asr import AsrResult
from bmidub.project import Segment
from bmidub.segments import apply_asr, build_segments, duration_flags, uncovered_regions
from bmidub.srt import Cue


def seg(start, end, **kw):
    return Segment(id=kw.pop("id", "s0001"), start=start, end=end, **kw)


def test_apply_asr_tightens_timing_to_words(cfg):
    s = seg(10.0, 13.0, ja="すごい", ja_srt="すごい")
    apply_asr(s, AsrResult("すごい", 0.5, 2.0, -0.2, 0.01), 9.7, 13.3, cfg["segments"])
    assert (s.start, s.end) == (10.2, 11.7)
    assert s.ja == "すごい" and s.flags == [] and s.similarity == 1.0


def test_apply_asr_replaces_bad_srt_text_when_asr_is_confident(cfg):
    s = seg(0, 2, ja="ありがとう", ja_srt="ありがとう")
    apply_asr(s, AsrResult("ドリフト最高", 0.1, 1.5, -0.3, 0.0), 0, 2, cfg["segments"])
    assert s.ja == "ドリフト最高"
    assert s.flags == ["asr_replaced"]


def test_apply_asr_flags_mismatch_and_low_confidence(cfg):
    s = seg(0, 2, ja="ありがとう", ja_srt="ありがとう")
    apply_asr(s, AsrResult("ドリフト最高", 0.1, 1.5, -1.4, 0.8), 0, 2, cfg["segments"])
    assert s.ja == "ありがとう"
    assert s.flags == ["mismatch", "low_conf", "no_speech"]


def test_apply_asr_empty_result_keeps_timing(cfg):
    s = seg(1, 2, ja="はい", ja_srt="はい")
    apply_asr(s, AsrResult("", None, None, None, None), 0.7, 2.3, cfg["segments"])
    assert (s.start, s.end) == (1, 2)
    assert "no_asr" in s.flags and "mismatch" in s.flags


def test_duration_flags(cfg):
    segs = [seg(0, 13, id="a"), seg(12.5, 12.6, id="b"), seg(20, 21, id="c")]
    duration_flags(segs, cfg["segments"])
    assert segs[0].flags == ["long", "overlap"]
    assert segs[1].flags == ["short", "overlap"]
    assert segs[2].flags == []


def test_uncovered_regions():
    segs = [seg(1.0, 2.0), seg(3.0, 4.0)]
    regions = [(0.0, 5.0), (6.0, 6.3), (10.0, 11.0)]
    assert uncovered_regions(regions, segs, 0.6) == [(0.0, 1.0), (1.0 + 1.0, 3.0), (4.0, 5.0), (10.0, 11.0)]


class FakeAsr:
    def __init__(self, results):
        self.results = list(results)
        self.clips = []

    def transcribe(self, clip):
        self.clips.append(len(clip))
        return self.results.pop(0)


def test_build_segments_adds_speech_missing_from_srt(cfg):
    vocals = np.zeros(16000 * 10, dtype=np.float32)
    cues = [Cue(1.0, 2.0, "はい"), Cue(3.0, 4.0, "行くぞ")]
    asr = FakeAsr([
        AsrResult("はい", 0.3, 1.2, -0.2, 0.0),
        AsrResult("行くぞ", 0.3, 1.1, -0.2, 0.0),
        AsrResult("速い！", 0.0, 1.0, -0.4, 0.0),
    ])
    out = build_segments(cues, vocals, asr, cfg["segments"], vad=lambda a: [(6.0, 7.5)])
    assert [s.id for s in out] == ["s0001", "s0002", "v0001"]
    assert out[2].ja == "速い！" and out[2].flags == ["missing_in_srt"] and out[2].source == "vad"
    assert asr.clips[0] == int(1.6 * 16000)


def test_build_segments_drops_vad_noise(cfg):
    vocals = np.zeros(16000 * 10, dtype=np.float32)
    asr = FakeAsr([AsrResult("", None, None, None, None)])
    assert build_segments([], vocals, asr, cfg["segments"], vad=lambda a: [(6.0, 7.5)]) == []
