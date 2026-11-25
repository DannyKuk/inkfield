"""One factory for LangChain chat models: `make_llm()` reads the provider from settings.

Findings from spike #3 (docs/spikes/2026-11-agent-runtime): Luna through ChatOpenAI needs
`use_responses_api=False`; structured output works with `method="json_schema", strict=True`
(see `structured`) and tools with `bind_tools(..., strict=True)` (see `bind_tools`).
"""

from typing import Any

from langchain_anthropic import ChatAnthropic
from langchain_core.language_models import BaseChatModel
from langchain_core.runnables import Runnable
from langchain_openai import ChatOpenAI
from pydantic import BaseModel

from app.llm.claude_cli import ClaudeCliChat
from app.settings import Settings, get_settings

OPENROUTER_BASE_URL = "https://openrouter.ai/api/v1"


class ProviderRefused(RuntimeError):
    """The chosen provider cannot be used here (missing key, or not allowed in production)."""


def _key(value: Any, name: str) -> str:
    if value is None:
        raise ProviderRefused(f"{name} is not set")
    return value.get_secret_value()


def make_llm(settings: Settings | None = None, **kwargs: Any) -> BaseChatModel:
    """The chat model for `settings.llm_provider`. Extra kwargs go to the provider's class."""
    s = settings or get_settings()
    match s.llm_provider:
        case "openrouter":
            return ChatOpenAI(
                model=s.model,
                base_url=OPENROUTER_BASE_URL,
                api_key=_key(s.openrouter_api_key, "OPENROUTER_API_KEY"),
                use_responses_api=False,
                max_retries=0,
                extra_body={"usage": {"include": True}},  # OpenRouter adds the cost in dollars
                **kwargs,
            )
        case "anthropic":
            return ChatAnthropic(
                model_name=s.model,
                api_key=_key(s.anthropic_api_key, "ANTHROPIC_API_KEY"),
                max_retries=0,
                **kwargs,
            )  # type: ignore[call-arg]
        case "claude-cli":
            if s.app_env == "production":
                raise ProviderRefused("claude-cli is for local development, not production")
            return ClaudeCliChat(**kwargs)
        case "lmstudio":
            return ChatOpenAI(
                model=s.model,
                base_url=s.lmstudio_base_url,
                api_key="lm-studio",  # LM Studio ignores the key
                use_responses_api=False,
                max_retries=0,
                **kwargs,
            )


def structured(llm: BaseChatModel, schema: type[BaseModel], **kwargs: Any) -> Runnable:
    """Strict structured output, the way spike #3 measured it (returns raw, parsed, error)."""
    if isinstance(llm, ChatOpenAI):
        return llm.with_structured_output(
            schema, method="json_schema", strict=True, include_raw=True, **kwargs
        )
    return llm.with_structured_output(schema, include_raw=True, **kwargs)


def bind_tools(llm: BaseChatModel, tools: list[Any], **kwargs: Any) -> Runnable:
    """Tool binding as in the spike: strict schemas on OpenAI-compatible providers."""
    if isinstance(llm, ChatOpenAI):
        kwargs.setdefault("strict", True)
    return llm.bind_tools(tools, **kwargs)
