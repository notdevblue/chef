# Mission entry

Claude, Codex, and Grok run this before opening/resuming, even if an adapter has yet to be created:

```text
chef mission enter --runtime <host> --project <actual-cwd> --mode <new|resume> --session <id> --mission <id> --task <goal>
```

Use the current [bundle](cli.md), actual invocation cwd (including subdirectories), and real host session ID. Exit 0 returns JSON. `continue` means inspect the rediscovered project/adapter, read its rules and proceed with the matching transition. `delegate` with `launched: true` hands work to the slot; stop the parent. Exit 3 is `needs-input`; show the message. Exit 1 is failure. Entry never opens or moves ACTIVE or proves hook readiness, host reload, or slot startup.

## Register a trusted event

Optional private `<registry>/mission-entry.json` has `schema: 1` and one matching event per invocation. Each event has `id`, absolute `roots` (project-style ancestor/glob matching), optional `allowedRoots` (defaults to roots; limits output and slot targets), `trusted: true`, fixed literal `command` argv, optional `timeoutSeconds` (1–3600, default 120), and `watchFiles`.

The operator must trust the command. Executable and existing file args must be absolute and outside the install; file args must be watched. Watch extension dependencies/configuration and optional public read-only inputs. No shell, no project auto-discovery of executables, and no fallback on invalid matched config. An unsafe existing adapter fails before bootstrap. Unmatched roots retain ordinary discovery.

Stdin is one schema 1 JSON object with `event: "beforeMission"`, `runtime`, `cwd`, `mode`, `sessionId`, `missionId`, `task`, and `isSlot`. Stdout is one schema 1 object. Write diagnostics to stderr.

- `{"schema":1,"action":"continue"}` optionally includes absolute `project` containing cwd and `adapter` matching rediscovery. Bootstrap writes the selected adapter/registry before returning. It cannot change the parent environment.
- `{"schema":1,"action":"delegate","project":"<absolute-project>","slot":"a"}` uses the existing same-host slot launcher. No nested delegation or moving a parent ACTIVE. Resume must match target ACTIVE and its session/runtime, never `--new-session`. Put slot configuration and launch instructions in locked `slots.beforeRun`.
- `{"schema":1,"action":"needs-input","message":"Choose a workspace."}` issues no receipt.

Entry with ACTIVE preserves its binding. A registered resume must match the old session/runtime. Older ACTIVE without runtime needs unambiguous transcript evidence: prefer matching `sessions.tsv` path, otherwise require exactly one fallback. No new ownership via a new registration receipt.

## Receipt and transitions

Registered continue writes a 600-second receipt to `<registry>/mission-entry-receipts/<runtime>/<sha256(binding)>.json`. Bind canonical cwd, runtime, mode, session, mission, registration, watch hashes, executable identity, discovery, adapter/local content, and pre-transition ACTIVE. Serialize per binding and invalidate the previous receipt on every rerun, including failed runs.

For matched roots, check receipts before discovery and recheck under the real ACTIVE lock. Aliases, registry paths and mixed commands cannot bypass checks. The hook does not rerun the callback. Lock contention fails closed. Unregistered roots and close retain normal behavior; optional [transition policy](mission-policy.md) still applies. Receipts are workflow evidence, not an OS boundary.
