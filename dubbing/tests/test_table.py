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
