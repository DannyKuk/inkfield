"""Record/replay of model calls: keys, misses, secrets, LangChain and plain HTTP clients."""

import asyncio
import base64
import io
import json
import re
from pathlib import Path

import httpx
import httpx2
import pytest
from langchain_core.messages import HumanMessage
from PIL import Image
from pydantic import BaseModel

from app.llm import make_llm, structured
from app.llm.claude_cli import ClaudeCliChat
from app.llm.recording import (
    Cassette,
    RecordingError,
    RecordingLeak,
    ReplayMiss,
    async_record_transport,
    async_replay_transport,
    record_transport,
    recording_runner,
    replay_transport,
    request_key,
    scrub_ids,
)
from tests.test_llm_factory import Fix, settings

FIXTURES = Path(__file__).parent / "fixtures"
SECRET = "sk-test-FAKE-or"


def completion(content: str) -> dict:
    message = {"role": "assistant", "content": content}
    return {
        "id": "gen-account-linked",
        "object": "chat.completion",
        "created": 0,
        "model": "openai/gpt-6-luna",
        "choices": [{"index": 0, "finish_reason": "stop", "message": message}],
        "usage": {"prompt_tokens": 3, "completion_tokens": 2, "total_tokens": 5, "cost": 0.0001},
    }


def fake_provider(content: str = '{"note": "ok"}') -> httpx.MockTransport:
    return httpx.MockTransport(lambda request: httpx.Response(200, json=completion(content)))


def recording_llm(folder: Path, inner: httpx.MockTransport):
    cassette = Cassette(folder, [SECRET])
    client = httpx.Client(transport=record_transport(cassette, inner))
    return make_llm(
        settings(model_mode="record", recordings_dir=folder), http_client=client, ledger=None
    )


def replaying_llm(folder: Path):
    return make_llm(
        settings(model_mode="replay", recordings_dir=folder, openrouter_api_key=None), ledger=None
    )


def chain(error: BaseException | None):
    while error is not None:
        yield error
        error = error.__cause__ or error.__context__


def test_tests_run_in_replay_mode():
    assert settings().model_mode == "replay"


def test_record_then_replay_with_langchain(tmp_path):
    recorded = recording_llm(tmp_path, fake_provider()).invoke([HumanMessage("q")])
    (file,) = tmp_path.rglob("*.json")
    assert file.parent.name == "openai__gpt-6-luna"
    llm = replaying_llm(tmp_path)  # no key, no network
    assert llm.invoke([HumanMessage("q")]).content == recorded.content == '{"note": "ok"}'


def test_structured_call_replays(tmp_path):
    messages = [HumanMessage("structured q")]
    structured(recording_llm(tmp_path, fake_provider()), Fix).invoke(messages)
    out = structured(replaying_llm(tmp_path), Fix).invoke(messages)
    assert out["parsed"] == Fix(note="ok")


def test_replay_miss_names_the_key(tmp_path):
    body = {"model": "m", "messages": [{"role": "user", "content": "x"}]}
    with pytest.raises(ReplayMiss, match=request_key(body)):
        Cassette(tmp_path).replay(body)
    llm = replaying_llm(tmp_path)
    with pytest.raises(ReplayMiss, match=r"key [0-9a-f]{16} \(model openai/gpt-6-luna\)") as caught:
        llm.invoke([HumanMessage("never recorded")])  # the top-level error, not a wrapped one
    assert caught.value.key in str(caught.value)
    with pytest.raises(ReplayMiss, match=caught.value.key):
        asyncio.run(llm.ainvoke([HumanMessage("never recorded")]))


def test_different_prompt_or_model_is_a_different_key():
    a = {"model": "m", "messages": [{"role": "user", "content": "a"}]}
    assert request_key(a) != request_key({**a, "model": "n"})
    assert request_key(a) != request_key({**a, "messages": [{"role": "user", "content": "b"}]})
    assert request_key(a) == request_key({**a, "user": "someone"})  # account ids do not count


def test_tool_call_ids_do_not_change_the_key():
    def turn(call_id: str) -> dict:
        call = {"id": call_id, "type": "function", "function": {"name": "f", "arguments": "{}"}}
        return {
            "model": "m",
            "messages": [
                {"role": "assistant", "tool_calls": [call]},
                {"role": "tool", "tool_call_id": call_id, "content": "1"},
            ],
        }

    assert request_key(turn("call_zQ81")) == request_key(turn("call_other"))
    assert scrub_ids(turn("call_zQ81"), {})["messages"][1]["tool_call_id"] == "call_1"


def test_recording_drops_ids_and_stores_no_headers(tmp_path):
    recording_llm(tmp_path, fake_provider()).invoke([HumanMessage("q")])
    (file,) = tmp_path.rglob("*.json")
    text = file.read_text()
    assert "gen-account-linked" not in text
    assert SECRET not in text
    assert "authorization" not in text.lower()
    assert json.loads(text)["usage"]["cost"] == 0.0001


