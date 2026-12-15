# Adapter reference

`adapter.json` defines machine policy. `adapter.md` describes project procedures, verification commands and success criteria, resource dependencies, and any VCS or publication rules. Start from the [fictional Comet adapter](../../../../../adapters/example/adapter.md). Keep absolute personal paths and account-specific values in ignored `local.json`.

## Merge order

Within each file, apply base → `platforms.<os>` → `runtimes.<host>` → `runtimes.<host>.platforms.<os>`. Then merge all of adjacent `local.json` last. Objects deep-merge, arrays and scalars replace. OS keys are `windows`, `macos`, `linux`. Host keys are `claude`, `codex`, `grok`, `hermes`. Put host-only steps in that host's overlay.

## Discovery

Search ancestor directories from the actual cwd (Claude prefers `CLAUDE_PROJECT_DIR`). At each ancestor, look for `.<host>/orchestrator/adapter.json` in this order:

| Host | Directory order | Registry fallback after `HAN_ADAPTERS_DIR` |
| --- | --- | --- |
| Claude | Claude | Claude plugin option `adapters_dir` |
| Codex | Codex, Claude | `[shell_environment_policy.set].HAN_ADAPTERS_DIR` in Codex config |
| Grok | Grok, Claude, Codex | `HAN_REPO/adapters` |
| Hermes | Hermes, Claude, Codex, Grok | Existing `${HERMES_HOME:-~/.hermes}/chef/adapters` |

A source checkout can fall back to its `adapters/`, unlike a marketplace cache. Registry `projects.json` maps `{"adapter":"example","roots":["<absolute-project>","<absolute-slots>/*"]}` entries to adapter folders. Use the same loader for slots, guards, and mission commands. Missing or unreadable effective context blocks mission transitions. [Registered entry](mission-entry.md) can prepare a missing adapter before opening.

Keep one adapter directory for a project and its slots. Do not copy that directory per slot, and do not keep per-slot settings. Slot differences are path substitution only. A launcher must not create a slot adapter directory, prepend `projects.json`, or write a per-slot overlay or `local.json`.

