from bmidub.srt import Cue, format_time, parse_srt, parse_time, read_srt, write_srt

SAMPLE = """\ufeff1
00:00:01,500 --> 00:00:03,250
<i>おい</i>、見ろよ

2
00:00:04,000 --> 00:00:06,000
すごい
ドリフトだ

3
00:00:07,000 --> 00:00:08,000

"""


def test_parse_srt_strips_tags_joins_lines_and_drops_empty():
    cues = parse_srt(SAMPLE)
    assert cues == [Cue(1.5, 3.25, "おい、見ろよ"), Cue(4.0, 6.0, "すごい ドリフトだ")]


def test_time_round_trip():
    assert parse_time("01:02:03,045") == 3723.045
    assert parse_time("00:00:01.5") == 1.5
    assert parse_time("00:00:07") == 7.0
    assert format_time(3723.045) == "01:02:03,045"
    assert format_time(1.5, ".") == "00:00:01.500"


def test_read_srt_handles_cp932(tmp_path):
    path = tmp_path / "a.srt"
    path.write_bytes("1\n00:00:01,000 --> 00:00:02,000\n筑波サーキット\n".encode("cp932"))
    assert read_srt(path)[0].text == "筑波サーキット"


def test_write_then_read(tmp_path):
    path = tmp_path / "out.srt"
    cues = [Cue(0.0, 1.0, "раз"), Cue(1.5, 2.25, "два")]
    write_srt(path, cues)
    assert read_srt(path) == cues


def test_read_srt_cp932_with_even_length_is_not_utf16(tmp_path):
    path = tmp_path / "b.srt"
    data = "1\n00:00:01,000 --> 00:00:02,000\nドリフトだ\n".encode("cp932")
    path.write_bytes(data if len(data) % 2 == 0 else data + b"\n")
    assert read_srt(path)[0].text == "ドリフトだ"


def test_read_srt_utf16_with_bom(tmp_path):
    path = tmp_path / "c.srt"
    path.write_bytes("1\n00:00:01,000 --> 00:00:02,000\nはい\n".encode("utf-16"))
    assert read_srt(path)[0].text == "はい"
