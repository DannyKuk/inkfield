"""The pipeline's check and playtest stages: real rule results, real bot numbers, progress events.

Bots play a handful of rounds on small batches here; the default tests never run a long playtest.
"""

import asyncio
import dataclasses
import json
import os
import signal
import subprocess
import time
from pathlib import Path
from typing import Any

import pytest

from app.agent import check_stage, playtest_stage, stubs
from app.agent.runs import PipelineRunner, RunStatus
from app.bots import PlaytestResult, run
from app.bots.playtest import wilson
from app.layout import Layout
from app.rules.base import RuleResult, check
from app.settings import Settings
from tests.test_bots_sim import mirrored

FIXTURES = Path(__file__).parent / "fixtures"
SAMPLES = ("paper-sketch", "digital-sketch")


def sample(name: str) -> dict[str, Any]:
    return json.loads((FIXTURES / f"{name}.layout.json").read_text())


def mirrored_json() -> dict[str, Any]:
    return mirrored().model_dump(mode="json")


def play(round_no: int = 1, on_progress: Any = lambda _: None) -> dict[str, Any]:
    return asyncio.run(playtest_stage.playtest_layout(mirrored_json(), round_no, on_progress))


@pytest.fixture
def small_batches(monkeypatch: pytest.MonkeyPatch) -> None:
    """Two batches of 6 rounds per arrangement."""
    monkeypatch.setattr(playtest_stage, "BATCHES", 2)
    monkeypatch.setattr(playtest_stage, "ROUNDS_PER_BATCH", 6)


def shape(value: Any) -> Any:
    """The keys of a result, nested; a list stands for its first item."""
    if isinstance(value, dict):  # `endings` keys only the ways the rounds happened to end
        return {k: None if k == "endings" else shape(v) for k, v in value.items()}
    if isinstance(value, list) and value and isinstance(value[0], dict):
        return [shape(value[0])]
    return None


# check


@pytest.mark.real_stages
@pytest.mark.parametrize("name", SAMPLES)
def test_check_reports_every_rule(name: str) -> None:
    layout = sample(name)
    report = check_stage.check_layout(layout)
    results = check(Layout.model_validate(layout))
    assert [r["id"] for r in report["rules"]] == [r.id for r in results]
    assert report["rules"][0].keys() >= {"id", "name", "kind", "passed", "explanation", "location"}
    assert report["passed"] is all(r.passed for r in results if r.kind == "must")
    json.dumps(report)  # plain JSON, as the checkpoint stores it


def rule(rule_id: int, kind: str, passed: bool) -> RuleResult:
    return RuleResult(rule_id, f"rule {rule_id}", kind, passed, 1.0, 0.0, "m", "text")  # type: ignore[arg-type]


@pytest.mark.real_stages
@pytest.mark.parametrize(
    ("results", "passed"),
    [
        ([rule(1, "must", True), rule(4, "suggest", False), rule(8, "suggest", False)], True),
        ([rule(1, "must", False), rule(4, "suggest", True)], False),
        ([rule(1, "must", True), rule(2, "must", True)], True),
    ],
)
def test_only_a_failed_must_rule_fails_the_check(
    monkeypatch: pytest.MonkeyPatch, results: list[RuleResult], passed: bool
) -> None:
    monkeypatch.setattr(
        check_stage, "load_rules", lambda: {r.id: lambda ctx, r=r: r for r in results}
    )
    report = check_stage.check_layout(sample("digital-sketch"))
    assert report["passed"] is passed
    assert [r["id"] for r in report["rules"]] == [r.id for r in results]


# the stand-in answers have the shape of the real ones


@pytest.mark.real_stages
@pytest.mark.usefixtures("small_batches")
def test_fixture_answers_have_the_shape_of_the_real_stages() -> None:
    assert shape(stubs.check_layout({})) == shape(
        check_stage.check_layout(sample("digital-sketch"))
    )
    real = play()
    for round_no in (1, 2, 5):
        assert shape(stubs.playtest(round_no)) == shape(real)
    fair = [stubs.playtest(n)["fair"] for n in (1, 2, 3, 4, 5)]
    assert fair == [False, False, False, False, True]  # unfair through the last round, then fair


# merging batches


