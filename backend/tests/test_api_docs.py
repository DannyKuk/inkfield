"""docs/api.md matches the code: routes, events, error codes and the example stream."""

import ast
import json
import re
from collections.abc import Iterator
from itertools import pairwise
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from app.agent.runs import RunStatus
from app.api import errors
from app.main import create_app
from app.settings import Settings
from tests.conftest import use_fake_blender, use_stub_stages
from tests.test_api_events import at_question, read_events, sample_layout

ROOT = Path(__file__).resolve().parents[2]
DOC = (ROOT / "docs" / "api.md").read_text()
API_SOURCES = sorted((ROOT / "backend" / "app" / "api").glob("*.py"))


@pytest.fixture(scope="module")
def stream(tmp_path_factory: pytest.TempPathFactory) -> Iterator[list[dict[str, Any]]]:
    """A whole stub run, answered twice, as the client reads it (no bots, no Blender)."""
    settings = Settings(_env_file=None, data_dir=tmp_path_factory.mktemp("data"))
    with pytest.MonkeyPatch.context() as patch, TestClient(create_app(settings)) as client:
        use_stub_stages(patch)  # the per-test fixtures of conftest do not reach a module fixture
        use_fake_blender(patch)
        run_id = client.post("/runs", json={"layout": sample_layout()}).json()["id"]

        def answer_each_question(event: dict[str, Any]) -> bool:
            if at_question(event):
                body = {"interrupt_id": event["data"]["interrupt_id"], "answer": "skip"}
                client.post(f"/runs/{run_id}/answer", json=body)
            return event["event"] == "finished"

        yield read_events(client, run_id, answer_each_question)


def doc_examples() -> list[dict[str, Any]]:
    """The events of the example blocks in the doc, in order."""
    events: list[dict[str, Any]] = []
    for block in re.findall(r"```text\n(.*?)```", DOC, flags=re.S):
        for message in block.strip().split("\n\n"):
            fields = [line for line in message.splitlines() if not line.startswith(":")]
            if not fields:
                continue
            event: dict[str, Any] = {}
            for line in fields:
                name, _, value = line.partition(": ")
                event[name] = int(value) if name == "id" else value
            event["data"] = json.loads(event["data"])
            events.append(event)
    return events


def doc_cuts() -> list[tuple[int, int]]:
    """The id ranges the example's comments say were left out."""
    found = re.findall(r"^: .*\(ids (\d+) to (\d+)\)$", DOC, re.M)
    return [(int(first), int(last)) for first, last in found]


def test_every_route_is_in_the_endpoint_table() -> None:
    def shape(path: str) -> str:  # the doc names path parameters its own way
        return re.sub(r"\{[^}]*\}", "{}", path)

    # The OpenAPI schema lists routes of included routers too; /usage and /demo are always mounted
    paths = create_app().openapi()["paths"]
    routes = {(m.upper(), shape(p)) for p, methods in paths.items() for m in methods}
    assert len(routes) > 10
    documented = {
        (method, shape(path)) for method, path in re.findall(r"^\| `([A-Z]+) (/\S*)`", DOC, re.M)
    }
    missing = sorted(routes - documented)
    assert not missing, f"not in the endpoint table of docs/api.md: {missing}"


def test_every_run_field_and_status_is_in_the_doc() -> None:
    from app.api.runs import RunOut, StageOut, VersionOut

    for model in (RunOut, VersionOut, StageOut):
        for field in model.model_fields:
            assert f"`{field}`" in DOC, f"{model.__name__}.{field} is not in docs/api.md"
    from app.api import results

    models = (results.CheckOut, results.RuleOut, results.PlaytestOut, results.SideOut)
    for model in (
        *models,
        results.SceneOut,
        results.SceneThemeOut,
        results.KillZonesOut,
        results.BatchOut,
    ):
        for field in model.model_fields:
            assert f"`{field}`" in DOC, f"{model.__name__}.{field} is not in docs/api.md"
    for status in RunStatus:
        assert f"`{status.value}`" in DOC


def test_every_error_code_is_in_the_doc() -> None:
    codes: set[str] = set(errors.UPLOAD_STATUS)
    for source in API_SOURCES:
        for node in ast.walk(ast.parse(source.read_text())):
            is_error = isinstance(node, ast.Call) and getattr(node.func, "id", "") in (
                "ApiError",
                "error_response",
            )
            if is_error and len(node.args) > 1:
                codes |= {
                    n.value
                    for n in ast.walk(node.args[1])
                    if isinstance(n, ast.Constant) and isinstance(n.value, str)
                }
    assert {"conflict", "run_not_found", "bad_last_event_id", "validation_error"} <= codes
    for code in codes:
        assert f"`{code}`" in DOC, f"error code {code} is not in docs/api.md"


def test_every_event_is_in_the_doc(stream: list[dict[str, Any]]) -> None:
    assert {e["event"] for e in stream} >= {"stage_started", "progress", "question", "finished"}
    for name in {e["event"] for e in stream} | {"error"}:
        assert f"| `{name}` |" in DOC, f"event {name} is not in docs/api.md"


def test_the_example_stream_has_the_shape_of_a_real_one(stream: list[dict[str, Any]]) -> None:
    keys: dict[str, list[set[str]]] = {
        "error": [{"stage", "message"}]
    }  # only a failing node sends it
    for e in stream:  # progress has two shapes: the plain one and the fix round's
        if set(e["data"]) not in keys.setdefault(e["event"], []):
            keys[e["event"]].append(set(e["data"]))
    example = doc_examples()
    assert {e["event"] for e in example} >= {"stage_started", "progress", "question", "finished"}
    for event in example:
        assert set(event["data"]) in keys[event["event"]], f"example {event['event']} drifted"
    ids = [e["id"] for e in example]
    assert ids == sorted(ids)
    last = example[-1]
    assert last["event"] == "finished" and last["data"]["status"] == "done"
    question = next(e["data"] for e in example if e["event"] == "question")
    assert {o["id"] for o in question["options"]} and question["skip"]
    assert stream[-1]["data"].keys() == last["data"].keys()


def test_the_example_stream_is_a_real_run_with_parts_cut_out(stream: list[dict[str, Any]]) -> None:
    real = {e["id"]: e for e in stream}
    assert sorted(real) == list(range(1, len(stream) + 1))  # a whole run: every event has an id
    example = doc_examples()
    for event in example:
        actual = real.get(event["id"])
        assert actual, f"example id {event['id']} is not in a real run"
        assert event["event"] == actual["event"], f"example id {event['id']} is not a real event"
        if event["event"] != "question":  # its interrupt id is new each run
            assert event["data"] == actual["data"], f"example id {event['id']} drifted"
    shown = [e["id"] for e in example]
    gaps = [(a + 1, b - 1) for a, b in pairwise([0, *shown]) if b > a + 1]
    assert gaps == sorted(doc_cuts()), "the example's comments do not match the ids it skips"
    assert shown[-1] == stream[-1]["id"], "the example does not end where the run ends"
