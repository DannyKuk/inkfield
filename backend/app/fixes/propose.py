"""One proposer call: Luna with the check tools bound, inside the round's budget, answer checked."""

from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any

from langchain_core.language_models import BaseChatModel
from langchain_core.messages import (
    AIMessage,
    BaseMessage,
    HumanMessage,
    SystemMessage,
    ToolMessage,
)
from langchain_core.tools import BaseTool
from langchain_core.utils.function_calling import convert_to_openai_function

from app.fixes.answer import (
    Dropped,
    Proposal,
    RoundLimits,
    answer_schema,
    check_answer,
    fix_round_prompt,
)
from app.fixes.config import load_config
from app.fixes.describe import describe_map
from app.fixes.steps import asking_line, thinking_line, tool_line
from app.fixes.tools import FixTools
from app.layout import Layout
from app.llm.cost import BudgetExceeded, RunLedger, UnknownPrice, ledger_for, price_of
from app.llm.factory import bind_tools, make_llm
from app.llm.recording import RecordingError, RecordingLeak, ReplayMiss
from app.settings import Settings, get_settings

_BUDGET = load_config()["budget"]
ROUND_BUDGET_USD: float = _BUDGET["round_usd"]
MAX_OUTPUT_TOKENS: int = _BUDGET["max_output_tokens"]
_SETUP_FAULTS = (ReplayMiss, UnknownPrice, RecordingError, RecordingLeak)
_UNKNOWN_TOOL = "error: no such tool; use rule_check, line_of_sight or walking_distance"
_TOOL_FAILED = "error: the tool failed on this input"

LlmFor = Callable[[RunLedger], BaseChatModel]
OnStep = Callable[
    [str, float], None
]  # a line for the user, and how much of the tool budget is used


def round_tag(round_no: int, try_no: int = 0, pass_no: int = 0) -> str:
    """The ledger tag of a try's model calls: each try of each pass has its own round budget."""
    tag = f"fix round {round_no}" if try_no == 0 else f"fix round {round_no} try {try_no}"
    return tag if pass_no == 0 else f"{tag} after edit {pass_no}"


@dataclass(frozen=True)
class Proposed:
    diagnosis: str
    proposals: list[Proposal]
    refusals: list[str]  # for the next call of the round: do not repeat
    notes: list[str]  # for the logs
    cost_usd: float  # this call's model spend on the run's ledger
    model_calls: int  # requests sent: tool turns and the answer
    tool_calls: int
    stopped: str | None = None  # why no answer came (budget, a failed request); None if answered
    dropped: list[Dropped] = field(default_factory=list)  # refused after being read as actions


def round_spent(ledger: RunLedger) -> float:
    return ledger.store.total(ledger.run_id, ledger.tag)


BUDGET_STOP = "This round's model budget is used up"  # starts every budget stop's reason


def _budget_reason(spent: float, budget: float) -> str:
    return (
        f"{BUDGET_STOP} (${spent:.4f} of ${budget:.4f} spent), so no new "
        "call was made. Raise round_usd in config/fix_rounds.toml to allow more."
    )


def response_format(round_no: int) -> dict[str, Any]:
    """The round's strict answer schema as a dict: a pydantic class would make the SDK parse
    the answer inside the request and raise on a malformed one."""
    fn = convert_to_openai_function(answer_schema(round_no), strict=True)
    return {"name": fn["name"], "schema": fn["parameters"], "strict": True}


def _worst_request(ledger: RunLedger, model: str) -> float:
    """A request's worst case: its output bound at the model's price (the prompt is not counted),
    at least the ledger's reserve."""
    if model not in ledger.prices:
        return ledger.reserve_usd
    return max(ledger.reserve_usd, price_of(model, 0, MAX_OUTPUT_TOKENS, ledger.prices))


def _luna(settings: Settings) -> LlmFor:
    return lambda ledger: make_llm(settings, ledger=ledger)


def _run_tool(tools: dict[str, BaseTool], call: Mapping[str, Any]) -> ToolMessage:
    call_id = call.get("id") or ""
    tool = tools.get(call.get("name") or "")
    if tool is None:
        return ToolMessage(_UNKNOWN_TOOL, tool_call_id=call_id)
    try:
        out = tool.invoke(dict(call))
    except Exception:  # the tools answer bad input with text; this is a last guard
        return ToolMessage(_TOOL_FAILED, tool_call_id=call_id)
    if isinstance(out, ToolMessage):
        return out
    return ToolMessage(str(out), tool_call_id=call_id)


