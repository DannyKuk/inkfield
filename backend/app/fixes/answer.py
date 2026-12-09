"""The proposer's prompt, its strict answer schema per round, and the check of every proposal."""

import json
import re
import sys
import unicodedata
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field
from functools import cache
from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Field, WithJsonSchema, create_model

from app.agent.playtest_stage import FAIR_BAND
from app.fixes.actions import (
    EXTRA_ROUNDS,
    MAX_ACTIONS,
    ROUND_KINDS,
    ActionRefused,
    FixAction,
    check_round,
    parse_actions,
    read_actions,
    settle_cuts,
    settle_new_walls,
)
from app.fixes.config import load_config
from app.fixes.describe import _action as action_text
from app.fixes.outcome import FAIRNESS_RULE_ID, ROUNDS
from app.fixes.overlap import trim_new_walls
from app.layout import Layout
from app.prompts import load_prompt, prompt_sections
from app.rules.base import load_rules
from app.rules.grid import WALL_THICKNESS_M

PROPOSALS = 3
REASON_CHARS = 160  # cap on the reason as recorded (never shown on a card)
DIAGNOSIS_CHARS = 240
NOTE_CHARS = 240
MAX_REFUSED = 12  # refusals passed back to the model
_CONFIG = load_config()
_MOVES = ("move_spawn", "move_objective", "move_cover")


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class XY(_Strict):
    x: float
    y: float


class Extent(_Strict):
    width: float = Field(description="along x, metres")
    depth: float = Field(description="along y, metres")


# Each action kind's parameters, named as `parse_actions` reads them.
FIELDS: dict[str, tuple[str, ...]] = {
    "move_spawn": ("spawn", "to"),
    "move_objective": ("to",),
    "add_cover": ("points", "centre", "size", "height"),
    "move_cover": ("index", "by"),
    "resize_cover": ("index", "factor"),
    "set_cover_height": ("index", "height"),
    "add_wall": ("a", "b"),
    "shorten_wall": ("index", "end", "by_m"),
    "open_gap": ("index", "at_m", "width_m"),
    "remove_cover": ("index",),
    "remove_wall": ("index",),
}
_TYPES: dict[str, tuple[Any, str]] = {
    "spawn": (Literal["a", "b"], "which spawn"),
    "to": (XY, "the new point"),
    "points": (list[XY], "the new cover's corners in order; or give centre and size"),
    "centre": (XY, "the new cover's centre"),
    "size": (Extent, "the new cover's size"),
    "height": (Literal["low", "full"], "cover height"),
    "index": (int, "the cover's or wall's index in the map's list"),
    "by": (XY, "how far to move it, metres in x and y"),
    "factor": (float, "scale around its centre; below 1 shrinks"),
    "a": (XY, "one end of the new wall"),
    "b": (XY, "the other end"),
    "end": (Literal["a", "b"], "which end of the wall moves in"),
    "by_m": (float, "how many metres shorter"),
    "at_m": (float, "the gap's centre, metres along the wall from its end a"),
    "width_m": (float, "the gap's width in metres"),
}


def _enum(kind: str, values: list[Any]) -> Any:
    return WithJsonSchema({"type": kind, "enum": values})


def known_rule_ids() -> list[int]:
    return sorted({*load_rules(), FAIRNESS_RULE_ID})


@cache
def answer_schema(round_no: int) -> type[BaseModel]:
    """A round's strict answer model: one action shape, every field required, null if unused."""
    kinds = ROUND_KINDS[round_no]
    used = [f for f in _TYPES if any(f in FIELDS[k] for k in kinds)]
    fields: dict[str, Any] = {"action": (Annotated[str, _enum("string", list(kinds))], ...)}
    for name in used:
        typ, doc = _TYPES[name]
        users = ", ".join(k for k in kinds if name in FIELDS[k])
        fields[name] = (typ | None, Field(description=f"{users}: {doc}; else null"))
    action = create_model(f"Round{round_no}Action", __base__=_Strict, **fields)
    rule_id = Annotated[int, _enum("integer", known_rule_ids())]
    proposal = create_model(
        f"Round{round_no}Proposal",
        __base__=_Strict,
        reason=(str, Field(description="one line, plain words, cites the rule ids")),
        rule_ids=(list[rule_id], Field(min_length=1)),
        actions=(list[action], Field(min_length=1, max_length=MAX_ACTIONS)),
    )
    return create_model(
        f"Round{round_no}Answer",
        __base__=_Strict,
        diagnosis=(str, Field(description="one sentence")),
        proposals=(list[proposal], Field(min_length=PROPOSALS, max_length=PROPOSALS)),
    )


