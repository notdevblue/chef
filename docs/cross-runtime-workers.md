# Role workers

Hermes has a [separate backend contract](../plugins/chef/hermes/README.md).

## Routing

`auto` chooses among eligible managed services. `--mode native` runs that managed worker on the current host runtime and its login. `claude`, `codex`, and `grok` pin one managed service. Registered role tools are the host's native subagents. Single-service modes neither probe nor fall back to other services.

Mode precedence is CLI `--mode` → request `mode` → `CHEF_WORKERS_MODE` → adapter → `~/.chef/config.json` → `auto`. For a mission-only user choice, apply the mode to all subsequent role calls, including verification and review, and retain it when resuming. This never changes the coordinator.

```json
{"workers":{"mode":"auto","runtimes":["claude","codex"],"roleRouting":{"code-reviewer":{"runtime":"claude"},"reviewer-small":{"runtime":"claude"}}}}
```

`workers.runtimes` is a nonempty unique list, replaced at higher scope (request > adapter > global). `roleRouting` overrides per role from global → adapter → request, and `runtime: "auto"` removes a pin. Routing intersects the allowlist, mode, and role pin; conflicts fail before authentication. A pinned service never falls back outside its pin. Do not invent request overrides.

## Accounts

Register accounts only in the global config:

```json
{"workers":{"profiles":{"codex-main":{"runtime":"codex","priority":10},"codex-spare":{"runtime":"codex","profileDir":"~/.config/chef-accounts/codex-spare","priority":100}}}}
```

`profileDir` is absolute or home-relative; omitted uses the default CLI login space. Unlisted runtimes keep their default account. Priority is an integer from 0 to 1,000,000 (default 100). Select the lowest eligible tier, then use normal quality/load selection across runtimes and load/rotation within a runtime. More accounts do not increase one runtime's weighting. Distinct paths known to represent one account are not extra capacity.

Intersect global, project, request and role `allowedProfiles` lists. Use role `profile`, request `profile`, `--profile <id|auto>`, and repeatable `--allowed-profile` where supported. A pin must satisfy runtime and allowlists. Apply account-specific environment and trust in the child only. Authenticate each profile normally.

Pre-start auth failures or explicit rate limits may switch only within saved policy, after confirming unchanged files and stopped children. Try each eligible account at most once and respect per-account backoff. After session start or partial work, do not redeliver automatically. Same-context follow-ups remain bound to the original account, while independent reviews use a new context. Never send an old session ID to another account. Invalid settings are errors, not auth fallbacks.

## Role models

`~/.chef/config.json` is the only model/effort authority for shared workers. Use `workers.roles.<role>.<runtime>`, where role is one of `researcher`, `dev-small`, `dev-medium`, `verifier`, `code-reviewer`, and `reviewer-small`. Set each runtime independently. For example, `workers.roles.dev-small.codex` holds its model and effort. New or migrated files keep simple runtime entries on one line and expand stage overrides. Reading a complete config does not reformat it. Each runtime entry supports model/effort, optional `enabled` and `priority`, and optional `stages.initial|followup|escalated` overrides of those fields. `inherit` uses the target host or CLI setting. Project role headers and `rolePolicy.model` do not override it. `enabled` defaults to true and `priority` defaults to 100. A smaller priority is tried first, using the same integer range as an account profile (`0` through `1000000`). Equal priorities keep the current quality, load, and rotation choice. A disabled runtime is never a candidate or a fallback. Omitting both keys leaves today's one-tier selection. `adapter.json` and `local.json` may override only `enabled` and `priority` for that host, one key at a time, after the global file and before a submitted request freezes the three rows. Requests pin the settings at admission; updates only affect new work. Native off is only that row's `enabled: false`. `rolePolicy.noDelegation` does not disable the row or the native tool.

