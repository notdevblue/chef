# Verification and completion

The coordinator owns scope and completion. The verifier runs the plan and returns the receipt. It does not edit code, weaken checks, or delegate. Do not edit `verification/` records by hand.

`preflight <unit>` checks the plan without running it. `dispatch <unit> --role verifier` runs it. `verify <unit> --coordinator` is only for commands pinned in `verify.coordinatorChecks`.

```json
{
  "grade": "pytest-pass",
  "inputs": ["src", "tests"],
  "environment": {"target": "local-test"},
  "commands": [{"id": "tests", "argv": ["python", "-m", "pytest", "-q"], "cwd": ".", "timeoutSeconds": 600, "reusable": true, "outputs": []}]
}
```

Inputs cover the source under test. Commands are literal argv with a timeout and closed stdin. A passing receipt is reused only when the live inputs, plan, environment, and results still match. `--force` reruns every step. `chef inspect --plan` or `--receipt` summarizes and does not check freshness.

Review after the latest passing receipt. `review-start` pins the snapshot. `review <unit> --receipt <file> --evidence <file> --status clean|findings` records an independent result. Findings are defects, contract violations, or regressions of medium or higher. Low notes go in suggestions and do not block. Clean means no open findings. `complete <unit> --receipt <file> --review <file> --done-evidence <file>` requires that receipt and a clean review of the current inputs. A recorded `closed-low` review still counts as passing.

A finding has an id, `kind` (`defect` or `rule_violation`), `origin` (`new`, `unresolved`, or `regression`), severity, reason, and evidence. Do not lower severity after the fact. Stop at three rounds or the timebox and diagnose before asking.

`review-run` binds an external review command to the current inputs. Flags are in `chef review-run --help`. A zero exit is execution evidence, not a clean review.
