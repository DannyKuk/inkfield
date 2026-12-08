"""The recorded bot games: what the key covers, what a miss does, what a saved game gives back."""

import asyncio
import json
import warnings
from types import SimpleNamespace

import pytest

from app.agent import playtest_stage
from app.bots import run
from app.fixes import rank
from app.layout import Layout
from tests import bot_games, conftest
from tests.bot_games import BotGames, _result, fingerprint
from tests.fix_runs import load_map

ROUNDS = 3


@pytest.fixture(scope="module")
def paper() -> Layout:
    return Layout.model_validate(load_map("paper"))


def test_the_fingerprint_covers_the_bots_and_what_they_import():
    names = {p.relative_to(bot_games.BACKEND).as_posix() for p in bot_games.code_files()}
    assert {"app/bots/sim.py", "app/bots/playtest.py", "app/rules/sight.py"} <= names
    callers = {"app/agent/playtest_stage.py", "app/agent/playtest_worker.py", "app/fixes/rank.py"}
    assert "app/layout.py" in names and callers <= names
    assert "app/fixes/propose.py" not in names  # called by neither the bots nor their callers
    assert fingerprint() == fingerprint()


def test_the_import_walk_follows_relative_imports(tmp_path):
    pkg = tmp_path / "app" / "bots"
    pkg.mkdir(parents=True)
    (pkg / "x.py").write_text("from ..other import y\nfrom . import z\n")
    assert {"app.other", "app.bots.z"} <= bot_games._imports("app.bots.x", pkg / "x.py")


def test_the_key_follows_the_map_the_rounds_the_seed_and_the_settings(paper, tmp_path):
    games = BotGames(tmp_path / "g.json", record=False)
    text = paper.model_dump_json()
    base = games.key(text, 250, 1)
    assert base == games.key(text, 250, 1)
    assert len({base, games.key(text, 250, 2), games.key(text, 500, 1)}) == 3
    moved = paper.model_copy(update={"size_m": (paper.size_m[0] + 1, paper.size_m[1])})
    assert games.key(moved.model_dump_json(), 250, 1) != base
    games.settings = {"bots": {"seed": 1}}
    assert games.key(text, 250, 1) != base


def test_a_miss_warns_once_and_a_game_is_read_back_equal_to_the_one_played(paper, tmp_path):
    games = BotGames(tmp_path / "g.json", record=False)
    text = paper.model_dump_json()
    assert games.get(text, ROUNDS, 7) is None
    played = run(paper, ROUNDS, 7, workers=1)
    with pytest.warns(UserWarning, match="played for real"):
        games.put(text, ROUNDS, 7, played)
    with warnings.catch_warnings():
        warnings.simplefilter("error")
        games.put(text, ROUNDS, 8, played)
    stored = games.get(text, ROUNDS, 7)
    assert _result(stored, tuples=True) == played
    assert (games.hits, games.misses) == (1, 1)
    games.save()
    assert not (tmp_path / "g.json").exists()  # an ordinary run never writes the fixture


def test_record_mode_saves_and_a_changed_fingerprint_drops_the_old_games(paper, tmp_path):
    path = tmp_path / "g.json"
    text = paper.model_dump_json()
    games = BotGames(path, record=True)
    games.put(text, ROUNDS, 7, run(paper, ROUNDS, 7, workers=1))
    games.save()
    assert BotGames(path, record=False).get(text, ROUNDS, 7) is not None
    saved = json.loads(path.read_text())
    path.write_text(json.dumps({**saved, "code": "other"}))
    stale = BotGames(path, record=False)
    assert stale.stale and stale.get(text, ROUNDS, 7) is None


def test_the_committed_fixture_is_only_written_in_record_mode(paper, monkeypatch, tmp_path):
    monkeypatch.setattr(bot_games, "PATH", tmp_path / "fixture.json")
    monkeypatch.delenv(bot_games.RECORD_ENV, raising=False)
    text = paper.model_dump_json()
    games = BotGames(bot_games.PATH, record=True)  # a caller that asks to record is not enough
    games.put(text, ROUNDS, 7, run(paper, ROUNDS, 7, workers=1))
    games.save()
    assert not bot_games.PATH.exists()
    monkeypatch.setenv(bot_games.RECORD_ENV, "record")
    games.save()
    assert bot_games.PATH.exists()


