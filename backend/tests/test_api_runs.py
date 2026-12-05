"""POST /runs, GET /runs/{id}, POST /runs/{id}/answer with the stub graph (no model calls)."""

import asyncio
import io
import json
import os
import sqlite3
import tempfile
import time
from collections.abc import Iterator
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
from fastapi.testclient import TestClient
from PIL import Image

from app.agent import read_stage
from app.main import create_app
from app.settings import Settings

FIXTURES = Path(__file__).parent / "fixtures"
PAPER = Path(__file__).resolve().parents[2] / "docs" / "samples" / "paper-sketch.png"


@pytest.fixture
def settings(tmp_path: Path) -> Settings:
    return Settings(_env_file=None, data_dir=tmp_path / "data")


@pytest.fixture
def client(settings: Settings) -> Iterator[TestClient]:
    with TestClient(create_app(settings)) as client:  # the with block runs the lifespan
        yield client


def png_bytes() -> bytes:
    out = io.BytesIO()
    Image.new("RGB", (40, 30), "white").save(out, "PNG")
    return out.getvalue()


def sample_layout() -> dict[str, Any]:
    return json.loads((FIXTURES / "digital-sketch.layout.json").read_text())


@pytest.fixture
def quick_reader(monkeypatch: pytest.MonkeyPatch) -> None:
    """Upload tests: any picture reads as the digital sample, at once."""
    result = read_stage.ReadResult(None, sample_layout(), {}, 0.0)

    async def no_reading(image: Any) -> Any:
        return SimpleNamespace(image=None)  # a reading with no picture to keep

    monkeypatch.setattr(read_stage, "read_image", no_reading)
    monkeypatch.setattr(read_stage, "read_upload", lambda *args: result)


def settle(client: TestClient, run_id: str) -> dict[str, Any]:
    """Polls until the background driver is done (the run waits, finished or failed)."""
    deadline = time.monotonic() + 60
    while time.monotonic() < deadline:
        body = client.get(f"/runs/{run_id}").json()
        if body["status"] not in ("queued", "running"):
            return body
        time.sleep(0.02)
    raise AssertionError("run did not settle")


def assert_error(response: Any, status: int, code: str) -> dict[str, Any]:
    assert response.status_code == status, response.text
    error = response.json()["error"]
    assert error["code"] == code
    assert error["message"]
    return error


def test_create_from_layout_runs_to_the_first_question(client: TestClient) -> None:
    layout = sample_layout()
    response = client.post("/runs", json={"layout": layout})
    assert response.status_code == 202
    run_id = response.json()["id"]
    assert response.json()["status"] == "running"  # the driver was claimed before returning

    run = settle(client, run_id)
    assert (run["status"], run["stage"]) == ("waiting", "approve")
    assert run["question"]["round"] == 1
    assert run["question"]["interrupt_id"]
    assert run["layout"]["size_m"] == layout["size_m"]  # the supplied layout is version 1
    assert run["layout"]["markers"] == layout["markers"]
    assert [(v["version"], v["stage"], v["note"]) for v in run["versions"]] == [
        (1, "drawn", "Drawn")
    ]
    assert "read" not in [s["stage"] for s in run["stages"]]  # a drawn map is not read


def test_create_from_image_stores_it_without_metadata(
    client: TestClient, settings: Settings, quick_reader: None
) -> None:
    exif = Image.Exif()
    exif[0x8825] = {1: "N", 2: (52.0, 31.0, 0.0)}  # GPS block
    image = Image.new("RGB", (40, 30), "white")
    raw = io.BytesIO()
    image.save(raw, "JPEG", exif=exif)

    response = client.post("/runs", files={"image": ("photo.jpg", raw.getvalue(), "image/jpeg")})
    assert response.status_code == 202
    assert settle(client, response.json()["id"])["status"] == "waiting"

    (stored,) = (settings.data_dir / "uploads").glob("*.png")
    with Image.open(stored) as opened:
        assert not opened.getexif()
        assert opened.size == (40, 30)


