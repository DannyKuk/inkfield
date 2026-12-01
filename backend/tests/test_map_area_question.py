"""Ground behind a closed gap that markers walk to goes only when the user says it is outside."""

import numpy as np
import pytest

from app.layout import Layout
from app.reader.outside import (
    CLASH_KIND,
    OPTIONS,
    Clash,
    OutsideQuestion,
    apply_outside_answers,
    clash_ask,
    find_clashes,
    find_outside_questions,
    outside_ask,
    settle_clashes,
)
from app.rules.base import RuleContext
from app.rules.config import load_config
from app.rules.grid import Grid
from app.rules.map_area import _box, map_area
from app.rules.paths import distance_field
from tests.test_map_area import (
    BUILDING,
    L_OUTLINE,
    SLANTED,
    THREE_QUESTIONS,
    TWO_ROOMS,
    YARD,
    loose_outline,
    lost,
    on_slant,
    sample,
)
from tests.test_rules_geometry import make

MARKERS = dict(a=(30.0, 20.0), b=(40.0, 30.0), x=(35.0, 25.0))  # east of every facade below
SHEET = (60.0, 60.0)


def corner_door(bottom_y: float, b: tuple[float, float] = (40.0, 26.0)) -> Layout:
    """A wall down x 10, a 3.2 m door at the corner, then a wall at 110° whose wedge is cut off.
    B stays over 4.2 m above the wall's end, so the box's bottom doesn't grow past it."""
    walls = [((10.0, 10.0), (10.0, 27.0)), ((11.0, 30.0), (25.0, bottom_y))]
    return make(size=SHEET, walls=walls, **dict(MARKERS, b=b))


def slant_gap(gap_m: float) -> Layout:
    """SLANTED closed at its corner, with a gap of `gap_m` (between wall centres) in the slant."""
    walls = SLANTED["walls"][:2]
    walls += [((45.0, 36.0), on_slant(20.0 + gap_m)), (on_slant(20.0), (8.0, 33.0))]
    return make(**dict(SLANTED, walls=walls + [((8.0, 33.0), (5.0, 5.0))]))


# Two corners cut diagonally, a 3 m gap in each: two regions behind them
TWO_CORNERS = [
    ((14.0, 5.0), (45.0, 5.0)),
    ((45.0, 5.0), (45.0, 20.0)),
    ((45.0, 20.0), (40.0, 26.0)),
    ((37.5, 29.0), (32.0, 35.0)),
    ((32.0, 35.0), (5.0, 35.0)),
    ((5.0, 35.0), (5.0, 18.0)),
    ((5.0, 18.0), (8.0, 14.0)),
    ((10.0, 11.0), (14.0, 5.0)),
]

ASKED = {
    "paper-sample": (Layout.model_validate({**sample("paper").model_dump(), "outside": []}), [582]),
    "diagonal-facade": (
        make(
            size=SHEET,
            walls=[((5.0, 40.0), (15.0, 22.0)), ((16.5, 19.4), (26.0, 2.0)), ((15, 22), (18, 23))],
            a=(30.0, 30.0),
            b=(40.0, 40.0),
            x=(35.0, 25.0),
        ),
        [1510],
    ),
    "corner-door-110": (corner_door(35.0), [132]),
    "opening-6m-short-wall-behind": (
        make(
            size=SHEET,
            walls=[
                ((10.0, 5.0), (10.0, 18.0)),
                ((10.0, 24.0), (10.0, 40.0)),
                ((8, 16.5), (4, 16.5)),
            ],
            **MARKERS,
        ),
        [242],
    ),
    "slanted": (make(**SLANTED), [221]),
    "two-gaps-one-region": (
        make(
            **dict(
                SLANTED,
                walls=SLANTED["walls"][:2]
                + [((45.0, 36.0), on_slant(33.0)), (on_slant(30.0), (8.0, 33.0))]
                + SLANTED["walls"][3:],
            )
        ),
        [221],
    ),
    "two-regions": (
        make(size=(50.0, 40.0), walls=TWO_CORNERS, a=(15.0, 20.0), b=(35.0, 15.0), x=(25.0, 25.0)),
        [337, 207],
    ),
    "l-outline": (
        make(size=(50.0, 50.0), walls=L_OUTLINE, a=(10.0, 10.0), b=(40.0, 10.0), x=(15.0, 40.0)),
        [1911],
    ),
    "small-wedge": (corner_door(33.0), [70]),
    "gap-1.2m": (slant_gap(1.2), [311]),
}

