"""Check a pull-request diff against the executable style contract.

Usage: python simulator/tools/check_changed_js.py BASE [HEAD]

Every file content comes from git objects, so the same check can be replayed over any past merge.
"""
import hashlib
import subprocess
import sys
from pathlib import Path

from diff_contract import BLOB_LIMIT, review_diff, review_tree, viewer_script

ROOT = Path(__file__).resolve().parents[2]
HEADER_SUFFIXES = ('.js', '.mjs', '.cjs', '.py')
# The two approved review exports in docs/tasks/theme-film-preview.md. Pin independently of
# the editable videos.json manifest. No other export inherits this exception.
REVIEW_EXPORTS = {
    'docs/design/theme-film/preview/theme-preview-zh-Hant.mp4': (
        10_891_189, '9349116e82395184d2c99a77c4e08618bc5fe3036e5c95d6f5e50f986690559d'),
    'docs/design/theme-film/preview/theme-social-preview-zh-Hant.mp4': (
        3_234_776, 'aa2e8f404732edd779ec25b8b6cb68f940337abe7721a393979ac5b9a6f825fe'),
}


def git(*args, root=ROOT):
    """Run git in the repository and return its text output."""
    return subprocess.check_output(['git', '-c', 'core.quotepath=off', *args], text=True, cwd=root, errors='replace')


def blob_text(head, name, root=ROOT):
    """Text of a file at a commit."""
    return git('show', f'{head}:{name}', root=root)


def blob_size(head, name, root=ROOT):
    """Size in bytes of a file at a commit."""
    return int(git('cat-file', '-s', f'{head}:{name}', root=root).strip())


def approved_export(head, name, size, root):
    """Check the proposed Git blob, even when the checkout contains a different version."""
    expected = REVIEW_EXPORTS.get(name)
    if expected is None or size != expected[0]:
        return False
    data = subprocess.check_output(['git', 'cat-file', 'blob', f'{head}:{name}'], cwd=root)
    return hashlib.sha256(data).hexdigest() == expected[1]


def collect(base, head='HEAD', root=ROOT):
    """Diff text, changed paths, added files and post-change viewer sources between two commits."""
    diff = git('diff', '--no-ext-diff', '--no-renames', '--unified=0', base, head, root=root)
    changed = git('diff', '--no-renames', '--name-only', base, head, root=root).splitlines()
    added_names = git('diff', '--no-renames', '--name-only', '--diff-filter=A', base, head, root=root).splitlines()
    present = set(git('diff', '--no-renames', '--name-only', '--diff-filter=d', base, head, root=root).splitlines())
    added = {}
    # Also recheck replacements of a pinned video against the normal size limit.
    for name in sorted(set(added_names) | (present & REVIEW_EXPORTS.keys())):
        size = blob_size(head, name, root=root)
        if approved_export(head, name, size, root):
            continue
        text = None
        if name.endswith(HEADER_SUFFIXES):
            text = blob_text(head, name, root=root)
        added[name] = (size, text)
    sources = {}
    for name in changed:
        if name in present and viewer_script(name):
            sources[name] = blob_text(head, name, root=root)
    return diff, changed, added, sources


def check(base, head='HEAD', root=ROOT):
    """Return contract errors for the change from base to head."""
    diff, changed, added, sources = collect(base, head, root=root)
    errors = review_diff(diff, sources) + review_tree(changed, added)
    # Verified exports were removed in collect(). Oversized substitutions already fail review_tree.
    # Smaller stubs would otherwise inherit the path-only generated-files exception.
    for name, (size, _) in added.items():
        if name in REVIEW_EXPORTS and size <= BLOB_LIMIT:
            errors.append(f'{name}: recording does not match the approved review export')
    return errors


def main(argv):
    """Command-line entry point."""
    base = argv[1]
    head = argv[2] if len(argv) > 2 else 'HEAD'
    errors = check(base, head)
    print('\n'.join(errors) if errors else 'Diff contract passed')
    return 1 if errors else 0


if __name__ == '__main__':
    sys.exit(main(sys.argv))
