# Documents for decisions

Lead with the decision or the result, then the link. Ask only what changes scope, behavior, or approval. Usually one to three related choices. Omit empty sections.

| Deliverable | Template |
| --- | --- |
| Confirm B, C, or a stop | [Question](confirm-template.md), [example](examples/question.md) |
| Confirm A | [Design approval](templates/design-confirm.md), [example](examples/design-confirm.md) |
| Result | [Report](templates/report.md), [example](examples/report.md) |
| Answered decision | [Current result](templates/answered.md), [example](examples/answered.md) |

Show the changed blocks. Use a [schema table](cli.md#schema-tables) when a table is under approval. Evidence that is not the decision goes in [details](details-template.md). Keep section id comments.

The author and the reviewer use the same pinned sources. The first confirm or plan publish gets machine checks plus one `reviewSmall` review. An answer-only document change gets machine checks only; any other publish still needs review. A follow-up covers the diff and prior findings. Unchanged text reopens only for evidenced Medium+. Suggestions do not block and stay off the loop. A contract or approval change gets `roles.review`. Style preference is not a finding. Records follow [question records](question-records.md).