# --- The check -------------------------------------------------------------------------------


@dataclass(frozen=True)
class Proposal:
    actions: list[FixAction]
    rule_ids: list[int]
    reason: str  # one line, capped, cites its rule ids


@dataclass(frozen=True)
class Dropped:
    """A proposal read as actions and then dropped, for the list of ideas tried."""

    actions: list[FixAction]
    code: str
    plain: str | None


@dataclass(frozen=True)
class CheckedAnswer:
    diagnosis: str
    proposals: list[Proposal]
    refusals: list[str]  # dropped proposals and rule ids: the next call must not repeat them
    notes: list[str]  # the rest (replaced reasons, proposal count, duplicates), for the logs
    dropped: list[Dropped] = field(default_factory=list)  # read as actions, then refused


def one_line(value: Any, cap: int) -> str:
    """Model text made safe to show: one line, no control characters, at most `cap` chars."""
    if not isinstance(value, str):
        return ""
    text = "".join(" " if unicodedata.category(ch)[0] == "C" else ch for ch in value)
    text = " ".join(text.split())
    if len(text) <= cap:
        return text
    cut = text[: cap - 3]
    space = cut.rfind(" ")
    return (cut[:space] if space > cap // 2 else cut).rstrip() + "..."


def _plain(value: Any) -> Any:
    """Answer shapes to what `parse_actions` reads: {x, y} -> [x, y], {width, depth} -> [w, d]."""
    if isinstance(value, dict):
        if value.keys() == {"x", "y"}:
            return [value["x"], value["y"]]
        if value.keys() == {"width", "depth"}:
            return [value["width"], value["depth"]]
    if isinstance(value, list):
        return [_plain(v) for v in value]
    return value


def plain_action(action: Any) -> Any:
    """An action in the answer's shape (objects for points, null for unused fields) as
    `parse_actions` reads it; the list shape passes through unchanged."""
    if not isinstance(action, dict):
        return action
    return {key: _plain(v) for key, v in action.items() if v is not None}


def _is_int(value: Any) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def _show(value: Any) -> str:
    try:
        return one_line(json.dumps(value, default=str)[:20], 20)
    except ValueError, RecursionError:  # a huge int or deep nesting
        return "?"


def _shown(values: list[Any]) -> str:
    return ", ".join(_show(v) for v in values[:3])


# A number after "rule(s)" is an id unless a unit follows it ("rule 2, 16 m further").
_UNIT = r"(?:%|°|(?:c?m|km|s|metres?|meters?|seconds?|covers?|walls?|points?|pts|times)\b)"
_ID = rf"\d{{1,6}}(?!\d)(?!\.\d)(?!\s*{_UNIT})"
_CITED = re.compile(rf"\brules?\s+({_ID}(?:\s*(?:,|and|or|&)\s*{_ID})*)", re.IGNORECASE)


def _cited(text: str) -> set[int]:
    return {int(n) for m in _CITED.finditer(text) for n in re.findall(r"\d+", m.group(1))}


@cache
def _rule_names() -> dict[int, str]:
    names = {i: getattr(sys.modules[fn.__module__], "NAME", "") for i, fn in load_rules().items()}
    lo, hi = (round(b * 100) for b in FAIR_BAND)
    return {**names, FAIRNESS_RULE_ID: f"Fair playtest: team A wins {lo}-{hi}%"}


def _made_reason(ids: list[int]) -> str:
    named = [f"rule {i} ({_rule_names().get(i, '')})" for i in ids]
    return one_line("Aims at " + ", ".join(named), REASON_CHARS)


def _with_ids(reason: str, ids: list[int]) -> str:
    """The reason with its rule ids appended, for a reason that names none."""
    tail = f" ({'rule' if len(ids) == 1 else 'rules'} {', '.join(str(i) for i in ids)})"
    return one_line(reason, REASON_CHARS - len(tail)) + tail


def _summary(actions: Any) -> str:
    """The proposal's actions as short code-made text, so a refusal says which fix it was."""
    items = actions if isinstance(actions, list) else []
    return "; ".join(action_text(a) for a in items[:MAX_ACTIONS]) or "no actions"


def _dropped(raw: Any, typed: list[FixAction] | None, err: ActionRefused) -> list[Dropped]:
    """The refused proposal for the list of ideas tried; none when its actions can't be read."""
    try:
        return [Dropped(typed or read_actions(raw), err.code, err.plain)]
    except ActionRefused:
        return []


@dataclass
class _Log:
    refusals: list[str] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)
    dropped: list[Dropped] = field(default_factory=list)


