"""Candidate rules for a letter touching a wall, patched over the reader for measuring only.

    cd backend && uv run python -m scripts.letter_on_wall_rule RULE grid|eval|injection [args]

RULE is `main` (the reader as it is, which now holds `lifted`), `lifted` or `grouped`. For the
reader before the rule, see `letter_on_wall_sketches.py --at main`. These prototypes judge a
stroke cut to the piece's window, as measured; the shipped rule judges it whole.
`lifted`: a piece cut off a wall is read together with the thin strokes that would join it as
a letter's lifted stroke (the letter-piece join's test: its box mostly inside the piece's,
thin, its ink near), from the same part or from small parts nearby; with them, it is a letter
when it is a marker blob by size, its loop (with the wall) fills at most `LIFTED_ROOMY` of its
box, and it has a loop or 3 to 6 free ends. `grouped` also joins pieces the wall's cut split
apart. No model call.
"""

import os
import sys
from itertools import combinations

import cv2
import numpy as np
from skimage.morphology import skeletonize

import app.reader.letters as letters
import app.reader.sketch as sketch
from app.reader.join import ANGLE_MAX, DIRECTION_REACH, MIN_DIRECTION_PX, stroke_ends
from app.reader.parts import (
    CUTOUT_MAX,
    MARKER_MAX,
    Part,
    _holes,
    connected_parts,
    piece_gap,
)

LIFTED_ROOMY = float(os.environ.get("LIFTED_ROOMY", "0.5"))
RULE = "main"
GROUP_GAP = float(os.environ.get("GROUP_GAP", "0.25"))  # of the group's long side
LOG: list[str] = []  # one line per piece a lifted stroke joined, for the sweeps


def _box_part(mask: np.ndarray) -> Part:
    ys, xs = np.nonzero(mask)
    x, y = int(xs.min()), int(ys.min())
    return Part(mask, x, y, int(xs.max()) - x + 1, int(ys.max()) - y + 1)


def lifted_strokes(piece: np.ndarray, pieces: list[np.ndarray]) -> np.ndarray:
    """The thin strokes among `pieces` the letter-piece join would join to `piece`."""
    big = _box_part(piece)
    got = np.zeros(piece.shape, bool)
    for m in pieces:
        if not m.any() or (m & piece).any():
            continue
        p = _box_part(m)
        if max(p.w, p.h) <= max(big.w, big.h) and piece_gap(p, big) is not None:
            got |= m
    return got


def letter(piece, ink, runs, directions, half, width, eps, marker_limit, lifted):
    """`letters.letter`, reading the piece with its lifted strokes."""
    ink = ink | lifted
    wall = runs > 0
    core = letters._grow(wall, half) & ink
    near = letters._grow(wall, half + letters.CUT_PX + 2)
    contact = runs * letters._grow(piece, half + letters.CUT_PX + 2)
    py, px = (float(v.mean()) for v in np.nonzero(piece))
    sides = []
    for r in np.unique(contact[contact > 0]):
        ys, xs = np.nonzero(contact == r)
        v = np.array([ys.mean() - py, xs.mean() - px])
        sides.append((v / max(float(np.hypot(*v)), 1e-9), directions[r]))
    if any(a @ b < -0.5 for (a, _), (b, _) in combinations(sides, 2)):
        return None, "opposite walls"
    grown = piece | (letters._grow(piece, letters.CUT_PX + 1) & ink & ~core)
    _, labels = cv2.connectedComponents(grown.astype(np.uint8), connectivity=8)
    foot = np.isin(labels, np.unique(labels[piece]))
    ys, xs = np.nonzero(foot | lifted)
    x0, x1, y0, y1 = xs.min(), xs.max(), ys.min(), ys.max()
    m = letters.CUT_PX + half + 1
    level = any(abs(u[1]) > abs(u[0]) for _, u in sides)
    upright = any(abs(u[0]) >= abs(u[1]) for _, u in sides)
    under = np.zeros_like(ink)
    rows = slice(max(0, y0 - m * level), y1 + m * level + 1)
    under[rows, max(0, x0 - m * upright) : x1 + m * upright + 1] = True
    closed = foot | lifted | (ink & near & under)
    ys, xs = np.nonzero(closed)
    box = np.pad(closed[ys.min() : ys.max() + 1, xs.min() : xs.max() + 1], 2)
    size = Part(box, 2, 2, int(x1 - x0 + 1), int(y1 - y0 + 1))
    hole = max((cv2.contourArea(c) for c in _holes(size)), default=0.0) / (size.w * size.h)
    reach = max(MIN_DIRECTION_PX, round(DIRECTION_REACH * width))
    free = [e for e in stroke_ends(foot | lifted, reach) if not near[e.y, e.x]]
    info = f"{size.w}x{size.h} px, loop {hole:.2f}, {len(free)} free ends"
    if max(size.w, size.h) >= marker_limit * width:
        return None, f"too big ({info})"
    if hole > LIFTED_ROOMY:
        return None, f"roomy loop ({info})"
    cos_min = np.cos(np.radians(ANGLE_MAX))
    parallel = all(a.dx * b.dx + a.dy * b.dy >= cos_min for a, b in combinations(free, 2))
    if len(free) > letters.LETTER_ENDS[1] or (len(free) >= letters.LETTER_ENDS[0] and parallel):
        return None, f"hatching ({info})"
    if letters._holes(closed) or len(free) >= letters.LETTER_ENDS[0]:
        return foot, f"letter ({info})"
    return None, f"no loop, under 3 ends ({info})"


