"""Plain-words messages for a failed stage; the exception itself stays in the server log."""

from app.agent.playtest_stage import TOO_LONG, PlaytestError
from app.agent.scene_stage import SceneBuildError
from app.llm.cost import BudgetExceeded, UnknownPrice
from app.llm.decision import JevError
from app.llm.recording import RecordingError, RecordingLeak, ReplayMiss
from app.reader.markers import ReadError
from app.scene.runner import BlenderError

NOT_RECORDED = "The model's answer for this step isn't recorded, so this demo run can't continue."
MODEL_FAILED = "The model call failed. Try again in a moment."
BUDGET_SPENT = "This run has used up its model budget, so it stopped."
BLENDER_FAILED = (
    "The 3D scene could not be built. Try again; if it keeps failing, check the server log."
)
BOTS_FAILED = "The bots could not finish the playtest. Try again."
OTHER = "Something went wrong on our side. The details are in the server log."

_CLIENT_MODULES = ("openai", "anthropic", "litellm", "httpx", "httpcore")


def plain_message(error: BaseException) -> str:
    """One short sentence for the user: no exception class, path or key."""
    if isinstance(error, ReplayMiss):
        return NOT_RECORDED
    if isinstance(error, ReadError):  # written for the user, no paths
        return str(error)
    if isinstance(error, BudgetExceeded):
        return BUDGET_SPENT
    if isinstance(error, SceneBuildError | BlenderError):
        return BLENDER_FAILED
    if isinstance(error, PlaytestError):
        return TOO_LONG if str(error) == TOO_LONG else BOTS_FAILED
    if isinstance(error, JevError | UnknownPrice | RecordingError | RecordingLeak):
        return MODEL_FAILED
    if type(error).__module__.split(".")[0] in _CLIENT_MODULES:
        return MODEL_FAILED
    return OTHER
