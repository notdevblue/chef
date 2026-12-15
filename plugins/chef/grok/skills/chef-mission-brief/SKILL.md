---
name: chef-mission-brief
description: "Prepare a Grok coordinator handoff to the main or selected slot execution bot. Claude/Codex paste-in handoffs require explicit runtime selection."
---

# chef-mission-brief

`<plugin-root>` is three directories above this skill, or the path from `grok inspect --json`. This coordinator reads state and wakes the execution bot. It does not edit the project.

```text
chef grok-state snapshot --project "<project>"
chef grok-state brief --project "<project>" --runtime grok --goal "<result>"
```

Add `--slot <name>` for a slot. If ACTIVE already exists, ask before starting another mission. Deliver the `SendToAgent:` block unchanged. For an explicit Claude or Codex handoff, pass that `--runtime` and give the emitted text to a person to paste. This coordinator does not launch those hosts.
