# Mission workflow

`chef …` is the [bundled CLI](../../skills/mission/references/cli.md). The runtime entrypoint names tools, roles, transcripts, and the VCS wrapper.

Follow the adapter stages. If the adapter omits stages, use feature check, design, implementation, review.

Gate approvals are `confirm-*` records. `ask-*` is only for questions between gates.

| Gate | Approval |
| --- | --- |
| A | Once after design finishes. Skip A when the adapter has no design stage. |
| A skip | A bug fix with an approved spec can skip A. |
| B | The plan. This is not submit approval. Small missions and bug fixes use a one-line approval. |
| C | The reviewed result. Submit only when this gate asks for it. Small missions and bug fixes use a one-line approval. |

## Always

SessionStart repeats this section while a mission is ACTIVE.

- Enter with `mission enter` before any project write. When the user asks for a mission, enter at any size; S opens with a warning.
- The coordinator writes records, dispatches, and reports. It does not edit project files. Design (A) and plan (B) content comes from an author role. The coordinator may apply answer-driven document edits. An answer-only document change gets machine checks only; any other publish still needs review.
- During a mission, delegate with `dispatch` only. Agent/Task is blocked (`mission_dispatch`). A host-disabled role is `runtime_disabled`. A model from another runtime is `foreign_model`.
- An author does not judge its own work. The first confirm or plan publish gets machine checks plus one `reviewSmall` review. An answer-only document change gets machine checks only; any other publish still needs review. Unchanged text reopens only for evidenced Medium+. Suggestions do not block and are not applied in the loop.
- A, B, and C are the user's approvals. Do not skip or self-approve them. Do not infer approval of a gate or an irreversible action. Only the user waives a gate, for one mission, recorded with `decision add`.
- Record questions, answers, and approvals with the question CLI. A chat-only question or approval is not a record.
- Three review rounds or a passed timebox: record a note and continue. An answer-only document change gets machine checks only; any other publish still needs review.
- After compaction, if this session still owns ACTIVE, skip `enter`/`resume` and guideline re-reads; run `mission context`.
- When a user answer confirms or changes a rule, overwrite that topic in `spec.md`. Check `spec.md` and the premise path from `mission context` before asking or writing a design. Leave one-off operational notes out of it.

## Entry

Run `mission enter` with the flags in `chef mission enter --help`. `continue` means read the adapter and open or resume. `delegate` with `launched: true` stops the parent; the slot session enters with its own id. Report `needs-input` or a failure and do not open. The receipt lasts 10 minutes and must match that open or resume. See [mission-entry.md](../../skills/mission/references/mission-entry.md). A different session does not take over a registered mission.

Adapters merge as in [adapter-schema.md](../../skills/mission/references/adapter-schema.md). A missing adapter or `schema != 1` stops; use adapter-init. One reference bundle of real paths is shared by implementation and review. Do not copy private project material into this plugin.

Confirm that another window is not still running before resume or close. Approved stale close is `close-stale --force-close-stale`. Preview a blocked reservation with `chef mission recover`. `--force-takeover` waits for the user and leaves the unit and edits in place. See [cli.md](../../skills/mission/references/cli.md).

## Transitions

Run one `mission open`, `resume`, or `close` from the working root; flags are in `chef mission --help`. Hooks do not write ACTIVE. After a successful open, `chef mission init --tier <M|L> --goal "<goal>"`. S is one or two files and opens with a warning when the user asks for a mission. Ids are `YYYYMMDD-<slug>`.

## Records

| Record | What it holds |
| --- | --- |
| `mission.md` | Goal, stage, approvals. Keep the `## 목표` heading. |
| `spec.md` | Current confirmed spec. Overwrite topics in place. |
| `units.tsv`, `ledger.tsv`, `decisions.tsv` | Briefs, verdicts, decision history. CLI only. |
| `questions/<id>.json` | Questions and answers. Question CLI only. |
| `confirm-*.md`, `ask-*.md`, `details/`, `report.md` | Human documents. See [question-records.md](../../skills/mission/references/question-records.md) and [human-writing.md](../../skills/mission/references/human-writing.md). |

Do not edit a TSV or question JSON to force a result. Other flags are in `chef <command> --help`. With `guard.p4Client.require`, p4 writes go through `<p4-wrapper>`.

## Dispatch

Chef prepends the fixed brief; write only the goal and delta. Config chooses the runtime, model, and effort. Dispatch every role with `dispatch <unit> --role <role>`. A new host call launches another same-role job; the same call collects it. Read-only jobs may overlap. The command blocks until the worker exits; background it when the host can. Flags are in `dispatch --help`. Read `resultFile`. Workers write temp files in `CHEF_WORKER_SCRATCH` and durable artifacts in `CHEF_WORKER_EVIDENCE`. See [cross-runtime-workers.md](../../skills/mission/references/cross-runtime-workers.md) and [usage-policy.md](../../skills/mission/references/usage-policy.md).

Review binds the current unit files; attach a current passing receipt when one exists. Document-only units run machine checks, then `reviewSmall`. Code units need a verifier receipt before `complete`. A bound follow-up keeps that review role; config for that role at stage `followup` chooses model and effort. The follow-up prompt carries prior findings, the diff, and the structured JSON result.

## Work

Research is read-only. Publish A once after design finishes, as `confirm-A`. Revise that same document. Skip A when the adapter has no design stage, or a bug fix has an approved spec.

B is a plan of units that can finish within an hour, added with `unit add`. Parallel units have disjoint files. Implementation starts from `reference snapshot` and `brief <id> --references <bundle>`. Use implementSmall for a fully specified small change. Verification, review, and `complete` are in [verification-workflow.md](../../skills/mission/references/verification-workflow.md). Tests alone are not completion.

After the units, one integration review and one read-only audit. C is the human report and lists held units with ledger reasons. Close needs confirmation C, no `todo` or `doing` units, and a non-empty ledger. Before submit or sync, finish each unit: implement and review, plus verifier for code units, then `complete`. A submit request covers the named changelists only. Then `mission set --state 닫힘` and close. Plan approval is not submit approval.

## Decisions and stops

`questions/<id>.json` is the record. Publish and answer through the question CLI. Record a reversible choice with `decision add` and continue. Stop to ask when the action is irreversible (submit, delete, send, deploy), the approved goal or scope must change, or a skill requires a gate.

On stop, hold unfinished units, `mission set --state 중단`, then close.
