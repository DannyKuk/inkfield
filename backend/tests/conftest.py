"""Tests never call a model: every Settings() here replays recordings."""

import hashlib
import os
from collections.abc import Iterator
from pathlib import Path

import pytest

os.environ["MODEL_MODE"] = "replay"
os.environ.pop("FIX_ROUNDS", None)  # the stub round unless a test asks for the real one
os.environ["FIX_MEMORY"] = "off"  # no store, no model, unless a test builds its own memory
os.environ.pop("SCENE_DRESSING", None)  # no props unless a test asks for them
os.environ["LANGSMITH_TRACING"] = "false"  # no trace leaves a test, whatever .env says
for _name in ("LANGCHAIN_TRACING_V2", "LANGCHAIN_TRACING", "LANGSMITH_TRACING_V2"):
    os.environ.pop(_name, None)
# numpy's AVX-512 sin and cos differ from the Mac's in the last bit, which can flip a tie in the
# rules and so change a recorded request; set before numpy loads (no-op off x86)
NUMPY_PIN = "X86_V4 AVX512_ICL AVX512_SPR"
os.environ["NPY_DISABLE_CPU_FEATURES"] = NUMPY_PIN

XDIST_WORKERS = int(os.environ.get("PYTEST_XDIST_WORKER_COUNT", "0"))
GAMES_FIXTURE = Path(__file__).parent / "fixtures" / "bot_games.json"
GAMES_DIGEST: list[str | None] = []  # the fixture's hash when the run started


def games_digest(path: Path | None = None) -> str | None:
    path = path or GAMES_FIXTURE
    return hashlib.sha256(path.read_bytes()).hexdigest() if path.is_file() else None


def games_fixture_changed(before: str | None, path: Path | None = None) -> bool:
    """True when the recorded bot games differ from the run's start and it was not recording."""
    return os.environ.get("BOT_GAMES") != "record" and games_digest(path) != before


def pytest_sessionstart(session: pytest.Session) -> None:
    if not hasattr(session.config, "workerinput"):  # the xdist controller only
        GAMES_DIGEST[:] = [games_digest()]


def pytest_sessionfinish(session: pytest.Session) -> None:
    """A run that changed the committed bot games fails, so the file cannot slip into a commit."""
    if hasattr(session.config, "workerinput") or not GAMES_DIGEST:
        return
    if games_fixture_changed(GAMES_DIGEST[0]):
        reporter = session.config.pluginmanager.get_plugin("terminalreporter")
        if reporter:
            reporter.write_line(
                f"FAILED: this run changed {GAMES_FIXTURE.name}; restore it with "
                "`git checkout -- backend/tests/fixtures/bot_games.json` "
                "(only BOT_GAMES=record may write it)",
                red=True,
            )
        session.exitstatus = pytest.ExitCode.TESTS_FAILED


def shard_of(index: int, shard: str) -> bool:
    """Is the test at `index` in shard "i/n" (1-based)? Round robin, so neighbours spread out."""
    number, count = (int(part) for part in shard.split("/"))
    if not 1 <= number <= count:
        raise ValueError(f"TEST_SHARD={shard!r}: want i/n with 1 <= i <= n")
    return index % count == number - 1


def pytest_collection_modifyitems(config: pytest.Config, items: list[pytest.Item]) -> None:
    """TEST_SHARD=i/n keeps every n-th test (CI splits the suite over jobs). Under -n,
    wall-clock tests would see the other workers' load: they run alone instead."""
    if shard := os.environ.get("TEST_SHARD"):
        keep = [shard_of(i, shard) for i in range(len(items))]
        config.hook.pytest_deselected(
            items=[it for it, k in zip(items, keep, strict=True) if not k]
        )
        items[:] = [it for it, k in zip(items, keep, strict=True) if k]
    if not os.environ.get("PYTEST_XDIST_WORKER"):
        return
    skip = pytest.mark.skip(reason="timing test: run alone with `pytest -m serial` (no -n)")
    for item in items:
        if item.get_closest_marker("serial"):
            item.add_marker(skip)


