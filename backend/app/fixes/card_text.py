"""A card's text: code's sentence of the rules its chips show, never the agent's words."""

import sys
from collections.abc import Callable, Mapping, Sequence
from functools import cache
from typing import Any

from app.agent.playtest_stage import FAIR_BAND
from app.fixes.config import load_config
from app.fixes.outcome import FAIRNESS_RULE_ID, FAIRNESS_RULE_NAME, _percent
from app.rules.base import RuleResult, load_rules

Break = tuple[int, str]  # a rule id and its kind, "must" or "suggest"
IMPROVE_POINTS: float = load_config()["bots"]["improve_points"]
LATER = "Later rounds can do the rest."
NOTHING = "No failing rule gets clearly closer to passing."


def _n(value: float) -> str:
    return f"{round(value, 1) + 0.0:g}"


# Per rule: higher is better, and the words for (now, after, threshold); rules 2 and 10 have none.
_NUMBERS: dict[int, tuple[bool, Callable[[str, str, str], str]]] = {
    1: (True, lambda a, b, t: f"spawns {a} m → {b} m apart, needs {t} m"),
    3: (True, lambda a, b, t: f"{a} s → {b} s to a spot that sees a spawn, needs {t} s"),
    4: (True, lambda a, b, t: f"{a} → {b} covers near X, wants {t}"),
    5: (False, lambda a, b, t: f"{a} → {b} spawns see X"),
    6: (False, lambda a, b, t: f"the routes share {a} m → {b} m, limit {t} m"),
    7: (False, lambda a, b, t: f"longest open crossing {a} m → {b} m, limit {t} m"),
    8: (False, lambda a, b, t: f"longest sight line {a} m → {b} m, limit {t} m"),
    9: (False, lambda a, b, t: f"{a} → {b} narrow gaps"),
    11: (False, lambda a, b, t: f"timing gap {a}% → {b}%, limit {t}%"),
}
_COUNTS = {4, 5, 9}  # whole numbers


@cache
def rule_names() -> dict[int, str]:
    """The short name of each rule, as the Rules list shows it."""
    names = {i: getattr(sys.modules[fn.__module__], "NAME", "") for i, fn in load_rules().items()}
    return {**names, FAIRNESS_RULE_ID: FAIRNESS_RULE_NAME}


def breaks(
    before: Sequence[RuleResult],
    after: Sequence[RuleResult],
    failing_now: Sequence[int],
    fair: bool,
) -> list[Break]:
    """Every rule that passes now and fails after: must first, then suggestions, by id. Rule 12
    (the bots) is a must; it passes now when it is not in `failing_now`."""
    passing = {r.id for r in before if r.passed}
    found = [(r.id, r.kind) for r in after if r.id in passing and not r.passed]
    if not fair and FAIRNESS_RULE_ID not in failing_now:
        found.append((FAIRNESS_RULE_ID, "must"))
    return sorted(found, key=lambda b: (b[1] != "must", b[0]))


def _sentence(verb: str, words: list[str]) -> str:
    listed = words[0] if len(words) == 1 else f"{', '.join(words[:-1])} and {words[-1]}"
    return f"{verb} {'rule' if len(words) == 1 else 'rules'} {listed}."


def shown(fixes: Sequence[int], broken: Sequence[Break] = ()) -> str:
    """ "Fixes rule 12 (Bots say fair). Breaks rule 11 (Similar timing to X, suggestion)."; the
    sentence of a list that is empty is left out."""
    names = rule_names()
    fixed = [f"{i} ({names[i]})" if names.get(i) else str(i) for i in fixes]
    lost = []
    for i, kind in broken:
        kind = "suggestion" if kind == "suggest" else kind
        lost.append(f"{i} ({names[i]}, {kind})" if names.get(i) else f"{i} ({kind})")
    return " ".join(
        _sentence(verb, words) for verb, words in (("Fixes", fixed), ("Breaks", lost)) if words
    )


def _get(play: Any, key: str) -> Any:
    return play.get(key) if isinstance(play, Mapping) else getattr(play, key, None)


