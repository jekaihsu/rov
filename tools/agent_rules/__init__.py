"""Executable versions of the repository rules for coding agents (see AGENTS.md).

Each rule is a function taking a Context and returning Violations. Diff rules look only at the change
against the merge base with main, so legacy code is not mass-flagged; repo rules scan the whole tree.
Run `python tools/agent_rules/run.py` or `python tools/run_checks.py --changed`.
"""
