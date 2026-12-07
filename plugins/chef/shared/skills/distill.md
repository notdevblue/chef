# Distill feedback

Read runtime transcript/log/memory contract and [bundled CLI](../../skills/mission/references/cli.md). Extract durable user corrections from original transcripts, including before compaction. Apply selected candidates only; selection is no commit/submit approval.

## Extract

Keep transcripts/output/candidates/HAN_DISTILL_LOG outside public checkout in authorized private storage.

```text
chef distill --runtime <runtime> extract --transcript "<transcript>" --out "<private-temp>/distill.md"
```

Resolve session via runtime hook/ID/format, never newest file/cwd. Missions pass every transcripts path with repeated --transcript, including runtime handoffs; disclose missing paths. Extractor excludes duplicates/tools/reasoning/injected instructions. Watermarks skip processed messages (--all restarts); preserve output session/until exactly. Read UTF-8 output; stdout shows counts/progress only.

Read messages with preceding answer. Keep reusable design/style/workflow corrections/repeated complaints; discard task-local choices/approvals/questions/completed one-off fixes. Usually discard most. None: report and record seen.

## Route and deduplicate

No company/customer/private-project source, summary or anonymization may become public plugin candidates. Personal preferences stay private too. Use authorized private guides/external rules/memory; unclear authorization means defer/ask, never disguise as public general rule.

| dest | Destination |
| --- | --- |
| guide | Team-wide project code/naming/design; code-rule default. Without guide use memory, explaining why. |
| memory | Personal habits/preferences/facts unsuitable for guides. |
| rules | Cross-project personal rules at verified external local path. |
| plugin | Chef mission/slots/CLI/guard defects. |

Choose strongest feasible prevention: structure → types/scripts/guards → behavioral tests → docs for judgment only. Explain why stronger measures fail; guards/tests include how actual failure triggers them.

Search project AGENTS/guides, memory index/files, confirmed rules or Chef source; also rejected TSV entries. Do not repropose equivalent rejections. Existing ignored rule requires enforcement, not another sentence.

## Propose, apply, record

Number candidates in chat or C feedback section: short quote/context, dest/file, draft change, prevention/reason, duplication result. Confirm rules path/cross-runtime scope unless already approved. Apply chosen numbers only; reject others. Guide follows project/VCS rules in mission unit without submit. Memory follows provider rules (change note if required). Rules edit confirmed external path only; Chef neither distributes nor injects them. Plugin changes require version/update/new session, /hooks retrust for hooks; commit only when requested.

```text
chef distill --runtime <runtime> record --session <id> --until <ts> --verdict 반영 --dest guide --summary "<summary>"
chef distill --runtime <runtime> record --session <id> --until <ts> --verdict 기각 --summary "<summary>"
```

Exact verdicts: 반영 applied, 기각 rejected, 확인 seen. Record each candidate with extraction session/until; finish with --verdict 확인 to advance watermark, including no candidates.

Plugin source must be a development checkout verified by Git remote https://github.com/notdevblue/chef, not manifest/layout assumptions or installed cache/marketplace clone. Ask if source path is unknown. Personal rules remain outside.
