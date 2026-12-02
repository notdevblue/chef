"""Resume an explicitly requested unit sequence without rewriting dispatch JSON."""

from copy import copy
from pathlib import Path
import time

from chef.infrastructure.locking import FileLock
from chef.infrastructure.storage import atomic_write_json
from chef.mission.contracts import NONE_CELL, UNIT_HEADER, UNITS_FILE
from chef.mission.storage import read_table, require_unit
from chef.workers import controller, unit_requests
from chef.verification.contracts import VerificationError


def require_verification(request, folder, row):
    from chef.workers import review_results

    adapter, _ = controller.ownership(request)
    review_results.bind(request["project"], folder, row, adapter.get("verify") or {}, "unit")


def require_current(job):
    request = job["request"]
    adapter, _ = controller.ownership(request)
    if request.get("adapterDigest") and controller.digest(adapter) != request["adapterDigest"]:
        raise ValueError("sequence adapter changed; inspect the prior result")
    if request.get("implementation") and controller.implementation_digest() != request["implementation"]:
        raise ValueError("sequence implementation changed; inspect the prior result")
    result = job.get("result", {})
    if "after" in result and controller.input_snapshot(request["project"], request["inputPaths"]) != result["after"]:
        raise ValueError("sequence result inputs changed; inspect the prior result")
    if "files" in result and controller.snapshot(request["project"], request["files"]) != result["files"]:
        raise ValueError("sequence result files changed; inspect the prior result")


def run(args, store):
    if not 0 <= args.wait_seconds <= 3600:
        raise ValueError("sequence wait must be 0..3600 seconds")
    if len(set(args.step)) != len(args.step) or len(args.step) > 6:
        raise ValueError("sequence phases must be unique and bounded")
    initial = copy(args)
    initial.role = args.step[0]
    initial.review_kind = args.review_kind if initial.role in ("review", "reviewSmall") else None
    initial.receipt = args.receipt if initial.role in ("review", "reviewSmall") else None
    initial.record_review = initial.role in ("review", "reviewSmall")
    request = unit_requests.build(initial)
    _, owner = controller.ownership(request)
    folder = Path(owner["state"]) / owner["mission"]
    rows = read_table(folder / UNITS_FILE, UNIT_HEADER)
    row = require_unit(rows, args.unit)
    if row["status"] != "doing" or row["human"] != NONE_CELL:
        raise ValueError("sequence requires an active unit with no outstanding human decision")
    pending = [name for name in row["after"].split(",") if name != NONE_CELL
               and require_unit(rows, name)["status"] != "done"]
    if pending:
        raise ValueError("sequence prerequisites are unfinished: " + ", ".join(pending))
    intent_request = dict(request)
    if not getattr(args, "request_id", None):
        # Auto request IDs include read inputs. Later phases can intentionally change them.
        intent_request.pop("requestId", None)
    intent = {"request": intent_request, "steps": args.step, "closeLow": args.close_low,
              "mode": args.mode, "profile": args.profile, "allowedProfiles": args.allowed_profile}
    key = controller.digest(intent)
    directory = store.root / "sequences"
    path = directory / (key + ".json")
    directory.mkdir(parents=True, exist_ok=True)
    deadline = time.monotonic() + args.wait_seconds
    with FileLock(directory / (key + ".lock"), "worker sequence", timeout=2):
        saved = controller.read_json(path) if path.exists() else {"schema": 1, "intent": intent, "jobs": []}
        if saved.get("schema") != 1 or saved.get("intent") != intent:
            raise ValueError("worker sequence intent changed")
        for index, role in enumerate(args.step):
            if index < len(saved["jobs"]):
                job = controller.status(saved["jobs"][index], store=store)
                controller.ownership(job["request"])
            else:
                phase = copy(initial)
                phase.role = role
                phase.prompt = args.prompt if index == 0 else None
                phase.previous = args.previous if index == 0 else None
                phase.review_kind = args.review_kind if role in ("review", "reviewSmall") else None
                phase.receipt = args.receipt if index == 0 else None
                phase.record_review = role in ("review", "reviewSmall")
                phase.close_low = args.close_low if role == "reviewSmall" else False
                phase.request_id = "sequence-" + key + "-" + str(index)
                value = unit_requests.build(phase)
                value["managedExecution"] = True
                if phase.record_review:
                    value["recordReview"] = True
                if phase.close_low:
                    value["closeLow"] = True
                if args.mode is not None:
                    value["mode"] = args.mode
                if args.profile is not None:
                    value["profile"] = args.profile
                if args.allowed_profile is not None:
                    value["allowedProfiles"] = args.allowed_profile
                job = controller.dispatch(value, store=store)
                saved["jobs"].append(job["key"])
                atomic_write_json(path, saved)
            while (job["status"] in ("reserved", "running") or job.get("reviewRecord", {}).get("status") == "pending") and time.monotonic() < deadline:
                time.sleep(min(0.1, max(0, deadline - time.monotonic())))
                job = controller.status(job["key"], store=store)
            if job.get("reviewRecord", {}).get("status") == "pending":
                return {"sequence": key, "status": "running", "phase": role, "job": job["key"],
                        "details": str(path), "remaining": args.step[index + 1:]}
            if job["status"] != "completed" or job.get("result", {}).get("ok") is not True:
                return {"sequence": key, "status": job["status"], "phase": role, "job": job["key"],
                        "details": str(path), "remaining": args.step[index + 1:]}
            # A later saved phase may have legitimately changed an earlier phase's files.
            # Freshness is required at the last saved boundary before advancing/replaying.
            if index == len(saved["jobs"]) - 1:
                require_current(job)
            if role == "verify":
                try:
                    require_verification(job["request"], folder, row)
                except (VerificationError, OSError, ValueError) as error:
                    return {"sequence": key, "status": "needs-decision", "phase": role,
                            "job": job["key"], "details": str(path),
                            "error": "Verification did not produce current passing evidence: " + str(error)}
            if role in ("review", "reviewSmall"):
                review = job.get("result", {}).get("review") or {}
                record = job.get("reviewRecord") or {}
                if review.get("findings") or record.get("status") != "recorded":
                    return {"sequence": key, "status": "needs-decision", "phase": role,
                            "job": job["key"], "details": str(path)}
        return {"sequence": key, "status": "completed", "jobs": saved["jobs"], "details": str(path),
                "unitCompletion": "not-recorded", "approvalChanged": False}
