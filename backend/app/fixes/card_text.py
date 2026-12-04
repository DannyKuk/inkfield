"""A card's text: the agent's descriptive clauses, then code's sentence of the chips."""

import re
from collections.abc import Callable, Sequence

from app.fixes.answer import one_line

REASON_CHARS = 240  # the shown text with shapes named, which can be longer than asked

_RULE = re.compile(r"\brule\w*|#\s*\d", re.IGNORECASE)
_BRACKET = re.compile(r"\(([^()]*)\)")
_NUMBERS_ONLY = re.compile(r"(?:[\d.,&/\s\-–—]|\b(?:and|or|to)\b)+", re.IGNORECASE)
_FAIR = re.compile(
    r"\b(?:fair\w*|unfair\w*|even(?:s|ly|ed|ing)?|uneven\w*|balanc\w*|imbalanc\w*|unbalanc\w*"
    r"|one[- ]sided|win[- ](?:rates?|shares?|splits?)|(?:dis)?advantage\w*"
    r"|(?:losing|winning)\s+sides?)\b",
    re.IGNORECASE,
)
_DOUBT = re.compile(
    r"(?:n't|n’t)\b|\b(?:not|no|never|nor|neither|cannot|unlikely|alone|remain\w*|still|only"
    r"|partly|partial\w*|limited|insufficient|fail\w*|barely|hardly|short\s+of|worsen\w*|may"
    r"|might|could|perhaps|possibly|try|tries|tried|trying|aim\w*|hope\w*|should|likely"
    r"|probably)\b",
    re.IGNORECASE,
)
_SENTENCE = re.compile(r"(?<=[.!?])\s+")
_SPLIT = re.compile(
    r"\s*[;:]\s+|,?\s+but\s+|,\s+(?:though|although|while|whereas|yet)\s+|,\s+(?=which\b)"
    r"|,\s+(?=\w+ing\b)|\s+[—–-]\s+",
    re.IGNORECASE,
)
_WORD = re.compile(r"[^\W\d_]{2,}")


def doubts(reason: str) -> bool:
    return bool(_DOUBT.search(reason))


def descriptive(clause: str) -> bool:
    """A clause that cites no rule, speaks of no fair play and has a word."""
    numbers = any(
        _NUMBERS_ONLY.fullmatch(m.group(1)) and re.search(r"\d", m.group(1))
        for m in _BRACKET.finditer(clause)
    )
    return not (numbers or _RULE.search(clause) or _FAIR.search(clause)) and bool(
        _WORD.search(clause)
    )


def _sentence(clause: str, first: bool) -> str:
    text = " ".join(clause.split()).rstrip(" ,;:")
    if not first and re.match(r"which\b", text, re.IGNORECASE):
        text = "this" + text[5:]
    if not text.endswith("..."):
        text = text.rstrip(".!?") + "."
    return text[:1].upper() + text[1:]


def description(reason: str) -> str:
    """The reason's descriptive clauses, each a sentence; "" when it doubts or hedges at all."""
    if doubts(reason):
        return ""
    out = []
    for sentence in _SENTENCE.split(reason.strip()):
        parts = _SPLIT.split(sentence)
        out += [_sentence(p, i == 0) for i, p in enumerate(parts) if descriptive(p)]
    return " ".join(out)


def chips(ids: Sequence[int]) -> str:
    """ "Fixes rule 12.", "Fixes rules 1, 2 and 5."; "" for none."""
    if not ids:
        return ""
    words = [str(i) for i in ids]
    listed = words[0] if len(words) == 1 else f"{', '.join(words[:-1])} and {words[-1]}"
    return f"Fixes {'rule' if len(ids) == 1 else 'rules'} {listed}."


def shown(reason: str, fixes: Sequence[int], name: Callable[[str], str] = str) -> str:
    """The card's text: `reason`'s description with shapes named by `name`, then the chips."""
    tail = chips(fixes)
    room = REASON_CHARS - len(tail) - (1 if tail else 0)
    text = one_line(description(name(reason)), room)
    return " ".join(t for t in (text, tail) if t)
