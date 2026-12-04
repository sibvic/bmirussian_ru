from bmidub.config import DEFAULTS, load_config


def test_later_files_override_and_missing_are_ignored(tmp_path):
    a = tmp_path / "a.toml"
    a.write_text('[asr]\nmodel = "medium"\n[glossary]\n"ドリフト" = "дрифт"\n', encoding="utf-8")
    b = tmp_path / "b.toml"
    b.write_text('[asr]\ndevice = "cpu"\n', encoding="utf-8")
    cfg = load_config(a, tmp_path / "missing.toml", None, b)
    assert cfg["asr"]["model"] == "medium"
    assert cfg["asr"]["device"] == "cpu"
    assert cfg["asr"]["language"] == "ja"
    assert cfg["glossary"] == {"ドリフト": "дрифт"}
    assert DEFAULTS["asr"]["model"] == "large-v3"
