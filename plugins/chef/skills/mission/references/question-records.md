# Question records

Use [the current CLI](cli.md). The coordinator records answers from mission chat, not the read-only dashboard. Document approval is separate from the mission's A/B/C confirmations.

- Authority is `<mission>/questions/<id>.json`. IDs are safe `ask-*` or `confirm-*` names. The CLI generates `<mission>/<id>.md` and `details/history/<id>.md`, and archives revisions in `questions/history/<id>/`. Keep current supporting detail in `details/<id>.md`.
- Edit only drafts or permitted manual detail. Never edit canonical JSON or generated Markdown directly. Preserve question and option identities, answer text, dates, revisions, approval scope, and legacy original bytes. Do not infer approval from prose or transcript. Generated views and shares are not approvals.
- Gate mission progress, completion, and sharing on record integrity. Valid pending questions are not corruption. The owning session's hooks check supported writes and record integrity, but do not cover arbitrary shell writes or infer answers. Check records on resume and after writes. Stop diagnostics do not mutate ownership or repair anything.

## Draft and publish

```sh
chef question template --kind question --id ask-example > draft.json
chef question preflight --input draft.json --preview
chef question publish --input draft.json
chef question check
```

Use `--kind design` and schema 2 for new Confirm A. Read relevant originals, latest valid answers, and [writing guidance](human-writing.md). Inspect preview, source, and current approval with an independent reviewer before publishing. Keep the current approved contract whole, not just changed fields. A preserved historical table is not a substitute for a current structured definition. See [schema tables](cli.md#schema-tables).

For revisions start from `question show ask-example.md`. Use `question patch --input <draft> --changes <patch>` for focused edits. Use `set`, upsert/remove operations for blocks or entries, and explicit `reopen_items` for changed questions. Do not delete previous answer history. New inputs require a higher revision and `--expect-revision <current>` on preflight/publish. Check the preview and `document compare <draft> --source <original> --archive <history>` where history needs comparison. Protected revisions fail closed on modified bytes or invalid provenance.

Changing a question's meaning reopens it and clears its current answer/selection, preserving history. If a changed overall contract retains answered items, set separate approval to pending and state what changed. Use `--editorial` for unchanged meaning, scope and approval, with the same flag on patch, preflight and publish. Preserve IDs, states, answers, choices, selection, approval, structural definitions and history. Use independent meaning review even when the byte checks pass.

## Record answers immediately

```json
{"schema":1,"id":"reply-example-1","revision":1,"at":"2026-12-07","text":"Use the blue palette.","updates":[{"id":"1","status":"answered","answer":"Use blue.","selected":"blue"}]}
```

Apply with `chef question answer ask-example.md --input reply.json`, then `question check`. Preserve the user's exact `text`. Include only clearly resolved items in `updates`. Set `selected` only for an explicitly chosen option ID, not for an inferred recommendation. Keep independent approval pending when unresolved. Same reply ID and input are idempotent; different input under the same ID is rejected.

For chat entry use `--expect-revision <revision> --text <verbatim>`, with optional `--select <item> <option> <answer>`, `--decision <item> <status> <answer>`, `--approval <status> <reason>`, and stable `--reply-id`. `question reply-template` provides JSON input. Record partial answers now without marking other items decided. Recheck mission-level approval separately.

## Recover and migrate

Use `question render <id>.md` if JSON/history is correct and only generated output is damaged. Use `question answer` if a verified reply was omitted and the current question definition is intact. For legacy Markdown migration keep exact `legacy_markdown` and known dates/decisions; do not guess missing approvals. Preserve legacy answer directories as history.

Use `question restore` only for reviewed repair of missing definitions/history when both current JSON and Markdown exist:

```sh
chef question preview --input reviewed-recovery.json
chef question restore --input reviewed-recovery.json --source saved-original.md --expect-revision 3 --expect-sha256 <current-json-sha256>
chef question check
```

Require exact current source bytes and matching ID/revision. Preserve every old item ID, exact answer-history prefix and legacy original. Each added historical answer must be present in the source and replay to the resulting selection, state and approval. Verify meaning, dates and scope independently; substring checks do not prove them. The recovery directory under `questions/history/<id>/recovery/` keeps original/proposed bytes, input and receipt. Failed writes roll back only this run's bytes. Inspect a `prepared` or rollback-failed receipt before proceeding. Never retry over conflicting changes.

## Schema 2 input

Schema 1 remains readable. An explicit schema 2 conversion needs `set.schema: 2` and full blocks in one patch. No downgrade or automatic migration. Use empty `body` and nonempty `blocks`; optional `detail_blocks` use the same format.

| Block type | Fields |
| --- | --- |
| `paragraph` | Nonempty `sentences`; optional `title`. |
| `list`, `steps` | `items` with `id`, `label`, `text`; steps can add `failure`. |
| `rules` | Items with `id`, `label`, `result`, optional `when` or `conditions:{mode:all\|any,items:[...]}`, `refs`, and `exception_of`. |
| `table`, `fields`, `schema-table` | Structured comparison or definitions; optional stable `row_ids` for tables. Confirm A uses `schema-table` for DB/Proto. |
| `literal` | `format: identifier\|formula\|code\|link` and exact `value`. |

Reference entries as `blockId.entryId` (or row ID/field name). Exceptions target another rule, with conditions and no cycles. Optional rule `priority` lists each item once, and must be updated in the same patch when membership changes. Cross-document anchors use a link block. Keep literals exact. IDs/titles are limited to 80 characters and labels/columns to 40. Literal code is capped at 8,192 characters; other literals at 2,048. Long prose and repetition diagnostics guide editing, never change or block prose by themselves. Exact user reply text is preserved.

## Presentation

- `decision` shows current structured blocks with current conditions. Include old answers through the generated history link, not copied text. Use after independent meaning review.
- A new answer to a `decision` document changes it to `decision-pending`. This view shows new reply evidence and recovery links while hiding stale specifications. Reflect the latest answer in full blocks and review before returning to `decision`.
- Use `superseded` with nonempty `successors` only when a human confirms full replacement and no question or approval is pending. No cycles, duplicates, or self links. Preserve old records. A new answer clears successors and returns to `decision-pending`.

Invalid or missing JSON/derived records require repair, not a guessed state. The CLI distinguishes diagnostic readability from integrity, revisions, links, and answer protection.
