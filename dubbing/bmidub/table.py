"""Script table (xlsx) for human review: timings, speakers, Japanese and Russian text."""
import datetime
from pathlib import Path

from openpyxl import Workbook, load_workbook
from openpyxl.formatting.rule import FormulaRule
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

from .project import Segment
from .srt import format_time, parse_time
from .text import letter_budget

COLUMNS = [
    ("id", 8), ("start", 13), ("end", 13), ("slot_s", 7), ("speaker", 10), ("flags", 16), ("skip", 5),
    ("ja", 40), ("ja_asr", 40), ("ja_srt", 40), ("ru", 50), ("chars", 6), ("max_letters", 6),
    ("direction", 30), ("comment", 25),
]
EDITABLE = {"start", "end", "speaker", "skip", "ja", "ru", "direction", "comment"}
_YES = {"x", "1", "yes", "y", "да", "true", "+"}
_FLAGGED = PatternFill("solid", fgColor="FFF2CC")
_TOO_LONG = PatternFill("solid", fgColor="F4CCCC")


def write_table(path: Path, segments: list[Segment], letters_per_second: float, tolerance: float) -> None:
    wb = Workbook()
    ws = wb.active
    ws.title = "script"
    names = [c for c, _ in COLUMNS]
    ws.append(names)
    for i, (_, width) in enumerate(COLUMNS, 1):
        ws.column_dimensions[get_column_letter(i)].width = width
        ws.cell(1, i).font = Font(bold=True)
    col = {name: get_column_letter(i) for i, name in enumerate(names, 1)}

    for row, s in enumerate(sorted(segments, key=lambda s: s.start), 2):
        values = {
            "id": s.id, "start": format_time(s.start, "."), "end": format_time(s.end, "."),
            "slot_s": round(s.duration, 2), "speaker": s.speaker, "flags": ", ".join(s.flags),
            "skip": "x" if s.skip else "", "ja": s.ja, "ja_asr": s.ja_asr, "ja_srt": s.ja_srt, "ru": s.ru,
            "chars": f'=LEN(SUBSTITUTE({col["ru"]}{row}," ",""))',
            "max_letters": letter_budget(s.duration, letters_per_second),
            "direction": s.direction, "comment": s.comment,
        }
        ws.append([values[n] for n in names])
        for i, name in enumerate(names, 1):
            cell = ws.cell(row, i)
            if name != "chars" and isinstance(cell.value, str):
                cell.data_type = "s"
        for i in range(1, len(names) + 1):
            ws.cell(row, i).alignment = Alignment(wrap_text=True, vertical="top")
        if s.flags:
            ws[f'{col["flags"]}{row}'].fill = _FLAGGED

    last = max(2, len(segments) + 1)
    ws.conditional_formatting.add(
        f'{col["chars"]}2:{col["chars"]}{last}',
        FormulaRule(formula=[f'{col["chars"]}2>{col["max_letters"]}2*{1 + tolerance}'], fill=_TOO_LONG),
    )
    ws.freeze_panes = "B2"
    path.parent.mkdir(parents=True, exist_ok=True)
    wb.save(path)


def _cell_text(value) -> str:
    if value is None:
        return ""
    if isinstance(value, datetime.timedelta):
        return format_time(value.total_seconds(), ".")
    if isinstance(value, (datetime.time, datetime.datetime)):
        t = value.time() if isinstance(value, datetime.datetime) else value
        return format_time(t.hour * 3600 + t.minute * 60 + t.second + t.microsecond / 1e6, ".")
    return str(value).strip()


def read_table(path: Path, segments: list[Segment]) -> list[Segment]:
    """Apply edits from the table. Rows without id become new segments."""
    wb = load_workbook(path)
    ws = wb.active
    rows = ws.iter_rows(values_only=True)
    header = [str(h).strip() if h is not None else "" for h in next(rows)]
    by_id = {s.id: s for s in segments}
    new_count = sum(1 for s in segments if s.id.startswith("m"))

    assigned = []
    for row_no, raw in enumerate(rows, 2):
        row = {h: _cell_text(v) for h, v in zip(header, raw) if h}
        if not any(row.get(k) for k in ("id", "ja", "ru", "start")):
            continue
        seg = by_id.get(row.get("id", ""))
        if seg is None:
            if not row.get("start") or not row.get("end"):
                continue
            new_count += 1
            seg = Segment(id=f"m{new_count:04d}", start=0.0, end=0.0, source="manual")
            by_id[seg.id] = seg
            segments.append(seg)
            assigned.append((row_no, seg.id))
        for key in EDITABLE & row.keys():
            value = row[key]
            if key in ("start", "end"):
                if value:
                    setattr(seg, key, parse_time(value) if ":" in value else float(value))
            elif key == "skip":
                seg.skip = value.lower() in _YES
            else:
                setattr(seg, key, value)
    if assigned and "id" in header:
        id_col = header.index("id") + 1
        for row_no, seg_id in assigned:
            ws.cell(row_no, id_col).value = seg_id
        try:
            wb.save(path)
        except PermissionError as e:
            raise RuntimeError(f"Close {path.name} in Excel and retry: new rows need ids written back") from e
    segments.sort(key=lambda s: s.start)
    return segments