NOT_ASKED = {
    "no-gap": make(**dict(SLANTED, walls=SLANTED["walls"][:3] + [((8.0, 33.0), (5.0, 5.0))])),
    "gap-over-4m": make(**dict(SLANTED, walls=SLANTED["walls"][:3] + [((5.5, 28.5), (5.0, 5.0))])),
    "gap-the-grid-shuts": slant_gap(1.0),
    "digital-sample": sample("digital"),
    "marker-behind-the-gap": make(**dict(SLANTED, b=(20.0, 35.0))),
    "crate-behind-the-gap": make(
        **SLANTED, covers=[([[14.0, 34.0], [16.0, 34.0], [16.0, 35.0], [14.0, 35.0]], "low")]
    ),
    "yard-with-walls": make(
        size=(50.0, 30.0), walls=BUILDING + YARD, a=(10.0, 10.0), b=(30.0, 20.0), x=(20.0, 15.0)
    ),
    "ground-between-markers": make(**TWO_ROOMS),
    "sliver": corner_door(31.0),
}


def answer_all(layout: Layout, answer: str | None) -> Layout:
    questions = find_outside_questions(layout)
    return apply_outside_answers(layout, questions, [answer] * len(questions))


def walked_off(layout: Layout) -> int:
    """Cells in the box that are off the map, whether anybody walked there or not."""
    grid = Grid.from_layout(layout)
    box = _box(layout, grid)
    return int((box & ~map_area(layout, grid)).sum())


@pytest.mark.parametrize("name", ASKED)
def test_ground_markers_walk_to_is_asked_about_one_question_per_region(name):
    layout, cells = ASKED[name]
    questions = find_outside_questions(layout)
    assert [round(q.area_m2 * 4) for q in questions] == cells  # biggest first
    assert all(q.gaps for q in questions)


@pytest.mark.parametrize("name", ASKED)
def test_nothing_goes_without_the_answer_and_part_of_the_map_keeps_it(name):
    layout, _ = ASKED[name]
    assert lost(layout) == 0
    assert lost(answer_all(layout, None)) == 0
    assert lost(answer_all(layout, "map")) == 0


@pytest.mark.parametrize("name", ASKED)
def test_outside_drops_the_region(name):
    layout, cells = ASKED[name]
    done = answer_all(layout, "outside")
    assert lost(done) == sum(cells)
    assert find_outside_questions(done) == []  # answered, so not asked again


@pytest.mark.parametrize("name", NOT_ASKED)
def test_no_question_and_nobodys_walk_changes(name):
    layout = NOT_ASKED[name]
    assert find_outside_questions(layout) == []
    assert lost(layout) == 0


@pytest.mark.parametrize(
    ("layout", "off"),
    [(slant_gap(1.0), 311), (sample("digital"), 376)],
    ids=["gap-the-grid-shuts", "digital-walled-off"],
)
def test_ground_nobody_walks_to_still_goes_without_asking(layout, off):
    assert walked_off(layout) == off


def test_each_region_goes_only_on_its_own_answer():
    layout, cells = ASKED["two-regions"]
    questions = find_outside_questions(layout)
    assert lost(apply_outside_answers(layout, questions, ["outside", "map"])) == cells[0]
    assert lost(apply_outside_answers(layout, questions, [None, "outside"])) == cells[1]


def test_the_6m_opening_is_not_closed_only_the_pocket_behind_the_short_wall_goes():
    layout, _ = ASKED["opening-6m-short-wall-behind"]
    (question,) = find_outside_questions(layout)
    assert question.gaps == (((8.0, 16.5), (10.0, 16.5)),)
    grid = RuleContext(answer_all(layout, "outside")).map_grid
    reached = np.isfinite(distance_field(grid, MARKERS["a"]))
    assert reached[grid.cell_of((5.0, 30.0))]  # the yard through the opening
    assert not reached[grid.cell_of((6.0, 10.0))]  # the pocket


