# /// script
# requires-python = ">=3.14"
# dependencies = ["httpx==0.28.1"]
# ///
"""SPIKE (#3): drives server.py as real processes and checks pause, resume, restart and SSE.

  uv run check_runtime.py            (writes out/, prints the evidence; exit 1 on a failed check)

1. Start the server, POST /runs, read SSE until the question.
2. A second run whose SSE client hangs up early still reaches the question (background task).
3. SIGKILL the server while run 1 waits. Start a new process on the same SQLite file.
4. GET /runs/{id} and SSE still show the question; POST the answer; SSE streams to "finished".
5. A second answer, a stale interrupt id and a double click get 409; an unknown run 404.
6. Side effects per run: playtest once, approve twice (re-run from the top on resume), apply once.
"""

from __future__ import annotations

import asyncio
import json
import os
import signal
import socket
import subprocess
import sys
import time
from collections import Counter
from pathlib import Path

import httpx

HERE = Path(__file__).parent
OUT = HERE / "out"
DB = OUT / "runs.sqlite"
failures: list[str] = []


def check(ok: bool, what: str) -> None:
    print(f"  [{'ok' if ok else 'FAIL'}] {what}")
    if not ok:
        failures.append(what)


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def start_server(port: int) -> subprocess.Popen:
    proc = subprocess.Popen(
        ["uv", "run", "--quiet", "server.py", "--port", str(port), "--db", str(DB)],
        cwd=HERE,
        start_new_session=True,  # own process group: SIGKILL reaches uv and python
    )
    for _ in range(300):
        try:
            if httpx.get(f"http://127.0.0.1:{port}/health", timeout=0.5).status_code == 200:
                return proc
        except httpx.HTTPError:
            time.sleep(0.1)
    raise RuntimeError("server did not start")


def kill(proc: subprocess.Popen) -> None:
    if proc.poll() is None:
        os.killpg(proc.pid, signal.SIGKILL)
        proc.wait()


async def read_sse(
    client: httpx.AsyncClient, run_id: str, until: frozenset = frozenset(), stop_after: int = 0
) -> list:
    """Collects (event, data) until an event in `until`, `stop_after` events or the stream ends."""
    got, event = [], None
    async with client.stream("GET", f"/runs/{run_id}/events") as r:
        assert r.headers["content-type"].startswith("text/event-stream")
        async for line in r.aiter_lines():
            if line.startswith("event: "):
                event = line[7:]
            elif line.startswith("data: "):
                got.append((event, json.loads(line[6:])))
                if event in until or (stop_after and len(got) >= stop_after):
                    break  # the client hangs up
    return got


def show(events: list) -> str:
    return " -> ".join(
        f"{e}({d.get('status') or d.get('stage') or ''}"
        f"{'' if 'progress' not in d else ' ' + format(d['progress'], '.2f')})"
        for e, d in events
    )


async def wait_status(client: httpx.AsyncClient, run_id: str, want: str) -> dict:
    for _ in range(100):
        body = (await client.get(f"/runs/{run_id}")).json()
        if body["status"] == want:
            return body
        await asyncio.sleep(0.1)
    return body


