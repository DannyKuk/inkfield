"""Records whole fix runs (best card approved each round) on one map; paid, so it needs record mode.

Run `MODEL_MODE=record uv run python -m tests.record_fix_runs <map> <spent so far> [cap]` in
`backend/`, with <map> one of `tests.fix_runs.MAPS`. Requests already recorded are replayed, so a
rerun pays only for new ones. A round starts only if the spend so far plus its worst case stays
within the cap (default $0.15); it prints each live request and the running total.
"""

import json
import sys
import tempfile
from pathlib import Path

import httpx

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

    def handle_request(self, request: httpx.Request) -> httpx.Response:
        if self.cassette.get(request_key(json.loads(request.content))):
            return self.replay.handle_request(request)
        response = self.record.handle_request(request)
        usage = (json.loads(response.content) or {}).get("usage") or {}
        self.live.append(float(usage.get("cost") or 0.0))
        print(f"  live request {len(self.live)}: ${self.live[-1]:.6f}, total ${sum(self.live):.6f}")
        return response


def main() -> None:
    settings = require_record_mode()
    name, before = sys.argv[1], float(sys.argv[2])
    cap = float(sys.argv[3]) if len(sys.argv) > 3 else 0.15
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

    def llm_for(ledger):
        return make_llm(settings, ledger=ledger, http_client=httpx.Client(transport=transport))

    with tempfile.TemporaryDirectory() as tmp:
        steps = fix_run(
            load_map(name),
            f"record-{name}",
            settings.model_copy(update={"data_dir": Path(tmp)}),
            llm_for=llm_for,
            may_start=may_start,
            say=print,
        )
    spent = sum(transport.live)
    print(f"rounds run: {len(steps) - 1} | live requests {len(transport.live)} ${spent:.6f}")
    print(f"running total ${before + spent:.6f}")


if __name__ == "__main__":
    main()