def test_two_gaps_into_one_region_are_one_question_with_both_gaps():
    layout, _ = ASKED["two-gaps-one-region"]
    (question,) = find_outside_questions(layout)
    assert len(question.gaps) == 2


def test_the_paper_fixture_carries_the_answer_to_its_one_question():
    paper = sample("paper")
    assert find_outside_questions(paper) == []
    (question,) = find_outside_questions(ASKED["paper-sample"][0])
    assert list(paper.outside) == [question.point]
    assert question.area_m2 == 145.5
    assert question.gaps == (((12.4, 45.5), (10.0, 43.9)),)


def test_the_question_for_the_read_stage():
    (question,) = find_outside_questions(make(**SLANTED))
    ask = outside_ask(question)
    assert ask["kind"] == "outside"
    assert ask["question"].startswith("Is the tinted ground outside the map?")
    assert "55 m²" in ask["question"]
    assert [o["id"] for o in ask["options"]] == list(OPTIONS) == ["outside", "map"]
    area = ask["options"][0]["area"]
    assert area == ask["options"][1]["area"]
    assert area["area_m2"] == 55.25 and len(area["polygon"]) >= 3
    assert area["gaps"] == [[[6.0, 30.5], [8.0, 33.0]]]
    assert [[45.0, 36.0], [8.0, 33.0]] in area["walls"]  # the slanted wall, to draw round it
    grid = Grid.from_layout(make(**SLANTED))
    assert not map_area(answer_all(make(**SLANTED), "outside"), grid)[grid.cell_of(area["point"])]


def test_an_answer_must_be_an_option_and_one_per_question():
    layout = make(**SLANTED)
    questions = find_outside_questions(layout)
    with pytest.raises(ValueError, match="one of"):
        apply_outside_answers(layout, questions, ["yes"])
    with pytest.raises(ValueError, match="one answer"):
        apply_outside_answers(layout, questions, [])


def test_an_outside_point_on_the_markers_ground_does_nothing():
    layout = Layout.model_validate({**make(**SLANTED).model_dump(), "outside": [SLANTED["x"]]})
    assert lost(layout) == 0
    assert len(find_outside_questions(layout)) == 1


def test_ground_round_a_wall_end_on_the_old_box_joins_the_map_when_the_box_grows():
    # B 3 m above the wall's end: the bottom grows past it, and the wedge is walked round that end
    layout = corner_door(33.0, b=(40.0, 30.0))
    assert find_outside_questions(layout) == []
    assert lost(answer_all(layout, "outside")) == 0


def test_slivers_size_comes_from_config():
    cfg = load_config()
    cfg["map_area"]["min_ask_m2"] = 2.0
    assert [round(q.area_m2 * 4) for q in find_outside_questions(corner_door(31.0), cfg)] == [12]


def test_a_stored_point_drops_whatever_cut_off_region_it_lands_in_after_an_edit():
    (first,) = find_outside_questions(make(**SLANTED))
    # the edit closes the bottom-left gap and opens one in the slant: another gap, another region
    walls = SLANTED["walls"][:2] + [((45.0, 36.0), on_slant(33.0)), (on_slant(30.0), (8.0, 33.0))]
    edited = make(**dict(SLANTED, walls=walls + [((8.0, 33.0), (5.0, 5.0))]))
    (second,) = find_outside_questions(edited)
    assert second.gaps != first.gaps and second.area_m2 == 77.75
    kept = Layout.model_validate({**edited.model_dump(), "outside": [first.point]})
    assert find_outside_questions(kept) == []
    assert lost(kept) == 311


# --- answers that clash ---

CORNER = loose_outline(1619)  # 61.25 m² reached only through 51.25 and 48.25 m²
CLASHING = ["map", "outside", "outside"]


