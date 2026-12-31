# Adapter reference

`adapter.json` is machine policy. `adapter.md` is the procedure. Start from the [fictional Comet adapter](../../../../../adapters/example/adapter.md). Personal paths stay in ignored `local.json`. Mission context and enter return the premise path: `premise` in the adapter, otherwise `adapter.md` beside it.

## Merge and discovery

Within a file, apply base, then `platforms.<os>`, then `runtimes.<host>`, then `runtimes.<host>.platforms.<os>`. Adjacent `local.json` merges last. Objects deep-merge. Arrays and scalars replace. OS keys are `windows`, `macos`, `linux`. Host keys are `claude`, `codex`, `grok`.

Search ancestors from the working directory for `.<host>/orchestrator/adapter.json`:

| Host | Directory order | Then |
| --- | --- | --- |
| Claude | Claude | `HAN_ADAPTERS_DIR`, then the plugin `adapters_dir` |
| Codex | Codex, Claude | `HAN_ADAPTERS_DIR` in Codex config |
| Grok | Grok, Claude, Codex | `HAN_ADAPTERS_DIR`, then `HAN_REPO/adapters` |

A source checkout may also use its `adapters/`. `projects.json` maps `{"adapter","roots"}` to adapter folders. One adapter serves a project and its slots. Slot differences are `{name}` and `{slot}` substitution, not a copied adapter. An exact registry root beats a glob.

## Fields that change behavior

| Key | Contract |
| --- | --- |
| `schema`, `paths.stateDir` | Schema version and the private mission-state root. |
| `stages[]` | `{id, kind, label}`. Kinds: `research`, `design`, `implement`, `review`. Omit to use check, design, implement, review. Adapters may replace the list with any sequence, including a project stage or implement/review only. |
| `roles` | Maps `research`, `implement`, `implementSmall`, `verify`, `review`, `reviewSmall`, `audit`. Audit defaults to review. |
| `rolePolicy.noDelegation` | A brief line only. It does not disable tools. |
| `workers.roles` | Project files may set `enabled` and `priority` only. Model and effort stay in `~/.chef/config.json`. |
| `workers.roleDefinitions` | Absolute regular file per runtime and role. Paths must agree with `roles` and `slots.codexAgentConfigs`. |
| `workers.readOnlySources` | Absolute files or directories. A directory grant covers descendants except mission or slot state and `.git` at the grant root or in the requested path. A legacy `{path: sha256}` map is read as paths only; hashes are ignored and `health`/`doctor` warn. |
| `mission.staleHours` | Warning only. Default 24. |

`taskContracts.<kind>` may set roles, path globs, tools, grades, `readOnlySources` path lists, and `requiredDocs`. Those paths merge with `workers.readOnlySources`. An unmatched scope is split, not widened. Read-only units do not gain writes.

`requiredDocs` is an object on `taskContracts.<kind>`: each key maps to a path list. `*` applies to every unit of that kind. A unit `docs` value names one other key and receives `*` plus that key. With no `docs` value, the unit receives every key. Relative paths resolve from the adapter directory, then the project. Chef reads the files, including paths outside the workspace, and inlines them in the fixed prompt block. `requiredDocsCap` is the character cap for those docs plus the unit spec excerpt; the default is 24000. `health` and `doctor` warn when a kind exceeds the cap. Dispatch fails with the doc list instead of cutting the text. Missing files fail closed. Golden examples belong in this list.

The fixed block also lists scope files, read-only sources, role limits, and verify grades or coordinator commands. It inlines the spec section or table row for the unit, plus a shared constraints section, and keeps the spec path. If the spec has no unit section or row, only the path is included.

`verify.backend` is `mcp`, `cli`, or `dotnet`. `verify.coordinatorChecks` pins narrow read-only commands; anything else stays with the verifier. See [verification](verification-workflow.md). `chef schema` prints the effective contract.

## Guards and slots

Chef does not add shell exceptions for Claude, Codex, or Grok. `guard.deny` is a regex and a reason. Anchor it on the executable or verb. `guard.p4Client` requires the workspace client on configured p4 writes. `guard.missionPolicyCommand` runs [before transitions](mission-policy.md). `agents.allow` is a name glob; absent means unrestricted and `[]` denies all.

Slot keys (`enabled`, `root`, `names`, `vcs`, `prepare`, `refresh`, `beforeRun`, `terminal`, `editor`) are in `chef slots --help` and [slot operations](../../../shared/skills/slots.md). A step has `id`, `group`, and exactly one of `argv` or `run`. Variables include `{name}`, `{slot}`, `{client}`, `{main}`, `{log}`, `{python}`, and `{plugin}`.
