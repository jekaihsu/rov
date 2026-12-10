"""Measure first-load weight: the largest files, and a cold menu plus a first dive.

  python tools/measure_asset_load.py            # top 20 assets and decoded-texture estimate
  python tools/measure_asset_load.py --live     # also a Playwright cold menu and coral_reef dive

The live pass starts qysim itself unless ROV_HTTP_PORT is already set. It records transfer
bytes, GLB parse time (viewer/glb.js __rovGlbLoads) and an RGBA8-with-mips estimate of the
images that actually downloaded. Build products are not committed.
"""
import argparse
import json
import struct
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MODELS = ROOT / 'viewer' / 'models'
VIEWER = ROOT / 'viewer'


def webp_size(data):
    """Return (width, height) for a WebP blob, or None."""
    if len(data) < 16 or data[0:4] != b'RIFF' or data[8:12] != b'WEBP':
        return None
    index = 12
    while index + 8 <= len(data):
        tag = data[index:index + 4]
        size = int.from_bytes(data[index + 4:index + 8], 'little')
        payload = data[index + 8:index + 8 + size]
        if tag == b'VP8X' and len(payload) >= 10:
            width = 1 + int.from_bytes(payload[4:7], 'little')
            height = 1 + int.from_bytes(payload[7:10], 'little')
            return width, height
        if tag == b'VP8 ' and len(payload) >= 10:
            width = int.from_bytes(payload[6:8], 'little') & 0x3fff
            height = int.from_bytes(payload[8:10], 'little') & 0x3fff
            return width, height
        if tag == b'VP8L' and len(payload) >= 5:
            bits = int.from_bytes(payload[1:5], 'little')
            width = (bits & 0x3fff) + 1
            height = ((bits >> 14) & 0x3fff) + 1
            return width, height
        index += 8 + size + (size & 1)
    return None


def rgba_mips(width, height):
    """Decoded RGBA8 plus a full mip chain, in bytes."""
    return int(width * height * 4 * 4 / 3)


def glb_images(path):
    """Embedded image byte ranges that look like WebP or JPEG, with a decoded-memory estimate."""
    data = path.read_bytes()
    if len(data) < 20:
        return []
    magic, version, _total = struct.unpack_from('<III', data, 0)
    if magic != 0x46546C67 or version != 2:
        return []
    json_length, json_type = struct.unpack_from('<II', data, 12)
    if json_type != 0x4E4F534A:
        return []
    document = json.loads(data[20:20 + json_length])
    binary_at = 20 + json_length
    bin_length, bin_type = struct.unpack_from('<II', data, binary_at)
    if bin_type != 0x004E4942:
        return []
    blob = data[binary_at + 8:binary_at + 8 + bin_length]
    images = []
    for image in document.get('images') or []:
        view_index = image.get('bufferView')
        if view_index is None:
            continue
        view = document['bufferViews'][view_index]
        start = view.get('byteOffset', 0)
        chunk = blob[start:start + view['byteLength']]
        size = webp_size(chunk)
        if size is None and chunk[0:2] == b'\xff\xd8':
            size = jpeg_size(chunk)
        decoded = rgba_mips(*size) if size else 0
        images.append({'bytes': len(chunk), 'decoded': decoded, 'size': size})
    return images


def jpeg_size(data):
    """Return (width, height) from a JPEG SOF marker, or None."""
    index = 2
    while index + 9 < len(data):
        if data[index] != 0xFF:
            index += 1
            continue
        marker = data[index + 1]
        if marker in (0xC0, 0xC1, 0xC2):
            height, width = struct.unpack_from('>HH', data, index + 5)
            return width, height
        if marker == 0xD8 or marker == 0xD9:
            index += 2
            continue
        length = struct.unpack_from('>H', data, index + 2)[0]
        index += 2 + length
    return None


def inventory():
    rows = []
    for path in MODELS.rglob('*'):
        if not path.is_file():
            continue
        rel = path.relative_to(VIEWER).as_posix()
        entry = {'path': rel, 'bytes': path.stat().st_size, 'decoded': 0}
        if path.suffix == '.webp':
            size = webp_size(path.read_bytes())
            entry['decoded'] = rgba_mips(*size) if size else 0
            entry['pixels'] = size
        elif path.suffix == '.glb':
            images = glb_images(path)
            entry['decoded'] = sum(image['decoded'] for image in images)
            entry['image_bytes'] = sum(image['bytes'] for image in images)
        rows.append(entry)
    rows.sort(key=lambda item: item['bytes'], reverse=True)
    return rows


def print_inventory(rows):
    print(f'{"bytes":>12}  {"decoded":>12}  path')
    for row in rows[:20]:
        print(f'{row["bytes"]:12d}  {row["decoded"]:12d}  {row["path"]}')
    total = sum(row['bytes'] for row in rows)
    decoded = sum(row['decoded'] for row in rows)
    print(f'models files {len(rows)}  bytes {total}  decoded-texture estimate {decoded}')


