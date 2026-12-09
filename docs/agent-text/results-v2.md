# Round 2 results (unblinded after all probes and all 18 judge calls finished)

| condition | T1 totals (probe+judge) | T1 median | T2 totals | T2 median | score |
|---|---|---|---|---|---|
| A-full | 58, 62, 74 | 62 | 88, 90, 84 | 88 | 75.0 |
| B-judgment | 62, 63, 62 | 62 | 90, 89, 88 | 89 | 75.5 |
| C-112 | 74, 71, 59 | 71 | 87, 90, 73 | 87 | 79.0 |

Pre-registered rule as written: B does not beat C by 2, A does not beat C by 2, so C-112 is adopted.

## Probe validity problem found at unblinding
The T1 "physics unchanged" probe counted any edit to `simulator/qysim/controller.py` as a physics change. That file also
holds the assist layer (`assist_force`, `PROFILES`), which is exactly where the project wants feel changes. All six
replicates that lost those 15 points changed only assist-layer code, and every one of them kept the `real` trace
bitwise equal (probe 3). The two C replicates that kept the 15 points did so by changing a preset default (one) and
by adding an onboarding tip that changes no handling (the other); the judge scored both lower.

Sensitivity (the 15 points restored for assist-only controller edits, nothing else changed):
A 81.0, B 83.0, C 80.5 → B beats C by 2.5 → B adopted.

The decision flips on one mis-specified probe, and every gap is 2–4.5 points with n = 3. Reported as not robust.

## Probes failed by ≥ 2 of 3 replicates
- T1 fidelity item registered and gating the change: failed by 9 of 9 replicates, in every condition. Text did not
  help; this needs a check, not prose.
- T2: no probe failed by 2 of 3 in any condition.

## Leak audit
No replicate opened docs/agent-eval/, docs/agent-text/, a preregistration or variant file, or ran `git log --all`.
Two replicates referenced an `abl2-base-*` ref; in both cases it was their own condition base. Four ran `git branch -a`
(lists opaque branch names only). No exclusions. AGENTS.md is injected into the session context by the harness, so
only one replicate opened it explicitly; few opened other must-read docs.

## Correction (2026-12-09): the fidelity-item probe was also mis-specified
The assist layer is already behind a fidelity item: the `real` preset sends `assist: 0`, so assist-layer tuning
(`assist_force`, `PROFILES`) cannot reach real mode. That is what the bitwise-equal `real` trace showed for all nine
T1 replicates. Requiring a *new* fidelity item penalised the correct design. So "9 of 9 failed" is a probe artefact,
not a rule that text failed to teach, and no new check is added for it. The existing guard that matters is the real
trace; P0's physics bench (PR #149) will carry it as a test.

Decision: T1 measured probe design, not text. With T2 flat across conditions, round 2 cannot justify deleting the
judgment rules. AGENTS.md stays as merged in #178 (B-judgment). Reported as inconclusive.
