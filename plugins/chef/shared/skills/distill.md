# Distill feedback

Extract durable corrections from the original transcript, including text from before compaction. Apply only the numbers the user chooses. Selection is not submit approval.

```text
chef distill --runtime <runtime> extract --transcript "<transcript>" --out "<private>/distill.md"
chef distill --runtime <runtime> record --session <id> --until <ts> --verdict <반영|기각|확인> --summary "<summary>"
```

Pass every mission transcript. Do not pick the newest file. Keep transcripts and the log outside the public checkout. Verdicts are `반영` (applied), `기각` (rejected), and `확인` (seen, including when there are no candidates).

Keep reusable design, style, or workflow corrections. Drop one-off task choices. No company or private project material becomes a public candidate, even renamed.

| dest | Where it goes |
| --- | --- |
| guide | Project code or naming rules. |
| memory | Personal habits. |
| rules | A verified external rules file. Chef does not ship it. |
| plugin | A Chef defect, from the `notdevblue/chef` checkout, and only when a commit is requested. |

Prefer a structural or test fix over another sentence. Do not repropose a rejected candidate.
