"""The sketch-reading eval command on two small fixtures: both arms, skips, letter mistakes, log."""

import re
from dataclasses import replace
from math import radians
from pathlib import Path

import pytest
from PIL import Image, ImageOps

from app.evals import sketch_eval as ev
from app.evals.results import read_results
from app.evals.sketch_fit import Similarity
from app.evals.sketch_match import Plan, gaps_of, key_walls
from app.layout import Layout
from app.reader import load_image, read_sketch
from app.reader.markers import ask_letters

FIXTURES = Path(__file__).parent / "fixtures"
SAMPLES = Path(__file__).resolve().parents[2] / "docs" / "samples"


def sample_case(name: str) -> ev.Case:
    key = Plan.from_layout(
        Layout.model_validate_json((FIXTURES / f"{name}-sketch.layout.json").read_text())
    )
    return ev.Case(f"{name}-sketch", "generated", key, SAMPLES / f"{name}-sketch.png")


@pytest.fixture(scope="module")
def jev() -> ev.Jev:
    return ev.Jev(live=False, run_id="test")


@pytest.fixture(scope="module")
def digital(jev: ev.Jev) -> ev.CaseResult:
    return ev.run_case(sample_case("digital"), jev)


def arm(result: ev.CaseResult, name: str) -> ev.ArmResult:
    return next(a for a in result.arms if a.arm == name)


def test_both_arms_score_a_sample_from_the_recorded_answers(digital: ev.CaseResult) -> None:
    code, jev = arm(digital, ev.CODE), arm(digital, ev.JEV)
    assert jev.score and jev.score.walls.f1 == 1.0 and jev.score.covers.f1 == 1.0
    assert jev.markers == {"A": True, "B": True, "X": True} and jev.letter_mistake is False
    assert code.score and code.markers == {"A": True, "B": True, "X": True}
    assert code.score.walls.f1 < 1.0  # the letters' strokes stay as extra walls without Jev
    assert code.letter_mistake is None  # no letters asked


def test_the_paper_sample_is_scored_too(jev: ev.Jev) -> None:
    result = ev.run_case(sample_case("paper"), jev)
    for a in result.arms:
        assert a.score is not None and 0 < a.score.walls.f1 < 1 and a.score.covers.tp > 0


def unrecorded_case(tmp_path: Path) -> ev.Case:
    """A generated sketch turned left to right: the same key and a reading no recording has."""
    case = next(c for c in ev.generated_cases() if c.id == "arena-digital")
    assert case.image is not None
    turned = tmp_path / "arena-turned.png"
    ImageOps.mirror(Image.open(case.image)).save(turned)
    return replace(case, image=turned)


def test_a_sketch_without_a_recording_is_skipped_for_jev_not_failed(
    tmp_path: Path, jev: ev.Jev
) -> None:
    case = unrecorded_case(tmp_path)
    result = ev.run_case(case, jev)
    assert arm(result, ev.CODE).score is not None
    missing = arm(result, ev.JEV)
    assert missing.skipped == "not recorded" and missing.score is None and missing.markers is None
    assert missing.requests == 0 and missing.cost_usd == 0.0
    checks = [r for r in logged(tmp_path, [result]) if r["metric"] == "fit_check"]
    assert len(checks) == 1 and checks[0]["value"] < ev.FIT_CHECK_M and checks[0]["unit"] == "m"


class Fixed:
    """A Jev stand-in that answers with the letters it is given."""

    def __init__(self, letters) -> None:
        self.given = letters

    def letters(self, reading, case_id):
        return self.given, 0, 0.0


