# Chef CLI

`chef` means `python "<plugin-root>/chef_cli.py"` from the bundle this session loaded. Use `chef <command> --help`. Project commands take `--runtime <host>`. Hermes uses its own lifecycle tools.

`dispatch <unit>` sends the stored brief. `dispatch <unit> --wait` collects it. `plan save`, `preflight`, `verify`, `review-start`, and `review` use the registered plan unless you pass `--plan`.

## Documents

`mission init` drafts `report.md`. `document create --kind report|detail` adds a file. Keep the `<!-- chef:section … -->` comments. Reports use `result`, `remaining-checks`, and `next-step`. Details use `scope` and `evidence`. `document share` registers the checked bytes. A later edit is reviewed and shared again.

Questions use [question records](question-records.md). `config show` prints model, effort, and sources. See [worker settings](../../../../../docs/cross-runtime-workers.md).

### Schema tables

A new Confirm A uses one `schema-table` per table. Prose covers relationships.

```json
{"id": "book", "type": "schema-table", "title": "Book columns", "target": {"kind": "db", "name": "Book", "state": "existing"}, "fields": [{"name": "Id", "type": "int", "key": "primary"}]}
```

`target.state: "proposed"` is a new table. A catalog mismatch blocks publish. `documents.requireSchemaTables` opts a path in without rewriting history.

## Reservations

`chef mission recover` previews a stuck reservation. `--apply` reclaims one stopped job. Live processes block it. `--force-takeover` is for a dead process whose drain receipt is missing, and only after the user confirms. It keeps ACTIVE, the unit, and the edits. Then enter and resume. Do not `close-stale` to clear a reservation.
