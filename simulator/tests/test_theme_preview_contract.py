"""Only the two original review exports qualify for the size exception in a Git diff."""
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
with patch.object(sys, 'path', [str(ROOT / 'simulator/tools'), *sys.path]):
    import check_changed_js

LANDSCAPE = 'docs/design/theme-film/preview/theme-preview-zh-Hant.mp4'
PORTRAIT = 'docs/design/theme-film/preview/theme-social-preview-zh-Hant.mp4'


class ThemePreviewContract(unittest.TestCase):
    def git(self, *args, data=None):
        return subprocess.check_output(['git', *args], cwd=self.root, input=data).decode().strip()

    def stage(self, path, data):
        blob = self.git('hash-object', '-w', '--stdin', data=data)
        self.git('update-index', '--add', '--cacheinfo', '100644', blob, path)
        return self.git('write-tree')

    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.git('init', '-q')
        self.base = self.git('write-tree')

    def test_two_exact_exports(self):
        self.stage(LANDSCAPE, (ROOT / LANDSCAPE).read_bytes())
        head = self.stage(PORTRAIT, (ROOT / PORTRAIT).read_bytes())
        self.assertEqual(check_changed_js.check(self.base, head, self.root), [])

    def test_changed_byte_rejected_on_add_and_replace(self):
        data = bytearray((ROOT / PORTRAIT).read_bytes())
        approved = self.stage(PORTRAIT, data)
        data[-1] ^= 1
        changed = self.stage(PORTRAIT, data)
        for base in (self.base, approved):
            with self.subTest(base=base):
                errors = check_changed_js.check(base, changed, self.root)
                self.assertEqual(errors, [f'{PORTRAIT}: new file is {len(data)} bytes; the limit is 2097152'])

    def test_truncation_cannot_reuse_the_recording_exception_even_below_two_mib(self):
        approved = self.stage(PORTRAIT, (ROOT / PORTRAIT).read_bytes())
        stub = self.stage(PORTRAIT, b'incomplete download')
        for base in (self.base, approved):
            with self.subTest(base=base):
                errors = check_changed_js.check(base, stub, self.root)
                self.assertEqual(errors, [f'{PORTRAIT}: recording does not match the approved review export'])

    def test_renamed_copy_fails_alongside_approved_original(self):
        data = (ROOT / PORTRAIT).read_bytes()
        self.stage(PORTRAIT, data)
        other = PORTRAIT.replace('zh-Hant', 'en')
        head = self.stage(other, data)
        errors = check_changed_js.check(self.base, head, self.root)
        self.assertEqual(errors, [f'{other}: new file is {len(data)} bytes; the limit is 2097152'])
