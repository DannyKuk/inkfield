"""The usage report on a seeded `calls` table, the route's switch and the script ledger."""

import sqlite3
from collections.abc import Iterator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.agent.runs import RUNS_DB
from app.llm.cost import Call, CallStore
from app.llm.usage import script_ledger, usage_report
from app.main import create_app
from app.settings import Settings

LUNA, JEV = "openai/gpt-6-luna", "typesafe/jev-1.14"


def seed(path: Path) -> None:
    """Rows on fixed days: two app runs (one tagged), an eval script and a dev script."""
    store = CallStore(path)
    rows = [
        ("2026-12-01T10:00:00Z", "run-a", Call(LUNA, 1000, 200, 0.002, 4.0, tag="fix round 1")),
        ("2026-12-01T10:05:00Z", "run-a", Call(LUNA, 500, 100, 0.001, 2.0, tag="fix round 2")),
        ("2026-12-01T10:06:00Z", "run-a", Call(JEV, 800, 0, 0.0004, 0.5)),
        ("2026-12-02T09:00:00Z", "run-b", Call(LUNA, 0, 0, 0.0, 1.0, "ReadTimeout")),
        ("2026-12-02T09:01:00Z", "run-b", Call(JEV, 0, 0, 0.0, 0.2, "JevRefused")),
        ("2026-12-02T11:00:00Z", "eval-fix-memory", Call(LUNA, 2000, 400, 0.004, 8.0)),
        ("2026-12-03T08:00:00Z", "dev-try", Call(LUNA, 100, 50, 0.0005, 1.0)),
    ]
    for _, run_id, call in rows:
        store.add(run_id, call)
    with sqlite3.connect(path) as db:  # `add` stamps now: set the seeded days
        for i, (at, _, _) in enumerate(rows, start=1):
            db.execute("UPDATE calls SET at = ? WHERE id = ?", (at, i))


@pytest.fixture
def db(tmp_path: Path) -> Path:
    path = tmp_path / RUNS_DB
    seed(path)
    return path


def test_totals(db: Path) -> None:
    t = usage_report(db).totals
    assert t.calls == 7
    assert (t.prompt_tokens, t.completion_tokens) == (4400, 750)
    assert t.cost_usd == pytest.approx(0.0079)
    assert t.seconds == pytest.approx(16.7)
    assert (t.failed, t.refused) == (2, 1)


def test_by_source_keeps_scripts_apart(db: Path) -> None:
    sources = {g.key: g for g in usage_report(db).by_source}
    assert sources["app"].calls == 5
    assert sources["app"].cost_usd == pytest.approx(0.0034)
    assert sources["script"].calls == 2
    assert sources["script"].cost_usd == pytest.approx(0.0045)


def test_by_day_oldest_first(db: Path) -> None:
    days = usage_report(db).by_day
    assert [(g.key, g.calls) for g in days] == [
        ("2026-12-01", 3),
        ("2026-12-02", 3),
        ("2026-12-03", 1),
    ]
    assert days[0].cost_usd == pytest.approx(0.0034)
    assert days[1].failed == 2


def test_by_model_dearest_first(db: Path) -> None:
    models = usage_report(db).by_model
    assert [g.key for g in models] == [LUNA, JEV]
    assert models[0].calls == 5
    assert models[1].cost_usd == pytest.approx(0.0004)


def test_by_run_and_tag(db: Path) -> None:
    runs = usage_report(db).by_run
    assert [(r.run_id, r.tag) for r in runs] == [
        ("dev-try", None),
        ("eval-fix-memory", None),
        ("run-b", None),
        ("run-a", None),
        ("run-a", "fix round 2"),
        ("run-a", "fix round 1"),
    ]
    by = {(r.run_id, r.tag): r for r in runs}
    assert by["run-a", "fix round 1"].cost_usd == pytest.approx(0.002)
    assert by["run-a", None].calls == 1
    assert by["eval-fix-memory", None].source == "script"
    assert by["run-b", None].source == "app"
    assert by["run-b", None].first == "2026-12-02T09:00:00Z"


def test_failed_and_refused(db: Path) -> None:
    errors = {e.error: e for e in usage_report(db).by_error}
    assert set(errors) == {"ReadTimeout", "JevRefused"}
    assert errors["JevRefused"].refused and not errors["ReadTimeout"].refused


