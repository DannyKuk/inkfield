"""Record and replay model calls at the HTTP level: one key-hashed JSON file per call."""

import base64
import hashlib
import io
import json
import re
import time
from collections.abc import Callable, Iterable
from functools import cache, lru_cache
from pathlib import Path
from types import ModuleType
from typing import Any

import httpx
from PIL import Image

# Account-linked ids that the repo must not carry (the generation id, reasoning blobs).
DROP_KEYS = {"id", "user", "request_id", "generation_id", "response_id", "session_id"}
Opener = Callable[[], Any]
_sent = 0  # requests the recording transports passed on since the process started


def requests_sent() -> int:
    """How many requests left the machine through a recording transport, whatever the answer."""
    return _sent


def _sending() -> None:
    global _sent
    _sent += 1


class ReplayMiss(LookupError):
    """Replay mode has no recording for this request."""

    def __init__(self, key: str, model: str, folder: Path) -> None:
        self.key, self.model = key, model
        super().__init__(
            f"no recorded answer for key {key} (model {model}) in {folder}; "
            "record it once with MODEL_MODE=record"
        )


class RecordingError(RuntimeError):
    """The answer cannot be saved faithfully (e.g. a streamed call); nothing was written."""


class RecordingLeak(RuntimeError):
    """A secret would have been written into a recording; nothing was written."""


def scrub_ids(obj: Any, tool_ids: dict[str, str]) -> Any:
    """Drops account-linked ids; renames tool call ids to call_1, call_2, ... in order of use."""
    if isinstance(obj, list):
        return [scrub_ids(v, tool_ids) for v in obj]
    if not isinstance(obj, dict):
        return obj
    out = {}
    for k, v in obj.items():
        tool_call = k in ("tool_call_id", "tool_use_id") or (
            k == "id" and obj.get("type") in ("function", "tool_use")
        )
        if tool_call and isinstance(v, str):
            out[k] = tool_ids.setdefault(v, f"call_{len(tool_ids) + 1}")
        elif k in DROP_KEYS or (k == "data" and obj.get("type") == "reasoning.encrypted"):
            continue
        else:
            out[k] = scrub_ids(v, tool_ids)
    return out


PNG_URL = "data:image/png;base64,"


def pixel_digest(png: bytes) -> str:
    """Hash of a PNG's decoded pixels (mode, size, data), whatever compressed it."""
    with Image.open(io.BytesIO(png)) as image:
        image.load()
        head = f"{image.mode}|{image.width}x{image.height}|{image.getpalette()}|"
        if (alpha := image.info.get("transparency")) is not None:  # tRNS changes how it looks
            head += f"t={alpha!r}|"
        return hashlib.sha256(head.encode() + image.tobytes()).hexdigest()


@lru_cache(maxsize=512)
def _pixels_of(url: str) -> str:
    try:
        return "png-pixels:" + pixel_digest(base64.b64decode(url[len(PNG_URL) :], validate=True))
    except Exception:  # not a decodable PNG: the text itself keys it
        return url


def pixelate(obj: Any) -> Any:
    """Swaps each PNG data URL in a body for a hash of its pixels."""
    if isinstance(obj, list):
        return [pixelate(v) for v in obj]
    if isinstance(obj, dict):
        return {k: pixelate(v) for k, v in obj.items()}
    if isinstance(obj, str) and obj.startswith(PNG_URL):
        return _pixels_of(obj)
    return obj


def request_key(body: Any) -> str:
    """Replay key of a request body. The whole body counts, so filled-in values do too."""
    canonical = json.dumps(pixelate(scrub_ids(body, {})), sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(canonical.encode()).hexdigest()[:16]


def _slug(model: str) -> str:
    return re.sub(r"[^A-Za-z0-9._-]+", "__", model).strip("_") or "unknown"


class Cassette:
    """A folder of recordings: look one up by key, save one. Safe to use from several clients."""

    def __init__(self, folder: Path, secrets: Iterable[str] = ()) -> None:
        self.folder = folder
        self.secrets = [s for s in secrets if s]
        self._index: dict[str, dict[str, Any]] | None = None

    def _load(self) -> dict[str, dict[str, Any]]:
        if self._index is None:
            self._index = {}
            for path in sorted(self.folder.rglob("*.json")):
                record = json.loads(path.read_text())
                if isinstance(record, dict) and "key" in record:
                    self._index[record["key"]] = record
        return self._index

    def get(self, key: str) -> dict[str, Any] | None:
        return self._load().get(key)

    def put(self, record: dict[str, Any]) -> Path:
        """Writes `record` (needs `key` and `model`); refuses if it contains a secret."""
        text = json.dumps(record, indent=2) + "\n"
        if any(secret in text for secret in self.secrets):
            raise RecordingLeak("a secret value is in the recording; not saved")
        path = self.folder / _slug(record["model"]) / f"{record['key']}.json"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)
        self._load()[record["key"]] = record
        return path

    def replay(self, body: Any) -> dict[str, Any]:
        """The recorded `http` part for a request body, or `ReplayMiss`."""
        key = request_key(body)
        record = self.get(key)
        if record is None:
            model = str(body.get("model", "unknown")) if isinstance(body, dict) else "unknown"
            raise ReplayMiss(key, model, self.folder)
        return record["http"]

    def record(
        self, path: str, body: Any, status: int, response: Any, seconds: float, scrub: bool = True
    ) -> Path:
        usage = response.get("usage") if isinstance(response, dict) else None
        model = str(body.get("model", "unknown")) if isinstance(body, dict) else "unknown"
        http = {"status": status, "request": {"path": path, "body": body}, "response": response}
        if scrub:
            http = scrub_ids(http, {})
        return self.put(
            {
                "label": f"{_slug(model)}-{request_key(body)}",
                "model": model,
                "key": request_key(body),
                "seconds": round(seconds, 1),
                "usage": usage or {},
                "http": http,
            }
        )


