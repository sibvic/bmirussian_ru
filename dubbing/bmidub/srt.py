import re
from dataclasses import dataclass
from pathlib import Path

_TIME = re.compile(r"(\d+):(\d{1,2}):(\d{1,2})(?:[,.](\d{1,3}))?")
_TAG = re.compile(r"<[^>]+>|\{\\[^}]*\}")


@dataclass
class Cue:
    start: float
    end: float
    text: str


def parse_time(value: str) -> float:
    m = _TIME.search(value)
    if not m:
        raise ValueError(f"Bad SRT time: {value!r}")
    h, mi, s, ms = m.groups()
    return int(h) * 3600 + int(mi) * 60 + int(s) + int((ms or "0").ljust(3, "0")) / 1000


def format_time(seconds: float, sep: str = ",") -> str:
    ms = max(0, int(round(seconds * 1000)))
    h, ms = divmod(ms, 3_600_000)
    m, ms = divmod(ms, 60_000)
    s, ms = divmod(ms, 1000)
    return f"{h:02d}:{m:02d}:{s:02d}{sep}{ms:03d}"


def parse_srt(content: str) -> list[Cue]:
    content = content.lstrip("\ufeff").replace("\r\n", "\n").replace("\r", "\n")
    cues = []
    for block in re.split(r"\n\s*\n", content.strip()):
        lines = [line for line in block.split("\n") if line.strip()]
        idx = next((i for i, line in enumerate(lines) if "-->" in line), None)
        if idx is None:
            continue
        start_s, end_s = lines[idx].split("-->", 1)
        text = " ".join(_TAG.sub("", line).strip() for line in lines[idx + 1:]).strip()
        if not text:
            continue
        cues.append(Cue(parse_time(start_s), parse_time(end_s), text))
    cues.sort(key=lambda c: c.start)
    return cues


def read_srt(path: Path) -> list[Cue]:
    raw = Path(path).read_bytes()
    encodings = ("utf-16",) if raw[:2] in (b"\xff\xfe", b"\xfe\xff") else ("utf-8-sig", "cp932")
    for enc in encodings:
        try:
            return parse_srt(raw.decode(enc))
        except UnicodeDecodeError:
            continue
    return parse_srt(raw.decode("utf-8", errors="replace"))


def write_srt(path: Path, cues: list[Cue]) -> None:
    parts = []
    for i, cue in enumerate(cues, 1):
        parts.append(f"{i}\n{format_time(cue.start)} --> {format_time(cue.end)}\n{cue.text}\n")
    Path(path).write_text("\n".join(parts), encoding="utf-8")
