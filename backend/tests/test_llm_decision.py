"""Decision client: question wire shapes, 512 px images, fail closed, ledger, record/replay."""

import asyncio
import base64
import io
import json

import httpx2
import pytest
from PIL import Image
from PIL.PngImagePlugin import PngInfo

from app.llm import BudgetExceeded, ProviderRefused
from app.llm.cost import Call, CallStore, RunLedger
from app.llm.decision import (
    AskUser,
    Choice,
    ChoiceAnswer,
    DecisionClient,
    ImageError,
    JevAuthError,
    JevBadRequest,
    JevError,
    Picture,
    Scale,
    ScaleAnswer,
    YesNo,
    YesNoAnswer,
    build_request,
    pad_image,
)
from app.llm.recording import Cassette, ReplayMiss
from tests.jev_letters import letters_request, recorded_sketch
from tests.test_llm_factory import settings


def png(size=(40, 20), color="white", mode="RGB", **save) -> bytes:
    out = io.BytesIO()
    Image.new(mode, size, color).save(out, "PNG", **save)
    return out.getvalue()


def ledger(tmp_path, budget=0.25) -> RunLedger:
    return RunLedger(CallStore(tmp_path / "runs.sqlite"), "run", budget)


def live(handler, tmp_path=None, **kw) -> DecisionClient:
    """A client in live mode over a fake Jev: no key leaves the machine, nothing is recorded."""
    mock = httpx2.MockTransport(handler)
    led = ledger(tmp_path) if tmp_path else None
    return DecisionClient(
        settings(model_mode="live"), ledger=led, transport=mock, async_transport=mock, **kw
    )


def answering(answers, status=200, usage=None):
    body = {"model": "typesafe/jev-1.14-x", "answers": answers, "usage": usage or {}}
    return lambda request: httpx2.Response(status, json=body)


COLOURS = Choice(instructions="Which colour?", options={"red": "a red thing", "blue": "a blue one"})
ONE = {"q": COLOURS}
GOOD = {
    "type": "choice",
    "choice": "red",
    "probabilities": {"red": 0.9, "blue": 0.1},
    "confidence": 0.8,
}


# ---------------------------------------------------------------------------------- images ----
def test_pad_makes_a_512_square_with_the_corner_colour():
    out = Image.open(io.BytesIO(pad_image(png((40, 20), (10, 20, 30)))))
    assert out.size == (512, 512) and out.format == "PNG"
    assert out.getpixel((0, 0)) == (10, 20, 30)


def test_pad_fits_a_big_image_inside_512():
    out = Image.open(io.BytesIO(pad_image(png((2000, 1000), "black"))))
    assert out.size == (512, 512)
    assert out.getpixel((256, 256)) == (0, 0, 0)


def test_pad_drops_metadata_and_flattens_transparency():
    info = PngInfo()
    info.add_text("GPS", "48.1,11.5")
    raw = png((30, 30), (0, 0, 0, 0), mode="RGBA", pnginfo=info)
    assert Image.open(io.BytesIO(raw)).text == {"GPS": "48.1,11.5"}
    out = Image.open(io.BytesIO(pad_image(raw)))
    assert out.text == {} and out.getpixel((0, 0)) == (255, 255, 255)


def test_unreadable_bytes_are_refused():
    with pytest.raises(ImageError):
        pad_image(b"not an image")


def sent(picture: Picture) -> Image.Image:
    url = build_request("m", [picture], ONE)["state"][0]["image_url"]["url"]
    assert url.startswith("data:image/png;base64,")
    return Image.open(io.BytesIO(base64.b64decode(url.split(",", 1)[1])))


def test_a_picture_is_always_a_fresh_512_png_however_it_is_made():
    info = PngInfo()
    info.add_text("GPS", "48.1,11.5")
    jpeg = io.BytesIO()
    Image.new("RGB", (512, 512), "red").save(jpeg, "JPEG")
    for raw in (png((160, 160)), png((512, 512), pnginfo=info), jpeg.getvalue()):
        for picture in (Picture(raw), Picture.from_bytes(raw)):
            out = sent(picture)
            assert out.size == (512, 512) and out.format == "PNG" and out.text == {}


def test_padding_a_padded_picture_changes_nothing():
    padded = pad_image(png((40, 20), (10, 20, 30)))
    assert Picture(padded).png == padded


