"""Records Jev's answers for both samples' cutouts.

Run `MODEL_MODE=record uv run python -m tests.record_markers [name ...]` (default: the two first
samples); it prints the calls and their cost.
"""

import sys
import tempfile
from pathlib import Path

from app.llm.cost import CallStore, RunLedger
from app.llm.decision import DecisionClient
from app.reader import load_image, read_sketch
from app.reader.markers import ask_letters
from tests.replay import require_record_mode

SAMPLES = Path(__file__).resolve().parents[2] / "docs" / "samples"


def main() -> None:
    settings = require_record_mode()
    with tempfile.TemporaryDirectory() as tmp:
        store = CallStore(Path(tmp) / "calls.sqlite")
        client = DecisionClient(settings, ledger=RunLedger(store, "record", 0.05))
        for name in sys.argv[1:] or ("digital-sketch", "paper-sketch"):
            letters = ask_letters(read_sketch(load_image(SAMPLES / f"{name}.png")), client)
            print(name, [letter.label for letter in letters])
        calls = store.calls("record")
        print(len(calls), "calls, cost", sum(c.cost_usd or 0 for c in calls))


if __name__ == "__main__":
    main()
