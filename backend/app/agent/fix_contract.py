"""The fix-round question and its progress events, exactly as the API sends them."""

from typing import Any, Literal, Self

from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.agent.state import MAX_FIX_ROUNDS
from app.fixes import suggestion
from app.fixes.actions import EXTRA_ROUNDS
from app.layout import Layout

ROUND_KINDS = ("spawns", "objective", "obstacles", "structure")
EXTRA_KIND = "suggestions"  # an extra round once the goal is met, for an open suggestion
SKIP = "skip"
STOP = "stop"
RETRY = "retry"
MIN_OPTIONS, MAX_OPTIONS = 1, 3
LAST_EXTRA = EXTRA_ROUNDS[-1]

RoundKind = Literal["spawns", "objective", "obstacles", "structure", "suggestions"]


def round_kind(round_no: int) -> RoundKind:
    return ROUND_KINDS[round_no - 1] if round_no <= MAX_FIX_ROUNDS else EXTRA_KIND  # type: ignore[return-value]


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
    options: list[str] = Field(min_length=1)  # the cards that clear the rule or move rule 11's gap
    # A walk only: its spawn, metres and seconds to X, and the map it is on (now, or after a card).
    spawn: Literal["A", "B"] | None = None
    length_m: float | None = None
    time_s: float | None = None
    phase: Literal["now", "after"] | None = None
    gap_pct: float | None = None  # a walk only: rule 11's percentage on that map, and its limit
    limit_pct: float | None = None
    clears: bool | None = None  # an "after" walk only: rule 11 passes on that card's map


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
    round: int = Field(ge=1, le=LAST_EXTRA)  # 5 and 6: the extra rounds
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
        if self.round_kind != round_kind(self.round):
            raise ValueError(f"round {self.round} is {round_kind(self.round)}")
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
    round: int = Field(ge=1, le=LAST_EXTRA)  # 5 and 6: the extra rounds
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
        round_kind=round_kind(round_no),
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
        round_kind=round_kind(round_no),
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


class OpenSuggestion(_Model):
    """A failing suggested rule the question lists, once, with a line per failing check."""

    rule: int
    name: str
    checks: list[str] = Field(min_length=1)  # one sentence per failing check
    aimed: bool  # the extra round aims at it


class TryOption(_Model):
    id: Literal["try"]
    label: str


class SuggestionsAsk(_Model):
    """Once the goal is met while rule 8 fails: try an extra round (`try`), or not (`skip`)."""

    kind: Literal["suggestions"]
    round: int  # the extra round a Yes runs: 5, then 6
    question: str
    body: str
    open: list[OpenSuggestion] = Field(min_length=1)
    hint: str
    extra: int = Field(ge=1, le=len(EXTRA_ROUNDS))  # the extra round this would be
    extras: int  # at most this many per pass
    failing: list[int]  # empty: the goal is met
    problem: None
    options: list[TryOption] = Field(min_length=1, max_length=1)
    skip: Literal["skip"]
    stop: None
    retry: None


def suggestions_ask(check_rules: list[dict[str, Any]], extra: int) -> dict[str, Any]:
    """The question that offers extra round `extra` (1 or 2), from the check's rule results."""
    listed = suggestion.open_rules(check_rules)
    ask = SuggestionsAsk(
        kind="suggestions",
        round=EXTRA_ROUNDS[extra - 1],
        question=suggestion.QUESTION,
        body=suggestion.body(len({r["rule"] for r in listed})),
        open=listed,
        hint=suggestion.hint(last=extra == len(EXTRA_ROUNDS)),
        extra=extra,
        extras=len(EXTRA_ROUNDS),
        failing=[],
        problem=None,
        options=[{"id": suggestion.TRY, "label": suggestion.TRY_LABEL}],
        skip=SKIP,
        stop=None,
        retry=None,
    )
    return ask.model_dump(mode="json")
