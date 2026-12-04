"""A card's text: code's sentence of the rules its chips show, never the agent's words."""

import sys
from collections.abc import Sequence
from functools import cache

from app.fixes.outcome import FAIRNESS_RULE_ID, FAIRNESS_RULE_NAME
from app.rules.base import RuleResult, load_rules

Break = tuple[int, str]  # a rule id and its kind, "must" or "suggest"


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
