"""Why a letter drawn in two strokes is two marks, and how far letter pieces lie from other ink.

    cd backend && uv run python -m scripts.measure_letter_pieces [--only NAME ...]

Reads the eval sketches as the sketch-reading eval does, with the reader's letter-piece join turned
off, and replays the recorded Jev answers (no model call, $0; a sketch without one shows None).
Then reads drawn test cases (letters in pieces, letters close together) and says what the rule
would join. A cutout of at least speck size belongs to the key marker within
`PIECE_REACH_M` of it (the eval's fitted key). Gaps are between the nearest ink pixels of two parts
after the pen-gap closing, in letter sizes: the long side of the bigger piece's box.
"""

import argparse
from dataclasses import dataclass
from math import hypot
from pathlib import Path

import cv2
import numpy as np

import app.reader.sketch as sketch
from app.evals.sketch_eval import REPO, Case, drawn, generated_cases, hand_cases
from app.evals.sketch_fit import fit_key, place
from app.evals.sketch_match import Plan
from app.llm.decision import DecisionClient
from app.llm.recording import ReplayMiss
from app.reader import load_image, read_sketch
from app.reader.ink import ink_layers
from app.reader.join import (
    ANGLE_MAX,
    DIRECTION_REACH,
    MIN_DIRECTION_PX,
    SAFE_GAP,
    _faces,
    join_dashed_lines,
    stroke_ends,
)
from app.reader.markers import LETTERS, ask_letters
from app.reader.parts import (
    CUTOUT_MAX,
    PIECE_GAP,
    PIECE_INSIDE,
    PIECE_THIN,
    SPECK,
    Part,
    close_pen_gaps,
    connected_parts,
    gap_px,
)
from app.reader.sheet import find_sheet
from app.settings import Settings

SPLIT_B = {  # the B's outer stroke on the three photos where it is two marks
    "03-rooms-paper": (1243, 564, 32, 68),
    "04-cut-corners-paper": (1237, 302, 39, 57),
    "08-spawn-a-open-paper": (1238, 546, 43, 59),
}
SAMPLES = REPO / "docs" / "samples"  # the app's samples, read in tests with recorded Jev answers
PIECE_REACH_M = 3.0  # wider than the eval's 1.5 m, so a piece off the key's point still counts
SHOW = 1.0  # list cutout pairs up to this many letter sizes apart
RULE_NESTED, RULE_GAP, RULE_THIN = PIECE_INSIDE, PIECE_GAP, PIECE_THIN  # the reader's join rule
INK = 40  # grey level of the drawn test cases' pen


@dataclass
class Piece:
    index: int  # into reading.cutouts
    truth: str  # the key marker it stands on, "other", "speck", or "-" without a key
    label: str | None  # Jev's answer
    read_as: str
    box: tuple[int, int, int, int]
    mask: np.ndarray

    @property
    def size(self) -> int:
        return max(self.box[2:])


def read_with_parts(image: np.ndarray):
    """The reading without the letter-piece join, and every part the reader classified."""
    parts: list[tuple[Part, bool]] = []
    join = sketch.join_letter_pieces

    def keep(found, *args, **kwargs):
        parts.extend(found)
        return found

    sketch.join_letter_pieces = keep
    try:
        reading = read_sketch(image)
    finally:
        sketch.join_letter_pieces = join
    return reading, parts


def gap(a: np.ndarray, b: np.ndarray) -> float:
    """Distance between the nearest ink pixel centres of two masks, px."""
    dist = cv2.distanceTransform((~a).astype(np.uint8), cv2.DIST_L2, 5)
    return float(dist[b].min()) if b.any() else float("inf")


def inside(small: tuple[int, ...], big: tuple[int, ...]) -> float:
    """Share of the small box's area that lies in the big box."""
    x0, y0 = max(small[0], big[0]), max(small[1], big[1])
    x1 = min(small[0] + small[2], big[0] + big[2])
    y1 = min(small[1] + small[3], big[1] + big[3])
    return max(0, x1 - x0) * max(0, y1 - y0) / (small[2] * small[3])


@dataclass
class Pair:
    big: Piece
    small: Piece
    gap: float  # letter sizes
    thin: float  # the small piece's turned box: short side / long side
    nested: float  # share of the small box inside the big one
    ratio: float  # small long side / big long side

    def joins(self) -> bool:
        """The rule: two marker blobs, the smaller one a stroke in the bigger one's box."""
        return (
            self.big.read_as == self.small.read_as == "marker"
            and self.nested >= RULE_NESTED
            and self.gap <= RULE_GAP
            and self.thin <= RULE_THIN
        )


