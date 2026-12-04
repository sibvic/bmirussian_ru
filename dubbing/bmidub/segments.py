"""Turn an existing (possibly noisy) Whisper SRT into checked, tightly-timed segments."""
from typing import Callable, Protocol

import numpy as np

from .asr import AsrResult
from .audio import slice_audio
from .project import Segment
from .srt import Cue
from .text import similarity


class Asr(Protocol):
    def transcribe(self, clip: np.ndarray) -> AsrResult: ...


def cues_to_segments(cues: list[Cue]) -> list[Segment]:
    return [
        Segment(id=f"s{i:04d}", start=c.start, end=c.end, ja=c.text, ja_srt=c.text, source="srt")
        for i, c in enumerate(cues, 1)
    ]


def apply_asr(seg: Segment, result: AsrResult, window_start: float, window_end: float, cfg: dict) -> None:
    """Fill ASR fields, tighten timing to recognized words and set quality flags."""
    seg.ja_asr = result.text
    seg.asr_logprob = result.logprob
    seg.asr_no_speech = result.no_speech
    if result.start is not None and result.end is not None and result.end > result.start:
        seg.start = round(max(window_start, window_start + result.start), 3)
        seg.end = round(min(window_end, window_start + result.end), 3)

    if seg.source == "srt":
        seg.similarity = round(similarity(seg.ja_srt, seg.ja_asr), 3)
        if seg.similarity < cfg["min_similarity"]:
            if result.logprob is not None and result.logprob >= cfg["replace_logprob"] and result.text:
                seg.ja = result.text
                seg.add_flag("asr_replaced")
            else:
                seg.add_flag("mismatch")
    else:
        seg.ja = result.text

    if not result.text:
        seg.add_flag("no_asr")
    if result.logprob is not None and result.logprob < cfg["min_logprob"]:
        seg.add_flag("low_conf")
    if result.no_speech is not None and result.no_speech > cfg["max_no_speech"]:
        seg.add_flag("no_speech")


def duration_flags(segments: list[Segment], cfg: dict) -> None:
    ordered = sorted(segments, key=lambda s: s.start)
    for seg in ordered:
        if seg.duration > cfg["max_duration"]:
            seg.add_flag("long")
        if seg.duration < cfg["min_duration"]:
            seg.add_flag("short")
    for prev, cur in zip(ordered, ordered[1:]):
        if cur.start < prev.end - 0.05:
            prev.add_flag("overlap")
            cur.add_flag("overlap")


def uncovered_regions(
    regions: list[tuple[float, float]], segments: list[Segment], min_len: float
) -> list[tuple[float, float]]:
    """Parts of VAD speech regions not covered by any segment and at least min_len long."""
    spans = sorted((s.start, s.end) for s in segments)
    out = []
    for r_start, r_end in regions:
        pieces = [(r_start, r_end)]
        for s_start, s_end in spans:
            if s_end <= r_start or s_start >= r_end:
                continue
            next_pieces = []
            for a, b in pieces:
                if s_end <= a or s_start >= b:
                    next_pieces.append((a, b))
                    continue
                if s_start > a:
                    next_pieces.append((a, s_start))
                if s_end < b:
                    next_pieces.append((s_end, b))
            pieces = next_pieces
        out.extend((round(a, 3), round(b, 3)) for a, b in pieces if b - a >= min_len)
    return out


def build_segments(
    cues: list[Cue],
    vocals: np.ndarray,
    asr: Asr,
    cfg: dict,
    vad: Callable[[np.ndarray], list[tuple[float, float]]] | None = None,
    progress: Callable[[int, int], None] | None = None,
) -> list[Segment]:
    segments = cues_to_segments(cues)
    total_len = len(vocals) / 16000
    pad = cfg["pad"]

    for i, seg in enumerate(segments):
        w_start, w_end = max(0.0, seg.start - pad), min(total_len, seg.end + pad)
        apply_asr(seg, asr.transcribe(slice_audio(vocals, w_start, w_end)), w_start, w_end, cfg)
        if progress:
            progress(i + 1, len(segments))

    if vad is not None:
        for n, (start, end) in enumerate(uncovered_regions(vad(vocals), segments, cfg["min_uncovered"]), 1):
            seg = Segment(id=f"v{n:04d}", start=start, end=end, source="vad")
            apply_asr(seg, asr.transcribe(slice_audio(vocals, start, end)), start, end, cfg)
            if seg.ja and "no_speech" not in seg.flags:
                seg.add_flag("missing_in_srt")
                segments.append(seg)

    duration_flags(segments, cfg)
    segments.sort(key=lambda s: s.start)
    return segments
