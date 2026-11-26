"""Child process of the playtest stage: plays batches, one JSON line per finished batch.

Reads `{"layout", "rounds", "seeds"}` from stdin. It runs in its own process group so the
stage can stop it, and the bots' pool inside it, with one signal.
"""

import json
import sys

from app.bots import run
from app.layout import Layout


def main() -> None:
    job = json.load(sys.stdin)
    layout = Layout.model_validate(job["layout"])
    for seed in job["seeds"]:
        sys.stdout.write(json.dumps(run(layout, job["rounds"], seed).to_dict()) + "\n")
        sys.stdout.flush()


if __name__ == "__main__":
    main()
