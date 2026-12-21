# Working on Chef

Use `https://github.com/notdevblue/chef` for development and releases. Do not import history from another repository.

## Changing Chef

When modifying Chef, reuse and generalize existing code, delete what becomes redundant, and keep net line growth flat or minimal. Prefer extending a current helper over adding a module, flag, or special-case branch.

## Public repository

Use fictional examples built from scratch. Never publish company, customer, or private project material, even renamed or summarized. This includes instructions and feedback, tools and paths, requirements, schemas, logs, transcripts, credentials, and derived examples. The boundary also applies to commit messages, PRs, issues, and attachments.

Keep local project values and procedures in an external registry or ignored adapters and `local.json`/`projects.json`. Never force-add them or use personal configuration as a shared default. Before publishing, review tracked files and the staged diff, remote branches and tags, and affected PRs, issues, and attachments. Keep audit material and backups private and outside the checkout. Stop and ask if material is unclear. Do not restore removed material through old history.

## Release checklist

1. Apply shared mission, role, and guard changes across Claude, Codex, and Grok. Keep host-specific behavior at its runtime boundary and document it. Check Hermes when it consumes the same contract.
2. Verify using [development checks](docs/development.md#tests). Review the branch, remote, and staged diff. Commit only this task. For bundled changes, bump the aligned plugin and marketplace versions. Leave versions alone if the payload is unchanged.
3. Push without force and verify the remote SHA. Update Claude, Codex, and Grok using the [release commands](docs/install.md#updates). Compare selected install paths, versions, and artifacts to the pushed tree. Skip reinstall only if the payload and all installs already match.
4. If user-level Codex Chef roles exist, copy all shipped Chef TOMLs from the pushed revision to `${CODEX_HOME:-~/.codex}/agents` and diff them. Preserve unrelated files and report obsolete Chef roles without deleting them. Do not create a registration where none exists.
5. In `grok inspect`, verify the selected native marketplace path, eight skills, one hook, and six shipped role names and paths. Neither `chef-watch` nor `chef-handoff` should load. Follow the [migration steps](docs/install.md#grok-registration) if an old link wins. Compare the selected manifest, skills, and invoked shared scripts with the pushed revision.
6. For dashboard changes, restart the target process and confirm an HTTP response. Tell users which open sessions need a restart, including Grok. Report SHA, push, installed versions, Grok path, checks, and any unfinished step.

Run this checklist by default unless the user narrows or defers the work. It authorizes nothing in other projects, including Perforce submit.