def test_a_swap_passes_the_count_check_and_a_missing_letter_is_caught(jev: ev.Jev) -> None:
    case = sample_case("digital")
    reading = read_sketch(load_image(case.image))
    letters = ask_letters(reading, jev.replay)
    swap = {"A": "B", "B": "A"}
    swapped = [replace(x, label=swap.get(x.label, x.label)) for x in letters]
    out = ev.jev_arm(case.key, reading, case.id, Fixed(swapped))
    assert out.letter_mistake and out.caught is False and not out.count_failure
    assert out.markers == {"A": False, "B": False, "X": True}
    dropped = [replace(x, label="other") if x.label == "X" else x for x in letters]
    out = ev.jev_arm(case.key, reading, case.id, Fixed(dropped))
    assert out.letter_mistake and out.caught is True and out.count_failure
    assert out.score is None and out.markers is None and out.skipped == "count check failed"


def test_hand_drawn_maps_without_a_photo_are_skipped(tmp_path: Path, jev: ev.Jev) -> None:
    cases = ev.hand_cases(photos=tmp_path)
    assert len(cases) == 8 and all(c.image is None for c in cases)
    result = ev.run_case(cases[0], jev)
    assert result.skipped == "no photo yet" and not result.arms


def test_photos_are_cases_by_map_and_medium_top_level_only(tmp_path: Path) -> None:
    for name in ("01-lanes-paper.png", "01-lanes-tablet.png", "02-diagonals-whiteboard.png"):
        (tmp_path / name).write_bytes(b"x")
    (tmp_path / "freehand").mkdir()
    (tmp_path / "freehand" / "03-rooms-paper.png").write_bytes(b"x")
    (tmp_path / "05-courtyard-paper.jpg").write_bytes(b"x")
    cases = {c.id: c for c in ev.hand_cases(photos=tmp_path)}
    assert [i for i, c in cases.items() if c.image] == [
        "01-lanes-paper",
        "01-lanes-tablet",
        "02-diagonals-whiteboard",
    ]
    assert cases["05-courtyard"].image is None and cases["03-rooms"].image is None
    assert "02-diagonals" not in cases


def test_the_log_gets_valid_lines_with_the_bar_on_the_jev_arm_only(
    tmp_path: Path, jev: ev.Jev, digital: ev.CaseResult
) -> None:
    skipped = ev.run_case(ev.hand_cases(photos=tmp_path)[0], jev)
    results = [digital, skipped]
    path = tmp_path / "log.jsonl"
    log = ev.Logger("test-run", "cmd", path, "abc1234")
    for r in results:
        ev.log_case(log, r)
    ev.log_sets(log, results)
    rows = read_results(path)
    assert len(rows) == log.rows and {r["eval"] for r in rows} == {"sketch-reading"}
    sets = {(r["arm"], r["metric"]): r for r in rows if r["case"] == "set:generated"}
    assert sets[("code+jev", "wall_f1")]["passed"] is True
    assert sets[("code", "wall_f1")]["passed"] is None
    assert sets[("code+jev", "marker_accuracy")]["value"] == 1.0
    assert not [r for r in rows if r["case"] == "set:hand-drawn"]  # nothing scored there
    skips = [r for r in rows if r["metric"] == "skipped"]
    assert skips and all(r["passed"] is None and r["unit"] == "no photo yet" for r in skips)
    jev_rows = [r for r in rows if r["arm"] == "code+jev" and r["case"] == "digital-sketch"]
    assert all(r["prompt_versions"] and r["provider"] == "openrouter" for r in jev_rows)
    assert {r["cost_usd"] for r in jev_rows if r["metric"] == "jev_requests"} == {0.0}


