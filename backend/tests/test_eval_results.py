import re
import time
from pathlib import Path

import pytest

from app.evals.backfill import backfill, backfill_rows
from app.evals.results import (
    ResultError,
    append_result,
    default_run_id,
    read_results,
    validate_result,
)

ROW = {
    "date": "2026-12-05",
    "commit": "abc1234",
    "eval": "demo",
    "run_id": "demo-1",
    "arm": "m",
    "metric": "f1",
    "value": 0.95,
    "passed": True,
    "mode": "replay",
}


def test_append_writes_all_fields_and_never_rewrites(tmp_path: Path) -> None:
    log = tmp_path / "r.jsonl"
    append_result(ROW, log)
    first = log.read_text()
    append_result({**ROW, "run_id": "demo-2", "stale": True}, log)
    assert log.read_text().startswith(first)
    rows = read_results(log)
    assert [r["run_id"] for r in rows] == ["demo-1", "demo-2"]
    assert rows[0]["cost_usd"] is None and "stale" not in rows[0]
    assert rows[1]["stale"] is True


def test_a_line_without_a_mode_is_written_only_when_the_caller_opts_out(tmp_path: Path) -> None:
    log = tmp_path / "r.jsonl"
    old = {k: v for k, v in ROW.items() if k != "mode"}
    with pytest.raises(ResultError, match="mode is required"):
        append_result(old, log)
    assert not log.exists()
    assert append_result(old, log, unmoded=True)["mode"] is None


@pytest.mark.parametrize(
    "change",
    [
        {"value": None},
        {"value": "0.9"},
        {"value": True},
        {"date": "5 Dec"},
        {"passed": "yes"},
        {"cost_usd": "1"},
        {"extra": 1},
        {"stale": False},
        {"prompt_versions": {"a": 1}},
        {"arm": ""},
        {"value": float("nan")},
        {"cost_usd": float("inf")},
        {"provider": "openai"},
        {"mode": "dry"},
        {"mode": None},
    ],
)
def test_bad_rows_are_refused_and_nothing_is_written(tmp_path: Path, change: dict) -> None:
    log = tmp_path / "r.jsonl"
    with pytest.raises(ResultError):
        append_result({**ROW, **change}, log)
    assert not log.exists()


def test_missing_required_field_is_refused() -> None:
    row = {k: v for k, v in ROW.items() if k != "commit"}
    with pytest.raises(ResultError):
        validate_result(row)


def test_backfill_rows_are_valid_and_flagged() -> None:
    rows = backfill_rows()
    for row in rows:
        validate_result(row)
        assert row["backfilled"] is True
        if row["eval"] == "fix-memory":
            assert row["stale"] is True
        else:
            assert "stale" not in row


def test_backfill_runs_once(tmp_path: Path) -> None:
    log = tmp_path / "r.jsonl"
    added = backfill(log)
    assert added == len(backfill_rows()) > 0
    assert backfill(log) == 0
    assert len(read_results(log)) == added


def test_committed_log_matches_backfill_without_duplicates() -> None:
    logged = [
        {k: v for k, v in r.items() if k != "mode"} for r in read_results() if r.get("backfilled")
    ]
    assert logged == [
        {k: v for k, v in validate_result(r).items() if k != "mode"}
        | {k: r[k] for k in ("backfilled", "stale") if k in r}
        for r in backfill_rows()
    ]
    keys = [(r["run_id"], r.get("arm"), r.get("case"), r["metric"]) for r in read_results()]
    assert len(keys) == len(set(keys))


def test_default_run_ids_carry_the_time_and_differ_between_runs() -> None:
    first = default_run_id("demo")
    assert re.fullmatch(r"demo-\d{4}-\d{2}-\d{2}-\d{6}", first)
    time.sleep(1.1)
    assert default_run_id("demo") != first
