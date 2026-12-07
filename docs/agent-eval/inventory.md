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

## Claim-by-claim audit and the checks added after the ablation

A second audit (branch `task/agent-text-audit`) classified every claim of `main`'s `AGENTS.md` and
`docs/prompts/R0-common.md` as RESTATES, ENFORCEABLE or JUDGMENT, and added checks in `tools/agent_rules/` only
where the checks above leave a gap. Those run from `python tools/run_checks.py` (any tier, `--kind all|unit`) and so
in the Backend CI job; `python tools/agent_rules/run.py --list` lists them.

### `AGENTS.md` (main, 11 242 bytes)

| # | Claim | Class | Enforced by |
|---|---|---|---|
| A1 | Two products: internal training + SDK sandbox; Steam release | JUDGMENT | Not enforced. The ablation found no effect |
| A2 | Match the real ROV; check `real-rov-research.md` and `own/` first; otherwise state the assumption in the PR | JUDGMENT | Not enforced |
| A3 | Real mode is the baseline: stick = thrust, closed-loop depth/heading, hold only with a valid DVL, onboard view, tether force, video delay | JUDGMENT / RESTATES | `test_flight_assist.py` (DVL loss through the host), `test_fidelity.mjs`, `test_protocol_doc.py` |
| A4 | Assists and beautification can be switched off; off = real | ENFORCEABLE | `registerFidelityItem` throws; **`agent_rules:fidelity_defaults`** |
| A5 | X1 parameters are provisional; no other vendor's numbers as X1 facts | ENFORCEABLE (partly) | `qysim/evidence.py` + `test_evidence.py` (#173) |
| A6 | Gamification only in the assist and presentation layers | JUDGMENT | Partly guarded by **`agent_rules:protocol_fields`** |
| A7–A8 | Directory table, fixed 0.01 s step | RESTATES | The tree, `qysim` |
| A9 | `docs/showcase/` is generated | ENFORCEABLE | `diff_contract.py` |
| A10–A13 | Branch, PR title, PR description, task scope, reviewer merges | JUDGMENT (process) | Not enforced (needs PR metadata or review) |
| B1–B2 | Draft PRs; test locally before pushing | RESTATES / JUDGMENT | Workflows skip drafts |
| B3–B5 | No paid runners on PR/push; timeouts; cancel-in-progress; browser path filter | ENFORCEABLE | `repo_contract.py` |
| H1a | Existing `PROTOCOL.md` fields and `sdk_mock` behaviour must not break | ENFORCEABLE | `test_protocol_doc.py`; **`agent_rules:protocol_fields`** (frozen `protocol_fields.json`: 13 viewer message types, 9 RC keys, 190 state names, 6 `state.assist` fields, 19 SDK classes, 3 SDK request types; each must stay in `PROTOCOL.md` and in the host or `sdk_mock` sources) |
| H1b | New fields optional; update `PROTOCOL.md` | JUDGMENT | No wire schema to diff against |
| H2a | Tests pass; new backend logic has tests | ENFORCEABLE | CI; **`agent_rules:backend_tests`** (15 or more new code lines in `simulator/qysim/` and no change under `simulator/tests/`) |
| H2b | Do not delete, skip or loosen tests | ENFORCEABLE (delete/skip) / JUDGMENT (loosen) | **`agent_rules:tests_kept`** (deleted test files, net loss of test functions, new skip markers; a platform-conditional `skipTest` is allowed) |
| H3 | `app.js` gets only an import and a call; no reformatting | ENFORCEABLE | `diff_contract.py` (line kinds); **`agent_rules:app_js_budget`** (net growth at most 40 lines per branch, at most 5 whitespace-only rewrites) |
| H4 | One statement per line, 120 characters, header comment, named functions | ENFORCEABLE / JUDGMENT (named functions) | `diff_contract.py` (viewer JS lines, headers under `simulator/`) |
| H5a | No bundlers or frameworks | ENFORCEABLE | `repo_contract.py` (viewer `package.json`); **`agent_rules:npm_licences`** (bundler and framework packages in any lockfile) |
| H5b | npm licences MIT/BSD/Apache/zlib/CC0 | ENFORCEABLE | **`agent_rules:npm_licences`** (every new lockfile entry; `package.json` changes need the lockfile) |
| H5c | Third-party assets recorded in `CREDITS.md` | ENFORCEABLE | **`agent_rules:asset_credits`** (new files under `viewer/models/`, `viewer/audio/`) |
| H6 | No build output, `node_modules`, recordings; new files over 2 MB need a reason | ENFORCEABLE | `diff_contract.py` (2 MB); **`agent_rules:generated_files`** |
| H7 | User-visible strings centralised | ENFORCEABLE | `simulator/tools/i18n_extract.py --check --integrated`. Not wired: it fails on current `main` (`KeyError: 'training.editor'` after X6) |
| H8 | No vendor or model names in new code and UI text | ENFORCEABLE | `diff_contract.py` (viewer JS); **`agent_rules:brand_strings`** (locale JSON, HTML, desktop prose literals; terms in `brand_denylist.txt`, as in `test_brand_*.mjs`) |
| F1, F3 | Assist fields and `state.assist` semantics | RESTATES | `PROTOCOL.md`; names frozen by `protocol_fields` |
| F2 | Send `assist`/`profile` only when `state.assist` is an object | ENFORCEABLE | `input_layer.mjs`; **`agent_rules:rc_assist_gate`** (the guard stays in `assistFields`, and no RC packet builder sets the fields directly) |
| G1 | `fidelity.js` is the only real/assisted switch | ENFORCEABLE | **`agent_rules:fidelity_single_source`** (`rov.fidelity` literals, `?fidelity` reads and realism storage keys outside `fidelity.js` and `saves/registry.js`) |
| G2–G3, G6, G8 | Presets, precedence, API, panel, test command | RESTATES | `fidelity.js`, `test_fidelity.mjs` |
| G4–G5 | Subscribe rather than read once; anything beyond the real vehicle registers an item | JUDGMENT | Runtime throw covers "off in real" |
| G7 | `camera_rig.js` and `state_buffer.js` have no relative imports | ENFORCEABLE | `repo_contract.py` |
| R1–R2, R5 | Commands, tiers, environment variables | RESTATES | `run_checks.py`, `_browser.py` |
| R4 | Browser scripts use `_browser.py`: no direct launch, no fixed ports | ENFORCEABLE | `repo_contract.py` (launch); **`agent_rules:browser_helpers`** (host:port literals outside docstrings; one allowlisted fixture script) |
| I1–I2 | Heartbeat timings; about 2.6 s lock for a frozen page; stop-repeat conditions | RESTATES | `test_rc_scheduler.mjs`, `rcResendLive`, `link_loss.py` (#173). The owner's approval of the 2.6 s trade-off is not recorded anywhere now |

### `docs/prompts/R0-common.md` (5 398 bytes, unchanged)

| Claim | Class | Enforced by |
|---|---|---|
| Owner's verdict, reading list, eight cold-open standards, comparison table | JUDGMENT | Review |
| Standard 6: presentation writes no fidelity or `localStorage` | ENFORCEABLE | `fidelity_single_source` |
| Physics, SDK and existing fields unchanged; register fidelity items; `app.js` and style | ENFORCEABLE (repeats AGENTS) | As H1, A4, H3, H4 above |
| i18n in four locales, `i18n_extract.py --check --integrated` | ENFORCEABLE | As H7 (currently failing on `main`) |
| Pacing logic as DOM-free modules with `node --test` | JUDGMENT | Review |
| Backend tests; no deleted or skipped tests; no vendor names; CC0 assets in `CREDITS.md` | ENFORCEABLE | `backend_tests`, `tests_kept`, `brand_strings`, `asset_credits` |
| `browser_gpu_bench.py --check` within `perf_budgets.json`; UHD 620 at 30 fps | ENFORCEABLE (needs a GPU) / JUDGMENT | Manual |
| Verification commands, `ROV_BROWSER_TIMEOUT_SCALE` | RESTATES | `run_checks.py`, `_browser.py` |
| New gameplay needs a smoke that passes twice; screenshots and contact sheet; merge bar | JUDGMENT | Review |

Recommendation: R0's engineering section repeats `AGENTS.md`. Those rules are enforced (see the table), so R0 can shrink to the eight standards, the pacing-module rule, the
performance budget and the delivery bar. Not done here.

### Other files agents are pointed to

| File | Bytes | Recommendation |
|---|---:|---|
| `docs/design/ui-direction.md` | 6 331 | JUDGMENT design direction; keep. Delete the stale 「現況的問題（2026-11）」 section. "No emoji icons" and the CSS tokens could become lints |
| `docs/ci/timings.md` | 12 978 | Measurement report; tier contents restate `check_matrix.py`. Keep for people |
| `simulator/viewer/input/README.md` | 7 368 | Module doc; keep. Add the owner-approved 2.6 s trade-off here |
| `simulator/viewer/fx/README.md` | 19 650 | Module doc with an assumptions list (domain); keep |
| `simulator/README.md` | 17 719 | Human quick start; keep |
| `docs/prompts/README.md` | 7 793 | Keep the scene rules (JUDGMENT); move the stale queue tables out of the must-read file |
| `docs/reference/*` | — | Domain research; classified only |

### Rules that stay prose

Realism decisions; "must register a fidelity item" (nothing static can tell that a feature goes beyond the real
vehicle); subscribe rather than read once; optional new protocol fields plus a `PROTOCOL.md` update (no wire schema);
do not loosen tests; named functions; branch and PR title format (needs PR metadata); scope, PR description,
screenshots and the merge bar (review); GPU performance budget (needs a GPU).

## `AGENTS.md` as shipped (judgment rules kept)

The ablation was inconclusive (`scorecard.md`, Validity), so the owner kept `main`'s `AGENTS.md` and deleted only the
prose that a check now enforces as written: 11 242 bytes before, 10 159 after. Every judgment rule stays: the real-mode
baseline, gamification only in the assist and presentation layers, X1 values provisional, read the references and
mark assumptions, the licence allowlist and `CREDITS.md`, centralised user-visible strings, no loosened tests, PR
description, verification and screenshots, scope, the merge gate, the assist and fidelity semantics, and the heartbeat
trade-off. Hard-rule numbers 1–8 are unchanged, so citations such as "AGENTS.md rule 8" still hold. One line was added:
run `python tools/run_checks.py --changed` before pushing.

| Deleted from `AGENTS.md` | Enforced by |
|---|---|
| Directory table: "功能 PR 不得修改" (`docs/showcase/`) | `simulator/tools/diff_contract.py` showcase rule (a change needs `build_showcase.py` or its `.build-stamp`) |
| CI: no Windows/macOS runner on `pull_request`/`push`; only `workflow_dispatch` or version tags | `tools/repo_contract.py` `workflow_errors` (matrix, flow-style `on:`, versioned labels; tags-only push allowed) |
| CI: new workflows set `timeout-minutes` and `cancel-in-progress: true` | `tools/repo_contract.py` `workflow_errors` |
| Rule 3: "`app.js` 只留最小的 import 與呼叫。不要重新排版" | `diff_contract.py` app.js rule; `agent_rules:app_js_budget` (whitespace-only rewrites, net growth) |
| Rule 4: one statement per line, 120 characters, file header, "do not copy the crammed style" (viewer JS, new `simulator/` modules) | `diff_contract.py` (added viewer lines; `header_error` for new `simulator/` sources) |
| Rule 5: "不加打包工具與框架：前端維持原生 ES modules" | `repo_contract.py` `bundler_errors`; `agent_rules:npm_licences` (banned bundler and framework packages) |
| Rule 6: the list of build output, `node_modules`, recordings, 2 MB (now one line pointing at the checks) | `agent_rules:generated_files`; `diff_contract.py` 2 MB blob limit |
| Assist contract: "前端送出條件（重要）" | `agent_rules:rc_assist_gate`; `simulator/tests/input_layer.mjs` |
| Fidelity: `camera_rig.js` / `state_buffer.js` have no relative imports | `repo_contract.py` `data_url_import_errors`; `diff_contract.py` |
| Local run: launch browsers only through `_browser.py`, no fixed ports | `repo_contract.py` `chromium_launch_errors`; `agent_rules:browser_helpers` |
| Heartbeat: 33 ms sampling, 100 ms renew, 150 ms resend | `simulator/tests/test_rc_scheduler.mjs` (exact `RC_TIMING` values) |

Kept although partly checked, because the check does not cover the whole sentence: the browser-workflow `paths` rule
(only `browser.yml` is checked), rule 2 (loosening is not detectable), rule 8 (design appearance), the resend stop list
(`rcResendLive` does not cover the controller bridge), and the fidelity single-source rule.

The three texts for the second ablation are saved, inactive, on branch `agent-text/prereg` (`docs/agent-text/variants/`), not in this tree, so subjects cannot read them: `A-full` (`main`,
11 242 bytes), `B-judgment` (the shipped file above) and `C-112` (the 112-byte note from #173).