def test_merged_batches_of_unequal_size_add_up_and_weigh_by_size() -> None:
    layout = mirrored()
    a = run(layout, rounds=4, seed=1, workers=1)
    b = run(layout, rounds=16, seed=2, workers=1)
    both = playtest_stage.merge([a, b])
    assert both.rounds == 20

    for name in ("normal", "swapped"):
        sa, sb, side = getattr(a, name), getattr(b, name), getattr(both, name)
        assert (side.a_wins, side.b_wins, side.kills) == (
            sa.a_wins + sb.a_wins,
            sa.b_wins + sb.b_wins,
            sa.kills + sb.kills,
        )
        assert side.a_win_ci95 == wilson(side.a_wins, side.a_wins + side.b_wins)
        assert side.endings == {
            k: sa.endings.get(k, 0) + sb.endings.get(k, 0) for k in {*sa.endings, *sb.endings}
        }
        weighted = (sa.round_s * 4 + sb.round_s * 16) / 20
        assert side.round_s == pytest.approx(weighted)
        assert side.round_s != pytest.approx((sa.round_s + sb.round_s) / 2)

    sides = [both.normal, both.swapped]
    near = [(s.kills_near_x, s.kills) for s in sides]
    assert both.kills_near_x == pytest.approx(sum(v * w for v, w in near) / sum(w for _, w in near))
    contact = [(s.first_contact_s, s.first_contact_rounds) for s in sides]
    assert both.first_contact_s == pytest.approx(
        sum(v * w for v, w in contact) / sum(w for _, w in contact)
    )
    wins = both.normal.a_wins + both.swapped.b_wins
    decided = sum(s.a_wins + s.b_wins for s in sides)
    assert both.spawn_a_win_rate == pytest.approx(wins / decided)
    assert both.spawn_a_win_ci95 == wilson(wins, decided)
    assert sum(map(sum, both.kill_zones.counts)) == sum(
        sum(map(sum, p.kill_zones.counts)) for p in (a, b)
    )


def test_merging_one_batch_changes_nothing() -> None:
    result = run(mirrored(), rounds=6, seed=3, workers=1)
    assert playtest_stage.merge([result]).to_dict() == result.to_dict()


# fair


def with_rates(normal: float | None, swapped: float | None, pooled: float | None) -> PlaytestResult:
    base = run(mirrored(), rounds=2, seed=0, workers=1)
    return dataclasses.replace(
        base,
        normal=dataclasses.replace(base.normal, a_win_rate=normal),
        swapped=dataclasses.replace(base.swapped, a_win_rate=swapped),
        spawn_a_win_rate=pooled,
    )


@pytest.mark.parametrize(
    ("rates", "fair"),
    [
        ((0.5, 0.5, 0.5), True),
        ((0.45, 0.55, 0.5), True),
        ((0.6, 0.6, 0.5), False),  # team A wins 60% either way: a bot bias that pools to 50%
        ((0.6, 0.4, 0.6), False),  # the spawn_a side wins 60% both ways
        ((0.5, 0.6, 0.5), False),
        ((0.5, 0.5, 0.44), False),
        ((None, 0.5, 0.5), False),
        ((0.5, 0.5, None), False),
    ],
)
def test_fair_needs_all_three_shares_in_the_band(
    rates: tuple[float | None, float | None, float | None], fair: bool
) -> None:
    assert playtest_stage.is_fair(with_rates(*rates)) is fair


def test_the_playtest_plays_4000_rounds_per_side_in_4_batches() -> None:
    """At 1000 rounds per side one seed's share moves by about 1.6 points (one sd): too much."""
    assert (playtest_stage.BATCHES, playtest_stage.ROUNDS_PER_BATCH) == (4, 1000)


# the stage itself (bots in a child process)


@pytest.mark.real_stages
@pytest.mark.usefixtures("small_batches")
def test_playtest_reports_bot_numbers_and_progress_per_batch() -> None:
    ticks: list[float] = []
    report = play(on_progress=ticks.append)
    assert ticks == [0.5, 1.0]
    assert report["rounds"] == 12 and isinstance(report["fair"], bool)
    assert report["normal"]["rounds"] == report["swapped"]["rounds"] == 12
    assert report["kill_zones"]["counts"]
    json.dumps(report)


