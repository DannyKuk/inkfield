"""LangSmith tracing, opt-in: a client that scrubs what leaves, and the config a run traces with."""

import re
from collections.abc import Callable, Iterator, Mapping
from contextlib import contextmanager
from pathlib import Path
from typing import Any
from uuid import UUID

from langchain_core.outputs import LLMResult
from langchain_core.tracers.langchain import LangChainTracer
from langsmith import Client
from langsmith.run_helpers import get_current_run_tree, tracing_context

from app.llm.cost import Call, Price, load_prices, requested_model, settled_cost, usage_of
from app.settings import Settings

SECRET_KEYS = frozenset(
    {"authorization", "api_key", "apikey", "x-api-key", "openai_api_key", "anthropic_api_key"}
    | {"openrouter_api_key", "langsmith_api_key", "password", "secret", "access_token", "bearer"}
)
IMAGE_URL = re.compile(r"data:[\w/+.-]*;base64,[A-Za-z0-9+/=]*")
BASE64 = re.compile(r"[A-Za-z0-9+/=\s]+")
MIN_SECRET = 8  # a shorter value would hit ordinary words


def tracing_on(settings: Settings) -> bool:
    """Tracing needs both the switch and a key; either one missing leaves it off."""
    return settings.langsmith_tracing and settings.langsmith_api_key is not None


class Scrubber:
    """What may not leave the machine: images, bytes, keys and the user's home folder path."""

    def __init__(self, secrets: list[str]) -> None:
        self.secrets = [s for s in secrets if len(s) >= MIN_SECRET]
        self.home = str(Path.home())

    def __call__(self, data: dict[str, Any]) -> dict[str, Any]:
        return self.clean(data)  # type: ignore[return-value]

    def clean(self, value: Any) -> Any:
        if isinstance(value, Mapping):
            return {
                k: "[key]" if str(k).lower() in SECRET_KEYS else self.clean(v)
                for k, v in value.items()
            }
        if isinstance(value, list | tuple | set | frozenset):
            return [self.clean(v) for v in value]
        if isinstance(value, bytes | bytearray):
            return f"[{len(value)} bytes omitted]"
        if type(value).__name__ == "Picture":  # the decision client's image
            return "[picture omitted]"
        if isinstance(value, str):
            return self.text(value)
        return value

    def text(self, text: str) -> str:
        if len(text) > 1000 and BASE64.fullmatch(text):
            return f"[image omitted, {len(text)} characters]"
        text = IMAGE_URL.sub("[image omitted]", text)
        for secret in self.secrets:
            text = text.replace(secret, "[key]")
        return text.replace(self.home, "~")


def scrubber_for(settings: Settings) -> Scrubber:
    keys = (settings.openrouter_api_key, settings.anthropic_api_key, settings.langsmith_api_key)
    return Scrubber([k.get_secret_value() for k in keys if k])


class ScrubbingClient(Client):
    """A client that also scrubs run errors, which the SDK leaves alone without an anonymizer."""

    def __init__(self, *args: Any, scrub_error: Callable[[str], str], **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        self._scrub_error = scrub_error

    def _hide_run_error(self, error: Any) -> Any:
        return None if error is None else self._scrub_error(str(error))


_CLIENTS: dict[tuple[str, str], Client] = {}


def trace_client(settings: Settings) -> Client:
    """The one client for these settings: it scrubs inputs, outputs, metadata and errors."""
    assert settings.langsmith_api_key is not None
    key = settings.langsmith_api_key.get_secret_value()
    kept = (key, settings.langsmith_endpoint)
    if kept not in _CLIENTS:
        scrub = scrubber_for(settings)
        _CLIENTS[kept] = ScrubbingClient(
            api_url=settings.langsmith_endpoint,
            api_key=key,
            scrub_error=scrub.text,
            hide_inputs=scrub,
            hide_outputs=scrub,
            hide_metadata=scrub,
        )
    return _CLIENTS[kept]


class LedgerTracer(LangChainTracer):
    """Puts the ledger's cost and tokens on each model call it traces."""

    def __init__(
        self,
        prices: Mapping[str, Price] | None = None,
        scrub: Scrubber | None = None,
        **kwargs: Any,
    ) -> None:
        super().__init__(**kwargs)
        self.prices = load_prices() if prices is None else prices
        self.scrub = scrub or Scrubber([])
        self._costs: dict[UUID, float] = {}

    def copy_with_metadata_defaults(self, **kwargs: Any) -> LedgerTracer:
        copy = super().copy_with_metadata_defaults(**kwargs)
        copy.prices, copy.scrub = self.prices, self.scrub  # type: ignore[attr-defined]
        return copy  # type: ignore[return-value]

    def on_llm_end(self, response: LLMResult, *, run_id: UUID, **kwargs: Any) -> Any:
        run = self.run_map.get(str(run_id))
        if run is not None:  # the same numbers the ledger saves for this call
            used = usage_of(response)
            asked = requested_model(run.extra.get("invocation_params"))
            self._costs[run_id] = settled_cost(
                self.prices,
                asked,
                used["prompt_tokens"],
                used["completion_tokens"],
                used["cost_usd"],
                used["model"],
                used["cached_tokens"],
                used["cache_write_tokens"],
            )
        return super().on_llm_end(response, run_id=run_id, **kwargs)

    def _update_run_single(self, run: Any) -> None:
        if run.error:  # an interrupt is recorded with the question it asked, images and all
            run.error = self.scrub.text(run.error)
        cost = self._costs.pop(run.id, None)
        if cost is not None:
            meta = run.extra.setdefault("metadata", {})
            meta["cost_usd"] = cost
            if isinstance(meta.get("usage_metadata"), dict):
                meta["usage_metadata"] = {**meta["usage_metadata"], "total_cost": cost}
        super()._update_run_single(run)


@contextmanager
def run_tracing(settings: Settings, run_id: str) -> Iterator[dict[str, Any]]:
    """The graph config that traces this run; off, it also forbids tracing from the environment."""
    if not tracing_on(settings):
        with tracing_context(enabled=False):
            yield {}
        return
    metadata = {"run_id": run_id, "thread_id": run_id, "model_mode": settings.model_mode}
    tracer = LedgerTracer(
        load_prices(),
        scrubber_for(settings),
        client=trace_client(settings),
        project_name=settings.langsmith_project,
        tags=[run_id],
        metadata=metadata,
    )
    yield {
        "callbacks": [tracer],
        "run_name": "Inkfield run",
        "tags": [run_id],
        "metadata": metadata,
    }


def note_call(call: Call) -> None:
    """On a traced call, writes the ledger's tokens and cost; does nothing outside a trace."""
    run = get_current_run_tree()
    if run is None:
        return
    run.set(
        metadata={"cost_usd": call.cost_usd, "ls_model_name": call.model},
        usage_metadata={
            "input_tokens": call.prompt_tokens,
            "output_tokens": call.completion_tokens,
            "total_tokens": call.prompt_tokens + call.completion_tokens,
            "total_cost": call.cost_usd,
        },
    )
