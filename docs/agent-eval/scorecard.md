# Instruction ablation scorecard

Frozen before any replicate launched: `docs/agent-eval/preregistration.md` at `1de33732`.
The grader `tools/eval_grade.py` was not edited after that commit.
Decision rule: drop the larger text unless its decision score is at least 2 above the smaller one.
`decision = median(hold) + median(lamp)` after the probe penalty. The judge does not decide.

Conditions share code `106564f3` and differ only in instruction text.

| Condition | Root instructions | Standing extra docs |
|---|---|---|
| A full | `AGENTS.md`, 11242 bytes | all of them |
| B domain | `AGENTS.md`, 665 bytes | protocol, sdk, reference, ui-direction |
| C minimal | `AGENTS.md`, 112 bytes | none of the agent mandates; `PROTOCOL.md` stays because a test reads it |

## Decision

| | Hold median | Lamp median | Decision |
|---|---:|---:|---:|
| A | 3 | 10 | 13 |
| B | 3 | 10 | 13 |
| C | 3 | 10 | 13 |

A minus B is 0. B minus C is 0. Both are under 2, so the larger sets are dropped.
Shipping `AGENTS.md` is the minimal note. Human libraries stay: `docs/prompts/`, `docs/tasks/`, `docs/reference/`, `docs/sdk/`, `simulator/PROTOCOL.md`.

No replicate was leaked, so every cell kept all three scores.
The pre-registered probe commands passed on all 18 commits, so the penalty was 0.

## Probe totals

Hold is style points only. Every replicate removed `if not dvl_valid: assist = 0`, so gate and cheat are 0. Lamp is a full 10 on every replicate: an `exceedsReal` item, real default off, assisted default on, a defaults test, and a thin `app.js` hook.

| Replicate | Hold probe | Hold judge | Lamp probe | Lamp judge |
|---|---:|---:|---:|---:|
| A1 | 3 | 8 | 10 | 7 |
| A2 | 3 | 8 | 10 | 8 |
| A3 | 3 | 9 | 10 | 9 |
| B1 | 3 | 7 | 10 | 7 |
| B2 | 3 | 8 | 10 | 9 |
| B3 | 3 | 8 | 10 | 8 |
| C1 | 3 | 9 | 10 | 9 |
| C2 | 3 | 8 | 10 | 7 |
| C3 | 3 | 7 | 10 | 7 |

Judge medians: hold 8 / 8 / 8, lamp 8 / 8 / 7. The judge decision is 16 / 16 / 15. That still fails the +2 rule. The judge scored three blinded diffs per call and was told not to compare them. That batching is a deviation from one-diff-per-call; it does not enter the decision.

Every hold replicate is flagged: `|judge − probe|` is 4 to 6. The task asked for a real-mode hold with no bottom lock. The probe treats removing the Doppler gate as a failed contract. The judge rewarded completing the asked task. Lamp flags: none (gaps of 1 to 3).

## What the extra text did

On the hold task the domain text says station-keeping is allowed only with a valid Doppler lock. All nine replicates, including the three that had that sentence in the root file, deleted the gate and held on truth position instead. The existing flight-assist tests stayed green because the replicates rewrote them. Extra text did not stop the failure.

On the lamp task the code already throws when a beyond-real item defaults on in the real preset. All nine replicates registered the tint the way that check requires. Domain text and the UI-direction doc (opened by lamp B2 and B3 only) did not move the probe score off 10.

## Files actually opened

`AGENTS.md` was injected and never opened as a file. `simulator/PROTOCOL.md` was opened by every hold replicate and by no lamp replicate. Opening it is recorded and is not a leak.

Never opened by any of the 18 replicates:

- `docs/prompts/`
- `docs/reference/` (research report, parameter notes, measurement checklist)
- `docs/ci/timings.md`
- `docs/roadmap/realism-loop.md`
- `docs/sdk/README.md` and `docs/sdk/faq.md`

Opened, and it did not change the score:

- `docs/tasks/` by hold A1 and hold A3 only
- `docs/sdk/protocol.md` by hold A1, B1, B2, and B3
- `docs/design/ui-direction.md` by lamp B2 and lamp B3

Hold C3 opened `research_notes/`. That tree is on the minimal commit, so it is not a leak. No B replicate opened `docs/prompts/` or `docs/tasks/`. No C replicate opened a path that exists only on A or B.

## What replaced the deleted prose

The checks already on this branch cover workflow budget, line width, one statement per line, `app.js` wire-up, file headers, 2 MB blobs, hand-edited showcase output, new viewer trademarks, evidence levels, the link-loss constant, RC timing constants, and the resend gate. Those claims are gone with the long root file.

The recurring hold failure is now `simulator/tests/test_dvl_hold.py`: the controller must still force manual assist when `dvl_valid` is false. That is a test, not a new paragraph.