def _gap(labels, stats, i: int, j: int) -> float:
    """Ink gap between off-wall pieces i and j, px."""
    x0 = min(stats[i][0], stats[j][0])
    y0 = min(stats[i][1], stats[j][1])
    x1 = max(stats[i][0] + stats[i][2], stats[j][0] + stats[j][2])
    y1 = max(stats[i][1] + stats[i][3], stats[j][1] + stats[j][3])
    win = labels[y0:y1, x0:x1]
    away = cv2.distanceTransform((win != i).astype(np.uint8), cv2.DIST_L2, 5)
    return float(away[win == j].min())


def _root(parent: dict[int, int], i: int) -> int:
    while parent[i] != i:
        i = parent[i]
    return i


def letters_at(mask, others, found_runs, half, run_min, width, eps, marker_limit, where):
    """`letters._letters_at`, with each piece's lifted strokes; one mask per letter."""
    runs, directions = letters._wall_runs(found_runs, mask.shape, run_min)
    found: list[np.ndarray] = []
    if not directions:
        return found
    off = (mask & ~letters._grow(runs > 0, half + letters.CUT_PX)).astype(np.uint8)
    n, labels, stats, _ = cv2.connectedComponentsWithStats(off, connectivity=8)
    _, other_labels = cv2.connectedComponents(others.astype(np.uint8), connectivity=8)
    pad = 2 * (half + letters.CUT_PX + 4)
    reach = half + letters.CUT_PX + 2

    def judge(members: list[int], alone: bool) -> None:
        """Add the letter in these off-wall pieces, read with their lifted strokes."""
        xs = [stats[i][0] for i in members] + [stats[i][0] + stats[i][2] for i in members]
        ys = [stats[i][1] for i in members] + [stats[i][1] + stats[i][3] for i in members]
        wy0, wx0 = max(0, min(ys) - pad), max(0, min(xs) - pad)
        window = np.s_[wy0 : max(ys) + pad, wx0 : max(xs) + pad]
        piece = np.isin(labels[window], members)
        rest = [labels[window] == j for j in np.unique(labels[window]) if j not in (0, *members)]
        ol = other_labels[window]
        rest += [ol == k for k in np.unique(ol) if k != 0]
        lifted = lifted_strokes(piece, rest)
        args = (runs[window], directions, half, width, eps, marker_limit)
        if not lifted.any():
            got = letters.letter(piece, mask[window], *args) if alone else None
        else:
            own = lifted & mask[window]
            got, why = letter(piece | own, mask[window], *args, lifted=lifted)
            tag = "piece" if alone else f"{len(members)} pieces"
            LOG.append(f"{where} at {min(xs)},{min(ys)} {tag} [{run_min:.0f}]: {why}")
        if got is not None:
            out = np.zeros(mask.shape, bool)
            out[window] = got & mask[window]
            found.append(out)

    failed = []
    for i in range(1, n):
        size = max(stats[i][2:4])
        if letters.LETTER_MIN * width <= size < CUTOUT_MAX * width:
            before = len(found)
            judge([i], True)
            if len(found) > before:
                continue
        if size < CUTOUT_MAX * width:
            failed.append(i)
    if RULE != "grouped" or len(failed) < 2:
        return found
    # pieces of one letter the wall's cut split apart: touching the same wall, close together
    walls_of = {}
    for i in failed:
        x, y, w, h, _ = stats[i]
        win = np.s_[max(0, y - reach) : y + h + reach, max(0, x - reach) : x + w + reach]
        walls_of[i] = set(np.unique(runs[win][letters._grow(labels[win] == i, reach)])) - {0}
    groups = [[i] for i in failed if walls_of[i]]

    def box(g):
        x0 = min(stats[i][0] for i in g)
        y0 = min(stats[i][1] for i in g)
        x1 = max(stats[i][0] + stats[i][2] for i in g)
        y1 = max(stats[i][1] + stats[i][3] for i in g)
        return max(x1 - x0, y1 - y0)

    merged = True
    while merged:
        merged = False
        for ka, kb in combinations(range(len(groups)), 2):
            ga, gb = groups[ka], groups[kb]
            if not set().union(*(walls_of[i] for i in ga)) & set().union(
                *(walls_of[i] for i in gb)
            ):
                continue
            if box(ga + gb) >= marker_limit * width:
                continue
            groups[ka] = ga + gb
            del groups[kb]
            merged = True
            break
    # within a cluster, pieces join when their ink is within GROUP_GAP of the cluster's size
    linked = []
    for cluster in groups:
        reach_px = GROUP_GAP * box(cluster)
        parent = {i: i for i in cluster}

        for i, j in combinations(cluster, 2):
            if _gap(labels, stats, i, j) <= reach_px:
                parent[_root(parent, i)] = _root(parent, j)
        comps: dict[int, list[int]] = {}
        for i in cluster:
            comps.setdefault(_root(parent, i), []).append(i)
        linked += list(comps.values())
    groups = linked
    for g in groups:
        if len(g) > 1:
            judge(g, False)
    return found


