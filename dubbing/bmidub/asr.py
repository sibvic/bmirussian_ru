from dataclasses import dataclass

import numpy as np

from .audio import SAMPLE_RATE


@dataclass
class AsrResult:
    text: str
    start: float | None
    end: float | None
    logprob: float | None
    no_speech: float | None


class WhisperAsr:
    """faster-whisper wrapper; times in results are relative to the given clip."""

    def __init__(self, cfg: dict):
        from faster_whisper import WhisperModel

        self.cfg = cfg
        self.model = WhisperModel(cfg["model"], device=cfg["device"], compute_type=cfg["compute_type"])

    def transcribe(self, clip: np.ndarray) -> AsrResult:
        segments, _ = self.model.transcribe(
            clip,
            language=self.cfg["language"],
            beam_size=self.cfg["beam_size"],
            word_timestamps=True,
            condition_on_previous_text=False,
            vad_filter=False,
        )
        segments = list(segments)
        words = [w for s in segments for w in (s.words or [])]
        text = "".join(s.text for s in segments).strip()
        if not segments:
            return AsrResult("", None, None, None, None)
        total = sum(max(len(s.tokens), 1) for s in segments)
        logprob = sum(s.avg_logprob * max(len(s.tokens), 1) for s in segments) / total
        no_speech = max(s.no_speech_prob for s in segments)
        start = words[0].start if words else segments[0].start
        end = words[-1].end if words else segments[-1].end
        return AsrResult(text, start, end, logprob, no_speech)


def speech_regions(audio: np.ndarray, threshold: float) -> list[tuple[float, float]]:
    """Silero VAD (bundled with faster-whisper) over the whole vocals track."""
    from faster_whisper.vad import VadOptions, get_speech_timestamps

    stamps = get_speech_timestamps(audio, VadOptions(threshold=threshold, min_silence_duration_ms=300, speech_pad_ms=100))
    return [(s["start"] / SAMPLE_RATE, s["end"] / SAMPLE_RATE) for s in stamps]