def test_answer_flow_to_done(client: TestClient) -> None:
    image = ("paper.png", PAPER.read_bytes(), "image/png")  # read with Jev's recorded answers
    run_id = client.post("/runs", files={"image": image}).json()["id"]
    run = settle(client, run_id)
    asked, cards = [], []
    while run["status"] == "waiting":
        asked.append(run["question"].get("round", run["question"]["kind"]))
        if run["question"]["kind"] == "openings":
            cards.append([o["label"][:41] for o in run["question"]["options"]])
        # one fence at a time: the card that fences every opening is tested in the routing tests
        options = [o for o in run["question"]["options"] if o["id"] != "fence_all"]
        option = options[0]["id"] if options else "skip"
        if run["question"].get("kind") == "letter_wall":  # its answer is JSON; skip keeps nothing
            option = "skip"
        response = client.post(
            f"/runs/{run_id}/answer",
            json={"interrupt_id": run["question"]["interrupt_id"], "answer": option},
        )
        assert response.status_code == 202
        assert response.json()["status"] == "running"
        run = settle(client, run_id)
    # letter walls, the ground behind the gap, four fix rounds, then a low fence across each of
    # the read map's two openings, widest first: the step comes back for the one left
    assert asked == [0, 0, 1, 2, 3, 4, "openings", "openings"]
    # one card per opening: the bottom-left gap and a 2.2 m pen gap at the top-left corner, which
    # the read leaves between the left wall's end and the top wall's start (both ends close it);
    # the corner is one hole, so it has no open-edge card of its own. With two, a first card
    # fences both at once
    assert cards == [
        [
            "Fence all openings",
            "Add a low fence across the 2.9 m opening,",
            "Add a low fence across the 2.2 m opening,",
        ],
        ["Add a low fence across the 2.2 m opening,"],
    ]
    assert run["status"] == "done"
    assert run["question"] is None
    # round 3 failed and was skipped, round 4 had nothing
    assert [v["stage"] for v in run["versions"]] == ["read", *["apply"] * 2, *["apply_fence"] * 2]
    assert [v["note"][:41] for v in run["versions"][-2:]] == [
        "Add a low fence across the 2.9 m opening,",
        "Add a low fence across the 2.2 m opening,",
    ]


def test_answer_errors(client: TestClient) -> None:
    run_id = client.post("/runs", json={"layout": sample_layout()}).json()["id"]
    run = settle(client, run_id)
    interrupt_id = run["question"]["interrupt_id"]
    url = f"/runs/{run_id}/answer"

    error = assert_error(
        client.post(url, json={"interrupt_id": interrupt_id, "answer": "nonsense"}),
        422,
        "invalid_answer",
    )
    assert "skip" in error["message"]
    assert_error(client.post(url, json={"interrupt_id": "old", "answer": "skip"}), 409, "conflict")
    assert_error(client.post(url, json={"answer": "skip"}), 422, "validation_error")
    assert_error(client.post(url, json={"interrupt_id": "x", "answer": 3}), 422, "validation_error")
    assert settle(client, run_id)["question"]["interrupt_id"] == interrupt_id  # nothing changed

    ok = client.post(url, json={"interrupt_id": interrupt_id, "answer": "skip"})
    assert ok.status_code == 202
    settle(client, run_id)
    # the same answer again is for a question that is gone
    assert_error(
        client.post(url, json={"interrupt_id": interrupt_id, "answer": "skip"}), 409, "conflict"
    )


def test_answering_a_run_that_is_not_waiting(client: TestClient) -> None:
    run_id = client.post("/runs", json={"layout": sample_layout()}).json()["id"]
    run = settle(client, run_id)
    body = {"interrupt_id": run["question"]["interrupt_id"], "answer": "skip"}
    first = client.post(f"/runs/{run_id}/answer", json=body)
    assert first.status_code == 202
    second = client.post(f"/runs/{run_id}/answer", json=body)  # before the run has settled
    assert_error(second, 409, "conflict")


