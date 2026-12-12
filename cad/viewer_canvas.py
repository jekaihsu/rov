"""Run the viewer's original Canvas paint routines offline for Blender builds."""
import sys
from pathlib import Path
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parents[1]
VIEWER = ROOT / 'simulator/viewer'
MODULE_PAGE = """<!doctype html><script type="importmap">
{"imports":{"three":"/vendor/three/build/three.module.js","three/addons/":"/vendor/three/examples/jsm/"}}
</script>"""


def serve_module(route):
    """Serve the in-memory import map and local viewer modules only, even on a disconnected workstation."""
    path = urlsplit(route.request.url).path
    source = (VIEWER / path.lstrip('/')).resolve()
    if path == '/':
        route.fulfill(content_type='text/html', body=MODULE_PAGE)
    elif source.is_relative_to(VIEWER) and source.suffix == '.js' and source.is_file():
        route.fulfill(content_type='text/javascript', path=source)
    else:
        route.abort()


def read_canvas(script, argument=None):
    from playwright.sync_api import sync_playwright
    sys.path.insert(0, str(ROOT / 'simulator/tools'))
    from _browser import launch

    with sync_playwright() as engine:
        browser = launch(engine)
        try:
            page = browser.new_page()
            page.route('**/*', serve_module)
            page.goto('http://localhost/')
            return page.evaluate(script, argument)
        finally:
            browser.close()
