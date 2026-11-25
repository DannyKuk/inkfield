"""Chat model over `claude -p` (the user's own subscription). Local development only.

Text and structured output (via `--json-schema`) only: no tool binding.
"""

import json
import subprocess
from collections.abc import Callable, Sequence
from typing import Any

from langchain_core.language_models import BaseChatModel
from langchain_core.messages import AIMessage, BaseMessage
from langchain_core.outputs import ChatGeneration, ChatResult
from langchain_core.runnables import Runnable, RunnableLambda
from pydantic import BaseModel

Runner = Callable[[list[str], str], str]  # (argv, stdin text) -> stdout


def run_claude(argv: list[str], stdin: str) -> str:
    done = subprocess.run(argv, input=stdin, capture_output=True, text=True, timeout=300)
    if done.returncode != 0:
        raise RuntimeError(f"claude -p failed with exit code {done.returncode}")
    return done.stdout


def _transcript(messages: Sequence[BaseMessage]) -> str:
    return "\n\n".join(f"[{m.type}] {m.content}" for m in messages)


class ClaudeCliChat(BaseChatModel):
    model: str | None = None
    runner: Runner = run_claude
    json_schema: dict[str, Any] | None = None

    @property
    def _llm_type(self) -> str:
        return "claude-cli"

    def _argv(self) -> list[str]:
        argv = ["claude", "-p", "--output-format", "json"]
        if self.model:
            argv += ["--model", self.model]
        if self.json_schema:
            argv += ["--json-schema", json.dumps(self.json_schema)]
        return argv

    def _generate(self, messages, stop=None, run_manager=None, **kwargs) -> ChatResult:
        out = json.loads(self.runner(self._argv(), _transcript(messages)))
        if out.get("is_error"):
            raise RuntimeError("claude -p returned an error")
        if self.json_schema and out.get("structured_output") is not None:
            text = json.dumps(out["structured_output"])
        else:
            text = out.get("result", "")
        return ChatResult(generations=[ChatGeneration(message=AIMessage(content=text))])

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