def test_a_colour_key_counts_as_transparent_in_any_mode():
    for mode, key, color in (("RGB", (1, 2, 3), (1, 2, 3)), ("L", 7, 7)):
        raw = io.BytesIO()
        Image.new(mode, (30, 30), color).save(raw, "PNG", transparency=key)
        assert Image.open(io.BytesIO(pad_image(raw.getvalue()))).getpixel((0, 0)) == (255,) * 3


# -------------------------------------------------------------------------------- questions ----
def test_wire_shapes_of_the_three_question_kinds():
    body = build_request(
        "typesafe/jev-1.14",
        ["text", Picture.from_bytes(png())],
        {
            "a": YesNo(instructions="Is it?"),
            "b": YesNo(instructions="Is it?", yes="when so", no="when not"),
            "c": COLOURS,
            "d": Scale(instructions="How tall?", levels=["short", "tall"]),
        },
    )
    assert body["model"] == "typesafe/jev-1.14"
    assert body["state"][0] == "text"
    assert body["state"][1]["image_url"]["url"].startswith("data:image/png;base64,")
    assert body["questions"] == {
        "a": {"type": "noul", "instructions": "Is it?"},
        "b": {
            "type": "noul",
            "instructions": "Is it?",
            "criteria": {"true": "when so", "false": "when not"},
        },
        "c": {
            "type": "choice",
            "instructions": "Which colour?",
            "criteria": {"red": "a red thing", "blue": "a blue one"},
        },
        "d": {"type": "score", "instructions": "How tall?", "criteria": ["short", "tall"]},
    }


@pytest.mark.parametrize(
    "make",
    [
        lambda: Choice(instructions="Which?", options={"only": "one"}),
        lambda: Choice(instructions="", options={"a": "x", "b": "y"}),
        lambda: Scale(instructions="How?", levels=["one"]),
        lambda: Choice(instructions="Which?", options={"a": "x", "b": "y"}, extra=1),
    ],
)
def test_malformed_questions_are_refused_before_sending(make):
    with pytest.raises(ValueError):
        make()


def test_only_text_and_pictures_can_be_in_the_state():
    loose = {"type": "image_url", "image_url": {"url": "data:image/png;base64,AAAA"}}
    for part in (loose, b"raw bytes", 3):
        with pytest.raises(ValueError, match="Picture"):
            build_request("m", ["text", part], ONE)


def test_names_that_recordings_drop_are_refused():
    with pytest.raises(ValueError):
        build_request("m", "s", {"id": COLOURS})
    odd = Choice(instructions="Which?", options={"user": "x", "other": "y"})
    with pytest.raises(ValueError):
        build_request("m", "s", {"q": odd})


def test_nothing_to_ask_or_nothing_to_look_at_is_refused():
    with pytest.raises(ValueError):
        build_request("m", "state", {})
    with pytest.raises(ValueError):
        build_request("m", [], ONE)
    with pytest.raises(ValueError):
        build_request("m", "state", {"": COLOURS})


def test_a_malformed_question_makes_no_call(tmp_path):
    calls = []
    client = live(lambda r: calls.append(r) or httpx2.Response(200, json={}), tmp_path)
    with pytest.raises(ValueError):
        client.decide("state", {})
    assert calls == [] and client.ledger.store.calls("run") == []


# ------------------------------------------------------------------------------- the answers ----
def test_all_three_answer_kinds():
    questions = {
        "yes": YesNo(instructions="Is it?"),
        "colour": COLOURS,
        "tall": Scale(instructions="How tall?", levels=["short", "mid", "tall"]),
    }
    answers = {
        "yes": {"type": "noul", "noul": 0.75},
        "colour": GOOD,
        "tall": {
            "type": "score",
            "score": 1.35,
            "legend": {"0": "short", "1": "mid", "2": "tall"},
            "probabilities": {"0": 0.1, "1": 0.45, "2": 0.45},
            "confidence": 0.6,
        },
    }
    result = live(answering(answers)).decide("state", questions)
    assert result["yes"] == YesNoAnswer(probability=0.75)
    assert result["colour"] == ChoiceAnswer(**{k: v for k, v in GOOD.items() if k != "type"})
    assert result["tall"] == ScaleAnswer(
        score=1.35, probabilities={0: 0.1, 1: 0.45, 2: 0.45}, confidence=0.6
    )


def test_the_key_is_sent_and_the_questions_arrive():
    seen = []

    def handler(request):
        seen.append(request)
        return httpx2.Response(200, json={"answers": {"q": GOOD}})

    live(handler).decide("a state", ONE)
    (request,) = seen
    assert str(request.url) == "https://openrouter.ai/api/alpha/decisions"
    assert request.headers["authorization"] == "Bearer sk-test-FAKE-or"
    assert json.loads(request.content)["questions"]["q"]["type"] == "choice"


