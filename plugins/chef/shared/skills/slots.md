# Slots

Read the runtime entrypoint and use the [bundled CLI](../../skills/mission/references/cli.md). A slot is an independent workspace on the same stream/branch; one runtime session owns one mission, with separate MCP/editor/`ACTIVE`. Configuration follows [adapter-schema.md](../../skills/mission/references/adapter-schema.md); project preparation and measured duration belong in `adapter.md`.

## Safety and invocation

Use scripts exclusively for workspace creation/sync/copy/link/removal: they enforce identity, locking and state. On failure stop and report the summary/log (`<stateDir>/slots/<name>-<step>.out.log`); do not retry or bypass it to repair autonomously. `create`, `refresh`, `remove`, `run` require no open mission in the invoking session; read-only `status` is always allowed. Names must be declared in `slots.names`, starting alphanumeric and containing only alphanumerics, `_`, `-`.

```text
chef slots --runtime <runtime> <command> [arguments] [--project <main-project>]
```

Follow runtime adapter discovery/merge order; use `--project` outside the main project and report discovery errors. Exit: 0 success, 1 failed summary, 2 arguments/configuration. Do not edit `<stateDir>/slots.tsv` (`name path client created synced state`, tab-separated). States: `creating`, `ready`, `failed:<step>`, `failed:refresh:<step>`; only `ready` can run.

Do not launch editors at mission start/resume unless explicitly requested with `--editor`. Later verification/import follows mission editor ownership/lifetime rules. Preserve runtime trust/MCP/preparation contracts without arbitrary global configuration changes.

## Commands

- `status [names...]`: show workspace/folder existence, open files, ACTIVE state/stage, sync, state and notes; diagnose without repairing, including a mismatched current P4 client (environment/registry can override config).
- `create [names...] [--jobs N] [--dry-run]`: default all declared names without folders; skip existing folder/client, deduplicate names, use preparation order and display baseline CL first. Default concurrency 2. Success → `ready`, failure → `failed:<step>`; warn if registry roots omit slots. Uses main workspace's current have; does not sync main.
- `create <names...> --resume [--dry-run]`: require named, tool-owned, existing folder/client and non-ready state; absent TSV row is allowed. Skip creation and rerun all preparation. Dry-run checks eligibility/steps.
- `refresh <names...> [--keep-local | --discard-local] [--main-keep-local] [--dry-run]`: reject ACTIVE. Show/reject open files unless `--keep-local`; show/reject unopened edits subject to overwrite unless explicitly preserved/discarded. Mutually exclusive preservation/discard flags. Success → `ready`; failure → `failed:refresh:<step>`, recover with refresh.
- `run <name> <task...> [--refresh] [--editor] [--keep-local | --discard-local] [--main-keep-local] [--dry-run]`: require ready/no ACTIVE; launch selected runtime mission in the configured terminal from the slot. No quotes/newlines in task strings. `--refresh` applies refresh flags first; `--main-keep-local` requires it. `--editor` runs `slots.editor`.
- `run <name> --resume [--editor] [--dry-run]`: require ready/ACTIVE; no task, refresh or local-change flags. Runtime entrypoint defines session/transcript/handoff options. Always use this command; hand-built terminal calls can inherit parent-session variables and lose transcripts.
- `remove <names...> --yes [--discard-local]`: irreversible; obtain immediate user confirmation before `--yes`. Reject ACTIVE, open files, shelves, pending CLs or unrecorded new/edited/deleted files (list them). Discard unrecorded changes only with explicit approval. Reject `creating` (resume preparation first). Removes workspace/folder/TSV row. A busy folder fails as `failed:remove`; close its editor/terminal before retrying.
- `--dry-run` performs read-only VCS queries and prints proposed commands/rejections. Grok `inject`/leader behavior follows its entrypoint.

### Refresh preservation

Churn files are excluded from unopened-edit checks then restored via `p4 sync -f <file>#have` before steps; open churn files reject. --keep-local reconciles unopened nonchurn edits via reconcile -e -c into reusable pending CL `han slot keep-local <name>`, preserving already-open files and reporting CL/count. Require refresh sync step; immediately afterward resolve -am then resolve -n. Remaining conflicts stop as failed:refresh:resolve; user resolves before refresh --keep-local.

