"""Record the VisitLens demo video: real clicks in the real app, framed as a laptop and a phone.

Needs the frontend on http://localhost:3000 (cd frontend && npm start) with data/raw/ set up. No API, no model calls:
the Becker visit is the frontend's labelled "Recorded sample" and its "Simulate visit" replay.

    uv run --no-project --with playwright python record.py [out_dir]

Writes <out_dir>/frames/*.jpg (Chrome screencast frames), frames.json (frame times) and events.json (clicks,
transitions, narration cues: what mix.py needs for the sound). build.py turns them into the MP4.
"""
from __future__ import annotations

import asyncio
import base64
import json
import os
import sys
import time
import wave
from pathlib import Path

from playwright.async_api import FrameLocator, Locator, Page, async_playwright

HERE = Path(__file__).resolve().parent
APP = os.environ.get("VISITLENS_URL", "http://localhost:3000")
NARRATION = json.loads((HERE / "narration.json").read_text(encoding="utf-8"))
WORDS_PER_SECOND = 2.5
# Where each device shows the app on the 1920x1080 stage (x0, y0, x1, y1), from stage.html.
LAPTOP_SCREEN = (280, 58, 1640, 908)
PHONE_SCREEN = (344, 76, 765, 988)  # pacing estimate when a narration line has no audio yet


def chromium_path() -> str | None:
    """Use an already downloaded Playwright Chromium if there is one; else Playwright picks its own."""
    root = Path(os.environ.get("LOCALAPPDATA", "")) / "ms-playwright"
    found = sorted(root.glob("chromium-*/chrome-win64/chrome.exe"))
    return str(found[-1]) if found else None


def line_seconds(key: str) -> float:
    """How long a narration line lasts: the real audio if narration.py made it, else an estimate."""
    audio = HERE / "audio" / "narration" / f"{key}.wav"
    if audio.exists():
        with wave.open(str(audio)) as w:  # count the real data: streamed WAV headers can carry a dummy length
            data = w.readframes(w.getnframes())
            return len(data) / (w.getframerate() * w.getnchannels() * w.getsampwidth())
    return len(NARRATION[key].split()) / WORDS_PER_SECOND


class Director:
    """Holds the page, the event log and the narration clock."""

    def __init__(self, page: Page, out: Path):
        self.page = page
        self.out = out
        self.events: list[dict] = []
        self.speech_ends = 0.0
        self.screen = LAPTOP_SCREEN  # the visible app area on the stage, for scrolling targets into view

    def event(self, kind: str, **data) -> None:
        self.events.append({"t": time.time(), "kind": kind, **data})

    async def js(self, code: str, *args):
        return await self.page.evaluate(code, *args)

    async def pause(self, seconds: float) -> None:
        await self.page.wait_for_timeout(int(seconds * 1000))

    async def say(self, key: str) -> None:
        """Start a narration line now; hold() later waits until it is finished."""
        self.event("narration", key=key)
        self.speech_ends = time.time() + line_seconds(key)

    async def hold(self, extra: float = 0.6) -> None:
        left = self.speech_ends + extra - time.time()
        if left > 0:
            await self.pause(left)

    async def whoosh(self) -> None:
        self.event("whoosh")

    async def box(self, target: Locator) -> dict:
        try:
            await target.wait_for(state="visible", timeout=15000)
        except Exception:
            await self.page.screenshot(path=str(self.out / "failed-step.png"))
            raise
        return await target.bounding_box()

    async def in_view(self, target: Locator) -> dict:
        """Scroll the target into the visible part of the device screen if it is not there yet."""
        b = await self.box(target)
        x0, y0, x1, y1 = self.screen
        if b["y"] < y0 + 70 or b["y"] + b["height"] > y1 - 20:
            await target.evaluate("el => el.scrollIntoView({ behavior: 'smooth', block: 'center' })")
            await self.pause(1.0)
            b = await self.box(target)
        return b

    async def point_at(self, target: Locator, glide_ms: int = 800) -> tuple[float, float]:
        b = await self.in_view(target)
        x, y = b["x"] + b["width"] / 2, b["y"] + b["height"] / 2
        await self.js("([x, y, ms]) => stage.cursorTo(x, y, ms)", [x, y, glide_ms])
        await self.page.mouse.move(x, y)
        return x, y

    async def click(self, target: Locator, glide_ms: int = 800, finger: bool = False, settle: float = 0.25) -> None:
        """Glide the visible cursor to the target, then really click it (the click lands in the app's iframe)."""
        x, y = await self.point_at(target, glide_ms)
        await self.pause(settle)
        self.event("tap" if finger else "click")
        await self.js("([x, y, f]) => stage.ripple(x, y, f)", [x, y, finger])
        await self.page.mouse.click(x, y)

    async def ring(self, target: Locator | None) -> None:
        await self.js("b => stage.ring(b)", await self.box(target) if target else None)

    async def zoom_to(self, target: Locator, scale: float) -> None:
        b = await self.box(target)
        await self.js("([x, y, s]) => stage.camera(x, y, s)", [b["x"] + b["width"] / 2, b["y"] + b["height"] / 2, scale])
        await self.pause(1.2)

    async def zoom_reset(self) -> None:
        await self.js("stage.camera(0)")
        await self.pause(1.2)

    async def scroll_to(self, frame: FrameLocator, target: Locator, block: str = "center") -> None:
        await target.evaluate("(el, block) => el.scrollIntoView({ behavior: 'smooth', block })", block)
        await self.pause(1.1)

    async def caption(self, kicker: str | None, text: str | None) -> None:
        await self.js("([k, t]) => stage.caption(k, t)", [kicker, text])


