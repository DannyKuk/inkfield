"""Extra rounds for an open suggestion (rule 8): the keep rule, the ranking tier, the texts."""

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from typing import Any, Literal

from app.agent.playtest_stage import is_borderline, is_fair
from app.fixes.actions import EXTRA_ROUNDS
from app.fixes.config import load_config
from app.layout import Layout
from app.rules.base import RuleContext, RuleResult
from app.rules.config import load_config as load_rules_config
from app.rules.duel import duel
from app.rules.rule_sightlines import NAME

AIM_RULE = 8  # the one suggestion that starts an extra round, for now
_CFG = load_config()["suggestions"]
MAX_EXTRA = len(EXTRA_ROUNDS)
SHORTER_M: float = _CFG["shorter_m"]
VIEW_SHARE: float = _CFG["view_share"]
VIEW_MAX_M: float = _CFG["view_max_m"]
_SIGHT = load_rules_config()["sightlines"]
LINE_LIMIT_M: float = _SIGHT["max_line_m"]
VIEW_LIMIT_M: float = _SIGHT["duel"]["max_view_m"]
_EPS = 1e-9

TRY = "try"  # the question's Yes; its No is the usual skip
Verdict = Literal["fixed", "better"]
TIERS: dict[Verdict | None, int] = {"fixed": 0, "better": 1, None: 2}


@dataclass(frozen=True)
class Sight:
    """Rule 8's two numbers: the longest line along a walk, and the duel's view across X."""

    line_m: float | None  # None when rule 8 could not measure it
    view_m: float | None


Step = Literal["kept", "fixed", "better", "same"]


def _check(before: float | None, after: float | None, limit: float, better: bool) -> Step | None:
    """One check: still passing, fixed, clearly better, failing but no worse, or None."""
    if after is None:
        return None
    passes = after <= limit + _EPS
    if before is None or before <= limit + _EPS:
        return "kept" if passes else None  # a check that passed must still pass
    if passes:
        return "fixed"
    if better:
        return "better"
    return "same" if after <= before + _EPS else None


def verdict(before: Sight, after: Sight) -> Verdict | None:
    """Fixed: both checks pass. Better: a failing check passes or is clearly better (the line
    `SHORTER_M` shorter; the view at most `VIEW_SHARE` of before and `VIEW_MAX_M`), the other gets
    no worse, and a passing check still passes. None otherwise."""
    shorter = (
        before.line_m is not None
        and after.line_m is not None
        and after.line_m <= before.line_m - SHORTER_M + _EPS
    )
    narrower = (
        before.view_m is not None
        and after.view_m is not None
        and after.view_m <= before.view_m * VIEW_SHARE + _EPS
        and after.view_m <= VIEW_MAX_M + _EPS
    )
    line = _check(before.line_m, after.line_m, LINE_LIMIT_M, shorter)
    view = _check(before.view_m, after.view_m, VIEW_LIMIT_M, narrower)
    if line is None or view is None:
        return None
    if {line, view} <= {"kept", "fixed"}:
        return "fixed"
    return "better" if {line, view} & {"fixed", "better"} else None


def keeps(
    before: Sight,
    after: Sight,
    *,
    failing_musts: int,
    fair: bool,
    borderline: bool,
    broken: Iterable[int] = (),
) -> Verdict | None:
    """The keep rule: no failing must, a fair play that isn't borderline, no suggestion that
    passed now failing, and rule 8 fixed or clearly better. On a first play `borderline` is False:
    the label needs the re-test's rounds."""
    if failing_musts or not fair or borderline or any(True for _ in broken):
        return None
    return verdict(before, after)


def sight_of(layout: Layout, rules: Sequence[RuleResult]) -> Sight:
    """Rule 8's numbers on `layout`: the line from its result, the duel measured here."""
    rule = next((r for r in rules if r.id == AIM_RULE), None)
    view = duel(RuleContext(layout), _SIGHT["duel"]).value
    return Sight(rule.value if rule else None, view)


def failing(rules: Sequence[RuleResult] | Sequence[Mapping[str, Any]]) -> bool:
    """Does rule 8 fail? `rules` as results or as the check report keeps them."""
    for r in rules:
        rule_id, passed = (r["id"], r["passed"]) if isinstance(r, Mapping) else (r.id, r.passed)
        if rule_id == AIM_RULE:
            return not passed
    return False