def pair(a: Piece, b: Piece) -> Pair:
    big, small = (a, b) if a.size >= b.size else (b, a)
    ys, xs = np.nonzero(small.mask)
    _, sides, _ = cv2.minAreaRect(np.column_stack([xs, ys]).astype(np.float32))
    return Pair(
        big,
        small,
        gap(big.mask, small.mask) / big.size,
        (min(sides) + 1) / (max(sides) + 1),
        inside(small.box, big.box),
        small.size / big.size,
    )


# ------------------------------------------------------------------------------- reproduce ----
def reproduce(cases: list[Case]) -> None:
    """Each split B: two parts in the closed ink, the gap, and why neither join step closes it."""
    print("## Cause: the B's stem and its bowls stay two parts\n")
    print(
        "| Photo | Parts at the B | Ink gap before closing, px | Closing square, px "
        "| Smallest square that joins them, px | Facing stroke ends within 1 m |"
    )
    print("|---|---|---|---|---|---|")
    for case in cases:
        if case.id not in SPLIT_B or case.image is None:
            continue
        image = load_image(case.image)
        width = image.shape[1]
        ink, faint = ink_layers(image)
        if (sheet := find_sheet(image)) is not None:  # as the reader does
            ink, faint = sheet.keep(ink), faint & sheet.inside
        joined, _ = join_dashed_lines(ink, faint)
        x, y, w, h = SPLIT_B[case.id]
        window = np.zeros_like(joined)
        window[y - 10 : y + h + 10, x - 10 : x + w + 10] = True
        pieces = connected_parts(close_pen_gaps(joined) & window)
        a, b = (joined & p.mask for p in pieces[:2])
        k = gap_px(width)
        joins = next(
            size
            for size in range(k, 6 * k)
            if len(connected_parts(_closing(joined & window, size) & window)) == 1
        )
        ends = stroke_ends(joined & window, max(MIN_DIRECTION_PX, round(DIRECTION_REACH * width)))
        cos_max = float(np.cos(np.radians(ANGLE_MAX)))
        facing = sum(
            1
            for e in ends
            for f in ends
            if a[e.y, e.x]
            and b[f.y, f.x]
            and hypot(e.x - f.x, e.y - f.y) <= SAFE_GAP * width
            and _faces(e, f, cos_max)
        )
        print(
            f"| {case.id} | {len(pieces)} | {gap(a, b):.1f} | {k} | {joins} "
            f"({joins * 80 / width:.2f} m) | {facing} |"
        )
    print(
        f"\nThe B is under the cutout size ({CUTOUT_MAX} of the width), so the letter splitter "
        "keeps each part whole: no split step is involved."
    )


def _closing(mask: np.ndarray, size: int) -> np.ndarray:
    kernel = np.ones((size, size), np.uint8)
    return cv2.morphologyEx(mask.astype(np.uint8), cv2.MORPH_CLOSE, kernel) > 0


# ------------------------------------------------------------------------- eval sketches ----
def truth_of(key: Plan | None, point: tuple[float, float]) -> str:
    if key is None:
        return "-"
    best, name = PIECE_REACH_M, "other"
    for label, at in key.markers:
        if (d := hypot(at[0] - point[0], at[1] - point[1])) <= best:
            best, name = d, label
    return name


def pieces_of(
    image: np.ndarray, key: Plan | None, hand: bool, client: DecisionClient | None
) -> tuple[list[Piece], list[Part], int] | str:
    reading, parts = read_with_parts(image)
    width = reading.pixels.size_px[0]
    if hand and key is not None:
        fit = fit_key(key, drawn(reading))
        if not fit.ok:
            return "fit failed"
        key = place(key, fit.map)
    labels: list[str | None] = [None] * len(reading.cutouts)
    if client is not None:
        try:
            labels = [x.label for x in ask_letters(reading, client)]
        except ReplayMiss:
            pass
    by_box = {(p.x, p.y, p.w, p.h): p for p, _ in parts}
    out = []
    for i, (c, label) in enumerate(zip(reading.cutouts, labels, strict=True)):
        speck = max(c.box_px[2:]) < SPECK * width
        truth = "speck" if speck and key is not None else truth_of(key, c.position[:2])
        out.append(Piece(i, truth, label, c.read_as, c.box_px, by_box[c.box_px].mask))
    boxes = {p.box for p in out}
    walls = [p for p, _ in parts if (p.x, p.y, p.w, p.h) not in boxes]
    return out, walls, width


