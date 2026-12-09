"""Small, deterministic variants of a proposal, kept only if they pass validation."""

import math
from collections.abc import Callable

from pydantic import ValidationError

from app.fixes.actions import (
    ActionRefused,
    AddCover,
    AddWall,
    FixAction,
    MoveCover,
    MoveObjective,
    MoveSpawn,
    OpenGap,
    ResizeCover,
    ShortenWall,
)
from app.fixes.config import load_config
from app.fixes.overlap import trim_new_walls
from app.fixes.validate import validated
from app.layout import Layout, Point
from app.rules.base import RuleResult

MAX_VARIANTS: int = load_config()["variants"]["max_variants"]
_STEP_M = 1.0
_SHRINK, _GROW = 0.8, 1.2
_SHIFTS = ((_STEP_M, 0.0), (-_STEP_M, 0.0), (0.0, _STEP_M), (0.0, -_STEP_M))


def _r(value: float) -> float:
    return round(value, 6)


def _shifted(p: Point, dx: float, dy: float) -> Point:
    return (_r(p[0] + dx), _r(p[1] + dy))


def _changes(act: FixAction) -> list[dict]:
    """Field changes for each version of one action, in play order; [] if it has none."""
    match act:
        case MoveSpawn() | MoveObjective():
            return [{"to": _shifted(act.to, dx, dy)} for dx, dy in _SHIFTS]
        case MoveCover():
            return [{"by": _shifted(act.by, dx, dy)} for dx, dy in _SHIFTS]
        case ResizeCover():
            return [{"factor": _r(act.factor * f)} for f in (_SHRINK, _GROW)]
        case AddCover():
            out = act.outline()
            xs, ys = zip(*out, strict=True)
            cx, cy = (min(xs) + max(xs)) / 2, (min(ys) + max(ys)) / 2
            scaled = [
                {"points": [(_r(cx + (x - cx) * f), _r(cy + (y - cy) * f)) for x, y in out]}
                for f in (_SHRINK, _GROW)
            ]
            moved = [{"points": [_shifted(p, dx, dy) for p in out]} for dx, dy in _SHIFTS]
            return [*scaled, *moved]
        case AddWall():
            return _wall_ends(act)
        case ShortenWall():
            return [{"by_m": _r(act.by_m + d)} for d in (_STEP_M, -_STEP_M)]
        case OpenGap():
            return [{"at_m": _r(act.at_m + d)} for d in (_STEP_M, -_STEP_M)]
    return []


def _wall_ends(act: AddWall) -> list[dict]:
    """End b, then end a, moved 1 m along the wall: longer, then shorter."""
    (ax, ay), (bx, by) = act.a, act.b
    length = math.hypot(bx - ax, by - ay)
    ux, uy = ((bx - ax) / length, (by - ay) / length) if length else (1.0, 0.0)
    return [{"b": _shifted(act.b, ux * d, uy * d)} for d in (_STEP_M, -_STEP_M)] + [
        {"a": _shifted(act.a, -ux * d, -uy * d)} for d in (_STEP_M, -_STEP_M)
    ]


def _key(actions: list[FixAction]) -> str:
    return repr([a.model_dump() for a in actions])


def candidates(actions: list[FixAction], before: Layout | None = None) -> list[list[FixAction]]:
    """Versions of the proposal that change its first varyable action; unvalidated, uncapped.

    On `before`, a new wall's end inside a cover is trimmed, so two versions may become one."""
    for i, act in enumerate(actions):
        changes = _changes(act)
        if not changes:
            continue
        out: list[list[FixAction]] = []
        for change in changes:
            try:
                # Revalidating keeps each action inside its own limits.
                base = act.model_dump(exclude_none=True)
                if isinstance(act, AddCover):
                    base = {"action": base["action"], "height": base["height"]}
                varied = type(act).model_validate({**base, **change})
            except ValidationError:
                continue
            version = [*actions[:i], varied, *actions[i + 1 :]]
            if before is not None:
                try:
                    version = trim_new_walls(before, version)
                except ActionRefused:
                    continue
            out.append(version)
        return out
    return []


def variants(
    before: Layout,
    round_no: int,
    actions: list[FixAction],
    before_results: list[RuleResult] | None = None,
    max_variants: int = MAX_VARIANTS,
    check: Callable[..., list[RuleResult]] | None = None,
    keep: Callable[[list[FixAction], list[RuleResult]], bool] | None = None,
) -> list[tuple[list[FixAction], Layout, list[RuleResult]]]:
    """Up to `max_variants` distinct, valid versions besides the original, with their layouts and
    the rules' results on them; `check` as in `validated`. `keep` may drop a valid version."""
    seen = {_key(actions)}
    kept: list[tuple[list[FixAction], Layout, list[RuleResult]]] = []
    for version in candidates(actions, before):
        if len(kept) >= max_variants:
            break
        key = _key(version)
        if key in seen:
            continue
        seen.add(key)
        try:
            after, rules = validated(before, round_no, version, before_results, check)
        except ActionRefused:
            continue
        if after == before or (keep and not keep(version, rules)):
            continue
        kept.append((version, after, rules))
    return kept