def _json_body(raw: bytes, status: int) -> Any:
    try:
        return json.loads(raw)
    except ValueError:
        if status < 400:
            raise RecordingError(
                "a 2xx answer is not JSON (a streamed call?); not recorded"
            ) from None
        return {"text": raw.decode(errors="replace")[:2000]}  # an error page: kept short


@cache
def _classes(lib: ModuleType) -> tuple[type, type, type, type, type, type]:
    """Transport classes for one httpx flavour (`httpx`, or `httpx2` for the decision client)."""

    def answer(cassette: Cassette, request: Any) -> Any:
        recorded = cassette.replay(json.loads(request.content))
        return lib.Response(recorded["status"], json=recorded["response"], request=request)

    def save(cassette: Cassette, request: Any, response: Any, seconds: float) -> None:
        cassette.record(
            request.url.path,
            json.loads(request.content),
            response.status_code,
            _json_body(response.content, response.status_code),
            seconds,
        )

    class Replay(lib.BaseTransport):
        def __init__(self, cassette: Cassette) -> None:
            self.cassette = cassette

        def handle_request(self, request):
            return answer(self.cassette, request)

    class AsyncReplay(lib.AsyncBaseTransport):
        def __init__(self, cassette: Cassette) -> None:
            self.cassette = cassette

        async def handle_async_request(self, request):
            return answer(self.cassette, request)

    class Record(lib.BaseTransport):
        def __init__(self, cassette: Cassette, inner: Any = None) -> None:
            self.cassette, self.inner = cassette, inner or lib.HTTPTransport()

        def handle_request(self, request):
            started = time.monotonic()
            _sending()
            response = self.inner.handle_request(request)
            response.read()
            save(self.cassette, request, response, time.monotonic() - started)
            return response

    class AsyncRecord(lib.AsyncBaseTransport):
        def __init__(self, cassette: Cassette, inner: Any = None) -> None:
            self.cassette, self.inner = cassette, inner or lib.AsyncHTTPTransport()

        async def handle_async_request(self, request):
            started = time.monotonic()
            _sending()
            response = await self.inner.handle_async_request(request)
            await response.aread()
            save(self.cassette, request, response, time.monotonic() - started)
            return response

    def fresh(record: Any) -> bool:
        return record is not None and 200 <= record["http"]["status"] < 300

    class Missing(lib.BaseTransport):
        """Replays a recorded 2xx answer; sends the rest and saves their 2xx answers."""

        def __init__(self, cassette: Cassette, inner: Any = None) -> None:
            self.cassette, self.inner = cassette, inner or lib.HTTPTransport()

        def handle_request(self, request):
            if fresh(self.cassette.get(request_key(json.loads(request.content)))):
                return answer(self.cassette, request)
            started = time.monotonic()
            _sending()
            response = self.inner.handle_request(request)
            response.read()
            if 200 <= response.status_code < 300:
                save(self.cassette, request, response, time.monotonic() - started)
            return response

    class AsyncMissing(lib.AsyncBaseTransport):
        def __init__(self, cassette: Cassette, inner: Any = None) -> None:
            self.cassette, self.inner = cassette, inner or lib.AsyncHTTPTransport()

        async def handle_async_request(self, request):
            if fresh(self.cassette.get(request_key(json.loads(request.content)))):
                return answer(self.cassette, request)
            started = time.monotonic()
            _sending()
            response = await self.inner.handle_async_request(request)
            await response.aread()
            if 200 <= response.status_code < 300:
                save(self.cassette, request, response, time.monotonic() - started)
            return response

    return Replay, AsyncReplay, Record, AsyncRecord, Missing, AsyncMissing


def replay_transport(cassette: Cassette, lib: ModuleType = httpx) -> Any:
    return _classes(lib)[0](cassette)


def async_replay_transport(cassette: Cassette, lib: ModuleType = httpx) -> Any:
    return _classes(lib)[1](cassette)


def record_transport(cassette: Cassette, inner: Any = None, lib: ModuleType = httpx) -> Any:
    return _classes(lib)[2](cassette, inner)


def async_record_transport(cassette: Cassette, inner: Any = None, lib: ModuleType = httpx) -> Any:
    return _classes(lib)[3](cassette, inner)


def record_missing_transport(cassette: Cassette, inner: Any = None, lib: ModuleType = httpx) -> Any:
    return _classes(lib)[4](cassette, inner)


def async_record_missing_transport(
    cassette: Cassette, inner: Any = None, lib: ModuleType = httpx
) -> Any:
    return _classes(lib)[5](cassette, inner)


def recording_runner(cassette: Cassette, mode: str, inner: Callable[[list[str], str], str]):
    """Wraps a `claude -p` runner the same way; only the envelope's session ids are dropped."""

    def run(argv: list[str], stdin: str) -> str:
        body = {"model": "claude-cli", "argv": argv, "stdin": stdin}
        if mode == "replay" or (mode == "record_missing" and cassette.get(request_key(body))):
            return json.dumps(cassette.replay(body)["response"]["output"])
        started = time.monotonic()
        stdout = inner(argv, stdin)
        try:
            output = json.loads(stdout)
        except ValueError:
            raise RecordingError("claude -p output is not JSON; not recorded") from None
        if isinstance(
            output, dict
        ):  # the answer itself (`result`, `structured_output`) stays as is
            output = {k: v for k, v in output.items() if k not in ("session_id", "uuid")}
        elapsed = time.monotonic() - started
        cassette.record("claude -p", body, 0, {"output": output}, elapsed, scrub=False)
        return stdout

    return run