def test_a_secret_in_a_recording_is_refused(tmp_path):
    echo = fake_provider(f"your key is {SECRET}")
    with pytest.raises(Exception) as caught:
        recording_llm(tmp_path, echo).invoke([HumanMessage("q")])
    assert any(isinstance(e, RecordingLeak) for e in chain(caught.value))
    assert not list(tmp_path.rglob("*.json"))


def test_committed_recordings_have_no_keys():
    pattern = re.compile(r"sk-[A-Za-z0-9_-]{8,}|bearer\s|authorization|api[_-]?key", re.IGNORECASE)
    files = list(FIXTURES.rglob("*.json"))
    assert files
    assert [p.name for p in files if pattern.search(p.read_text())] == []


def test_committed_recordings_replay_and_keys_match():
    cassette = Cassette(FIXTURES / "recorded")
    files = sorted((FIXTURES / "recorded").rglob("*.json"))
    assert files
    for path in files:
        record = json.loads(path.read_text())
        body = record["http"]["request"]["body"]
        assert request_key(body) == record["key"], path.name
        assert cassette.replay(body) == record["http"]
        client = httpx.Client(transport=replay_transport(cassette))
        got = client.post("https://example.invalid/x", json=body)
        assert got.status_code == record["http"]["status"]
        assert got.json() == record["http"]["response"]


def png_url(image: Image.Image, **save) -> str:
    out = io.BytesIO()
    image.save(out, "PNG", **save)
    return "data:image/png;base64," + base64.b64encode(out.getvalue()).decode()


def cutout() -> Image.Image:
    picture = Image.open(next((FIXTURES / "jev" / "cutouts").glob("*.png")))
    picture.load()
    return picture


def test_the_key_ignores_how_a_png_was_compressed():
    picture = cutout()
    fast = png_url(picture, compress_level=1)
    small = png_url(picture, compress_level=9, optimize=True)
    assert fast != small  # the bytes differ, as they do between zlib and zlib-ng
    one = {"model": "m", "messages": [{"content": [{"image_url": {"url": fast}}]}]}
    two = {"model": "m", "messages": [{"content": [{"image_url": {"url": small}}]}]}
    assert request_key(one) == request_key(two)


def test_the_key_sees_a_changed_pixel_or_size():
    picture = cutout()
    moved = picture.copy()
    moved.putpixel((0, 0), 0 if moved.getpixel((0, 0)) else 255)
    smaller = picture.crop((0, 0, picture.width - 1, picture.height))
    assert len({request_key({"u": png_url(i)}) for i in (picture, moved, smaller)}) == 3


def test_the_key_sees_a_transparent_colour():
    picture = cutout().convert("RGB")
    plain = png_url(picture)
    see_through = png_url(picture, transparency=(255, 255, 255))
    assert request_key({"u": plain}) != request_key({"u": see_through})


def test_a_recording_replays_with_its_image_compressed_differently():
    path = next((FIXTURES / "recorded" / "typesafe__jev-1.14").glob("*.json"))
    record = json.loads(path.read_text())
    body = record["http"]["request"]["body"]

    def swap(obj):
        if isinstance(obj, dict):
            return {k: swap(v) for k, v in obj.items()}
        if isinstance(obj, list):
            return [swap(v) for v in obj]
        if isinstance(obj, str) and obj.startswith("data:image/png"):
            image = Image.open(io.BytesIO(base64.b64decode(obj.split(",", 1)[1])))
            return png_url(image, compress_level=1)
        return obj

    again = swap(body)
    assert again != body
    assert Cassette(FIXTURES / "recorded").replay(again) == record["http"]


def test_record_and_replay_with_httpx2(tmp_path):
    cassette = Cassette(tmp_path)
    body = {"model": "typesafe/jev-1.14", "question": "yes?"}
    inner = httpx2.MockTransport(lambda r: httpx2.Response(200, json={"id": "x", "answer": 1}))
    sent = httpx2.Client(transport=record_transport(cassette, inner, lib=httpx2))
    assert sent.post("https://example.invalid/d", json=body).json() == {"id": "x", "answer": 1}
    again = httpx2.Client(transport=replay_transport(cassette, lib=httpx2))
    assert again.post("https://example.invalid/d", json=body).json() == {"answer": 1}
    with pytest.raises(ReplayMiss):
        again.post("https://example.invalid/d", json={**body, "question": "no?"})


def test_async_record_and_replay(tmp_path):
    asyncio.run(_async_round_trip(tmp_path))


async def _async_round_trip(tmp_path):
    cassette = Cassette(tmp_path)
    body = {"model": "m", "q": 1}
    inner = httpx.MockTransport(lambda r: httpx.Response(200, json={"a": 2}))
    async with httpx.AsyncClient(transport=async_record_transport(cassette, inner)) as client:
        assert (await client.post("https://example.invalid/x", json=body)).json() == {"a": 2}
    async with httpx.AsyncClient(transport=async_replay_transport(cassette)) as client:
        assert (await client.post("https://example.invalid/x", json=body)).json() == {"a": 2}
        with pytest.raises(ReplayMiss):
            await client.post("https://example.invalid/x", json={"model": "m", "q": 2})