async def record(out: Path) -> None:
    frames_dir = out / "frames"
    frames_dir.mkdir(parents=True, exist_ok=True)
    for old in frames_dir.glob("*.jpg"):
        old.unlink()
    frames: list[list] = []

    async with async_playwright() as p:
        browser = await p.chromium.launch(executable_path=chromium_path())
        context = await browser.new_context(viewport={"width": 1920, "height": 1080}, device_scale_factor=1)
        page = await context.new_page()
        await page.route("**/__stage/stage.html", lambda r: r.fulfill(path=str(HERE / "stage.html"), content_type="text/html"))
        await page.goto(f"{APP}/__stage/stage.html")
        d = Director(page, out)
        lap, mob = page.frame_locator("#lap"), page.frame_locator("#mob")

        # Load both devices before the camera rolls; the opening card hides them.
        await d.js("stage.card('title', {tag: 'From a home visit to a ready Reonic checklist, with proof for every answer.', small: 'Site Visit Copilot · CSEE × OpenAI Hackathon Munich 2026 · Reonic track'})")
        await d.js(f"stage.load('lap', '{APP}/')")
        await d.js(f"stage.load('mob', '{APP}/')")
        await d.pause(3)
        await d.js("stage.card(null)")
        await d.pause(0.8)

        # Start the screencast. Chrome sends a frame whenever the picture changes; we keep its timestamp.
        cdp = await context.new_cdp_session(page)

        def on_frame(params: dict) -> None:
            path = frames_dir / f"{len(frames):06d}.jpg"
            path.write_bytes(base64.b64decode(params["data"]))
            frames.append([params["metadata"]["timestamp"], path.name])
            asyncio.ensure_future(cdp.send("Page.screencastFrameAck", {"sessionId": params["sessionId"]}))

        cdp.on("Page.screencastFrame", on_frame)
        await cdp.send("Page.startScreencast", {"format": "jpeg", "quality": 92, "maxWidth": 1920, "maxHeight": 1080})
        d.event("start")

        # 0 Title card.
        await d.js("stage.card('title', {tag: 'From a home visit to a ready Reonic checklist, with proof for every answer.', small: 'Site Visit Copilot · CSEE × OpenAI Hackathon Munich 2026 · Reonic track'})")
        await d.pause(1.0)
        await d.say("title")
        await d.hold(1.2)

        # 1 The problem.
        await d.whoosh()
        await d.js("""stage.card('problem', {title: 'After every site visit…', answer: 'Details like an old meter cabinet slip through. <b>VisitLens catches them.</b>',
            tiles: [{icon: '📷', head: 'Unsorted photos', text: 'Meaningless file names, nothing labelled.'},
                    {icon: '💬', head: 'A long conversation', text: 'Wishes, meter numbers and corrections, all spoken.'},
                    {icon: '📋', head: '46 checklist items', text: 'Filled in by hand, afterwards.'}]})""")
        await d.pause(0.5)
        await d.say("problem")
        await d.hold(1.0)

        # 2 The board, on the laptop.
        await d.whoosh()
        await d.js("stage.card(null); stage.show('laptop'); stage.chip('Laptop', 'planner view')")
        await d.pause(1.0)
        await d.caption("The visits board", "Every visit, its progress, and what still needs a human")
        await d.say("board")
        await d.js("stage.cursorJump(1500, 1150); stage.cursorShow(true)")
        await d.point_at(lap.get_by_text("Answers filled by the copilot"), 1000)
        await d.pause(0.8)
        await d.point_at(lap.get_by_text("Open issues").first, 700)
        await d.pause(0.6)
        await d.hold(-1.2)
        await d.click(lap.get_by_text("Becker residence").first, 900)
        await page.wait_for_function("document.querySelector('#lap').contentWindow.location.pathname.startsWith('/visits/')")
        await d.pause(2.2)

        # 3 The copilot fills the checklist (recorded sample replay).
        await d.caption("Recorded sample run", "The agents read the conversation and the photos, area by area")
        await d.say("simulate")
        simulate = lap.get_by_role("button", name="Simulate visit")
        await d.ring(simulate)
        await d.pause(0.9)
        await d.ring(None)
        await d.click(simulate, 700)
        await d.pause(0.6)
        await d.js("stage.cursorShow(false)")
        await d.js("stage.camera(960, 600, 1.16)")
        last = ""
        deadline = time.time() + 60
        while time.time() < deadline:
            # The replay bar: "Simulating · step 4 of 10" / "Simulation finished", then <strong>agent</strong> message.
            source, agent, message = await lap.locator("#replay").evaluate("""(el) => {
                const msg = el.querySelector('.replay-message'), strong = msg.querySelector('strong');
                return [el.querySelector('.replay-source-text').textContent.trim(), strong ? strong.textContent.trim() : '',
                        msg.textContent.replace(strong ? strong.textContent : '', '').trim()];
            }""")
            if source != last and ("Simulating" in source or "Simulation finished" in source):
                last = source
                finished = "Simulation finished" in source
                step = "Step 10 of 10" if finished else source.split("·")[-1].strip().capitalize()
                d.event("step")
                await d.caption(f"{step} · {agent}", message)
                if finished:
                    break
            await d.pause(0.25)
        await d.pause(2.5)
        await d.hold(0.3)
        await d.js("stage.camera(0)")
        await d.pause(1.0)

        # 4 Evidence: the installer's sentence and the photo.
        await d.caption("Evidence for every answer", "The installer's own words, with the timestamp, next to the photo")
        await d.js("stage.cursorShow(true)")
        meter = lap.locator("#area-list button").filter(has_text="Meter cabinet").first
        await d.click(meter, 900)
        await d.pause(1.2)
        await d.say("evidence")
        evidence = lap.get_by_role("button", name="View evidence")
        await d.zoom_to(lap.locator("#area-detail blockquote").first, 1.5)
        await d.hold(-3.0)
        await d.zoom_reset()
        await d.click(evidence, 800)
        await d.pause(1.4)
        await d.zoom_reset()
        await d.zoom_to(lap.locator("#evidence-dialog"), 1.25)
        await d.hold(-0.5)
        await d.zoom_reset()
        await d.caption("Evidence for every answer", "One click opens the conversation at that very line")
        await d.click(lap.get_by_text("Open in transcript").first, 700)
        await d.pause(3.2)
        await page.keyboard.press("Escape")
        await d.pause(0.5)
        if await lap.locator("dialog[open]").count():
            await page.keyboard.press("Escape")
        await d.pause(0.8)

        # 5 A conflict, settled by the planner in one click.
        await d.caption("Conflicts stay visible", "Drone 28° vs. installer's guess 25°: the planner decides")
        await d.say("conflict")
        use_drone = lap.get_by_role("button", name="Use 28° by drone")
        await d.scroll_to(lap, use_drone)
        conflict_box = use_drone.locator("xpath=ancestor::li[1]")
        await d.zoom_to(conflict_box, 1.55)
        await d.ring(conflict_box)
        await d.hold(-4.0)
        await d.ring(None)
        await d.click(use_drone, 800)
        d.event("resolved")
        await d.pause(1.6)
        await d.zoom_reset()
        await d.scroll_to(lap, lap.locator("#checklist-title"), "start")
        await d.ring(lap.locator("#checklist-title").locator("xpath=.."))
        await d.caption("Conflicts stay visible", "One less issue to resolve: 30 of 46 answered")
        await d.hold(0.8)
        await d.ring(None)

        # 6 Details: every answer with its source, photos in their slots.
        await d.caption("Full details per area", "Answers with sources, photos in their checklist slots")
        await d.say("details")
        details = lap.locator('#checklist a[data-detail="meter"]').filter(has_text="See all details").first
        await d.scroll_to(lap, details)
        await d.click(details, 900)
        await d.pause(1.5)
        panel = lap.locator("#detail-panel")
        await d.zoom_to(panel, 1.15)
        await panel.evaluate("el => { const s = [el, ...el.querySelectorAll('*')].find((n) => n.scrollHeight > n.clientHeight + 40 && getComputedStyle(n).overflowY !== 'visible'); if (s) s.scrollTo({ top: s.scrollHeight * 0.45, behavior: 'smooth' }); }")
        await d.pause(2.5)
        await d.hold(0.5)
        await d.zoom_reset()
        await page.keyboard.press("Escape")
        await d.pause(0.6)

        # 7 The phone on site.
        await d.js(f"stage.load('mob', '{APP}/visits/becker')")
        await d.js("stage.cursorShow(false)")
        await d.whoosh()
        await d.js("stage.wipe()")
        await d.pause(0.45)
        await d.js("""stage.show('phone'); stage.chip('Phone', 'on site');
            stage.side('On site, on the phone', [['See what is missing', 'Open items per area, before leaving the house.'],
                ['Resolve on the spot', 'One tap answers what the copilot could not settle.'],
                ['Add a note or a photo', 'Notes, photos and voice notes go straight into the visit.']])""")
        d.screen = PHONE_SCREEN
        await d.pause(1.2)
        await d.say("phone")
        await d.js("stage.sideStep(0)")
        await d.caption("On site", "What is still missing, before leaving the house")
        await mob.locator("body").evaluate("() => window.scrollTo({ top: 330, behavior: 'smooth' })")
        await d.pause(2.6)
        await mob.locator("body").evaluate("() => window.scrollTo({ top: 0, behavior: 'smooth' })")
        await d.pause(1.0)
        await d.js("stage.sideStep(1)")
        await d.caption("On site", "One tap answers an open question")
        await d.click(mob.get_by_role("button", name="Resolve next issue"), 500, finger=True)
        await d.pause(2.0)
        choice = await first_visible(mob, ["No other offer", "Not listed", "No solar thermal", "Garden spot is correct", "Use 28° by drone"])
        if choice is not None:
            await choice.evaluate("el => el.scrollIntoView({ behavior: 'smooth', block: 'center' })")
            await d.pause(1.0)
            await d.click(choice, 500, finger=True)
            d.event("resolved")
            await d.pause(1.8)
        await mob.locator("body").press("Escape")
        await d.pause(0.8)
        await d.js("stage.sideStep(2)")
        await d.caption("On site", "A typed note goes straight into the visit")
        await d.click(mob.get_by_role("button", name="Add site files"), 500, finger=True)
        await d.pause(1.0)
        note = mob.locator("#upload-dialog textarea")
        await d.click(note, 400, finger=True)
        d.event("typing", seconds=2.4)
        await note.press_sequentially("There is no solar thermal system.", delay=65)
        await d.pause(0.6)
        await d.click(mob.get_by_role("button", name="Process files"), 500, finger=True)
        await d.pause(2.5)
        await d.hold(0.8)

        # 8 Backend: the pipeline and the real test run.
        await d.whoosh()
        await d.js("""stage.card('backend', {pipeTitle: 'The pipeline', stages: [
            ['Ingest', 'photos, talk, notes'], ['Photo triage', 'quality + category'], ['Slot assignment', 'photo → checklist slot'],
            ['Photo facts', 'vision model'], ['Transcript facts', 'who said what'], ['Fact Store', 'fusion + cross-check'],
            ['Item answering', 'code only'], ['Grounding verifier', 'quotes checked verbatim'], ['Flags + assembly', 'conditions, required'],
            ['Refine', 'planner edits recompute']]})""")
        await d.caption(None, None)
        await d.js("stage.chip(null)")
        await d.pause(0.9)
        await d.say("backend")
        d.event("typing", seconds=3.0)
        typing = asyncio.ensure_future(d.js("""stage.type([
            {t: 'cd backend && uv run pytest -q', prompt: true, pause: 500},
            {t: '........................................................ [100%]', c: 'dim', pause: 250},
            {t: '1258 passed, 9 skipped in 85.55s', c: 'ok', pause: 700},
            {t: 'uv run python ../eval/run_eval.py', prompt: true, pause: 500},
            {t: '# headline of the eval report, 11 test visits, LLM cache only', c: 'dim', pause: 250},
            {t: 'Invention          0 of 180 at-risk items', c: 'ok', pause: 180},
            {t: 'Evidence validity  837/837 (100%)', c: 'ok', pause: 180},
            {t: 'Status right       277/333 (83%)', pause: 180},
            {t: 'Conflict recall    3/3', c: 'ok', pause: 180},
            {t: 'New spend          $0.0000 (581 calls, 581 from cache)', c: 'y', pause: 200}], 38)"""))
        for i in range(10):
            await d.js(f"stage.light({i})")
            await d.pause(max(0.55, (line_seconds('backend') - 1.0) / 10))
        await typing
        await d.hold(1.0)

        # 9 Results.
        await d.whoosh()
        await d.js("""stage.card('results', {title: 'How we know it works', note: '11 test visits with hand-written answer keys · run from the LLM cache, $0 · eval report, 12 Dec 2026',
            stats: [{n: '0', l: 'invented answers', s: 'of 180 items where inventing was possible'},
                    {n: '837/837', l: 'evidence checks pass', s: 'every quote and photo verified by code'},
                    {n: '83%', l: 'items with the right status', s: '277 of 333 scored items'},
                    {n: '3/3', l: 'planted conflicts found', s: 'shown with both sides'}]})""")
        await d.pause(0.6)
        await d.js("stage.countUp()")
        await d.say("results")
        await d.hold(1.4)

        # 10 Outro.
        await d.whoosh()
        await d.js("stage.card('outro', {tag: 'Flag, never invent.', small: 'CSEE × OpenAI Hackathon Munich 2026 · Reonic track'})")
        await d.pause(0.4)
        await d.say("outro")
        await d.hold(3.2)
        d.event("end")

        await cdp.send("Page.stopScreencast")
        await d.pause(0.3)
        await browser.close()

    (out / "frames.json").write_text(json.dumps(frames), encoding="utf-8")
    (out / "events.json").write_text(json.dumps(d.events, indent=1), encoding="utf-8")
    print(f"{len(frames)} frames, {len(d.events)} events, {d.events[-1]['t'] - d.events[0]['t']:.1f} s -> {out}")


async def first_visible(frame: FrameLocator, names: list[str]) -> Locator | None:
    """The first of these answer buttons that is on screen (the bottom sheet decides which issue comes next)."""
    for name in names:
        buttons = frame.get_by_role("button", name=name)
        for i in range(await buttons.count()):
            if await buttons.nth(i).is_visible():
                box = await buttons.nth(i).bounding_box()
                if box and box["y"] > 0:
                    return buttons.nth(i)
    return None


if __name__ == "__main__":
    asyncio.run(record(Path(sys.argv[1]) if len(sys.argv) > 1 else HERE / "build"))
