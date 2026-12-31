# Question records

The coordinator records answers from the mission chat. The dashboard is read-only. Document approval is separate from gates A, B, and C.

`questions/<id>.json` is the record. Ids are `ask-*` or `confirm-*`. The CLI writes the Markdown and the history. Edit a draft, then publish. Do not edit the JSON or the generated Markdown by hand. Do not infer a gate or irreversible approval from prose.

Flags are in `chef question --help`. `--kind design` is schema 2 for a new Confirm A. Apply a user correction on the same document. Reopen an item or re-pend approval only for a goal, scope, or irreversible change. `--editorial` keeps answers when meaning stays the same. New input needs a higher revision and `--expect-revision`. A confirm may have no items. Options need at least two choices.

An answer preserves the user's text. `selected` is only an option the user chose. The same reply id and input are idempotent. Chat flags are in `chef question answer --help`.

`question render` rewrites generated Markdown when the JSON is intact. `question restore` is a reviewed repair and needs the current JSON hash. See `chef question restore --help`. Schema 2 uses `blocks` and an empty `body`. Confirm A uses one `schema-table` per table; the shape is in [cli.md](cli.md#schema-tables). Block types are in `chef question template --help`.
