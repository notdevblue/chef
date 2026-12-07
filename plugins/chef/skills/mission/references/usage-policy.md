# Dispatch inputs and evidence

Use current runtime role/tool settings. Observe the actual model and effort when possible and report differences or unknowns. Prefer scoped evidence, not copied context or extra model calls.

## Pin the brief

Before dispatch, confirm exact target paths, approved edit scope, owner, shared resources, commands, and validation. Pin rules, source, current answers, approval and relevant formats:

```sh
chef reference snapshot --source <file> --source <file> --output <relative-bundle>
chef reference check --input <bundle>
chef brief <unit> --references <bundle>
```

Use `--expect-sha256` to replace a bundle. Use `--freeze` to pin content-addressed copies; otherwise paths stay live. `reference show` and `brief` return `readSources` with path, hash, mode, and provenance. Read the copy for frozen inputs; origin drift is separate. Hashes prove identity, not approval. Use the same checked bundle for implementation, corrections and independent review. Resolve missing or conflicting sources centrally. Never copy private instructions into the plugin.

The implementer checks the full changed function, block, or document before return. For findings, fix cited lines and direct dependencies only, update affected references, and list edits outside the cited lines. Preserve line endings. Related approved fixes can reuse the implementer unless the project skill requires fresh context. Reviewers always use independent context. See [review and completion](verification-workflow.md) and [document review](human-writing.md#review).

## Record results

Use `ledger record --evidence-input <JSON|->` with schema 1 files containing project-relative `path`, `kind`, and optional `sha256`. `ledger audit [--unit <id>] [--limit 1..100]` verifies file evidence, not semantic validity. `handoff <unit> --summary <text> --detail <path> --evidence <path>` links existing local evidence without changing state. Send the short outcome, next step and gaps in chat.

For multiple units use `unit template` and `unit add --input - --dry-run`. Do not repoll state already returned unless it could have changed. Before retrying cancelled or partial work, check deliverables, evidence, scope and input freshness. Reuse valid results and retry only the remainder. Cancellation is not clean.

Measure observed usage only. Use [Claude usage](claude-usage.md) for Claude JSONL and [run metrics](autonomous-lab.md) for cross-runtime evidence.
