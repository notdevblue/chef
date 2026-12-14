# Verification and unit completion

Use the current [Chef CLI](cli.md). The coordinator owns scope and completion. Verifiers run the approved plan and return actual receipts, logs, and gaps. They do not edit code, weaken checks, switch models, or delegate. Never edit the executor's `verification/` records by hand.

## Schedule and prepare

Pilot one unit before parallelizing. Start only approved units whose `after` dependencies are `done`, with disjoint file ownership (including sidecars and generated artifacts) and no unresolved exclusive resource conflicts. Freeze all declared inputs once snapshotted. For a shared editor or resource, finish relevant implementation work first and run one verifier. Prepare generated files before freezing. Do not merge approved units or reuse receipts across units.

`preflight <unit>` checks the plan, references, inputs, cwd, executables, guard, and execution path without running commands or creating receipts, logs, or locks. Readiness alone is not verification. Use the assigned verifier or managed `dispatch <unit> --role verifier`. Only a plan explicitly allowed by `verify.coordinatorChecks` may run with `verify <unit> --coordinator`, which force-runs exact pinned deterministic, read-only argv. See [adapter fields](adapter-schema.md#verification).

During `verify`, acquire all declared resource locks, run configured readiness, then evaluate reuse. Readiness failure or a busy lease is not a pass. Resource, readiness, and executable fingerprints participate in receipt identity; review and completion check identity without rerunning readiness. Cooperative leases protect supported writes, not arbitrary processes. Keep uninstrumented writers stopped and check post-run hashes.

## Plans and receipts

```json
{
  "grade": "pytest-pass",
  "inputs": ["src", "tests", "pyproject.toml"],
  "environment": {"target": "local-test"},
  "commands": [{"id":"tests","argv":["python","-m","pytest","-q"],"cwd":".","timeoutSeconds":600,"reusable":true,"outputs":[]}],
  "results": []
}
```

- Use project-relative inputs covering source, tests, fixtures, config and helpers, including generated inputs when semantically required. Exclude logs, state, and incidental build outputs. Directories detect creation and removal. Pin optional `referenceBundle` with `reference snapshot`. Changed references need scope review and a new pin.
- Record external target, revision and tool context in `environment`. Only declared `environmentKeys` enter the env fingerprint. The runner fingerprints itself, its platform/interpreter, executable and detected launcher script bytes. Python `-m` and `-c` code is not detected automatically; declare modules, imported helpers and config in inputs. Older runner identities are history, not reusable evidence. Use `--force` if external state cannot be pinned.
- Commands use literal argv, 1–3600 second timeouts, closed stdin, and no interactive wrappers or detached children. Steps execute in order and stop at failure. Include project-defined lint and contract checks before review. Missing tests, targets or parseable output do not pass by default.
- Reuse a passing receipt only against matching live input, plan, environment, policy, logs and results. `reusable: true` steps declare all outputs (`[]` for pure checks). Optional step `inputs` narrow the fingerprint to nonempty paths/globs within plan inputs. Omit if unsure. Preflight requires matches; later execution allows zero after deletion or rename. Once one step executes, rerun the entire suffix. Output drift invalidates reuse. `--force` reruns every step.
- Validate fresh JSON `results` with `path`, `equals`, `positive`, and optional project identity. If any step is reusable, bind each result to its producer via zero-based `command` index or step ID and declare the path in producer outputs. Revalidate results after reuse. EditMode proof requires correct project, passed status, positive actual execution per requested run, and evidence linking selection to execution. Do not equate selected or overall discovered counts with the requested execution. Keep Unity connect/run/log/cleanup together and never stop someone else's editor.

`chef inspect --plan <file>` or `--receipt <file>` summarizes without finding a mission or validating freshness (`current_validity: not_checked`). Receipts record per-step status, timing, executed/reused counts and repeat failures. Use existing failure evidence before retrying. Keep old outputs and use `*.latest.json` only as pointers.

## Reviews

1. Run the same full plan after edits, then start review against the latest passing receipt. Prefer managed `chef dispatch M1 --role code-reviewer`; it binds and records the result. For the native/manual compatibility path, `review-start` pins a one-use snapshot and stores content-addressed text copies. Match the review plan's input scope to the receipt.
2. First review covers the unit, its contract and callers using the same fixed references as implementation. Report unread paths as gaps. For follow-up use `review-scope M1`, previous findings, and changed contracts/callers. Binary, large, unavailable, or over-budget copies are listed without a usable diff. Reopen untouched scope only for evidenced Medium or higher defects. If inputs change during review, verify again and redo the affected review. A record with `inputChangedDuringReview` cannot complete the unit. When review-scope drops the previous review it names the first mismatch and lists content changes apart from files that entered or left the input scope.
3. Record a real independent result via `review M1 --receipt <file> --evidence <file> --reviewer <name> --kind unit --status clean|findings`. Clean means no open findings. Suggestions do not block and are not applied in the loop. Use `--findings-input <JSON|->` for structured evidence and `review-open` for open IDs.
4. Use `complete M1 --receipt <file> --review <file> --done-evidence <evidence>` only when the latest receipt and latest clean or eligible closed-low review match current inputs and completion criteria. Confirm C still owns human decisions. A worker's success text, old review, or legacy ledger does not meet this gate.

Every finding has an ID, `kind: defect|rule_violation`, `origin: new|unresolved|regression`, severity, reason, and exact evidence. Retain unresolved IDs. A regression uses a new ID and `relatedId` of an already resolved finding. List only reviewed closures in `resolvedIds` and keep `suggestions` separate. Do not lower severity retrospectively.

Use `closed-low` only after a `findings` review with all open items explicitly Low, non-regressions, and no input drift during review. The same implementer fixes only the cited lines without changing signatures, contracts, or behavior. The coordinator checks the diff and records an evidence file, zero open findings, and all prior open IDs as resolved. Never use it consecutively or for a prior regression. Managed `dispatch M1 --role reviewer-small --close-low` can check the full hashed diff under these conditions. Missing evidence or broader changes need fresh independent review. At three unit rounds or the timebox, diagnose remaining cause, references, conflicts, and verification before asking. Final integration review covers cross-unit/shared and previously unreviewed changes, with a two-round cap.

## External review command

```text
review-run <unit> --plan <file> --snapshot <sha256> --purpose <text> --scope <JSON-array> --findings <JSON-array> [--timeout-seconds 1..3600] -- <argv…>
```

The supervisor binds current effective inputs, unit contract, argv, config, executable/scripts and environment to a cooperative lease. Identical live/completed requests reuse only valid stored results. Known child activity outlives the parent CLI; uncertain launch or cleanup stays `needs-recovery` without automatic retry. Bounded stdout/stderr and a zero exit are execution evidence, not a clean review.
