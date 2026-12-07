"""The fix stages: a fix round, the approved option's layout, and the Openings step's cards."""

import logging
from collections.abc import Mapping, Sequence
from typing import Any

from app.agent import check_stage
from app.fixes import fences
from app.fixes.actions import ActionRefused, apply_actions, parse_actions
from app.fixes.memo import memo_for
from app.fixes.propose import ROUND_BUDGET_USD, LlmFor
from app.fixes.rank import ROUNDS_PER_SIDE
from app.fixes.round import Events, run_fix_round
from app.layout import Layout
from app.llm.factory import make_llm
from app.rules.base import RuleResult
from app.settings import Settings

log = logging.getLogger(__name__)

BOT_ROUNDS_PER_SIDE = ROUNDS_PER_SIDE  # per option played; tests lower it
WORKERS: int | None = None  # the bots' processes; None: the bots' default


class RoundStopped(Exception):
    """The run was cancelled: the round ends at its next progress step."""


def luna(settings: Settings) -> LlmFor:
    """The proposer's model, its calls on the ledger it is given. Tests replace this."""
    return lambda ledger: make_llm(settings, ledger=ledger)


def propose_round(
    run_id: str,
    round_no: int,
    layout: dict[str, Any],
    check: Mapping[str, Any],
    playtest: Mapping[str, Any],
    retries: int,
    on_event: Events,
    settings: Settings,
    pass_no: int = 0,
    asked: dict[str, Any] | None = None,
    past_fixes: Sequence[str] = (),
) -> tuple[dict[str, Any], float]:
    """What the round found (the question's fields; each card has its actions and `after`) and
    its model spend. Answered calls are kept per pass (`pass_no`: edits saved so far) and try
    (`retries` so far), so a rerun reuses them. `asked`: the map as read, where the `outside`
    questions were asked. `past_fixes`: the memory's lines for the prompt."""
    drawn = settings.fix_rounds == "random"  # no model: the changes are drawn, nothing is kept
    found = run_fix_round(
        run_id,
        round_no,
        layout,
        check,
        playtest,
        on_event=on_event,
        settings=settings,
        budget_usd=settings.fix_round_usd or ROUND_BUDGET_USD,
        llm_for=luna(settings),
        rounds_per_side=BOT_ROUNDS_PER_SIDE,
        workers=WORKERS,
        memo=None if drawn else memo_for(run_id, round_no, retries, settings, pass_no),
        draw_seed=settings.fix_random_seed if drawn else None,
        try_no=retries,
        pass_no=pass_no,
        asked=asked,
        past_fixes=past_fixes,
    )
    return found.found(), found.cost_usd


def openings_round(
    layout: dict[str, Any], check: Mapping[str, Any], playtest: Mapping[str, Any], bots: bool
) -> dict[str, Any]:
    """The Openings step's cards; `bots` False (the stub mode) shows the current playtest."""
    before = Layout.model_validate(layout)
    rules = [RuleResult(**r) for r in check["rules"]]
    play = (
        fences.bot_play(
            before, playtest, rules, rounds_per_side=BOT_ROUNDS_PER_SIDE, workers=WORKERS
        )
        if bots
        else fences.no_bots(playtest, lambda lay: check_stage.check_layout(lay))
    )
    return fences.fence_cards(before, check, playtest, play, with_all=True)


def applied(layout: dict[str, Any], round_no: int, option: Mapping[str, Any]) -> dict[str, Any]:
    """The option's actions done on `layout`; if that is not the `after` the user approved (the
    code changed while the run waited), the approved `after` is kept and the gap logged."""
    after = Layout.model_validate(option["after"]).model_dump(mode="json")
    try:
        actions = parse_actions(round_no, option["actions"])
        done = apply_actions(Layout.model_validate(layout), round_no, actions)
    except ActionRefused as error:
        log.warning("option %s no longer applies (%s): kept as approved", option["id"], error)
        return after
    if (new := done.model_dump(mode="json")) != after:
        log.warning("option %s now gives another layout: kept as approved", option["id"])
        return after
    return new
