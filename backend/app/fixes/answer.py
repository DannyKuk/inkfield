"""The proposer's prompt, its strict answer schema per round, and the check of every proposal."""

import json
import re
import sys
import unicodedata
from collections.abc import Iterable
from dataclasses import dataclass
from functools import cache
from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Field, WithJsonSchema, create_model

from app.agent.playtest_stage import FAIR_BAND
from app.fixes.actions import (
    MAX_ACTIONS,
    ROUND_KINDS,
    ActionRefused,
    FixAction,
    check_round,
    parse_actions,
)
from app.fixes.config import load_config
from app.fixes.outcome import FAIRNESS_RULE_ID, ROUNDS
from app.layout import Layout
from app.prompts import load_prompt, prompt_sections
from app.rules.base import load_rules

PROPOSALS = 3
REASON_CHARS = 160  # model text shown on a card
DIAGNOSIS_CHARS = 240
NOTE_CHARS = 200
MAX_REFUSED = 12  # refusal notes passed back to the model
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
    reason: str  # one line, capped; code-made when the model's could not be used


@dataclass(frozen=True)
class CheckedAnswer:
    diagnosis: str
    proposals: list[Proposal]
    notes: list[str]  # one line per dropped proposal or part, for the next call and the logs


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


def _plain_action(action: Any) -> Any:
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


_CITED = re.compile(r"\brules?\s+(\d{1,6}(?:\s*(?:,|and|or|&)\s*\d{1,6})*)", re.IGNORECASE)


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


def _rule_ids(n: int, raw: Any, known: set[int], notes: list[str]) -> list[int]:
    items = raw if isinstance(raw, list) else []
    good = list(dict.fromkeys(v for v in items if _is_int(v) and v in known))
    bad = [v for v in items if not (_is_int(v) and v in known)]
    if bad:
        notes.append(f"proposal {n}: rule ids {_shown(bad)} do not exist, dropped from it")
    return good


def _check_proposal(
    n: int, raw: Any, round_no: int, layout: Layout, known: set[int], notes: list[str]
) -> Proposal | None:
    if not isinstance(raw, dict):
        notes.append(f"proposal {n}: not an object")
        return None
    actions = raw.get("actions")
    if isinstance(actions, list):
        actions = [_plain_action(a) for a in actions]
    try:
        typed = parse_actions(round_no, actions)
        check_round(layout, round_no, typed)
    except ActionRefused as err:
        notes.append(f"proposal {n}: {err}")
        return None
    ids = _rule_ids(n, raw.get("rule_ids"), known, notes)
    if not ids:
        notes.append(f"proposal {n}: cites no known rule id")
        return None
    reason = one_line(raw.get("reason"), REASON_CHARS)
    unknown = sorted(_cited(reason) - known)
    if not reason or unknown:
        why = (
            f"its reason names rule {unknown[0]}, which does not exist" if unknown else "no reason"
        )
        notes.append(f"proposal {n}: {why}; the reason was replaced")
        reason = _made_reason(ids)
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


def check_answer(round_no: int, layout: Layout, answer: Any) -> CheckedAnswer:
    """Keep the proposals that pass; never raises on model output. `answer`: model, dict or JSON."""
    notes: list[str] = []
    data = _as_dict(answer)
    if not isinstance(data, dict):
        return CheckedAnswer("", [], ["the answer is not a JSON object"])
    raw = data.get("proposals")
    if not isinstance(raw, list):
        return CheckedAnswer("", [], ["the answer has no list of proposals"])
    if len(raw) > PROPOSALS:
        notes.append(f"proposals {PROPOSALS + 1}-{len(raw)} dropped: {PROPOSALS} were asked")
        raw = raw[:PROPOSALS]
    elif len(raw) < PROPOSALS:
        notes.append(f"only {len(raw)} proposals, {PROPOSALS} were asked")
    known = set(known_rule_ids())
    kept = []
    for n, p in enumerate(raw, 1):
        try:
            kept.append(_check_proposal(n, p, round_no, layout, known, notes))
        except RecursionError, ValueError:  # deep nesting, or an int too long to print
            notes.append(f"proposal {n}: could not be read")
    return CheckedAnswer(
        one_line(data.get("diagnosis"), DIAGNOSIS_CHARS),
        [p for p in kept if p is not None],
        [one_line(note, NOTE_CHARS) for note in notes],
    )


# --- The prompt ------------------------------------------------------------------------------


@dataclass(frozen=True)
class RoundLimits:
    """Validation numbers the prompt states; the caller reads them from the fix-round config."""

    move_cap_fraction: float  # of the map's longest side
    marker_clearance_m: float
    keep_out_m: float
    tool_calls: int  # check tool calls allowed per model call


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
    piece = f"pieces left at least {_g(_CONFIG['wall_piece']['min_length_m'])} m"
    return {
        "add_cover": "sides " + _range("add_cover", "min_side_m", "max_side_m"),
        "resize_cover": "factor " + _range("resize_cover", "min_factor", "max_factor", ""),
        "add_wall": "length " + _range("add_wall", "min_length_m", "max_length_m"),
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
) -> tuple[str, str]:
    """(system, request) for one proposer call; `map_text` from `describe_map`, `refused` from
    `CheckedAnswer.notes` of earlier calls in this round."""
    area, may, _ = ROUNDS[round_no]
    names = _rule_names()
    notes = [one_line(n, NOTE_CHARS) for n in refused][-MAX_REFUSED:]
    text = load_prompt("fix_round").render(
        rules="\n".join(f"{i}. {names[i]}" for i in known_rule_ids()),
        round=round_no,
        round_change=f"{area} ({may})",
        actions="\n".join(_action_line(k) for k in ROUND_KINDS[round_no]),
        move_cap_m=_g(limits.move_cap_fraction * max(layout.size_m)),
        move_cap_share=f"{_g(limits.move_cap_fraction * 100)}%",
        clearance_m=_g(limits.marker_clearance_m),
        keep_out_m=_g(limits.keep_out_m),
        tool_calls=limits.tool_calls,
        proposals=PROPOSALS,
        max_actions=MAX_ACTIONS,
        map=map_text,
        refused="\n".join(f"- {n}" for n in notes if n) or "none",
    )
    sections = prompt_sections(text)
    return sections["system"], sections["request"]
