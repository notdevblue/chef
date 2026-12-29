# Architecture and compatibility

Shared Python lives in `plugins/chef/chef/`. CLI and hook wrappers call that package. Preserve installed paths, arguments, exit codes, hook JSON, UTF-8 output, adapter precedence, state formats, and ownership checks. Do not require migration of private adapters or active missions.

| Package | Responsibility |
| --- | --- |
| `mission`, `questions`, `verification` | Mission state, question records and rendering, evidence and review |
| `slots`, `dashboard` | Workspace preparation and read-only views |
| `workers`, `runtimes`, `roles` | Routing, host tools and logs, and role declarations |
| `health`, `infrastructure`, `guards` | Configuration checks, storage and locks, authorization |
| `cli` | Public command and hook interface |

Use explicit `chef.*` imports. Only executable wrappers bootstrap `sys.path`. Keep runtime-specific behavior in host adapters, and do not import through another skill's scripts. Generate compatibility wrappers from `tools/entrypoints.json`.

## Health checks

`health --runtime <host> --project <workspace>` checks the effective adapter, required grades, capabilities, and relevant task contracts. Inspect may create gate/marker metadata but does not change config, artifacts, approvals, ACTIVE, or cache. Only `--repair` changes declared artifacts. Mission entry, resume, and worker preparation run checks automatically. Role resolution shares `roles`, `workers.roleDefinitions`, and `slots.codexAgentConfigs`; conflicting paths fail.

- A trusted extension descriptor is `{entrypoint, arguments, python?}`, with absolute executable paths and literal argv. Chef resolves it using the current install. It is exclusive with legacy `command` or `run`. Supported surfaces include `health.providers`, `beforeRun`, `workers.readOnlyQueries`, and the older `beforeMission` integration. Providers return absolute `watch` paths for inputs, outputs, and execution dependencies.
- HealthCheck, slot repair, and workers share a coordination namespace keyed by physical project and Chef user root. Job records live in the mission directory. The machine file keeps service health and quality totals. `worker.py --home` relocates one registry. Acquire the canonical slot lock before the project admission lease. Keep registry locks short and update entries using compare-and-swap. Do not mutate artifacts while a current owner has live workers, or remove unresolved reservations without a durable fence and exit evidence.
- Roll back only slot-owned artifacts. Preserve permitted local overrides and fail on conflicts or changing inputs. Repair never transfers ACTIVE or approval. Role artifacts preserve source prompts and are content-addressed from one global config snapshot. `rolesChanged` does not prove a running host reloaded.

## Workers and extensions

[Worker routing](cross-runtime-workers.md) describes policy, account binding, scoped reads, and managed verification. Accepted jobs pin policy, account, and `workers.roles.<role>.<runtime>` model, enabled, and priority choices. Parent and doctor own locked config migration. The worker CLI does not bootstrap or migrate config. Quality comparisons require at least five independent verified observations per candidate under equivalent conditions, with a 20-point success or 0.5 rework-per-run difference. Otherwise rotate equal candidates. Service health honors a parsed provider retry delay, cools quota exhaustion for five hours when none is present, and backs a transient rate limit off from 60s, doubling to 900s. There is no concurrency cap. File overlap is checked only in that mission's registry; a slot is its own workspace. Count only observed execution and current receipts linked to matching artifacts and independent review.

`chef.roles.projection.snapshot()` reads the global role table without writing it. `logical_role(runtime, base)` maps a `chef:` name, including the Claude long-cache profiles, to its scheduling role. Model and effort stay in that table; role files do not carry them. `chef.workers.dispatch.API_VERSION == 1` exposes the read-only `check(payload, command, tool)` for trusted extensions. It checks call binding and returns a worker request or `None` for unrelated commands. It does not admit or execute work.

Hermes operates inside an existing macOS/Linux task using trusted host identity, never model-supplied session or cwd. The Hermes profile backend and explicit Codex, Claude, and JSONL attachments are separate from the common dispatcher and never silently substitute accounts or backends. Bridge binaries and children must be trusted. See [Hermes integration](../plugins/chef/hermes/README.md).

## State and process boundaries

- Claude, Codex, and Grok pretool hooks validate transitions and issue single-use two-minute receipts. Only the CLI mutates ACTIVE after host execution is allowed and ownership, policy, and adapter are rechecked under lock. Resume preserves opening time and replaces both owner and runtime. Legacy echo markers only give migration guidance. Hermes transitions run in the native handler.
- Dashboard GETs never approve or mutate. Resolve documents within the addressed mission, check real path and shared content hashes on each request, and fail closed if cached access settings cannot be refreshed.
- Preserve actual filesystem identity, case, and containment. POSIX backslashes are filename characters. Do not equate refusing slot symlinks with alias detection. Keep durable lock gates and PID markers, and never reclaim a live owner by age alone. Do not initialize a Windows lock gate with a byte before locking it.
- Preserve encoding, newlines, creation mode, atomic replacement, and cleanup. Windows sharing errors 5, 32, and 33 may retry the same completed temporary file for up to 0.5 seconds without deleting the destination or dropping the gate.
- Verification leases protect declared inputs from supported cooperative writes. Bound lease indexes and fail closed on corrupt state. Leases do not constrain arbitrary shell or detached processes; post-run hashes catch uninstrumented changes. Serialize verification, contract updates, and completion by unit. Input fingerprints include all package Python paths and bytes, independent of install location.
- Inspect argv literally, parsing shell syntax only when explicitly invoking a shell. Align actual cwd and PWD. POSIX process groups and Windows Job Objects manage child lifetime, not filesystem access. Slot launchers keep terminal selection separate from runtime arguments and change Python aliases only in the child environment.

See [development checks](development.md#tests) for validation across copied installs and supported platforms.
