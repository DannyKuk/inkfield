"""A card's reason checked against its measured option: no clause claims or denies a fix the
card does not show."""

import re
from collections.abc import Callable, Collection
from dataclasses import dataclass

from app.fixes.outcome import FAIRNESS_RULE_ID

_UNIT = r"(?:%|°|(?:c?m|km|s|metres?|meters?|seconds?|covers?|walls?|points?|pts|times|x)\b)"
_ID = rf"\d{{1,3}}(?!\d)(?!\.\d)(?!\s*{_UNIT})"
_LIST = rf"{_ID}(?:\s*(?:,\s*(?:and|or)?|and|or|&)\s*{_ID})*"
_RULES = re.compile(rf"\b(rules?)\s+({_LIST})", re.IGNORECASE)
_BARE = re.compile(rf"\(\s*({_LIST})\s*\)")  # "(4, 7, 12)": a citation only if all are rule ids
_NEGATIVE = re.compile(
    r"\b(?:not|no|never|nor|neither|cannot|can't|can’t|won't|won’t|doesn't|doesn’t|don't"
    r"|don’t|isn't|isn’t|unlikely|alone|unresolved|unfixed|remains?|still\s+fails?"
    r"|leaves?\b.*\bfailing|still\s+needs?|only\s+an?|limited|partial|partially|insufficient"
    r"|fails?\s+to)\b",
    re.IGNORECASE,
)
_BRACKET = re.compile(r"\([^)]*\)")  # a rule name in brackets ("Spawns can't see") is no doubt
# Words that report a result: once the rules they name are taken out, the claim is not true.
_RESULT = re.compile(
    r"\b(?:fix(?:es|ed|ing)?|resolv(?:es|ed|ing)|produc(?:es|ed|ing)|balanced|clear(?:s|ed)"
    r"|meets?|met|pass(?:es|ed)|solv(?:es|ed)|brings?\b.*\bwithin)\b",
    re.IGNORECASE,
)
_FAIRNESS = re.compile(
    r"\b(?:fair|fairness|unfair|one-sided|(?<!timing )(?<!arrival )imbalance"
    r"|balance\s+(?:the\s+)?(?:sides|teams|fights?|play)"
    r"|win[- ](?:rates?|shares?|skew|split|balance|advantage))\b",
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


def _listed(ids: list[int]) -> str:
    words = [str(i) for i in ids]
    return words[0] if len(words) == 1 else f"{', '.join(words[:-1])} and {words[-1]}"


def cited(text: str, known: Collection[int]) -> set[int]:
    """The rule ids a text names: "rule 4", "rules 4, 7 and 12", or a bare "(4, 7)"."""
    found = {i for m in _RULES.finditer(text) for i in _numbers(m.group(2))}
    for m in _BARE.finditer(text):
        if set(bare := _numbers(m.group(1))) <= set(known):
            found |= set(bare)
    return found


_GONE = "\x00"  # an emptied citation, until it is known to be one the clause can lose
_END = r"(?=\s*[.!?]?\s*$)"
_AIM = (
    r"(?:,\s*|\s+and\s+|\s+)(?:addressing|targeting|fixing|aiming\s+at|address|fix|for|under"
    r"|in|toward|towards|to\s+(?:address|fix|target|correct|clear|help(?:\s+with)?))"
)
_LOOSE = re.compile(
    rf"\s*\(\s*{_GONE}\s*\)|\s*[;,]\s*{_GONE}{_END}|{_AIM}\s+(?:the\s+)?{_GONE}{_END}"
    rf"|^\s*{_GONE}\s*:\s*",
    re.IGNORECASE,
)
_MIN_WORDS = 3  # a claim cut shorter than this ("this targets") says nothing


def _without(text: str, drop: set[int], known: Collection[int]) -> str | None:
    """`text` with the ids in `drop` taken out of its citations. A citation left empty goes when
    the clause reads without it (a bracket, a "; rule 7" tail, a "Rule 11:" head, an aim at the
    end: "to address rule 4"); else the clause goes (None). It goes too when what is left still
    reports a result, or speaks of fair play with rule 12 taken out."""

    def rules(m: re.Match[str]) -> str:
        ids = _numbers(m.group(2))
        left = [i for i in ids if i not in drop]
        if left == ids:
            return m.group(0)
        if not left:
            return _GONE
        return f"{m.group(1)[:4]}{'s' if len(left) > 1 else ''} {_listed(left)}"

    def bare(m: re.Match[str]) -> str:
        ids = _numbers(m.group(1))
        if not set(ids) <= set(known) or not set(ids) & drop:
            return m.group(0)
        left = [i for i in ids if i not in drop]
        return f"({', '.join(str(i) for i in left)})" if left else f"({_GONE})"

    out = _LOOSE.sub("", _BARE.sub(bare, _RULES.sub(rules, text)))
    if _GONE in out or len(out.split()) < _MIN_WORDS:
        return None
    if drop and not cited(out, known) and _RESULT.search(out):
        return None  # "produced a fair playtest" stays false without its "(rule 12)"
    if FAIRNESS_RULE_ID in drop and _FAIRNESS.search(out):
        return None
    return out


@dataclass(frozen=True)
class Clause:
    text: str
    sep: str  # what joined it to the clause before ("" for a sentence's first)
    ids: frozenset[int]  # the rule ids it cites
    negative: bool  # it doubts or denies
    fairness: bool  # it speaks of fair play or the sides' balance without citing rule 12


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
    out = []
    for text, sep in zip(texts, seps, strict=True):
        ids = frozenset(cited(text, known))
        fair = FAIRNESS_RULE_ID not in ids and bool(_FAIRNESS.search(text))
        negative = bool(_NEGATIVE.search(_BRACKET.sub("", text)))
        out.append(Clause(text, sep, ids, negative, fair))
    return out


def kept(
    clause: Clause,
    known: Collection[int],
    passes: Callable[[int], bool],
    fixed: set[int],
) -> str | None:
    """The clause as the card may show it, or None.

    A claim keeps only the cited rules that hold after. A denial goes when a rule it cites is
    fixed, when it speaks of fair play and rule 12 is fixed, and, citing no rule, when the card
    fixes any rule (its words may name one)."""
    if not clause.negative:
        return _without(clause.text, {i for i in clause.ids if not passes(i)}, known)
    if clause.ids & fixed or (clause.fairness and FAIRNESS_RULE_ID in fixed):
        return None
    return None if not clause.ids and fixed else clause.text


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
