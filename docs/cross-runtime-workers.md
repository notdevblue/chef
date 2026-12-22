# Role workers

Use the [dispatcher reference](../plugins/chef/skills/mission/references/cross-runtime-workers.md) for commands, routing, accounts, and model settings. Hermes has a [separate backend contract](../plugins/chef/hermes/README.md).

Managed Codex `dev-small` and `dev-medium` workers inherit the selected Codex configuration's sandbox and approval policies. Chef still requires trusted writer hooks and enforces worker context and scope. Chef does not grant full access itself. On Linux, sandboxed shell queries may fail because the worker cannot see the host supervisor's PID. This inheritance change does not apply to read-only or verifier roles, Hermes, Claude, or Grok. Those explicit sandboxes and every runtime's tool allowlist come from `chef.roles.tool_policy`. Verifier keeps a shell in a workspace-write sandbox. Read-only roles keep a general shell in a read-only sandbox.

## Scoped reads

Read workers can access the workspace and absolute files or directories listed in `workers.readOnlySources`. A file grant covers that file. A directory grant covers its descendants for Read, Grep, and Glob. Paths are compared after `realpath`, so `..`, symlink escape, and prefix-similar sibling folders stay outside the grant. A granted directory that contains mission or slot state, or that is or directly contains `.git`, still cannot read those paths. Native tools follow the same scope. Use the Chef query commands below. Shell read utilities are not a worker read path.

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

The provider validates stdin JSON (`schema`, `project`, `role`, `request`, `readOnlySources` path list) and writes one JSON response. Chef enforces pinned code, time/output limits, and process cleanup. The trusted provider enforces domain permissions. Only external shell-enabled workers with query context advertise `query:<id>`. Built-in capabilities include `read.file`, `read.exists`, `read.search`, and `verify.registered`.

Managed `verify.registered` uses the official supervisor, pinned owner and plan hash, and project guard. It returns an execution receipt. It neither grants arbitrary shell access nor lets model prose override a missing or failed receipt.