class Aim:
    """An extra round's target on `before`: judges each played option against the keep rule."""

    def __init__(self, before: Layout, before_rules: Sequence[RuleResult]):
        self.sight = sight_of(before, before_rules)
        self._passing = {r.id for r in before_rules if r.kind == "suggest" and r.passed}
        self._sights: dict[str, Sight] = {}

    def sight_after(self, layout: Layout, rules: Sequence[RuleResult]) -> Sight:
        key = layout.model_dump_json()
        if key not in self._sights:
            self._sights[key] = sight_of(layout, rules)
        return self._sights[key]

    def judge(
        self,
        layout: Layout,
        rules: Sequence[RuleResult],
        failing_musts: int,
        play: Any,
        retest: bool,
    ) -> Verdict | None:
        """The keep rule on one play; the duel is measured only when the cheap checks pass."""
        broken = [r.id for r in rules if r.id in self._passing and not r.passed]
        fair, borderline = is_fair(play), retest and is_borderline(play)
        if failing_musts or not fair or borderline or broken:
            return None
        after = self.sight_after(layout, rules)
        return keeps(self.sight, after, failing_musts=0, fair=True, borderline=False)

    def sentence(self, layout: Layout, rules: Sequence[RuleResult]) -> str:
        """The card's text: "Fixes suggestion 8 (...): longest sight line 47.6 m → 39.6 m, ..."."""
        after = self.sight_after(layout, rules)
        clauses = []
        if self.sight.line_m is not None and self.sight.line_m > LINE_LIMIT_M + _EPS:
            clauses.append(
                f"longest sight line {_n(self.sight.line_m)} m → {_n(after.line_m)} m, "
                f"limit {_n(LINE_LIMIT_M)} m"
            )
        if self.sight.view_m is not None and self.sight.view_m > VIEW_LIMIT_M + _EPS:
            clauses.append(
                f"far duel across X: {_n(self.sight.view_m)} m → {_n(after.view_m)} m of walk "
                f"in view, limit {_n(VIEW_LIMIT_M)} m"
            )
        fixed = verdict(self.sight, after) == "fixed"
        head = (
            f"Fixes suggestion {AIM_RULE} ({NAME})"
            if fixed
            else f"Improves rule {AIM_RULE} ({NAME}, suggestion)"
        )
        return f"{head}: {'; '.join(clauses)}." if clauses else f"{head}."


def _n(value: float | None) -> str:
    return "?" if value is None else f"{round(value, 1) + 0.0:g}"


def _sentences(text: str) -> list[str]:
    return [s.strip().rstrip(".") for s in text.split(". ") if s.strip()]


def checks(rule: Mapping[str, Any]) -> list[str]:
    """Rule 8's failing checks, one sentence each: its explanation holds only the failing ones,
    the long line's in one sentence, first."""
    said = _sentences(rule.get("explanation") or "")
    if not said:
        return []
    value, limit = rule.get("value"), rule.get("threshold")
    line_fails = value is not None and limit is not None and value > limit + _EPS
    return said[:2] if line_fails and len(said) > 1 else said[:1]


def open_rules(check_rules: Sequence[Mapping[str, Any]]) -> list[dict[str, Any]]:
    """The failing suggestions for the question, rule 8 first: `{rule, name, checks, aimed}`, one
    entry per rule with a sentence for each of its failing checks."""
    found = [r for r in check_rules if r.get("kind") == "suggest" and not r.get("passed")]
    found.sort(key=lambda r: (r["id"] != AIM_RULE, r["id"]))
    out = []
    for r in found:
        if r["id"] == AIM_RULE:
            texts = checks(r) or [r["name"]]
        else:
            texts = (_sentences(r.get("explanation") or "") or [r["name"]])[:1]
        out.append(
            {
                "rule": r["id"],
                "name": r["name"],
                "checks": [f"{t}." for t in texts],
                "aimed": r["id"] == AIM_RULE,
            }
        )
    return out


QUESTION = "Try another fix round?"
TRY_LABEL = "Try another round"
LAST = "This is the last extra round."


def body(count: int) -> str:
    """The line above the list of open suggestions."""
    which = "a suggested rule is" if count == 1 else "some suggested rules are"
    return f"All must rules are fixed and the bots say fair, but {which} still open:"


def hint(last: bool) -> str:
    """Time, cost and what may happen, under the list."""
    most = f"${load_config()['budget']['round_usd']:.2f}"
    parts = [
        f"Another round takes about 100 s and usually costs under $0.01 (at most {most}).",
        "It may change cover and walls together, and it may find nothing:",
        "a change must keep every must rule and a clearly fair play.",
        "Nothing changes until you approve a card.",
    ]
    return " ".join([*parts, LAST] if last else parts)


NO_CARD = f"No change fixed rule {AIM_RULE} and kept every must rule and a clearly fair play"


def escalation(rule: Mapping[str, Any]) -> tuple[str, str]:
    """The extra round's line and its details: the aim, then the rule's full explanation."""
    said = "; ".join(s[:1].lower() + s[1:] for s in checks(rule)) or rule["name"]
    line = f"The goal is met. This round aims at suggestion {AIM_RULE} ({rule['name']}): {said}."
    return line, rule.get("explanation") or line


def round_aim(rule: Mapping[str, Any]) -> str:
    """The aim for the prompt's round section: the rule and its failing checks."""
    said = " ".join(f"{s}." for s in checks(rule))
    return f"{AIM_RULE}. {rule['name']}: {said}".strip()