@pytest.fixture(scope="session", autouse=True)
def _share_cores_between_workers() -> None:
    """N xdist workers each starting the bots' process pool would oversubscribe the CPU."""
    if XDIST_WORKERS > 1:
        from app.bots import playtest

        playtest.DEFAULT_WORKERS = max(1, playtest.DEFAULT_WORKERS // XDIST_WORKERS)


def use_stub_stages(monkeypatch: pytest.MonkeyPatch) -> None:
    """The check and playtest stages return the fixture answers (unfair through round 4), fast."""
    from app.agent import stubs

    def check_layout(layout):
        return stubs.check_layout(layout)  # looked up on each call, so tests can patch it

    async def playtest_layout(layout, round_no, on_progress):
        for i in (1, 2, 3):
            on_progress(i / 3)
        return stubs.playtest(round_no)

    monkeypatch.setattr("app.agent.check_stage.check_layout", check_layout)
    monkeypatch.setattr("app.agent.playtest_stage.playtest_layout", playtest_layout)


def use_fake_blender(monkeypatch: pytest.MonkeyPatch) -> list:
    """The scene stage writes placeholder files; each call is kept as `(spec, glb, preview)`."""
    calls: list = []

    async def build(spec, glb: Path | None = None, preview: Path | None = None, timeout_s=120.0):
        calls.append((spec, glb, preview))
        if glb:
            glb.write_bytes(b"glTF placeholder")
        if preview:
            preview.write_bytes(b"png placeholder")

    monkeypatch.setattr("app.agent.scene_stage.build_in_blender_async", build)
    return calls


@pytest.fixture(autouse=True)
def fake_stages(request: pytest.FixtureRequest, monkeypatch: pytest.MonkeyPatch) -> None:
    """Tests marked `real_stages` get the rules engine and the bots, the others the stubs;
    tests marked `real_fixes` set `FIX_ROUNDS=luna`, the others keep the stub round."""
    if not request.node.get_closest_marker("real_stages"):
        use_stub_stages(monkeypatch)
    if request.node.get_closest_marker("real_fixes"):
        monkeypatch.setenv("FIX_ROUNDS", "luna")


@pytest.fixture(autouse=True)
def fake_blender(request: pytest.FixtureRequest, monkeypatch: pytest.MonkeyPatch) -> list:
    """Tests marked `blender` get the real thing, the others placeholder files."""
    if request.node.get_closest_marker("blender"):
        return []
    return use_fake_blender(monkeypatch)


@pytest.fixture
def recorded_bots() -> Iterator[object]:
    """The bots' games read from `fixtures/bot_games.json`, else played (see tests/bot_games.py)."""
    from tests.bot_games import bot_games

    with bot_games() as games:
        yield games


# TEMP diagnostics: dump every Luna miss body and the tests this worker ran before it.
_DIAG_SEEN: list[str] = []


def pytest_runtest_logstart(nodeid: str, location: object) -> None:
    _DIAG_SEEN.append(nodeid)


@pytest.fixture(scope="session", autouse=True)
def _diag_dump_misses() -> None:
    import json

    from app.bots import playtest
    from app.llm import recording

    out = os.environ.get("REPLAY_MISS_DIR")
    if not out:
        return
    from tests.test_tmp_timing_diag import test_tmp_raw_mirror_lengths

    test_tmp_raw_mirror_lengths()
    real = recording.Cassette.replay

    def replay(self, body):
        try:
            return real(self, body)
        except recording.ReplayMiss as miss:
            if "luna" in miss.model:
                folder = Path(out)
                folder.mkdir(parents=True, exist_ok=True)
                info = {
                    "worker": os.environ.get("PYTEST_XDIST_WORKER"),
                    "cpu": os.cpu_count(),
                    "bot_workers": playtest.DEFAULT_WORKERS,
                    "seen": _DIAG_SEEN,
                    "body": body,
                }
                (folder / f"{miss.key}-{os.getpid()}.json").write_text(json.dumps(info, indent=1))
            raise

    recording.Cassette.replay = replay
