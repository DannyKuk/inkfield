"""Letter cutouts as Jev requests; `python -m tests.jev_letters` rebuilds their recordings."""

import hashlib
import json
from pathlib import Path

from app.llm.decision import Choice, Picture, build_request
from app.llm.recording import Cassette
from app.settings import Settings

FIXTURES = Path(__file__).parent / "fixtures"
JEV = FIXTURES / "jev"
SKETCHES = ("digital-sketch", "paper-sketch")


def recorded_sketch(sketch: str) -> dict:
    return json.loads((JEV / f"{sketch}.letters.json").read_text())


def letters_request(sketch: str):
    """(state, questions) of one sketch: the recorded texts, with each cutout padded to 512 px."""
    request = recorded_sketch(sketch)["request"]
    names = iter(c["name"] for c in recorded_sketch(sketch)["cutouts"])
    state = []
    for part in request["state"]:
        if isinstance(part, dict):
            png = Picture.from_bytes((JEV / "cutouts" / f"{next(names)}.png").read_bytes())
            assert hashlib.sha256(png.png).hexdigest() == part["image_sha256"], "padding changed"
            part = png
        state.append(part)
    questions = {
        name: Choice(instructions=q["instructions"], options=q["criteria"])
        for name, q in request["questions"].items()
    }
    return state, questions


def rebuild(settings: Settings | None = None) -> None:
    """Writes the recorded answers as cassette files keyed on the client's own request."""
    folder = (settings or Settings(_env_file=None)).recordings_dir
    for sketch in SKETCHES:
        recorded = recorded_sketch(sketch)
        state, questions = letters_request(sketch)
        body = build_request(recorded["request"]["model"], state, questions)
        Cassette(folder).record(
            "/api/alpha/decisions", body, 200, recorded["response"], recorded["seconds"]
        )


if __name__ == "__main__":
    rebuild()
