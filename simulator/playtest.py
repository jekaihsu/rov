"""Start the single-PC browser playtest with the game's regular physics and controls."""

import argparse
import asyncio
import os
import sys
import threading
import webbrowser
from contextlib import asynccontextmanager
from http.server import ThreadingHTTPServer
from urllib.parse import parse_qs, urlencode, urlsplit

import websockets

from qysim.server import SimHost, Simulator, _Static

HOST = "127.0.0.1"
# Saves belong to the browser origin. Never silently change the HTTP port on a restart.
PORT = 18780
STRINGS = {
    "ready": "ROV Solution  |  Open this address in your desktop browser:",
    "stop": "Keep this window open while playing. Press Ctrl+C here to stop.",
    "error": "Could not start the local game. Close any other PLAY window, then retry.",
}


class LocalServer(ThreadingHTTPServer):
    request_queue_size = 64
    allow_reuse_address = os.name != "nt"


class Viewer(_Static):
    def do_GET(self):
        # A bookmark from an earlier run may still point to an expired socket.
        url = urlsplit(self.path)
        # The socket accepts one origin, and saves belong to it. Send other local names there.
        address = f"{HOST}:{self.server.server_port}"
        if self.headers.get("Host", address) != address:
            self.send_response(302)
            self.send_header("Location", f"http://{address}/")
            self.end_headers()
            return
        if url.path in ("/", "/index.html"):
            query = parse_qs(url.query, keep_blank_values=True)
            if query.get("ws") != [self.server.ws_url]:
                query["ws"] = [self.server.ws_url]
                query.setdefault("assets", ["generic"])
                self.send_response(302)
                self.send_header("Location", "/?" + urlencode(query, doseq=True))
                self.end_headers()
                return
        super().do_GET()

    def guess_type(self, path):
        # A system-wide file association can otherwise make the browser reject ES modules.
        if str(path).endswith((".js", ".mjs")):
            return "text/javascript"
        return super().guess_type(path)


@asynccontextmanager
async def session(port=PORT):
    """Bind both listeners before announcing readiness. The SDK RPC port stays closed."""
    with LocalServer((HOST, port), Viewer) as http:
        origin = f"http://{HOST}:{http.server_port}"
        host = SimHost(Simulator("open_water"))
        async with websockets.serve(host.viewer_handler, HOST, 0, origins=[origin], max_size=2 ** 16) as ws:
            http.ws_url = f"ws://{HOST}:{ws.sockets[0].getsockname()[1]}"
            worker = threading.Thread(target=http.serve_forever, args=(0.1,), daemon=True)
            worker.start()
            try:
                yield origin + "/", host
            finally:
                http.shutdown()
                worker.join()


async def play(open_browser):
    async with session() as (url, host):
        print(STRINGS["ready"], url, flush=True)
        print(STRINGS["stop"], flush=True)
        if open_browser:
            threading.Thread(target=webbrowser.open, args=(url,), daemon=True).start()
        await host.physics_loop()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--no-browser", action="store_true")
    try:
        asyncio.run(play(not parser.parse_args().no_browser))
    except KeyboardInterrupt:
        return 0
    except OSError as error:
        print(STRINGS["error"], error, file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
