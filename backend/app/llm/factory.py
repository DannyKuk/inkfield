"""One factory for LangChain chat models: `make_llm()` reads the provider from settings."""

from typing import Any

import httpx
from langchain_anthropic import ChatAnthropic
from langchain_core.language_models import BaseChatModel
from langchain_core.runnables import Runnable
from langchain_openai import ChatOpenAI
from pydantic import BaseModel

from app.llm.claude_cli import ClaudeCliChat, run_claude
from app.llm.cost import CostCallback, RunLedger
from app.llm.recording import (
    Cassette,
    async_record_transport,
    async_replay_transport,
    record_transport,
    recording_runner,
    replay_transport,
)
from app.settings import Settings, get_settings

OPENROUTER_BASE_URL = "https://openrouter.ai/api/v1"


class ProviderRefused(RuntimeError):
    """The chosen provider cannot be used here (missing key, or not allowed in production)."""


def _key(value: Any, name: str) -> str:
    if value is None:
        raise ProviderRefused(f"{name} is not set")
    return value.get_secret_value()


def _cassette(s: Settings) -> Cassette:
    keys = (s.openrouter_api_key, s.anthropic_api_key)
    return Cassette(s.recordings_dir, [k.get_secret_value() for k in keys if k])


def _http_clients(s: Settings) -> dict[str, Any]:
    """`http_client` kwargs that record or replay the calls (none in live mode)."""
    if s.model_mode == "live":
        return {}
    cassette = _cassette(s)
    if s.model_mode == "replay":
        return {
            "http_client": httpx.Client(transport=replay_transport(cassette)),
            "http_async_client": httpx.AsyncClient(transport=async_replay_transport(cassette)),
        }
    return {
        "http_client": httpx.Client(transport=record_transport(cassette)),
        "http_async_client": httpx.AsyncClient(transport=async_record_transport(cassette)),
    }


class MeteredChatOpenAI(ChatOpenAI):
    """ChatOpenAI that keeps the provider's reported cost from a streamed answer."""

    def _convert_chunk_to_generation_chunk(self, chunk, default_chunk_class, base_generation_info):
        generation = super()._convert_chunk_to_generation_chunk(
            chunk, default_chunk_class, base_generation_info
        )
        cost = (chunk.get("usage") or {}).get("cost")
        if generation is not None and cost is not None:
            generation.generation_info = {**(generation.generation_info or {}), "cost": cost}
        return generation


def make_llm(
    settings: Settings | None = None, *, ledger: RunLedger | None, **kwargs: Any
) -> BaseChatModel:
    """Chat model for `settings.llm_provider`; kwargs override defaults (`extra_body` merges).

    `MODEL_MODE=replay` answers from recordings (no key needed), `record` also calls the model.
    `ledger` is required: pass `ledger_for(run_id)` so every call is recorded on its run and capped,
    or `None` on purpose (a dev tool outside any run).
    """
    s = settings or get_settings()
    if ledger is not None:
        free = s.llm_provider in ("lmstudio", "claude-cli")
        kwargs["callbacks"] = [*kwargs.get("callbacks", []), CostCallback(ledger, free=free)]
    replay = s.model_mode == "replay"
    if s.model_mode != "live" and s.llm_provider == "anthropic":
        raise ProviderRefused("record and replay cover openrouter, lmstudio and claude-cli")

    def args(**defaults: Any) -> dict[str, Any]:
        merged = {**defaults, **_http_clients(s), **kwargs}
        if "extra_body" in defaults and "extra_body" in kwargs:
            merged["extra_body"] = {**defaults["extra_body"], **kwargs["extra_body"]}
        return merged

    match s.llm_provider:
        case "openrouter":
            return MeteredChatOpenAI(
                **args(
                    model=s.model,
                    base_url=OPENROUTER_BASE_URL,
                    api_key=(
                        "replay" if replay else _key(s.openrouter_api_key, "OPENROUTER_API_KEY")
                    ),
                    use_responses_api=False,
                    stream_usage=True,
                    max_retries=0,
                    extra_body={"usage": {"include": True}},  # OpenRouter adds the cost
                )
            )
        case "anthropic":
            return ChatAnthropic(
                **args(
                    model=s.model,  # `model_name` is an alias that would beat a `model=` override
                    api_key=_key(s.anthropic_api_key, "ANTHROPIC_API_KEY"),
                    max_retries=0,
                )
            )  # type: ignore[call-arg]
        case "claude-cli":
            if s.app_env == "production":
                raise ProviderRefused("claude-cli is for local development, not production")
            if s.model_mode != "live":
                kwargs.setdefault(
                    "runner", recording_runner(_cassette(s), s.model_mode, run_claude)
                )
            return ClaudeCliChat(**kwargs)
        case "lmstudio":
            return ChatOpenAI(
                **args(
                    model=s.model,
                    base_url=s.lmstudio_base_url,
                    api_key="lm-studio",  # LM Studio ignores the key
                    use_responses_api=False,
                    max_retries=0,
                )
            )


def structured(llm: BaseChatModel, schema: type[BaseModel], **kwargs: Any) -> Runnable:
    """Strict structured output (returns raw, parsed, error)."""
    if isinstance(llm, ChatOpenAI):
        return llm.with_structured_output(
            schema, method="json_schema", strict=True, include_raw=True, **kwargs
        )
    return llm.with_structured_output(schema, include_raw=True, **kwargs)


def bind_tools(llm: BaseChatModel, tools: list[Any], **kwargs: Any) -> Runnable:
    """Tool binding with strict schemas on OpenAI-compatible providers."""
    if isinstance(llm, ChatOpenAI):
        kwargs.setdefault("strict", True)
    return llm.bind_tools(tools, **kwargs)