def split_letters(part, width, eps, marker_limit, drawn):
    """`letters.split_letters`, with the small parts nearby as lifted strokes."""
    if max(part.w, part.h) < CUTOUT_MAX * width:
        return [(part, False)]
    m = 2
    y0, x0 = max(0, part.y - m), max(0, part.x - m)
    mask = part.mask[y0 : part.y + part.h + m, x0 : part.x + part.w + m]
    y1, x1 = y0 + mask.shape[0], x0 + mask.shape[1]
    others = np.zeros(mask.shape, bool)
    for p in drawn:
        small = max(p.w, p.h) < CUTOUT_MAX * width
        if p is not part and small and p.x < x1 and p.x + p.w > x0 and p.y < y1 and p.y + p.h > y0:
            others |= p.mask[y0:y1, x0:x1]
    skel = skeletonize(mask)
    found_runs = letters._runs(skel, eps)
    old, scaled = letters.WALL_MIN * MARKER_MAX * width, letters.WALL_MIN * marker_limit * width
    if not any(span >= old for _, span, _ in found_runs):
        return [(part, False)]
    dist = cv2.distanceTransform(mask.astype(np.uint8), cv2.DIST_L2, 3)
    half = max(1, round(float(np.median(dist[skel]))) - 1)
    found = letters_at(mask, others, found_runs, half, old, width, eps, marker_limit, (x0, y0))
    if scaled > old:
        more = letters_at(
            mask, others, found_runs, half, scaled, width, eps, marker_limit, (x0, y0)
        )
        found += [f for f in more if not any((f & g).any() for g in found)]
    if not found:
        return [(part, False)]
    out = np.zeros(part.mask.shape, bool)
    for f in found:
        out[y0:y1, x0:x1] |= f
    walls = [(p, False) for p in connected_parts(part.mask & ~out)]
    marks = []
    for f in found:
        whole = np.zeros(part.mask.shape, bool)
        whole[y0:y1, x0:x1] = f
        marks.append((Part(whole, *cv2.boundingRect(whole.astype(np.uint8))), True))
    return walls + marks


def install(rule: str) -> None:
    """Patch the reader with `rule` (main leaves it as it is)."""
    global RULE
    RULE = rule
    if rule == "main":
        return
    assert rule in ("lifted", "grouped"), rule
    sketch.split_letters = lambda part, width, eps, limit=MARKER_MAX, drawn=(): split_letters(
        part, width, eps, limit, drawn
    )


def main() -> None:
    rule, what, *rest = sys.argv[1:]
    install(rule)
    sys.argv = [what, *rest]
    if what == "grid":
        from scripts.measure_letter_on_wall import main as run  # noqa: PLC0415

        run()
    elif what == "loops":  # each grid case with the pieces a lifted stroke joined
        from scripts.measure_letter_on_wall import SHAPES, measure  # noqa: PLC0415

        for shape, (_, is_letter, walls) in SHAPES.items():
            for wall in (*walls, "none"):
                for scale in (0.75, 1.0, 1.5):
                    for pen in (2, 3, 5):
                        LOG.clear()
                        r = measure(shape, wall, scale, pen, "--photo" in rest)
                        ok = "yes" if r.right(is_letter) else "NO"
                        seen = sorted({line.split(": ", 1)[1] for line in LOG})
                        print(
                            f"{shape} | {wall} | {scale} | {pen} | {ok} | {r.marks} "
                            f"| {'whole' if r.whole else 'part'} | {r.as_wall:.2f} "
                            f"| {r.wall_kept:.2f} | {'; '.join(seen)}"
                        )
    elif what == "eval":
        from app.evals.sketch_eval import main as run  # noqa: PLC0415

        code = run(rest)
        print("\n".join(LOG) or "no piece had a lifted stroke")
        sys.exit(code)
    elif what == "injection":
        from tests.eval_safety import run_injection  # noqa: PLC0415

        run_injection(live=False)
        print("\n".join(LOG) or "no piece had a lifted stroke")
    else:
        raise SystemExit(f"unknown: {what}")


if __name__ == "__main__":
    main()