def test_a_run_that_changed_the_fixture_fails_unless_it_was_recording(monkeypatch, tmp_path):
    path = tmp_path / "bot_games.json"
    path.write_text("one")
    before = conftest.games_digest(path)
    assert not conftest.games_fixture_changed(before, path)
    path.write_text("two")
    monkeypatch.delenv("BOT_GAMES", raising=False)
    assert conftest.games_fixture_changed(before, path)
    monkeypatch.setenv("BOT_GAMES", "record")
    assert not conftest.games_fixture_changed(before, path)


def test_the_session_ends_failed_when_the_fixture_changed(monkeypatch, tmp_path):
    path = tmp_path / "bot_games.json"
    path.write_text("one")
    monkeypatch.delenv("BOT_GAMES", raising=False)
    monkeypatch.setattr(conftest, "GAMES_FIXTURE", path)
    monkeypatch.setattr(conftest, "GAMES_DIGEST", [])
    config = SimpleNamespace(pluginmanager=SimpleNamespace(get_plugin=lambda _: None))
    session = SimpleNamespace(config=config, exitstatus=pytest.ExitCode.OK)
    conftest.pytest_sessionstart(session)
    conftest.pytest_sessionfinish(session)
    assert session.exitstatus == pytest.ExitCode.OK
    path.write_text("two")
    conftest.pytest_sessionfinish(session)
    assert session.exitstatus == pytest.ExitCode.TESTS_FAILED


@pytest.fixture
def one_recorded(tmp_path):
    """The file on disk and a function that keeps only some played games in it."""
    path = tmp_path / "games.json"

    def record(layouts: list[Layout], rounds: int, seed: int, results: list, keep: list[int]):
        games = BotGames(path, record=True)
        for i in keep:
            games.put(layouts[i].model_dump_json(), rounds, seed, results[i])
        games.save()
        assert len(path.read_text().splitlines()) == len(keep) + 2  # one game per line

    return path, record


def test_the_patched_batches_equal_the_real_ones_with_one_game_missing(
    paper, one_recorded, monkeypatch
):
    path, record = one_recorded
    monkeypatch.setattr(playtest_stage, "ROUNDS_PER_BATCH", ROUNDS)
    seeds, layout = [10, 11], paper.model_dump(mode="json")
    real_progress: list[float] = []
    real = asyncio.run(playtest_stage._play_batches(layout, seeds, real_progress.append))
    record([paper, paper], ROUNDS, 11, [real[1], real[1]], [1])  # the second batch only
    progress: list[float] = []
    with bot_games.bot_games(path, record=False) as games:
        with pytest.warns(UserWarning, match="played for real"):
            got = asyncio.run(playtest_stage._play_batches(layout, seeds, progress.append))
        assert (games.hits, games.misses) == (1, 1)
    assert got == real and progress == real_progress == [0.5, 1.0]


def test_the_patched_round_equals_the_real_one_with_one_option_missing(paper, one_recorded):
    path, record = one_recorded
    fewer = paper.model_copy(update={"walls": paper.walls[:-1]})
    layouts = [paper, fewer]
    current = run(paper, ROUNDS, 0, workers=1)

    def play() -> tuple[list, list]:
        seen: list = []
        bots = rank.BotRound(paper, 1, current, rounds_per_side=ROUNDS, workers=1)
        return bots._play("testing", layouts, 5, ROUNDS, seen.append), seen

    real, real_progress = play()
    record(layouts, ROUNDS, 5, [r for _, r in real], [0])  # the first option only
    with bot_games.bot_games(path, record=False) as games:
        with pytest.warns(UserWarning, match="played for real"):
            got, progress = play()
        assert (games.hits, games.misses) == (1, 1)
    assert got == real and progress == real_progress
    assert [p.bot_rounds_done for p in progress] == [0, 2 * ROUNDS, 4 * ROUNDS]
