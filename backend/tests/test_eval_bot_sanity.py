"""The bot-sanity eval: its cases build, its bars read the shares right, and its lines are valid."""

import pytest

from app.evals.results import validate_result
from tests.eval_bot_sanity import CASES, MIRRORED_BAR, failure_row, main, outside_band, rows

RESULT = {
    "normal": {"a_win_rate": 0.48, "a_win_ci95": [0.46, 0.50]},
    "swapped": {"a_win_rate": 0.56, "a_win_ci95": [0.54, 0.58]},
    "spawn_a_win_rate": 0.46,
    "spawn_a_win_ci95": [0.44, 0.48],
}


def case(kind: str):
    return next(c for c in CASES if c.kind == kind)


def test_every_case_is_a_valid_layout_and_names_are_unique() -> None:
    assert len({c.name for c in CASES}) == len(CASES)
    for c in CASES:
        assert c.layout().markers.spawn_a != c.layout().markers.spawn_b


def test_kinds_cover_the_eval_maps_and_the_planted_fixtures() -> None:
    names = {c.name for c in CASES if c.kind == "planted"}
    assert {"06-no-cover-a", "07-x-near-b", "08-spawn-a-open"} <= names
    assert {"planted-no-cover-a", "planted-x-near-b"} <= names
    assert {"01-lanes", "03-rooms", "06-no-cover-a-base"} <= {
        c.name for c in CASES if c.kind == "mirrored"
    }


def test_a_planted_share_is_caught_only_when_its_whole_interval_is_outside() -> None:
    assert outside_band([0.30, 0.44]) and outside_band([0.56, 0.70])
    assert not outside_band([0.44, 0.46]) and not outside_band([0.50, 0.60])
    assert not outside_band(None)


def test_mirrored_rows_pass_per_share_and_planted_only_on_the_pooled_interval() -> None:
    mirrored = {r["metric"]: r for r in rows(case("mirrored"), RESULT, "r", 1.0, "abc")}
    assert mirrored["share_as_laid_out"]["passed"] is True
    assert mirrored["share_swapped"]["passed"] is False  # 56 % is outside 45-55
    assert mirrored["share_spawn_a"]["passed"] is True
    assert mirrored["share_spawn_a_ci95_low"]["passed"] is None
    assert mirrored["share_spawn_a"]["pass_bar"] == MIRRORED_BAR
    planted = {r["metric"]: r for r in rows(case("planted"), RESULT, "r", 1.0, "abc")}
    assert planted["share_spawn_a"]["passed"] is False  # [44, 48] reaches into the band
    assert planted["share_as_laid_out"]["passed"] is None
    assert len(planted) == 9


def test_every_row_is_a_valid_log_line() -> None:
    for kind in ("mirrored", "planted"):
        for row in rows(case(kind), RESULT, "r", 1.0, "abc"):
            validate_result(row)
    validate_result(failure_row(case("planted"), "r", 2.0, "abc", "PlaytestError"))


def test_an_unknown_case_name_stops_before_playing(capsys: pytest.CaptureFixture) -> None:
    assert main(["--maps", "no-such-map", "--no-log"]) == 2
    assert "no-such-map" in capsys.readouterr().err
