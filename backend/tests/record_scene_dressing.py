"""Records the scene dressing of both samples; paid, so it needs record mode.

Run `MODEL_MODE=record uv run python -m tests.record_scene_dressing [sample ...]` (default both:
digital, paper). It prints each request's cost and the kept and refused props.
"""

import sys
import tempfile
from collections import Counter
from pathlib import Path

from app.layout import Layout
from app.llm.cost import ledger_for
from app.scene.dressing import dress
from app.settings import Settings
from tests.replay import require_record_mode

FIXTURES = Path(__file__).parent / "fixtures"
SAMPLES = {"digital": "digital-sketch", "paper": "paper-sketch"}


def sample(name: str) -> Layout:
    return Layout.model_validate_json((FIXTURES / f"{SAMPLES[name]}.layout.json").read_text())


def dress_sample(name: str, settings: Settings):
    """The dressing of one sample, as the recording and its replay test run it."""
    return dress(f"dress-{name}", sample(name), settings=settings)


def main() -> None:
    settings = require_record_mode()
    with tempfile.TemporaryDirectory() as tmp:
        settings = settings.model_copy(update={"data_dir": Path(tmp)})
        for name in sys.argv[1:] or list(SAMPLES):
            out = dress_sample(name, settings)
            run_id = f"dress-{name}"
            for c in ledger_for(run_id, settings).store.calls(run_id):
                print(name, c.model, c.prompt_tokens, c.completion_tokens, c.cost_usd, c.error)
            print(name, "stopped:", out.stopped, "| requests:", out.model_calls)
            print(name, "cost:", out.cost_usd, "| notes:", out.notes)
            print(name, "kept:", Counter(p["name"] for p in out.props))
            print(name, "refused:", Counter(r["reason"] for r in out.refused))


if __name__ == "__main__":
    main()
