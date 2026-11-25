"""THROWAWAY SPIKE (#4) - Jev through langchain-typesafe vs the plain HTTP adapter.

Same 28 letter cutouts as the 2026-11 spike (jev_test.py), same 512 px padding, same batching
(one call per sketch), sent through both clients to OpenRouter's Decisions API.

Run from backend/ so the key comes from app.settings (never printed):
  cd backend && uv run --with langchain-typesafe==0.1.0 --with pillow \
      python ../docs/spikes/2026-11-jev-client/compare.py probe|run|repeat|errors
Cutouts first (written to ../2026-11-sketch3d/out/jev/; samples copied in as the names it expects):
  mkdir -p /tmp/s/sketches && cp docs/samples/digital-sketch.png /tmp/s/sketches/map.png &&
  cp docs/samples/paper-sketch.png /tmp/s/sketches/tua.HEIC && cd /tmp/s &&
  uv run <repo>/docs/spikes/2026-11-sketch3d/jev_crops.py   (28 crops, same as the 2026-11 spike)
Hard cap: stops before a call once the summed cost (from the raw response bodies) is over CAP_USD.
"""

import base64
import hashlib
import io
import json
import statistics
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

import httpx2
from langchain_typesafe import Choice, Noul, TypeSafeClassifier
from PIL import Image

HERE = Path(__file__).parent
REPO = HERE.parents[2]
sys.path.insert(0, str(REPO / "backend"))
from app.settings import get_settings  # noqa: E402 - reads the repo-root .env
CROPS = REPO / "docs/spikes/2026-11-sketch3d/out/jev"
FIXTURES = REPO / "backend/tests/fixtures/jev"
URL = "https://openrouter.ai/api/alpha/decisions"
MODEL = "typesafe/jev-1.14"
CAP_USD = 0.02
SKETCHES = {"map.png": "digital-sketch", "tua.HEIC": "paper-sketch"}  # jev_crops.py names -> docs/samples
TRUTH = {0: "B", 2: "X", 4: "A", 12: "B", 14: "A", 16: "X"}  # everything else is "other" (from jev_test.py)
LETTERS = {
    "A": "the hand-drawn capital letter A (marks team A's spawn)",
    "B": "the hand-drawn capital letter B (marks team B's spawn)",
    "X": "a hand-drawn X or cross (marks the objective)",
    "other": "anything else: a drawn shape (triangle, box), a line, the paper edge, "
    "the desk or background",
}
ABOUT = (
    "Recorded Jev answer (plain HTTP adapter) for the letter cutouts of one sample sketch, "
    "issue #4. Images are not inlined: each is cutouts/<name>.png next to this file (cut "
    "from the sample at box_px = [x, y, w, h] by docs/spikes/2026-11-sketch3d/jev_crops.py), "
    "fitted and padded to a 512x512 PNG before sending; image_sha256 is the hash of the "
    "PNG bytes sent. The response's OpenRouter generation id is left out."
)
spent = 0.0
calls: list[dict] = []


def key() -> str:
    k = get_settings().openrouter_api_key
    if k is None:
        sys.exit("OPENROUTER_API_KEY is not set")
    return k.get_secret_value()


def charge(body: object, label: str, client: str, seconds: float) -> None:
    global spent
    usage = body.get("usage", {}) if isinstance(body, dict) else {}
    cost = float(usage.get("cost") or 0)
    spent += cost
    calls.append({"label": label, "client": client, "seconds": round(seconds, 3), "cost": cost,
                  "input_tokens": usage.get("input_tokens")})
    print(f"  [{client:9s} {label}] {seconds:.2f}s ${cost:.6f} (total ${spent:.6f})")


def check_cap() -> None:
    if spent > CAP_USD:
        sys.exit(f"budget cap ${CAP_USD} reached (spent ${spent:.6f}), stopping")


