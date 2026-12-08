"""Records a whole fix run through the graph on one map; paid, so it needs record mode.

Run `MODEL_MODE=record uv run python -m tests.record_fix_runs <map> <spent so far> [cap]` in
`backend/`, with <map> one of `tests.fix_runs.MAPS`; `--extra` answers Yes to the extra rounds for
rule 8 once the goal is met. Requests already recorded are replayed, so a
rerun pays only for new ones. A round starts only if the spend so far plus its worst case stays
within the cap (default $0.15); it prints each live request, the running total and, with
`--keys <file>`, appends the key of every request the run used.
"""

import json
import sys
import tempfile
from pathlib import Path

import httpx

from app.agent import fix_stage, scene_stage
from app.fixes.propose import MAX_OUTPUT_TOKENS, ROUND_BUDGET_USD
from app.llm.cost import load_prices, load_reserve, price_of
from app.llm.factory import make_llm
from app.llm.recording import Cassette, record_transport, replay_transport, request_key
from tests.fix_runs import fix_run, load_map
from tests.replay import require_record_mode


class OnlyNew(httpx.BaseTransport):
    """Replays a request that is already recorded; records the rest and counts their cost."""

    def __init__(self, cassette: Cassette) -> None:
        self.cassette = cassette
        self.replay, self.record = replay_transport(cassette), record_transport(cassette)
        self.live: list[float] = []
        self.keys: list[str] = []

    def handle_request(self, request: httpx.Request) -> httpx.Response:
        key = request_key(json.loads(request.content))
        self.keys.append(key)
        if self.cassette.get(key):
            return self.replay.handle_request(request)
        response = self.record.handle_request(request)
        usage = (json.loads(response.content) or {}).get("usage") or {}
        self.live.append(float(usage.get("cost") or 0.0))
        print(f"  live request {len(self.live)}: ${self.live[-1]:.6f}, total ${sum(self.live):.6f}")
        return response


async def _no_blender(spec, glb=None, preview=None, timeout_s=120.0):
    """The scene's files are placeholders: the recording needs the run, not the model."""
    for path in (glb, preview):
        if path:
            path.write_bytes(b"placeholder")


def main() -> None:
    settings = require_record_mode()
    args = sys.argv[1:]
    keys_file = None
    extra = "--extra" in args
    args = [a for a in args if a != "--extra"]
    if "--keys" in args:
        i = args.index("--keys")
        keys_file, args = Path(args[i + 1]), args[:i] + args[i + 2 :]
    name, before = args[0], float(args[1])
    cap = float(args[2]) if len(args) > 2 else 0.15
    request_worst = max(
        load_reserve(), price_of(settings.model, 3000, MAX_OUTPUT_TOKENS, load_prices())
    )
    round_worst = ROUND_BUDGET_USD + request_worst  # the cap is checked before each request
    keys = (settings.openrouter_api_key, settings.anthropic_api_key)
    cassette = Cassette(settings.recordings_dir, [k.get_secret_value() for k in keys if k])
    transport = OnlyNew(cassette)
    print(
        f"{name}: up to 4 rounds, 2 calls each, at most 6 requests per call; worst case "
        f"${round_worst:.4f} per round; ${before:.4f} spent before, cap ${cap:.2f}"
    )

    def may_start(round_no: int) -> bool:
        total = before + sum(transport.live)
        if total + round_worst > cap:
            print(f"BLOCKED before round {round_no}: ${total:.4f} + ${round_worst:.4f} > ${cap}")
            return False
        return True

    if not may_start(1):
        return
    fix_stage.luna = lambda s: (
        lambda ledger: make_llm(s, ledger=ledger, http_client=httpx.Client(transport=transport))
    )
    scene_stage.build_in_blender_async = _no_blender
    with tempfile.TemporaryDirectory() as tmp:
        update = {"data_dir": Path(tmp), "fix_rounds": "luna"}
        done = fix_run(
            load_map(name),
            settings.model_copy(update=update),
            may_start=may_start,
            say=print,
            extra=extra,
        )
    spent = sum(transport.live)
    print(f"status {done.status} | note: {done.note}")
    print(f"rounds run: {len(done.steps) - 1} | live requests {len(transport.live)} ${spent:.6f}")
    print(f"running total ${before + spent:.6f}")
    if keys_file:
        with keys_file.open("a") as out:
            out.writelines(f"{k}\n" for k in transport.keys)


if __name__ == "__main__":
    main()
