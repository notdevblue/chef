# Verification and completion

The coordinator owns scope and completion. The verifier runs the plan and returns the receipt. It does not edit code, weaken checks, or delegate. Do not edit `verification/` records by hand.

`preflight <unit>` checks the plan without running it. `dispatch <unit> --role verifier` runs it. `verify <unit> --coordinator` is only for commands pinned in `verify.coordinatorChecks`. Other flags are in `chef verify --help` and `chef preflight --help`.

```json
{
  "grade": "pytest-pass",
  "inputs": ["src", "tests"],
  "environment": {"target": "local-test"},
  "commands": [{"id": "tests", "argv": ["python", "-m", "pytest", "-q"], "cwd": ".", "timeoutSeconds": 600, "reusable": true, "outputs": []}]
}
```

Inputs cover the source under test. Commands are literal argv with a timeout and closed stdin. A passing receipt is reused only when the live inputs, plan, environment, and results still match. `--force` reruns every step. `chef inspect --plan` or `--receipt` summarizes and does not check freshness.

Independent review binds the current unit files. Use `roles.review`, or `roles.reviewSmall` after machine checks for document-only units. Attach a current passing receipt when one exists; a stale receipt still blocks. `review-start` pins the snapshot. `review` records an independent result; flags are in `chef review --help`. Findings are defects, contract violations, or regressions of medium or higher. Suggestions do not block and are not applied in the loop; they go on a follow-up list. Any file change after a pass needs re-review. Clean means no open findings. `complete` needs a clean review of the current inputs, plus a receipt for code units. A recorded `closed-low` review still counts as passing.

The first review covers the unit. A bound follow-up keeps the same review role. Dispatch sets stage `followup` when a previous review exists; `config show --role <role> --stage followup` prints the model and effort. A document follow-up gets prior finding ids and summaries plus the diff path, and the same structured JSON result contract. Unchanged text reopens only for evidenced Medium+. A fix that lowers a stated goal or requirement is a finding, or escalate it to the owner; it is not a resolution.

A finding has an id, `kind` (`defect` or `rule_violation`), `origin` (`new`, `unresolved`, or `regression`), severity, reason, and evidence. A follow-up may reclassify an open finding; record the reviewer's current kind and severity. An open finding stays open until it is listed in `resolvedIds`. Completion still depends on the current open findings. Stop at three rounds or the timebox and diagnose before asking.

`review-run` binds an external review command to the current inputs. Flags are in `chef review-run --help`. A zero exit is execution evidence, not a clean review.
