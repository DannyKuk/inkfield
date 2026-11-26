"""The pipeline's check and playtest stages: real rule results, real bot numbers, progress events.

Bots play a handful of rounds on small batches here; the default tests never run a long playtest.
"""

import asyncio
import json
import time
from pathlib import Path
from typing import Any

import pytest

from app.agent import check_stage, playtest_stage
from app.agent.runs import PipelineRunner, RunStatus
from app.bots import PlaytestResult, run
from app.layout import Layout
from app.rules.base import check
from app.settings import Settings
from tests.test_bots_sim import mirrored

FIXTURES = Path(__file__).parent / "fixtures"
SAMPLES = ("paper-sketch", "digital-sketch")


def sample(name: str) -> dict[str, Any]:
    return json.loads((FIXTURES / f"{name}.layout.json").read_text())


@pytest.fixture
def small_batches(monkeypatch: pytest.MonkeyPatch) -> None:
    """Two batches of 6 rounds per arrangement: few enough to play in this process."""
    monkeypatch.setattr(playtest_stage, "BATCHES", 2)
    monkeypatch.setattr(playtest_stage, "ROUNDS_PER_BATCH", 6)


@pytest.mark.real_stages
@pytest.mark.parametrize("name", SAMPLES)
def test_check_reports_every_rule_and_passes_on_the_must_rules(name: str) -> None:
    layout = sample(name)
    report = check_stage.check_layout(layout)
    results = check(Layout.model_validate(layout))
    assert [r["id"] for r in report["rules"]] == [r.id for r in results]
    assert report["rules"][0].keys() >= {"id", "name", "kind", "passed", "explanation", "location"}
    must_ok = all(r.passed for r in results if r.kind == "must")
    assert report["passed"] is must_ok
    json.dumps(report)  # plain JSON, as the checkpoint stores it


@pytest.mark.real_stages
def test_a_failed_suggest_rule_does_not_fail_the_check() -> None:
    report = check_stage.check_layout(sample("paper-sketch"))
    failed = {r["id"]: r["kind"] for r in report["rules"] if not r["passed"]}
    assert failed and "suggest" in failed.values()  # rule 8 fails on this sample
    assert report["passed"] is all(k == "suggest" for k in failed.values())


def test_merged_batches_add_up() -> None:
    layout = mirrored()
    a = run(layout, rounds=6, seed=1, workers=1)
    b = run(layout, rounds=6, seed=2, workers=1)
    both = playtest_stage.merge([a, b])
    assert both.rounds == 12
    assert both.normal.a_wins == a.normal.a_wins + b.normal.a_wins
    assert both.swapped.draws == a.swapped.draws + b.swapped.draws
    assert both.normal.kills == a.normal.kills + b.normal.kills
    for part in ("normal", "swapped"):
        side = getattr(both, part)
        assert side.endings == {
            k: getattr(a, part).endings.get(k, 0) + getattr(b, part).endings.get(k, 0)
            for k in side.endings
        }
    total = lambda r: sum(map(sum, r.kill_zones.counts))  # noqa: E731
    assert total(both) == total(a) + total(b)
    wins = both.normal.a_wins + both.swapped.b_wins
    decided = both.normal.a_wins + both.normal.b_wins + both.swapped.a_wins + both.swapped.b_wins
    assert both.spawn_a_win_rate == pytest.approx(wins / decided)
    assert both.round_s == pytest.approx((a.round_s + b.round_s) / 2)


def test_merging_one_batch_changes_nothing() -> None:
    result = run(mirrored(), rounds=6, seed=3, workers=1)
    assert playtest_stage.merge([result]).to_dict() == result.to_dict()


@pytest.mark.parametrize(
    ("rate", "fair"), [(0.5, True), (0.45, True), (0.55, True), (0.6, False), (0.4, False)]
)
def test_fair_is_the_band_around_half(rate: float, fair: bool) -> None:
    result = run(mirrored(), rounds=2, seed=0, workers=1)
    assert (
        playtest_stage.is_fair(PlaytestResult(**{**vars(result), "spawn_a_win_rate": rate})) is fair
    )
    assert not playtest_stage.is_fair(PlaytestResult(**{**vars(result), "spawn_a_win_rate": None}))


@pytest.mark.real_stages
@pytest.mark.usefixtures("small_batches")
def test_playtest_reports_bot_numbers_and_progress_per_batch() -> None:
    ticks: list[float] = []
    report = asyncio.run(
        playtest_stage.playtest_layout(mirrored().model_dump(mode="json"), 1, ticks.append)
    )
    assert ticks == [0.5, 1.0]
    assert report["rounds"] == 12 and isinstance(report["fair"], bool)
    assert report["normal"]["rounds"] == report["swapped"]["rounds"] == 12
    assert report["kill_zones"]["counts"]
    json.dumps(report)


@pytest.mark.real_stages
@pytest.mark.usefixtures("small_batches")
def test_playtest_is_repeatable_and_a_round_has_its_own_seeds() -> None:
    layout = mirrored().model_dump(mode="json")

    def play(round_no: int) -> dict[str, Any]:
        return asyncio.run(playtest_stage.playtest_layout(layout, round_no, lambda _: None))

    assert play(1) == play(1)
    assert play(1)["seed"] != play(2)["seed"]


@pytest.mark.real_stages
def test_playtest_leaves_the_event_loop_free(monkeypatch: pytest.MonkeyPatch) -> None:
    quick = run(mirrored(), rounds=2, seed=0, workers=1)

    def slow(*args: Any) -> PlaytestResult:
        time.sleep(0.3)
        return quick

    monkeypatch.setattr(playtest_stage, "run", slow)
    monkeypatch.setattr(playtest_stage, "BATCHES", 2)

    async def go() -> int:
        beats = 0

        async def heartbeat() -> None:
            nonlocal beats
            while True:
                await asyncio.sleep(0.02)
                beats += 1

        task = asyncio.create_task(heartbeat())
        await playtest_stage.playtest_layout(mirrored().model_dump(mode="json"), 1, lambda _: None)
        task.cancel()
        return beats

    assert asyncio.run(go()) >= 10  # 0.6 s of bots while the loop kept ticking


@pytest.mark.real_stages
@pytest.mark.usefixtures("small_batches")
def test_a_run_carries_real_rule_results_and_bot_numbers_with_progress(tmp_path: Path) -> None:
    settings = Settings(_env_file=None, data_dir=tmp_path / "data")

    async def go() -> tuple[dict[str, Any], list[Any]]:
        async with PipelineRunner.open(settings) as runner:
            run_id, graph_input = runner.create(layout=sample("digital-sketch"))
            view = await runner.run(run_id, graph_input)
            while view.status is RunStatus.WAITING:
                assert view.question
                view = await runner.answer(run_id, view.question["interrupt_id"], "skip")
            assert view.status is RunStatus.DONE
            return await runner.state(run_id), runner.history.after(run_id)

    state, events = asyncio.run(go())
    ids = [r["id"] for r in state["check"]["rules"]]
    assert ids == sorted(ids) and len(ids) >= 10
    assert state["playtest"]["rounds"] == 12 and state["playtest"]["kill_zones"]["counts"]
    first = [
        e.data["progress"]
        for e in events
        if e.event == "progress" and e.data["stage"] == "playtest"
    ]
    assert first[:3] == [0.0, 0.5, 1.0]
