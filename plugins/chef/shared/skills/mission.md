# Mission workflow

`chef …` means the [bundled CLI](../../skills/mission/references/cli.md). Read the runtime entrypoint for tools, roles, models, transcripts, VCS wrapper and distill path. Hermes uses native `chef_mission` for open/resume/close/state and its [entrypoint](../../hermes/skills/mission/SKILL.md) for execution; common approvals, independence and evidence still apply. Its default dispatch uses current-profile model/auth; optional Codex/Claude CLI or configured JSONL bridge follows the [Hermes guide](../../hermes/README.md).

Follow adapter `stages` (normally research → PoC → implementation → review). Coordinator writes mission records/briefs, dispatches and reports, **never edits code/project files**. Subordinate self-editing instructions mean roles.implement dispatch. Authors cannot judge their own work. Between gates proceed on existing approvals.

| Gate | Approval |
| --- | --- |
| A | Each design-skill stage; concept/data/communication together only if the skill has no stages. Skip A when no PoC is needed. |
| B | PoC result if any, implementation plan. Plan approval is not submit approval. |
| C | Reviewed result and final choices; submit only when requested here. |

Publish reviewed question drafts before asking in current mission chat (see [Human decisions](#human-decisions)). Metrics/queue/recommendations follow [autonomous-lab.md](../../skills/mission/references/autonomous-lab.md), never replace approvals/review, and must not invent unobserved tokens, applied models, billing or credits. Ordinary Claude/Codex/Grok shells use host permissions without Chef command exceptions; Hermes alone supports [one-time approval](#one-time-command-approval).

## Entry and adapter

Before adapter discovery for new/resumed missions, run with actual session ID, candidate/new or known existing mission ID, and the working root where transition will execute:

```text
chef mission enter --runtime <runtime> --project "<cwd>" --mode <new|resume> --session "<session-id>" --mission "<mission-id>" --task "<task>"
```

`continue`: read returned adapter. `delegate` plus `launched: true`: stop parent; slot session takes over and re-enters with its own ID. `needs-input`/failure: report and do not open. Require successful entry with identical inputs immediately before open/resume; registered receipts last 10 minutes. Follow [mission-entry.md](../../skills/mission/references/mission-entry.md) for events/routes/registration. Registered resume preserves original runtime/session; a different session must stop rather than transfer ownership. Unregistered environments retain normal adapter/guard rules. Closing/stopping alone needs no new entry; never invent an unknown existing ID.

Find/merge adapters in runtime order from [adapter-schema.md](../../skills/mission/references/adapter-schema.md), matching hook discovery. Missing adapter or `schema != 1`: recommend runtime adapter-init and stop, without doing substitute work. Read `adapter.md` and linked project rules/router/workflows. Fix one reference bundle with actual paths/sections of rules, source and approvals; use it for implementation, fixes and all reviews. Coordinator resolves new omissions/conflicts for both sides. Never copy, summarize or anonymize private project material into this plugin.

Inspect `<stateDir>/ACTIVE` and all running `mission.md` files. Show existing id/session/openedAt and obtain user confirmation that another window is not still running before resuming/closing; never seize a live session. Activity older than `mission.staleHours` (default 24) is merely suspected stale, not permission to close. Approved stale close uses `close-stale --force-close-stale` (removes ACTIVE, marks stopped, writes `force-close.log`). A running mission lacking matching ACTIVE needs a resume/stop decision; a new task requires deciding what to do with the existing mission first.

When resume is blocked by a worker reservation, preview it with `chef mission recover` and do not close ACTIVE. Drain confirmation is written only by that reservation's supervisor, so a closed owner session cannot leave it. After the user confirms, any runtime may release the stopped reservation with `--force-takeover` on `chef mission recover --apply` or on `chef mission enter --mode resume`. Live tracked processes still block the release. The release drops the lease and leaves ACTIVE, the unit, workspace edits, and the previous result in place. Then enter and resume, and inspect the unfinished changes.

## Mission transitions

For Claude/Codex/Grok, execute each transition **alone** from the actual working root, replacing action `open` with `resume`/`close` as needed:

```text
chef mission open <id> --runtime <claude|codex|grok> --session "<actual-session-UUID>" --project "<absolute-working-root>" --request "<fresh-UUID>"
```

Hooks create only two-minute single-use preparation receipts, never ACTIVE/allow-once/sessions changes. Actual CLI, after host permission, rechecks input/ownership/adapter/entry under lock before mutation. Denied retries need fresh request IDs. Legacy echo han-mission cannot mutate; preparation notices are not success. Empty-runtime ACTIVE requires normal resume before dispatch. Hermes retains native transitions.

Choose tier first: S = one/two-file single change; M = several files with verification gates; L = multiple layers/PoC/human decisions. Offer ordinary work or a single dispatch for S; open only if the user still requests a mission, using `--force-tier`. Init rejects unforced S and warns when tier is absent.

ID: YYYYMMDD-<short-slug> (letters/digits/hyphens). After continue, open alone with identical id/session/cwd. Require CLI success and matching ACTIVE id/session/runtime; otherwise stop without files/unguarded work. Then `chef mission init --tier <M|L> --goal "<goal>"`; rejected S init closes. Goal first line summarizes target/outcome; scope/conditions below blank line support dashboard expansion.

## Records and shared knowledge

Coordinator alone writes state; agents return results. Preserve machine tokens: states `진행`/`중단`/`닫힘` (running/stopped/closed), confirmations `승인`/`생략` (approved/skipped), goal section `## 목표`. Human-only sections are Content check / Specification / Instructions.

| Record | Purpose |
| --- | --- |
| `mission.md` | Goal/stage/approvals/research/spec/directions; update before stage/confirmation changes. |
| `units.tsv`, `ledger.tsv`, `decisions.tsv` | Briefs/status, verification verdicts, provisional `[~]` decisions. |
| `questions/<id>.json` | Canonical questions/items/answers; question CLI only. |
| `confirm-<A|B|C>.md`, `ask-<n>.md` | Generated human documents; staged A: `confirm-A<n>.md`. |
| `details/<same-filename>.md` | Current technical spec/evidence; question history: `details/history/<id>.md` and archived revisions. |
| `report.md`, `details/report.md` | Human result/evidence; author returns body for coordinator to apply. |
| `sessions.tsv` | Owning sessions/transcripts recorded on open/resume. |

Use CLI only for TSVs/mission headers: `mission init`, `mission context --json`, `unit`, `ledger`, `decision`, `brief`, `reference`. Never bypass rejected briefs/grades/done/history by direct editing. Direct writing covers mission prose/reports/details only; question CLI owns canonical/generated questions. Follow [verification-workflow.md](../../skills/mission/references/verification-workflow.md) for verification/completion and [CLI documents](../../skills/mission/references/cli.md#documents) for sharing. Outside project use `--project`; another mission uses `--mission`; discover syntax through `chef <command> --help`.

Published root questions/matching details display automatically irrespective of share/hide; run `question check` before sharing. Display proves neither review nor approval. Review and explicitly register each report/asset with `chef document share report.md details/report.md details/result.png --runtime <runtime>`, then `document list --json`; re-review/re-share edits, withdraw via `document hide`. Paths are mission-relative; state telemetry needs no sharing.

Reusable knowledge belongs in versioned `Wiki/`, not solely ignored mission state. Dispatch approved designs/contracts/decisions/reproduction/verification/constraints/follow-ups to implement as soon as agreed. Respect partial approval, marking provisional/unapproved/deferred content. Update existing organization/index; ask if location is unclear. Keep raw answers/approval/review history/briefs/logs/TSVs in state. Move shared knowledge to Wiki, linking it from mission specs/details/briefs without promoting unapproved detail. Wiki must work without mission/private paths/transcripts, using repository-relative links and preserved reproduction assets. Distinguish verified/unknown and local writing/availability to others. Record Wiki paths/unit/checkpoint/submit status in mission spec/detailed handoff and readiness/remaining work in human report; submit/push permission is separate.

With `guard.p4Client.require`, p4 writes require matching global client (slot/mainClient/.p4config). Use fixed-client runtime wrapper, not raw writes:

```text
python "<p4-wrapper>" edit -c <CL> <file>
python "<p4-wrapper>" --which
python "<p4-wrapper>" --dry-run sync -q //...
```

The guard evaluates equivalent `p4 -c <workspace> ...`, including submit denial.

## Dispatch

Native is the default when this host is the worker runtime, `workers.roles.<role>.<runtime>.enabled` is not false, and model/effort match the role file: Grok `spawn_subagent`, the Claude Agent tool, or Codex spawn. `chef dispatch <unit> --role <role>` is only the fallback when native cannot run (another runtime, model/effort mismatch, or account switch). `enabled: false` is the only off switch, and that row is neither a native call nor a dispatch candidate. `rolePolicy.noDelegation: true` only adds a no-delegation line to worker briefs and does not choose native or dispatch. See [cross-runtime-workers.md](../../skills/mission/references/cross-runtime-workers.md). Native calls need no Chef registration/result wrapper or fabricated receipts. Do not construct transport JSON/IDs/hostTools/hostRoles/job keys/tokens/files. Dispatch selects services/accounts and manages CLI execution/collection/review records. Repeat short command to collect existing work. --retry starts another attempt only after that job has stopped and its changes have been inspected. It continues the worker only when the result has a session id and the project, mission, unit, and role still match; the current ACTIVE owner may continue it. A stopped attempt with no session starts fresh. The unit handle stays on the last job that exists until the new attempt reserves one.

Respect allowlists/profiles/pins/approval/independence/file scope; use --mode/--profile/--stage only when needed. `--mode native` runs a managed worker on the host runtime and its current login. Missing host context/manual protocol work is a dispatch defect. Missing/failed roles stay unverified with evidence/unfinished scope; no role/model substitution or generic-agent role-body copying. Runtime defaults apply only without configured roles. Models/effort and inheritance come solely from ~/.chef/config.json, never project headers or legacy rolePolicy.model. Apply [role models](../../skills/mission/references/cross-runtime-workers.md#role-models) and [usage-policy.md](../../skills/mission/references/usage-policy.md) for packaging/batching/measurement.

## Research (kind: research) and PoC (kind: design)

Dispatch read-only roles.research in parallel on narrow design/code/reuse/data/verification/risk questions; summarize evidence paths. New screens/rules/data structures need PoC; approved relevant specs permit bug-fix/refactor skip of A. Accepted documents/user authorship, other features' decisions/mocks/dummy servers/Proto layouts and existing behavior are evidence, not this work's storage/communication approval. Propose sourced rules for approval. If unclear default to PoC and ask about skipping. Redesign instructions return to adapter design skill, not generic document writing.

Dispatch researchers and draft authors (implementSmall, fallback implement). Before drafting inspect referenced sibling Proto/Model/RPC/shared patterns, following solved structures or explaining project deviations. Follow design skill stage/order/parallelism exactly; later stages wait for prior approval, unstaged bundles state dependencies. First agree skeleton tables/routes/names/types/meanings/decisions, then complete enums/mappings/existing tables/verification in details while showing all approved columns/constraints/contracts in human text. Skeleton agreement is not full approval. Publish A/staged A; corrections revise same ID. Record approved directions/stop rules and approve A only after every stage.

Before production dispatch reread actual skill and preserve its unit division/order, orchestrator prerequisites as implement units, generators/shared modules, fresh agents for post-approval area changes, confirmation points and capture/report checks. Briefs contain required source/read scope/schema/contracts/names/tools, not just confirmation links. Continue unrelated work during questions. One PoC review round; exclude capture/report-judged items; all skill checks must pass. Approved PoC becomes implementation/Wiki spec, linked from mission/briefs; record/update entry via `mission set --poc <workspace-relative-path>`.

## Plan and gate B

Milestones must finish within one hour with measurable done conditions matching approved PoC. Add complete briefs via unit add:

| Fields | Meaning |
| --- | --- |
| id/goal/files/done | M1/M2…, one-sentence goal, ownership, measurable completion. |
| verify/timebox/forbid/human | Adapter commands, minutes, prohibitions, human-only checks or `-`. |
| after/unit/started/status | Prerequisites or `-`, CL/branch or `?`, CLI timestamp, todo/doing/done/held. |

Identical normalized unit set is a no-op; actual brief changes version contract identity and require reverification, even if reverted. Preserve old receipts/ledger as history; follow verification-workflow's sidecar/journal/committed-view contracts, never reuse old-version receipts.

Avoid only Perforce +l exclusive-lock files. Files opened in another client, workspace, or slot still proceed on this CL; sync and resolve before submit. Parallelism requires frozen approvals, representative M1 complete, and disjoint code/metadata/generated/shared-resource ownership; ready is only a candidate. Overlap needs one unit or after. One-way dependencies require predecessor done, then start/submit in order; return alone is insufficient. Circular build/verification dependencies share a unit. Before B ensure independently submittable units after predecessors. Shared CLs never merge approved milestone scope/receipts; new coherent small units still obey one-hour limit. Separate machine-unjudgeable human checks for C. Brief ownership/user-visible completion/counterexamples/return and fixed fix-brief fields follow verification-workflow.

Publish B with PoC/result, goals/done/verification scope, human checks/risks/scale; keep exact files/commands/units in details. Record directions if A skipped. Project rules determine implementation/division without extra questions; scope changes need approval. Mark B approved, without submit permission.

## Implement (kind: implement), verify, review, complete

Finish M1 first. Then select **all** currently eligible units (all `after` done, contracts frozen, disjoint ownership/resources), prepare each unit/branch using adapter procedures, and `unit set <id> --status doing --unit <CL>`; CLI records started and rejects unmet dependencies. Dispatch one implementer per selected unit in the same turn.

Freeze latest directions/answers/approval/source/rules/templates with `reference snapshot`; dispatch `brief <id> --references <bundle.json>`, reusing that bundle for fixes and all reviews. Use implementSmall for fully specified small changes, otherwise implement. Provide full row, relevant spec/adapter sections and forbid. Initial implementers inspect entire changed functions/blocks or documents against fixed sources, fixing clear defects before return. Fix rounds inspect changed lines/direct callers only; report out-of-finding changes. Return actual comparison paths/sections/scope, checks/results, evidence, exclusions/reasons, unrun verification, unfinished work and remaining judgment. Partial self-check never proves whole compliance or replaces independent review. Partial return/failure/turn limit is neither done nor a reason to request approval: coordinator diagnoses and redispatches remaining authorized scope, respecting limits/stop conditions.

### Verification and independent review

Read and apply [verification-workflow.md](../../skills/mission/references/verification-workflow.md) for full plans/input identity/reuse/receipts, Unity sequencing, review snapshots/finding IDs/fix briefs/closed-low/completion. Create one full plan per unit with target commands/inputs/environment/referenceBundle; preflight first. Only explicit executionPolicy permission allows `verify <id> --plan … --coordinator`; otherwise one configured/default verifier executes/collects. Different resources run as implementations return; shared resources wait for relevant implementations and use one verifier. Verifiers cannot edit code/tests/config/scope/model or delegate. Play briefs require project/interactions/expectations/evidence; failures return evidence/unfinished reason. Executor handles bounded waits/results, without agent polling loops.

Reuse valid unchanged full-plan/input/environment/results (including executor-validated implementer runs), rerunning invalidated scope/results/environment/inputs. Include required lint/convention commands and pass before review; supply output to reviewer. After fixes reverify the same full plan; declared reusable stages run only when touched. Never narrow plans to evade scope continuity. Coordinator owns editor lifecycle: use only for verification/import, reuse preexisting instances, record PID/start/project for owned instances and gracefully close only those after work or failure/timeout/question waits. Unknown ownership means preexisting; do not force-close blocked work. Implementers request Refresh.

Review verified units as they return, parallelizing disjoint files. First deep review: fresh roles.review, no fork; runtime routes narrow rereviews. Meaning-preserving prose/questions: machine checks plus one small independent semantic review against diff or approved source/structured inputs. Taste/equivalent expression is not a finding. Escalate only evidenced contradictions or important DB/API/approval/sharing changes beyond small review; never duplicate AI review of generated Markdown. All roles follow project rules.

Run review-start immediately before review and freeze its scope until return; mid-review changes enter next review-scope without repeating that review. A dropped baseline names the first mismatch and separates content changes from files that entered or left scope. First review checks defects/rules/contracts/callers against fixed bundle, separating suggestions and unread-path gaps; fill gaps within that round. Rereview is diff/prior findings/affected contracts; unchanged text reopens only for evidenced Medium+ violations, Low becomes suggestion. Stable finding IDs/cause/resolution distinguish unresolved/new/regressions; group common fixes. Determinate fixes may reuse implementer; PoC fresh-agent rules prevail. Zero open findings is clean; suggestions remain optional follow-ups.

All-open-Low nonregression cited-line fixes without signature/contract/public behavior changes may use same implementer then coordinator diff-only ID resolution, review --status closed-low, without reviewer. Apply reference conditions (no consecutive closed-low/no changed review inputs); otherwise independent rereview/stop rules. Record actual result files for every status: clean/findings --findings-count, first structured findings --findings-input; read prior IDs through review-open, closed-low --resolved-id. Maximum three rounds; PoC one-round rule overrides.

### Completion and reporting

After all done conditions, checkpoint via adapter shelve/commit then `complete <id> --receipt … --review … --done-evidence …`. Changed inputs or missing independent evidence reject; never edit TSV to force done. Tests alone are insufficient. Completion returns next status, so do not immediately query status again; failures/holds use context. After M1 adjust remaining brief/commands only within approved scope via `unit set`, recording `decision add`.

Return detailed result/evidence files through `handoff <id> --summary <result> --detail <detail> --evidence <evidence>`. Keep chat to result/next/unknowns plus suggestions and closed-low follow-ups. With `report.push` and notification tools, send short completed-unit/grade/decision/next updates. Draft human/detail documents only for human decisions or final sharing, through assigned authors below. Label IDs meaningfully, e.g. `M2 (request validation)`.

## Integration review (kind: review), audit and C

Once units are done/held, review connections/shared contracts/unreviewed changes using reviewLoopSkill or fresh review, carrying valid reviews/verification without restarting unchanged units. Interpret skill edits/roles/stops through adapter/workflow; integration limit two rounds. PoC gets production review/resolution only, no extra CL loop. Separately compare implementation with approved PoC; fix or record [~]. Changed units reverify full plans/update ledger/checkpoints.

Obtain all transcripts and dispatch read-only fresh audit (fallback review), preferably different model from implementation. Search records rather than loading entire logs. Check every decision/ledger action/evidence/run ID, omitted choices/abandoned attempts, unsupported pass claims and risky choices. Append corrections via decision add --fixes Dn/new rows, never erase history. Detailed report names auditor/model, findings with lines/times or none, or inability/reason; human report preserves material risks/unknowns/missing audit.

C human report: result/decision-relevant limits/next work. Details preserve verification/human checks/provisional decisions/held reasons/audit/prevention/unit-shelf list/grades/evidence/history and Wiki paths/content/VCS availability. Check reusable knowledge is discoverable without mission state. Run runtime distill over all transcripts; include numbered candidates or none in C, applying selected numbers within mission. Publish C with report and final choices; keep guard active, process requested fixes through implementation/review.

Explicit close or submit: update Wiki/handoff/readiness. Close-only request closes immediately. Submit request authorizes named CLs only; keep mission open, finish Wiki changes in those CLs, use project tools and separate adapter prechecks. Hermes blocks use one-time approval. Extra CLs or retry after failed gate require fresh approval; failure reports cause/fix and stops. Complete post-submit checks, record submitted numbers/handoff, then `mission set --state 닫힘` and separate close transition (removes allow-once). Plan approval never authorizes submit/merge/deploy.

## Human decisions

Before drafting/revising/sharing/answering, read and apply [question-records.md](../../skills/mission/references/question-records.md), relevant [human-writing.md](../../skills/mission/references/human-writing.md) template/example and [details-template.md](../../skills/mission/references/details-template.md). Their schema/block/revision/editorial/reopening/history/answer/preview contracts are mandatory. `questions/<id>.json` is authority; root ask/confirm and matching details are generated outputs, never directly edited. Publish reviewed drafts; record answers through CLI in current chat. Dashboard is read-only. Preserve legacy input/`.dashboard-answers/`/history; explicitly migrate Markdown without inferring approval. Use meaningful IDs.

Assign one author/question a separate `chef question template --kind question` draft (new A: `--kind design`) and same-ID/revision `details/<same-filename>.md`. Supply actual paths to fixed sources/latest answers/status, ID/revision, draft/output/detail, rules/template/example. Author checks complete text/details against these, fixes defects and returns evidence/judgments; corrections return to author, without coordinator polishing. For reports the author returns completed full/section bodies for coordinator to apply exactly (harness rejects agent report-file writes). Details hold current spec/evidence/scope and archive links, never duplicate status or obsolete logs.

Ask prerequisite decisions first with recommendation/alternatives/impact. Preserve IDs, numbers, option meanings, answers/status/approval scope. Use `schema-table` for data definitions, prose/lists for comparison. Present one full current approval object in structured blocks, clearing legacy body when blocks exist: table columns/types/keys/constraints, route request/response, rules/scope/exclusions. Deltas alone or unseen designs cannot be approved. Show current selections/effective conditions without redundant completed answers. Verify actual external implementation/state; distinguish observation/inference/unknown. Details retain absent screen/Proto/Model/client-memory/enum/data mappings (existing Proto as deeply as Model) and exact files/commands/CL/shelf/run/audit; human text shows decision impact/limits.

Question CLI lifecycle is mandatory: read `question show <name.md>`, edit separate draft, increment revision/align details, publish with --input/--expect-revision. Definition changes require reopen_items; selected is answer-only; changed approved scope requires pending approval/reason. --editorial in patch/preflight/publish is existing-document equivalent-meaning only, preserving IDs/answers/history/status/options/selection/structure/scope. Keep unchanged approvals; new decisions use next ask. Scoped collective answers map to items without re-entry.

Immediately preserve every partial/full answer's original/date/revision/item changes through `question answer <ask-1.md> --input -`, then check. Clarifications do not approve/resolve; preserve unanswered/withdrawn/conditional states per question-records. Author corrects effective selections by reviewed revision. State CLI records overall confirmation, decision add provisional decisions; item completion is not A/B/C. Dispatch eligible independent units immediately.

Preflight --preview plus machine checks/one independent semantic review precede publication; use fixed sources/current answers/approval/rules/template/example and review routing/findings/gaps above. Author validates feedback, coordinator publishes/inspects final output. Run question check after publish/answers and before sharing; corrupt/missing/mismatched records fail. Only correct-source/output mismatch may use question render, then check; source changes need revision. Preview current decisions/options/impacts/dependencies/table decisions, complete approval scope/exclusions/result and detail/history links; never claim unseen checks.

Verify automatic question/detail links; explicitly document share reports/assets and check returned paths. Edits need independent change/prior-finding/contract review and re-sharing; unchanged text reopens only for evidenced Medium+. Report failures, continue unrelated work. Chat leads with decision/result/descriptive human link; relative viewer links, named Markdown or encoded forward-slash `file:///` URL where required. report.push notifications follow checks; no long confirmation documents in question tools. Display proves no review/approval. Resolve record warnings; older sessions reread contract.

## Stop rules

Normally continue: choose a reversible conservative option and record `[~]` through `decision add` with choice/reason/affected milestone. Before asking, inspect actual CL/file ownership, answers/approval scope, tool connections/processes. Resolve queries and authorized repair yourself; do not repeat settled questions.

Stop only when:

- A blocking decision has no conservative option.
- An irreversible action is needed (submit, deletion, external transmission, deployment, shared sync), subject to C's explicit submit path.
- Approved goal/design/scope must change, including removing work to avoid overlap; reporting alone is insufficient.
- A subordinate skill explicitly requires confirmation.
- A milestone exceeds timebox, Medium+ remains after three review rounds, fixes conflict or the same finding recurs without convergence.

At limits, first diagnose unresolved cause, missing/conflicting references, regressions, remaining decisions/fixes/verification; never ask only for more identical rounds or reduce quality/scope. Low-only work satisfying closed-low closes without asking; otherwise independently rereview or ask. Share diagnosis/decision in `ask-<n>.md` and continue unrelated work. These A/B-approved rules override generic ask-first habits during the mission, ending when it closes. `brief` returning `needs-replan` requires diagnosis before new dispatch, not simply extending timebox.

### One-time command approval

Hermes existing shell guard only: after explicit current approval for the exact command, coordinator appends that single command line to `<stateDir>/<id>/allow-once` using file-edit tools, preserving other lines, then executes the identical standalone string. Existing current-request approval suffices; plan/review approval does not expand execution permission. Do not delegate registration/execution to the user. Hook matches the whole command ignoring edge whitespace and consumes one line even on failure: no multiline/chains, and a rerun needs a fresh line plus existing mission/adapter retry policy. This cannot bypass question/verification input protection, ownership errors or runtime permissions. C submit request covers only requested CLs.

## Stop, resume and improve

On user-requested stop, wait for active dispatches, mark unfinished units held, finish report, `mission set --state 중단`, then close. Retain/list units/branches. Skip transcript audit, explicitly recording that reason in detailed report and human remaining-check limits.

After compaction/restart, run context first; inspect mission/approval/VCS state and only current briefs/relevant source/decisions/verdicts by ID, not whole historical TSV/logs. Original approvals/questions/stop conditions survive summaries. Run question check and fix record warnings. Same session with unchanged ACTIVE ownership retains guard; changed/unknown session requires the ownership confirmation above, successful enter `--mode resume`, then resume transition and ACTIVE checks. Do not reapprove approved gates; redisplay pending ones. For doing units inspect open files, latest ledger and returned task bodies/evidence/completed scope/inputs/receipts before redispatch. Reuse valid results even when cancelled/interrupted; rerun only missing/invalid results, dispatch unfinished scope only. Cancelled is not clean.

Repeated mistakes (twice in this mission or prior detailed-report prevention proposals) become detailed-report prevention candidates for C; direct user corrections qualify once through distill. Prefer structure → types/scripts/guards → tests → documentation only for judgment. Record failure evidence, selected level and why higher levels cannot work; for guards/tests state how actual failure is reproduced. Chef-process defects target CLI/guards before more skill prose. Human report links the C candidate; apply only chosen items using project document/adapter rules.

One mission per workspace; use runtime slots for concurrency, one session and A/B/C per slot. Avoid only Perforce +l exclusive-lock files; files opened elsewhere still proceed on this CL, with sync and resolve before submit. No coordinator project edits, unrequested submit/merge/deploy, modifications to another session's units, test-only done, permanent agent swarms, unattended overnight loops or automatic stopped-session resume.