def near_pairs(sketch_id: str, pieces: list[Piece], width: int) -> list[tuple]:
    """Cutout pairs up to `SHOW` letter sizes apart, and whether the rule joins them."""
    rows = []
    for i, a in enumerate(pieces):
        for b in pieces[i + 1 :]:
            p = pair(a, b)
            if p.gap <= SHOW:
                rows.append(
                    (
                        sketch_id,
                        f"{p.big.truth}/{p.small.truth}",
                        f"{p.big.read_as}/{p.small.read_as}",
                        f"{p.big.label}/{p.small.label}",
                        p.big.size,
                        p.small.size,
                        p.gap,
                        p.ratio,
                        p.thin,
                        p.nested,
                        "join" if p.joins() else "two",
                    )
                )
    return rows


def nearest_rows(sketch_id: str, pieces: list[Piece], walls: list[Part], width: int):
    """For each key letter: the nearest other letter, other cutout, speck and wall."""
    near = []
    wall_mask = np.zeros(pieces[0].mask.shape, bool)
    for p in walls:
        wall_mask |= p.mask
    groups = {name: [p for p in pieces if p.truth == name] for name in LETTERS}
    for name, group in groups.items():
        if not group:
            continue
        size = max(p.size for p in group)
        mask = np.logical_or.reduce([p.mask for p in group])
        for other_name, other in groups.items():
            if other_name > name and other:
                osize = max(size, max(p.size for p in other))
                g = gap(mask, np.logical_or.reduce([p.mask for p in other]))
                near.append((sketch_id, "other letter", g / osize, g * 80 / width))
        for kind in ("speck", "other"):
            if rest := [p for p in pieces if p.truth == kind]:
                g, p = min(((gap(mask, p.mask), p) for p in rest), key=lambda t: t[0])
                label = "speck" if kind == "speck" else f"{p.read_as} cutout"
                near.append((sketch_id, label, g / size, g * 80 / width))
        if wall_mask.any():
            g = gap(mask, wall_mask)
            near.append((sketch_id, "wall", g / size, g * 80 / width))
    return near


def table(title: str, head: str, fmt: str, rows: list[tuple]) -> None:
    print(f"\n## {title}\n")
    print(head)
    print("|" + "---|" * (head.count("|") - 1))
    for r in rows:
        print(fmt.format(*r))


PAIR_HEAD = (
    "| Sketch | Key | Read as | Jev | Big px | Small px | Gap / letter | Small / big "
    "| Small: width / length | Small box inside big | Rule |"
)
PAIR_FMT = "| {} | {} | {} | {} | {} | {} | {:.2f} | {:.2f} | {:.2f} | {:.2f} | {} |"


def measure(cases: list[Case], samples: list[Path]) -> None:
    client = DecisionClient(Settings(_env_file=None, model_mode="replay"), ledger=None)
    pair_rows, near = [], []
    for case in cases:
        if case.image is None:
            continue
        got = pieces_of(load_image(case.image), case.key, case.kind == "hand-drawn", client)
        if isinstance(got, str):
            print(f"{case.id}: {got}")
            continue
        pieces, walls, width = got
        near += nearest_rows(case.id, pieces, walls, width)
        pair_rows += near_pairs(case.id, pieces, width)
    for path in samples:
        got = pieces_of(load_image(path), None, False, client)
        assert not isinstance(got, str)
        pair_rows += near_pairs(f"sample {path.stem}", got[0], got[2])
    table(
        f"Cutout pairs up to {SHOW} letter size apart (48 sketches, 4 samples)",
        PAIR_HEAD,
        PAIR_FMT,
        sorted(pair_rows, key=lambda r: r[6]),
    )
    joined = sorted({r[0] for r in pair_rows if r[-1] == "join"})
    print(f"\nThe rule joins cutouts on: {', '.join(joined) or 'none'}")
    print("\n## Nearest ink to each key letter, smallest per kind\n")
    print("| Kind | Gap / letter | Gap m | On | Letters measured |")
    print("|---|---|---|---|---|")
    kinds: dict[str, list[tuple[float, float, str]]] = {}
    for sketch_id, kind, rel, metres in near:
        kinds.setdefault(kind, []).append((rel, metres, sketch_id))
    for kind, values in sorted(kinds.items()):
        rel, metres, sketch_id = min(values)
        print(f"| {kind} | {rel:.2f} | {metres:.2f} | {sketch_id} | {len(values)} |")