def png512(path: Path, pad: bool = True) -> bytes:
    im = Image.open(path).convert("RGB")
    if pad:  # same as jev_test.img_part: fit into 512 and pad on the cutout's own background
        im.thumbnail((512, 512))
        sq = Image.new("RGB", (512, 512), im.getpixel((0, 0)))
        sq.paste(im, ((512 - im.width) // 2, (512 - im.height) // 2))
        im = sq
    buf = io.BytesIO()
    im.save(buf, "PNG")
    return buf.getvalue()


# ------------------------------------------------------------ client 1: plain HTTP ----
class JevError(Exception):
    def __init__(self, status: int, body: str):
        super().__init__(f"Jev HTTP {status}")
        self.status, self.body = status, body


def http_decide(state: list, questions: dict, api_key: str, model: str = MODEL,
                timeout: float = 60) -> tuple[dict, float]:
    """The ~40-line adapter: one POST, images as OpenAI-style image_url parts inside state."""
    body = {"model": model, "state": state, "questions": questions}
    req = urllib.request.Request(URL, data=json.dumps(body).encode(), headers={
        "Authorization": f"Bearer {api_key}", "Content-Type": "application/json"})
    t0 = time.perf_counter()
    try:
        raw = json.loads(urllib.request.urlopen(req, timeout=timeout).read())
    except urllib.error.HTTPError as e:
        raise JevError(e.code, e.read().decode()[:500]) from None
    return raw, time.perf_counter() - t0


def http_image(png: bytes) -> dict:
    return {"type": "image_url", "image_url": {"url": "data:image/png;base64," + base64.b64encode(png).decode()}}


# ------------------------------------------------------- client 2: langchain-typesafe ----
class OpenRouterJev(TypeSafeClassifier):
    """The package posts to {base_url}/v1/systemone (TypeSafe's own API, its own key).
    OpenRouter serves the same body at /api/alpha/decisions, so the endpoint is overridden
    here; without this the OpenRouter key would be sent to api.typesafe.ai."""

    @property
    def _endpoint(self) -> str:
        return URL


last_raw: dict = {}


def lc_client(api_key: str, model: str = MODEL, timeout: float = 60) -> OpenRouterJev:
    def keep_raw(response: httpx2.Response) -> None:  # the parsed result drops usage.cost
        response.read()
        try:
            last_raw["body"] = response.json()
        except ValueError:
            last_raw["body"] = response.text
    client = httpx2.Client(timeout=timeout, event_hooks={"response": [keep_raw]})
    return OpenRouterJev(model=model, api_key=api_key, client=client, timeout=timeout)


def lc_image(png: bytes) -> dict:
    return {"type": "image", "base64": base64.b64encode(png).decode(), "mime_type": "image/png"}


# --------------------------------------------------------------------------- tasks ----
def cutouts(sketch: str) -> list[dict]:
    idx = json.loads((CROPS / "crops.json").read_text())
    return [{"k": k, **c, "truth": TRUTH.get(k, "other")} for k, c in enumerate(idx) if c["sketch"] == sketch]


def letters_request(items: list[dict], image) -> tuple[list, dict]:
    state: list = ["Small cutouts from a hand-drawn game map. Each cutout is labelled before its image."]
    qs = {}
    for c in items:
        state += [f"Cutout {c['name']}:", image(png512(CROPS / f"{c['name']}.png"))]
        qs[c["name"]] = {"type": "choice", "instructions": f"What does cutout {c['name']} show?", "criteria": LETTERS}
    return state, qs


def run_http(sketch: str, api_key: str) -> tuple[dict, dict]:
    check_cap()
    state, qs = letters_request(cutouts(sketch), http_image)
    raw, sec = http_decide(state, qs, api_key)
    charge(raw, sketch, "http", sec)
    return {n: (a.get("choice"), a.get("probabilities", {}).get(a.get("choice"), 0)) for n, a in raw["answers"].items()}, raw


def run_lc(sketch: str, clf: OpenRouterJev) -> tuple[dict, dict]:
    check_cap()
    state, qs = letters_request(cutouts(sketch), lc_image)
    questions = {n: Choice(instructions=q["instructions"], criteria=q["criteria"]) for n, q in qs.items()}
    t0 = time.perf_counter()
    res = clf.invoke({"state": state, "questions": questions})
    sec = time.perf_counter() - t0
    charge(last_raw.get("body"), sketch, "langchain", sec)
    return {n: (a.choice, a.probabilities.get(a.choice, 0)) for n, a in res.answers.items()}, last_raw["body"]


def score(sketch: str, answers: dict) -> int:
    return sum(answers.get(c["name"], (None,))[0] == c["truth"] for c in cutouts(sketch))


def probe() -> None:
    """One cheap noul call through langchain-typesafe: does it reach Jev on OpenRouter at all?"""
    clf = lc_client(key())
    img = lc_image(png512(CROPS / "map_00.png"))
    t0 = time.perf_counter()
    try:
        res = clf.invoke({"state": ["Cutout:", img], "questions": {"q": Noul(instructions="Does the cutout show a letter?")}})
        print("OK", res.model, res.answers, res.usage)
    except Exception as e:  # noqa: BLE001 - a spike: every outcome is a finding
        print("FAILED", type(e).__name__, e, "| body:", str(getattr(e, "body", ""))[:400])
    charge(last_raw.get("body"), "probe", "langchain", time.perf_counter() - t0)
    print("raw response keys:", list(last_raw["body"]) if isinstance(last_raw.get("body"), dict) else last_raw.get("body"))
    if isinstance(last_raw.get("body"), dict):
        print("raw usage:", last_raw["body"].get("usage"))
    (HERE / "probe.json").write_text(json.dumps({"calls": calls, "spent_usd": round(spent, 6)}, indent=1) + "\n")


def record_fixture(sketch: str, raw: dict, seconds: float) -> None:
    items = cutouts(sketch)
    state, qs = letters_request(items, lambda png: {"image_sha256": hashlib.sha256(png).hexdigest()})
    name = SKETCHES[sketch]
    fixture = {
        "about": ABOUT,
        "recorded": time.strftime("%Y-%m-%d"),
        "endpoint": "POST " + URL,
        "client": "plain HTTP adapter",
        "seconds": round(seconds, 3),
        "sample": f"docs/samples/{name}.png",
        "cutouts": [{"name": c["name"], "box_px": c["box"], "truth": c["truth"]} for c in items],
        "request": {"model": MODEL, "state": state, "questions": qs},
        "response": {k: v for k, v in raw.items() if k != "id"},  # id: account-linked request id
    }
    FIXTURES.mkdir(parents=True, exist_ok=True)
    (FIXTURES / f"{name}.letters.json").write_text(json.dumps(fixture, indent=1) + "\n")


def run(rounds: int = 3) -> None:
    api_key = key()
    clf = lc_client(api_key)
    rows = []
    for r in range(rounds):
        for sketch in SKETCHES:
            order = ("http", "langchain") if r % 2 == 0 else ("langchain", "http")
            for client in order:
                if client == "http":
                    ans, raw = run_http(sketch, api_key)
                    if r == 0:
                        record_fixture(sketch, raw, calls[-1]["seconds"])
                else:
                    ans, raw = run_lc(sketch, clf)
                rows.append({"round": r, "sketch": sketch, "client": client, "right": score(sketch, ans),
                             "n": len(cutouts(sketch)), "seconds": calls[-1]["seconds"], "cost": calls[-1]["cost"],
                             "model": raw.get("model"), "answers": ans})
    for client in ("http", "langchain"):
        mine = [x for x in rows if x["client"] == client]
        for sketch in SKETCHES:
            s = [x for x in mine if x["sketch"] == sketch]
            print(f"{client:9s} {sketch:9s} right {[x['right'] for x in s]}/{s[0]['n']}  "
                  f"seconds {[x['seconds'] for x in s]} median {statistics.median(x['seconds'] for x in s):.2f}")
    same = all(a["answers"] == b["answers"] for a in rows for b in rows if a["sketch"] == b["sketch"])
    choices_same = all({n: v[0] for n, v in a["answers"].items()} == {n: v[0] for n, v in b["answers"].items()}
                       for a in rows for b in rows if a["sketch"] == b["sketch"])
    print(f"identical answers+probabilities across all runs and clients: {same}; identical choices: {choices_same}")
    out = {"rows": rows, "calls": calls, "spent_usd": round(spent, 6),
           "identical_probabilities": same, "identical_choices": choices_same}
    (HERE / "results.json").write_text(json.dumps(out, indent=1) + "\n")
    print(f"\nJev spend: ${spent:.6f} over {len(calls)} calls")


def repeat(rounds: int = 3) -> None:
    """Paper sketch only, more rounds: is a bad call the client's doing or the service's?"""
    api_key = key()
    clf = lc_client(api_key)
    rows = []
    for r in range(rounds):
        for client in (("http", "langchain") if r % 2 == 0 else ("langchain", "http")):
            ans, _ = run_http("tua.HEIC", api_key) if client == "http" else run_lc("tua.HEIC", clf)
            low = sorted(n for n, (_, p) in ans.items() if p < 0.8)
            rows.append({"round": r, "client": client, "right": score("tua.HEIC", ans), "low_p": low,
                         "seconds": calls[-1]["seconds"], "answers": ans})
            print(f"   {client}: {rows[-1]['right']}/23, p<0.8: {low}")
    (HERE / "results-repeat.json").write_text(json.dumps({"rows": rows, "calls": calls, "spent_usd": round(spent, 6)}, indent=1) + "\n")
    print(f"\nJev spend: ${spent:.6f} over {len(calls)} calls")


def errors() -> None:
    """Failure cases through both clients. Rejected requests should cost nothing; checked via usage."""
    api_key = key()
    img_ok, img_small = png512(CROPS / "map_00.png"), png512(CROPS / "map_00.png", pad=False)  # 160 px wide
    noul = {"q": {"type": "noul", "instructions": "Does the cutout show a letter?"}}
    cases = [("bad key", "sk-or-v1-FAKE0000", MODEL, img_ok, 60),
             ("unknown model", api_key, "typesafe/jev-0.0-nope", img_ok, 60),
             ("small image 160 px", api_key, MODEL, img_small, 60),
             ("timeout 1 ms", api_key, MODEL, img_ok, 0.001)]
    report = []
    for label, k, model, png, timeout in cases:
        for client in ("http", "langchain"):
            check_cap()
            last_raw.clear()
            t0 = time.perf_counter()
            try:
                if client == "http":
                    raw, _ = http_decide(["Cutout:", http_image(png)], noul, k, model, timeout)
                else:
                    clf = lc_client(k, model, timeout)
                    clf.invoke({"state": ["Cutout:", lc_image(png)], "questions": {"q": Noul(instructions=noul["q"]["instructions"])}})
                    raw = last_raw.get("body")
                outcome = "no error"
            except Exception as e:  # noqa: BLE001
                raw = last_raw.get("body")
                body = getattr(e, "body", None)
                outcome = f"{type(e).__name__}: {e}" + (f" | body: {str(body)[:200]}" if body else "")
            charge(raw if isinstance(raw, dict) else {}, label, client, time.perf_counter() - t0)
            print(f"   -> {outcome}")
            report.append({"case": label, "client": client, "outcome": outcome})
    # A malformed question: does either client stop it before the network?
    try:
        Choice(instructions="Which?", criteria="not a mapping")
        print("langchain: malformed Choice accepted locally")
    except Exception as e:  # noqa: BLE001
        print(f"langchain: malformed Choice rejected locally: {type(e).__name__}")
        report.append({"case": "malformed question", "client": "langchain", "outcome": f"local {type(e).__name__}"})
    (HERE / "errors.json").write_text(json.dumps({"cases": report, "spent_usd": round(spent, 6)}, indent=1) + "\n")
    print(f"\nJev spend: ${spent:.6f} over {len(calls)} calls")


if __name__ == "__main__":
    {"probe": probe, "run": run, "repeat": repeat, "errors": errors}[sys.argv[1] if len(sys.argv) > 1 else "probe"]()
