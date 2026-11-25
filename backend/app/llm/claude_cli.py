"""Chat model over `claude -p` (local development only): text and JSON-schema output, no tools."""

import json
import os
import subprocess
from collections.abc import Callable, Sequence
from typing import Any

from langchain_core.language_models import BaseChatModel
from langchain_core.messages import AIMessage, BaseMessage
from langchain_core.outputs import ChatGeneration, ChatResult
from langchain_core.runnables import Runnable, RunnableLambda
from pydantic import BaseModel

from app.llm.cost import CancelSafe
from app.settings import Settings

# Keys that would make `claude -p` bill an API account instead of the user's subscription.
STRIPPED_ENV = ("ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN")

Runner = Callable[[list[str], str], str]  # (argv, stdin text) -> stdout


def run_claude(argv: list[str], stdin: str) -> str:
    # Checked here, where the subprocess starts, so direct use is refused too.
    if Settings().app_env == "production":
        raise RuntimeError("claude-cli is for local development, not production")
    env = {k: v for k, v in os.environ.items() if k not in STRIPPED_ENV}
    done = subprocess.run(argv, input=stdin, capture_output=True, text=True, timeout=300, env=env)
    if done.returncode != 0:
        raise RuntimeError(f"claude -p failed with exit code {done.returncode}")
    return done.stdout


def _split(messages: Sequence[BaseMessage]) -> tuple[str, str]:
    """(system prompt, the rest as a transcript for stdin)."""
    system = "\n\n".join(str(m.content) for m in messages if m.type == "system")
    rest = "\n\n".join(f"[{m.type}] {m.content}" for m in messages if m.type != "system")
    return system, rest


class ClaudeCliChat(CancelSafe, BaseChatModel):
    model: str | None = None
    runner: Runner = run_claude
    json_schema: dict[str, Any] | None = None

    @property
    def _llm_type(self) -> str:
        return "claude-cli"

    def _argv(self, system: str) -> list[str]:
        argv = ["claude", "-p", "--output-format", "json", "--tools", ""]
        argv += ["--no-session-persistence", "--strict-mcp-config"]  # no MCP config: no servers
        if system:
            argv += ["--system-prompt", system]
        if self.model:
            argv += ["--model", self.model]
        if self.json_schema:
            argv += ["--json-schema", json.dumps(self.json_schema)]
        return argv

    def _generate(self, messages, stop=None, run_manager=None, **kwargs) -> ChatResult:
        system, rest = _split(messages)
        out = json.loads(self.runner(self._argv(system), rest))
        if out.get("is_error"):
            raise RuntimeError("claude -p returned an error")
        if self.json_schema and out.get("structured_output") is not None:
            text = json.dumps(out["structured_output"])
        else:
            text = out.get("result", "")
        used = out.get("usage") or {}
        tokens = (int(used.get("input_tokens") or 0), int(used.get("output_tokens") or 0))
        message = AIMessage(
            content=text,
            usage_metadata={
                "input_tokens": tokens[0],
                "output_tokens": tokens[1],
                "total_tokens": sum(tokens),
            },
        )
        return ChatResult(
            generations=[ChatGeneration(message=message)],
            llm_output={"model_name": self.model or "claude-cli"},
        )

    def bind_tools(self, tools, **kwargs):
        raise NotImplementedError("claude-cli does not support tool binding")

    def with_structured_output(self, schema, *, include_raw: bool = False, **kwargs) -> Runnable:
        if not (isinstance(schema, type) and issubclass(schema, BaseModel)):
            raise NotImplementedError("claude-cli structured output needs a pydantic model")
        bound = self.model_copy(update={"json_schema": schema.model_json_schema()})

        def parse(message: AIMessage) -> dict[str, Any] | BaseModel:
            try:
                parsed, error = schema.model_validate_json(message.content), None
            except ValueError as exc:
                if not include_raw:
                    raise
                parsed, error = None, exc
            return (
                {"raw": message, "parsed": parsed, "parsing_error": error}
                if include_raw
                else parsed
            )

        return bound | RunnableLambda(parse)
