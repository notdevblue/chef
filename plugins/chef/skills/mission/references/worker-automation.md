# Stored-unit worker execution

`worker run` constructs an execution request from the owned mission unit. Keep the goal,
file scope, completion conditions and references in that unit instead of rebuilding a request JSON.
A missing `--request-id` derives a stable operation identity. Use an explicit new ID or a
same-author `--previous` job for new correction work; unchanged retries return the saved job.
Read-only and verifier identities also bind the current inputs and latest review receipt.

```text
chef worker prepare U1 --role implement --runtime codex --session <owner>
chef worker run U1 --role implement --runtime codex --session <owner>
chef worker wait-many --key <job-a> --key <job-b> --seconds 30
chef worker sequence U1 --step implement --step verify --step review --runtime codex --session <owner> --wait-seconds 60
```

`prepare` checks the saved scope and request structure without authenticating a provider or
starting a model. A project lifecycle callback performs its project-specific checks immediately
before execution. Prepared is not an approval or a completed validation verdict.

`sequence` only runs the explicitly listed phases for one doing unit whose prerequisites are
done and whose human-decision field is empty (`-`). It journals job keys in the private worker
store. Calling it again collects the same jobs rather than starting duplicates. It stops on
failure, stale inputs, findings, missing review records or the wait deadline. Independent reviews
use fresh sessions and their structured results are recorded by the existing review validator.
The sequence does not approve questions, mark the unit done, close the mission or publish files.
Use the existing complete command and its required evidence after checking the outcome.

Native host-only roles and tools still use dispatch and native-result. A CLI subprocess cannot
inherit tools that exist only in the current host session. Missing capabilities are reported;
roles, models, account policy and file scope are not silently substituted.

## Project lifecycle API 1

A trusted adapter can opt in with `workers.lifecycle` containing absolute `argv`, an optional
`timeout` (1..120 seconds), and extra absolute file `inputs`. The executable, script, file
arguments and dependencies are fingerprinted. Callbacks run without a shell, before model work
and after result collection, with one bounded JSON reply. A nonzero exit, timeout, denial or
changed executable dependency prevents success. Their environment is child-local.

The stdin object contains schema, event (`prepare` or `finish`), job key, attempt token,
workerHome, project/mission/unit, owner runtime/session, logical/actual role, selected runtime
and profile ID, files, inputPaths, unitContract, verification and an optional projectAssignment.
It excludes account bindings and model transcripts. The project must check the live saved job,
its owner and attempt before granting any execution authority.

Reply with `{"ok":true,"receipt":{}}`; an optional instructions string is limited to 4000
characters. Project metadata is opaque to Chef. `workers.assignmentTemplate`, when configured,
resolves a `{unit}` file inside the owned mission and pins it as an input. A missing assignment
blocks the write/verifier request. A callback cannot broaden the saved unit file scope.

## Evidence reuse and presentation

`unit note U1 --text <text> --expect-sha256 missing` creates a display-only note. Subsequent
edits require the previous note hash. Notes never alter approved completion conditions, question
answers or execution contracts. A semantic change still uses unit set and invalidates evidence.

A reusable command may explicitly set `independent:true` to reuse its validated evidence after
an unrelated earlier step runs again. It needs exact existing input files and cannot consume an
earlier command output. All input/runtime/policy, output and result checks remain in force.
Default commands retain the sequential dependency and reuse behavior. Force still reruns all.

`question answer --json` returns recorded reply provenance and the current approval state.
Direct replies derive a stable ID when omitted; replay preserves the original text and record.
A selection is not inferred to be approval. Explicit approval options keep their existing rules.

## Measurement and rollout

Supervised results expose probe/work elapsed seconds and final provider usage counters when
available. Missing counters stay unknown. Probe counters are separate from work counters;
processed tokens are not account quota or billing. Hook checks remain mandatory.

Validate callbacks and scope failures in isolated projects before opting in. Keep running
installations, registry files and mission state unchanged during development. Update runtime
bundles together only in the separately selected rollout window.
