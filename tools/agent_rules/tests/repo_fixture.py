"""Temporary git repositories with a `main` base commit, for exercising the diff-based agent rules."""
from pathlib import Path
import subprocess
import tempfile

from agent_rules.core import Context


class TempRepo:
    """A throwaway repository: write base files, commit them as main, then edit the working tree."""

    def __init__(self, test):
        self._dir = tempfile.TemporaryDirectory()
        test.addCleanup(self._dir.cleanup)
        self.root = Path(self._dir.name)
        self.git('init', '-q', '-b', 'main')
        self.git('config', 'user.email', 'rules@example.invalid')
        self.git('config', 'user.name', 'rules')
        self.git('commit', '-q', '--allow-empty', '-m', 'empty')

    def git(self, *args):
        subprocess.run(['git', *args], cwd=self.root, check=True, capture_output=True)

    def write(self, path, text):
        target = self.root / path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(text, encoding='utf-8')

    def write_bytes(self, path, data):
        target = self.root / path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)

    def delete(self, path):
        (self.root / path).unlink()

    def commit_base(self, files=None):
        """Commit files as the base on main and branch off for the change under test."""
        for path, text in (files or {}).items():
            self.write(path, text)
        self.git('add', '-A')
        self.git('commit', '-q', '--allow-empty', '-m', 'base')
        self.git('checkout', '-q', '-b', 'change')

    def context(self, diff=True):
        return Context(self.root, 'main', diff=diff)
