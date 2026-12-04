import shutil
import subprocess
from pathlib import Path

import numpy as np

SAMPLE_RATE = 16000


def ffmpeg_bin() -> str:
    path = shutil.which("ffmpeg")
    if not path:
        raise RuntimeError("ffmpeg not found in PATH")
    return path


def extract_audio(video: Path, out: Path, sample_rate: int = 44100, channels: int = 2) -> None:
    out.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run(
        [ffmpeg_bin(), "-y", "-loglevel", "error", "-i", str(video), "-vn",
         "-ac", str(channels), "-ar", str(sample_rate), "-c:a", "pcm_s16le", str(out)],
        check=True,
    )


def load_mono(path: Path, sample_rate: int = SAMPLE_RATE) -> np.ndarray:
    """Decode any audio file to mono float32 at the given rate via ffmpeg."""
    proc = subprocess.run(
        [ffmpeg_bin(), "-loglevel", "error", "-i", str(path), "-f", "f32le",
         "-ac", "1", "-ar", str(sample_rate), "-"],
        check=True, capture_output=True,
    )
    return np.frombuffer(proc.stdout, dtype=np.float32).copy()


def slice_audio(audio: np.ndarray, start: float, end: float, sample_rate: int = SAMPLE_RATE) -> np.ndarray:
    a = max(0, int(start * sample_rate))
    b = min(len(audio), int(end * sample_rate))
    return audio[a:b] if b > a else audio[:0]


def write_wav(path: Path, audio: np.ndarray, sample_rate: int = SAMPLE_RATE) -> None:
    import wave

    path.parent.mkdir(parents=True, exist_ok=True)
    pcm = (np.clip(audio, -1.0, 1.0) * 32767).astype("<i2")
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(sample_rate)
        w.writeframes(pcm.tobytes())
