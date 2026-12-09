# Adapter setup

Read runtime entrypoint and [bundled CLI](../../skills/mission/references/cli.md). Follow [adapter-schema.md](../../skills/mission/references/adapter-schema.md), the sole project-value contract. Verify documentation/config/tool --help against code; never guess.

## Confirm before writing

Claude/Codex/Grok: selected installation's `chef_cli.py onboard --runtime <runtime>`, initially without --project. Verify Python/host and named native researcher reading one project file. Failure: report registration/session/hooks and runtime recovery; no initial managed dispatch requiring ACTIVE.

Reuse existing choices; confirm:

- Services: current/multiple; show default accounts and, for each of the six roles, model, effort, enabled, and priority. Confirm allowlist/review pins/profiles; save agreed workers.mode/runtimes/roleRouting, and only enabled/priority under workers.roles. After setup check `onboard --runtime <runtime> --dispatch managed --project .`.
- Location: default private registry `<registry>/<name>/` plus project in projects.json roots, or entrypoint-defined team repository folder. Follow runtime registry discovery; no writes before location approval.
- Slots: parent slots.root/count (recommend 2–3), available disk (workspace-sized each). Add `<root>/*` to roots; extend slots.names/create later. Slots are private-adapter-only; machine root/client/mainClient go in local.json (local.example.json).

Existing adapters: propose verified differences only.

## Research and draft

Parallel read-only runtime researchers inspect:

| Topic | Evidence |
| --- | --- |
| VCS/submit | Type/root, branch/CL/edit/add/checkpoint, encoding/default-unit restrictions; submit gates/preflight/timing/exceptions; wrapper help for submit/move/delete-workspace/import. |
| Verify/harness | Engine/version/editor MCP or CLI, builds/tests/pipelines/lint/resources; rules/router/workflows/review/PoC roles/skills. |
| Local preparation | Human-only checks/exclusive locks, ignored state folder/evidence; slot links/generated files/cache/IDE/onboarding. |

Fill all adapter.json keys, actual stage order (no design without PoC), matching verify.backend (Unity before 6 cannot cli), runtime role/override contracts. adapter.md follows schema sections with copyable commands/pitfalls, no personal values in shared files.

Guard deny covers submit/merge/push/history destruction/others' units/shared sync/default-unit edits, suffixes/wrappers/aliases. Anchor ^ to command-segment executable/verb, avoiding filenames. Variables hiding executables need standalone verb rules, e.g. `(?:^|\s)submit(?:\s|$)`.

## Validate, approve, save

```text
chef guard-check --runtime <runtime> --doctor
chef guard-check --runtime <runtime> <adapter.json|registry-name> <cases.json>
```

Default cases: adjacent guard-cases.json; unreadable input: ERROR/exit 3. Doctor checks real hook Python/Store stubs. Require zero mismatches using `[{"expect":"deny|allow","command":"...","tool":"Bash|PowerShell"}]`; hook logic deep-merges local.json. Cover denies plus necessary status/numbered edits/checkpoints/verify, multiline/chains/pipes/blocks, variable executables, repository filenames containing deny words, `-c $CL`/`-c123`. Keep cases private/ignored, never VCS.

Show both drafts/results/unknowns for approval. Recheck state ignore; disclose missing ignore before writes. Repository adapters follow project numbered-unit rules without submit; propose router entry, edit only approved. Selected slots: runtime slots create first slot and record measured preparation duration in adapter.md.