async def main() -> None:
    OUT.mkdir(exist_ok=True)
    for f in OUT.glob("runs.sqlite*"):
        f.unlink()

    port = free_port()
    base = f"http://127.0.0.1:{port}"
    server = start_server(port)
    pid1 = httpx.get(f"{base}/health").json()["pid"]
    try:
        async with httpx.AsyncClient(base_url=base, timeout=30) as client:
            print("1. start a run, stream until the question")
            run1 = (await client.post("/runs")).json()["id"]
            ev = await read_sse(client, run1, until=frozenset({"question"}))
            print("   SSE:", show(ev))
            check([e for e, _ in ev].count("progress") == 3, "3 progress events streamed live")
            check(ev[-1][0] == "question", "stream ends with the question")
            question = ev[-1][1]["question"]
            print("   question:", json.dumps(question))

            print("2. a client that hangs up early does not stop the run")
            run2 = (await client.post("/runs")).json()["id"]
            early = await read_sse(client, run2, stop_after=2)
            print("   SSE (closed after 2):", show(early))
            body = await wait_status(client, run2, "waiting")
            check(
                body["status"] == "waiting", f"run 2 reached the question anyway ({body['status']})"
            )

        print("3. SIGKILL the server while run 1 waits; start a new process on the same file")
        kill(server)
        server = start_server(port)
        pid2 = httpx.get(f"{base}/health").json()["pid"]
        print(f"   server process {pid1} killed, new process {pid2}")
        check(pid2 != pid1, "a new server process answers")
        async with httpx.AsyncClient(base_url=base, timeout=30) as client:
            body = (await client.get(f"/runs/{run1}")).json()
            print("   GET after restart:", json.dumps({k: body[k] for k in ("status", "next")}))
            check(body["status"] == "waiting", "status after restart is waiting")
            check(
                body.get("question") == question, "same question (and interrupt id) after restart"
            )

            print(
                "4. one SSE stream open across the answer: snapshot, then the resumed run's events"
            )
            ends = frozenset({"finished", "error"})
            reader = asyncio.create_task(read_sse(client, run1, until=ends))
            await asyncio.sleep(0.5)  # the reader is connected and has its snapshot
            r = await client.post(
                f"/runs/{run1}/answer",
                json={"interrupt_id": question["interrupt_id"], "answer": "move spawn B 4 m"},
            )
            check(r.status_code == 202, f"POST /answer accepted ({r.status_code})")
            ev = await reader
            print("   SSE:", show(ev))
            check(ev[0] == ("snapshot", body), "SSE after restart starts with the waiting snapshot")
            check(ev[-1][0] == "finished", "the same stream ends with finished")
            final = (await client.get(f"/runs/{run1}")).json()
            print("   final values:", json.dumps(final["values"]))
            check(final["status"] == "done", "run 1 is done")
            check(
                final["values"].get("approved") == "move spawn B 4 m",
                "the answer reached the graph",
            )

            print("5. answers that must be refused")
            r = await client.post(
                f"/runs/{run1}/answer",
                json={"interrupt_id": question["interrupt_id"], "answer": "x"},
            )
            print("   second answer:", r.status_code, r.json()["detail"])
            check(r.status_code == 409, "a second answer gets 409")
            r = await client.post(
                f"/runs/{run2}/answer", json={"interrupt_id": "old", "answer": "x"}
            )
            print("   stale interrupt id:", r.status_code, r.json()["detail"])
            check(r.status_code == 409, "an answer with a stale interrupt id gets 409")
            q2 = (await client.get(f"/runs/{run2}")).json()["question"]
            twice = {"interrupt_id": q2["interrupt_id"], "answer": "skip"}
            codes = sorted(
                r.status_code
                for r in await asyncio.gather(
                    client.post(f"/runs/{run2}/answer", json=twice),
                    client.post(f"/runs/{run2}/answer", json=twice),
                )
            )
            print("   two answers at once:", codes)
            check(codes == [202, 409], "a double click resumes once")
            await wait_status(client, run2, "done")
            r = await client.get("/runs/nope")
            check(r.status_code == 404, "unknown run gets 404")

        print("6. how often each node really ran (run 1 + run 2)")
        effects = Counter((OUT / "runs.sqlite.effects").read_text().split())
        print("  ", dict(effects))
        check(effects["playtest"] == 2, "playtest once per run, never repeated by the resume")
        check(effects["approve"] == 4, "approve twice per run: it re-runs from the top on resume")
        check(effects["apply"] == 2, "apply once per run (the double click did not resume twice)")
    finally:
        kill(server)

    print("\nRESULT:", "all checks passed" if not failures else f"{len(failures)} failed")
    sys.exit(1 if failures else 0)


if __name__ == "__main__":
    asyncio.run(main())