def test_two_outside_answers_that_cut_off_a_region_kept_on_the_map_clash():
    questions = find_outside_questions(CORNER)
    assert [q.area_m2 for q in questions] == [61.25, 51.25, 48.25]
    assert find_clashes(CORNER, questions, CLASHING) == [Clash(0, (1, 2))]
    assert find_clashes(CORNER, questions, [None, "outside", "outside"]) == [Clash(0, (1, 2))]
    ask = clash_ask(questions, CLASHING, Clash(0, (1, 2)))
    assert ask["kind"] == CLASH_KIND
    assert ask["question"] == "Your answers clash: is the tinted ground outside the map after all?"
    assert ask["note"].startswith("You said it is part of the map, but markers can reach it only")
    assert "ground you called outside: the 51\u00a0m² and the 48\u00a0m² (outlined)" in ask["note"]
    assert [(o["id"], o["label"]) for o in ask["options"]] == [
        ("outside", "Outside the map"),
        ("map:1", "Keep the 51\u00a0m² on the map"),
        ("map:2", "Keep the 48\u00a0m² on the map"),
    ]
    area = ask["options"][0]["area"]
    assert area["point"] == list(questions[0].point)
    assert [o["area_m2"] for o in area["others"]] == [51.25, 48.25]


# Regions as nodes and the markers' ground as "M"; c is "outside" but has nothing to do with R
CHAINS = {
    "two ways in": {"M": "a b c", "a": "A", "A": "R", "R": "B", "B": "b"},
    "one short way in": {"M": "a b c", "a": "A", "A": "R", "R": "B", "B": "b2", "b2": "b"},
}


def chain_clash(monkeypatch, links: dict[str, str]) -> tuple[list, list[str]]:
    """The geometry patched to a graph of regions, each one cell of a strip; a question each."""
    names = sorted({n for k, v in links.items() for n in (k, *v.split())} - {"M"})
    near: dict[str, set[str]] = {n: set() for n in [*names, "M"]}
    for k, v in links.items():
        for n in v.split():
            near[k].add(n)
            near[n].add(k)
    cells = {n: np.eye(1, len(names), i, dtype=bool) for i, n in enumerate(names)}
    point = {n: (float(i), 0.0) for i, n in enumerate(names)}

    def lost(layout, grid, config=None):  # the regions no walk from the markers reaches
        gone = {n for n in names if point[n] in [tuple(p) for p in layout.outside]}
        seen, todo = {"M"}, ["M"]
        while todo:
            for n in near[todo.pop()] - gone - seen:
                seen.add(n)
                todo.append(n)
        return np.logical_or.reduce([cells[n] for n in names if n not in seen])

    cut = [type("Cut", (), {"point": point[n], "region": cells[n]}) for n in names]
    monkeypatch.setattr("app.reader.outside.lost_ground", lost)
    monkeypatch.setattr("app.reader.outside.cut_off_ground", lambda *a, **k: cut)
    questions = [OutsideQuestion(10.0 + i, point[n], (), (), n) for i, n in enumerate(names)]
    return questions, names


@pytest.mark.parametrize(
    "links, blocking",
    [(CHAINS["two ways in"], "A B a b"), (CHAINS["one short way in"], "A a")],
    ids=list(CHAINS),
)
def test_keep_all_changes_only_the_outside_answers_that_cut_the_region_off(
    monkeypatch, links, blocking
):
    # every way in to R crosses two or more "outside" regions, so no one change keeps it
    questions, names = chain_clash(monkeypatch, links)
    answers = ["map" if n == "R" else "outside" for n in names]
    layout = make(**SLANTED)
    [clash] = find_clashes(layout, questions, answers)
    assert not clash.alone and sorted(names[j] for j in clash.by) == sorted(blocking.split())
    ask = clash_ask(questions, answers, clash)
    ids = ",".join(map(str, clash.by))
    assert [(o["id"], o["label"]) for o in ask["options"]] == [
        ("outside", "Outside the map"),
        (f"map:{ids}", "Keep all of that on the map"),
    ]
    clash, settled = settle_clashes(layout, questions, answers, [f"map:{ids}"])
    assert clash is None
    kept = {n for n, a in zip(names, settled, strict=True) if a == "map"}
    assert kept == {"R", *blocking.split()} and settled[names.index("c")] == "outside"


