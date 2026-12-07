# Documents for decisions and handoff

Lead with the current decision or result. In chat, give the recommendation, what changes, and the document link. Ask only decisions that change scope, behavior, or approval. Usually one to three related choices are enough; defer choices that depend on the answer.

| Deliverable | Format | Fictional example |
| --- | --- | --- |
| Scope, Confirm B/C, or stop question | [Question](confirm-template.md) | [Book list](examples/question.md) |
| Confirm A design | [Design approval](templates/design-confirm.md) | [Reading-state update](examples/design-confirm.md) |
| Result and next step | [Report](templates/report.md) | [Reading-list report](examples/report.md) |
| Answered decision | [Current result](templates/answered.md) | [Reading-state decision](examples/answered.md) |

Put each contract in one place. Use current structured blocks for the full approval target, with selection tradeoffs separate from exact rules and scope. Use paragraphs for connected prose, rules for conditions and consequences, steps for actual sequences, and [schema tables](cli.md#schema-tables) for data definitions. Do not make readers approve a diff alone. Keep technical evidence not already covered in [details](details-template.md); link history instead of repeating old contracts or verbatim replies. Omit empty sections and irrelevant future work.

For a managed report or detail, write in the reader's language and preserve the draft's section ID comments. If a required report section does not apply, say so briefly instead of deleting it. The dashboard reads the report's `result` section regardless of its visible heading.

Preserve IDs, meaning, scope, owners, prerequisites, failures, dates and actual answers. Compare the original, current canonical JSON, current answers, and approval scope before rewriting. Confirm full replacement before marking a document superseded. Change only drafts and allowed detail, not stored mission state, canonical question records, logs or historical evidence. See [question records](question-records.md).

## Review

The coordinator pins the same authoritative sources for author and independent reviewer. The author checks actual scope, source clauses and assertions before returning. Run structural and source-preservation checks first. A small rewrite with meaning and approval unchanged needs one small independent meaning review of the diff or new structured input against approved sources. Rendered Markdown is not a second AI review. Missing comparison evidence, consequential contract changes, or contradictory approval go to deep review with the specific issue. Mechanical checks and stylistic approval do not establish semantic correctness.

Use fixed IDs and source evidence for findings. Follow-up review covers the changed section and its effects. Do not turn style preferences into defects. Review the final view for duplication and preserved conditions, not just fewer visible lines.