# -------------------------------------------------------------------------------- fail closed ----
@pytest.mark.parametrize(
    "answer",
    [
        None,
        "text",
        {"type": "choice", "refusal": "I cannot help with that."},
        {"type": "choice", "error": "boom"},
        {**GOOD, "choice": "green"},  # not an option
        {**GOOD, "probabilities": {"red": 0.9, "green": 0.1}},
        {**GOOD, "type": "noul"},  # wrong kind of answer
        {k: v for k, v in GOOD.items() if k != "probabilities"},
        {**GOOD, "confidence": 3},
    ],
)
def test_a_bad_answer_asks_the_user(answer):
    assert isinstance(live(answering({"q": answer})).decide("s", ONE)["q"], AskUser)


def test_a_missing_answer_asks_the_user_for_that_question_only():
    questions = {"a": COLOURS, "b": COLOURS}
    result = live(answering({"a": GOOD})).decide("s", questions)
    assert isinstance(result["a"], ChoiceAnswer)
    assert result["b"] == AskUser("Jev left this question unanswered.")


@pytest.mark.parametrize(
    "scale",
    [
        {"type": "score", "score": 7, "probabilities": {"0": 0.5, "1": 0.5}, "confidence": 1},
        {"type": "score", "score": 1, "probabilities": {"0": 0.5, "9": 0.5}, "confidence": 1},
        {"type": "noul", "noul": 0.5},
    ],
)
def test_a_scale_answer_outside_its_levels_asks_the_user(scale):
    question = {"q": Scale(instructions="How?", levels=["a", "b"])}
    assert isinstance(live(answering({"q": scale})).decide("s", question)["q"], AskUser)


@pytest.mark.parametrize("noul", [{"type": "noul", "noul": 1.5}, {"type": "noul"}])
def test_a_yes_no_probability_must_be_a_probability(noul):
    assert isinstance(
        live(answering({"q": noul})).decide("s", {"q": YesNo(instructions="Is it?")})["q"], AskUser
    )


@pytest.mark.parametrize(
    "response",
    [
        httpx2.Response(403, json={"error": {"message": "input flagged", "code": 403}}),
        httpx2.Response(408, text="timeout"),
        httpx2.Response(200, json={}),
        httpx2.Response(200, json={"answers": []}),
        httpx2.Response(200, json={"error": {"message": "refused"}}),
        httpx2.Response(200, text="<html>not json</html>"),
        httpx2.Response(500, text="boom"),
        httpx2.Response(503, json={"error": "overloaded"}),
        httpx2.Response(429, json={"error": "slow down"}),
    ],
)
def test_no_usable_response_asks_the_user_for_every_question(response):
    questions = {"a": COLOURS, "b": COLOURS}
    result = live(lambda request: response).decide("s", questions)
    assert set(result) == {"a", "b"} and all(isinstance(a, AskUser) for a in result.values())


@pytest.mark.parametrize("error", [httpx2.ReadTimeout("slow"), httpx2.ConnectError("down")])
def test_a_timeout_or_lost_connection_asks_the_user(error):
    def handler(request):
        raise error

    assert isinstance(live(handler).decide("s", ONE)["q"], AskUser)


@pytest.mark.parametrize(
    ("status", "error"),
    [(400, JevBadRequest), (404, JevBadRequest), (401, JevAuthError), (402, JevAuthError)],
)
def test_our_mistakes_raise_and_keep_the_body_out_of_the_message(status, error):
    client = live(lambda r: httpx2.Response(status, json={"error": "Invalid image dimensions."}))
    with pytest.raises(error) as raised:
        client.decide("s", ONE)
    assert raised.value.status == status
    assert "Invalid image dimensions." in raised.value.body
    assert "Invalid image dimensions." not in str(raised.value)


def test_async_fails_closed_too():
    def handler(request):
        raise httpx2.ReadTimeout("slow")

    assert isinstance(asyncio.run(live(handler).adecide("s", ONE))["q"], AskUser)
    ok = live(answering({"q": GOOD}))
    assert isinstance(asyncio.run(ok.adecide("s", ONE))["q"], ChoiceAnswer)


def test_replay_needs_no_key():
    s = settings(openrouter_api_key=None, model_mode="replay")
    assert DecisionClient(s, ledger=None)


