# Grok CLI and Bot

Grok can coordinate and execute missions without Claude/Codex. An outside coordinator uses read-only `chef-status`, diagnoses with `chef-doctor`, then wakes the main/registered-slot execution bot with `chef-mission-brief`. That bot follows `chef-run` and project execution rules, inspecting local state through Chef scripts. New missions require empty ready slots.

Read project AGENTS.md, CLAUDE.md and .claude/rules/. Keep global execution rules in ~/.grok/rules/ and verify loading with `grok inspect`; do not duplicate them in skills.

## Native roles

All inherit the selected Grok 4.7 model; effort is fixed per role. The coordinator integrates results and handles further splits at default depth 1; children return file ownership, contracts and verification scope instead of spawning. Do not alter global depth. That depth-1 rule is what `rolePolicy.noDelegation: true` asks for; it does not turn native roles off. Follow shared phases/confirmations and the [review contract](skills/chef-mission/references/grok-roles.md#review).

| Role | Effort |
| --- | --- |
| chef:researcher | medium |
| chef:dev-small | medium |
| chef:dev-medium | high |
| chef:verifier | low |
| chef:code-reviewer | high |
| chef:reviewer-small | medium |

Deep review and record audit use separate fresh code-reviewer tasks. Narrow follow-ups and eligible small meaning-preserving documents use reviewer-small under [usage policy](../skills/mission/references/usage-policy.md).

## Registration and inspection

Follow [marketplace installation](https://github.com/notdevblue/chef/blob/main/docs/install.md#grok-registration). Inspect actual skill/agent/hook source paths with `grok inspect --json`; verify executed model/effort in child records.

Register these eight `grok/skills/<name>/SKILL.md` entrypoints, or let Bots read them from the full plugin tree: chef-status, chef-doctor, chef-mission-brief, chef-run, chef-mission, chef-slots, chef-adapter-init, chef-distill. Legacy chef-watch/chef-handoff are unregistered pointers.

Discovery prefers .grok/orchestrator/adapter.json, then .claude and .codex, followed by HAN_ADAPTERS_DIR or HAN_REPO/adapters; direct source execution can use checkout adapters/. See the [adapter contract](../skills/mission/references/adapter-schema.md).

## Commands

`<plugin-root>` is the active chef path from inspection. Run `python "<plugin-root>/chef_cli.py"` with:

```text
grok-state snapshot --project <project>
grok-state brief --project <project> --runtime grok --goal "<result>"
grok-state brief --project <project> --runtime grok --slot slot1 --goal "<result>"
doctor --runtime grok
dashboard --runtime grok --project <project>
distill --runtime grok extract --transcript <actual-path> --out <private-outside-repo>/distill.md
```

Snapshot writes nothing. Brief defaults to Grok and emits SendToAgent; explicit claude/codex emits human paste-in text. Doctor may initialize/fill global config; other diagnostics are read-only. Native role discovery proves neither dispatch nor model execution. Dashboard is a local read-only server.

Distill reads only explicitly identified supported transcripts, including ACP updates.jsonl; never choose a newest file. Its default log is ~/.grok/han/distill/log.tsv, rooted at GROK_HOME when set.

Run `python -m pytest tests/integration/grok/test_grok_entry.py -q -p no:cacheprovider` for synthetic Grok discovery coverage.
