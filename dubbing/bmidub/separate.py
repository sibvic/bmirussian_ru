import shutil
import tempfile
from pathlib import Path

from .project import Project


def separate(project: Project, cfg: dict) -> None:
    """Split audio.wav into vocals.wav and background.wav (BS-RoFormer by default)."""
    from audio_separator.separator import Separator

    with tempfile.TemporaryDirectory(dir=project.root) as tmp:
        model_dir = cfg["model_dir"] or str(Path.home() / ".cache" / "bmidub" / "separator")
        separator = Separator(output_dir=tmp, output_format="WAV", model_file_dir=model_dir)
        separator.load_model(model_filename=cfg["model"])
        names = {"Vocals": "vocals", "Instrumental": "instrumental"}
        outputs = [Path(tmp) / Path(p).name for p in separator.separate(str(project.audio), names)]
        vocals = _pick(outputs, "vocals")
        background = _pick(outputs, "instrumental", "other", "no_vocals", "no vocals")
        shutil.move(vocals, project.vocals)
        shutil.move(background, project.background)


def _pick(paths: list[Path], *keys: str) -> Path:
    for path in paths:
        name = path.name.lower()
        if any(path.stem.lower() == k or f"({k})" in name or f"_{k}" in name for k in keys):
            return path
    raise RuntimeError(f"Separator output for {keys[0]} not found in {[p.name for p in paths]}")
