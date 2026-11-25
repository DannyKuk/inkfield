# /// script
# requires-python = ">=3.14"
# dependencies = [
#   "langchain-openai==1.8.5",
#   "langchain-core==1.8.4",
#   "httpx==0.28.1",
#   "pydantic-settings>=2.16.3",
#   "pyyaml>=6.0.4",
# ]
# ///
"""SPIKE (#3): does GPT-6 Luna through LangChain (ChatOpenAI -> OpenRouter) return our structured
fix proposal, and call a read-only check tool before answering?

  uv run luna_check.py --stub     no network: a local fake OpenRouter checks the whole flow
                                  (--stub-variant tools-400 / no-tool / timeout: failure paths)
  uv run luna_check.py --live     real calls (ask the user first): at most 5, cost printed
                                  (run once on 25 Nov: results/luna-live-run.txt, $0.0059)

Calls, in order, with a hard cap of 5 (max_retries=0, so LangChain never retries on its own):
  1. structured: paper sample, round "spawns and X", schema FixProposal (strict json_schema)
  2-4. tool turn: same map, check_rules tool + the same schema; the model calls the tool,
       gets the result, answers (up to 3 calls; stops early when it answers). Only if the API
       rejects tools + schema together: the same turn with tools only.
  5. structured again on the digital sample, if a call is left (a second data point)

Every call is recorded (request body and response body, no headers, so no key) to
backend/tests/fixtures/recorded/luna/ in live mode, out/stub/ in stub mode. The key comes from
the repo's .env through backend/app/settings.py and is never printed.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import sys
import time
from pathlib import Path
from typing import Literal

import httpx
from langchain_core.messages import HumanMessage, SystemMessage, ToolMessage
from langchain_core.tools import StructuredTool
from langchain_openai import ChatOpenAI
from pydantic import BaseModel, Field

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
sys.path.insert(0, str(ROOT / "backend"))
from app.prompts import load_prompt  # noqa: E402
from app.settings import get_settings  # noqa: E402

SAMPLES = ROOT / "backend" / "tests" / "fixtures"
LIVE_DIR = ROOT / "backend" / "tests" / "fixtures" / "recorded" / "luna"
STUB_DIR = HERE / "out" / "stub"
OPENROUTER = "https://openrouter.ai/api/v1"
MAX_CALLS = 5


# ------------------------------------------------------------ the schema ----
class Action(BaseModel):
    op: Literal[
        "move_spawn_a",
        "move_spawn_b",
        "move_objective",
        "add_cover",
        "set_cover_height",
        "remove_cover",
        "add_wall",
        "remove_wall",
    ]
    x: float | None = Field(description="move_*: new x; add_cover: centre x; add_wall: start x")
    y: float | None = Field(description="move_*: new y; add_cover: centre y; add_wall: start y")
    x2: float | None = Field(description="add_wall: end x, else null")
    y2: float | None = Field(description="add_wall: end y, else null")
    width: float | None = Field(description="add_cover: size along x in metres, else null")
    depth: float | None = Field(description="add_cover: size along y in metres, else null")
    height: Literal["low", "full"] | None = Field(description="add_cover, set_cover_height")
    index: int | None = Field(description="set_cover_height, remove_*: cover or wall index")


class Fix(BaseModel):
    title: str
    reason: str = Field(description="one line, plain words, cites the rule ids")
    rule_ids: list[int]
    actions: list[Action] = Field(min_length=1, max_length=2)


class FixProposal(BaseModel):
    diagnosis: str
    fixes: list[Fix] = Field(min_length=3, max_length=3)


# --------------------------------------------- the fake rule-check tool ----
def _crosses(p, q, a, b) -> bool:
    def side(o, s, t):
        return (s[0] - o[0]) * (t[1] - o[1]) - (s[1] - o[1]) * (t[0] - o[0])

    d1, d2, d3, d4 = side(a, b, p), side(a, b, q), side(p, q, a), side(p, q, b)
    return (d1 > 0) != (d2 > 0) and (d3 > 0) != (d4 > 0)


def _blockers(layout: dict) -> list:
    segs = [(w["a"], w["b"]) for w in layout["walls"]]
    for c in layout["covers"]:
        if c["height"] == "full":
            pts = c["points"]
            segs += [(pts[i], pts[(i + 1) % len(pts)]) for i in range(len(pts))]
    return segs


def rule_check(layout: dict, a, b, x) -> dict:
    """Simplified rules 1, 2, 5, 11: straight lines instead of walking paths (spike only)."""
    segs = _blockers(layout)

    def sees(p, q):
        return not any(_crosses(p, q, s, t) for s, t in segs)

    apart, to_x_a, to_x_b = math.dist(a, b), math.dist(a, x), math.dist(b, x)
    return {
        "1_spawns_far_apart": {"pass": apart >= 35, "distance_m": round(apart, 1), "min_m": 35},
        "2_spawns_cant_see_each_other": {"pass": not sees(a, b)},
        "5_x_not_visible_from_spawn": {"pass": not (sees(a, x) or sees(b, x))},
        "11_similar_distance_to_x": {
            "pass": abs(to_x_a - to_x_b) <= 0.1 * max(to_x_a, to_x_b),
            "a_m": round(to_x_a, 1),
            "b_m": round(to_x_b, 1),
        },
    }


class CheckArgs(BaseModel):
    spawn_a_x: float
    spawn_a_y: float
    spawn_b_x: float
    spawn_b_y: float
    objective_x: float
    objective_y: float


def make_tool(layout: dict) -> StructuredTool:
    def check_rules(**p: float) -> str:
        a, b = (p["spawn_a_x"], p["spawn_a_y"]), (p["spawn_b_x"], p["spawn_b_y"])
        return json.dumps(rule_check(layout, a, b, (p["objective_x"], p["objective_y"])))

    return StructuredTool.from_function(
        check_rules,
        name="check_rules",
        description="Check map rules 1, 2, 5 and 11 for candidate spawn and X positions (metres).",
        args_schema=CheckArgs,
    )


# ------------------------------------------------------- map as text ----
def describe(layout: dict) -> str:
    w, h = layout["size_m"]
    m = layout["markers"]
    lines = [
        f"Size {w} x {h} m. Spawn A at {m['spawn_a']}, spawn B at {m['spawn_b']}, X at "
        f"{m['objective']}.",
        "Walls (index: from -> to):",
    ]
    lines += [f"  {i}: {wl['a']} -> {wl['b']}" for i, wl in enumerate(layout["walls"])]
    lines.append("Cover (index: height, corner points):")
    lines += [f"  {i}: {c['height']}, {c['points']}" for i, c in enumerate(layout["covers"])]
    return "\n".join(lines)


CASES = {  # playtest numbers measured in the earlier spike (docs/spikes/README.md, sections 1, 6)
    "paper": (
        "paper-sketch",
        "Team A wins 50.1% (sides swapped 52.0%); 0% of kills within 8 m of X; "
        "shortest walk to X: A 29.9 m, B 11.3 m.",
    ),
    "digital": (
        "digital-sketch",
        "Bots not run yet. Shortest walk to X: A 28.1 m, B 25.5 m.",
    ),
}
ROUND = {
    "round_name": "1 and 2, spawns and X",
    "allowed": "move_spawn_a, move_spawn_b, move_objective",
}


def request_values(case: str) -> tuple[dict, dict]:
    stem, metrics = CASES[case]
    layout = json.loads((SAMPLES / f"{stem}.layout.json").read_text())
    m = layout["markers"]
    rules = rule_check(layout, m["spawn_a"], m["spawn_b"], m["objective"])
    values = {
        **ROUND,
        "map": describe(layout),
        "rules": json.dumps(rules),
        "metrics": metrics,
    }
    return layout, values


# --------------------------------------------------- recording + budget ----
DROP_KEYS = {"id", "user", "request_id", "generation_id", "response_id", "session_id"}


def scrub_ids(obj, tool_ids: dict[str, str]):
    """The repo is public: no account-linked ids in recordings. Drops the generation id (gen-...),
    reasoning ids and encrypted reasoning blobs; renames tool call ids to call_1, call_2, ...
    (same map for the whole run, so a request still points at the earlier answer's tool call)."""
    if isinstance(obj, list):
        return [scrub_ids(v, tool_ids) for v in obj]
    if not isinstance(obj, dict):
        return obj
    out = {}
    for k, v in obj.items():
        tool_call = k == "tool_call_id" or (k == "id" and obj.get("type") == "function")
        if tool_call and isinstance(v, str):
            out[k] = tool_ids.setdefault(v, f"call_{len(tool_ids) + 1}")
        elif k in DROP_KEYS or (k == "data" and obj.get("type") == "reasoning.encrypted"):
            continue
        else:
            out[k] = scrub_ids(v, tool_ids)
    return out


def request_key(body: dict) -> str:
    """Replay key: the whole request (model, filled-in messages, earlier turns, schema, tools),
    tool call ids numbered within this body, canonical JSON. Not the prompt's content_hash,
    which only covers the template: two maps with the same prompt must not share a key."""
    canonical = json.dumps(scrub_ids(body, {}), sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(canonical.encode()).hexdigest()[:16]


class Recorder:
    """Records the HTTP body of every call (never headers, no ids) and enforces the call cap."""

    def __init__(self, out_dir: Path, model: str) -> None:
        self.out_dir, self.model = out_dir, model
        self.calls: list[dict] = []
        self.sent = 0  # counted before sending: a call that times out may still be billed
        self.pending: dict = {}
        self.tool_ids: dict[str, str] = {}

    def on_request(self, request: httpx.Request) -> None:
        if self.sent >= MAX_CALLS:
            raise RuntimeError(f"call cap of {MAX_CALLS} reached; not sending call {MAX_CALLS + 1}")
        self.sent += 1
        self.pending = {"path": request.url.path, "body": json.loads(request.content)}
        self.started = time.monotonic()

    def on_response(self, response: httpx.Response) -> None:
        response.read()
        try:
            body = response.json()
        except ValueError:
            body = {"text": response.text[:2000]}
        self.calls.append(
            {
                "seconds": round(time.monotonic() - self.started, 1),
                "status": response.status_code,
                "request": self.pending,
                "response": body,
            }
        )

    def save(self, label: str, prompts: list, parsed: dict | None, note: str = "") -> dict:
        call = self.calls[-1]
        seq = len(self.calls)
        usage = call["response"].get("usage") or {}
        record = {
            "spike": "#3",
            "label": label,
            "model": self.model,
            "prompts": [
                {"name": p.name, "version": p.version, "content_hash": p.content_hash}
                for p in prompts
            ],
            "key": request_key(call["request"]["body"]),
            "seconds": call["seconds"],
            "usage": usage,
            "parsed": parsed,
            "note": note,
            "http": scrub_ids(
                {k: call[k] for k in ("status", "request", "response")}, self.tool_ids
            ),
        }
        self.out_dir.mkdir(parents=True, exist_ok=True)
        path = self.out_dir / f"{seq:02d}-{label}.json"
        path.write_text(json.dumps(record, indent=2) + "\n")
        print(
            f"  call {seq} {label}: {call['seconds']} s, {usage.get('prompt_tokens')} in / "
            f"{usage.get('completion_tokens')} out, cost ${usage.get('cost')} -> {path.name}"
        )
        return record


# ------------------------------------------------------------ the stub ----
def stub_transport(variant: str) -> httpx.MockTransport:
    """A fake OpenRouter: answers like the chat completions API, checks the request shape."""

    def proposal() -> str:
        fix = {
            "title": "Move spawn B behind the north wall",
            "reason": "Breaks the spawn sightline (rule 2) and evens the walk to X (rule 11).",
            "rule_ids": [2, 11],
            "actions": [
                {
                    "op": "move_spawn_b",
                    "x": 56.0,
                    "y": 8.0,
                    **dict.fromkeys(("x2", "y2", "width", "depth", "height", "index")),
                }
            ],
        }
        return json.dumps({"diagnosis": "Spawns see each other.", "fixes": [fix] * 3})

    def handle(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        assert request.url.path.endswith("/chat/completions"), request.url.path
        rf = body.get("response_format")
        assert rf is None or (rf["type"] == "json_schema" and rf["json_schema"]["strict"]), rf
        assert body["usage"] == {"include": True}
        roles = [m["role"] for m in body["messages"]]
        message = {"role": "assistant", "content": proposal()}
        finish = "stop"
        if variant == "timeout":
            raise httpx.ReadTimeout("stub: no answer", request=request)
        if body.get("tools") and rf and variant == "tools-400":
            return httpx.Response(400, json={"error": {"message": "stub: tools rejected"}})
        if body.get("tools") and "tool" not in roles and variant != "no-tool":
            assert body["tools"][0]["function"]["strict"] is True
            args = {
                "spawn_a_x": 18.1,
                "spawn_a_y": 25.9,
                "spawn_b_x": 56.0,
                "spawn_b_y": 8.0,
                "objective_x": 44.3,
                "objective_y": 29.6,
            }
            message = {
                "role": "assistant",
                "content": None,
                "tool_calls": [
                    {
                        "id": "call_stub_1",
                        "type": "function",
                        "function": {"name": "check_rules", "arguments": json.dumps(args)},
                    }
                ],
            }
            finish = "tool_calls"
        usage = {"prompt_tokens": 1500, "completion_tokens": 400, "total_tokens": 1900}
        usage["cost"] = 0.0
        return httpx.Response(
            200,
            json={
                "id": "stub",
                "object": "chat.completion",
                "created": 0,
                "model": body["model"],
                "choices": [{"index": 0, "message": message, "finish_reason": finish}],
                "usage": usage,
            },
        )

    return httpx.MockTransport(handle)


# ------------------------------------------------------------- the run ----
def main() -> None:
    parser = argparse.ArgumentParser()
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--stub", action="store_true")
    mode.add_argument("--live", action="store_true")
    mode.add_argument("--scrub-recordings", action="store_true", help="re-scrub, re-key files")
    variants = ["ok", "tools-400", "no-tool", "timeout"]
    parser.add_argument("--stub-variant", choices=variants, default="ok")
    args = parser.parse_args()
    if args.scrub_recordings:  # no network: brings older recordings up to the current recorder
        tool_ids: dict[str, str] = {}
        for path in sorted(LIVE_DIR.glob("*.json")):
            record = json.loads(path.read_text())
            record["http"] = scrub_ids(record["http"], tool_ids)
            record["key"] = request_key(record["http"]["request"]["body"])
            path.write_text(json.dumps(record, indent=2) + "\n")
            print(f"scrubbed {path.name}")
        return

    settings = get_settings()
    model = settings.model
    rec = Recorder(LIVE_DIR if args.live else STUB_DIR, model)
    hooks = {"request": [rec.on_request], "response": [rec.on_response]}
    if args.live:
        if model != "openai/gpt-6-luna":  # the user approved Luna calls at Luna's price
            sys.exit(f"MODEL is {model!r}, not openai/gpt-6-luna: not calling")
        if settings.openrouter_api_key is None:
            sys.exit("OPENROUTER_API_KEY is not set (repo .env)")
        key = settings.openrouter_api_key.get_secret_value()
        http = httpx.Client(event_hooks=hooks, timeout=180)
    else:
        key = "stub"
        http = httpx.Client(transport=stub_transport(args.stub_variant), event_hooks=hooks)
    llm = ChatOpenAI(
        model=model,
        base_url=OPENROUTER,
        api_key=key,
        http_client=http,
        max_retries=0,
        use_responses_api=False,
        extra_body={"usage": {"include": True}},  # OpenRouter adds the cost in dollars
    )
    system_p = load_prompt("spike_fix_system")
    fix_p, tool_p = load_prompt("spike_fix_request"), load_prompt("spike_tool_request")
    system = SystemMessage(system_p.render())
    results = {}

    print(f"model {model}, {'LIVE' if args.live else 'stub'}, cap {MAX_CALLS} calls")
    structured = llm.with_structured_output(
        FixProposal, method="json_schema", strict=True, include_raw=True
    )

    def structured_call(case: str, label: str) -> bool:
        _, values = request_values(case)
        out = structured.invoke([system, HumanMessage(fix_p.render(**values))])
        parsed = out["parsed"].model_dump() if out["parsed"] else None
        rec.save(label, [system_p, fix_p], parsed, note=str(out["parsing_error"] or ""))
        return parsed is not None

    def tool_turn(label: str, with_schema: bool) -> bool:
        layout, values = request_values("paper")
        tool = make_tool(layout)
        schema = {"response_format": FixProposal} if with_schema else {}
        agent = llm.bind_tools([tool], strict=True, **schema)
        messages = [system, HumanMessage(tool_p.render(**values))]
        results[f"{label}-tool-calls"] = 0
        for turn in range(3):
            ai = agent.invoke(messages)
            messages.append(ai)
            if ai.tool_calls:
                for tc in ai.tool_calls:
                    result = tool.invoke(tc["args"])
                    print(f"    tool {tc['name']}({json.dumps(tc['args'])}) -> {result}")
                    messages.append(ToolMessage(result, tool_call_id=tc["id"]))
                results[f"{label}-tool-calls"] += len(ai.tool_calls)
                rec.save(f"{label}-{turn + 1}", [system_p, tool_p], None, note="tool call")
                continue
            parsed = ai.additional_kwargs.get("parsed")
            answer = parsed.model_dump() if isinstance(parsed, BaseModel) else parsed
            if answer is None and ai.content:
                answer = FixProposal.model_validate_json(ai.content).model_dump()
            rec.save(f"{label}-{turn + 1}", [system_p, tool_p], answer, note="final answer")
            return answer is not None
        return False

    def tools_rejected() -> bool:  # only then: the same turn without the response schema
        return str(results.get("tool-turn")).startswith("error")

    steps = [
        ("structured-paper", lambda: structured_call("paper", "structured-paper"), None),
        ("tool-turn", lambda: tool_turn("tool-turn", with_schema=True), None),
        ("tools-only", lambda: tool_turn("tools-only", with_schema=False), tools_rejected),
        ("structured-digital", lambda: structured_call("digital", "structured-digital"), None),
    ]
    for name, run, only_if in steps:
        if only_if and not only_if():
            continue
        if rec.sent >= MAX_CALLS:
            print(f"  {name}: skipped, call cap reached")
            continue
        before = len(rec.calls)
        try:
            results[name] = run()
        except Exception as error:  # record what failed, keep going: every call is paid for
            results[name] = f"error: {type(error).__name__}"
            print(f"  {name} failed: {type(error).__name__}: {str(error)[:300]}")
            if len(rec.calls) > before:
                rec.save(f"{name}-error", [system_p], None, note=f"{type(error).__name__}")

    spend = sum((c["response"].get("usage") or {}).get("cost") or 0 for c in rec.calls)
    print(f"\n{rec.sent} calls sent, {len(rec.calls)} answered, total cost ${spend:.4f}")
    print("results:", json.dumps(results))


if __name__ == "__main__":
    main()
