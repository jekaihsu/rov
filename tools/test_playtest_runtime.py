"""Exercise the portable runtime build without downloading an interpreter in CI."""

import hashlib
import io
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from zipfile import ZipFile

import playtest_runtime as runtime


class RuntimeTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.path = Path(directory.name) / 'runtime'

    def test_checksum_rejected_before_extraction(self):
        with patch.object(runtime, 'urlopen', return_value=io.BytesIO(b'not a verified interpreter')):
            with self.assertRaisesRegex(ValueError, 'SHA-256'):
                runtime.build_runtime(self.path)
        self.assertFalse(any(self.path.iterdir()))

    def test_isolated_paths_and_packaged_notices(self):
        data = io.BytesIO()
        with ZipFile(data, 'w') as archive:
            archive.writestr('python313._pth', 'import site')
            archive.writestr('LICENSE.txt', 'interpreter license')
        data.seek(0)

        def download(argv, check):
            self.assertTrue(check)
            self.assertIn('--require-hashes', argv)
            self.assertIn('win_amd64', argv)
            target = Path(argv[argv.index('-d') + 1])
            with ZipFile(target / 'example.whl', 'w') as wheel:
                wheel.writestr('example.dist-info/LICENSE', 'library license')
                wheel.writestr('example.libs/library.dll', 'binary')

        digest = hashlib.sha256(data.getvalue()).hexdigest()
        with patch.object(runtime, 'urlopen', return_value=data), patch.object(runtime, 'SHA256', digest):
            with patch.object(runtime.subprocess, 'run', download):
                runtime.build_runtime(self.path)

        paths = (self.path / 'python313._pth').read_text().splitlines()
        self.assertEqual(paths, ['python313.zip', '.', r'Lib\site-packages', r'..\simulator'])
        self.assertEqual((self.path / 'LICENSE.txt').read_text(), 'interpreter license')
        site = self.path / 'Lib' / 'site-packages'
        self.assertEqual((site / 'example.dist-info/LICENSE').read_text(), 'library license')
        self.assertTrue((site / 'example.libs/library.dll').is_file())
        with self.assertRaises(FileExistsError):
            runtime.build_runtime(self.path)
