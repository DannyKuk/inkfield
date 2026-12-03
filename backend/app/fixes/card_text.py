"""A card's reason checked against its measured option: no clause claims or denies a fix the
card does not show."""

import re
from collections.abc import Callable, Collection
from dataclasses import dataclass

from app.fixes.outcome import FAIRNESS_RULE_ID

_UNIT = r"(?:%|°|(?:c?m|km|s|metres?|meters?|seconds?|covers?|walls?|points?|pts|times|x)\b)"
_ID = rf"\d{{1,3}}(?!\d)(?!\.\d)(?!\s*{_UNIT})"
_LIST = rf"{_ID}(?:\s*(?:,\s*(?:and|or)?|and|or|&)\s*{_ID})*"
# One pass over both forms, so positions are those of the clause: "rules 4 and 7" or "(4, 7)".
_CITE = re.compile(rf"\b(rules?)\s+({_LIST})|\(\s*({_LIST})\s*\)", re.IGNORECASE)
_PLACE_WORD = re.compile(
    r"\b(?:at|to|toward|towards|near|from|around|by|of|between|in|on)\s*$", re.IGNORECASE
)
_DENIAL = re.compile(
    r"\b(?:not|never|nor|neither|cannot|can't|can’t|won't|won’t|doesn't|doesn’t|don't|don’t"
    r"|isn't|isn’t|unlikely|unresolved|unfixed|still\s+fails?|still\s+needs?|leaves?\b.*\bfailing"
    r"|remains?(?!\s+(?:clear|open|reachable|fair|balanced|within|intact|unchanged|passing"
    r"|satisfied|safe|hidden|blocked|covered|even|equal))"
    r"|only\s+an?|limited|partial|partially|insufficient|fails?\s+to)\b",
    re.IGNORECASE,
)
_RESULT = re.compile(
    r"\b(?:fix(?:es|ed|ing)?|resolv(?:es|ed|ing)|clear(?:s|ed|ing)?|solv(?:es|ed|ing)|meets?|met"
    r"|pass(?:es|ed)|produc(?:es|ed|ing)|balanced|evens?|evened|no\s+longer|brings?\b.*\bwithin)\b",
    re.IGNORECASE,
)
_KEEP = re.compile(
    r"\b(?:preserv\w*|keep\w*|kept|retain\w*|maintain\w*|stays?|staying|without\s+breaking)\b",
    re.IGNORECASE,
)
_FAIRNESS = re.compile(
    r"\b(?:fair|fairness|unfair|one-sided|(?<!timing )(?<!arrival )imbalance"
    r"|balance\s+(?:the\s+)?(?:sides|teams|fights?|play)"
    r"|win[- ](?:rates?|shares?|skew|split|balance|advantage))\b",
    re.IGNORECASE,
)
_BRACKET = re.compile(r"\([^)]*\)")  # a rule name in brackets ("Spawns can't see") is no doubt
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


def _listed(ids: list[int]) -> str:
    words = [str(i) for i in ids]
    return words[0] if len(words) == 1 else f"{', '.join(words[:-1])} and {words[-1]}"


def _ids(m: re.Match[str], known: Collection[int]) -> list[int] | None:
    """A citation's ids, or None for a bracket that is not one: a number that is no rule, or a
    point after a place word ("to (10, 8)")."""
    if m.group(1):
        return _numbers(m.group(2))
    ids = _numbers(m.group(3))
    if not set(ids) <= set(known):
        return None
    if len(ids) == 2 and _PLACE_WORD.search(m.string[: m.start()]):
        return None
    return ids


def cited(text: str, known: Collection[int]) -> set[int]:
    """The rule ids a text names: "rule 4", "rules 4, 7 and 12", or a bare "(4, 7)"."""
    return {i for m in _CITE.finditer(text) for i in _ids(m, known) or []}


def denial_at(text: str) -> int:
    """Where the clause's denial part starts (its length when it has none); bracketed words
    don't count."""
    plain = _BRACKET.sub(lambda m: " " * len(m.group()), text)
    found = _DENIAL.search(plain)
    return found.start() if found else len(text)


def _reports(head: str) -> bool:
    """The text's last result or keep word is a result word."""
    result = [m.end() for m in _RESULT.finditer(head)]
    keep = [m.end() for m in _KEEP.finditer(head)]
    return bool(result) and (not keep or result[-1] > keep[-1])


