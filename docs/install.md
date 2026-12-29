# Install and configure Chef

Start with the [runtime install commands](../README.md#install). Keep adapters outside plugin caches. Project tools such as P4 or Unity are required only when the adapter uses them.

## First dispatch

Find the actual `<plugin-root>` using Claude's `claude plugin list --json` (`installPath`), Grok's enabled chef `path` from `grok plugin list --json` (the same path `grok inspect --json` must select), or the Codex installer. Codex also lists the version with `codex plugin list --marketplace chef-codex --json`, under `${CODEX_HOME:-~/.codex}/plugins/cache/chef-codex/chef/<version>`. Launchers can also read `bundle`, `entrypoint`, and `version` from `python "<plugin-root>/chef_cli.py" context --runtime <host> --json`. Those fields stay present when no project adapter is found. Do not walk the installed plugin tree to rediscover that path.

1. In the project, run `python "<plugin-root>/chef_cli.py" onboard --runtime <host>` to see role, model, and host readiness. Complete host trust and [Codex role setup](#codex-roles-and-hooks) if needed.
2. Run the adapter skill. Start a mission, register a unit, then `dispatch <unit> --role researcher` through the host. Repeat to collect. Compare the response with the file. For a managed rehearsal, use `onboard --runtime <host> --dispatch managed --mode native --project .` and the same dispatch with `--mode native`. `executionChecked: false` means a real dispatch is still unverified.
3. To use other services, check the destination account and hooks in that project. Managed Claude requires CLI 2.1.295+ and subscription login. Codex requires ChatGPT login and Grok requires subscription login. See [worker options](cross-runtime-workers.md).

## Connect a project

- Use `.claude/orchestrator/`, `.codex/orchestrator/`, `.grok/orchestrator/`, or `.hermes/orchestrator/` for local adapters. If the host will not allow writes there, save the draft in a private registry and map the project in `projects.json`.
- For a registry, set `HAN_ADAPTERS_DIR` to its absolute path in the launch environment. Use [the example registry](../adapters/projects.example.json) and [Comet adapter](../adapters/example/adapter.md). Copy `local.example.json` to private `local.json` with actual `vars.main` and `slots.root`. See the [adapter reference](../plugins/chef/skills/mission/references/adapter-schema.md).
- Keep one adapter for a project and its slots. Express slot differences only by `{slot}` and `{name}` substitution. Do not copy an adapter directory per slot. Launchers must not create a slot adapter directory, prepend `projects.json`, or write a per-slot overlay or `local.json`.
- POSIX hooks look for Python 3.11+ as `python3`, then `python`. Windows uses `python`. If the agent sees a different interpreter, use its verified absolute Python path. `python3 <plugin-root>/runtime.py <host>` exposes both names to the POSIX child only.
- Slot `terminal: auto` uses `wt` on Windows and interactive `foreground` on POSIX. Set a GUI backend (`macos-terminal`, `gnome-terminal`, `konsole`) or use `tmux` for detached operation. Hermes joins an existing task with `chef_slot`. Use `argv` for portable prepare/`beforeRun` steps or `run` for shell syntax, never both.

## Codex roles and hooks

In a new trusted project session, review Chef's `/hooks`. If disabled, launch with `codex --enable hooks`. Register missing roles without overwriting existing files, then restart.

```sh
python "<plugin-root>/chef_cli.py" config register-native --runtime codex
```

Check `chef:researcher` can be selected by name. Codex 0.172.0 was tested with `codex --enable multi_agent --disable multi_agent_v2` when the default spawn tool omitted `agent_type`. Use `fork_turns="none"` for independent research if parent history is unavailable. Model and effort come from `~/.chef/config.json`. See [role dispatch](../plugins/chef/codex/skills/chef-mission/references/codex-roles.md).

For a persistent registry setting, add `HAN_ADAPTERS_DIR` under `[shell_environment_policy.set]` in `${CODEX_HOME:-~/.codex}/config.toml`. A launch-shell value wins.

## Claude Code configuration

Optionally set the registry with `claude plugin install chef@chef --scope user --config "adapters_dir=<absolute-path>"` or in `/plugin`. SessionStart passes it to tools as `HAN_ADAPTERS_DIR`. Omit it for project-local adapters.

## Grok registration

Claude and Grok each keep their own Chef install. Grok checks use the chef plugin Grok has installed and enabled. They do not use the folder of the Chef copy that is running doctor.

- Install native `chef@chef` from the official marketplace, then move old Chef symlinks or junctions out of Grok's plugin directory. Back up stale `han` registrations or Chef-specific `[skills].paths` before removing them.
- `grok plugin list --json` must list one `chef` plugin from the `chef` marketplace. The plugins section of `grok inspect --json` must select that same path and show it enabled. Each `chef:<role>` agent must resolve to exactly one source at `<that-plugin>/grok/agents/<role>.md`. A missing, disabled, duplicate, or conflicting install, or an agent that resolves to another copy, means the registration is stale: move it aside and install again. If needed, add `[[marketplace.sources]]` with `name = "chef"` and `git = "https://github.com/notdevblue/chef.git"`.
- Doctor warns when that installed version differs from the Chef that is running the check. Update the copy that is behind. Do not point Grok at Claude's plugin cache.
- Verify eight skills, one hook, and six native roles from that installed plugin. Restart sessions and review trust in the project.
- To revert, use `grok plugin uninstall chef --confirm --keep-data`, restore saved settings and links, and recheck `grok plugin list --json`.

## Updates

Chef 0.14.13+ migrates shared `~/.chef/config.json` to version 2. Finish active dispatches and update all installs before opening a new Chef session. Older installs cannot read v2. Back up v1 privately if you may roll back. To revert, close sessions, save current settings, and restore both the previous plugin and v1 config. Carry over any later edits manually.

```sh
claude plugin marketplace update chef
claude plugin update chef@chef

codex plugin marketplace upgrade chef-codex
codex plugin add chef@chef-codex

grok plugin marketplace update chef
grok plugin update chef
grok inspect
```

Restart sessions after updates. For Hermes, update the registered checkout and restart the process per the [native guide](../plugins/chef/hermes/README.md). Match the installed Chef code to the running Hermes code when using Codex workers.

## Troubleshooting

Run the host's doctor skill or `python "<plugin-root>/chef_cli.py" doctor --runtime <host>` from the project. Use `health --runtime <host> --project . --repair` to repair declared artifacts, or `slots health --all --repair` for slots. A successful config check is not proof of a host reload or dispatch. Check the mission, session, and runtime in ACTIVE before resuming.