def _off_band(rate: float) -> float:
    """Points outside 45-55%; 0 inside."""
    return max(FAIR_BAND[0] - rate, rate - FAIR_BAND[1], 0.0) * 100


def _closer(now: float | None, after: float | None) -> bool:
    """Clearly fairer: into the band, or `IMPROVE_POINTS` nearer it (the bots vary a little)."""
    if now is None or after is None or _off_band(now) == 0:
        return False
    return _off_band(after) == 0 or _off_band(after) <= _off_band(now) - IMPROVE_POINTS + 1e-9


def _unevenness(rate: float | None) -> float:
    return 0.0 if rate is None else abs(rate - 0.5)


def _ahead(rate: float) -> tuple[str, str]:
    return ("A", _percent(rate)) if rate >= 0.5 else ("B", _percent(1 - rate))


def _fairer(today: Any, after: Any) -> str | None:
    """Rule 12's progress: the chip's number (over both while it is unfair), else an arrangement."""
    pooled = (_get(today, "spawn_a_win_rate"), _get(after, "spawn_a_win_rate"))
    lo, hi = (round(b * 100) for b in FAIR_BAND)
    fair = f"fair is {lo}-{hi}%"
    if _closer(*pooled):
        (was, a), (now, b) = _ahead(pooled[0]), _ahead(pooled[1])
        b = b if was == now else f"{now} wins {b}"
        return f"over both arrangements {was} wins {a} → {b}, {fair}"
    labels = {"normal": "as laid out", "swapped": "with sides swapped"}
    rates = {
        k: (_get(_get(today, k), "a_win_rate"), _get(_get(after, k), "a_win_rate")) for k in labels
    }
    for k in sorted(labels, key=lambda k: -_unevenness(rates[k][0])):
        if _closer(*rates[k]):
            a, b = (_percent(r) for r in rates[k])
            return f"{labels[k]}, team A wins {a} → {b}, {fair}"
    return None


def _rule_line(now: RuleResult, after: RuleResult | None) -> str | None:
    """A failing rule that passes after, or whose number moves toward passing; None otherwise."""
    if after is None:
        return None
    name, numbers, moved = rule_names().get(now.id), None, False
    if now.id in _NUMBERS and now.value is not None and after.value is not None:
        higher, words = _NUMBERS[now.id]
        shown_as = (lambda v: str(round(v))) if now.id in _COUNTS else _n
        a, b = shown_as(now.value), shown_as(after.value)
        numbers = words(a, b, "?" if now.threshold is None else shown_as(now.threshold))
        moved = float(b) > float(a) if higher else float(b) < float(a)
    said = f": {numbers}." if numbers else "."
    suggest = now.kind == "suggest"
    if after.passed:
        named = f" ({name})" if name else ""
        return f"Fixes {'suggestion' if suggest else 'rule'} {now.id}{named}{said}"
    if moved:
        named = ", ".join(filter(None, [name, "suggestion" if suggest else None]))
        return f"Improves rule {now.id}{f' ({named})' if named else ''}{said}"
    return None


def improves(
    before: Sequence[RuleResult],
    after: Sequence[RuleResult],
    today: Any,
    play: Any,
    failing_now: Sequence[int],
    more_rounds: bool = False,
) -> str:
    """What a card that fixes no rule improves: each failing rule that passes after or gets
    closer, musts and rule 12 first. `today` and `play` are the playtests now and after (a result
    or its report); without `today`, rule 12 says nothing."""
    after_by_id = {r.id: r for r in after}
    failing = sorted((r for r in before if not r.passed), key=lambda r: (r.kind != "must", r.id))

    def lines_of(musts: bool) -> list[str]:
        out = (_rule_line(r, after_by_id.get(r.id)) for r in failing if (r.kind == "must") == musts)
        return [line for line in out if line]

    lines = lines_of(musts=True)
    if FAIRNESS_RULE_ID in failing_now and today is not None and (bots := _fairer(today, play)):
        lines.append(f"Closer to fair (rule {FAIRNESS_RULE_ID}): {bots}.")
    lines += lines_of(musts=False)
    if not lines:
        return NOTHING
    return " ".join([*lines, LATER] if more_rounds else lines)