# ----------------------------------------------------------------------- drawn test cases ----
Stroke = list[tuple[float, float]]
LETTER_PX = 64  # drawn letters are this tall, like the photos' letters (57 to 68 px)
LIFT = 12  # px a lifted pen stroke stops short: past the pen-gap closing (7 px)


def _b(stem_left: float = 0.0) -> list[Stroke]:
    """A B as the photos draw it: free stem, bowls in one stroke; `stem_left` in letter sizes."""
    x = -stem_left * LETTER_PX if stem_left else 8
    bowls = [(0, 3), (24, 0), (34, 10), (30, 24), (22, 31), (34, 40), (36, 54), (22, 63), (0, 64)]
    return [[(x, LIFT + 3), (x, 61 - LIFT)], bowls]


def _a(bar_lift: bool) -> list[Stroke]:
    gap = LIFT + 3 if bar_lift else 0  # the pen's soft edge makes a level gap look narrower
    return [[(0, 64), (30, 0), (60, 64)], [(9 + gap, 44), (51 - gap, 44)]]


def _x(lifted: bool) -> list[Stroke]:
    if not lifted:
        return [[(0, 0), (50, 64)], [(50, 0), (0, 64)]]
    return [
        [(0, 0), (50, 64)],
        [(50, 0), (25 + LIFT, 32 - LIFT)],
        [(25 - LIFT, 32 + LIFT), (0, 64)],
    ]


def _stroke_beside(gap: float) -> list[Stroke]:
    x = 50 + gap * LETTER_PX
    return [[(x, 20), (x, 46)]]


def _place(strokes: list[Stroke], x: float, y: float, turn: float = 0.0) -> list[Stroke]:
    c, s = np.cos(np.radians(turn)), np.sin(np.radians(turn))
    return [[(x + px * c - py * s, y + px * s + py * c) for px, py in st] for st in strokes]


def _draw(*letters: list[Stroke], boxes=(), dots=()) -> np.ndarray:
    page = np.full((1125, 1500, 3), 255, np.uint8)
    cv2.rectangle(page, (100, 100), (1400, 1025), (INK,) * 3, 4)  # the map's outline
    for strokes in letters:
        for st in strokes:
            pts = np.round(np.array(st)).astype(np.int32)
            cv2.polylines(page, [pts], False, (INK,) * 3, 3, cv2.LINE_AA)
    for x0, y0, x1, y1 in boxes:
        cv2.rectangle(page, (x0, y0), (x1, y1), (INK,) * 3, 3)
    for x, y in dots:
        cv2.circle(page, (x, y), 2, (INK,) * 3, -1)
    return page


def drawn_cases() -> list[tuple[str, int, np.ndarray]]:
    """(case, marks it should give, page): letters in pieces, and marks that must stay apart."""
    g = LIFT  # 0.19 letter sizes: the closest two marks can be and stay two parts
    return [
        ("B, free stem inside the bowls (as the photos)", 1, _draw(_place(_b(), 700, 500))),
        ("B turned 20 degrees", 1, _draw(_place(_b(), 700, 500, 20))),
        ("B, stem left of the bowls, 0.2 apart", 1, _draw(_place(_b(0.2), 700, 500))),
        ("A, crossbar lifted off both legs", 1, _draw(_place(_a(True), 700, 500))),
        ("X, second stroke lifted at the crossing", 1, _draw(_place(_x(True), 700, 500))),
        (
            "A and B side by side, 0.2 apart",
            2,
            _draw(_place(_a(False), 700, 500), _place(_b(), 760 + g, 500)),
        ),
        (
            "Two Bs side by side, 0.2 apart",
            2,
            _draw(_place(_b(), 700, 500), _place(_b(), 736 + g, 500)),
        ),
        ("B above a B, 0.2 apart", 2, _draw(_place(_b(), 700, 400), _place(_b(), 720, 464 + g))),
        (
            "X with a short stroke beside it, 0.2 apart",
            2,
            _draw(_place(_x(False), 700, 500), _place(_stroke_beside(0.2), 700, 500)),
        ),
        (
            "X inside a small cover box",
            2,
            _draw(_place(_x(False), 700, 500), boxes=[(680, 480, 770, 584)]),
        ),
        (
            "X 0.2 from a small cover box",
            2,
            _draw(_place(_x(False), 700, 500), boxes=[(612, 500, 675, 564)]),
        ),
        ("B with a dot in the lower bowl", 1, _draw(_place(_b(), 700, 500), dots=[(722, 548)])),
        ("B with a dot 0.08 right of it", 1, _draw(_place(_b(), 700, 500), dots=[(741, 532)])),
        (
            "B against a wall, stem free",
            1,
            _draw(_place(_b(), 700, 500), _place([[(39, -80), (39, 150)]], 700, 500)),
        ),
        (
            "A beside an X, 0.2 apart",
            2,
            _draw(_place(_a(False), 700, 500), _place(_x(False), 760 + g, 500)),
        ),
        ("X touching a wall", 1, _draw(_place(_x(False), 700, 500), [[(750, 380), (750, 700)]])),
        (
            "A standing on a wall, crossbar lifted",
            1,
            _draw(_place(_a(True), 700, 500), [[(560, 564), (900, 564)]]),
        ),
        ("X in an open box, 0.2 from its sides", 2, _draw(_place(_x(False), 700, 500), [_u(g)])),
        (
            "X in an open box, 0.4 from its sides",
            2,
            _draw(_place(_x(False), 700, 500), [_u(2 * g)]),
        ),
        (
            "X in the corner of an L, 0.2 from it",
            2,
            _draw(_place(_x(False), 700, 500), [_u(g)[:3]]),
        ),
    ]


