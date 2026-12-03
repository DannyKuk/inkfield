"""A failed stage reaches the browser in plain words, never a path or an exception class."""

import re
from pathlib import Path

import pytest

from app.agent import plain_errors
from app.agent.playtest_stage import PlaytestError
from app.agent.scene_stage import SceneBuildError
from app.llm.cost import BudgetExceeded
from app.llm.decision import JevServerError
from app.llm.recording import ReplayMiss
from app.reader.markers import ReadError
from app.scene.runner import BlenderNotFound

CASES = [
    (ReplayMiss("ab12", "openai/gpt-6-luna", Path("/Users/x/recorded")), plain_errors.NOT_RECORDED),
    (JevServerError("503 at /Users/x/.env", status=503), plain_errors.MODEL_FAILED),
    (BudgetExceeded("spent $1 of $1 in /Users/x"), plain_errors.BUDGET_SPENT),
    (SceneBuildError("Blender exited with code 1"), plain_errors.BLENDER_FAILED),
    (BlenderNotFound("/opt/blender missing"), plain_errors.BLENDER_FAILED),
    (PlaytestError("The bots sent an unreadable result"), plain_errors.BOTS_FAILED),
    (KeyError("/Users/x/secret.py"), plain_errors.OTHER),
]


@pytest.mark.parametrize(("error", "expected"), CASES)
def test_each_kind_of_failure_has_a_plain_message(error: BaseException, expected: str) -> None:
    message = plain_errors.plain_message(error)
    assert message == expected
    assert "/" not in message
    assert type(error).__name__ not in message
    assert not re.search(r"\b\w+(Error|Miss|Exceeded|NotFound)\b", message)


def test_a_reader_message_is_passed_through() -> None:
    error = ReadError("Found 0 small marks, so A, B and X can't all be on the sketch.")
    assert plain_errors.plain_message(error) == str(error)


@pytest.mark.parametrize("module", ["openai", "anthropic", "httpx"])
def test_a_client_library_failure_is_a_model_failure(module: str) -> None:
    error = type("APIConnectionError", (Exception,), {"__module__": f"{module}._exceptions"})(
        "https://x/v1 at /Users/x"
    )
    assert plain_errors.plain_message(error) == plain_errors.MODEL_FAILED
