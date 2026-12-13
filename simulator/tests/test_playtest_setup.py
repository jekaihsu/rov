"""The source launcher must leave system Python alone and allow an offline second launch."""
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

import playtest_setup as setup


class PlaytestSetupTest(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        root = Path(directory.name) / '測試 & games'
        root.mkdir()
        self.environment = root / '.runtime' / 'playtest'
        self.python = self.environment / ('Scripts/python.exe' if os.name == 'nt' else 'bin/python')
        self.python.parent.mkdir(parents=True)
        self.python.touch()
        self.requirements = root / 'requirements-server.txt'
        self.requirements.write_bytes(b'numpy\n')
        runner = patch.object(subprocess, 'run')
        self.run = runner.start()
        self.addCleanup(runner.stop)

    def prepare(self):
        with patch.object(setup, 'print', create=True):
            return setup.prepare(self.environment, self.requirements)

    def test_install_once_in_private_environment(self):
        self.assertEqual(self.prepare(), self.python)
        create, install = self.run.call_args_list
        self.assertEqual(create.args[0], [sys.executable, '-I', '-m', 'venv', self.environment])
        self.assertEqual(install.args[0][:4], [self.python, '-I', '-m', 'pip'])
        self.assertEqual(install.args[0][-2:], ['-r', self.requirements])
        self.assertTrue(create.kwargs['check'] and install.kwargs['check'])
        self.run.reset_mock()
        self.assertEqual(self.prepare(), self.python)
        self.run.assert_not_called()

    def test_interrupted_install_retries(self):
        self.run.side_effect = [None, subprocess.CalledProcessError(1, 'pip')]
        with self.assertRaises(subprocess.CalledProcessError):
            self.prepare()
        self.run.reset_mock(side_effect=True)
        self.assertEqual(self.prepare(), self.python)
        self.assertEqual(self.run.call_count, 2)

    def test_changed_requirements_reinstall(self):
        self.prepare()
        self.requirements.write_bytes(b'numpy\nwebsockets\n')
        self.prepare()
        self.assertEqual(self.run.call_count, 4)

    def test_forward_game_exit_code_to_launcher(self):
        with patch.object(setup, 'prepare', return_value=self.python) as prepare:
            with patch.object(subprocess, 'call', return_value=7) as start:
                self.assertEqual(setup.main(), 7)
        prepare.assert_called_once_with(setup.ENV, setup.SIMULATOR / 'requirements-server.txt')
        start.assert_called_once_with([self.python, '-E', '-s', '-u', setup.SIMULATOR / 'playtest.py'])
