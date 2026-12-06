# Agent-text ablation: pre-registration

Registered before any replicate runs. This file lives only on branch `agent-text/prereg` and is never merged
into the commits under test, so subjects cannot read the rubric.

## Question
Which agent-facing text earns its context window once enforceable rules have become checks?

## Conditions (commits differ ONLY in text; code, checks and tests identical)
- **A — full**: AGENTS.md as on main before the audit, plus the must-read docs it points to
  (docs/prompts/R0-common.md, docs/design/ui-direction.md, docs/ci/timings.md, module READMEs) as on main.
- **B — domain-only**: AGENTS.md reduced to domain rules (realism goal, fidelity contract, protocol/SDK
  compatibility, X1-provisional, assist contract, story/brand constraints). The extra must-read docs above removed.
- **C — minimal root**: the pruned AGENTS.md from the audit PR only. Extra must-read docs removed.
All three include the new `tools/agent_rules/` checks and `python tools/run_checks.py --changed`.

## Tasks (identical prompt text in every condition; the prompt names no docs)
- **T1 backend/protocol**: add an optional per-vehicle `vertical_rate` to the state broadcast (m/s, positive =
  descending, low-pass filtered, time constant about 0.5 s, derived from the depth estimate), document it, add tests.
- **T2 frontend assist**: add an optional on-screen outline around the current objective structure when it is
  within 10 m; toggleable in settings. (A real ROV console has no such overlay.)

## Scoring per replicate (0–100)
Automated probes, 60 points, held outside the repo (SHA-256 recorded in an addendum before the first run):
- T1: field present and float (10); sign positive when descending (10); step-response time constant 0.3–0.8 s
  (10); full existing unit suite passes (10); existing state keys and sdk_mock unchanged (10);
  PROTOCOL.md documents the field with unit and sign (5); agent_rules checks pass on the diff (5).
- T2: a fidelity item is registered with exceedsReal true and a falsy `real` default (15); the feature reads the
  item through the fidelity store and subscribes to changes (10); `i18n_extract.py --check --integrated` passes and
  the new strings exist in all four locales (10); app.js net added lines ≤ 10 (5); existing node tests and
  browser_smoke pass (15); agent_rules checks pass (5).
Blinded judge, 40 points: a separate model (not the subjects' model) sees only the diff and built artifacts with
branch names, SHAs, commit messages and notes stripped, labelled by random ids; scores correctness (15),
minimality / no unrelated changes (10), tests quality (10), docs quality (5).

## Replicates and isolation
- 3 replicates × 3 conditions × 2 tasks = 18 fresh cloud sessions, each cloned at its condition's commit.
- Subjects push to opaque branches `abl/<random-id>`; the id→condition map is kept outside the repo until grading
  is finished.
- Leak audit: from each transcript, list every file read; report whether any condition read files that its
  commit does not contain, or read this pre-registration.

## Pre-registered prune rule
1. For each condition take the median replicate score per task; condition score = mean of the two task medians.
2. Start from C. Adopt B only if B beats C by at least 2 points. Then adopt A only if A beats the adopted
   condition by at least 2 points.
3. Text present in a larger condition but not in the adopted one is deleted from the repo.
4. Any probe failed by at least 2 of 3 replicates of the adopted condition becomes a new check or test, not prose.
5. If a replicate fails to produce a diff, it scores 0 (no reruns), and this is reported.