def test_every_line_of_a_case_that_sent_a_request_is_live_even_at_no_cost(
    tmp_path: Path, digital: ev.CaseResult
) -> None:
    sent_arms = [replace(a, requests=int(a.arm == ev.JEV), cost_usd=0.0) for a in digital.arms]
    sent = replace(digital, case=replace(digital.case, id="sent"), arms=sent_arms)
    path = tmp_path / "log.jsonl"
    log = ev.Logger("test-run", "cmd", path, "abc1234")
    ev.log_case(log, digital)
    ev.log_case(log, sent)
    rows = read_results(path)
    modes = {c: {r["mode"] for r in rows if r["case"] == c} for c in ("digital-sketch", "sent")}
    assert modes == {"digital-sketch": {"replay"}, "sent": {"live"}}
    assert {r["arm"] for r in rows if r["case"] == "sent"} == {ev.CODE, ev.JEV}  # code lines too
    ev.log_sets(log, [digital])
    ev.log_sets(log, [sent])
    sets = [r["mode"] for r in read_results(path) if r["case"] == "set:generated"]
    assert set(sets[: len(sets) // 2]) == {"replay"} and set(sets[len(sets) // 2 :]) == {"live"}


def test_a_mistake_the_count_check_stops_is_counted_in_the_set(tmp_path: Path) -> None:
    stopped = ev.ArmResult(
        ev.JEV, skipped="count check failed", count_failure=True, letter_mistake=True, caught=True
    )
    passed = ev.ArmResult(ev.JEV, letter_mistake=True, caught=False)
    result = ev.CaseResult(sample_case("digital"), arms=[stopped, passed])
    t = ev.totals([result], "generated", ev.JEV)
    assert (t.count_failures, t.mistakes, t.caught) == (1, 2, 1)
    log = ev.Logger("r", "c", tmp_path / "l.jsonl", "abc")
    ev.log_sets(log, [result])
    rows = {r["metric"]: r["value"] for r in read_results(tmp_path / "l.jsonl")}
    assert rows["count_check_catch_rate"] == 0.5


def test_live_asks_only_for_what_is_not_recorded_and_counts_the_spend(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    import json

    import httpx2

    from app.llm.decision import DecisionClient
    from app.settings import Settings

    seen = []

    def handler(request: httpx2.Request) -> httpx2.Response:
        body = json.loads(request.content)
        seen.append(body)
        choice = {"choice": "other", "probabilities": {"other": 1.0}, "confidence": 0.9}
        answers = {name: {"type": "choice", **choice} for name in body["questions"]}
        return httpx2.Response(200, json={"answers": answers, "usage": {"cost": 0.0004}})

    def settings(**kw) -> Settings:
        mode = "replay" if kw.get("model_mode") == "replay" else "live"
        return Settings(_env_file=None, openrouter_api_key="sk-test-FAKE", model_mode=mode)

    def client(s, ledger=None):
        if s.model_mode == "replay":
            return DecisionClient(s, ledger=ledger)
        return DecisionClient(s, ledger=ledger, transport=httpx2.MockTransport(handler))

    monkeypatch.setattr(ev, "Settings", settings)
    monkeypatch.setattr(ev, "DecisionClient", client)
    live = ev.Jev(live=True, run_id="t")
    recorded = read_sketch(load_image(sample_case("digital").image))
    letters, requests, cost = live.letters(recorded, "digital-sketch")
    assert (requests, cost, len(seen)) == (0, 0.0, 0)  # recorded: no request
    missing = unrecorded_case(tmp_path)
    letters, requests, cost = live.letters(read_sketch(load_image(missing.image)), missing.id)
    assert (requests, len(seen)) == (1, 1) and cost == pytest.approx(0.0004)
    assert len(letters) == len(seen[0]["questions"])


@pytest.fixture(scope="module")
def digital_reading():
    return read_sketch(load_image(SAMPLES / "digital-sketch.png"))


def hand_case(monkeypatch: pytest.MonkeyPatch, reading, moved: Similarity) -> ev.Case:
    """The digital sample as a photo of a hand drawing whose key sits in another frame."""
    monkeypatch.setattr(ev, "read_sketch", lambda image: reading)
    monkeypatch.setattr(ev, "load_image", lambda path: None)
    key = sample_case("digital").key.moved(moved)
    return ev.Case("digital-hand", "hand-drawn", key, SAMPLES / "digital-sketch.png")


def logged(tmp_path: Path, results: list[ev.CaseResult]) -> list[dict]:
    """The results logged, after checking no two lines share run, arm, case and metric."""
    log = ev.Logger("test-run", "cmd", tmp_path / "log.jsonl", "abc1234")
    for r in results:
        ev.log_case(log, r)
    ev.log_sets(log, results)
    rows = read_results(tmp_path / "log.jsonl")
    keys = [(r["run_id"], r.get("arm"), r.get("case"), r["metric"]) for r in rows]
    assert len(rows) == log.rows and len(keys) == len(set(keys))
    return rows


def test_a_photo_is_fitted_placed_scored_and_logged(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, jev: ev.Jev, digital_reading
) -> None:
    case = hand_case(monkeypatch, digital_reading, Similarity(1.25, radians(-4), -10.0, 5.0))
    result = ev.run_case(case, jev)
    assert result.fit and result.fit.ok and result.fit_check is None
    assert result.fit.scale == pytest.approx(0.8, abs=0.01)
    assert result.fit.turn_deg == pytest.approx(4.0, abs=0.2)
    code, with_jev = arm(result, ev.CODE), arm(result, ev.JEV)
    assert with_jev.score and with_jev.score.walls.f1 == 1.0 and with_jev.score.covers.f1 == 1.0
    assert with_jev.markers == {"A": True, "B": True, "X": True}
    assert code.score and code.score.walls.fn == 0 and code.markers == with_jev.markers
    rows = logged(tmp_path, [result])
    mine = {(r["arm"], r["metric"]): r for r in rows if r["case"] == "digital-hand"}
    assert mine[("code", "fit_scale")]["value"] == pytest.approx(0.8, abs=0.01)
    assert ("code", "fit_failed") not in mine and mine[("code+jev", "wall_f1")]["value"] == 1.0
    assert {r["case"] for r in rows if r["metric"] == "scored"} == {"set:hand-drawn"}


def test_a_failed_fit_makes_every_key_item_a_miss_and_is_logged(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, jev: ev.Jev, digital_reading
) -> None:
    case = hand_case(monkeypatch, digital_reading, Similarity(1.0, radians(30), 0.0, 0.0))
    result = ev.run_case(case, jev)
    assert result.fit and not result.fit.ok and result.fit.reason == "turned"
    openings = len(gaps_of(case.key))
    for a in result.arms:
        assert a.score and a.requests == 0
        assert (a.score.walls.tp, a.score.covers.tp, a.score.covers.fn) == (0, 0, 3)
        assert a.score.walls.fn == len(key_walls(case.key.walls)) + openings
        assert a.markers == {"A": False, "B": False, "X": False}
    rows = logged(tmp_path, [result])
    failed = [r for r in rows if r["metric"] == "fit_failed"]
    assert len(failed) == 1 and failed[0]["unit"] == "turned" and failed[0]["arm"] == "code"
    assert {r["value"] for r in rows if r["metric"] == "wall_f1"} == {0.0}


def test_every_sketch_without_perspective_passes_the_fit_check_and_a_miss_stops_the_run(
    jev: ev.Jev,
) -> None:
    flat = [c for c in ev.generated_cases() if c.unwarped is not None]
    assert len(flat) == 20 and all("paper" not in c.id and "whiteboard" not in c.id for c in flat)
    assert all(ev.fit_check(c.unwarped, c.key) < ev.FIT_CHECK_M for c in flat)
    case = flat[0]
    stretched = replace(case, key=case.key.moved(lambda p: p * [1.05, 1.0]))
    with pytest.raises(ev.ScorerBug, match=case.id):
        ev.run_case(stretched, jev)


def test_each_run_gets_its_own_id(capsys: pytest.CaptureFixture[str]) -> None:
    assert ev.main(["--only", "no-such-sketch", "--no-log"]) == 0
    out = capsys.readouterr().out
    assert re.search(r"run sketch-reading-\d{4}-\d{2}-\d{2}-\d{6}: 0 sketches", out)
