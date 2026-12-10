"""Six weather conditions at one jacket site: above water, under water lamps off, under water lamps on.

Each view is one replay of the same pose; the page swaps `world.scenario.weather` and lets the camera's exposure
and white balance settle before the shot. Writes 1600x900 JPEGs and two contact sheets to docs/design/weather-u5/:
`contact-sheet.jpg` (all three views per condition) and `underwater-lamps-off.jpg` (natural light only).

  python tools/run_browser_checks.py browser_weather_shots
"""
import json
import os
from pathlib import Path

from PIL import Image, ImageDraw
from playwright.sync_api import sync_playwright

from _browser import http_base, launch, timeout
from browser_daylight_shots import PLACE, grab
from browser_scene_looks import REAL, build_replay

OUT = Path(os.environ.get("ROV_WEATHER_OUT") or Path(__file__).resolve().parents[2] / "docs/design/weather-u5")
SITE = ("jacket_inspection", 42)
# time_of_day, cloud_cover, sea_state, rain
CONDITIONS = {
    "Sunny morning": ("morning", 0.15, 1, 0),
    "Overcast": ("day", 1, 1, 0),
    "Dusk": ("dusk", 0.32, 1, 0),
    "Night": ("night", 0.3, 1, 0),
    "Rough sea": ("day", 0.62, 6, 0),
    "Rain": ("day", 0.91, 3, 0.9),
}
# NED metres. Under water: 5 m deep, 2.4 m south of leg C, looking north and slightly up, the sun from the left.
UNDER_EYE = (12.11, -6.10, 5.0)
UNDER_TARGET = (14.9, -5.1, 4.2)
SURFACE_VIEW = [[-6, -9, -2.2], [20, 4, -9]]
VIEWS = (("surface", 0), ("lamps-off", 0), ("lamps-on", 2))
SETTLE_FRAMES = 36


def slug(label):
    return label.lower().replace(" ", "-")


def capture(browser, replay, side):
    page = browser.new_page(viewport={"width": 1600, "height": 900}, device_scale_factor=1)
    errors = []
    page.on("pageerror", lambda error: errors.append(str(error)))
    page.on("console", lambda msg: errors.append(msg.text) if "Shader Error" in msg.text else None)
    page.route("**/__weather.json", lambda route: route.fulfill(
        body=json.dumps(replay), content_type="application/json"))
    page.goto(f"{http_base()}/?replay=__weather.json&capture&nointro&nopip&{REAL}")
    page.wait_for_function("window.__viewer?.S && !!window.__advance", timeout=timeout(90000))
    page.add_style_tag(content="#replayBar,#rpSub{display:none!important}")
    page.wait_for_load_state("networkidle")
    page.evaluate("window.__advance(1/30)")
    if side == "surface":
        page.evaluate(PLACE, [SURFACE_VIEW, 0, 15])
    wanted = [name for name in os.environ.get("ROV_WEATHER_ONLY", "").split(",") if name]
    for label, values in CONDITIONS.items():
        if wanted and slug(label) not in wanted:
            continue
        weather = dict(zip(("time_of_day", "cloud_cover", "sea_state", "rain"), values))
        page.evaluate("(w) => {window.__viewer.W.scenario.weather = w}", weather)
        for _ in range(SETTLE_FRAMES):
            page.evaluate("window.__advance(1/15)")
        page.wait_for_timeout(100)
        path = OUT / f"{slug(label)}-{side}.jpg"
        grab(page, path)
        exposure = page.evaluate("globalThis.__underwaterOptics?.exposure?.() || null")
        print(path.name, json.dumps(exposure), flush=True)
        assert not errors, errors
    page.close()


def sheet(columns, name, width=400):
    height = width * 9 // 16
    row = height + 26
    image = Image.new("RGB", (width * len(columns), len(CONDITIONS) * row + 22), "#17212a")
    draw = ImageDraw.Draw(image)
    for col, side in enumerate(columns):
        draw.text((col * width + 10, 5), side, fill="#9fb3c2")
    for index, label in enumerate(CONDITIONS):
        top = 22 + index * row
        draw.text((10, top + 5), label, fill="white")
        for col, side in enumerate(columns):
            with Image.open(OUT / f"{slug(label)}-{side}.jpg") as frame:
                image.paste(frame.resize((width, height), Image.Resampling.LANCZOS), (col * width, top + 26))
    image.save(OUT / name, quality=86)


def main():
    OUT.mkdir(exist_ok=True, parents=True)
    only = [name for name in os.environ.get("ROV_WEATHER_VIEWS", "").split(",") if name]
    with sync_playwright() as playwright:
        browser = launch(playwright)
        for side, lamp in VIEWS:
            if only and side not in only:
                continue
            replay, _ = build_replay("weather", SITE, UNDER_EYE, UNDER_TARGET, lamp)
            capture(browser, replay, side)
        browser.close()
    if not only and not os.environ.get("ROV_WEATHER_ONLY"):
        sheet([side for side, _ in VIEWS], "contact-sheet.jpg")
        sheet(["lamps-off"], "underwater-lamps-off.jpg", width=640)


if __name__ == "__main__":
    main()
