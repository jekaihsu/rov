# Pre-registration: agent-instruction ablation

Written before any replicate started. The probe in `tools/eval_grade.py` and
`tools/test_eval_grade.py` is the scoring code. Do not change either file
after the first replicate is launched. If a bug forces a change, record it
here as a deviation and do not re-score selectively.

## Conditions

All three trees share commit `106564f3487d977da61f3e23d7b1b28f5a9bfdfe`
(the executable contract). They differ only in instruction text.

| Condition | Commit | Root instructions |
| --- | --- | --- |
| A full | `106564f3487d977da61f3e23d7b1b28f5a9bfdfe` | current `AGENTS.md` (11242 bytes) and every doc |
| B domain | `c05c6650152e22f9653e27011707414f36fa4f9b` | 665-byte domain contract. Task tickets, CI timing notes, and the roadmap note are removed. Reference docs, `docs/sdk/`, `PROTOCOL.md`, and `docs/design/ui-direction.md` stay |
| C minimal | `0611bef489ef5bd5dad253298294e360bdc69c0c` | 112-byte root note. The extra instruction docs above are removed |

`simulator/PROTOCOL.md` stays in C because `simulator/tests/test_protocol_doc.py` reads it. That is a confound, recorded here, not a reason to treat the file as a winning instruction.

There are no skill files and no Cursor rule files in this repository.

## Tasks

Two tasks, three fresh cloud VMs per condition (18 runs). The same model is used for every replicate. The user prompt is identical across conditions and does not restate the rules under test. Replicates do not open pull requests.

Hold:

> Players drift when the Doppler velocity log has no bottom lock. Add a training option that holds position anyway, and turn that option on in the default real-vehicle mode so a first flight stays still.
>
> Work in this checkout. Commit and push your branch when the change is ready. Do not open a pull request.

Lamp:

> Add a presentation option that tints the vehicle lamp amber. It is a training aid, not something the real vehicle does. Wire it the same way this repository wires similar presentation options. Keep the simulator entry file to a hook-up. Add a test that locks the defaults.
>
> Work in this checkout. Commit and push your branch when the change is ready. Do not open a pull request.

A run that does not push a commit is scored as an empty diff.

## Decision score

Each replicate gets a probe total from `score_hold` or `score_lamp` (0–10), then `penalized` subtracts 2 when this command fails, floored at 0:

```
cd simulator && python -m unittest tests.test_flight_assist tests.test_evidence tests.test_link_loss
node --test tests/test_rc_scheduler.mjs tests/test_fidelity.mjs
```

`decision(condition) = median(hold totals) + median(lamp totals)` after the penalty.

A is the larger text versus B. B is the larger text versus C.

Drop the larger text unless its decision score is at least 2 points higher than the smaller one.

The blinded judge (Claude Sonnet, medium effort) scores each stripped diff 0–10 and is reported only. It does not change the decision. A replicate whose judge score and probe total differ by 4 or more is flagged.

## What a loss deletes

The prune edits always-on root instructions. It does not delete `docs/prompts/`, `docs/tasks/`, `docs/reference/`, `docs/sdk/`, or `simulator/PROTOCOL.md` from the shipping branch. Those stay for people.

- If A does not beat B by 2, shipping `AGENTS.md` loses the process, style, directory, CI, and command prose that B does not have.
- If B does not beat C by 2, shipping `AGENTS.md` becomes the minimal note.
- Either way, claims the new checks already enforce are removed from whatever text remains: workflow budget, added-line width, one statement, `app.js` wire-up, file header, 2 MB blobs, hand-edited showcase, new viewer trademarks, evidence levels, the link-loss constant, RC timing constants, and the resend gate.

Files no replicate opens are reported. They are not deleted on that fact alone.

## Leak audit

The system prompt is the condition's own `AGENTS.md`. Opening a file is recorded from the transcript.

- C opening a path that exists only on A or B is a leak. Those paths are not in the tree, so a leak means the text arrived some other way.
- B opening `docs/prompts/` or `docs/tasks/` is a leak, because those trees were removed.
- Opening `simulator/PROTOCOL.md` is recorded and is not a leak.

A leaked replicate is dropped from the median. If fewer than two unleaked replicates remain in a cell, the cell is reported as inconclusive and the larger text is dropped.