def _u(gap: float) -> Stroke:
    """A box open at the top round the X drawn at (700, 500), `gap` px from it."""
    x0, x1, y1 = 700 - gap, 750 + gap, 564 + gap
    return [(x1, 500 - 20), (x1, y1), (x0, y1), (x0, 500 - 20)]


def _marks(pieces: list[Piece], width: int) -> tuple[int, int, list[Pair]]:
    """Marks after the rule joins pieces, marks made only of specks, and the pairs it judged."""
    big = [p for p in pieces if p.read_as != "walls" and p.size < CUTOUT_MAX * width]
    judged, near = [], {}
    for i, a in enumerate(big):
        for j in range(i + 1, len(big)):
            p = pair(a, big[j])
            if p.gap <= SHOW:
                judged.append(p)
            if p.joins():
                near.setdefault(p.small.index, []).append((p.gap * p.big.size, p.big.index))
    parents = {b for found in near.values() for _, b in found}
    top = {p.index: p.index for p in big}
    for small, found in near.items():
        if small not in parents:  # as the reader: one letter per piece, no chains
            top[small] = min(found)[1]
    groups: dict[int, list[Piece]] = {}
    for piece in big:
        groups.setdefault(top[piece.index], []).append(piece)
    specks = sum(all(p.size < SPECK * width for p in g) for g in groups.values())
    return len(groups) - specks, specks, judged


def check_drawn() -> None:
    rows = []
    for name, expect, page in drawn_cases():
        got = pieces_of(page, None, False, None)
        assert not isinstance(got, str)
        pieces, _, width = got
        marks, specks, judged = _marks(pieces, width)
        kinds = ", ".join(f"{p.read_as} {p.size}" for p in pieces if p.size < CUTOUT_MAX * width)
        near = min(judged, key=lambda p: (-p.nested, p.gap), default=None)  # the likeliest join
        cells = (
            (f"{near.gap:.2f}", f"{near.nested:.2f}", f"{near.thin:.2f}")
            if near is not None
            else ("-", "-", "-")
        )
        ok = "yes" if marks == expect else "NO"
        rows.append((name, kinds or "none", *cells, expect, marks, specks, ok))
    table(
        "Drawn test cases: marks after the rule",
        "| Case | Cutouts (read as, px) | Gap / letter | Small box inside big "
        "| Small: width / length | Marks wanted | Marks given | Specks left | Right |",
        "| {} | {} | {} | {} | {} | {} | {} | {} | {} |",
        rows,
    )


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--only", nargs="*", help="sketch ids, e.g. 03-rooms-paper")
    args = parser.parse_args()
    cases = generated_cases() + hand_cases()
    samples = sorted(SAMPLES.glob("*.png"))
    if args.only is not None:
        cases = [c for c in cases if c.id in args.only]
        samples = [p for p in samples if p.stem in args.only]
    reproduce(cases)
    measure(cases, samples)
    check_drawn()


if __name__ == "__main__":
    main()
