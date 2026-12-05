"""Decision client (Jev): typed questions in, typed answers out; anything unclear asks the user."""

import base64
import io
import math
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Annotated, Any

import httpx2
from langsmith import traceable
from PIL import Image
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from app.llm.cost import RunLedger, Ticket
from app.llm.factory import ProviderRefused
from app.llm.recording import (
    DROP_KEYS,
    Cassette,
    async_record_missing_transport,
    async_record_transport,
    async_replay_transport,
    record_missing_transport,
    record_transport,
    replay_transport,
)
from app.llm.tracing import note_call
from app.settings import Settings, get_settings

URL = "https://openrouter.ai/api/alpha/decisions"
IMAGE_SIZE = 512  # Jev rejects images of 256 px or less


class JevError(RuntimeError):
    """A failed Jev call. The response body is in `body`, never in the message."""

    def __init__(self, message: str, status: int | None = None, body: str = "") -> None:
        super().__init__(message)
        self.status, self.body = status, body


class JevBadRequest(JevError):
    """Jev rejected the request (wrong shape, unknown model, bad image): a bug on our side."""


class JevAuthError(JevError):
    """Wrong key, or no credit: not something a retry or the user can fix."""


class JevRefused(JevError):
    """Jev (or OpenRouter's moderation) refused the input."""


class JevRateLimit(JevError):
    """Too many requests."""


class JevTimeout(JevError):
    """No answer in time, or no connection."""


class JevServerError(JevError):
    """Jev failed, or its answer could not be read."""


# Refusals and service trouble: the question goes to the user. The rest are bugs or settings.
UNAVAILABLE = (JevRefused, JevRateLimit, JevTimeout, JevServerError)


class ImageError(ValueError):
    """The bytes are not an image we can send."""


