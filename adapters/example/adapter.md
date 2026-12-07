# Comet example adapter

Copy `project/` to a new workspace and `local.example.json` to private `local.json`. Set absolute project and slot parent paths. This fictional Python example uses portable argv for preflight, copy, setup, and verification. Replace `tools/project.py verify` with the real project's check when adapting it.

Slot preparation will not overwrite differing files, links, or special nodes. Configure explicit synchronization for existing slots. `vcs: none` does not create Git or P4 workspaces.

Only Claude's `beforeRun` attaches memory (junction on Windows, symlink on POSIX). Existing matching links stay in place. For optional caches, use `cache-copy.example.json` and copy only when fingerprints match; otherwise run the normal import. Do not share a live cache by symlink.

The guard rules are fictional examples, not permission to submit or deploy. See the [adapter reference](../../plugins/chef/skills/mission/references/adapter-schema.md) for precedence and fields.