def test_live_without_a_key_is_refused():
    with pytest.raises(ProviderRefused):
        DecisionClient(settings(openrouter_api_key=None, model_mode="live"), ledger=None)


# ------------------------------------------------------------------------------------ ledger ----
def test_a_call_is_a_ledger_row_with_jev_s_cost(tmp_path):
    usage = {"input_tokens": 4785, "output_tokens": 228, "cost": 0.00020097}
    client = live(answering({"q": GOOD}, usage=usage), tmp_path)
    client.decide("s", ONE)
    (call,) = client.ledger.store.calls("run")
    assert (call.model, call.prompt_tokens, call.completion_tokens) == (
        "typesafe/jev-1.14",
        4785,
        228,
    )
    assert call.cost_usd == 0.00020097 and call.error is None


def test_a_call_without_a_reported_cost_is_priced_per_input_token(tmp_path):
    usage = {"input_tokens": 4785, "output_tokens": 228}
    client = live(answering({"q": GOOD}, usage=usage), tmp_path)
    client.decide("s", ONE)
    assert client.ledger.spent == pytest.approx(4785 * 0.042 / 1_000_000)  # output is free


@pytest.mark.parametrize(
    ("response", "error"),
    [
        (httpx2.Response(503, text="x"), "JevServerError"),
        (httpx2.Response(401, text="x"), "JevAuthError"),
    ],
)
def test_a_failed_call_is_a_row_with_no_cost(tmp_path, response, error):
    client = live(lambda r: response, tmp_path)
    try:
        client.decide("s", ONE)
    except JevAuthError:
        pass
    (call,) = client.ledger.store.calls("run")
    assert call.error == error and call.cost_usd == 0


def test_a_timeout_is_a_row_with_the_error_class(tmp_path):
    def handler(request):
        raise httpx2.ReadTimeout("slow")

    client = live(handler, tmp_path)
    client.decide("s", ONE)
    assert [c.error for c in client.ledger.store.calls("run")] == ["JevTimeout"]


@pytest.mark.parametrize(
    "usage",
    [
        {"input_tokens": "n/a", "output_tokens": None, "cost": "free"},
        {"input_tokens": True, "output_tokens": -5, "cost": True},
        {"input_tokens": 1.5, "output_tokens": [1], "cost": -1},
    ],
)
def test_odd_usage_is_dropped_and_the_call_still_gets_its_row(tmp_path, usage):
    client = live(answering({"q": GOOD}, usage=usage), tmp_path)
    assert isinstance(client.decide("s", ONE)["q"], ChoiceAnswer)
    (call,) = client.ledger.store.calls("run")
    assert (call.prompt_tokens, call.completion_tokens, call.error) == (0, 0, None)
    assert call.cost_usd == 0  # no usable tokens, so the price file prices it at 0


def test_a_failure_after_the_call_still_settles_the_ticket(tmp_path, monkeypatch):
    client = live(answering({"q": GOOD}), tmp_path)
    monkeypatch.setattr("app.llm.decision._answers", lambda *a: 1 / 0)
    with pytest.raises(ZeroDivisionError):
        client.decide("s", ONE)
    assert len(client.ledger.store.calls("run")) == 1
    assert client.ledger.start("typesafe/jev-1.14")  # nothing is left reserved


@pytest.mark.parametrize("status", [301, 302, 304])
def test_a_non_2xx_non_error_status_raises_and_costs_nothing(tmp_path, status):
    body = {"answers": {"q": GOOD}, "usage": {"input_tokens": 5, "cost": 0.5}}
    client = live(lambda r: httpx2.Response(status, json=body), tmp_path)
    with pytest.raises(JevError, match=str(status)):
        client.decide("s", ONE)
    (call,) = client.ledger.store.calls("run")
    assert call.error == "JevError" and call.cost_usd == 0


def test_a_spent_budget_stops_the_call_before_it_is_made(tmp_path):
    calls = []
    client = live(lambda r: calls.append(r) or httpx2.Response(200, json={}), tmp_path)
    client.ledger.budget_usd = 0.0001
    client.ledger.store.add("run", Call("m", 0, 0, 1, 0))
    with pytest.raises(BudgetExceeded):
        client.decide("s", ONE)
    assert calls == []


def test_a_cancelled_async_call_settles_its_ticket(tmp_path):
    async def handler(request):
        await asyncio.sleep(10)

    async def run():
        client = live(handler, tmp_path)
        task = asyncio.create_task(client.adecide("s", ONE))
        await asyncio.sleep(0.05)
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task
        return client

    client = asyncio.run(run())
    assert [c.error for c in client.ledger.store.calls("run")] == ["CancelledError"]


