---
name: chef-slots
description: "Manage concurrent mission workspaces and sessions: inspect, create, refresh, resume and remove. Requires slots configuration; the dashboard works without slots."
---

# Grok slots

Read the [shared procedure](../../../shared/skills/slots.md). This file is the Grok difference.

`<plugin-root>` is three directories above this skill, or the path from `grok inspect --json`. New missions need an empty ready slot. `run --runtime grok` opens the configured terminal. The dashboard is read-only.

Inject an answer only with:

```text
chef slots --runtime grok --project "<main>" inject <name> --file <answer.txt>
```

`--help` lists `--text`, `--session`, `--wait`, and `--dry-run`. The slot cwd must match. Exit 3 means the turn is not idle. Do not call `grok -r -p` yourself. Success is a recorded new turn.
