# Grok CLI and Bot

An outside coordinator uses `chef-status`, then `chef-doctor`, then `chef-mission-brief` to wake the execution bot. That bot follows `chef-run`. New missions need an empty ready slot.

Config chooses each role's model and effort. The host tool uses this session. A different value is `chef dispatch`, which passes `--reasoning-effort`. Children return a split instead of spawning. See [roles](skills/chef-mission/references/grok-roles.md).

Register eight skills, or let the bot read the plugin tree: chef-status, chef-doctor, chef-mission-brief, chef-run, chef-mission, chef-slots, chef-adapter-init, chef-distill. chef-watch and chef-handoff stay unregistered. Install steps are in [the marketplace guide](https://github.com/notdevblue/chef/blob/main/docs/install.md#grok-registration). `grok inspect --json` shows the paths that actually loaded.

`<plugin-root>` is that path. `python "<plugin-root>/chef_cli.py" <command> --help` lists flags. The usual commands are `grok-state snapshot`, `grok-state brief`, `doctor --runtime grok`, and `dashboard --runtime grok`. Snapshot writes nothing. Brief wakes the Grok bot, or emits paste-in text when `--runtime` is claude or codex. Doctor may fill missing global config. The dashboard is local and read-only.
