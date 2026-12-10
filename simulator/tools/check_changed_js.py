"""Check a pull-request diff against the executable style contract.

Usage: python simulator/tools/check_changed_js.py BASE [HEAD]

Every file content comes from git objects, so the same check can be replayed over any past merge.
"""
import subprocess
import sys
from pathlib import Path

from diff_contract import review_diff, review_tree, viewer_script

ROOT = Path(__file__).resolve().parents[2]
HEADER_SUFFIXES = ('.js', '.mjs', '.cjs', '.py')


def git(*args, root=ROOT):
    """Run git in the repository and return its text output."""
    return subprocess.check_output(['git', '-c', 'core.quotepath=off', *args], text=True, cwd=root, errors='replace')


def blob_text(head, name, root=ROOT):
    """Text of a file at a commit."""
    return git('show', f'{head}:{name}', root=root)


def blob_size(head, name, root=ROOT):
    """Size in bytes of a file at a commit."""
    return int(git('cat-file', '-s', f'{head}:{name}', root=root).strip())


def collect(base, head='HEAD', root=ROOT):
    """Diff text, changed paths, added files and post-change viewer sources between two commits."""
    diff = git('diff', '--no-ext-diff', '--no-renames', '--unified=0', base, head, root=root)
    changed = git('diff', '--no-renames', '--name-only', base, head, root=root).splitlines()
    added_names = git('diff', '--no-renames', '--name-only', '--diff-filter=A', base, head, root=root).splitlines()
    present = set(git('diff', '--no-renames', '--name-only', '--diff-filter=d', base, head, root=root).splitlines())
    added = {}
    for name in added_names:
        text = None
        if name.endswith(HEADER_SUFFIXES):
            text = blob_text(head, name, root=root)
        added[name] = (blob_size(head, name, root=root), text)
    sources = {}
    for name in changed:
        if name in present and viewer_script(name):
            sources[name] = blob_text(head, name, root=root)
    return diff, changed, added, sources


def check(base, head='HEAD', root=ROOT):
    """Return contract errors for the change from base to head."""
    diff, changed, added, sources = collect(base, head, root=root)
    return review_diff(diff, sources) + review_tree(changed, added)


def main(argv):
    """Command-line entry point."""
    base = argv[1]
    head = argv[2] if len(argv) > 2 else 'HEAD'
    errors = check(base, head)
    print('\n'.join(errors) if errors else 'Diff contract passed')
    return 1 if errors else 0


if __name__ == '__main__':
    sys.exit(main(sys.argv))
