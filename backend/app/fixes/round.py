"""One fix round: up to two proposer calls, the bots on every option, then the re-tested cards."""

from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field, replace
from typing import Any

from app.agent.fix_contract import MAX_OPTIONS, MIN_OPTIONS, Problem, fix_progress
from app.agent.playtest_stage import is_fair
from app.fixes import suggestion
from app.fixes.actions import EXTRA_ROUNDS
from app.fixes.answer import Proposal, RoundLimits
from app.fixes.cards import card, distinct, label, rules_of, trimmed
from app.fixes.describe import _action as action_text
from app.fixes.gap_cover import FILL_ROUND, fillers
from app.fixes.memo import CallMemo
from app.fixes.outcome import LAST_ROUND, FailingRule, Outcome, outcome_from_rules
from app.fixes.propose import ROUND_BUDGET_USD, LlmFor, Proposed, propose, round_spent, round_tag
from app.fixes.random_proposer import call_seed, draw_call
from app.fixes.rank import ROUNDS_PER_SIDE, BotProgress, BotRound, Option
from app.fixes.steps import bots_line, idea_line
from app.fixes.tried import Played, Tried, dropped, listed, reasoned, refused
from app.layout import Layout
from app.llm.cost import ledger_for
from app.rules.base import RuleResult, check
from app.settings import Settings, get_settings

CALLS = 2  # proposer calls per round; the second sees the first one's measured results
# Share of the round's progress bar each step spans: call 1's ideas, its testing, call 2's ideas,
# its testing, the re-test. A skipped call 2 jumps ahead, so progress only rises. The ideas span
# fills with the agent's tool calls used, up to this share of it (the answer comes after).
_IDEAS = ((0.0, 0.2), (0.4, 0.65))
_TESTING = ((0.2, 0.4), (0.65, 0.85))
_RETEST = (0.85, 1.0)
_TOOLS_SHARE = 0.9

Events = Callable[[dict[str, Any]], None]
REUSED = "Using the agent's earlier answer"
NOTHING_PLAYED = "No idea could be tested"


@dataclass(frozen=True)
class FixRound:
    """What a round found: the cards or the problem, the escalation, and its calls for the logs."""

    options: list[dict[str, Any]]  # the cards, best first, in the fix-round question's shape
    problem: Problem | None
    outcome: Outcome  # the current map's: goal, failing rules and the escalation message
    calls: list[Proposed] = field(default_factory=list)
    refusals: list[str] = field(default_factory=list)  # the answers' and validation's
    goal_met: bool = False  # an option met the goal on its first play; after call 1: no call 2
    stopped: str | None = None  # why a call ended without an answer
    tried: list[dict[str, str]] = field(default_factory=list)  # the agent's ideas that made no card
    tried_more: int = 0  # ideas past the listed ones
    question: str | None = None  # replaces the question's default words

    @property
    def cost_usd(self) -> float:
        return sum(c.cost_usd for c in self.calls)

    def found(self) -> dict[str, Any]:
        """What `propose_fixes` leaves for the question."""
        return {
            "options": self.options,
            "problem": self.problem,
            "escalation": self.outcome.summary,
            "escalation_details": self.outcome.message,
            "failing": self.outcome.failing_ids,
            "tried": self.tried,
            "tried_more": self.tried_more,
            **({"question": self.question} if self.question else {}),
        }


def _summary(actions: list[Any]) -> str:
    return "; ".join(action_text(a.model_dump(mode="json", exclude_none=True)) for a in actions)


def _measured(round_no: int, option: Option) -> dict[str, Any]:
    """An option with its results, as `describe_map` shows earlier proposals."""
    return {
        "round": round_no,
        "actions": [a.model_dump(mode="json", exclude_none=True) for a in option.actions],
        "check": [r.to_dict() for r in rules_of(option)],
        "playtest": {**option.playtest.to_dict(), "fair": is_fair(option.playtest)},
    }


def _as_played(bots: BotRound, number: int) -> Option | None:
    """The proposal as made, else its best version (the same layout may have been played
    already under another proposal's number)."""
    mine = [o for o in bots.ranked() if o.proposal == number]
    return next((o for o in mine if o.version == 0), mine[0] if mine else None)


