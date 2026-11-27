"""The recorded bot games: what the key covers, what a miss does, what a saved game gives back."""

import json
import warnings

import pytest

from app.bots import run
from app.layout import Layout
from tests import bot_games
from tests.bot_games import BotGames, _result, fingerprint
from tests.fix_runs import load_map

ROUNDS = 3


@pytest.fixture(scope="module")
def paper() -> Layout:
    return Layout.model_validate(load_map("paper"))


def test_the_fingerprint_covers_the_bots_and_what_they_import():
    names = {p.relative_to(bot_games.BACKEND).as_posix() for p in bot_games.code_files()}
    assert {"app/bots/sim.py", "app/bots/playtest.py", "app/rules/sight.py"} <= names
    assert "app/layout.py" in names and "app/fixes/rank.py" not in names
    assert fingerprint() == fingerprint()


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
