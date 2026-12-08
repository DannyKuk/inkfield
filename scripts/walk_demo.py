"""Clicks every saved path of the demo; fails on any write or any request off its origin.

The demo running (e.g. `DEMO_PORT=3300 docker compose -p demo-check -f docker-compose.demo.yml
-f docker-compose.demo.local.yml up --build`), then:
    uv run --with playwright python scripts/walk_demo.py http://localhost:3300 [shots-dir]
"""

import re
import sys
from pathlib import Path
from urllib.parse import urlparse

from playwright.sync_api import Page, expect, sync_playwright


def shoot(page: Page, out: Path | None, name: str) -> None:
    if not out:
        return
    for scheme in ("light", "dark"):
        page.emulate_media(color_scheme=scheme)
        page.evaluate("d => document.documentElement.classList.toggle('dark', d)", scheme == "dark")
        page.wait_for_timeout(1200)
        page.screenshot(path=out / f"{name}-{scheme}.png")
    page.emulate_media(color_scheme="light")
    page.evaluate("() => document.documentElement.classList.remove('dark')")


def bar(page: Page):
    return page.get_by_role("group", name="Demo steps").last


def walk(page: Page, base: str, sketch: str, card: int | None, out: Path | None) -> None:
    """One path: Next to its branch round, card `card` (0-based) or Skip there, on to its scene."""
    page.goto(f"{base}/runs/{sketch}")
    expect(bar(page)).to_contain_text("The photo the run starts from", timeout=20000)
    seen_round, seen_later = False, False
    for _ in range(80):
        if page.get_by_text("The end of this path").count():
            break
        dialog = page.get_by_role("dialog")
        if dialog.count() and dialog.get_by_role("button", name="Send answer").count():
            if (
                out
                and sketch == "paper"
                and card == 0
                and dialog.get_by_text("outside the map").count()
            ):
                shoot(page, out, "reader-question")
            dialog.get_by_role("button", name="Send answer").click()
        elif (
            dialog.count()
            and dialog.get_by_test_id("fix-card").count()
            + dialog.get_by_role(
                "button", name=re.compile("Skip this round|Keep the openings open")
            ).count()
        ):
            cards = dialog.get_by_test_id("fix-card")
            for i in range(cards.count()):
                cards.nth(i).hover()  # the 3D preview asks for the card's barriers
                page.wait_for_timeout(200)
            branch = "your choice" in bar(page).inner_text()
            if branch:
                if out and card == 0 and not seen_round:
                    shoot(page, out, f"{sketch}-branch")
                seen_round = True
                if card is None:
                    dialog.get_by_role("button", name=re.compile("Skip this round")).click()
                else:
                    cards.nth(card).get_by_role("button", name=re.compile("^Approve")).click()
            else:
                if out and card == 0 and cards.count() > 1 and not seen_later:
                    shoot(page, out, f"{sketch}-later-round")
                    seen_later = True
                enabled = [
                    cards.nth(i).get_by_role("button", name=re.compile("^Approve"))
                    for i in range(cards.count())
                ]
                enabled = [b for b in enabled if b.is_enabled()]
                skip = dialog.get_by_role(
                    "button", name=re.compile("Skip this round|Keep the openings open")
                )
                (enabled[0] if enabled else skip).click()
        else:
            bar(page).get_by_role("button", name="Next").click()
        page.wait_for_timeout(400)
    else:
        raise SystemExit(f"{sketch}: no end after 80 clicks")
    end = page.get_by_role("region", name="3D model")
    expect(page.get_by_text("Scene: built in 3D")).to_be_visible()
    expect(end.get_by_role("button", name=re.compile("Industrial|Desert")).first).to_be_enabled()
    page.wait_for_timeout(3000)  # the themed scene loads
    if out and card == 0:
        shoot(page, out, f"{sketch}-scene")


def extras(page: Page, base: str, out: Path | None) -> None:
    """Watch a round from saved frames, Back from inside a question, the other theme at the end."""
    page.goto(f"{base}/runs/paper#i=5")
    expect(bar(page)).to_contain_text("Playtest:", timeout=20000)
    stages = page.get_by_role("navigation", name="Stages")
    stages.get_by_role("button", name=re.compile("^Playtest")).click()
    page.get_by_role("button", name="Watch a round").click()
    expect(page.get_by_role("region", name="Replay controls")).to_be_visible(timeout=20000)
    page.wait_for_timeout(1500)
    if out:
        shoot(page, out, "watch-a-round")
    page.keyboard.press("Escape")
    page.goto("about:blank")  # a new hash alone does not load the page again
    page.goto(f"{base}/runs/paper#i=2")
    dialog = page.get_by_role("dialog")
    expect(dialog.get_by_role("button", name="Send answer")).to_be_visible(timeout=20000)
    dialog.get_by_role("group", name="Demo steps").get_by_role("button", name="Back").click()
    expect(bar(page)).to_contain_text("step 2 of")
    page.goto("about:blank")
    page.goto(f"{base}/runs/paper#p=option_1&i=14")
    expect(page.get_by_text("The end of this path", exact=True)).to_be_visible(timeout=20000)
    page.get_by_role("region", name="3D model").get_by_role("button", name="Desert").click()
    page.wait_for_timeout(3000)


def main() -> None:
    base = sys.argv[1].rstrip("/")
    out = Path(sys.argv[2]) if len(sys.argv) > 2 else None
    if out:
        out.mkdir(parents=True, exist_ok=True)
    origin = urlparse(base).netloc
    bad: list[str] = []
    glbs: list[tuple[str, int]] = []
    with sync_playwright() as p:
        browser = p.chromium.launch(args=["--use-angle=swiftshader", "--enable-unsafe-swiftshader"])
        page = browser.new_page(viewport={"width": 1440, "height": 900})

        def watch(request) -> None:
            if request.method not in ("GET", "HEAD") or urlparse(request.url).netloc not in (
                origin,
                "",
            ):
                if not request.url.startswith("data:"):
                    bad.append(f"{request.method} {request.url}")

        page.on("request", watch)
        page.on(
            "response",
            lambda r: glbs.append((r.url, r.status)) if r.url.endswith(".glb") else None,
        )
        index = page.request.get(f"{base}/demo/index.json").json()
        page.goto(base)
        expect(page.get_by_role("link", name=re.compile("^Step through")).first).to_be_visible()
        shoot(page, out, "start")
        for sketch in index["sketches"]:
            for at, choice in enumerate(sketch["paths"]):
                card = None if choice == "skip" else at
                walk(page, base, sketch["id"], card, out if card in (0, None) else None)
                print(f"{sketch['id']}/{choice}: ends in its scene", flush=True)
        extras(page, base, out)
        print("watch a round, Back in a question, the second theme: ok", flush=True)
        browser.close()
    failed = [g for g in glbs if g[1] >= 400]
    if bad or failed or not glbs:
        raise SystemExit(f"writes or foreign requests: {bad}; scene files failed: {failed}")
    print(f"no write, no foreign request; {len(glbs)} scene files loaded")


if __name__ == "__main__":
    main()