def fills(round_no: int, bots: BotRound) -> bool:
    """Does code offer its gap fillers? Round 3 only, and not on a large map, where finding the
    gaps again takes seconds before the agent is asked."""
    return round_no == FILL_ROUND and not bots.large_map


def run_fix_round(
    run_id: str,
    round_no: int,
    layout: Layout | Mapping[str, Any],
    check_report: Mapping[str, Any] | None,
    playtest: Mapping[str, Any],
    *,
    on_event: Events | None = None,
    limits: RoundLimits | None = None,
    budget_usd: float = ROUND_BUDGET_USD,
    settings: Settings | None = None,
    llm_for: LlmFor | None = None,
    rounds_per_side: int = ROUNDS_PER_SIDE,
    workers: int | None = None,
    memo: CallMemo | None = None,
    try_no: int = 0,
    pass_no: int = 0,
    asked: Layout | Mapping[str, Any] | None = None,
    past_fixes: Sequence[str] = (),
    draw_seed: int | None = None,
) -> FixRound:
    """Call 1, bots; call 2 with call 1's results unless an option met the goal; re-test the best.

    `check_report` and `playtest` are the check and playtest stages' reports of `layout`
    (`check_report` None: checked here). `on_event` gets each `propose_fixes` progress event.
    `memo` keeps each answered call, and a call it already holds is not made again.
    `try_no`: the retries of this round so far; each try has its own budget, and so does each
    pass (`pass_no`: the edits saved so far). `asked`: the map the `outside` questions were asked
    on (`layout` by default). `past_fixes`: the memory's lines, shown in both calls."""
    before = layout if isinstance(layout, Layout) else Layout.model_validate(layout)
    if asked is not None and not isinstance(asked, Layout):
        asked = Layout.model_validate(asked)
    rules = [RuleResult(**r) for r in check_report["rules"]] if check_report else check(before)
    outcome = outcome_from_rules(rules, playtest, round_no - 1)
    aim, aim_text = None, ""
    if round_no in EXTRA_ROUNDS:  # the goal is met: the round aims at rule 8 and must keep the goal
        rule8 = next(r for r in rules if r.id == suggestion.AIM_RULE)
        line, details = suggestion.escalation(rule8.to_dict())
        aimed = FailingRule(
            rule8.id, rule8.name, rule8.value, rule8.threshold, rule8.unit, rule8.explanation
        )
        outcome = replace(outcome, failing_rules=[aimed], summary=line, message=details)
        aim, aim_text = suggestion.Aim(before, rules), suggestion.round_aim(rule8.to_dict())

    def emit(phase: str, progress: float, line: str | None = None, **where: int) -> None:
        if on_event:
            on_event(fix_progress(round_no, phase, round(progress, 3), line, **where))  # type: ignore[arg-type]

    def bots_progress(span: tuple[float, float]) -> Callable[[BotProgress], None]:
        def report(p: BotProgress) -> None:
            done = p.bot_rounds_done / p.bot_rounds_total
            emit(
                p.phase,
                span[0] + (span[1] - span[0]) * done,
                bots_line(p.phase, p.option, p.options, p.bot_rounds_done, p.bot_rounds_total),
                option=p.option,
                options=p.options,
                bot_rounds_done=p.bot_rounds_done,
                bot_rounds_total=p.bot_rounds_total,
            )

        return report

    calls: list[Proposed] = []
    refusals: list[str] = []
    earlier: list[dict[str, Any]] = []
    numbered: list[Proposal] = []  # the agent's, over both calls
    slots: list[Tried | Played] = []  # the agent's ideas in order: refused now, played ranked later
    stopped = None
    held: list[Exception] = []  # a stop met inside a model call, raised once the call is kept

    def agent_step(span: tuple[float, float]) -> Callable[[str, float], None]:
        def step(line: str, used: float) -> None:
            if held:
                return
            try:
                emit("ideas", span[0] + (span[1] - span[0]) * _TOOLS_SHARE * used, line)
            except Exception as err:  # raising here would drop an answer already paid for
                held.append(err)

        return step

    with BotRound(
        before,
        round_no,
        playtest,
        rules,
        rounds_per_side=rounds_per_side,
        workers=workers,
        asked=asked,
        aim=aim,
    ) as bots:
        bots.warm()
        # code's own fillers play first: one that keeps the goal on its re-test saves the agent
        filled = fillers(before, rules, asked) if fills(round_no, bots) else []
        start = _IDEAS[0][0]
        for acts in filled:
            emit("ideas", start, idea_line(acts, before))
        if filled:
            bots.test(filled, bots_progress((start, start)), exact=True)
        agent_from = bots.proposals  # the agent's proposals are numbered from here
        kept = bots.retest(bots_progress((start, start))) if bots.goal_met else []
        for n in range(CALLS):
            if kept:
                break
            emit("ideas", _IDEAS[n][0])
            got = memo.get(n) if memo and draw_seed is None else None
            if got:
                emit("ideas", _IDEAS[n][0], REUSED)
            if got is None and draw_seed is not None:
                got = draw_call(
                    before,
                    round_no,
                    seed=call_seed(draw_seed, round_no, n),
                    played={o.layout.model_dump_json() for o in bots.options},
                    before_results=rules,
                    asked=asked,
                    limits=limits,
                )
            got = got or propose(
                run_id,
                round_no,
                before,
                check=[r.to_dict() for r in rules],
                playtest=playtest,
                earlier=earlier,
                refused=refusals,
                limits=limits,
                budget_usd=budget_usd,
                settings=settings,
                llm_for=llm_for,
                try_no=try_no,
                pass_no=pass_no,
                asked=asked,
                past_fixes=past_fixes,
                aim=aim_text,
                on_step=agent_step(_IDEAS[n]),
            )
            if memo and draw_seed is None and got.stopped is None:  # a stopped call is asked again
                memo.put(n, got)
            if held:
                raise held[0]
            calls.append(got)
            if got.stopped:
                stopped = got.stopped
                break
            refusals += got.refusals
            first = bots.proposals
            numbered += got.proposals
            slots += [dropped(before, d) for d in got.dropped]
            for p in got.proposals:
                emit("ideas", _IDEAS[n][1], idea_line(p.actions, before))
            tested = bots.test([p.actions for p in got.proposals], bots_progress(_TESTING[n]))
            for i, (p, why) in enumerate(zip(got.proposals, tested, strict=True)):
                if why:
                    refusals.append(f"{_summary(p.actions)}: {why}")
                    error = bots.last_refused[i]
                    if error is not None:
                        slots.append(refused(before, p.actions, error))
                else:
                    slots.append(Played(first + i, label(before, p.actions)))
            if bots.goal_met_from(agent_from):
                break
            played = (_as_played(bots, first + i) for i in range(len(got.proposals)))
            earlier += [_measured(round_no, o) for o in played if o is not None]
        played_any = bool(bots.options)
        best = kept or (bots.retest(bots_progress(_RETEST)) if played_any else [])
    if not played_any:
        emit("ideas", 1.0, NOTHING_PLAYED)  # nothing was played: the ideas are all there is
    failing_now = outcome.failing_ids
    offered = trimmed(distinct(best, failing_now, rules), rules, failing_now)[:MAX_OPTIONS]
    cards = [
        card(i, o, before, failing_now, rules, playtest, round_no < LAST_ROUND)
        for i, o in enumerate(offered, 1)
    ]
    if aim:  # code's sentence with both of rule 8's numbers; a kept card breaks no rule
        for c, o in zip(cards, offered, strict=True):
            c["reason"] = aim.sentence(o.layout, rules_of(o))
    shown = len(cards) >= MIN_OPTIONS
    tries, more = listed(
        reasoned(before, slots, bots, {o.proposal for o in offered}, {o.proposal for o in best})
    )
    problem: Problem | None = None
    if not shown:
        spent = round_spent(
            ledger_for(run_id, settings or get_settings(), tag=round_tag(round_no, try_no, pass_no))
        )
        # A spent budget after options were played is a round that did its work: a retry would
        # pay for the same again. A failed request or no readable proposal can be tried again.
        done = (
            played_any and spent >= budget_usd
            if stopped
            else bool(numbered or refusals or (filled and not calls))
        )
        problem = "no_safe_change" if done else "failed"
    return FixRound(
        options=cards if shown else [],
        problem=problem,
        outcome=outcome,
        calls=calls,
        refusals=refusals,
        goal_met=bool(kept) or bots.goal_met_from(agent_from),
        stopped=stopped,
        tried=tries,
        tried_more=more,
        question=suggestion.NO_CARD if aim and problem == "no_safe_change" else None,
    )
