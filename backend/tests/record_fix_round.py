"""Records one proposer call on the paper sample (round 1); paid, so it needs record mode.

Run `MODEL_MODE=record uv run python -m tests.record_fix_round [tool calls, default 1]`. With 1,
a tool turn is followed by the forced answer (`tool_choice="none"`); with 0 the first request is
the forced answer. It prints each request and the cost.
"""

import json
import sys
import tempfile
from pathlib import Path

from app.fixes.answer import RoundLimits
from app.fixes.propose import propose
from app.layout import Layout
from app.llm.cost import ledger_for
from app.rules.base import check
from tests.replay import require_record_mode

FIXTURES = Path(__file__).parent / "fixtures"


def main() -> None:
    settings = require_record_mode()
    tool_calls = int(sys.argv[1]) if len(sys.argv) > 1 else 1
    paper = Layout.model_validate_json((FIXTURES / "paper-sketch.layout.json").read_text())
    report = {"passed": False, "rules": [r.to_dict() for r in check(paper)]}
    playtest = json.loads((FIXTURES / "pipeline" / "playtest.json").read_text())[0]
    with tempfile.TemporaryDirectory() as tmp:
        settings = settings.model_copy(update={"data_dir": Path(tmp)})
        out = propose(
            "record",
            1,
            paper,
            check=report,
            playtest=playtest,
            limits=RoundLimits(tool_calls=tool_calls),
            settings=settings,
        )
        for c in ledger_for("record", settings).store.calls("record"):
            print(c.model, c.prompt_tokens, c.completion_tokens, c.cost_usd, c.error or "")
    print("stopped:", out.stopped, "| tool calls:", out.tool_calls, "| cost:", out.cost_usd)
    print("proposals:", len(out.proposals), "| refusals:", out.refusals, "| notes:", out.notes)


if __name__ == "__main__":
    main()
