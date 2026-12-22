"""Exercise the actual loopback services used by the downloadable game."""
import asyncio
import json
import unittest
from unittest.mock import AsyncMock, patch
from urllib.parse import parse_qs, urlsplit
from urllib.request import ProxyHandler, build_opener

import websockets
from websockets.exceptions import ConnectionClosedOK

import playtest


def read_local(url):
    with build_opener(ProxyHandler({})).open(url, timeout=5) as page:
        return page.geturl(), page.headers.get_content_type(), page.read()


class Playtest(unittest.IsolatedAsyncioTestCase):
    async def test_open_and_reopen(self):
        async with playtest.session(0) as (url, host):
            port = urlsplit(url).port
            target, mime, index = await asyncio.to_thread(read_local, url)
            self.assertEqual(mime, 'text/html')
            self.assertIn(b'boot.js', index)
            query = parse_qs(urlsplit(target).query)
            self.assertEqual(query['assets'], ['generic'])
            ws_url = query['ws'][0]
            self.assertEqual(urlsplit(ws_url).hostname, '127.0.0.1')
            async with websockets.connect(ws_url, origin=url.rstrip('/')) as ws:
                world = await asyncio.wait_for(ws.recv(), 5)
                self.assertEqual(json.loads(world)['type'], 'world')
            local, _, _ = await asyncio.to_thread(read_local, f'http://localhost:{port}/')
            self.assertTrue(local.startswith(url), 'localhost must land on the origin the socket accepts')
            _, mime, script = await asyncio.to_thread(read_local, url + 'boot.js')
            self.assertEqual(mime, 'text/javascript')
            self.assertTrue(script)
            with self.assertRaises(OSError):
                async with playtest.session(port):
                    self.fail('Second launch should not bind the same port')
        async with playtest.session(port) as (again, host):
            self.assertEqual(again, url)
            bookmark = again + '?ws=ws://127.0.0.1:1&room=training'
            fixed, _, _ = await asyncio.to_thread(read_local, bookmark)
            query = parse_qs(urlsplit(fixed).query)
            self.assertNotEqual(query['ws'], ['ws://127.0.0.1:1'])
            self.assertEqual(query['room'], ['training'])

    async def test_closing_tab_does_not_report_a_crash(self):
        host = playtest.SimHost(playtest.Simulator('open_water'))
        ws = AsyncMock()
        ws.send.side_effect = ConnectionClosedOK(None, None)
        with patch('qysim.server.traceback.print_exc') as log:
            await asyncio.wait_for(host._viewer_sender(ws), 5)
            ws.send.assert_awaited_once()
            log.assert_not_called()
