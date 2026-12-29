# Hermes on macOS and Linux

Chef runs in the current Hermes task using the native local terminal backend. Remote/container/SSH backends cannot identify the host workspace and are rejected. Windows Hermes is unsupported.

## Installation

Requires Python 3.11+, project tools/permissions, an adapter and Hermes directory-plugin APIs: plugin.yaml/register(ctx), blocking pre_tool_call, tool_request middleware and namespaced skills. Checked against v0.18.2; upgrade older builds. Skill-only or plugin-disabled/safe-mode sessions lack guards.

Inspect the target, then link `<checkout>/plugins/chef/hermes` to `$HERMES_HOME/plugins/chef` (default ~/.hermes). Add chef to plugins.enabled while preserving other entries; restart CLI/gateway. Keep the checkout available. Do not enable project plugins/tool overrides. Restricted toolset lists must explicitly allow chef on the intended surface.

Native tools: chef_slot, chef_mission, chef_worker_status, chef_delegate, request middleware and mission hooks; hosts with public child lifecycle APIs also receive chef_research_read and lifecycle hooks. Load namespaced skills with skill_view: chef:mission, chef:slots, chef:adapter-init, chef:doctor, chef:distill.

Use .hermes/orchestrator/adapter.json or HAN_ADAPTERS_DIR; overrides go in runtimes.hermes, machine values in excluded local.json. The profile-home registry fallback is chef/adapters (standalone: HERMES_HOME). Use the native context's absolute `Chef CLI Python executable`, even before adapter/slot selection; terminal python3 may be older.

## Current-session work

1. Load `skill_view(name="chef:mission")` and its shared procedure.
2. Prepare via existing skills/slots/scripts/slots.py --runtime hermes create/refresh/status. Use native tools instead of run/terminal launch.
3. `chef_slot(project="/absolute/project", name="slot1")` checks readiness/ownership, runs beforeRun under lock and binds trusted task cwd. dry_run only inspects. It opens neither ACTIVE nor approval. The slot must independently resolve an adapter with the same stateDir.
4. Check chef_worker_status and mission-entry requirements, then `chef_mission(action="open", mission="<id>")`. External reservations are acquired before initialization/workspace commands. Every tool call uses explicit task context.
5. After restart, reselect with resume=true for the same persisted session. Bindings are process-local; another live session cannot take ACTIVE through this tool. Ownership changes require inspected recovery.

Do not release ACTIVE at chat-turn end. Hermes/gateway carries questions/approvals; silence, expiry, reconnects and worker output never approve. Chef does not post messages or change channel routing.

## External workspaces

Registry adapters may use runtimes.hermes.externalSlots instead of managed slots. Register manager and workspaces as exact roots of the same adapter. Local settings specify absolute root, provider executable argv, and workspaces mapping standard slot names to {path,data?}; existing absolute workspace paths must stay inside root. Optional data is an object. Managed create/refresh/remove are unavailable.

protectedCommands are case-insensitive provider-operation regexes blocked for coordinator/workers, including one-time overrides. readOnlyCommands is an exact argv allowlist after successful close, e.g. [["/opt/example/bin/workspaces","status"]]. Use an absolute executable, literal arguments, a single foreground command with shlex.join POSIX quoting, and released-slot/manager absolute terminal workdir. Chef checks ACTIVE, journals, protected commands and adapter deny rules; released-slot reads also ask the provider about availability.

Provider requests are schema-1 JSON on stdin: action, project, workspace, name, stateDir, data, clean; acquire/check/release also receive who/key. Actions: status (unreserved even if clean=false), exclusive acquire, ownership check, atomic ownership-checked release. Verify workspace identity/clean state; success is only {"ok":true} plus exit 0. Avoid identity logs/responses.

chef_slot checks availability/binds cwd; dry_run reports reservation:"UNLOCKED" after success. Mission open acquires with gateway originating-message ID and Hermes session; close waits for workers, returns the original reservation, detaches session tasks and restores prior cwd. Guard journals live outside the workspace in the profile; existing gateway-home journals persist until release. Inspect both if both exist; uncertain transitions require operator recovery. Coordinator/workers check ownership before tools, but reservation is cooperative: provider rules still govern non-Chef tools.

## Role workers

After initializing the owned mission, use chef_delegate. chef_worker_status reports the selected backend and roles permitted by agents.allow; readiness/limits are checked without silent fallback. All built-ins support researcher, dev-small, dev-medium, verifier, code-reviewer, reviewer-small.

Optional unit/files/taskKind scopes require adapter taskContracts: unit must uniquely identify an approved trusted unit, and files must be an exact subset (omission selects the full approved scope). Only native Hermes supports this path; other backends fail before dispatch. Without taskContracts, only requests without scoping fields use legacy routing.

### Hermes profile backend

Default backend hermes uses the active profile's model routing/auth. Optional workers.hermesRoles maps roles to {model,provider} routing preferences, never credentials. Requires installed lifecycle support; child tools use assigned native jobs/guards. Disable inherited MCP tools and nested delegation:

```yaml
delegation:
  inherit_mcp_toolsets: false
  max_spawn_depth: 1
```

orchestrator_enabled:false can replace max_spawn_depth. Restricted profiles must allow chef for parents and chef-worker-read, chef-worker-write, chef-worker-shell for children; Chef grants only each role's subset.

Configure under runtimes.hermes.workers, e.g. {"backend":"hermes","hermesRoles":{"researcher":{"model":"demo-research","provider":"sample-cloud"}}}.

### Codex backend

