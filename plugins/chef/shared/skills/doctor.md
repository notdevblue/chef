# Doctor

Use the [bundled CLI](../../skills/mission/references/cli.md): `chef doctor --runtime <runtime>`. Only global-config creation/completion mutates automatically. Read-only `chef health --runtime <runtime> --project <folder>` shares dispatch resolution; `--repair` fixes generated artifacts (also at entry/resume/worker preparation). Requested repair needs no repeated approval; extensions are optional.

Output `OK|WARN|FAIL <area>: <message>`; FAIL exits 1, --json returns JSON. Summarize warnings/failures by cause/action:

- Discovery matches execution, including internal adapters/slot bindings. Registry optional; explicitly invalid paths FAIL.
- active: show close-stale preview; never auto-close. Mission-specific approval is required for --force-close-stale through mission workflow.
- Baseline is executing plugin, including Grok paths; inspect selected installation, not unrelated checkout.
- worker-roles: check dispatch-selected definitions/config/profile/allowlist. All candidates invalid FAIL; alternatives/host uncertainty WARN, disabled services unexamined, unused defects WARN. Hermes source checks require native declaration. Files prove no login/live-host/tools/dispatch success; fix generated paths at source.
- version: compare path/version, update per repository procedure. guard-cases: `chef guard-check --runtime <runtime> <adapter>`.
- codex-agents: inspect `$CODEX_HOME/agents` or `~/.codex/agents/`; recopy all plugin codex/agents definitions for stale/missing copies, report obsolete files. No registration warns; `config register-native --runtime codex`, then new-session verification.
- role-policy: fix adapter/local rolePolicy and runtimes.codex|grok.rolePolicy. model checks legacy definition/inherit metadata only; actual models use global config. subagents boolean; other keys ignored.
- global-config: ~/.chef/config.json shared across runtimes; create/fill missing fields preserving choices. Invalid JSON/values/configVersion FAIL without overwrite. model-settings warns of native registration differences; apply external CLI/explicit registration refresh/session reload, never project headers.