Parent startup, the unified CLI, and doctor can initialize config or migrate complete v1 runtime-first tables to `configVersion: 2` without reading the template or changing models, stages, accounts, or routing. Incomplete unversioned settings use the template to fill gaps. Worker CLI neither initializes nor migrates files; native projection can read v1 in memory. See [update and rollback](install.md#updates). A malformed or unsupported config fails without reset. `chef config show --runtime codex --role dev-small` reports applied fields, origins, and native differences. `config sync-native --runtime codex` updates headers of existing unmodified bundled registrations only, then requires a restart. Use managed dispatch if the observed model or effort differs from the role file. Files on disk do not prove a live reload. Hermes backend selection and role models are separate.

## Sandboxes

Managed Codex `dev-small` and `dev-medium` workers inherit the selected Codex configuration's sandbox and approval policies. Chef still requires trusted writer hooks and enforces worker context and scope. Chef does not grant full access itself. On Linux, sandboxed shell queries may fail because the worker cannot see the host supervisor's PID. This inheritance change does not apply to read-only or verifier roles, Hermes, Claude, or Grok. Those explicit sandboxes and every runtime's tool allowlist come from `chef.roles.tool_policy`. Verifier keeps a shell in a workspace-write sandbox. Read-only roles keep a query shell in a read-only sandbox.

Managed verifier uses the registered plan and returns a real receipt. Independent review is bound to the current passing verification and recorded automatically. Normal shell permission stays with the host. Read scopes and structured write checks still apply. Codex managed editing requires trusted SessionStart and PreToolUse in the workspace. Grok workers launch with bypassPermissions. Tool names and sandboxes come from `chef.roles.tool_policy`: dev-small and dev-medium keep a shell in a workspace sandbox and return edit proposals the supervisor applies; researcher, code-reviewer, and reviewer-small keep a query shell in a read-only sandbox; verifier keeps a shell in a workspace sandbox while the supervisor runs the registered plan. The reservation read stays lock-free, so the worker does not write `~/.chef`. That Grok worker passes `--json-schema` only when every auth.json credential is an xAI OIDC login (`auth_mode` oidc, issuer host `auth.x.ai`) or an API-key or web login with no Cursor issuer or `cursor::` scope. A Cursor session, a mixed file, and a missing or unreadable file put that schema in the prompt. The supervisor validates the proposal before applying it. SessionStart reads the worker reservation without creating a lock under `~/.chef`, which the workspace sandbox cannot write. A worker that exits nonzero before SessionStart reports its error code and stderr tail. Warnings on a zero exit do not discard a completed result. See [scoped reads](#scoped-reads).

## Scoped reads

Read workers can access the workspace and exact absolute external files pinned by SHA-256 in `workers.readOnlySources`. Native tools follow the same scope. Use the Chef query commands below. Shell read utilities are not a worker read path.

```sh
python "<plugin-root>/chef_cli.py" query read --path chapter.txt --start 1 --limit 200
python "<plugin-root>/chef_cli.py" query exists --path optional.txt
python "<plugin-root>/chef_cli.py" query search --path chapter.txt --text sample
```

Queries require a live worker context. Read/search are limited to 1 MiB per file and 1,000 lines of output. Search is literal. Paths and executables are pinned and rechecked. Unregistered aliases are rejected, except a pinned Windows Python AppExecutionAlias. Its recheck compares inode, mtime, size, and reparse tag but not the volume device number, which Windows Python versions report differently, so a guard on another interpreter accepts it.

## Trusted query extensions

Register a provider in `workers.readOnlyQueries` with fixed absolute `command` argv or an `extension` descriptor, `authorityFiles`, and a timeout of 1–30 seconds. Pin static files with SHA-256. Use `generated` when the slot creates the file: Chef hashes it inside the slot at bind and pins that snapshot for the run. For Python, include the script in the authority set. Standalone commands allow `-I` and `-B` before a script, but not `-c`, `-m`, or a shell. The worker cannot register providers or widen its scope.

```sh
python "<plugin-root>/chef_cli.py" query extension --provider catalog --request '{"operation":"inspect"}'
```

The provider validates stdin JSON (`schema`, `project`, `role`, `request`, `readOnlySources`) and writes one JSON response. Chef enforces pinned code, time/output limits, and process cleanup. The trusted provider enforces domain permissions. Only external shell-enabled workers with query context advertise `query:<id>`. Built-in capabilities include `read.file`, `read.exists`, `read.search`, and `verify.registered`.

Managed `verify.registered` uses the official supervisor, pinned owner and plan hash, and project guard. It returns an execution receipt. It neither grants arbitrary shell access nor lets model prose override a missing or failed receipt.