_GONE = "\x00"  # an emptied citation, until it is known to be one the clause can lose
_END = r"(?=\s*[.!?]?\s*$)"
_AIM = (
    r"(?:,\s*|\s+and\s+|\s+)(?:addressing|targeting|fixing|aiming\s+at|address|for|under"
    r"|in|toward|towards|to\s+(?:address|fix|target|correct|clear|help(?:\s+with)?))"
)
_LOOSE = re.compile(
    rf"\s*\(\s*{_GONE}\s*\)|\s*[;,]\s*{_GONE}{_END}|{_AIM}\s+(?:the\s+)?{_GONE}{_END}"
    rf"|^\s*{_GONE}\s*:\s*",
    re.IGNORECASE,
)
_MIN_WORDS = 3  # a claim cut shorter than this ("this targets") says nothing


@dataclass(frozen=True)
class Clause:
    text: str
    sep: str  # what joined it to the clause before ("" for a sentence's first)
    ids: frozenset[int]  # the rule ids it cites


def clauses(sentence: str, known: Collection[int]) -> list[Clause]:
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
    return [
        Clause(text, sep, frozenset(cited(text, known)))
        for text, sep in zip(texts, seps, strict=True)
    ]


def kept(
    clause: Clause, known: Collection[int], passes: Callable[[int], bool], fixed: set[int]
) -> str | None:
    """The clause as the card may show it, or None.

    A clause whose words before its denial report or keep nothing is all denial. Its denial part
    goes with the clause when it cites a fixed rule, speaks of fair play while
    12 is fixed, or cites nothing while the card fixes a rule its claim part does not name. In
    its claim part a rule after a result word must be fixed, any other must hold after; the
    others are taken out of their citations. Fair-play words with a result word claim 12."""
    text, start = clause.text, denial_at(clause.text)
    if not (_RESULT.search(text[:start]) or _KEEP.search(text[:start])):
        start = 0 if start < len(text) else start  # "rule 8 remains unresolved": all denial
    head, tail = text[:start], text[start:]
    if tail:
        denied = cited(tail, known)
        if denied & fixed or (_FAIRNESS.search(tail) and FAIRNESS_RULE_ID in fixed):
            return None
        if not denied and fixed - cited(head, known):
            return None
    dropped = False

    def keep(m: re.Match[str]) -> str:
        nonlocal dropped
        ids = _ids(m, known)
        if ids is None or m.start() >= start:
            return m.group(0)
        must_fix = _reports(text[: m.start()])
        left = [i for i in ids if (i in fixed if must_fix else passes(i))]
        if left == ids:
            return m.group(0)
        dropped = True
        if m.group(1):
            word = f"{m.group(1)[:4]}{'s' if len(left) > 1 else ''}"
            return f"{word} {_listed(left)}" if left else _GONE
        return f"({', '.join(str(i) for i in left)})" if left else f"({_GONE})"

    out = _LOOSE.sub("", _CITE.sub(keep, text))
    if _GONE in out or len(out.split()) < _MIN_WORDS:
        return None
    claim = out[: denial_at(out)]
    if dropped and _reports(claim) and not cited(claim, known):
        return None  # "fixes the missing X cover" is not true without its rule either
    if _FAIRNESS.search(claim):  # fair-play words claim rule 12 when they report or keep
        if _reports(claim) and FAIRNESS_RULE_ID not in fixed:
            return None
        if _KEEP.search(claim) and not passes(FAIRNESS_RULE_ID):
            return None
    return out


def _start(text: str, first: bool) -> str:
    text = text.strip()
    if not first and _NO_SUBJECT.match(text):
        text = "it " + text
    return text[:1].upper() + text[1:]


def checked(
    reason: str, known: Collection[int], passes: Callable[[int], bool], fixed: set[int]
) -> str:
    """The reason without what disagrees with the measured option; "" when nothing is left.

    `passes(id)`: the rule holds on the option (12: its play is fair). `fixed`: the rules that
    fail now and hold on the option: the card's chips and the suggest rules it clears."""
    sentences = [clauses(s, known) for s in _SENTENCE.split(reason.strip()) if s]
    out = []
    for parts in sentences:
        texts = [(c, kept(c, known, passes, fixed)) for c in parts]
        left = [(c, t) for c, t in texts if t is not None]
        if not left:
            continue
        (head, first), rest = left[0], left[1:]
        text = _start(first, head is parts[0]) + "".join(c.sep + t for c, t in rest)
        text = " ".join(text.split())
        if left[-1][0] is not parts[-1] or not text.endswith((".", "!", "?")):
            text = text.rstrip(" ,.;:!?") + "."
        out.append(text)
    return " ".join(out)
