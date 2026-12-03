"""A card's reason checked against its measured option: a clause about a rule stays only when
every rule it touches is fixed and it doubts nothing."""

import re
from collections.abc import Collection
from dataclasses import dataclass

from app.fixes.outcome import FAIRNESS_RULE_ID

_UNIT = r"(?:%|°|(?:c?m|km|s|metres?|meters?|seconds?|covers?|walls?|points?|pts|times|x)\b)"
_ID = rf"\d{{1,3}}(?!\d)(?!\.\d)(?!\s*{_UNIT})"
_LIST = rf"{_ID}(?:\s*(?:,\s*(?:and|or)?|and|or|&)\s*{_ID})*"
_CITE = re.compile(rf"\brules?\s+({_LIST})|\(\s*({_LIST})\s*\)", re.IGNORECASE)
_PLACE_WORD = re.compile(
    r"\b(?:at|to|toward|towards|near|from|around|by|of|between|in|on)\s*$", re.IGNORECASE
)
_FAIRNESS = re.compile(
    r"\b(?:fair\w*|unfair\w*|evens?|evenly|balanc\w*|imbalanc\w*|one-sided"
    r"|win[- ](?:rates?|shares?|splits?|skew|balance|advantage)|(?:dis)?advantage[sd]?"
    r"|(?:losing|winning)\s+side)\b",
    re.IGNORECASE,
)
_DOUBT = re.compile(
    r"(?:n't|n’t)\b|\b(?:not|no|never|nor|neither|cannot|unlikely|alone|remain\w*|still|only"
    r"|partly|partial\w*|limited|insufficient|fail(?:s|ed)?\s+to)\b",
    re.IGNORECASE,
)
_SENTENCE = re.compile(r"(?<=[.!?])\s+")
_SPLIT = re.compile(
    r"(\s*;\s*|,?\s+but\s+|,\s+(?:though|although|while|whereas|yet)\s+|\s+[—–]\s+)",
    re.IGNORECASE,
)
_CITATION_ONLY = re.compile(r"^[\s(),.&]*(?:(?:rules?|and|or)\b[\s(),.&]*|\d+[\s(),.&]*)*$")
_NO_SUBJECT = re.compile(
    r"^(?:will|won't|would|may|might|can|cannot|can't|could|should|does|doesn't|did|is|isn't"
    r"|leaves|keeps)\b",
    re.IGNORECASE,
)


def _numbers(text: str) -> list[int]:
    return [int(n) for n in re.findall(r"\d+", text)]


def cited(text: str, known: Collection[int]) -> set[int]:
    """The rule ids a text names: "rule 4", "rules 4, 7 and 12", or a bare "(4, 7)" that is
    all rule ids and no point after a place word ("to (10, 8)")."""
    found: set[int] = set()
    for m in _CITE.finditer(text):
        if m.group(1):
            found |= set(_numbers(m.group(1)))
            continue
        ids = _numbers(m.group(2))
        point = len(ids) == 2 and _PLACE_WORD.search(text[: m.start()])
        if set(ids) <= set(known) and not point:
            found |= set(ids)
    return found


def touched(text: str, known: Collection[int]) -> set[int]:
    """The rules a clause is about: those it cites, and 12 when it speaks of fair play."""
    return cited(text, known) | ({FAIRNESS_RULE_ID} if _FAIRNESS.search(text) else set())


@dataclass(frozen=True)
class Clause:
    text: str
    sep: str  # what joined it to the clause before ("" for a sentence's first)


def clauses(sentence: str) -> list[Clause]:
    """A sentence cut at "; ", ", but", ", though" and the like; a bare "rules 4 and 7" tail
    stays with the clause before it."""
    parts = _SPLIT.split(sentence)
    texts, seps = [parts[0]], [""]
    for sep, text in zip(parts[1::2], parts[2::2], strict=True):
        if _CITATION_ONLY.match(text) and texts[-1]:
            texts[-1] += sep + text
        else:
            texts.append(text)
            seps.append(sep)
    return [Clause(t, s) for t, s in zip(texts, seps, strict=True)]


def stays(text: str, known: Collection[int], fixed: set[int], near_rule: bool = False) -> bool:
    """A clause that touches no rule stays, unless it doubts and its sentence touches a rule
    (its "them" may be that rule); one that touches rules, only if all are fixed and it has no
    doubt or hedge word."""
    rules = touched(text, known)
    if not rules:
        return not (near_rule and _DOUBT.search(text))
    return rules <= fixed and not _DOUBT.search(text)


def _start(text: str, first: bool) -> str:
    text = text.strip()
    if not first and _NO_SUBJECT.match(text):
        text = "it " + text
    return text[:1].upper() + text[1:]


def checked(reason: str, known: Collection[int], fixed: set[int]) -> str:
    """The reason with only the clauses that stay; "" when none does. `fixed`: the rules that
    fail now and hold on the option (the card's chips and the suggest rules it clears)."""
    out = []
    for sentence in _SENTENCE.split(reason.strip()):
        parts = clauses(sentence) if sentence else []
        near = any(touched(c.text, known) for c in parts)
        left = [c for c in parts if stays(c.text, known, fixed, near)]
        if not left:
            continue
        text = _start(left[0].text, left[0] is parts[0]) + "".join(c.sep + c.text for c in left[1:])
        text = " ".join(text.split())
        if left[-1] is not parts[-1] or not text.endswith((".", "!", "?")):
            text = text.rstrip(" ,.;:!?") + "."
        out.append(text)
    return " ".join(out)
