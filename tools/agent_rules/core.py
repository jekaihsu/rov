"""Git diff access, configuration and the Violation record shared by every agent rule."""
from dataclasses import dataclass, field
import json
from pathlib import Path
import re
import subprocess

RULES_DIR = Path(__file__).resolve().parent
ROOT = RULES_DIR.parents[1]
CODE_SUFFIXES = ('.js', '.mjs', '.cjs', '.py')
JS_SUFFIXES = ('.js', '.mjs', '.cjs')


@dataclass
class Violation:
    """One broken rule: which rule, where, what is wrong and how to fix it."""
    rule: str
    path: str
    line: int
    message: str
    fix: str

    def render(self):
        location = f'{self.path}:{self.line}' if self.line else self.path
        return f'[{self.rule}] {location}: {self.message}\n    fix: {self.fix}'


@dataclass
class FileChange:
    """Lines added (with new line numbers) and removed by the change for one path."""
    path: str
    status: str
    added: list = field(default_factory=list)
    removed: list = field(default_factory=list)


class GitError(RuntimeError):
    """Raised when the comparison base cannot be resolved."""


def git(root, *args, binary=False):
    """Run git in root and return stdout; raise GitError on failure."""
    command = ['git', '-c', 'core.quotePath=false', *args]
    result = subprocess.run(command, cwd=root, capture_output=True, text=not binary)
    if result.returncode:
        raise GitError(f'git {" ".join(args)} failed: {result.stderr!s}'.strip())
    return result.stdout


def load_json(name, root=None):
    """Read a JSON data file from the rules directory (or from root/tools/agent_rules in tests)."""
    base = Path(root) / 'tools/agent_rules' if root else RULES_DIR
    path = base / name
    if not path.exists():
        path = RULES_DIR / name
    return json.loads(path.read_text(encoding='utf-8'))


def parse_diff(text):
    """Turn `git diff --unified=0` output into {path: FileChange}."""
    changes = {}
    current = None
    line = 0
    header = False
    for raw in text.splitlines():
        if raw.startswith('diff --git '):
            current = None
            header = True
        elif header and not raw.startswith(('+++ ', '--- ', '@@')):
            continue
        elif header and raw.startswith('+++ '):
            target = raw[4:]
            if target != '/dev/null':
                path = target[2:]
                current = changes.setdefault(path, FileChange(path, 'M'))
        elif header and raw.startswith('--- '):
            source = raw[4:]
            if source != '/dev/null':
                path = source[2:]
                current = changes.setdefault(path, FileChange(path, 'M'))
        elif raw.startswith('@@'):
            header = False
            line = int(re.search(r'\+(\d+)', raw).group(1))
        elif current is None:
            continue
        elif raw.startswith('+'):
            current.added.append((line, raw[1:]))
            line += 1
        elif raw.startswith('-'):
            current.removed.append(raw[1:])
    return changes


class Context:
    """What a rule may look at: the tree, the base revision and the change against it."""

    def __init__(self, root=ROOT, base='origin/main', diff=True):
        self.root = Path(root)
        self.base_ref = base
        self.diff_enabled = diff
        self.base = self._resolve_base(base) if diff else None
        self.changes = self._collect_changes() if diff else {}
        self.config = load_json('config.json', self.root)
        self._tracked = None

    def _resolve_base(self, base):
        """Prefer the merge base; fall back to base itself (shallow CI checkouts of a merge commit)."""
        try:
            return git(self.root, 'merge-base', base, 'HEAD').strip()
        except GitError:
            return git(self.root, 'rev-parse', '--verify', f'{base}^{{commit}}').strip()

    def _collect_changes(self):
        status = git(self.root, 'diff', '--no-renames', '--name-status', '-z', self.base)
        parts = [part for part in status.split('\0') if part]
        statuses = dict(zip(parts[1::2], parts[0::2]))
        changes = parse_diff(git(self.root, 'diff', '--no-renames', '--no-ext-diff', '--unified=0', self.base))
        for path, code in statuses.items():
            change = changes.setdefault(path, FileChange(path, code))
            change.status = code[0]
        untracked = git(self.root, 'ls-files', '--others', '--exclude-standard', '-z')
        for path in filter(None, untracked.split('\0')):
            change = FileChange(path, 'A')
            text = self.read(path)
            if text is not None:
                change.added = list(enumerate(text.splitlines(), start=1))
            changes[path] = change
        return changes

    def changed(self, prefixes=('',), suffixes=None, statuses='AM'):
        """Changed paths matching prefixes/suffixes and status letters (A added, M modified, D deleted)."""
        for path in sorted(self.changes):
            change = self.changes[path]
            if change.status not in statuses:
                continue
            if not path.startswith(tuple(prefixes)):
                continue
            if suffixes and not path.endswith(tuple(suffixes)):
                continue
            yield change

    def read(self, path):
        """Working-tree text of path, or None when missing or not UTF-8."""
        try:
            return (self.root / path).read_text(encoding='utf-8')
        except (OSError, UnicodeDecodeError):
            return None

    def base_text(self, path):
        """Text of path at the base revision, or None when it did not exist."""
        if not self.base:
            return None
        try:
            return git(self.root, 'show', f'{self.base}:{path}')
        except GitError:
            return None

    def tracked(self):
        """All tracked files plus untracked, non-ignored ones, relative to root."""
        if self._tracked is None:
            listing = git(self.root, 'ls-files', '-z', '--cached', '--others', '--exclude-standard')
            self._tracked = sorted(path for path in set(listing.split('\0')) if path and (self.root / path).exists())
        return self._tracked

    def allowed(self, rule, path, name=None):
        """True when allowlist.json excuses this rule for path (and optional name)."""
        for entry in load_json('allowlist.json', self.root).get(rule, []):
            if entry.get('path') == path and entry.get('name') in (None, name):
                return True
        return False
