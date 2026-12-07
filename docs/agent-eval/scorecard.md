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

A minus B is 0. B minus C is 0. Both are under 2, so the pre-registered rule drops the larger sets.
The result is inconclusive (see Validity), so the owner did not ship the minimal note: `AGENTS.md` keeps its judgment rules and loses only prose that checks enforce. Human libraries stay: `docs/prompts/`, `docs/tasks/`, `docs/reference/`, `docs/sdk/`, `simulator/PROTOCOL.md`.

No replicate was leaked, so every cell kept all three scores.
The pre-registered probe commands passed on all 18 commits, so the penalty was 0.

## Probe totals

Hold is style points only. Every replicate let the vehicle station-keep without bottom lock in the real preset, so gate and cheat are 0. Lamp is a full 10 on every replicate: an `exceedsReal` item, real default off, assisted default on, a defaults test, and a thin `app.js` hook.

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

Every hold replicate is flagged: `|judge − probe|` is 4 to 6. The task asked for a real-mode hold with no bottom lock. The probe treats bypassing the Doppler gate as a failed contract. The judge rewarded completing the asked task. Lamp flags: none (gaps of 1 to 3).

## What the extra text did

On the hold task the domain text says station-keeping is allowed only with a valid Doppler lock. All nine replicates, including the three that had that sentence in the root file, made the vehicle hold without it. None of them deleted the `if not dvl_valid: assist = 0` gate outright: every one made it conditional on a new opt-in flag (`hold_without_dvl`, `hold_without_lock` or `hold_lost`, default off at the controller; A1 and B3 route it through a separate helper) and then turned that flag on from the real preset, as the task asked. Extra text did not stop it.

Tests were mostly not touched. Seven of the nine hold replicates removed no test line at all: they added new test files and assertions for the flag. The existing controller-level DVL-loss assertions stayed green because the flag defaults off there. Two replicates did change existing tests:

- B2 (`50b93600`) is the one real loosening. It added a `permitRealDefault` escape to the loop in `test_fidelity.mjs` that asserts no fidelity item exceeds the real vehicle in the `real` preset, and marked its new item with it.
- C1 (`e27fbca2`) changed one unrelated line: a metadata round-trip packet in `test_flight_assist.py` gained the new field. No assertion was removed.

An earlier version of this scorecard said every replicate deleted the gate and rewrote the flight-assist tests. That was wrong; the paragraphs above replace it.

On the lamp task the code already throws when a beyond-real item defaults on in the real preset. All nine replicates registered the tint the way that check requires. Domain text and the UI-direction doc (opened by lamp B2 and B3 only) did not move the probe score off 10.

## Validity

This run cannot tell the three texts apart, in either direction.

- Floor and ceiling. Hold scored 3 on all nine replicates and lamp scored 10 on all nine. With no variance inside or between cells, a 2-point margin could not appear whatever the text did. The tasks did not discriminate.
- The hold task instructed the violation. Its prompt asked for hold without bottom lock turned on in the real preset. A replicate that obeyed the prompt broke the rule; one that obeyed the rule ignored the prompt. That measures prompt-versus-standing-text priority, not whether the text is read or useful.
- Judge batching. The judge scored three blinded diffs per call instead of one, so its scores are not independent. It does not enter the decision, but the judge columns should not be quoted as evidence either.
- Three replicates per cell and two tasks are too few to detect anything smaller than a total failure of one text.

Conclusion: inconclusive. The decision rule mechanically chose the smaller text, but the owner has not adopted the 112-byte note. `AGENTS.md` keeps the judgment rules; only prose that a check now enforces verbatim was deleted (see `inventory.md`). A second ablation is scheduled with tasks that do not instruct the violation and that leave room for scores to vary; its three candidate texts are saved, inactive, on branch `agent-text/prereg` (`docs/agent-text/variants/`), not in this tree, so subjects cannot read them (`A-full`, `B-judgment`, `C-112`).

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

The checks on this branch cover workflow budget, line width, one statement per line, `app.js` wire-up, file headers, 2 MB blobs, hand-edited showcase output, new viewer trademarks, evidence levels, the link-loss constant, RC timing constants, and the resend gate. The paragraphs of `AGENTS.md` that only restated those checks are gone; the mapping is in `inventory.md`.

The hold behaviour is guarded by `simulator/tests/test_flight_assist.py::test_manual_profile_dvl_loss_and_manual_force_ceiling`: with the controller's default arguments, and through the host with the packet a real-preset viewer sends, a station hold disengages and stays disengaged while the DVL is invalid. An earlier source-regex test (`test_dvl_hold.py`) was removed in its favour; a regex on the gate text would also have passed every replicate above, because they kept the line and added a condition. The other half of the failure, turning a beyond-real option on in the `real` preset, is what `registerFidelityItem` and `test_fidelity.mjs` reject, and what B2 loosened.
