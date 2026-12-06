"""One factory for LangChain chat models: `make_llm()` reads the provider from settings."""

from collections.abc import Mapping
from functools import cached_property
from types import ModuleType
from typing import Any

import anthropic
import httpx
import httpx2
from langchain_anthropic import ChatAnthropic
from langchain_core.language_models import BaseChatModel
from langchain_core.runnables import Runnable
from langchain_openai import ChatOpenAI
from pydantic import BaseModel, Field

from app.llm.claude_cli import ClaudeCliChat, run_claude
from app.llm.cost import CancelSafe, CostCallback, RunLedger
from app.llm.recording import (
    Cassette,
    async_record_missing_transport,
    async_record_transport,
    async_replay_transport,
    record_missing_transport,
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


def _http_clients(s: Settings, lib: ModuleType = httpx) -> dict[str, Any]:
    """`http_client` kwargs that record or replay the calls (none in live mode)."""
    if s.model_mode == "live":
        return {}
    cassette = _cassette(s)
    if s.model_mode == "replay":
        return {
            "http_client": lib.Client(transport=replay_transport(cassette, lib)),
            "http_async_client": lib.AsyncClient(transport=async_replay_transport(cassette, lib)),
        }
    if s.model_mode == "record_missing":
        return {
            "http_client": lib.Client(transport=record_missing_transport(cassette, lib=lib)),
            "http_async_client": lib.AsyncClient(
                transport=async_record_missing_transport(cassette, lib=lib)
            ),
        }
    return {
        "http_client": lib.Client(transport=record_transport(cassette, lib=lib)),
        "http_async_client": lib.AsyncClient(transport=async_record_transport(cassette, lib=lib)),
    }


class MeteredChatOpenAI(CancelSafe, ChatOpenAI):
    """ChatOpenAI that keeps the provider's reported cost from a streamed answer."""

    def _convert_chunk_to_generation_chunk(self, chunk, default_chunk_class, base_generation_info):
        generation = super()._convert_chunk_to_generation_chunk(
            chunk, default_chunk_class, base_generation_info
        )
        cost = (chunk.get("usage") or {}).get("cost")
        if generation is not None and cost is not None:
            generation.generation_info = {**(generation.generation_info or {}), "cost": cost}
        return generation


class LocalChatOpenAI(MeteredChatOpenAI):
    """For LM Studio: chat templates that need user and assistant turns to alternate get one
    user message in place of several in a row."""

    def _get_request_payload(self, *args: Any, **kwargs: Any) -> dict:
        payload = super()._get_request_payload(*args, **kwargs)
        payload["messages"] = join_user_messages(payload.get("messages") or [])
        return payload


def _plain_user_text(message: Mapping[str, Any]) -> str | None:
    """The text of a user message made of text only, else None."""
    content = message.get("content")
    if message.get("role") != "user":
        return None
    if isinstance(content, str):
        return content
    if isinstance(content, list) and all(
        isinstance(b, dict) and b.get("type") == "text" for b in content
    ):
        return "\n\n".join(b["text"] for b in content)
    return None


def join_user_messages(messages: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """`messages` with each run of text-only user messages joined into one, blank line between."""
    joined: list[dict[str, Any]] = []
    for message in messages:
        text, before = _plain_user_text(message), joined[-1] if joined else None
        if text is not None and before is not None and _plain_user_text(before) is not None:
            joined[-1] = {**before, "content": f"{_plain_user_text(before)}\n\n{text}"}
        else:
            joined.append(message)
    return joined


CACHE_MARK = {"type": "ephemeral"}


def _mark(content: Any) -> Any:
    """`content` with a cache mark on its last block; a string becomes one text block."""
    if isinstance(content, str):
        return [{"type": "text", "text": content, "cache_control": CACHE_MARK}]
    if isinstance(content, list) and content and isinstance(content[-1], dict):
        return [*content[:-1], {**content[-1], "cache_control": CACHE_MARK}]
    return content


def mark_cache_points(payload: dict[str, Any]) -> dict[str, Any]:
    """Cache marks after the system prompt, the first message's first block (the part that stays
    the same when more blocks follow it) and the last message (a tool loop's earlier turns)."""
    if payload.get("system"):
        payload["system"] = _mark(payload["system"])
    messages = payload.get("messages")
    if messages:
        first = messages[0].get("content")
        if isinstance(first, list) and len(first) > 1 and isinstance(first[0], dict):
            messages[0] = {
                **messages[0],
                "content": [{**first[0], "cache_control": CACHE_MARK}, *first[1:]],
            }
        messages[-1] = {**messages[-1], "content": _mark(messages[-1]["content"])}
    return payload


class MeteredChatAnthropic(CancelSafe, ChatAnthropic):
    """ChatAnthropic that caches the repeated prompt, settles cancelled calls, and can record."""

    http_client: Any = Field(default=None, exclude=True)
    http_async_client: Any = Field(default=None, exclude=True)

    def _get_request_payload(self, *args: Any, **kwargs: Any) -> dict:
        return mark_cache_points(super()._get_request_payload(*args, **kwargs))

    @cached_property
    def _client(self) -> anthropic.Client:  # type: ignore[override]
        if self.http_client is None:
            return super()._client
        return anthropic.Client(**self._client_params, http_client=self.http_client)

    @cached_property
    def _async_client(self) -> anthropic.AsyncClient:  # type: ignore[override]
        if self.http_async_client is None:
            return super()._async_client
        return anthropic.AsyncClient(**self._client_params, http_client=self.http_async_client)


def make_llm(
    settings: Settings | None = None,
    *,
    ledger: RunLedger | None,
    provider: str | None = None,
    model: str | None = None,
    **kwargs: Any,
) -> BaseChatModel:
    """Chat model for the configured provider and model; `provider` and `model` override them for
    this call. `ledger` is `ledger_for(run_id)` or None."""
    s = settings or get_settings()
    overrides = {k: v for k, v in (("llm_provider", provider), ("model", model)) if v}
    if overrides:
        s = s.model_copy(update=overrides)
    if ledger is not None:
        free = s.llm_provider in ("lmstudio", "claude-cli")
        kwargs["callbacks"] = [*kwargs.get("callbacks", []), CostCallback(ledger, free=free)]
    replay = s.model_mode == "replay"

    def args(lib: ModuleType = httpx, **defaults: Any) -> dict[str, Any]:
        merged = {**defaults, **_http_clients(s, lib), **kwargs}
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
            return MeteredChatAnthropic(
                **args(
                    httpx2,  # the Anthropic SDK runs on httpx2
                    model=s.model,  # `model_name` is an alias that would beat a `model=` override
                    api_key=(
                        "replay" if replay else _key(s.anthropic_api_key, "ANTHROPIC_API_KEY")
                    ),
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
            if (
                model
            ):  # MODEL belongs to the other providers: only an explicit choice reaches the CLI
                kwargs["model"] = model
            return ClaudeCliChat(**kwargs)
        case "lmstudio":
            return LocalChatOpenAI(
                **args(
                    model=s.model,
                    base_url=s.lmstudio_base_url,
                    api_key="lm-studio",  # LM Studio ignores the key
                    use_responses_api=False,
                    max_retries=0,
                    **(
                        {"extra_body": {"reasoning_effort": s.lmstudio_reasoning_effort}}
                        if s.lmstudio_reasoning_effort
                        else {}
                    ),
                )
            )
        case _:
            raise ProviderRefused(f"unknown provider {s.llm_provider!r}")


def structured(llm: BaseChatModel, schema: type[BaseModel], **kwargs: Any) -> Runnable:
    """Strict structured output (returns raw, parsed, error)."""
    if isinstance(llm, ChatOpenAI):
        return llm.with_structured_output(
            schema, method="json_schema", strict=True, include_raw=True, **kwargs
        )
    return llm.with_structured_output(schema, include_raw=True, **kwargs)


class _AnswerAfterTools(Runnable):
    """LM Studio refuses a schema together with tools it may call: a tool turn goes out without
    the schema, and a reply that calls no tool is asked again with the schema and no tool call."""

    def __init__(self, turn: Runnable, answer: Runnable) -> None:
        self.turn, self.answer = turn, answer

    def invoke(self, input: Any, config: Any = None, **kwargs: Any) -> Any:
        reply = self.turn.invoke(input, config, **kwargs)
        if getattr(reply, "tool_calls", None):
            return reply
        final = self.answer.invoke(input, config, **kwargs)
        if invalid := getattr(reply, "invalid_tool_calls", None):  # a fault the caller counts
            final = final.model_copy(update={"invalid_tool_calls": invalid})
        return final


def bind_tools(llm: BaseChatModel, tools: list[Any], **kwargs: Any) -> Runnable:
    """Tool binding with strict schemas on OpenAI-compatible providers."""
    if isinstance(llm, ChatOpenAI):
        kwargs.setdefault("strict", True)
        if (
            isinstance(llm, LocalChatOpenAI)
            and kwargs.get("response_format")
            and kwargs.get("tool_choice") != "none"
        ):
            free = {k: v for k, v in kwargs.items() if k != "response_format"}
            return _AnswerAfterTools(
                llm.bind_tools(tools, **free),
                llm.bind_tools(tools, **{**kwargs, "tool_choice": "none"}),
            )
    elif isinstance(llm, ChatAnthropic):
        if kwargs.get("tool_choice") == "none":
            kwargs["tool_choice"] = {"type": "none"}  # not a tool named "none"
        fmt = kwargs.get("response_format")
        if isinstance(fmt, dict) and "schema" in fmt:  # the SDK wants the bare schema
            kwargs["response_format"] = {"type": "json_schema", "json_schema": fmt}
    return llm.bind_tools(tools, **kwargs)
