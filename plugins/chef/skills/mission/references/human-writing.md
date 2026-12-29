# Documents for decisions

Lead with the decision or the result, then the link. Ask only what changes scope, behavior, or approval.

| Deliverable | Template |
| --- | --- |
| Confirm B, C, or a stop | [Question](confirm-template.md), [example](examples/question.md) |
| Confirm A | [Design approval](templates/design-confirm.md), [example](examples/design-confirm.md) |
| Result | [Report](templates/report.md), [example](examples/report.md) |
| Answered decision | [Current result](templates/answered.md), [example](examples/answered.md) |

Show the whole current contract, not a delta. Data definitions use a [schema table](cli.md#schema-tables). Evidence that is not the decision goes in [details](details-template.md). Keep section id comments. Say when a required report section does not apply.

The author and the reviewer use the same pinned sources. Confirm and plan documents get machine checks plus one small independent semantic review. A follow-up covers the diff and prior findings. Unchanged text reopens only for evidenced Medium+. Suggestions do not block and stay off the loop. A contract or approval change gets the deep role. Style preference is not a finding. Records follow [question records](question-records.md).
