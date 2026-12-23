"""Serve isolated viewer trees over loopback and time concurrent frames in two Chromium processes."""
import asyncio
import base64
import json
import threading
from contextlib import contextmanager
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlencode, urlsplit

HERE = Path(__file__).resolve().parent
CONFIG = dict(seed=42, ticks=25, width=512, height=288, quality='medium', fov=70)
VIEWS = json.loads((HERE / 'checkpoints.json').read_text(encoding='utf-8'))
PROBE = (HERE / 'probe.js').read_text(encoding='utf-8') + f'\ninstallProbe({json.dumps(CONFIG)});'


@contextmanager
def serve(viewer, recordings):
    class Handler(SimpleHTTPRequestHandler):
        protocol_version = 'HTTP/1.1'
        disable_nagle_algorithm = True
        extensions_map = {'.js': 'text/javascript', '.mjs': 'text/javascript'}

        def translate_path(self, path):
            name = urlsplit(path).path
            if name.startswith('/replay/') and Path(name).stem in VIEWS:
                return str(recordings / Path(name).name)
            return super().translate_path(path)

        def end_headers(self):
            self.send_header('Cache-Control', 'max-age=3600')
            super().end_headers()

        def log_message(self, *args):
            pass

    with ThreadingHTTPServer(('127.0.0.1', 0), partial(Handler, directory=viewer)) as server:
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            yield f'http://127.0.0.1:{server.server_port}'
        finally:
            server.shutdown()
            thread.join()


class Viewer:
    def __init__(self, page):
        self.page = page
        self.errors = []
        self.pending = set()
        page.on('request', lambda req: self.pending.add(req))
        page.on('requestfinished', lambda req: self.pending.discard(req))
        page.on('requestfailed', lambda req: self.pending.discard(req))
        page.on('pageerror', lambda exc: self.errors.append(f'pageerror: {exc}'))
        page.on('console', self.console)
        page.on('crash', lambda _: self.errors.append('page crashed'))

    def console(self, message):
        text = message.text
        gpu_warning = any(k in text for k in ('GL_INVALID', 'WebGPU', 'Shader Error', '[work_queue]'))
        if message.type == 'error' or (message.type == 'warning' and gpu_warning):
            self.errors.append(f'{message.type}: {text}')

    async def prepare(self, url, site):
        await self.page.add_init_script(PROBE)
        query = urlencode(dict(play=1, capture=1, replay=f'/replay/{site}.json', nointro=1, nopip=1,
                               cam='onboard', fidelity='real', quality=CONFIG['quality']))
        await self.page.goto(f'{url}/?{query}', wait_until='domcontentloaded')
        await self.page.wait_for_function("window.__viewer?.S || document.querySelector('#replayFailure')")
        await self.page.wait_for_function("window.__modelLoaded || document.querySelector('#replayFailure')")
        args = dict(site=site, view=VIEWS[site])
        await self.page.evaluate('args => probe.prepare(args)', args)
        await self.page.wait_for_function('probe.ready()')
        await self.page.wait_for_load_state('networkidle')
        while self.pending:
            await asyncio.sleep(.1)
        await self.page.evaluate('probe.finish()')
        await self.sample(2, False)
        return await self.page.evaluate('window.__viewer.performance().hardwareRenderer')

    async def sample(self, frames, capture):
        return await self.page.evaluate('args => probe.sample(args)', dict(frames=frames, capture=capture))


async def measure(viewers, urls, site, dest, runs, frames):
    rows = [{'runs': []} for _ in viewers]
    devices = await asyncio.gather(*(viewer.prepare(url, site) for viewer, url in zip(viewers, urls)))
    for row, device in zip(rows, devices):
        row['device'] = device
    for i in range(runs):
        # Barrier for each pair. PNG encoding happens after the last timed readback.
        pair = await asyncio.gather(*(viewer.sample(frames, i == runs - 1) for viewer in viewers))
        for side, row, result in zip(('before', 'after'), rows, pair):
            row['runs'].append(result['samples'])
            if result['png']:
                (dest / side / f'{site}.png').write_bytes(base64.b64decode(result['png'].split(',')[1]))
    for viewer, row in zip(viewers, rows):
        row['errors'] = viewer.errors
    return rows
