import json

from bmidub.project import Segment
from bmidub.translate import build_user_prompt, parse_response, translate_segments


class FakeChat:
    def __init__(self, handler):
        self.handler = handler
        self.prompts = []

    def complete(self, system, user):
        self.prompts.append(user)
        return self.handler(user)


def ids_in(prompt):
    return [json.loads(line)["id"] for line in prompt.splitlines() if line.startswith('{"id"')]


def reply(items):
    return "```json\n" + json.dumps({"lines": items}, ensure_ascii=False) + "\n```"


def segs():
    return [
        Segment(id="s0001", start=0, end=2, ja="行くぞ", speaker="SPK1"),
        Segment(id="s0002", start=2, end=3, ja="速い", ja_asr="早い", speaker="SPK2"),
        Segment(id="s0003", start=3, end=4, ja="", speaker="SPK2"),
        Segment(id="s0004", start=4, end=5, ja="はい", ru="Да", speaker="SPK1"),
        Segment(id="s0005", start=5, end=6, ja="ドリフト", skip=True),
    ]


def test_parse_response_accepts_fenced_json():
    assert parse_response(reply([{"id": "a", "ru": "Вперёд"}, {"id": "b", "ru": ""}])) == {"a": {"id": "a", "ru": "Вперёд"}}


def test_prompt_contains_budget_alt_glossary_and_context(cfg):
    s = segs()
    s[0].ru = "Поехали!"
    prompt = build_user_prompt([s[1]], [s[0]], cfg["translate"] | {"notes": "Best Motoring"}, {"ドリフト": "дрифт"})
    assert "Best Motoring" in prompt and "ドリフト -> дрифт" in prompt and "Поехали!" in prompt
    line = json.loads(prompt.splitlines()[-1])
    assert line == {"id": "s0002", "speaker": "SPK2", "seconds": 1.0, "max_letters": 12, "ja": "速い", "ja_alt": "早い"}


def test_translates_only_pending_lines_and_retries_missing(cfg):
    s = segs()

    def handler(prompt):
        ids = ids_in(prompt)
        if ids == ["s0001", "s0002"]:
            return reply([{"id": "s0001", "ru": "Поехали!", "direction": "excited"}])
        return reply([{"id": i, "ru": "Быстро", "direction": "calm"} for i in ids])

    chat = FakeChat(handler)
    translate_segments(s, chat, cfg["translate"], {})
    assert [x.ru for x in s] == ["Поехали!", "Быстро", "", "Да", ""]
    assert s[0].direction == "excited" and s[1].direction == "calm"
    assert [ids_in(p) for p in chat.prompts] == [["s0001", "s0002"], ["s0002"]]


def test_shortens_too_long_lines_and_flags_if_still_long(cfg):
    s = segs()[:2]

    def handler(prompt):
        if prompt.startswith("These Russian lines are too long"):
            return reply([{"id": "s0002", "ru": "Очень быстрая машина тут"}])
        return reply([{"id": "s0001", "ru": "Вперёд"}, {"id": "s0002", "ru": "Невероятно быстрая машина просто"}])

    translate_segments(s, FakeChat(handler), cfg["translate"], {})
    assert s[0].ru == "Вперёд" and s[0].flags == []
    assert s[1].ru == "Очень быстрая машина тут" and s[1].flags == ["too_long"]


def test_force_retranslates_and_batches_with_context(cfg):
    s = segs()
    cfg["translate"]["batch_size"] = 1
    chat = FakeChat(lambda p: reply([{"id": i, "ru": "Ок"} for i in ids_in(p)]))
    translate_segments(s, chat, cfg["translate"], {}, force=True)
    assert [x.ru for x in s] == ["Ок", "Ок", "", "Ок", ""]
    assert "Previous lines" in chat.prompts[1]


def test_untranslated_flag(cfg):
    s = segs()[:1]
    translate_segments(s, FakeChat(lambda p: reply([])), cfg["translate"], {})
    assert s[0].flags == ["untranslated"]
