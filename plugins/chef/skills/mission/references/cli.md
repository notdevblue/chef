# Chef CLI

`chef` means `python "<plugin-root>/chef_cli.py"` from the bundle loaded by the current session. Use each subcommand's `--help`. Set `--runtime <host>` on project commands where supported. `context --runtime <host> --session <id>` reports discovery and owner match; `mission context --json` reports mission progress. Use Hermes native tools for its lifecycle. Keep CLI, hooks, roles, and records on compatible bundle versions within a mission.

## Workers and plans

Use the [dispatcher](cross-runtime-workers.md) from the project root. The trusted hook supplies identity; do not pass caller ids or request JSON. `--wait` is capped at 60 seconds. Collect earlier jobs before switching bundles.

Register a plan with `plan save <unit> --preset <name>` or `plan template <unit>` followed by `plan save <unit> --input -`. Use `plan presets` to list presets. Supply a prior `plan show` SHA-256 as `--expect-sha256` when replacing. `preflight`, `verify`, `review-start`, `review-scope`, and `review-run` use the registered plan unless passed an explicit `--plan`. Pass file evidence with `ledger record ... --evidence-input -`.

## Documents

- `mission init` drafts `report.md`; use `document create --kind report|detail --name <name> --title <title>` for additional files.
- Translate visible headings freely but keep the inline `<!-- chef:section … -->` comments on the headings. Reports use `result`, `remaining-checks`, and `next-step`; details use `scope` and `evidence`. Each managed section needs content and must appear once. The previously shipped Korean and English headings still work without rewriting saved files.
- `document check <paths...>` inspects integrity and approval; `document share <paths...> --json` registers checked bytes and returns hashes. Changes require review and resharing.
- Use `question template --kind question|design`, `question preflight --preview`, `question publish`, and `question answer` as described in [question records](question-records.md).
- Use `config show` with optional `--runtime`, `--role`, `--project`, and `--stage initial|followup|escalated`. See [role models](cross-runtime-workers.md#role-models).

### Schema tables

For new Confirm A definitions use one `schema-table` per DB/Proto target, not a generic `table` or `fields`. Use prose for relationships. Standalone schema docs use `document create --kind schema --name book --input <JSON>`.

```json
{"id":"book","type":"schema-table","title":"Book columns","target":{"kind":"db","name":"Book","state":"existing"},"fields":[{"name":"Id","type":"int","key":"primary"}]}
```

Existing definitions use `documents.schemaCatalog`; proposals set `target.state: "proposed"` and project-relative `target.source`. Catalog JSON has `schema: 1` and `tables` with `kind`, `name`, and field-to-type `fields`. Optional `target.sha256` pins the catalog. Mismatches block publishing/sharing; missing catalogs are unverified. `documents.requireSchemaTables` opts existing paths into this requirement without migrating history.

## Reclaim a worker reservation

Preview with `chef mission recover --runtime <host> --mission <id> [--job <key>]`. Reclaim one stopped job with `--apply --session <current-session> --job <key>`. Live tracked processes block recovery. Use cancel/reconcile when the owner session can still run. Before resume, name that owner with `--handoff-from <active-session>`. The caller may be Claude, Codex, or Grok regardless of the owner runtime.

If the preview offers `forceTakeover`, tracked processes are dead and only the supervisor's drain or native-collection receipt is missing. A closed owner session cannot write that receipt. After the user confirms, add `--force-takeover` to the same apply command, or pass it to `chef mission enter --mode resume`. The release drops the reservation lease and does not accept the old result. It keeps the reservation record, ACTIVE, the unit row, workspace edits, and the previous result. Then enter and resume normally and inspect the unfinished changes. Do not close ACTIVE to clear a reservation.

Recovery records that effect and preserves prior results. It does not accept those results, change ACTIVE, transfer VCS ownership, clear Hermes activities, or start another worker. Do not use `close-stale` to reclaim a reservation.
