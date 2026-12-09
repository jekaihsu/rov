"""Run every agent rule and print each violation with its rule, file:line and how to fix it.

Usage: python tools/agent_rules/run.py [--base origin/main] [--no-diff] [--rule NAME ...] [--list]
Exit code 0 when clean, 1 on violations, 2 when the base revision cannot be resolved.
"""
import argparse
from pathlib import Path
import sys
import time

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from agent_rules import rules_change, rules_repo  # noqa: E402
from agent_rules.core import Context, GitError, ROOT  # noqa: E402

DIFF_RULES = rules_change.RULES
REPO_RULES = rules_repo.RULES


def all_rules():
    return {rule.__name__: rule for rule in DIFF_RULES + REPO_RULES}


def run(context, names=None):
    """Return (rule name, violations, seconds) for the selected rules."""
    results = []
    for name, rule in all_rules().items():
        if names and name not in names:
            continue
        if rule in DIFF_RULES and not context.diff_enabled:
            continue
        started = time.monotonic()
        violations = list(rule(context))
        results.append((name, violations, time.monotonic() - started))
    return results


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--base', default='origin/main', help='comparison base for diff rules')
    parser.add_argument('--no-diff', action='store_true', help='skip diff rules (whole-tree rules only)')
    parser.add_argument('--rule', action='append', help='run only this rule (repeatable)')
    parser.add_argument('--list', action='store_true', help='list rules and what they enforce')
    args = parser.parse_args(argv)
    if args.list:
        for name, rule in all_rules().items():
            kind = 'diff' if rule in DIFF_RULES else 'tree'
            print(f'{name:24} [{kind}] {rule.__doc__.strip().splitlines()[0]}')
        return 0
    try:
        context = Context(ROOT, args.base, diff=not args.no_diff)
    except GitError as error:
        print(f'agent rules: cannot resolve base {args.base!r}: {error}', file=sys.stderr)
        print('fix: git fetch origin main, or pass --base <ref>, or --no-diff for tree rules only', file=sys.stderr)
        return 2
    results = run(context, set(args.rule or ()))
    failures = 0
    for name, violations, seconds in results:
        for violation in violations:
            print(violation.render())
        failures += len(violations)
        status = 'ok' if not violations else f'{len(violations)} violation(s)'
        print(f'  {name}: {status} ({seconds:.2f}s)', file=sys.stderr)
    base = context.base[:12] if context.base else 'none'
    print(f'agent rules: {len(results)} rules, {failures} violation(s), base {base}', file=sys.stderr)
    return 1 if failures else 0


if __name__ == '__main__':
    sys.exit(main())