def _check_proposal(
    n: int, raw: Any, round_no: int, layout: Layout, known: set[int], log: _Log
) -> Proposal | None:
    if not isinstance(raw, dict):
        log.notes.append(f"proposal {n}: not an object")
        return None
    actions = raw.get("actions")
    if isinstance(actions, list):
        actions = [plain_action(a) for a in actions]
    fix = f"proposal {n} ({_summary(actions)})"
    typed = None
    try:
        cuts = settle_cuts(layout, parse_actions(round_no, actions))
        typed = trim_new_walls(layout, settle_new_walls(layout, cuts))
        check_round(layout, round_no, typed, drawn=cuts)
    except ActionRefused as err:
        log.refusals.append(f"{fix}: {err}")
        log.dropped += _dropped(actions, typed, err)
        return None
    items = raw.get("rule_ids") if isinstance(raw.get("rule_ids"), list) else []
    ids = list(dict.fromkeys(v for v in items if _is_int(v) and v in known))
    bad = [v for v in items if not (_is_int(v) and v in known)]
    if bad:
        log.refusals.append(f"{fix}: rule ids {_shown(bad)} do not exist, dropped from it")
    if not ids:
        log.refusals.append(f"{fix}: cites no known rule id")
        log.dropped.append(Dropped(typed, "no_rule", "it names no rule the change aims at"))
        return None
    reason = one_line(raw.get("reason"), REASON_CHARS)
    cited = _cited(reason)
    if not reason or cited - known:
        unknown = sorted(cited - known)
        why = (
            f"its reason names rule {unknown[0]}, which does not exist" if unknown else "no reason"
        )
        log.notes.append(f"proposal {n}: {why}; the reason was replaced")
        reason = _made_reason(ids)
    elif not cited:
        reason = _with_ids(reason, ids)
    return Proposal(typed, ids, reason)


def _as_dict(answer: Any) -> Any:
    if isinstance(answer, BaseModel):
        return answer.model_dump()
    if isinstance(answer, str | bytes):
        try:
            return json.loads(answer)
        except ValueError, RecursionError:
            return None
    return answer


NOT_AN_OBJECT = "the answer is not a JSON object"
NO_PROPOSAL_LIST = "the answer has no list of proposals"


def check_answer(round_no: int, layout: Layout, answer: Any) -> CheckedAnswer:
    """Keep the proposals that pass; never raises on model output. `answer`: model, dict or JSON."""
    log = _Log()
    data = _as_dict(answer)
    if not isinstance(data, dict):
        return CheckedAnswer("", [], [], [NOT_AN_OBJECT])
    raw = data.get("proposals")
    if not isinstance(raw, list):
        return CheckedAnswer("", [], [], [NO_PROPOSAL_LIST])
    if len(raw) > PROPOSALS:
        log.notes.append(f"proposals {PROPOSALS + 1}-{len(raw)} dropped: {PROPOSALS} were asked")
        raw = raw[:PROPOSALS]
    elif len(raw) < PROPOSALS:
        log.notes.append(f"only {len(raw)} proposals, {PROPOSALS} were asked")
    known = set(known_rule_ids())
    kept: list[tuple[int, Proposal]] = []
    for n, p in enumerate(raw, 1):
        try:
            proposal = _check_proposal(n, p, round_no, layout, known, log)
        except RecursionError, ValueError:  # deep nesting, or an int too long to print
            log.notes.append(f"proposal {n}: could not be read")
            continue
        if proposal is None:
            continue
        same = next((m for m, k in kept if k.actions == proposal.actions), None)
        if same is not None:
            log.notes.append(f"proposal {n}: same actions as proposal {same}, dropped")
            continue
        kept.append((n, proposal))
    return CheckedAnswer(
        one_line(data.get("diagnosis"), DIAGNOSIS_CHARS),
        [p for _, p in kept],
        [one_line(r, NOTE_CHARS) for r in log.refusals],
        [one_line(note, NOTE_CHARS) for note in log.notes],
        log.dropped,
    )


# --- The prompt ------------------------------------------------------------------------------


@dataclass(frozen=True)
class RoundLimits:
    """The limits the prompt states; the defaults are the ones validation and the tools use."""

    move_cap_fraction: float = _CONFIG["validation"]["move_cap_fraction"]  # of the longest side
    marker_clearance_m: float = _CONFIG["validation"]["marker_clearance_m"]
    keep_out_m: float = _CONFIG["validation"]["keep_out_m"]
    tool_calls: int = _CONFIG["tools"]["max_calls"]  # per model call


