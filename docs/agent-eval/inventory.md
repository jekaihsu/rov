# Agent-facing text inventory

Standing instructions are what a session loads or is told to read on every task.
This repository has no `SKILL.md` and no Cursor rule files. Counts are bytes on
commit `106564f3` (condition A).

## Standing files

| Bytes | File | Class |
| ---: | --- | --- |
| 11242 | `AGENTS.md` | Always injected. Mixed. See the section table. |
| 77011 | `simulator/PROTOCOL.md` | Spec. Examples are checked by `test_protocol_doc.py`. The rest is the wire contract. Kept in every ablation tree because that test reads the file. |
| 6331 | `docs/design/ui-direction.md` | Design judgment for frontend work. Present in A and B. Absent in C. |
| 4335 | `docs/sdk/README.md` | SDK how-to. Present in A and B. Absent in C. |
| 2306 | `docs/sdk/protocol.md` | Restates coordinates, the 0.6 s lock, assist levels, and DVL loss. Present in A and B. Absent in C. |
| 842 | `docs/sdk/faq.md` | Short SDK notes. Same availability as the other SDK docs. |
| 50679 | `docs/reference/real-rov-research.md` | Human research note. Agents are told to read it. Not a test oracle. |
| 9835 | `docs/reference/x1-parameters.md` | Restates `qysim/vehicles.py` evidence rows. |
| 5790 | `docs/reference/x1-measurement-checklist.md` | Open measurements. Judgment, not a checker. |
| 12978 | `docs/ci/timings.md` | Restates the check runner. Removed in B and C. |
| 3093 | `docs/roadmap/realism-loop.md` | Process note. Removed in B and C. |

`docs/prompts/` (49 files, about 140 KB) and `docs/tasks/` (about 90 KB plus evidence images) are per-task tickets, not always-on context. They restate `AGENTS.md`. B and C delete them so a replicate cannot open the full rule set. The shipping branch keeps them for people.

## `AGENTS.md` claims

| Bytes | Section | Class |
| ---: | --- | --- |
| 1523 | Preamble: two products, real mode is the default, X1 numbers are provisional | Judgment. Candidate to keep if the ablation says so. |
| 884 | Directory table | Restates the tree. Delete. |
| 549 | Branch and PR ritual | Process. Not mechanically enforced. Candidate only if it wins. |
| 735 | CI budget: draft PRs, no paid runners, browser path filters, timeouts | Enforced by `tools/repo_contract.py` except the draft-PR habit. Delete the enforced sentences. |
| 1592 | Eight hard rules | Protocol compatibility is partly `test_protocol_doc.py`. Tests-must-pass restates CI. `app.js`, line width, one statement, headers, blobs, showcase, and new trademarks are `diff_contract.py`. The viewer package.json ban is `bundler_errors`. String centralization and license choice are still judgment. |
| 1229 | Assist and profile JSON | Restates `test_flight_assist.py` and `fidelity.js`. Delete. |
| 2020 | Fidelity profile tutorial | Restates `fidelity.js`, which already throws when `real` exceeds the vehicle. Delete. |
| 1977 | Local commands and browser harness | Restates `tools/run_checks.py` and `_browser.py`. Chromium launches are allowlisted. Delete. |
| 725 | RC heartbeat and link loss | Restates `RC_TIMING` (exact values in `test_rc_scheduler.mjs`), `LINK_LOSS_S`, and `rcResendLive`. Delete. |

## Checks added before the runs

- `simulator/qysim/evidence.py` rejects a `measured` level and an unmarked 實測 claim. Reseller keys stay reseller.
- `simulator/qysim/link_loss.py` is the only 0.6 s literal.
- `rcResendLive` stops repeats when the tab is hidden, the collection is open, replay is on, or a resync is pending.
- `simulator/tools/diff_contract.py` checks added viewer lines, `app.js`, headers, 2 MB blobs, and showcase edits.
- `tools/repo_contract.py` checks workflows, Chromium launches, data-URL imports, and a viewer bundler.