Before eligible slots, sync slots.mainClient once under <stateDir>/slots/main.lock. Fix head via `p4 changes -m1 //<stream>/...` as {baseline}; skip current main/all-rejected slots. Main clobber may overwrite unopened edits: list/reject sync-target changes except churn before **any sync/refresh**. Ask handling before --main-keep-local, which reconciles into reusable `han main keep-local` pending CL. Resolve -am/-n after main sync; conflicts stop slots. Report old have/head/count. Create uses main have without syncing.

--discard-local requires approved disposal. Runtime-blocked disposal follows entrypoint manual procedure; no Chef shell exceptions in Claude/Codex/Grok. Hermes uses [one-time approval](mission.md#one-time-command-approval).

## Preparation and launch

`slots.beforeRun[]` executes under the slot lock; unset means no action, dry-run previews only. Logs: `<stateDir>/slots/beforeRun/<name>-beforeRun.<id>.out.log`. Follow schema step/OS/runtime overlay rules:

| `{launchMode}` | Timing |
| --- | --- |
| `new` | Once after run's state/ACTIVE checks and optional refresh, before editor/CLI. |
| `resume` | Once after state/ACTIVE/session checks, before editor/CLI. |
| `prepare` | Once per ready slot after successful create/resumed-create/refresh; run's refresh instead uses its subsequent `new`. |

A beforeRun failure stops run without changing ready state. For create/refresh it leaves ready but reports that slot failed/exit 1; other slots continue. `slots.runtimeArguments` is an argv string array for start/resume; runtime/OS overlays may override it. Let run expand templates/pass argv; do not compose shell commands or launch separate CLIs.

Create flow: status → `create <name> --dry-run` → create. Interrupted creating/failed/unrecorded slots use `create --resume`. Mission flow: choose ready/no ACTIVE → `run <name> "<task>" --refresh`; approvals A/B/C and submit belong to that slot session/unit. Avoid only Perforce +l exclusive-lock files. Files opened in another client, workspace, or slot still proceed on this CL; sync and resolve before submit. Overlapping later submissions sync and resolve before submit.

Same-slot create/refresh/remove use `<stateDir>/slots/<name>.lock`; active-lock failure means another operation, stale process locks clean automatically. Exclusive preparation steps/TSV writes also lock across processes. Whole-workspace `reconcile -n` can exceed a minute; refresh checks edits only.

## Dashboard

```text
chef dashboard --runtime <runtime> [--project <main-project>] [--port 8765] [--open]
```

Run this persistent read-only server in background; `--open` opens a browser. Verify HTTP response. Bind only `127.0.0.1`; occupied port exits 2 (choose `--port`). It reads disk each request; chat remains the answer/approval channel. It neither transmits answers nor resumes sessions.

Slots optional; discover current/main/declared slots and registry exact/glob roots level-by-level, refresh on config/path changes, flag broken/unreadable/unmatched registrations. Show all mission folders, including running without ACTIVE as sessionless. Opening rechecks actual path/sharing/hash; /view/raw restricts discovered workspaces/explicit stateDir, never root parents (403 outside).

Decision-prioritized cards preserve group order (desktop two columns/empty slots below). Show first goal line (`## 목표`), all doing/non-done work with expandable details; next candidates show dependencies/approvals/prohibitions, never automatic authorization. Unknown dependencies/absent plans remain unknown. Status/counts use only canonical items[].status/approval.status; resolved items leave decision list independently of mission A/B/C. Corrupt/missing/mismatched records need question check/repair, never inferred completion. Legacy stopped/closed Markdown without structured history stays readable; structured corruption stays flagged.

Session activity is separate from document progress: sessionless → subtask → input wait → active within ten minutes → quiet. Details prioritize current/remaining work, collapse history/tables, date reports and mark stopped/closed history; link other active missions. CLI is authority.

Root ask/confirm/matching details display automatically even after hide, proving no review/approval. Follow [question-records.md](../../skills/mission/references/question-records.md): CLI-only publish/answer, checks afterward/before sharing, explicit legacy migration preserving source/answers/scope. Review/register other documents/assets via document share/list; re-review/re-share edits, never auto-share linked children. State telemetry stays visible. Preserve input/history; purpose/title before filenames. Older sessions reread contract.

## Hermes

Use native `chef_slot` from the [Hermes entrypoint](../../hermes/skills/slots/SKILL.md); protection for preparation/refresh/removal is unchanged. Terminal run behavior above applies to Claude/Codex/Grok. `slots.terminal`: `auto|foreground|wt|macos-terminal|gnome-terminal|konsole|tmux`; explicitly select tmux for headless work. Foreground requires TTY and cannot run queued automation. Confirm actual entry from session/ACTIVE records, never terminal-process success alone.