def pad_image(raw: bytes) -> bytes:
    """A 512x512 PNG: the picture fitted inside, padded with its corner colour; metadata dropped."""
    try:
        image = Image.open(io.BytesIO(raw))
        image.load()
    except (OSError, ValueError, Image.DecompressionBombError) as error:
        raise ImageError("not a readable image") from error
    if image.mode in ("RGBA", "LA", "P") or "transparency" in image.info:  # white, not black
        image = image.convert("RGBA")
        flat = Image.new("RGB", image.size, "white")
        flat.paste(image, mask=image.getchannel("A"))
        image = flat
    image = image.convert("RGB")
    image.thumbnail((IMAGE_SIZE, IMAGE_SIZE))
    square = Image.new("RGB", (IMAGE_SIZE, IMAGE_SIZE), image.getpixel((0, 0)))
    square.paste(image, ((IMAGE_SIZE - image.width) // 2, (IMAGE_SIZE - image.height) // 2))
    out = io.BytesIO()
    square.save(out, "PNG")
    return out.getvalue()


@dataclass(frozen=True)
class Picture:
    """An image for the state; whatever bytes it is made from, it holds a fresh 512x512 PNG."""

    png: bytes

    def __post_init__(self) -> None:
        object.__setattr__(self, "png", pad_image(self.png))  # again for a padded PNG: same bytes

    @classmethod
    def from_bytes(cls, raw: bytes) -> Picture:
        return cls(raw)

    def part(self) -> dict[str, Any]:
        if Image.open(io.BytesIO(self.png)).size != (IMAGE_SIZE, IMAGE_SIZE):
            raise ImageError(f"images must be {IMAGE_SIZE}x{IMAGE_SIZE}")
        url = "data:image/png;base64," + base64.b64encode(self.png).decode()
        return {"type": "image_url", "image_url": {"url": url}}


# ----------------------------------------------------------------------------- questions ----
class _Question(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    instructions: str = Field(min_length=1)

    def wire(self) -> dict[str, Any]:
        raise NotImplementedError


class YesNo(_Question):
    """Is it so? Answered with the probability of yes."""

    yes: str | None = None  # what counts as yes, when the question leaves room
    no: str | None = None

    def wire(self) -> dict[str, Any]:
        wire: dict[str, Any] = {"type": "noul", "instructions": self.instructions}
        if self.yes is not None or self.no is not None:
            wire["criteria"] = {"true": self.yes, "false": self.no}
        return wire


class Choice(_Question):
    """Pick one option; `options` maps each label to what it means."""

    options: dict[str, str] = Field(min_length=2)

    def wire(self) -> dict[str, Any]:
        return {"type": "choice", "instructions": self.instructions, "criteria": self.options}


class Scale(_Question):
    """Place it on an ordered scale; `levels` describes level 0, 1, 2 ... in order."""

    levels: list[str] = Field(min_length=2)

    def wire(self) -> dict[str, Any]:
        return {"type": "score", "instructions": self.instructions, "criteria": self.levels}


Question = YesNo | Choice | Scale


# ------------------------------------------------------------------------------- answers ----
Probability = Annotated[float, Field(ge=0, le=1)]


class _Answer(BaseModel):
    model_config = ConfigDict(frozen=True)


class YesNoAnswer(_Answer):
    probability: Probability  # that the answer is yes


class ChoiceAnswer(_Answer):
    choice: str
    probabilities: dict[str, Probability]
    confidence: Probability


class ScaleAnswer(_Answer):
    score: float  # expected level, may fall between two levels
    probabilities: dict[int, Probability]
    confidence: Probability


@dataclass(frozen=True)
class AskUser:
    """No usable answer: the app asks the user instead of guessing."""

    reason: str


Answer = YesNoAnswer | ChoiceAnswer | ScaleAnswer | AskUser


def _parse(question: Question, raw: Any) -> Answer:
    """One answer of the right type for this question, or `AskUser` (also for a refusal)."""
    if not isinstance(raw, dict) or "refusal" in raw or "error" in raw:
        return AskUser("Jev refused or failed to answer this question.")
    try:
        match question:
            case YesNo():
                if raw.get("type") != "noul":
                    raise ValueError
                return YesNoAnswer(probability=raw["noul"])
            case Choice():
                answer = ChoiceAnswer.model_validate(raw)
                known = set(question.options)
                if raw.get("type") != "choice" or {answer.choice, *answer.probabilities} - known:
                    raise ValueError
                return answer
            case Scale():
                answer = ScaleAnswer.model_validate(raw)
                top = len(question.levels) - 1
                levels = [answer.score, *answer.probabilities]
                if raw.get("type") != "score" or not all(0 <= x <= top for x in levels):
                    raise ValueError
                return answer
    except ValueError, KeyError, TypeError, ValidationError:
        return AskUser("Jev's answer to this question could not be used.")
    raise TypeError(f"unknown question {question!r}")


# ------------------------------------------------------------------------------- request ----
State = str | Sequence[str | Picture]


def build_request(model: str, state: State, questions: Mapping[str, Question]) -> dict[str, Any]:
    """The request body. Raises before any call: no questions, an empty id, a wrong image."""
    if not questions:
        raise ValueError("ask at least one question")
    for name, question in questions.items():
        if not name or not isinstance(question, YesNo | Choice | Scale):
            raise ValueError(f"question {name!r} is not a YesNo, Choice or Scale")
        labels = question.options if isinstance(question, Choice) else {}
        if {name, *labels} & DROP_KEYS:  # recordings drop keys with these names
            raise ValueError(f"question {name!r}: ids and option labels cannot be {DROP_KEYS}")
    parts = [state] if isinstance(state, str) else list(state)
    if not parts:
        raise ValueError("the state is empty")
    if not all(isinstance(p, str | Picture) for p in parts):
        raise ValueError("the state holds only text and Picture parts")
    return {
        "model": model,
        "state": [p.part() if isinstance(p, Picture) else p for p in parts],
        "questions": {name: question.wire() for name, question in questions.items()},
    }


def _error_for(response: httpx2.Response) -> JevError:
    status, body = response.status_code, response.text[:500]
    text = f"Jev answered HTTP {status}"
    if status in (401, 402):
        return JevAuthError(text, status, body)
    if status == 403:  # OpenRouter: the input was flagged by moderation, a refusal
        return JevRefused(text, status, body)
    if status == 408:
        return JevTimeout(text, status, body)
    if status == 429:
        return JevRateLimit(text, status, body)
    if status >= 500:
        return JevServerError(text, status, body)
    if status < 400:  # a redirect or other non-2xx: not followed, a setting is wrong
        return JevError(f"Jev answered an unexpected HTTP {status}", status, body)
    return JevBadRequest(text, status, body)


def _count(value: Any) -> int:
    ok = isinstance(value, int) and not isinstance(value, bool) and value >= 0
    return value if ok else 0


def _usage(body: Any) -> tuple[int, int, float | None]:
    """Tokens and cost from `usage`; a value that is not a plain non-negative number is dropped."""
    usage = body.get("usage") if isinstance(body, dict) else None
    usage = usage if isinstance(usage, dict) else {}
    cost = usage.get("cost")
    numeric = isinstance(cost, int | float) and not isinstance(cost, bool)
    return (
        _count(usage.get("input_tokens")),
        _count(usage.get("output_tokens")),
        float(cost) if numeric and math.isfinite(cost) and cost >= 0 else None,
    )


def _answers(questions: Mapping[str, Question], body: Any) -> dict[str, Answer]:
    answers = body.get("answers") if isinstance(body, dict) else None
    if not isinstance(answers, dict):
        return {name: AskUser("Jev gave no answers.") for name in questions}
    missing = AskUser("Jev left this question unanswered.")
    return {
        name: _parse(q, answers[name]) if name in answers else missing
        for name, q in questions.items()
    }


def _all_ask(questions: Mapping[str, Question], error: JevError) -> dict[str, Answer]:
    reason = AskUser(f"Jev could not be reached ({type(error).__name__}).")
    return {name: reason for name in questions}


_TRACED = {"ls_provider": "openrouter"}


def _traced_inputs(inputs: dict[str, Any]) -> dict[str, Any]:
    """What a trace shows of a call: the state (pictures are scrubbed later) and the questions."""
    questions = inputs.get("questions") or {}
    return {
        "state": inputs.get("state"),
        "questions": {n: q.wire() if hasattr(q, "wire") else repr(q) for n, q in questions.items()},
    }


class DecisionClient:
    """Typed questions to Jev; no usable answer gives `AskUser`, our own mistakes raise."""

    def __init__(
        self,
        settings: Settings | None = None,
        *,
        ledger: RunLedger | None,
        timeout: float = 60,
        transport: Any = None,
        async_transport: Any = None,
    ) -> None:
        self.settings = s = settings or get_settings()
        self.ledger, self.model, self._timeout = ledger, s.decision_model, timeout
        self._transport, self._async_transport = _transports(s, transport, async_transport)
        key = s.openrouter_api_key
        if key is None and s.model_mode != "replay":
            raise ProviderRefused("OPENROUTER_API_KEY is not set")
        self._key = "replay" if key is None else key.get_secret_value()

    def _headers(self) -> dict[str, str]:
        return {"Authorization": f"Bearer {self._key}"}

    @traceable(run_type="llm", name="Jev decide", process_inputs=_traced_inputs, metadata=_TRACED)
    def decide(self, state: State, questions: Mapping[str, Question]) -> dict[str, Answer]:
        body = build_request(self.model, state, questions)
        ticket = self.ledger.start(self.model) if self.ledger else None
        try:
            with httpx2.Client(transport=self._transport, timeout=self._timeout) as client:
                response = client.post(URL, json=body, headers=self._headers())
        except httpx2.TimeoutException as error:
            return self._failed(ticket, questions, JevTimeout("Jev timed out."), error)
        except httpx2.TransportError as error:
            return self._failed(ticket, questions, JevTimeout("Jev is not reachable."), error)
        except BaseException as error:  # a replay miss, a cancel: settle the ticket and go on
            _settle_failed(ticket, error)
            raise
        return self._settled(ticket, questions, response)

    @traceable(run_type="llm", name="Jev decide", process_inputs=_traced_inputs, metadata=_TRACED)
    async def adecide(self, state: State, questions: Mapping[str, Question]) -> dict[str, Answer]:
        body = build_request(self.model, state, questions)
        ticket = self.ledger.start(self.model) if self.ledger else None
        try:
            async with httpx2.AsyncClient(
                transport=self._async_transport, timeout=self._timeout
            ) as client:
                response = await client.post(URL, json=body, headers=self._headers())
        except httpx2.TimeoutException as error:
            return self._failed(ticket, questions, JevTimeout("Jev timed out."), error)
        except httpx2.TransportError as error:
            return self._failed(ticket, questions, JevTimeout("Jev is not reachable."), error)
        except BaseException as error:
            _settle_failed(ticket, error)
            raise
        return self._settled(ticket, questions, response)

    def _failed(self, ticket: Ticket | None, questions, error: JevError, cause: BaseException):
        error.__cause__ = cause
        _settle_failed(ticket, error)
        return _all_ask(questions, error)

    def _settled(self, ticket: Ticket | None, questions, response: httpx2.Response):
        """Turns the response into answers and saves the call: billed if Jev reported a cost."""
        if not response.is_success:
            error = _error_for(response)
            _settle_failed(ticket, error)
            if isinstance(error, UNAVAILABLE):
                return _all_ask(questions, error)
            raise error
        try:
            body = response.json()
        except ValueError:
            error = JevServerError("Jev's answer is not JSON.", response.status_code)
            _settle_failed(ticket, error)
            return _all_ask(questions, error)
        try:
            if ticket is not None:
                note_call(ticket.finish(*_usage(body)))
            return _answers(questions, body)
        except BaseException as error:  # whatever happens, the ticket gets its row
            _settle_failed(ticket, error)
            raise


def _settle_failed(ticket: Ticket | None, error: BaseException) -> None:
    if ticket is not None and not ticket.settled:
        note_call(ticket.fail(error))


def _transports(s: Settings, transport: Any, async_transport: Any) -> tuple[Any, Any]:
    """Transports for the mode; live with none given is `None`: a connection per call."""
    if s.model_mode == "live":
        return transport, async_transport
    keys = (s.openrouter_api_key, s.anthropic_api_key)
    cassette = Cassette(s.recordings_dir, [k.get_secret_value() for k in keys if k])
    if s.model_mode == "replay":
        return replay_transport(cassette, httpx2), async_replay_transport(cassette, httpx2)
    if s.model_mode == "record_missing":
        return (
            record_missing_transport(cassette, transport, httpx2),
            async_record_missing_transport(cassette, async_transport, httpx2),
        )
    return (
        record_transport(cassette, transport, httpx2),
        async_record_transport(cassette, async_transport, httpx2),
    )


__all__ = [
    "AskUser",
    "Choice",
    "ChoiceAnswer",
    "DecisionClient",
    "ImageError",
    "JevAuthError",
    "JevBadRequest",
    "JevError",
    "JevRateLimit",
    "JevRefused",
    "JevServerError",
    "JevTimeout",
    "Picture",
    "Scale",
    "ScaleAnswer",
    "YesNo",
    "YesNoAnswer",
    "pad_image",
]
