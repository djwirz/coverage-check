"""Screenshots of Grafana and Jaeger for the README. Run through captures.sh.

The dashboard is captured after the run, from what Prometheus kept: each frame of the GIF is the
dashboard as it would have looked at that moment, so nothing here races the run itself.
"""

from __future__ import annotations

import base64
import io
import json
import re
import sys
import time
from pathlib import Path

from observed import DASHBOARD, retried_trace
from PIL import Image
from playwright.sync_api import Page, expect, sync_playwright

GRAFANA = "http://127.0.0.1:13000"
JAEGER = "http://127.0.0.1:26686"
OUT = Path(".cache/captures")
FRAMES = 40
LEAD = 5  # seconds shown before the run: more would show the batches that came before it
TAIL = 30  # and after it
FIRST_FRAME = 90  # seconds of the run already on screen when the GIF starts
GIF_WIDTH = 1000
# Panels that are rightly empty after a healthy run.
MAY_BE_EMPTY = {"Alerts firing"}


def wait_for_port(page: Page, url: str) -> None:
    """The port-forwards were started a moment ago."""
    deadline = time.monotonic() + 30
    while True:
        try:
            page.goto(url)
            return
        except Exception:
            if time.monotonic() > deadline:
                raise
            time.sleep(1)


def trace(page: Page) -> None:
    found = retried_trace(JAEGER, visibly=True)
    if found is None:
        sys.exit("Jaeger holds no trace of a check that failed at the payer and then succeeded.")
    trace_id, names = found
    if not re.fullmatch(r"[0-9a-f]{32}", trace_id):
        trace_id = base64.b64decode(trace_id).hex()
    # Jaeger's name column is a share of the width: any narrower cuts off the status codes,
    # which are the point of the picture. The height is just the seven spans.
    page.set_viewport_size({"width": 1600, "height": 480})
    wait_for_port(page, f"{JAEGER}/trace/{trace_id}")
    expect(page.get_by_text("check.attempt").first).to_be_visible(timeout=30_000)
    page.wait_for_load_state("networkidle")
    page.screenshot(path=OUT / "trace.png")
    print(f"trace {trace_id}: {', '.join(names)}")


def show_dashboard(page: Page, start: float, end: float) -> None:
    page.goto(
        f"{GRAFANA}/d/coverage-check?from={int(start * 1000)}&to={int(end * 1000)}"
        "&kiosk&theme=light&refresh="
    )
    page.wait_for_load_state("networkidle")
    # Drawing follows the last query.
    page.wait_for_timeout(1000)


def dashboard(page: Page, start: float, end: float) -> None:
    start, end = start - LEAD, end + TAIL
    # The last scrapes of the run have to be in before it is drawn.
    time.sleep(max(0.0, end - time.time()))
    wait_for_port(page, f"{GRAFANA}/api/health")

    # Tall enough that every panel is on screen: Grafana only draws what is.
    page.set_viewport_size({"width": 1400, "height": 1900})
    show_dashboard(page, start, end)
    empty = []
    for panel in json.loads(DASHBOARD.read_text())["panels"]:
        title = panel["title"]
        header = page.get_by_test_id(f"data-testid Panel header {title}")
        expect(header).to_be_visible(timeout=30_000)
        if title not in MAY_BE_EMPTY and header.get_by_text("No data").count():
            empty.append(title)
    page.screenshot(path=OUT / "dashboard.png")
    if empty:
        sys.exit(f"Panels with no data: {', '.join(empty)}")

    # The GIF is the top of the dashboard: rate, in flight and checks by state. It always
    # starts where the run does, and reaches further each frame. Narrower than the still, so
    # the labels survive being scaled down.
    page.set_viewport_size({"width": 1100, "height": 750})
    first = min(FIRST_FRAME, end - start)
    frames = []
    for number in range(FRAMES):
        to = start + first + (end - start - first) * number / (FRAMES - 1)
        show_dashboard(page, start, to)
        frame = Image.open(io.BytesIO(page.screenshot())).convert("RGB")
        height = round(frame.height * GIF_WIDTH / frame.width)
        small = frame.resize((GIF_WIDTH, height), Image.Resampling.LANCZOS)
        frames.append(small.quantize(colors=128))
    durations = [250] * (len(frames) - 1) + [4000]  # rest on the finished run
    frames[0].save(
        OUT / "dashboard.gif",
        save_all=True,
        append_images=frames[1:],
        duration=durations,
        loop=0,
        optimize=True,
    )
    print(f"dashboard.gif: {(OUT / 'dashboard.gif').stat().st_size // 1024} kB")


def main(what: str, *times: str) -> None:
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch()
        page = browser.new_page(viewport={"width": 1400, "height": 900})
        if what == "trace" and not times:
            trace(page)
        elif what == "dashboard" and len(times) == 2:
            dashboard(page, float(times[0]), float(times[1]))
        else:
            sys.exit("usage: captures.py trace | dashboard <start> <end>")
        browser.close()


if __name__ == "__main__":
    main(*sys.argv[1:])
