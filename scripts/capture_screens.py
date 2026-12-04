"""Walks the app (both samples and the draw page) and saves every screen and dialog, light and dark.

Backend with MODEL_MODE=replay FIX_ROUNDS=stub SCENE_DRESSING=off, frontend dev server, then:
    uv run --with playwright python scripts/capture_screens.py <out-dir> [start,whiteboard,digital,draw]
"""

import re
import sys
from pathlib import Path

from playwright.sync_api import Page, sync_playwright

BASE = "http://localhost:3000"
# Stub rounds 3 and 4 are not real errors: round 3 fails on purpose (titled "Sample: ...") and Try again
# gives its cards; round 4 is "no safe change".
TRAY_ANSWERS = ("Try again", "Skip this round", "Keep the openings open")  # when a round has no card to approve


def shoot(page: Page, out: Path, name: str) -> None:
    for scheme in ("light", "dark", "light"):
        page.emulate_media(color_scheme=scheme)
        # The app's own toggle sets this class; setting it directly keeps the saved theme unset.
        page.evaluate("d => document.documentElement.classList.toggle('dark', d)", scheme == "dark")
        page.wait_for_timeout(1500)
        if not (out / f"{name}-{scheme}.png").exists():
            page.screenshot(path=out / f"{name}-{scheme}.png")
            print("saved", name, scheme, flush=True)


def slug(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")[:40]


def answer_tray(page: Page, out: Path, flow: str, seen: set[str]) -> bool:
    """Fix rounds and the Openings step wait in a dialog over the model: save it once, then approve."""
    skip = page.get_by_role("button", name=re.compile("Skip this round|Keep the openings open"))
    if not skip.count():
        return False
    tray = page.get_by_role("region").filter(has=skip)
    title = tray.get_by_role("heading").first.inner_text()
    if slug(title) not in seen:
        seen.add(slug(title))
        shoot(page, out, f"{flow}-{slug(title)}")
        # The page scrolls inside its main area; a second picture from the top of the tray.
        tray.first.evaluate("el => el.scrollIntoView({ block: 'start' })")
        shoot(page, out, f"{flow}-{slug(title)}-tray")
    approve = tray.get_by_role("button", name="Approve", exact=True)
    if approve.count():
        approve.first.click()
        return True
    for name in TRAY_ANSWERS:
        button = tray.get_by_role("button", name=name, exact=True)
        if button.count():
            button.first.click()
            return True
    print("stuck on", title, flush=True)
    return True


def answer_dialog(page: Page, out: Path, flow: str, seen: set[str]) -> bool:
    """A question dialog: save it once, pick a card if it has cards, then Send."""
    dialog = page.get_by_role("dialog")
    if not dialog.count():
        return False
    title = dialog.get_by_role("heading").first.inner_text()
    if slug(title) not in seen:
        seen.add(slug(title))
        shoot(page, out, f"{flow}-{slug(title)}")
    radios = dialog.get_by_role("radio")
    if radios.count():
        radios.first.click()
    send = dialog.get_by_role("button", name="Send answer", exact=True)
    if send.count():
        send.click()
        return True
    print("stuck on", title, flush=True)
    return False


def scene_built(page: Page) -> bool:
    """The run is done when the model can be downloaded, or its look switch is live (Ink has no download)."""
    if page.get_by_role("button", name="Download .glb").count():
        return True
    look = page.get_by_role("button", name="Industrial").or_(page.get_by_role("radio", name="Industrial"))
    return look.count() > 0 and look.first.is_enabled()


def drive(page: Page, out: Path, flow: str) -> None:
    """Answers each question until the scene is built; saves every new one once."""
    seen: set[str] = set()
    for _ in range(40):
        page.wait_for_timeout(1500)
        if scene_built(page):
            page.wait_for_timeout(4000)
            shoot(page, out, f"{flow}-done")
            page.get_by_role("button", name="Edit map").click()
            page.wait_for_timeout(2000)
            shoot(page, out, f"{flow}-editor")
            return
        if not answer_tray(page, out, flow, seen) and not answer_dialog(page, out, flow, seen):
            continue
    print("gave up", flow, flush=True)


def draw(page: Page, out: Path) -> None:
    page.goto(BASE + "/draw")
    page.wait_for_load_state("networkidle")
    shoot(page, out, "draw-blank")
    boxes = [b for b in (el.bounding_box() for el in page.locator("svg").all()) if b]
    box = max(boxes, key=lambda b: b["width"] * b["height"])
    height = min(box["height"], page.viewport_size["height"] - box["y"] - 10)

    def at(fx: float, fy: float) -> tuple[float, float]:
        return box["x"] + box["width"] * fx, box["y"] + height * fy

    page.keyboard.press("w")
    for a, b in (((0.3, 0.2), (0.3, 0.5)), ((0.7, 0.5), (0.7, 0.8))):
        page.mouse.click(*at(*a))
        page.mouse.click(*at(*b))
    for key, spot in (("a", (0.15, 0.5)), ("b", (0.85, 0.5)), ("x", (0.5, 0.5))):
        page.keyboard.press(key)
        page.mouse.click(*at(*spot))
    page.keyboard.press("Escape")
    page.keyboard.press("v")
    shoot(page, out, "draw-drawn")
    page.get_by_role("button", name="Save", exact=True).click()
    page.wait_for_url(re.compile("/runs/"))
    drive(page, out, "draw")


def main() -> None:
    out = Path(sys.argv[1])
    flows = sys.argv[2].split(",") if len(sys.argv) > 2 else ["start", "whiteboard", "digital", "draw"]
    out.mkdir(parents=True, exist_ok=True)
    with sync_playwright() as p:
        # Software WebGL, so the 3D view renders headless.
        browser = p.chromium.launch(args=["--use-angle=swiftshader", "--enable-unsafe-swiftshader"])
        for flow in flows:
            ctx = browser.new_context(viewport={"width": 1440, "height": 900}, color_scheme="light")
            page = ctx.new_page()
            if flow == "start":
                page.goto(BASE)
                shoot(page, out, "start")
            elif flow in ("whiteboard", "digital"):
                page.goto(BASE)
                page.get_by_role("button", name=f"Use the {'tablet' if flow == 'digital' else flow} sketch sample").click()
                page.wait_for_url(re.compile("/runs/"))
                drive(page, out, flow)
            else:
                draw(page, out)
            ctx.close()
        browser.close()


if __name__ == "__main__":
    main()