Set workers.backend:"codex" explicitly. Committed codex/agents/chef-*.toml supplies role instructions; model and effort come from the global config. Absent overrides inherit Codex defaults. Install/login with codex login using ChatGPT, install/update Chef and trust /hooks. API-key-only authentication is refused; no paid API fallback. Hooks, approval and sandboxes remain enforced.

workers.codexArguments accepts -c key=value pairs for project settings (e.g. sandbox_workspace_write.network_access). Account/model/instructions, sandbox/writable roots, hook feature/trust, approval and MCP settings remain pinned; invalid keys fail before authentication. Headless workers cannot obtain session-flag hook trust. Instead workers.guardCommand fixes a trusted argv at launch, called for each guarded shell tool with normalized stdin (owner Hermes session, agent ID chef-codex-worker); structured edits keep the local worker checks. Denial, unexpected output, failure or 8-second timeout denies the call; later adapter edits cannot drop it.

Before write-capable dispatch, a read-only probe must observe matching installed SessionStart and actual denied PreToolUse. Missing/untrusted/stale hooks fail. Mission initialization must already exist; bare ACTIVE is insufficient. Probe/work consume subscription limits.

Workers run synchronously with timeout, inherited mission guards and --no-daemon, independent of shared servers. Mission ownership/state writes and nested Codex multi-agent tools are blocked. Research/review use read-only sandboxes; implementation/verification use workspace-write. Protected-file before/after comparison detects opaque-helper mutations and fails without automatic restoration; it is not OS isolation. Worker text is evidence, not completion/approval/independent validation.

### Claude backend

Set workers.backend:"claude" explicitly. Model and effort come from the global config; workers.claudeRoles can override {model,effort}, with low/medium/high/max effort. Requires Claude Code ≥2.1.295 and logged-in account.

Without a snapshot, auth comes from Hermes environment, CLAUDE_CONFIG_DIR and credential store; isolated workers must resolve the same route/account. Known user/workspace auth/provider settings require an explicit private snapshot, rather than importing full settings.

workers.claudeSettings is an absolute private JSON path accepting only env, apiKeyHelper, awsAuthRefresh, awsCredentialExport, gcpAuthRefresh, forceLoginMethod, forceLoginOrgUUID, modelOverrides. Values are strings; env/modelOverrides are string maps, forceLoginOrgUUID also accepts a string list. Login method is claudeai/console/gateway subject to CLI account policy. env cannot replace CHEF_, HERMES_, HAN_ or PYTHON variables. Reject other settings; CLI managed policy remains authoritative.

Chef stores auth fields plus fixed phase permissions in private temporary settings, keeping secrets off argv. Auth check, hook probe and work share auth/workspace/environment. Every launch disables nested agents and proves the installed hook with a denied Bash probe. Research/review receive read tools, implementation guarded writes, verifier guarded shell; these are cooperative controls, not OS isolation.

### Named JSONL attachments

Other bridges require an explicit workers.backend name and workers.attachments[name].command: absolute trusted executable plus literal argv, without shell expansion/placeholders. The bridge inherits caller authentication; review its executable/credential handling.

Schema-1 JSONL starts with status returning roles and transport:"chef-tools-v1". Delegate receives host task ID, role, prompt, workspace, timeout and allowed tool names. Unique-ID tool requests carry tool/arguments; Chef runs them through native jobs and returns matching tool_result. Finish with result; Chef sends cancel on failure/timeout. Read-only roles receive only read. Maximum message: 1 MiB; maximum calls: 1,000. Invalid/duplicate messages, timeout or lost ownership fail delegation and revoke access.

The executable/descendants remain trusted local programs; protocol mediation is not an OS sandbox. Claude has a built-in backend; Grok Build does not. Live provider/auth behavior needs target-environment testing.

## Mission and project contracts

Use chef_mission open/resume/close with ID, or status for selected ACTIVE/ownership. Native terminal markers are rejected; other runtimes retain theirs. Hooks validate, then handlers recheck ownership under lock after all plugins accept. Blocked close preserves ACTIVE; absent ACTIVE neither authorizes another close nor proves reservation release.

workers.readOnlySources is an array of absolute files or directories outside the workspace. A file grant covers that file. A directory grant covers descendant files and directories for native reads. realpath comparison blocks `..`, symlink escape, and prefix-similar siblings. Registered directories that contain slot or mission state still cannot read that state. A legacy `{path: sha256}` map is accepted as paths only. These are trusted project configuration, never model arguments. Role contracts remain hash-pinned.

workers.roleContracts maps role to {path,sha256,modelPolicy}. path is workspace-relative TOML with developer_instructions; modelPolicy is definition/inherit. Native dispatch loads pinned instructions, fixes model at launch and verifies the returned model. Inherited definitions cannot retain a fixed model. Hermes uses host reasoning with no child effort override; Codex model_reasoning_effort is not imported and does not block readiness. Codex/Claude backends retain their settings. chef_worker_status checks hashes/contracts before mission open.

## Limits and validation

pre_verify is a bounded advisory continuation, never an unconditional Stop veto; close/question integrity remain mandatory. Distill requires explicit supported exports, not native SQLite. Observatory metadata is explicit. The supervisor cannot create new Hermes sessions; current-task execution is supported.

CI synthetic tests run on macOS/Linux/Windows. Isolated PluginManager loading/hook dispatch may also use installed Hermes source. Synthetic Windows fake-host checks do not verify native macOS/Linux worker dispatch; loading/hooks are separate and live native worker dispatch remains unverified. These checks do not establish provider behavior or external chat delivery/approval.
