"""Record the product demo.

Drives the running app with Playwright and captures a frame sequence, then hands
it to ffmpeg. Scripted rather than hand-recorded so the timing is repeatable —
re-run it after a UI change and you get the same video, not a new take.

    python tools/record_demo.py            # needs the API on :8000 and the UI on :5173
"""
from __future__ import annotations

import os
import shutil
import subprocess
import sys
import time

from playwright.sync_api import sync_playwright

UI = os.getenv("VANTIS_UI", "http://localhost:5173")
OUT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "docs"))
FRAMES = os.path.join(OUT, "_frames")
FPS = 25

# Each beat: how long it stays on screen, and what it does before the shot.
# Hold times are generous — this is watched on a phone, in a feed, muted.
BEATS: list[tuple[str, float]] = []


def main() -> int:
    if os.path.isdir(FRAMES):
        shutil.rmtree(FRAMES)
    os.makedirs(FRAMES, exist_ok=True)

    frame = 0

    def shoot(page, seconds: float) -> None:
        """Hold the current state for `seconds` by writing identical frames."""
        nonlocal frame
        path = os.path.join(FRAMES, f"tmp_{frame:05d}.png")
        page.screenshot(path=path)
        for _ in range(max(1, int(seconds * FPS))):
            dst = os.path.join(FRAMES, f"f_{frame:05d}.png")
            shutil.copyfile(path, dst)
            frame += 1
        os.unlink(path)

    with sync_playwright() as pw:
        browser = pw.chromium.launch()
        page = browser.new_page(viewport={"width": 1440, "height": 810}, device_scale_factor=1)
        page.goto(UI, wait_until="networkidle")
        page.wait_for_timeout(2500)

        # 1 — the tool as an operator sees it: an inbox with work in it
        shoot(page, 2.4)

        # 2 — the audit trail, then close it again
        trail = page.get_by_role("button", name="Audit trail")
        if trail.count():
            trail.first.click()
            page.wait_for_timeout(500)
            shoot(page, 1.8)
            trail.first.click()
            page.wait_for_timeout(300)

        # 2 — walk the fields; each hover rules the value on the page
        fields = page.locator(".field")
        n = min(fields.count(), 7)
        for i in range(n):
            fields.nth(i).hover()
            page.wait_for_timeout(120)
            shoot(page, 0.85)

        # 3 — switch to the document that still needs a human
        flagged = page.locator(".qitem", has=page.locator(".qdot.review"))
        if flagged.count():
            flagged.first.click()
            page.wait_for_timeout(900)
            shoot(page, 1.9)
            f2 = page.locator(".field")
            for i in range(min(f2.count(), 3)):
                f2.nth(i).hover()
                page.wait_for_timeout(110)
                shoot(page, 0.8)

        # 4 — the evaluation report: the part that separates this from a demo
        page.get_by_role("button", name="Evaluation").click()
        page.wait_for_timeout(1200)
        for _ in range(3):
            if page.locator(".metric").count():
                break
            page.wait_for_timeout(2000)
        shoot(page, 3.0)
        page.mouse.wheel(0, 420)
        page.wait_for_timeout(400)
        shoot(page, 2.6)

        # 4 — cost and latency
        page.get_by_role("button", name="Ops").click()
        page.wait_for_timeout(900)
        shoot(page, 2.8)

        # 5 — back to the document, ending on a lit box
        page.get_by_role("button", name="Documents").click()
        page.wait_for_timeout(700)
        if fields.count():
            fields.nth(min(2, fields.count() - 1)).hover()
            page.wait_for_timeout(200)
        shoot(page, 2.4)

        browser.close()

    print(f"{frame} frames ({frame / FPS:.1f}s)")

    ffmpeg = shutil.which("ffmpeg")
    if not ffmpeg:
        print("ffmpeg not found — frames are in", FRAMES)
        return 1

    mp4 = os.path.join(OUT, "demo.mp4")
    gif = os.path.join(OUT, "demo.gif")

    subprocess.run(
        [ffmpeg, "-y", "-loglevel", "error", "-framerate", str(FPS),
         "-i", os.path.join(FRAMES, "f_%05d.png"),
         "-c:v", "libx264", "-pix_fmt", "yuv420p", "-crf", "20",
         "-movflags", "+faststart", mp4],
        check=False,
    )
    # a looping gif for the readme, at half rate to keep it under a few MB
    subprocess.run(
        [ffmpeg, "-y", "-loglevel", "error", "-framerate", str(FPS),
         "-i", os.path.join(FRAMES, "f_%05d.png"),
         "-vf", "fps=12,scale=900:-1:flags=lanczos,split[a][b];[a]palettegen[p];[b][p]paletteuse",
         gif],
        check=False,
    )
    shutil.rmtree(FRAMES, ignore_errors=True)

    for f in (mp4, gif):
        if os.path.exists(f):
            print(f"{os.path.basename(f)}: {os.path.getsize(f) / 1024 / 1024:.1f} MB")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
