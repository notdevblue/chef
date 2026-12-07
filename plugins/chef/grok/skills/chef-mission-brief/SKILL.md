---
name: chef-mission-brief
description: "Prepare a Grok coordinator handoff to the main or selected slot execution bot. Claude/Codex paste-in handoffs require explicit runtime selection."
---

# chef-mission-brief

Resolve `<plugin-root>` three directories above this skill and verify .grok-plugin/plugin.json, or inspect the active chef path with `grok inspect --json`. Bots without CLI access may use configured HAN_REPO/plugins/chef.

The coordinator reads local state with Chef scripts, prepares a brief and wakes the execution bot; it edits neither project nor mission files. Code execution follows project rules. Default runtime is Grok. Main/non-slot work goes to the project bot; slot work goes to that registered slot bot. Idle slot bots wait for a mission; new missions require empty ready slots.

1. Run `chef grok-state snapshot --project "<project>"`; on adapter errors use chef-doctor without drafting a brief.
2. If main/slot ACTIVE exists, show mission ID/stage/goal and obtain the user's new-mission decision before brief.
3. Run `chef grok-state brief --project "<project>" --runtime grok --goal "<result>"`, optionally --slot slot2. Without --slot it detects a registered current slot or selects main.
4. Deliver the output's SendToAgent: block unchanged through SendToAgent or that bot's input; never turn it into a slash command or invent bot/path values.

The block identifies main/registered slot, goal, adapter vars.main/discovered root or registered slots.tsv path, no-submit/scope limits, Chef-only state writes, and file-write scope/path confirmation. It also assigns local state/slot inspection to the execution bot using Chef scripts.
Only after explicit Claude/Codex selection, use brief --runtime claude|codex. Relay the emitted /chef:mission or $chef:chef-mission text for a human to paste. Include an empty ready slot if needed; its runtime slots command opens the session. This coordinator does not launch Claude/Codex. Grok session launch belongs to chef-slots.
