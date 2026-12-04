"""The fix-round question and its progress events, exactly as the API sends them."""

from typing import Any, Literal, Self

from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.agent.state import MAX_FIX_ROUNDS
from app.layout import Layout

ROUND_KINDS = ("spawns", "objective", "obstacles", "structure")
SKIP = "skip"
STOP = "stop"
RETRY = "retry"
MIN_OPTIONS, MAX_OPTIONS = 1, 3

RoundKind = Literal["spawns", "objective", "obstacles", "structure"]
Problem = Literal["no_safe_change", "failed"]  # the round has no cards: skip, or try again
Phase = Literal["ideas", "testing", "retest"]


class _Model(BaseModel):
    model_config = ConfigDict(extra="forbid")


class SideResult(_Model):
    """Team A's win share with one side on each spawn; null when no bot round was decided."""

    a_win_rate: float | None = Field(ge=0, le=1)
    a_win_ci95: tuple[float, float] | None
    borderline: bool = False  # the likely range holds 45% or 55%; only for 4000 rounds per side


class FixAction(BaseModel):
    """One change; the other fields depend on the action."""

    model_config = ConfigDict(extra="allow")
    action: str


class Lane(_Model):
    """A line a card draws on its Now map: a rule's sight line or a walk to X."""

    rule: int
    kind: Literal["sight", "walk"]
    points: list[tuple[float, float]] = Field(min_length=2)
    options: list[str] = Field(min_length=1)  # the cards whose change clears the rule


class Today(_Model):
    """The bots' numbers on the map as it is now."""

    normal: SideResult
    swapped: SideResult
    spawn_a_win_rate: float | None = Field(ge=0, le=1)
    kills_near_x: float | None = Field(ge=0, le=1)


class FixOption(_Model):
    id: str
    label: str
    cost: float = Field(ge=0)
    actions: list[FixAction] = Field(min_length=1, max_length=3)
    before: Layout
    after: Layout
    normal: SideResult
    swapped: SideResult
    spawn_a_win_rate: float | None = Field(default=None, ge=0, le=1)  # over both, as `Today`'s
    kills_near_x: float | None = Field(ge=0, le=1)
    capped: bool = False  # the bots stopped at their tick budget
    rounds_played: int | None = None  # bot rounds per arrangement
    fixes: list[int]
    breaks: list[int] = []  # rules that pass now and fail after, must and suggest
    borderline: bool = False  # another playtest could flip the card's fair verdict
    spawn_a_likely: tuple[float, float] | None = None  # likely range of `spawn_a_win_rate`
    reason: str


class TriedIdea(_Model):
    """An idea the agent tried that made no card: the change and why, both in plain words."""

    idea: str
    code: str  # why, for tests and logs; the screen shows `reason`
    reason: str


class FixRoundAsk(_Model):
    """What the run waits on at the end of a fix round (the API adds `interrupt_id`)."""

    kind: Literal["fix_round"]
    round: int = Field(ge=1, le=MAX_FIX_ROUNDS)
    rounds: Literal[4]
    round_kind: RoundKind
    question: str
    escalation: str = Field(min_length=1)
    escalation_details: str = ""  # the same line with the numbers behind each rule
    failing: list[int]  # ids of the rules that still fail; 12 is the fairness goal
    problem: Problem | None
    options: list[FixOption]
    lanes: list[Lane] = []
    today: Today | None = None
    tried: list[TriedIdea] = []  # the first ideas that made no card; a round before this has none
    tried_more: int = Field(default=0, ge=0)  # ideas past the listed ones
    skip: Literal["skip"]
    stop: Literal["stop"]
    retry: Literal["retry"] | None
    sample: str | None = None  # set by stub rounds only: says the problem is made up

    @model_validator(mode="after")
    def _fits_the_round(self) -> Self:
        if self.round_kind != ROUND_KINDS[self.round - 1]:
            raise ValueError(f"round {self.round} is {ROUND_KINDS[self.round - 1]}")
        if self.problem:
            ok = not self.options
        else:
            ok = MIN_OPTIONS <= len(self.options) <= MAX_OPTIONS
        if not ok:
            raise ValueError("cards come with no problem, 1 to 3 of them; a problem has none")
        if (self.retry is not None) != (self.problem == "failed"):
            raise ValueError("retry is offered when the round failed, and only then")
        return self


