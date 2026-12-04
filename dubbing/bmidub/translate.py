"""Japanese -> Russian voiceover script via any OpenAI-compatible chat API."""
import json
import os
import re
from typing import Callable, Protocol

from .project import Segment
from .text import count_letters, letter_budget

SYSTEM_PROMPT = """You translate Japanese automotive TV shows and videos (Best Motoring, Hot Version, \
Video Option and similar) into Russian for a voiceover by the fan group BMIRussian.
Rules:
- Natural, lively spoken Russian, as a native Russian motorsport commentator would say it. Not literal.
- Keep the meaning, tone and character of each speaker (excited, joking, calm, technical).
- Use correct Russian motorsport and car terminology. Follow the glossary exactly.
- Each line is read aloud over the original audio, so it must fit its time slot: \
use at most `max_letters` letters (only letters are counted, not spaces or punctuation). \
Shorten wording rather than exceed the limit; drop filler words if needed.
- Japanese text comes from speech recognition and may contain errors; `ja_alt` is an alternative \
recognition. Use context to infer what was actually said.
- For every line also write `direction`: a short English delivery note for a voice actor \
(e.g. "excited, shouting over engine noise", "calm explanation", "laughing").
Answer with JSON only: {"lines": [{"id": "...", "ru": "...", "direction": "..."}]} with exactly one entry per input id."""


class ChatClient(Protocol):
    def complete(self, system: str, user: str) -> str: ...


class OpenAIChat:
    def __init__(self, cfg: dict):
        from openai import OpenAI

        key = os.environ.get(cfg["api_key_env"], "")
        if not key:
            raise RuntimeError(f"Set the {cfg['api_key_env']} environment variable with your API key")
        self.cfg = cfg
        self.client = OpenAI(base_url=cfg["base_url"], api_key=key)

    def complete(self, system: str, user: str) -> str:
        kwargs = {"response_format": {"type": "json_object"}} if self.cfg["json_mode"] else {}
        resp = self.client.chat.completions.create(
            model=self.cfg["model"], temperature=self.cfg["temperature"],
            messages=[{"role": "system", "content": system}, {"role": "user", "content": user}], **kwargs,
        )
        return resp.choices[0].message.content or ""


def max_letters(seg: Segment, cfg: dict) -> int:
    return letter_budget(seg.duration, cfg["letters_per_second"])


def parse_response(content: str) -> dict[str, dict]:
    match = re.search(r"\{.*\}", content, re.S)
    if not match:
        raise ValueError(f"No JSON object in model response: {content[:200]!r}")
    data = json.loads(match.group(0))
    lines = data.get("lines", data if isinstance(data, list) else [])
    return {str(item["id"]): item for item in lines if isinstance(item, dict) and "id" in item and item.get("ru")}


def build_user_prompt(batch: list[Segment], context: list[Segment], cfg: dict, glossary: dict) -> str:
    parts = []
    if cfg.get("notes"):
        parts.append(f"About this video: {cfg['notes']}")
    if glossary:
        parts.append("Glossary (Japanese/English -> Russian):\n" + "\n".join(f"{k} -> {v}" for k, v in glossary.items()))
    if context:
        parts.append("Previous lines (already translated, for context only):\n" + "\n".join(
            json.dumps({"speaker": s.speaker, "ja": s.ja, "ru": s.ru}, ensure_ascii=False) for s in context))
    lines = []
    for s in batch:
        item = {"id": s.id, "speaker": s.speaker, "seconds": round(s.duration, 2), "max_letters": max_letters(s, cfg), "ja": s.ja}
        if s.ja_asr and s.ja_asr != s.ja:
            item["ja_alt"] = s.ja_asr
        lines.append(json.dumps(item, ensure_ascii=False))
    parts.append("Translate these lines:\n" + "\n".join(lines))
    return "\n\n".join(parts)


def _shorten_prompt(items: list[tuple[Segment, str]], cfg: dict) -> str:
    lines = [json.dumps({"id": s.id, "ja": s.ja, "ru": ru, "letters": count_letters(ru), "max_letters": max_letters(s, cfg)},
                        ensure_ascii=False) for s, ru in items]
    return ("These Russian lines are too long for their time slots. Rewrite each one shorter so that it has "
            "at most max_letters letters, keeping the meaning:\n" + "\n".join(lines))


def translate_segments(
    segments: list[Segment],
    client: ChatClient,
    cfg: dict,
    glossary: dict,
    force: bool = False,
    progress: Callable[[int, int], None] | None = None,
) -> None:
    ordered = sorted(segments, key=lambda s: s.start)
    todo = [s for s in ordered if not s.skip and s.ja and (force or not s.ru)]
    size = max(1, int(cfg["batch_size"]))
    limit = 1 + cfg["tolerance"]

    for b in range(0, len(todo), size):
        batch = todo[b:b + size]
        first = ordered.index(batch[0])
        context = [s for s in ordered[max(0, first - cfg["context_lines"]):first] if s.ru]
        result = parse_response(client.complete(SYSTEM_PROMPT, build_user_prompt(batch, context, cfg, glossary)))

        missing = [s for s in batch if s.id not in result]
        if missing:
            result.update(parse_response(client.complete(SYSTEM_PROMPT, build_user_prompt(missing, context, cfg, glossary))))

        too_long = [(s, result[s.id]["ru"]) for s in batch
                    if s.id in result and count_letters(result[s.id]["ru"]) > max_letters(s, cfg) * limit]
        if too_long:
            shorter = parse_response(client.complete(SYSTEM_PROMPT, _shorten_prompt(too_long, cfg)))
            for s, _ in too_long:
                if s.id in shorter and count_letters(shorter[s.id]["ru"]) < count_letters(result[s.id]["ru"]):
                    result[s.id]["ru"] = shorter[s.id]["ru"]

        for s in batch:
            item = result.get(s.id)
            if not item:
                s.add_flag("untranslated")
                continue
            s.ru = item["ru"].strip()
            s.direction = (item.get("direction") or s.direction).strip()
            s.flags = [f for f in s.flags if f not in ("untranslated", "too_long")]
            if count_letters(s.ru) > max_letters(s, cfg) * limit:
                s.add_flag("too_long")
        if progress:
            progress(min(b + size, len(todo)), len(todo))
