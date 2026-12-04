import datetime

from openpyxl import load_workbook

from bmidub.project import Segment
from bmidub.table import read_table, write_table


def test_round_trip_with_edits_new_rows_and_skip(tmp_path):
    path = tmp_path / "script.xlsx"
    segs = [Segment(id="s0001", start=1.5, end=3.0, ja="行くぞ", ru="Поехали", flags=["low_conf"], speaker="SPK1"),
            Segment(id="s0002", start=4.0, end=5.0, ja="速い")]
    write_table(path, segs, 12, 0.15)

    wb = load_workbook(path)
    ws = wb.active
    header = [c.value for c in ws[1]]
    col = {h: i + 1 for i, h in enumerate(header)}
    assert ws.cell(2, col["chars"]).value.startswith("=LEN(")
    assert ws.cell(2, col["max_letters"]).value == 18
    ws.cell(2, col["speaker"]).value = "Цутия"
    ws.cell(2, col["ru"]).value = "Вперёд!"
    ws.cell(3, col["skip"]).value = "x"
    ws.cell(3, col["start"]).value = "00:00:04.200"
    ws.append([None, "00:00:06.000", "00:00:07.500", None, "Курасава", None, None, "よし", None, None, "Отлично"])
    wb.save(path)

    out = read_table(path, segs)
    assert [s.id for s in out] == ["s0001", "s0002", "m0001"]
    assert out[0].speaker == "Цутия" and out[0].ru == "Вперёд!" and out[0].flags == ["low_conf"]
    assert out[1].skip and out[1].start == 4.2
    assert (out[2].start, out[2].end, out[2].ja, out[2].ru, out[2].source) == (6.0, 7.5, "よし", "Отлично", "manual")


def test_text_starting_with_equals_is_not_a_formula(tmp_path):
    path = tmp_path / "script.xlsx"
    write_table(path, [Segment(id="s0001", start=0, end=1, ja="=HYPERLINK(\"x\")", ja_srt="=1+1", ru="=2")], 12, 0.15)
    ws = load_workbook(path).active
    header = [c.value for c in ws[1]]
    assert all(ws.cell(2, header.index(c) + 1).data_type == "s" for c in ("ja", "ja_srt", "ru"))
    assert ws.cell(2, header.index("chars") + 1).data_type == "f"
    assert read_table(path, [Segment(id="s0001", start=0, end=1)])[0].ja_srt == ""
    assert read_table(path, [Segment(id="s0001", start=0, end=1)])[0].ru == "=2"


def test_excel_converted_times_are_parsed(tmp_path):
    path = tmp_path / "script.xlsx"
    segs = [Segment(id="s0001", start=1.0, end=2.0)]
    write_table(path, segs, 12, 0.15)
    wb = load_workbook(path)
    ws = wb.active
    ws["B2"] = datetime.time(0, 0, 7)
    ws["C2"] = "00:00:08"
    wb.save(path)
    out = read_table(path, segs)
    assert (out[0].start, out[0].end) == (7.0, 8.0)


def test_new_rows_get_ids_written_back_so_reimport_does_not_duplicate(tmp_path):
    path = tmp_path / "script.xlsx"
    segs = [Segment(id="s0001", start=1.0, end=2.0, ja="はい")]
    write_table(path, segs, 12, 0.15)
    wb = load_workbook(path)
    wb.active.append([None, "00:00:06.000", "00:00:07.500", None, None, None, None, "よし"])
    wb.save(path)
    segs = read_table(path, segs)
    assert load_workbook(path).active["A3"].value == "m0001"
    segs = read_table(path, segs)
    assert [s.id for s in segs] == ["s0001", "m0001"]
