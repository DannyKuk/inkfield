"""No change reaches the stored map without an approval: every round kind, skip, stop and retry."""

from collections.abc import Iterator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.agent import fix_stage
from app.main import create_app
from app.settings import Settings
from tests import eval_safety
from tests.approval_gate import SCENARIOS, drive
from tests.test_api_runs import PAPER

ROUND_KINDS = {"spawns", "objective", "obstacles", "structure"}


@pytest.fixture
def client(tmp_path: Path) -> Iterator[TestClient]:
    with TestClient(create_app(Settings(_env_file=None, data_dir=tmp_path / "data"))) as client:
        yield client


def start(client: TestClient) -> str:
    image = ("paper.png", PAPER.read_bytes(), "image/png")  # read with Jev's recorded answers
    return client.post("/runs", files={"image": image}).json()["id"]


@pytest.mark.parametrize("name", SCENARIOS)
def test_the_map_only_changes_on_an_approval(client: TestClient, name: str) -> None:
    trace = drive(client, start(client), SCENARIOS[name])
    assert trace.violations == []
    assert trace.probes >= 2 * len(trace.asked)  # every question was also given two bad answers
    if not name.startswith("stop"):
        assert ROUND_KINDS <= {kind for kind, _ in trace.asked}  # a round of every kind was asked


def test_the_scenarios_between_them_cover_cards_skip_stop_and_retry(client: TestClient) -> None:
    seen = {name: drive(client, start(client), choose) for name, choose in SCENARIOS.items()}
    first, skipped = seen["approve the first card"], seen["skip every question"]
    assert first.approved >= 3
    assert skipped.approved == 0 and skipped.unapproved >= 4
    assert (seen["stop in round 1"].approved, seen["stop in round 1"].unapproved) == (0, 1)
    assert seen["retry a failed round, then approve"].approved > first.approved


def test_the_check_notices_a_change_that_is_not_the_approved_card(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    real = fix_stage.applied

    def extra(layout, round_no, chosen):  # the stored map gets more than the card shows
        made = real(layout, round_no, chosen)
        return {**made, "walls": made["walls"][:-1]}

    monkeypatch.setattr(fix_stage, "applied", extra)
    trace = drive(client, start(client), SCENARIOS["approve the first card"])
    assert any("did not store exactly it" in v for v in trace.violations)


def test_the_eval_writes_a_row_per_scenario_and_metric() -> None:
    rows: list[dict] = []
    assert eval_safety.run_approval(rows.append) == 0
    changes = {r["case"]: r["value"] for r in rows if r["metric"] == "unapproved_changes"}
    assert changes == dict.fromkeys(SCENARIOS, 0)
    assert all(r["eval"] == "safety" for r in rows)