@pytest.mark.real_stages
@pytest.mark.usefixtures("small_batches")
def test_playtest_is_repeatable_and_a_fix_round_has_its_own_seeds() -> None:
    assert play(1) == play(1)
    assert [b["seed"] for b in play(1)["batches"]] == [2, 3]
    assert [b["seed"] for b in play(2)["batches"]] == [4, 5]
    assert play(1) != play(2)


@pytest.mark.real_stages
def test_a_single_batch_is_what_the_bots_give_for_its_seed(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(playtest_stage, "BATCHES", 1)
    monkeypatch.setattr(playtest_stage, "ROUNDS_PER_BATCH", 6)
    report = play(round_no=5)
    assert report["batches"] == [{"seed": 5, "rounds": 6}]
    expected = run(mirrored(), rounds=6, seed=5).to_dict()
    del expected["seed"]
    for side in ("normal", "swapped"):
        del report[side]["borderline"]
    assert {k: v for k, v in report.items() if k not in ("batches", "fair", "borderline")} == (
        expected
    )


@pytest.mark.real_stages
def test_a_child_that_fails_gives_a_short_error(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    monkeypatch.setattr(playtest_stage, "BATCHES", 1)
    monkeypatch.setattr(playtest_stage, "ROUNDS_PER_BATCH", 0)  # the bots refuse 0 rounds
    with caplog.at_level("WARNING", logger="app.agent.playtest_stage"):
        with pytest.raises(playtest_stage.PlaytestError, match="exit code 1$"):
            play()
    assert "rounds must be at least 1" in caplog.text  # the detail stays in the log


@pytest.mark.serial
@pytest.mark.real_stages
@pytest.mark.usefixtures("small_batches")
def test_playtest_leaves_the_event_loop_free() -> None:
    async def go() -> tuple[float, float]:
        gaps: list[float] = []
        last = time.monotonic()

        async def heartbeat() -> None:
            nonlocal last
            while True:
                await asyncio.sleep(0.02)
                now = time.monotonic()
                gaps.append(now - last)
                last = now

        start = last
        task = asyncio.create_task(heartbeat())
        await playtest_stage.playtest_layout(mirrored_json(), 1, lambda _: None)
        end = time.monotonic()
        task.cancel()
        return max([*gaps, end - last]), end - start

    longest_gap, elapsed = asyncio.run(go())
    # a loop blocked by the bots has one gap as long as the whole run; a busy machine, a short one
    assert longest_gap < elapsed / 2


def alive_in_group(pgid: int) -> list[str]:
    """Processes of the group that are not zombies (a killed one waits to be reaped)."""
    out = subprocess.run(
        ["ps", "-axo", "pid=,pgid=,stat="], capture_output=True, text=True, check=True
    ).stdout
    rows = [line.split() for line in out.splitlines()]
    return [r[0] for r in rows if len(r) == 3 and int(r[1]) == pgid and not r[2].startswith("Z")]


def watch_children(monkeypatch: pytest.MonkeyPatch) -> list[asyncio.subprocess.Process]:
    """The playtest children started from now on, and minutes of play for each."""
    monkeypatch.setattr(playtest_stage, "ROUNDS_PER_BATCH", 200_000)
    children: list[asyncio.subprocess.Process] = []
    start = asyncio.create_subprocess_exec

    async def spy(*args: Any, **kwargs: Any) -> asyncio.subprocess.Process:
        children.append(await start(*args, **kwargs))
        return children[-1]

    monkeypatch.setattr(asyncio, "create_subprocess_exec", spy)
    return children


async def start_and_wait_for_pool(
    children: list[asyncio.subprocess.Process],
) -> asyncio.Task[dict[str, Any]]:
    task = asyncio.create_task(playtest_stage.playtest_layout(mirrored_json(), 1, lambda _: None))
    for _ in range(600):  # the child and its pool workers are up (a loaded machine is slow)
        if children and len(alive_in_group(children[0].pid)) > 1:
            return task
        await asyncio.sleep(0.1)
    task.cancel()
    pytest.fail("the bots' pool did not start")


def assert_group_ends(pgid: int) -> None:
    for _ in range(200):  # nothing alive is left in the child's process group (the bots' pool)
        if not alive_in_group(pgid):
            return
        time.sleep(0.05)
    pytest.fail("a process of the playtest is still running")


@pytest.mark.real_stages
def test_cancelling_the_playtest_kills_the_child_and_the_bots_pool(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    children = watch_children(monkeypatch)

    async def go() -> None:
        task = await start_and_wait_for_pool(children)
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await asyncio.wait_for(task, 30)

    asyncio.run(go())
    assert children[0].returncode is not None
    assert_group_ends(children[0].pid)


@pytest.mark.real_stages
def test_a_child_killed_alone_ends_the_playtest_and_its_pool(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    children = watch_children(monkeypatch)

    async def go() -> None:
        task = await start_and_wait_for_pool(children)
        os.kill(children[0].pid, signal.SIGKILL)  # the pool workers are not hit
        with pytest.raises(playtest_stage.PlaytestError, match="exit code -9"):
            await asyncio.wait_for(task, 30)

    asyncio.run(go())
    assert_group_ends(children[0].pid)


@pytest.mark.real_stages
def test_a_playtest_that_takes_too_long_is_stopped(monkeypatch: pytest.MonkeyPatch) -> None:
    children = watch_children(monkeypatch)
    monkeypatch.setattr(playtest_stage, "TIMEOUT_S", 3.0)
    with pytest.raises(playtest_stage.PlaytestError, match="took too long"):
        play()
    assert_group_ends(children[0].pid)


@pytest.mark.real_stages
def test_a_playtest_over_its_time_fails_the_run_with_a_plain_message(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setattr(playtest_stage, "TIMEOUT_S", 0.5)
    settings = Settings(_env_file=None, data_dir=tmp_path / "data")

    async def go() -> list[Any]:
        async with PipelineRunner.open(settings) as runner:
            run_id, graph_input = runner.create(layout=mirrored_json())
            with pytest.raises(playtest_stage.PlaytestError):
                await runner.run(run_id, graph_input)
            view = await runner.view(run_id)
            assert view.status is RunStatus.FAILED
            return runner.history.after(run_id)

    errors = [e.data for e in asyncio.run(go()) if e.event == "error"]
    assert errors == [{"stage": "playtest", "message": playtest_stage.TOO_LONG}]
    assert "smaller map" in playtest_stage.TOO_LONG


@pytest.mark.real_stages
@pytest.mark.parametrize(
    "script",
    [
        "print('not json')",
        "print('{\"normal\": ', end='')",  # cut off mid-write: no newline
        "print('42')",
    ],
)
def test_unreadable_output_is_a_short_error_and_the_stderr_tail_is_logged(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture, script: str
) -> None:
    # flushed first: killed right after its unreadable line, the child may not flush at exit
    stderr = "print('detail-in-stderr', file=sys.stderr, flush=True)"
    code = f"import sys; sys.stdin.read(); {stderr}; {script}"
    monkeypatch.setattr(playtest_stage, "WORKER_ARGS", ("-c", code))
    with caplog.at_level("WARNING", logger="app.agent.playtest_stage"):
        with pytest.raises(playtest_stage.PlaytestError, match="unreadable result$"):
            play()
    assert "detail-in-stderr" in caplog.text


@pytest.mark.real_stages
def test_a_result_line_over_the_limit_is_a_short_error(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(playtest_stage, "BATCHES", 1)
    monkeypatch.setattr(playtest_stage, "ROUNDS_PER_BATCH", 6)
    monkeypatch.setattr(playtest_stage, "MAX_LINE_BYTES", 100)
    with pytest.raises(playtest_stage.PlaytestError, match="unreadable result$"):
        play()


def test_stopping_a_group_that_cannot_be_signalled_is_not_an_error(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def refuse(pgid: int, sig: int) -> None:
        raise PermissionError  # macOS: a zombie group leader

    monkeypatch.setattr(os, "killpg", refuse)
    playtest_stage._stop(type("Proc", (), {"pid": 1})())  # type: ignore[arg-type]


# a whole run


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
    ticks = [
        e.data["progress"]
        for e in events
        if e.event == "progress" and e.data["stage"] == "playtest"
    ]
    assert ticks[:3] == [0.0, 0.5, 1.0]