def test_unknown_run(client: TestClient) -> None:
    assert_error(client.get("/runs/nope"), 404, "run_not_found")
    body = {"interrupt_id": "x", "answer": "skip"}
    assert_error(client.post("/runs/nope/answer", json=body), 404, "run_not_found")
    assert_error(client.get("/nothing-here"), 404, "not_found")


def test_invalid_layout_says_where(client: TestClient) -> None:
    layout = sample_layout()
    layout["markers"]["spawn_a"] = [9999.0, 1.0]  # outside the map
    error = assert_error(client.post("/runs", json={"layout": layout}), 422, "validation_error")
    assert "outside the map" in json.dumps(error["details"])
    assert "9999" not in error["message"]

    del layout["walls"]
    error = assert_error(client.post("/runs", json={"layout": layout}), 422, "validation_error")
    assert error["details"][0]["loc"] == ["layout", "walls"]


def test_bad_json_bodies(client: TestClient) -> None:
    assert_error(client.post("/runs", json={}), 422, "validation_error")
    assert_error(
        client.post("/runs", json={"layout": sample_layout(), "x": 1}), 422, "validation_error"
    )
    broken = client.post(
        "/runs", content=b"{not json", headers={"content-type": "application/json"}
    )
    assert_error(broken, 422, "validation_error")


def test_bad_uploads(client: TestClient) -> None:
    assert_error(
        client.post("/runs", files={"image": ("a.txt", b"hello", "text/plain")}),
        415,
        "unsupported_type",
    )
    assert_error(
        client.post("/runs", files={"image": ("a.png", png_bytes()[:30], "image/png")}),
        422,
        "corrupt_image",
    )
    assert_error(
        client.post("/runs", files={"other": ("a.png", png_bytes(), "image/png")}),
        422,
        "missing_image",
    )
    assert_error(
        client.post("/runs", data={"image": "text, not a file"}, files={"x": ("x", b"x")}),
        422,
        "missing_image",
    )