class FenceOption(FixOption):
    actions: list[FixAction] = Field(min_length=1)  # the all-openings card has one per fence


class OpeningsAsk(_Model):
    """What the run waits on in the Openings step: a low fence per open gap, or keep them open."""

    kind: Literal["openings"]
    question: str
    escalation: str  # why a gap has no card; empty when every gap has one
    failing: list[int]
    problem: None
    # The all-openings card first, then up to 3 single ones.
    options: list[FenceOption] = Field(min_length=MIN_OPTIONS, max_length=MAX_OPTIONS + 1)
    lanes: list[Lane] = []
    today: Today | None = None
    skip: Literal["skip"]
    stop: None
    retry: None


class FixProgress(_Model):
    """A `progress` event of `propose_fixes`; fields that do not apply to the phase are null."""

    stage: Literal["propose_fixes"]
    progress: float = Field(ge=0, le=1)
    round: int = Field(ge=1, le=MAX_FIX_ROUNDS)
    rounds: Literal[4]
    round_kind: RoundKind
    phase: Phase
    option: int | None = Field(ge=1)
    options: int | None = Field(ge=1)
    bot_rounds_done: int | None = Field(ge=0)
    bot_rounds_total: int | None = Field(ge=1)
    line: str | None  # a new plain-words line of what the agent is doing; null when none


_QUESTIONS = {
    None: "Which fix do you approve?",
    "no_safe_change": "No safe change found in this round",
    "failed": "This round couldn't finish",
}


def fix_round_ask(round_no: int, found: dict[str, Any]) -> dict[str, Any]:
    """The interrupt payload of a fix round from what it found (`options`, `problem`,
    `escalation`, `failing`, and `lanes` and `today` when set), checked against the documented
    fields."""
    ask = FixRoundAsk(
        kind="fix_round",
        round=round_no,
        rounds=MAX_FIX_ROUNDS,
        round_kind=ROUND_KINDS[round_no - 1],
        question=found.get("question") or _QUESTIONS[found["problem"]],
        escalation=found["escalation"],
        escalation_details=found.get("escalation_details", ""),
        failing=found["failing"],
        problem=found["problem"],
        options=found["options"],
        lanes=found.get("lanes", []),
        today=found.get("today"),
        tried=found.get("tried", []),
        tried_more=found.get("tried_more", 0),
        skip=SKIP,
        stop=STOP,
        retry=RETRY if found["problem"] == "failed" else None,
        sample=found.get("sample"),
    )
    return ask.model_dump(mode="json")


def fix_progress(
    round_no: int, phase: Phase, progress: float, line: str | None = None, **where: int
) -> dict[str, Any]:
    """A `propose_fixes` progress event; `where` is `option`, `options`, `bot_rounds_*`."""
    event = FixProgress(
        stage="propose_fixes",
        progress=progress,
        round=round_no,
        rounds=MAX_FIX_ROUNDS,
        round_kind=ROUND_KINDS[round_no - 1],
        phase=phase,
        option=where.get("option"),
        options=where.get("options"),
        bot_rounds_done=where.get("bot_rounds_done"),
        bot_rounds_total=where.get("bot_rounds_total"),
        line=line,
    )
    return event.model_dump(mode="json")


OPENINGS_QUESTION = "Show the map's edge with a low fence?"


def openings_ask(found: dict[str, Any]) -> dict[str, Any]:
    """The Openings step's interrupt payload from `fence_cards`, checked like a fix round's."""
    ask = OpeningsAsk(
        kind="openings",
        question=OPENINGS_QUESTION,
        escalation=" ".join(found["notes"]),
        failing=found["failing"],
        problem=None,
        options=found["options"],
        lanes=found.get("lanes", []),
        today=found.get("today"),
        skip=SKIP,
        stop=None,
        retry=None,
    )
    return ask.model_dump(mode="json")
