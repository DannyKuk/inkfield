"""A card's text: code's sentence of the rules its chips show, never the agent's words."""

import sys
from collections.abc import Sequence
from functools import cache

from app.fixes.outcome import FAIRNESS_RULE_ID, FAIRNESS_RULE_NAME
from app.rules.base import load_rules


@cache
def rule_names() -> dict[int, str]:
    """The short name of each rule, as the Rules list shows it."""
    names = {i: getattr(sys.modules[fn.__module__], "NAME", "") for i, fn in load_rules().items()}
    return {**names, FAIRNESS_RULE_ID: FAIRNESS_RULE_NAME}


def shown(fixes: Sequence[int]) -> str:
    """ "Fixes rule 12 (Bots say fair).", "Fixes rules 1 (A), 2 (B) and 5 (C)."; "" for none."""
    if not fixes:
        return ""
    names = rule_names()
    words = [f"{i} ({names[i]})" if names.get(i) else str(i) for i in fixes]
    listed = words[0] if len(words) == 1 else f"{', '.join(words[:-1])} and {words[-1]}"
    return f"Fixes {'rule' if len(fixes) == 1 else 'rules'} {listed}."
