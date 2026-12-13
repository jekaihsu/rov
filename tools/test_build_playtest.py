"""Verify downloads contain the playable game without local data or development trees."""
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from zipfile import ZipFile

import build_playtest as build


def stub_runtime(destination):
    destination.mkdir()
    (destination / 'python.exe').write_bytes(b'offline')
    (destination / 'LICENSE.txt').write_bytes(b'licence')


class PackageTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name) / 'test game'
        self.out = self.root / 'output'
        self.files = [*build.REQUIRED, 'simulator/qysim/assets/site.npz', 'simulator/viewer/models/sample.glb']
        for name in [*build.COMMON, *self.files, 'PLAY.command', 'docs/playtest/START-HERE.txt']:
            file = self.root / name
            file.parent.mkdir(parents=True, exist_ok=True)
            file.write_bytes(b'line\n')
        extra = [
            'simulator/viewer/instructor/validation/test.py', 'simulator/qysim/__pycache__/temp.pyc',
            'simulator/campaign/screenshots/example.jpg', 'simulator/campaign/notes.txt',
        ]
        listed = '\0'.join([*self.files, *extra]).encode()
        tracked = patch.object(build.subprocess, 'check_output', return_value=listed)
        tracked.start()
        self.addCleanup(tracked.stop)
        (self.root / 'simulator/viewer/secret.json').write_bytes(b'local-only')

    def test_two_launchers_and_game_only(self):
        with patch.object(build, 'build_runtime', side_effect=stub_runtime) as runtime:
            source = build.package(self.root, 'source', self.out)
            runtime.assert_not_called()
            windows = build.package(self.root, 'windows', self.out)
            runtime.assert_called_once()
        for bundle, extra in [(source, ['PLAY.command']), (windows, ['runtime/python.exe', 'runtime/LICENSE.txt'])]:
            with ZipFile(bundle) as archive:
                expected = [*build.COMMON, *self.files, *extra, 'START-HERE.txt']
                self.assertCountEqual(archive.namelist(), ['ROV-Solution/' + name for name in expected])
                self.assertEqual(archive.read('ROV-Solution/PLAY.cmd'), b'line\r\n')
                if bundle == source:
                    script = archive.getinfo('ROV-Solution/PLAY.command')
                    self.assertTrue((script.external_attr >> 16) & 0o100)

    def test_do_not_replace_a_previous_build_on_error(self):
        target = build.package(self.root, 'source', self.out)
        original = target.read_bytes()
        (self.root / 'simulator/qysim/model_o_thrust.csv').unlink()
        with self.assertRaises(FileNotFoundError):
            build.package(self.root, 'source', self.out)
        self.assertEqual(target.read_bytes(), original)