When the loaded project is a bound slot, `{name}` and `{slot}` expand in `health.providers` command and extension fields, `workers.guardCommand`, `guard.missionPolicyCommand`, `workers.roleDefinitions`, `workers.readOnlyQueries` command and extension fields, `authorityFiles` keys, and Hermes `roleContracts` paths. The character after `{slot}` selects the spelling: `/` uses forward slashes and `\` uses backslashes. A bare `{slot}` keeps its stored absolute spelling. Hash checks use the expanded path. Keep `roleContracts.path` workspace-relative, so use `{name}` there. An exact registry root outranks a glob. Among globs, more literal segments win. Equal rank is an error, not file order. The in-tree orchestrator adapter above still wins before the registry. Slot create records the one winning adapter on `.chef/binding.json`.

`workers.readOnlyQueries.*.authorityFiles` values are a SHA-256, or `generated` when the slot creates the file and the bytes depend on the slot path. `generated` is not a stored digest. At worker bind, Chef hashes that file inside the slot and pins the snapshot for the run. Static files still require a SHA-256. `workers.readOnlySources` does not accept `generated`.

## Core fields

| Key | Contract |
| --- | --- |
| `schema`, `project` | Supported schema version and report name. |
| `paths.vcsRoot`, `paths.stateDir` | Project-relative VCS and private mission-state roots. |
| `stages[]` | Ordered `{id, kind, label}`; kinds `research`, `design`, `implement`, `review`. Design uses `skill` and `optional`. Default research → implement → review. |
| `mission.staleHours` | Warning only, default 24, 0 disables. `HAN_STALE_HOURS` wins. |
| `roles` | Map `research`, `implement`, `implementSmall`, `verify`, `review`, `reviewSmall`, `audit` to actual roles. Audit defaults to review. `reviewLoopSkill` is an optional skill, not an agent. |
| `rolePolicy.noDelegation` | `true` adds a no-delegation instruction to worker briefs for roles that allow it. `false` is the default and adds nothing. It does not disable tools and does not choose native or `chef dispatch`. Legacy `subagents` is the opposite boolean; `noDelegation` wins when both are set. Legacy `rolePolicy.model` does not override global models. |
| `report.push` | Allow configured milestone notifications. |
| `vars` | Private substitutions for prepare and editor commands. |

### Task contracts and workers

`requirements.verifyGrades` and `requirements.workerCapabilities` accumulate through selected overlays. Required grades, including task grades, augment rather than replace effective verification settings.

`taskContracts.<kind>` may define `roles`, `allowedPaths`, `excludedPaths`, `readOnlySources`, `requiredTools`, `requiredCapabilities`, and `verifyGrades`. Match all trusted unit paths against project-relative patterns (`*` one component, `**` multiple). Select the unique match or require explicit `taskKind` among valid matches. Split an unmatched scope. Read-only units use exact approved file paths when available without gaining write access. Neither explicit kinds nor `actualRole` bypass excluded paths, the bound task scope, or ownership.

`workers.roleDefinitions.<runtime>.<role>` points to an absolute, regular non-symlink role file (Codex TOML, Claude/Grok Markdown with frontmatter). `roles`, role definitions, and `slots.codexAgentConfigs` must agree on paths. See [worker settings](../../../../../docs/cross-runtime-workers.md) for `mode`, `runtimes`, `roleRouting`, and global `workers.roles.<role>.<runtime>` model settings. Project `workers.roles` may set only `enabled` and `priority` (including under `stages`) for a role runtime. Model and effort stay in the global file. Register external reads as exact file paths and SHA-256 values in `workers.readOnlySources`. There is no directory grant. See [query extensions](../../../../../docs/cross-runtime-workers.md#trusted-query-extensions) for `workers.readOnlyQueries`.

Hermes has separate backend settings in its [native guide](../../../hermes/README.md). Relevant keys include `workers.hermesRoles` (`model`, `provider`), `roleContracts` (pinned `path`, `sha256`, `modelPolicy`), `codexArguments` (allowed `-c` pairs), `guardCommand` (fixed Codex tool-check argv), `claudeRoles` (Hermes Claude backend only), `claudeSettings` (private auth-only JSON), and `attachments.<name>.command` (trusted absolute JSONL bridge argv). Hermes native uses host reasoning, not Codex TOML effort. It does not inherit common worker routing. Forbidden Codex overrides include auth, model, instructions, tool permissions, hooks, writable roots, and profiles.

### Verification

- `verify.backend` is `mcp`, `cli`, or `dotnet`. `verify.grades` sets permitted evidence grades. Use `chef schema` to inspect the effective contract.
- `verify.resources` maps exact grades to unique resource names. Participants share a `verify.resourceDir`. `verify.readiness` maps grades to fixed argv probes with cwd and 1–60 second timeouts. Expand only `{project}`. Run probes after resource acquisition and before receipt reuse, never in read-only preflight.
- `verify.planPresets` maps names to plan fields. Missing `inputs` use the brief's exact file paths. List and save with `plan presets` and `plan save <unit> --preset <name>`.
- `verify.coordinatorChecks` is optional. Pin exact grade, command order, argv, cwd and SHA-256s of executables, tools, and dependencies. Only narrow deterministic read-only checks qualify. Every command must be reusable with declared narrow inputs and empty outputs. No shell/wrappers, output result checks, readiness, or resources. Invalid declarations cannot authorize coordinator execution. See [verification](verification-workflow.md).

## Guards

Chef does not authorize ordinary shell calls in Claude, Codex, or Grok. Host permissions apply. Mission transitions, structured writes, registered verification, and Hermes compatibility have distinct checks.

- `guard.deny` takes regex `pattern` and `reason`. `caseSensitive` defaults false. Use anchored executable/verb matches, not filename substrings. `except` full-matches only that command fragment and rule. `exceptCommand` requires a supported literal, single whole invocation with no dynamic shell syntax. Other fragments and rules still apply. Do not blanket-allow dry runs.
- `guard.allow` full-matches fragments to skip deny and P4 deny, but not `p4Client`. `guard.p4Deny` takes `commands`, argument regex `when`/`unless`, and `reason`. A required `p4Client` enforces the current workspace's global `-c` on configured writes.
- `guard.coordinatorWrite` restricts the active Claude coordinator's structured in-project writes by glob. `guard.missionPolicyCommand` runs [before state transitions](mission-policy.md). See [mission transitions](../../../shared/skills/mission.md) for ACTIVE and session history.
- `agents.allow` is a case-sensitive name glob list. Absent means unrestricted; `[]` denies all. The adapter applies even outside ACTIVE. Check Claude/Grok `subagent_type` and Codex `agent_type`; omitted values use host defaults. Invalid/unreadable rules or truncated tool input warn rather than deny. Use doctor and guard cases to check effective rules.

## Slots

| Key | Purpose |
| --- | --- |
| `enabled`, `root`, `names` | Enable slots and define their private root and registered names (`[A-Za-z0-9][A-Za-z0-9_-]*`). |
| `vcs` | `none` or `perforce`; the latter uses `stream`, `client`, and `mainClient`. Override the launcher with `p4` or use supported environment discovery. |
| `prepare`, `refresh`, `beforeRun` | Prepare steps, refresh step IDs, and locked post-prepare/pre-launch steps. `--keep-local` needs the `sync` step. |
| `churn` | P4-only generated-file paths relative to stream with `*`/`...`. Excluded from local-change checks and restored to `#have` on refresh. |
| `terminal`, `editor`, `editorArgv`, `requirements` | Backend, one editor command form, and required executables/files checked before mutation. |
| `runtimeArguments`, `autocompact` | Literal startup arguments and host compaction budget. Hermes does not start a new host. |
| `codexProjectDocMaxBytes`, `sandboxMode`, `codexAgentConfigs` | Codex-only positive docs budget, native sandbox mode, and alias → `{configFile, description}` registration supplied to new and resumed sessions. |

A step has `id`, `group` (default 0), exactly one of `argv` or `run`, optional `cwd`, `exclusive`, and `okExit` (default `[0]`, special robocopy success codes apply). Same-group steps can overlap except exclusive work. Prefer literal argv. Variables include `{name}`, `{slot}`, `{client}`, `{main}`, `{log}`, `{python}`, `{plugin}`, and declared `vars`. P4 `{baseline}` comes from main's `#have` on create and post-sync main on refresh. Only Claude memory steps should use `{memoryDir}`/`{mainMemoryDir}`.

`beforeRun` receives `{launchMode}` (`prepare|new|resume`), `{sessionId}` (verified resumed UUID or empty), and canonical `{slotLockPath}`/`{slotLockOwnerPid}`. A trusted extension validates the live ancestor owner and reads only the PID before the first tab. It must not release or reacquire the inherited lock. See [slot operations](../../../shared/skills/slots.md) for recovery and CLI usage.
