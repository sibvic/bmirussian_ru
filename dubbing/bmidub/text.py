import difflib
import re
import unicodedata

_PUNCT = re.compile(r"[\W_]+", re.UNICODE)


def normalize_ja(text: str) -> str:
    return _PUNCT.sub("", unicodedata.normalize("NFKC", text or "")).lower()


def similarity(a: str, b: str) -> float:
    a, b = normalize_ja(a), normalize_ja(b)
    if not a and not b:
        return 1.0
    if not a or not b:
        return 0.0
    return difflib.SequenceMatcher(None, a, b).ratio()


def count_letters(text: str) -> int:
    return sum(1 for ch in text or "" if ch.isalpha())


def letter_budget(duration: float, letters_per_second: float) -> int:
    return max(1, int(round(duration * letters_per_second)))