def test_latest_is_newest_first_and_capped(db: Path) -> None:
    report = usage_report(db, latest=3)
    assert [c.run_id for c in report.latest] == ["dev-try", "eval-fix-memory", "run-b"]
    assert usage_report(db, latest=0).latest == []
    assert len(usage_report(db, latest=10_000).latest) == 7


def test_no_database_or_table_is_an_empty_report(tmp_path: Path) -> None:
    missing = tmp_path / "none.sqlite"
    report = usage_report(missing)
    assert report.totals.calls == 0 and report.by_day == [] and report.latest == []
    assert not missing.exists()  # reading creates nothing
    other = tmp_path / "other.sqlite"
    sqlite3.connect(other).close()
    assert usage_report(other).totals.calls == 0


def test_report_has_only_counts_and_names(db: Path) -> None:
    assert set(usage_report(db).latest[0].model_dump()) == {
        "at", "run_id", "tag", "source", "model", "prompt_tokens", "completion_tokens",
        "cost_usd", "seconds", "error",
    }  # fmt: skip


@pytest.fixture
def settings(tmp_path: Path) -> Settings:
    return Settings(data_dir=tmp_path / "data", usage_dashboard="on")


@pytest.fixture
def client(settings: Settings) -> Iterator[TestClient]:
    seed(settings.runs_dir / RUNS_DB)
    with TestClient(create_app(settings)) as client:
        yield client


def test_route_serves_the_report(client: TestClient) -> None:
    body = client.get("/usage", params={"latest": 2}).json()
    assert body["totals"]["calls"] == 7
    assert len(body["latest"]) == 2


def test_route_is_a_404_unless_switched_on(settings: Settings) -> None:
    off = settings.model_copy(update={"usage_dashboard": "off"})
    seed(off.runs_dir / RUNS_DB)
    with TestClient(create_app(off)) as client:
        response = client.get("/usage")
    assert response.status_code == 404
    assert response.json()["error"]["code"] == "not_found"


def test_the_setting_is_off_by_default() -> None:
    assert Settings(_env_file=None).usage_dashboard == "off"


def test_route_refuses_a_bad_limit(client: TestClient) -> None:
    assert client.get("/usage", params={"latest": 5000}).status_code == 422


def test_script_ledger_logs_under_its_own_id(settings: Settings) -> None:
    script_ledger("fix-memory", settings=settings).start(LUNA).finish(100, 10)
    script_ledger("try", kind="dev", settings=settings).start(LUNA).finish(10, 1)
    report = usage_report(settings.runs_dir / RUNS_DB)
    runs = {r.run_id: r.source for r in report.by_run}
    assert {k.rsplit("-", 3)[0] for k in runs} == {"eval-fix-memory", "dev-try"}
    assert set(runs.values()) == {"script"}
    with pytest.raises(ValueError):
        script_ledger("x", kind="run", settings=settings)


def test_each_script_run_gets_the_full_cap(settings: Settings) -> None:
    for _ in range(3):
        ledger = script_ledger("fix-memory", settings=settings, budget_usd=0.01)
        ledger.start(LUNA).finish(40000, 4000)  # about 0.006 each: two would break a shared cap
    assert len(usage_report(settings.runs_dir / RUNS_DB).by_run) == 3


def test_a_table_without_a_tag_column_reads(tmp_path: Path) -> None:
    path = tmp_path / RUNS_DB
    with sqlite3.connect(path) as db:
        db.execute(
            "CREATE TABLE calls (id INTEGER PRIMARY KEY AUTOINCREMENT, run_id TEXT NOT NULL,"
            " at TEXT NOT NULL, model TEXT NOT NULL, prompt_tokens INTEGER NOT NULL,"
            " completion_tokens INTEGER NOT NULL, cost_usd REAL NOT NULL, seconds REAL NOT NULL,"
            " error TEXT)"
        )
        db.execute(
            "INSERT INTO calls VALUES (1, 'run-a', '2026-12-01T10:00:00Z', 'm', 1, 1, 0.1, 1, NULL)"
        )
    report = usage_report(path)
    assert report.totals.calls == 1
    assert report.by_run[0].tag is None
