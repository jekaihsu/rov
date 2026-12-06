"""Check a pull-request diff against the executable style contract."""
import subprocess
import sys
from pathlib import Path

from diff_contract import review_diff, review_tree

base = sys.argv[1]
root = Path(__file__).resolve().parents[2]
diff = subprocess.check_output(
    ['git', 'diff', '--no-ext-diff', '--unified=0', base, 'HEAD'],
    text=True,
    cwd=root,
)
changed = subprocess.check_output(
    ['git', 'diff', '--name-only', base, 'HEAD'],
    text=True,
    cwd=root,
).splitlines()
added_names = subprocess.check_output(
    ['git', 'diff', '--name-only', '--diff-filter=A', base, 'HEAD'],
    text=True,
    cwd=root,
).splitlines()
added = {}
for name in added_names:
    path = root / name
    if not path.is_file():
        continue
    size = path.stat().st_size
    text = None
    if path.suffix in {'.js', '.mjs', '.cjs', '.py'}:
        text = path.read_text(encoding='utf-8', errors='replace')
    added[name] = (size, text)
errors = review_diff(diff) + review_tree(changed, added)
print('\n'.join(errors) if errors else 'Diff contract passed')
sys.exit(bool(errors))