# --------------------------------------------------------------------------- record and replay ----
def test_record_then_replay_round_trip(tmp_path):
    usage = {"input_tokens": 3, "output_tokens": 2, "cost": 0.0001}
    inner = httpx2.MockTransport(answering({"q": GOOD}, usage=usage))
    s = settings(model_mode="record", recordings_dir=tmp_path / "rec")
    recorded = DecisionClient(s, ledger=None, transport=inner).decide("state", ONE)
    (file,) = (tmp_path / "rec").rglob("*.json")
    assert file.parent.name == "typesafe__jev-1.14"
    text = file.read_text()
    assert "sk-test-FAKE" not in text and "authorization" not in text.lower()
    replaying = settings(
        model_mode="replay", recordings_dir=tmp_path / "rec", openrouter_api_key=None
    )
    assert DecisionClient(replaying, ledger=None).decide("state", ONE) == recorded
    assert asyncio.run(DecisionClient(replaying, ledger=None).adecide("state", ONE)) == recorded


def test_a_new_question_or_image_is_a_replay_miss(tmp_path):
    inner = httpx2.MockTransport(answering({"q": GOOD}))
    s = settings(model_mode="record", recordings_dir=tmp_path)
    DecisionClient(s, ledger=None, transport=inner).decide("state", ONE)
    replay = DecisionClient(settings(model_mode="replay", recordings_dir=tmp_path), ledger=None)
    with pytest.raises(ReplayMiss):
        replay.decide("another state", ONE)


def test_record_missing_replays_what_is_recorded_sends_the_rest_and_saves_only_2xx(tmp_path):
    sent = []

    def handler(request):
        sent.append(1)
        return answering({"q": GOOD})(request)

    s = settings(model_mode="record_missing", recordings_dir=tmp_path)
    mock = httpx2.MockTransport(handler)
    first = DecisionClient(s, ledger=None, transport=mock).decide("state", ONE)
    again = DecisionClient(s, ledger=None, transport=mock).decide("state", ONE)
    assert first == again and len(sent) == 1  # the second one replayed
    assert len(list(tmp_path.rglob("*.json"))) == 1
    bad = httpx2.MockTransport(lambda r: httpx2.Response(429, json={"error": "slow down"}))
    DecisionClient(s, ledger=None, transport=bad).decide("other state", ONE)
    assert len(list(tmp_path.rglob("*.json"))) == 1  # the error answer was not saved


def test_a_replay_miss_settles_its_ticket(tmp_path):
    led = ledger(tmp_path)
    client = DecisionClient(settings(model_mode="replay", recordings_dir=tmp_path), ledger=led)
    with pytest.raises(ReplayMiss):
        client.decide("state", ONE)
    assert [c.error for c in led.store.calls("run")] == ["ReplayMiss"]


def test_a_recorded_error_replays_as_the_same_error(tmp_path):
    inner = httpx2.MockTransport(
        lambda r: httpx2.Response(400, json={"error": "Invalid image dimensions."})
    )
    s = settings(model_mode="record", recordings_dir=tmp_path)
    with pytest.raises(JevBadRequest):
        DecisionClient(s, ledger=None, transport=inner).decide("state", ONE)
    with pytest.raises(JevBadRequest):
        DecisionClient(settings(model_mode="replay", recordings_dir=tmp_path), ledger=None).decide(
            "state", ONE
        )


@pytest.mark.parametrize("sketch", ["digital-sketch", "paper-sketch"])
def test_the_recorded_letter_answers_replay(sketch, tmp_path):
    recorded = recorded_sketch(sketch)
    state, questions = letters_request(sketch)
    led = ledger(tmp_path)
    result = DecisionClient(settings(), ledger=led).decide(state, questions)
    assert len(result) == len(recorded["cutouts"])
    for name, answer in result.items():
        said = recorded["response"]["answers"][name]
        assert (answer.choice, answer.confidence) == (said["choice"], said["confidence"])
    (call,) = led.store.calls("run")
    assert call.cost_usd == recorded["response"]["usage"]["cost"]
    assert call.prompt_tokens == recorded["response"]["usage"]["input_tokens"]


def test_the_default_recordings_folder_holds_no_ids_or_keys():
    for path in Cassette(settings().recordings_dir).folder.glob("typesafe__jev-1.14/*.json"):
        record = json.loads(path.read_text())
        assert "id" not in record["http"]["response"]
        assert "authorization" not in path.read_text().lower()