def propose(
    run_id: str,
    round_no: int,
    layout: Layout,
    *,
    check: Any = None,
    playtest: Mapping[str, Any] | None = None,
    earlier: Sequence[Mapping[str, Any]] = (),
    refused: Iterable[str] = (),
    limits: RoundLimits | None = None,
    budget_usd: float = ROUND_BUDGET_USD,
    settings: Settings | None = None,
    llm_for: LlmFor | None = None,
    try_no: int = 0,
    pass_no: int = 0,
    asked: Layout | None = None,
    past_fixes: Sequence[str] = (),
    aim: str = "",
    on_step: OnStep | None = None,
) -> Proposed:
    """One proposer call; model output and failed requests come back as notes or `stopped`.

    `check`, `playtest`, `earlier` as `describe_map` takes them; `refused`: the round's refusals;
    `try_no`: the retries of the round so far, whose spend `budget_usd` counts alone (per pass:
    `pass_no` is the edits saved so far); `past_fixes`: the memory's lines for the prompt;
    `aim`: an extra round's open suggestion; `asked`: the map the `outside` questions were asked
    on; `on_step` gets a plain-words line before each request and each tool call (it must not
    raise: the call is billed by then).
    """
    s = settings or get_settings()
    limits = limits or RoundLimits()
    ledger = ledger_for(run_id, s, tag=round_tag(round_no, try_no, pass_no))
    start = round_spent(ledger)
    tools = FixTools(layout, round_no, limits.tool_calls, asked)
    sent = 0

    def result(answer: Any = None, stopped: str | None = None) -> Proposed:
        checked = check_answer(round_no, layout, answer) if stopped is None else None
        return Proposed(
            diagnosis=checked.diagnosis if checked else "",
            proposals=checked.proposals if checked else [],
            refusals=checked.refusals if checked else [],
            notes=checked.notes if checked else [],
            dropped=checked.dropped if checked else [],
            cost_usd=round_spent(ledger) - start,
            model_calls=sent,
            tool_calls=tools.calls,
            stopped=stopped,
        )

    if start >= budget_usd:
        return result(stopped=_budget_reason(start, budget_usd))
    map_text = describe_map(layout, check, playtest, earlier)
    system, request, this_round = fix_round_prompt(
        round_no, layout, map_text, limits, refused, past_fixes, aim
    )
    messages: list[BaseMessage] = [
        SystemMessage(system),
        HumanMessage(request),
        HumanMessage(this_round),
    ]
    by_name = {t.name: t for t in tools.tools}
    schema = response_format(round_no)
    try:
        llm = (llm_for or _luna(s))(ledger)
    except Exception as err:  # e.g. a missing key or a provider not allowed here
        return result(stopped=f"the model could not be set up ({type(err).__name__})")

    top = 0.0  # the bar only rises: an uncounted call (an unknown tool) must not step it back

    def step(line: str, used: int | None = None) -> None:
        nonlocal top
        if on_step:
            share = (
                (tools.calls if used is None else used) / tools.max_calls if tools.max_calls else 0
            )
            top = max(top, min(1.0, share))
            on_step(line, top)

    worst = _worst_request(ledger, s.model)
    for turn in range(limits.tool_calls + 1):  # each tool turn spends a call, or the cap ends it
        spent = round_spent(ledger)
        if spent >= budget_usd:
            return result(stopped=_budget_reason(spent, budget_usd))
        next_cost = max(worst, ledger.store.dearest(run_id, ledger.tag))
        last = (
            turn == limits.tool_calls
            or tools.calls >= tools.max_calls
            or spent + next_cost >= budget_usd
        )
        forced = {"tool_choice": "none"} if last else {}
        step(thinking_line(last) if turn else asking_line(bool(earlier)))
        try:
            bound = bind_tools(
                llm, tools.tools, response_format=schema, max_tokens=MAX_OUTPUT_TOKENS, **forced
            )
            reply = bound.invoke(messages)
        except BudgetExceeded as err:  # the run's own cap: the request was never sent
            return result(stopped=str(err))
        except _SETUP_FAULTS:  # not a model failure, and record mode may have billed: never hide
            raise
        except Exception as err:  # its billed cost, if an answer came, is on the ledger
            sent += 1
            return result(stopped=f"the model call failed ({type(err).__name__})")
        sent += 1
        if not isinstance(reply, AIMessage):
            return result(answer=None)
        if last or not reply.tool_calls:
            return result(answer=reply.text)
        messages.append(reply)
        for i, call in enumerate(reply.tool_calls):
            line = tool_line(call.get("name") or "", call.get("args"), layout, round_no)
            step(line, tools.calls + i + 1)
        messages += [_run_tool(by_name, call) for call in reply.tool_calls]
    return result(answer=None)  # not reached: the last turn always returns