def _g(value: float) -> str:
    return f"{round(value, 2):g}"


def _cost(kind: str) -> str:
    cost = _CONFIG["cost"]
    if kind in _MOVES:
        return f"cost {_g(cost[kind])} + 1 per {_g(cost['metres_per_point'])} m moved"
    if kind == "add_cover":
        return f"cost {_g(cost['add_cover_low'])} low, {_g(cost['add_cover_full'])} full"
    return f"cost {_g(cost[kind])}"


def _range(section: str, lo: str, hi: str, unit: str = " m") -> str:
    return f"{_g(_CONFIG[section][lo])}-{_g(_CONFIG[section][hi])}{unit}"


def _limit(kind: str) -> str:
    wall_piece = _CONFIG["wall_piece"]
    piece = (
        f"pieces left at least {_g(wall_piece['min_length_m'])} m where they touch another wall, "
        f"{_g(wall_piece['alone_min_length_m'])} m standing alone"
    )
    return {
        "add_cover": "sides "
        + _range("add_cover", "min_side_m", "max_side_m")
        + f", at most {_CONFIG['add_cover']['max_points']} points",
        "resize_cover": "factor " + _range("resize_cover", "min_factor", "max_factor", ""),
        "add_wall": "length "
        + _range("add_wall", "min_length_m", "max_length_m")
        + f", {_g(wall_piece['alone_min_length_m'])} m standing alone",
        "shorten_wall": piece,
        "open_gap": "width " + _range("open_gap", "min_width_m", "max_width_m") + f", {piece}",
    }.get(kind, "")


def _action_line(kind: str) -> str:
    params = ", ".join(FIELDS[kind])
    if kind == "add_cover":
        params = "points, or centre and size; height"
    extra = _limit(kind)
    return f"- {kind} ({params}): {_cost(kind)}" + (f"; {extra}" if extra else "")


def fix_round_prompt(
    round_no: int,
    layout: Layout,
    map_text: str,
    limits: RoundLimits,
    refused: Iterable[str] = (),
    past_fixes: Sequence[str] = (),
    aim: str = "",
) -> tuple[str, str, str]:
    """(system, request, round) for one proposer call: the first two stay the same from round to
    round, `round` is what changes. `map_text` from `describe_map`, `refused` from
    `CheckedAnswer.refusals` of earlier calls in this round, `past_fixes` the memory's lines (none:
    the prompt has no section for them). An extra round has its own round section, with `aim`:
    the open suggestion it aims at."""
    area, may = ROUNDS[round_no]
    names = _rule_names()
    notes = [one_line(n, NOTE_CHARS) for n in refused][-MAX_REFUSED:]
    past = ""  # the block has its own line breaks, so no past fixes leave the request as it was
    if past_fixes:
        past = "\n" + load_prompt("fix_memory").render(
            fixes="\n".join(f"- {p}" for p in past_fixes)
        )
    text = load_prompt("fix_round").render(
        rules="\n".join(f"{i}. {names[i]}" for i in known_rule_ids()),
        round=round_no,
        round_change=f"{area} ({may})",
        actions="\n".join(_action_line(k) for k in ROUND_KINDS[round_no]),
        move_cap_m=_g(limits.move_cap_fraction * max(layout.size_m)),
        move_cap_share=f"{_g(limits.move_cap_fraction * 100)}%",
        clearance_m=_g(limits.marker_clearance_m),
        wall_thickness_m=_g(WALL_THICKNESS_M),
        wall_line_m=_g(limits.marker_clearance_m + WALL_THICKNESS_M / 2),
        keep_out_m=_g(limits.keep_out_m),
        tool_calls=limits.tool_calls,
        proposals=PROPOSALS,
        max_actions=MAX_ACTIONS,
        map=map_text,
        past_fixes=past,
        refused="\n".join(f"- {n}" for n in notes if n) or "none",
    )
    sections = prompt_sections(text)
    this_round = sections["round"]
    if round_no in EXTRA_ROUNDS:
        better = _CONFIG["suggestions"]
        this_round = (
            load_prompt("fix_suggestion")
            .render(
                round=round_no,
                aim=aim,
                shorter_m=_g(better["shorter_m"]),
                view_max_m=_g(better["view_max_m"]),
                round_change=f"{area} ({may})",
                actions="\n".join(_action_line(k) for k in ROUND_KINDS[round_no]),
                refused="\n".join(f"- {n}" for n in notes if n) or "none",
            )
            .strip()
        )
    return sections["system"], sections["request"], this_round
