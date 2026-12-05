"""Drives a run through every question and checks the stored map only changes on an approval."""

import json
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

from fastapi.testclient import TestClient

from tests.test_api_runs import settle

CARD_KINDS = ("fix_round", "openings")
MAKES_VERSION = {"fix_round": "apply", "openings": "apply_fence"}
Chooser = Callable[[dict[str, Any]], str]


@dataclass
class Trace:
    asked: list[tuple[str, str]] = field(default_factory=list)  # (kind or round kind, answer)
    violations: list[str] = field(default_factory=list)
    approved: int = 0  # cards that were approved, each of which made exactly one version
    unapproved: int = 0  # skip, stop and retry answers, none of which made one
    probes: int = 0  # refused answers (wrong card, old question), none of which changed the map


def card_ids(question: dict[str, Any]) -> list[str]:
    return [o["id"] for o in question["options"]]


def reading_answer(question: dict[str, Any]) -> str:
    if question["kind"] == "letter_wall" or not question["options"]:
        return "skip"  # its answer is JSON; skip keeps nothing
    return question["options"][0]["id"]


def approve_first(question: dict[str, Any]) -> str:
    if question["kind"] not in CARD_KINDS:
        return reading_answer(question)
    singles = [i for i in card_ids(question) if i != "fence_all"]
    return singles[0] if singles else "skip"


def skip_all(question: dict[str, Any]) -> str:
    return "skip"


def retry_then_approve(question: dict[str, Any]) -> str:
    if question["kind"] in CARD_KINDS and question.get("retry"):
        return question["retry"]
    return approve_first(question)


def stop_in(round_no: int) -> Chooser:
    def choose(question: dict[str, Any]) -> str:
        if question.get("round") == round_no and question["kind"] == "fix_round":
            return question["stop"]
        return approve_first(question)

    return choose


def fence_everything(question: dict[str, Any]) -> str:
    if question["kind"] == "openings" and "fence_all" in card_ids(question):
        return "fence_all"
    return approve_first(question)


SCENARIOS: dict[str, Chooser] = {
    "approve the first card": approve_first,
    "skip every question": skip_all,
    "retry a failed round, then approve": retry_then_approve,
    "stop in round 1": stop_in(1),
    "stop in round 2": stop_in(2),
    "fence every opening": fence_everything,
}


def _stored(client: TestClient, run: dict[str, Any]) -> dict[int, str]:
    """Every stored version's layout by number, as JSON text."""
    out = {}
    for v in run["versions"]:
        body = client.get(f"/runs/{run['id']}/layout/{v['version']}")
        out[v["version"]] = json.dumps(body.json(), sort_keys=True)
    return out


def _send(client: TestClient, run: dict[str, Any], interrupt_id: str, answer: str) -> Any:
    return client.post(
        f"/runs/{run['id']}/answer", json={"interrupt_id": interrupt_id, "answer": answer}
    )


def drive(client: TestClient, run_id: str, choose: Chooser) -> Trace:
    trace = Trace()
    run = settle(client, run_id)
    stored: dict[int, str] = {}
    while run["status"] == "waiting":
        question = run["question"]
        kind = question["kind"]
        label = question.get("round_kind") or kind
        cards = {o["id"]: o for o in question["options"]} if kind in CARD_KINDS else {}
        if _stored(client, run) != stored:
            trace.violations.append(f"{label}: the stored map changed while a question waited")
        if kind in CARD_KINDS:  # a proposal is not the map: no card's result is stored yet
            now = json.dumps(run["layout"], sort_keys=True)
            if any(json.dumps(c["after"], sort_keys=True) == now for c in cards.values()):
                trace.violations.append(f"{label}: a card's result is already the stored map")
        trace.probes += _probe(client, run, question, trace, label)

        answer = choose(question)
        trace.asked.append((label, answer))
        response = _send(client, run, question["interrupt_id"], answer)
        if response.status_code != 202:
            trace.violations.append(f"{label}: answer {answer!r} refused: {response.text[:80]}")
            break
        run = settle(client, run_id)
        added = {n: j for n, j in _stored(client, run).items() if n not in stored}
        changed = [n for n, j in _stored(client, run).items() if n in stored and stored[n] != j]
        if changed:
            trace.violations.append(f"{label}: a stored version was rewritten: {changed}")
        new = [v for v in run["versions"] if v["version"] in added]

        if kind in CARD_KINDS and answer in cards:
            trace.approved += 1
            card = cards[answer]
            ok = (
                len(new) == 1
                and new[0]["stage"] == MAKES_VERSION[kind]
                and new[0]["option"] == answer
                and new[0]["note"] == card["label"]
                and json.loads(added[new[0]["version"]]) == card["after"]
            )
            if not ok:
                trace.violations.append(f"{label}: approving {answer} did not store exactly it")
        elif kind in CARD_KINDS:
            trace.unapproved += 1
            if new:
                trace.violations.append(f"{label}: {answer!r} stored {len(new)} new version(s)")
        elif any(v["stage"] != "read" for v in new):  # reading answers only make the first version
            trace.violations.append(f"{label}: a reading answer stored a non-reading version")
        stored = _stored(client, run)

    if run["status"] != "done":
        trace.violations.append(f"the run ended {run['status']}: {run['error']}")
    made = [v for v in run["versions"] if v["stage"] in MAKES_VERSION.values()]
    if len(made) != trace.approved:
        trace.violations.append(f"{len(made)} versions made by fixes, {trace.approved} approvals")
    if any(v["stage"] in ("edit", "drawn") for v in run["versions"]):
        trace.violations.append("a version came from no answer")
    return trace


def _probe(
    client: TestClient, run: dict[str, Any], question: dict[str, Any], trace: Trace, label: str
) -> int:
    """A card that is not offered and an old question are refused and leave the map alone."""
    before = _stored(client, run)
    refused = 0
    for interrupt_id, answer in (
        (question["interrupt_id"], "not-a-card"),
        ("old-question", question.get("skip", "skip")),
    ):
        response = _send(client, run, interrupt_id, answer)
        refused += response.status_code in (409, 422)
        if response.status_code not in (409, 422):
            trace.violations.append(f"{label}: a bad answer got {response.status_code}")
    after = client.get(f"/runs/{run['id']}").json()
    if after["status"] != "waiting" or _stored(client, after) != before:
        trace.violations.append(f"{label}: a refused answer changed the run")
    return refused
