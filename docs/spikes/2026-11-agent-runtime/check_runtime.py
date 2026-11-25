# /// script
# requires-python = ">=3.14"
# dependencies = ["httpx==0.28.1"]
# ///
"""SPIKE (#3): drives server.py as real processes and checks pause, resume, restart and SSE.

  uv run check_runtime.py            (writes out/, prints the evidence; exit 1 on a failed check)

1. Start the server, POST /runs, read SSE until the round 1 question.
2. A second run whose SSE client hangs up early still reaches the question (background task).
3. SIGKILL the server while run 1 waits. Start a new process on the same SQLite file.
4. GET and SSE still show the question; answer; the same stream shows round 2 up to its question.
5. SIGKILL between the rounds; the round 1 id gets 409; answer round 2; SSE to "finished".
6. An answer to a finished run and a double click get 409; an unknown run 404.
7. Side effects per round: playtest once, approve twice (re-run on resume), apply once.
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
    pids = [httpx.get(f"{base}/health").json()["pid"]]

    def restart() -> None:
        nonlocal server
        kill(server)
        server = start_server(port)
        pids.append(httpx.get(f"{base}/health").json()["pid"])
        print(f"   server process {pids[-2]} killed, new process {pids[-1]}")
        check(pids[-1] != pids[-2], "a new server process answers")

    def client() -> httpx.AsyncClient:
        return httpx.AsyncClient(base_url=base, timeout=30)

    def answer(run_id: str, interrupt_id: str, text: str):
        return c.post(f"/runs/{run_id}/answer", json={"interrupt_id": interrupt_id, "answer": text})

    ends = frozenset({"finished", "error"})
    try:
        async with client() as c:
            print("1. start a run, stream until the round 1 question")
            run1 = (await c.post("/runs")).json()["id"]
            ev = await read_sse(c, run1, until=frozenset({"question"}))
            print("   SSE:", show(ev))
            check([e for e, _ in ev].count("progress") == 3, "3 progress events streamed live")
            check(ev[-1][0] == "question", "stream ends with the question")
            q1 = ev[-1][1]["question"]
            print("   question:", json.dumps(q1))

            print("2. a client that hangs up early does not stop the run")
            run2 = (await c.post("/runs")).json()["id"]
            early = await read_sse(c, run2, stop_after=2)
            print("   SSE (closed after 2):", show(early))
            body = await wait_status(c, run2, "waiting")
            check(
                body["status"] == "waiting", f"run 2 reached the question anyway ({body['status']})"
            )

        print("3. SIGKILL the server while run 1 waits in round 1; new process, same file")
        restart()
        async with client() as c:
            body = (await c.get(f"/runs/{run1}")).json()
            print("   GET after restart:", json.dumps({k: body[k] for k in ("status", "next")}))
            check(body["status"] == "waiting", "status after restart is waiting")
            check(body.get("question") == q1, "same question (and interrupt id) after restart")

            print("4. one SSE stream across the answer: round 1 resumes, round 2 plays and asks")
            reader = asyncio.create_task(read_sse(c, run1, until=frozenset({"question"} | ends)))
            await asyncio.sleep(0.5)  # the reader is connected and has its snapshot
            r = await answer(run1, q1["interrupt_id"], "round 1: move spawn B 4 m")
            check(r.status_code == 202, f"POST /answer accepted ({r.status_code})")
            ev = await reader
            print("   SSE:", show(ev))
            check(ev[0] == ("snapshot", body), "the stream starts with the waiting snapshot")
            check(ev[-1][0] == "question", "the same stream ends with the round 2 question")
            q2 = ev[-1][1]["question"]
            print("   question:", json.dumps(q2))
            check(
                q2["round"] == 2 and q2["interrupt_id"] != q1["interrupt_id"], "new id in round 2"
            )

        print("5. SIGKILL between the rounds (run 1 waits in round 2); new process")
        restart()
        async with client() as c:
            body = (await c.get(f"/runs/{run1}")).json()
            check(body.get("question") == q2, "round 2 question (and id) after the restart")
            r = await answer(run1, q1["interrupt_id"], "x")
            print("   answer with the round 1 id:", r.status_code, r.json()["detail"])
            check(r.status_code == 409, "an answer to the earlier round's question gets 409")
            reader = asyncio.create_task(read_sse(c, run1, until=ends))
            await asyncio.sleep(0.5)
            r = await answer(run1, q2["interrupt_id"], "round 2: move X")
            check(r.status_code == 202, f"round 2 answer accepted ({r.status_code})")
            ev = await reader
            print("   SSE:", show(ev))
            check(ev[-1][0] == "finished", "the stream ends with finished")
            final = (await c.get(f"/runs/{run1}")).json()
            print("   final values:", json.dumps(final["values"]))
            check(final["status"] == "done", "run 1 is done")
            want = ["round 1: move spawn B 4 m", "round 2: move X"]
            check(final["values"].get("approved") == want, "both answers reached the graph")

            print("6. answers that must be refused")
            r = await answer(run1, q2["interrupt_id"], "x")
            print("   answer to a finished run:", r.status_code, r.json()["detail"])
            check(r.status_code == 409, "an answer to a finished run gets 409")
            q = (await c.get(f"/runs/{run2}")).json()["question"]
            results = await asyncio.gather(
                answer(run2, q["interrupt_id"], "skip"), answer(run2, q["interrupt_id"], "skip")
            )
            codes = sorted(r.status_code for r in results)
            print("   two answers at once (same process):", codes)
            check(codes == [202, 409], "a double click resumes once")
            await wait_status(c, run2, "waiting")  # run 2 is now in round 2
            r = await c.get("/runs/nope")
            check(r.status_code == 404, "unknown run gets 404")

        print("7. how often each node really ran, per run and round")
        lines = (OUT / "runs.sqlite.effects").read_text().split("\n")
        effects = Counter(tuple(x.split()) for x in lines if x)
        for run, name in ((run1, "run 1"), (run2, "run 2")):
            print(
                f"   {name}:",
                {f"{n} r{r}": k for (i, n, r), k in sorted(effects.items()) if i == run},
            )
        check(
            all(effects[(run1, "playtest", r)] == 1 for r in "12"),
            "playtest once per round, never repeated by a resume or restart",
        )
        check(
            all(effects[(run1, "approve", r)] == 2 for r in "12"),
            "approve twice per round: it re-runs from the top on resume",
        )
        check(all(effects[(run1, "apply", r)] == 1 for r in "12"), "apply once per round")
        check(effects[(run2, "apply", "1")] == 1, "run 2: the double click applied once")
    finally:
        kill(server)

    print("\nRESULT:", "all checks passed" if not failures else f"{len(failures)} failed")
    sys.exit(1 if failures else 0)


if __name__ == "__main__":
    asyncio.run(main())
