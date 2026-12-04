"""GET /runs/{id}/rounds and /rounds/{round}/frames: replayed rounds, capped and repeatable."""

from collections.abc import Iterator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.bots import play_round, watch
from app.bots.playtest import VERSIONS, arenas, round_seeds
from app.layout import Layout
from app.main import create_app
from app.settings import Settings
from tests.test_api_results import assert_error, start
from tests.test_api_runs import sample_layout


@pytest.fixture
def settings(tmp_path: Path) -> Settings:
    return Settings(_env_file=None, data_dir=tmp_path / "data")


@pytest.fixture
def client(settings: Settings) -> Iterator[TestClient]:
    with TestClient(create_app(settings)) as client:
        yield client


def frames_of(client: TestClient, run_id: str, round_id: str) -> dict:
    answer = client.get(f"/runs/{run_id}/rounds/{round_id}/frames")
    assert answer.status_code == 200, answer.text
    return answer.json()


def test_frames_are_capped_and_the_same_for_the_same_round(client: TestClient) -> None:
    run_id, _ = start(client)
    first = client.get(f"/runs/{run_id}/rounds/normal-0/frames")
    again = client.get(f"/runs/{run_id}/rounds/normal-0/frames")
    assert first.status_code == 200
    assert first.content == again.content
    body = first.json()
    assert body["layout_version"] == 1
    assert 1 < len(body["frames"]) <= watch.MAX_FRAMES
    assert len(body["times"]) == len(body["frames"])
    assert body["times"] == sorted(body["times"]) and body["times"][0] == 0
    assert all(len(f) == len(body["bots"]) == 10 for f in body["frames"])
    assert len(first.content) < 100_000
    assert {b["side"] for b in body["bots"]} == {"spawn_a", "spawn_b"}


def test_a_long_round_is_sampled_not_cut(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    run_id, _ = start(client)
    full = frames_of(client, run_id, "normal-0")
    monkeypatch.setattr(watch, "MAX_FRAMES", 7)
    short = frames_of(client, run_id, "normal-0")
    assert len(short["frames"]) <= 8
    assert short["times"][-1] == full["times"][-1]
    assert short["frames"][-1] == full["frames"][-1]
    # An event lands in a frame that shows its result.
    for kill in short["kills"]:
        assert short["bots"][kill["bot"]]["died"] == kill["frame"] < len(short["frames"])
    assert all(s["frame"] < len(short["frames"]) for s in short["shots"])


def test_the_replay_is_the_round_the_playtest_counted(client: TestClient) -> None:
    run_id, _ = start(client)
    batch = client.get(f"/runs/{run_id}/playtest").json()["batches"][0]
    layout = Layout.model_validate(sample_layout())
    normal, swapped = round_seeds(batch["seed"], batch["rounds"])
    played = arenas(layout)
    for round_id, seed, arena in (
        ("normal-1", normal[1], played[1]),
        ("swapped-1", swapped[1], played[1].swapped()),
    ):
        result = play_round(arena, seed)
        body = frames_of(client, run_id, round_id)
        assert body["how"] == result.how and body["seconds"] == result.t
        assert len(body["kills"]) == len(result.kills)


def test_kills_and_shots_belong_to_bots_and_frames(client: TestClient) -> None:
    run_id, _ = start(client)
    body = frames_of(client, run_id, "swapped-1")
    count = len(body["bots"])
    dead = [b for b in body["bots"] if b["died"] is not None]
    assert len(dead) == len(body["kills"])
    for shot in body["shots"]:
        assert shot["shooter"] != shot["target"] and 0 <= shot["shooter"] < count
        assert body["bots"][shot["shooter"]]["side"] != body["bots"][shot["target"]]["side"]
    for kill in body["kills"]:
        killer = body["bots"][kill["by"]]
        assert killer["side"] != body["bots"][kill["bot"]]["side"]
    assert body["winner"] in (None, "spawn_a", "spawn_b")


def test_the_rounds_offered_have_a_win_for_each_side(client: TestClient) -> None:
    run_id, _ = start(client)
    offered = client.get(f"/runs/{run_id}/rounds")
    assert offered.status_code == 200
    body = offered.json()
    assert body["layout_version"] == 1
    assert 1 <= len(body["rounds"]) <= 2 * watch.PER_SIDE
    assert {r["winner"] for r in body["rounds"]} <= {"spawn_a", "spawn_b"}
    assert client.get(f"/runs/{run_id}/rounds").json() == body  # fixed seed, fixed picks
    for pick in body["rounds"]:
        played = frames_of(client, run_id, pick["id"])
        assert (played["winner"], played["how"], played["seconds"]) == (
            pick["winner"],
            pick["how"],
            pick["seconds"],
        )


def test_picks_from_a_fixed_seed_are_in_order_and_both_sides_first() -> None:
    layout = Layout.model_validate(sample_layout())
    picks = watch.pick_rounds(layout, 4, 250)
    assert picks == watch.pick_rounds(layout, 4, 250)
    assert len({p.id for p in picks}) == len(picks)
    sides = [p.winner for p in picks]
    if {"spawn_a", "spawn_b"} <= set(sides):
        assert set(sides[:2]) == {"spawn_a", "spawn_b"}


@pytest.mark.parametrize(
    "round_id", ["normal-250", "normal-01", "normal--1", "swapped-x", "later-1", "normal-", "../x"]
)
def test_a_round_that_is_not_in_the_playtest_is_a_404(client: TestClient, round_id: str) -> None:
    run_id, _ = start(client)
    answer = client.get(f"/runs/{run_id}/rounds/{round_id}/frames")
    assert answer.status_code == 404


def test_an_unknown_run_has_no_rounds(client: TestClient) -> None:
    assert_error(client.get("/runs/nope/rounds"), 404, "run_not_found")
    assert_error(client.get("/runs/nope/rounds/normal-0/frames"), 404, "run_not_found")


def test_a_kill_names_the_shooter_of_the_lethal_hit_in_a_sampled_round(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    layout = Layout.model_validate(sample_layout())
    monkeypatch.setattr(watch, "MAX_FRAMES", 6)  # frames far apart: hits of several ticks share one
    crossfire = 0
    for index in range(6):
        for swapped in (False, True):
            round_id = f"{'swapped' if swapped else 'normal'}-{index}"
            body = watch.replay(layout, 4, 250, round_id)
            normal, swapped_seeds = round_seeds(4, 250)
            arena = arenas(layout)[index % VERSIONS]
            result = play_round(
                arena.swapped() if swapped else arena,
                (swapped_seeds if swapped else normal)[index],
                record=True,
            )
            assert body is not None and result.frames and result.shots
            for _, bot, _, by in body.kills:
                tick = next(t for t, f in enumerate(result.frames) if not f[bot][2])
                lethal = [s for s, t, hit in result.shots[tick] if hit and t == bot]
                assert by in lethal  # a hit of the death tick, never one of an earlier tick
                earlier = {
                    s for fired in result.shots[:tick] for s, t, hit in fired if hit and t == bot
                }
                crossfire += bool(earlier - {by})
    assert crossfire  # the rounds did have others hitting the victim before