def test_oversized_upload_is_refused(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("app.uploads.MAX_UPLOAD_BYTES", 100)
    monkeypatch.setattr("app.api.runs.MAX_UPLOAD_BYTES", 100)
    big = png_bytes() + b"0" * 200
    assert_error(
        client.post("/runs", files={"image": ("a.png", big, "image/png")}), 413, "too_large"
    )


def test_other_content_type(client: TestClient) -> None:
    assert_error(
        client.post("/runs", content=b"x", headers={"content-type": "text/plain"}),
        415,
        "unsupported_media_type",
    )
    assert_error(client.post("/runs"), 415, "unsupported_media_type")


def test_nothing_is_created_for_a_refused_request(client: TestClient, settings: Settings) -> None:
    client.post("/runs", json={})
    client.post("/runs", files={"image": ("a.txt", b"hello", "text/plain")})
    runs = settings.runs_dir / "runs.sqlite"
    with sqlite3.connect(runs) as db:
        assert db.execute("SELECT count(*) FROM runs").fetchone() == (0,)
    assert not (settings.data_dir / "uploads").exists()


def test_run_survives_a_restart(settings: Settings) -> None:
    with TestClient(create_app(settings)) as first:
        run_id = first.post("/runs", json={"layout": sample_layout()}).json()["id"]
        before = settle(first, run_id)
    with TestClient(create_app(settings)) as second:
        after = second.get(f"/runs/{run_id}").json()
        assert after["status"] == "waiting"
        assert after["question"] == before["question"]
        ok = second.post(
            f"/runs/{run_id}/answer",
            json={"interrupt_id": after["question"]["interrupt_id"], "answer": "skip"},
        )
        assert ok.status_code == 202
        assert settle(second, run_id)["status"] == "waiting"  # round 2's question


def gps_jpeg(side: int) -> bytes:
    exif = Image.Exif()
    exif[0x8825] = {1: "N", 2: (52.0, 31.0, 0.0)}  # GPS block
    noise = Image.frombytes("RGB", (side, side), os.urandom(side * side * 3))
    out = io.BytesIO()
    noise.save(out, "JPEG", quality=95, exif=exif)
    return out.getvalue()


def test_large_upload_never_reaches_disk_unstripped(
    client: TestClient, settings: Settings, monkeypatch: pytest.MonkeyPatch, quick_reader: None
) -> None:
    def no_spill(self: Any, *args: Any) -> None:
        raise AssertionError("an upload part was written to a temp file")

    monkeypatch.setattr(tempfile.SpooledTemporaryFile, "rollover", no_spill)
    raw = gps_jpeg(1100)
    assert len(raw) > 1024 * 1024  # past the form parser's default spool size
    response = client.post("/runs", files={"image": ("big.jpg", raw, "image/jpeg")})
    assert response.status_code == 202
    assert settle(client, response.json()["id"])["status"] == "waiting"
    (stored,) = (settings.data_dir / "uploads").glob("*.png")
    with Image.open(stored) as opened:
        assert not opened.getexif()


def post_chunked(
    client: TestClient, content_type: str, chunks: list[bytes], path: str = "/runs"
) -> tuple[dict[str, Any], int]:
    """POSTs `path` as raw ASGI messages with no Content-Length; returns (reply, chunks pulled).

    TestClient reads a whole body before sending, so it cannot show how much the app consumed.
    """
    pulled = 0
    sent: list[dict[str, Any]] = []

    async def receive() -> dict[str, Any]:
        nonlocal pulled
        if pulled >= len(chunks):
            return {"type": "http.disconnect"}
        pulled += 1
        return {
            "type": "http.request",
            "body": chunks[pulled - 1],
            "more_body": pulled < len(chunks),
        }

    async def send(message: dict[str, Any]) -> None:
        sent.append(message)

    scope = {
        "type": "http",
        "asgi": {"version": "3.0"},
        "http_version": "1.1",
        "method": "POST",
        "scheme": "http",
        "path": path,
        "raw_path": path.encode(),
        "query_string": b"",
        "root_path": "",
        "headers": [(b"content-type", content_type.encode())],
        "client": ("test", 1),
        "server": ("test", 80),
    }
    asyncio.run(client.app(scope, receive, send))
    start = next(m for m in sent if m["type"] == "http.response.start")
    body = b"".join(m.get("body", b"") for m in sent if m["type"] == "http.response.body")
    return {"status": start["status"], **json.loads(body)}, pulled


JSON = {"content-type": "application/json"}


def test_answer_over_the_limit_is_refused(client: TestClient) -> None:
    body = json.dumps({"interrupt_id": "x", "answer": "y" * 100_000}).encode()
    assert_error(client.post("/runs/nope/answer", content=body, headers=JSON), 413, "too_large")
    chunks = [body[i : i + 1024] for i in range(0, len(body), 1024)]
    reply, pulled = post_chunked(client, "application/json", chunks, path="/runs/nope/answer")
    assert (reply["status"], reply["error"]["code"]) == (413, "too_large")
    assert pulled <= 20 < len(chunks)


def test_longest_letters_answer_fits_the_limit(client: TestClient) -> None:
    pairs = {f"c{i}": "other" for i in range(read_stage.MAX_LETTERS_ANSWER)}
    inner = json.dumps(pairs)[: read_stage.MAX_LETTERS_ANSWER]
    body = json.dumps({"interrupt_id": "x", "answer": inner}).encode()
    assert_error(client.post("/runs/nope/answer", content=body, headers=JSON), 404, "run_not_found")


def test_answer_needs_a_json_content_type(client: TestClient) -> None:
    body = b'{"interrupt_id": "x", "answer": "skip"}'
    for headers in ({"content-type": "text/plain"}, {}):
        reply = client.post("/runs/nope/answer", content=body, headers=headers)
        assert_error(reply, 415, "unsupported_media_type")


def test_answer_validation_details(client: TestClient) -> None:
    def details(**kwargs: Any) -> list[dict[str, Any]]:
        reply = client.post("/runs/nope/answer", headers=JSON, **kwargs)
        assert_error(reply, 422, "validation_error")
        return reply.json()["error"]["details"]  # type: ignore[no-any-return]

    def one(loc: list[str], message: str, kind: str) -> list[dict[str, Any]]:
        return [{"loc": loc, "message": message, "type": kind}]

    assert details(json={"interrupt_id": "x"}) == one(
        ["body", "answer"], "Field required", "missing"
    )
    assert details(content=b"{bad") == one(["body", "1"], "JSON decode error", "json_invalid")
    assert details(content=b"") == one(["body"], "Field required", "missing")
    assert details(json={"interrupt_id": "x", "answer": "y", "z": 1}) == one(
        ["body", "z"], "Extra inputs are not permitted", "extra_forbidden"
    )
    assert details(json=[1]) == one(
        ["body"],
        "Input should be a valid dictionary or object to extract fields from",
        "model_attributes_type",
    )


def test_openapi_describes_the_answer_body(client: TestClient) -> None:
    post = client.get("/openapi.json").json()["paths"]["/runs/{run_id}/answer"]["post"]
    assert post["requestBody"]["required"] is True
    schema = post["requestBody"]["content"]["application/json"]["schema"]
    assert set(schema["properties"]) == {"interrupt_id", "answer"}


def test_json_over_one_mb_is_refused(client: TestClient) -> None:
    padded = json.dumps({"layout": sample_layout(), "pad": "x" * (3 * 1024 * 1024)}).encode()
    headers = {"content-type": "application/json"}
    assert_error(client.post("/runs", content=padded, headers=headers), 413, "too_large")

    chunks = [padded[i : i + 64 * 1024] for i in range(0, len(padded), 64 * 1024)]
    reply, pulled = post_chunked(client, "application/json", chunks)
    assert (reply["status"], reply["error"]["code"]) == (413, "too_large")
    assert pulled <= 20 < len(chunks)  # refused while streaming, not after buffering it all


def test_declared_length_over_the_cap_is_refused(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("app.api.runs.MAX_UPLOAD_BYTES", 100)
    monkeypatch.setattr("app.api.runs.MULTIPART_SLACK", 100)
    big = png_bytes() + b"0" * 500
    files = {"image": ("a.png", big, "image/png")}
    assert_error(client.post("/runs", files=files), 413, "too_large")


def test_chunked_upload_over_the_cap_is_refused(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("app.api.runs.MAX_UPLOAD_BYTES", 100)
    monkeypatch.setattr("app.api.runs.MULTIPART_SLACK", 100)
    head = b'--b\r\nContent-Disposition: form-data; name="image"; filename="a.png"\r\n\r\n'
    chunks = [head] + [b"0" * 100] * 50
    reply, pulled = post_chunked(client, "multipart/form-data; boundary=b", chunks)
    assert (reply["status"], reply["error"]["code"]) == (413, "too_large")
    assert pulled < 5  # stopped soon after the cap, long before the 51 chunks


def test_malformed_multipart_is_a_clear_400(client: TestClient) -> None:
    headers = {"content-type": "multipart/form-data"}  # no boundary
    assert_error(client.post("/runs", content=b"abc", headers=headers), 400, "bad_form")


def test_a_raising_node_shows_failed_with_its_error(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    def broken(layout: dict[str, Any]) -> dict[str, Any]:
        raise RuntimeError("rules crashed")

    monkeypatch.setattr("app.agent.stubs.check_layout", broken)
    run_id = client.post("/runs", json={"layout": sample_layout()}).json()["id"]
    run = settle(client, run_id)
    assert run["status"] == "failed"
    assert "RuntimeError" not in run["error"]
    assert run["error"]
    assert run["question"] is None


def test_run_says_which_data_it_uses(client: TestClient, settings: Settings) -> None:
    run = client.post("/runs", json={"layout": sample_layout()}).json()
    assert (run["fix_rounds"], run["model_mode"]) == ("stub", settings.model_mode)


def test_a_run_in_record_missing_mode_shows_it(tmp_path: Path) -> None:
    mode = Settings(_env_file=None, data_dir=tmp_path / "data", model_mode="record_missing")
    with TestClient(create_app(mode)) as client:
        created = client.post("/runs", json={"layout": sample_layout()})
        assert created.status_code == 202 and created.json()["model_mode"] == "record_missing"
        assert client.get(f"/runs/{created.json()['id']}").json()["model_mode"] == "record_missing"


def test_a_run_keeps_the_modes_it_started_with(tmp_path: Path) -> None:
    data = tmp_path / "data"
    stub = Settings(_env_file=None, data_dir=data, fix_rounds="stub", model_mode="replay")
    with TestClient(create_app(stub)) as client:
        run_id = client.post("/runs", json={"layout": sample_layout()}).json()["id"]
    real = Settings(_env_file=None, data_dir=data, fix_rounds="luna", model_mode="live")
    with TestClient(create_app(real)) as client:
        old = client.get(f"/runs/{run_id}").json()
        assert (old["fix_rounds"], old["model_mode"]) == ("stub", "replay")
        new = client.post("/runs", json={"layout": sample_layout()}).json()
        assert (new["fix_rounds"], new["model_mode"]) == ("luna", "live")


OLD_RUNS = (
    "CREATE TABLE runs (id TEXT PRIMARY KEY, created TEXT NOT NULL, updated TEXT NOT NULL,"
    " status TEXT NOT NULL, stage TEXT, layout_versions INTEGER NOT NULL DEFAULT 0,"
    " cost_usd REAL NOT NULL DEFAULT 0, error TEXT)"
)


def old_runs_db(path: Path) -> sqlite3.Connection:
    path.parent.mkdir(parents=True)
    db = sqlite3.connect(path)
    db.execute(OLD_RUNS)
    for run_id in ("real", "stub", "none"):
        db.execute(
            "INSERT INTO runs (id, created, updated, status) VALUES (?, 'a', 'a', 'queued')",
            (run_id,),
        )
    return db


def test_old_rows_get_their_fix_rounds_from_stored_data(settings: Settings) -> None:
    from app.agent.history import EventLog
    from app.agent.runs import RunStore
    from app.fixes.memo import CallMemo
    from app.llm.cost import Call, CallStore

    path = settings.runs_dir / "runs.sqlite"
    old_runs_db(path).commit()
    CallStore(path).add(
        "real",
        Call(
            model="m",
            prompt_tokens=1,
            completion_tokens=1,
            cost_usd=0.01,
            seconds=1,
            tag="fix round 1",
        ),
    )
    CallMemo(path, "other", 1, 0)  # creates fix_calls
    log = EventLog(path)
    log.append("stub", "question", {"kind": "fix_round", "round": 1})
    log.append("none", "question", {"kind": "letters"})
    store = RunStore(path)
    assert store.get("real").fix_rounds == "luna"
    assert store.get("stub").fix_rounds == "stub"
    assert store.get("none").fix_rounds is None
    assert store.get("none").model_mode is None
    with TestClient(create_app(settings)) as client:
        assert client.get("/runs/none").json()["fix_rounds"] is None


def test_two_processes_adding_the_columns_do_not_clash(settings: Settings) -> None:
    from app.agent.runs import RunStore

    path = settings.runs_dir / "runs.sqlite"
    old_runs_db(path).commit()
    RunStore(path)  # the first process adds the columns

    class Blind:
        """A connection that has not seen the columns yet."""

        def __init__(self, db: sqlite3.Connection) -> None:
            self.db = db

        def execute(self, sql: str, *args: Any) -> Any:
            return [] if sql.startswith("PRAGMA table_info(runs)") else self.db.execute(sql, *args)

        def __getattr__(self, name: str) -> Any:
            return getattr(self.db, name)

    class Second(RunStore):
        def _db(self) -> Any:
            real = super()._db()
            real.thing = Blind(real.thing)
            return real

    Second(path)  # raises "duplicate column name" without the guard
