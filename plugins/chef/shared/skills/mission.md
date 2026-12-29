# Mission workflow

`chef …` is the [bundled CLI](../../skills/mission/references/cli.md). The runtime entrypoint names tools, roles, transcripts, and the VCS wrapper. Hermes uses its [entrypoint](../../hermes/skills/mission/SKILL.md); approvals and evidence are the same.

Follow the adapter stages. If the adapter omits stages, use feature check, design, implementation, review.

Gate approvals are `confirm-*` records. `ask-*` is only for questions between gates.

| Gate | Approval |
| --- | --- |
| A | After each design stage. Skip A when the adapter has no design stage. |
| A skip | A bug fix with an approved spec can skip A. |
| B | The plan. This is not submit approval. |
| C | The reviewed result. Submit only when this gate asks for it. |

## Always

SessionStart repeats this section while a mission is ACTIVE.

- Enter with `mission enter` before any project write. When the user asks for a mission, enter at any size; S opens with `--force-tier`.
- The coordinator writes records, dispatches, and reports. It does not edit project files. Design (A) and plan (B) content comes from an author role. The coordinator may apply answer-driven document edits, then one narrow re-review.
- During a mission, delegate with `dispatch` only. Agent/Task is blocked (`mission_dispatch`). A host-disabled role is `runtime_disabled`. A model from another runtime is `foreign_model`.
- An author does not judge its own work. Confirm and plan documents get machine checks plus one small independent semantic review. Unchanged text reopens only for evidenced Medium+. Suggestions do not block and are not applied in the loop.
- A, B, and C are the user's approvals. Do not skip, infer, or self-approve them. Only the user waives one, for one mission, recorded with `decision add`.
- Record questions, answers, and approvals with the question CLI. A chat-only question or approval is not a record.
- Three review rounds or a passed timebox means stop, diagnose, and ask; it never permits publishing without review.
- After compaction, if this session still owns ACTIVE, skip `enter`/`resume` and guideline re-reads; run `mission context`.
- When a user answer confirms or changes a rule, overwrite that topic in `spec.md`. Check `spec.md` before asking or writing a design. Leave one-off operational notes out of it.

## Entry

```text
chef mission enter --runtime <runtime> --project "<cwd>" --mode <new|resume> --session "<session-id>" --mission "<mission-id>" --task "<task>"
```

`continue` means read the adapter and open or resume. `delegate` with `launched: true` stops the parent; the slot session enters with its own id. Report `needs-input` or a failure and do not open. The receipt lasts 10 minutes and must match that open or resume. See [mission-entry.md](../../skills/mission/references/mission-entry.md). A different session does not take over a registered mission.

Adapters merge as in [adapter-schema.md](../../skills/mission/references/adapter-schema.md). A missing adapter or `schema != 1` stops; use adapter-init. One reference bundle of real paths is shared by implementation and review. Do not copy private project material into this plugin.

Confirm that another window is not still running before resume or close. Approved stale close is `close-stale --force-close-stale`. Preview a blocked reservation with `chef mission recover`. `--force-takeover` waits for the user and leaves the unit and edits in place. See [cli.md](../../skills/mission/references/cli.md).

## Transitions

Run one transition from the working root:

```text
chef mission open <id> --runtime <claude|codex|grok> --session "<uuid>" --project "<root>" --request "<uuid>"
```

Replace `open` with `resume` or `close`. Hooks do not write ACTIVE. After a successful open, `chef mission init --tier <M|L> --goal "<goal>"`. S is one or two files and opens only with `--force-tier`. Ids are `YYYYMMDD-<slug>`.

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

The unit brief is the prompt. Config chooses the runtime, model, and effort. Dispatch every role with `dispatch <unit> --role <role>`. A new host call launches another same-role job; the same call collects it. Read-only jobs may overlap. The command blocks until the worker exits; background it when the host can. Flags are in `dispatch --help`. Read `resultFile`. See [cross-runtime-workers.md](../../skills/mission/references/cross-runtime-workers.md) and [usage-policy.md](../../skills/mission/references/usage-policy.md).

Code units verify with `dispatch <unit> --role verifier`. Document-only units run machine checks, then review. Follow-up document review uses the prior findings, the diff, and the structured JSON result contract; `stages.followup` chooses the model.

## Work

Research is read-only. Publish A after every design stage. Skip A when the adapter has no design stage, or a bug fix has an approved spec.

B is a plan of units that can finish within an hour, added with `unit add`. Parallel units have disjoint files. Implementation starts from `reference snapshot` and `brief <id> --references <bundle>`. Use implementSmall for a fully specified small change. Verification, review, and `complete` are in [verification-workflow.md](../../skills/mission/references/verification-workflow.md). Tests alone are not completion.

After the units, one integration review and one read-only audit. C is the human report and lists held units with ledger reasons. Close needs confirmation C, no `todo` or `doing` units, and a non-empty ledger. Before submit or sync, finish each unit: implement, verifier, review, then `complete`. A submit request covers the named changelists only. Then `mission set --state 닫힘` and close. Plan approval is not submit approval.

## Decisions and stops

`questions/<id>.json` is the record. Publish and answer through the question CLI. Record a reversible choice with `decision add`.

Stop to ask when there is no conservative option, the action is irreversible (submit, delete, send, deploy), the approved goal must change, a skill requires it, or a milestone is past its timebox or three review rounds.

Hermes only: after the user approves one exact command, append that line to `<stateDir>/<id>/allow-once` and run that string once.

On stop, hold unfinished units, `mission set --state 중단`, then close. One mission per workspace; another concurrent mission uses a slot.