def test_claude_cli_record_and_replay_with_ids_scrubbed(tmp_path):
    cassette = Cassette(tmp_path)
    stdout = json.dumps({"result": "hi", "session_id": "sess-123", "uuid": "u-9", "usage": {}})
    live = recording_runner(cassette, "record", lambda argv, stdin: stdout)
    out = ClaudeCliChat(runner=live).invoke([HumanMessage("q")])
    (file,) = tmp_path.rglob("*.json")
    assert "sess-123" not in file.read_text() and "u-9" not in file.read_text()
    replay = recording_runner(cassette, "replay", lambda argv, stdin: pytest.fail("called the CLI"))
    assert ClaudeCliChat(runner=replay).invoke([HumanMessage("q")]).content == out.content == "hi"
    with pytest.raises(ReplayMiss):
        ClaudeCliChat(runner=replay).invoke([HumanMessage("other")])
    with pytest.raises(RecordingError):
        recording_runner(cassette, "record", lambda argv, stdin: "not json")([], "x")


class Cover(BaseModel):
    id: int
    note: str


def test_claude_cli_record_missing_replays_what_is_recorded_and_sends_the_rest(tmp_path):
    cassette, sent = Cassette(tmp_path), []

    def runner(argv, stdin):
        sent.append(stdin)
        return json.dumps({"result": f"answer to {stdin}"})

    run = recording_runner(cassette, "record_missing", runner)
    first = ClaudeCliChat(runner=run).invoke([HumanMessage("q")])
    again = ClaudeCliChat(runner=run).invoke([HumanMessage("q")])
    assert first.content == again.content and len(sent) == 1
    ClaudeCliChat(runner=run).invoke([HumanMessage("other")])
    assert len(sent) == 2


def test_claude_cli_structured_answer_with_an_id_field_survives(tmp_path):
    cassette = Cassette(tmp_path)
    answer = {"structured_output": {"id": 3, "note": "x"}, "session_id": "sess-1", "uuid": "u-1"}
    live = recording_runner(cassette, "record", lambda argv, stdin: json.dumps(answer))
    recorded = structured(ClaudeCliChat(runner=live), Cover).invoke([HumanMessage("q")])
    replay = recording_runner(cassette, "replay", lambda argv, stdin: pytest.fail("called the CLI"))
    replayed = structured(ClaudeCliChat(runner=replay), Cover).invoke([HumanMessage("q")])
    assert recorded["parsed"] == replayed["parsed"] == Cover(id=3, note="x")
    (file,) = tmp_path.rglob("*.json")
    assert "sess-1" not in file.read_text() and "u-1" not in file.read_text()


def test_record_refuses_a_streamed_answer(tmp_path):
    headers = {"content-type": "text/event-stream"}
    streaming = httpx.MockTransport(
        lambda r: httpx.Response(200, headers=headers, content=b'data: {"id": "gen-1"}\n\n')
    )
    client = httpx.Client(transport=record_transport(Cassette(tmp_path), streaming))
    llm = make_llm(
        settings(model_mode="record", recordings_dir=tmp_path), http_client=client, ledger=None
    )
    with pytest.raises(RecordingError, match="not JSON"):
        list(llm.stream([HumanMessage("q")]))
    assert not list(tmp_path.rglob("*.json"))


def test_record_through_make_llm_keeps_the_configured_key_out_of_the_file(tmp_path, monkeypatch):
    seen = []

    def echo_key(request: httpx.Request) -> httpx.Response:
        seen.append(request.headers["authorization"])
        return httpx.Response(200, json=completion(f"you sent {request.headers['authorization']}"))

    monkeypatch.setattr(httpx, "HTTPTransport", lambda: httpx.MockTransport(echo_key))
    cfg = settings(model_mode="record", recordings_dir=tmp_path)  # real clients, secrets list
    with pytest.raises(RecordingLeak):
        make_llm(cfg, ledger=None).invoke([HumanMessage("q")])
    assert seen == [f"Bearer {SECRET}"]  # the key did go to the (mock) provider, not to a file
    assert not list(tmp_path.rglob("*.json"))
    monkeypatch.setattr(
        httpx,
        "HTTPTransport",
        lambda: httpx.MockTransport(lambda r: httpx.Response(200, json=completion("ok"))),
    )
    make_llm(cfg, ledger=None).invoke([HumanMessage("q")])
    (file,) = tmp_path.rglob("*.json")
    assert SECRET not in file.read_text()


def test_replay_needs_no_key_for_any_provider(tmp_path):
    assert replaying_llm(tmp_path).openai_api_key.get_secret_value() == "replay"
    for provider in ("anthropic", "lmstudio"):
        cfg = settings(
            llm_provider=provider,
            model_mode="replay",
            recordings_dir=tmp_path,
            openrouter_api_key=None,
            anthropic_api_key=None,
        )
        assert make_llm(cfg, ledger=None) is not None
