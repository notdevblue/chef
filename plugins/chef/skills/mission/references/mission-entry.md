# Mission entry

Claude, Codex, and Grok run this before open or resume:

```text
chef mission enter --runtime <host> --project <cwd> --mode <new|resume> --session <id> --mission <id> --task <goal>
```

Exit 0 is JSON. `continue` proceeds to the transition. `delegate` with `launched: true` stops the parent. Exit 3 is `needs-input`. Exit 1 is failure. Entry does not write ACTIVE.

An optional `<registry>/mission-entry.json` (`schema: 1`) can run one trusted command before discovery. The command is literal argv, absolute, and outside the install. Stdin is the `beforeMission` object. Stdout is `continue`, `delegate` to an existing slot, or `needs-input`. Invalid config is not skipped.

A registered `continue` writes a 10-minute receipt bound to the cwd, session, mission, and adapter bytes. The following open or resume must match it. A registered resume keeps the original session and runtime. Close and unregistered roots use the normal path. See [transition policy](mission-policy.md).