LIVE = """
() => {
  const resources = performance.getEntriesByType('resource').map((entry) => ({
    name: entry.name,
    transfer: entry.transferSize || 0,
    encoded: entry.encodedBodySize || 0,
    decoded: entry.decodedBodySize || 0,
  }));
  return {
    resources,
    glb: (globalThis.__rovGlbLoads || []).map((row) => ({...row})),
  };
}
"""


def summarize_live(label, payload, dims):
    resources = payload['resources']
    transfer = sum(item['transfer'] for item in resources)
    encoded = sum(item['encoded'] for item in resources)
    print(f'## {label}')
    print(f'requests {len(resources)}  transfer {transfer}  encoded {encoded}')
    textures = 0
    for item in resources:
        name = item['name'].split('?')[0]
        stem = name.rsplit('/', 1)[-1]
        if stem in dims:
            textures += dims[stem]
    print(f'downloaded image decoded-RGBA estimate {textures}')
    loads = sorted(payload['glb'], key=lambda row: row['bytes'], reverse=True)
    print(f'glb loads {len(loads)}')
    for row in loads[:12]:
        print(f"  {row['bytes']:8d}  fetch {row['fetchMs']:.0f} ms  parse {row['parseMs']:.0f} ms  {row['url']}")
    return {'transfer': transfer, 'encoded': encoded, 'textures': textures, 'glb': loads}


def run_live():
    from playwright.sync_api import sync_playwright

    sys.path.insert(0, str(ROOT / 'tools'))
    from _browser import http_base, launch, timeout

    dims = {}
    for row in inventory():
        if row.get('pixels'):
            dims[row['path'].rsplit('/', 1)[-1]] = row['decoded']
    server = None
    if not __import__('os').environ.get('ROV_HTTP_PORT'):
        server = start_server()
    try:
        with sync_playwright() as playwright:
            browser = launch(playwright)
            menu_url = http_base(8080) + '/'
            dive_url = http_base(8080) + '/?play=1&scenario=coral_reef&seed=1&quality=medium'
            ws = __import__('os').environ.get('ROV_WS_PORT')
            if ws:
                from urllib.parse import quote
                token = 'ws=' + quote(f'ws://127.0.0.1:{ws}', safe='')
                menu_url += '?' + token
                dive_url += '&' + token

            def once(url, ready):
                context = browser.new_context(viewport={'width': 1280, 'height': 720})
                page = context.new_page()
                page.goto(url, wait_until='domcontentloaded', timeout=timeout(30000))
                page.wait_for_function(ready, timeout=timeout(60000))
                page.wait_for_timeout(timeout(1500))
                payload = page.evaluate(LIVE)
                context.close()
                return payload

            menu = summarize_live('menu', once(menu_url, 'window.__menu?.ready'), dims)
            dive = summarize_live(
                'first dive coral_reef (intro on)',
                once(dive_url, 'window.__viewer?.W && window.__modelLoaded === true'),
                dims,
            )
            browser.close()
            return {'menu': menu, 'dive': dive}
    finally:
        if server is not None:
            server.terminate()
            try:
                server.wait(timeout=5)
            except subprocess.TimeoutExpired:
                server.kill()


def start_server():
    """Start qysim on a free port and point the browser helpers at it."""
    import os
    import socket
    sock = socket.socket()
    sock.bind(('127.0.0.1', 0))
    http = sock.getsockname()[1]
    sock.close()
    sock = socket.socket()
    sock.bind(('127.0.0.1', 0))
    ws = sock.getsockname()[1]
    sock.close()
    os.environ['ROV_HTTP_PORT'] = str(http)
    os.environ['ROV_WS_PORT'] = str(ws)
    log = open('/tmp/y4-measure-server.log', 'w')
    process = subprocess.Popen(
        [sys.executable, '-m', 'qysim.server', '--http-port', str(http), '--ws-port', str(ws)],
        cwd=ROOT, stdout=log, stderr=subprocess.STDOUT,
    )
    deadline = time.time() + 20
    while time.time() < deadline:
        if process.poll() is not None:
            raise RuntimeError('qysim exited during measure')
        try:
            with socket.create_connection(('127.0.0.1', http), timeout=0.3):
                return process
        except OSError:
            time.sleep(0.1)
    process.kill()
    raise RuntimeError('qysim did not accept connections')


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--live', action='store_true')
    args = parser.parse_args()
    rows = inventory()
    print_inventory(rows)
    if args.live:
        report = run_live()
        out = ROOT / 'output' / 'y4-asset-measure.json'
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(json.dumps({'top': rows[:20], 'live': report}, indent=2))
        print(f'wrote {out}')


if __name__ == '__main__':
    main()