@pytest.mark.parametrize(
    "reply, answers, cells",
    [
        ("outside", ["outside", "outside", "outside"], 643),
        ("map:1", ["map", "map", "outside"], 180),
        ("map:2", ["map", "outside", "map"], 178),
        ("skip", CLASHING, 643),  # the answers stand: the region goes
    ],
)
def test_a_reply_to_the_clash_changes_one_answer(reply, answers, cells):
    questions = find_outside_questions(CORNER)
    assert settle_clashes(CORNER, questions, CLASHING, [])[0] == Clash(0, (1, 2))
    clash, settled = settle_clashes(CORNER, questions, CLASHING, [reply])
    assert (clash, settled) == (None, answers)
    assert lost(apply_outside_answers(CORNER, questions, settled)) == cells


@pytest.mark.parametrize(
    "answers",
    [
        [None, None, None],
        ["outside", None, None],
        ["map", "outside", "map"],
        ["outside", "outside", "map"],
        ["outside", "outside", "outside"],
    ],
)
def test_answers_that_cut_off_nothing_kept_do_not_clash(answers):
    assert find_clashes(CORNER, find_outside_questions(CORNER), answers) == []


def test_shared_ground_shown_with_another_question_is_no_clash():
    layout = make(**THREE_QUESTIONS)
    questions = find_outside_questions(layout)
    for answers in (["outside", "outside", "map"], ["map", "outside", "outside"]):
        assert find_clashes(layout, questions, answers) == []


def test_skipping_one_clash_lets_that_region_go_and_asks_about_the_next(monkeypatch):
    links = {"M": "a b c d", "a": "R1", "b": "R1", "c": "R2", "d": "R2"}
    questions, names = chain_clash(monkeypatch, links)
    answers = ["map" if n.startswith("R") else "outside" for n in names]
    layout, at = make(**SLANTED), {n: i for i, n in enumerate(names)}
    clashes = find_clashes(layout, questions, answers)
    assert [names[c.kept] for c in clashes] == ["R1", "R2"]
    second = settle_clashes(layout, questions, answers, ["skip"])
    assert second == (Clash(at["R2"], (at["c"], at["d"])), answers)
    assert settle_clashes(layout, questions, answers, ["skip", "outside"])[0] is None
    clash, settled = settle_clashes(layout, questions, answers, ["skip", f"map:{at['c']}"])
    assert clash is None and [settled[at[n]] for n in "abcd"] == [
        "outside",
        "outside",
        "map",
        "outside",
    ]
    clash, settled = settle_clashes(layout, questions, answers, [f"map:{at['a']}", "skip"])
    assert clash is None and [settled[at[n]] for n in "abcd"] == [
        "map",
        "outside",
        "outside",
        "outside",
    ]
    assert settle_clashes(layout, questions, answers, [f"map:{at['a']}"])[0].kept == at["R2"]


def sized(*regions: tuple[float, tuple[float, float]]) -> list[OutsideQuestion]:
    """A kept region first, then the clashing ones: (m², point)."""
    return [OutsideQuestion(61.0, (0.0, 0.0), (), (), "")] + [
        OutsideQuestion(m2, point, (), (), "") for m2, point in regions
    ]


@pytest.mark.parametrize(
    "regions, names",
    [
        (((48.5, (0.0, 9.0)), (51.25, (9.0, 0.0))), ["49 m²", "51 m²"]),  # half up, as the app
        (((48.25, (0.0, 9.0)), (48.0, (9.0, 0.0))), ["48.3 m²", "48.0 m²"]),  # a tenth apart
        (
            ((48.25, (2.0, 9.0)), (48.25, (30.0, 8.0))),
            ["48.3 m² on the left", "48.3 m² on the right"],
        ),
        (
            ((48.25, (2.0, 2.0)), (48.25, (3.0, 30.0))),
            ["48.3 m² at the top", "48.3 m² at the bottom"],
        ),
    ],
)
def test_clashing_sizes_round_half_up_and_never_read_the_same(regions, names):
    ask = clash_ask(sized(*regions), ["map", "outside", "outside"], Clash(0, (1, 2)))
    buttons = [o["label"].replace(" ", " ") for o in ask["options"][1:]]
    assert buttons == [f"Keep the {n} on the map" for n in names]
    outlines = [o["label"].replace(" ", " ") for o in ask["options"][0]["area"]["others"]]
    assert outlines == [" ".join(n.split()[:2]) for n in names]  # the size, where it is drawn
