"""Bind a structured review result to the verified inputs and review history."""

import json
import re
from pathlib import Path

from chef.infrastructure.paths import inside_real_root, same_path
from chef.infrastructure.locking import FileLock
from chef.mission import managed_plans, unit_contracts, unit_scope
from chef.mission.contracts import EDITABLE_FIELDS, UNIT_HEADER, UNITS_FILE
from chef.mission.storage import read_table, require_unit, write_text
from chef.verification import execution, receipts, references, reviews
from chef.verification.contracts import VerificationError, file_hash, read_json
from chef.verification.scope import followup_diff

REVIEW_ROLES = {"code-reviewer", "reviewer-small"}
KINDS = ("unit", "integration")
OUTPUT = (
    'Return one JSON object: {"schema":1,"report":"nonempty review report",'
    '"findings":[],"resolvedIds":[],"suggestions":[]}. Findings are defects, contract '
    'violations, or regressions of medium or higher. Each needs id, kind (defect or '
    'rule_violation), origin (new, unresolved or regression), severity (critical, high '
    'or medium), reason, and evidence (path and location). Put style, blank lines, and '
    'wording in suggestions. Use relatedId for regressions. Carry forward existing open '
    'IDs or confirm each resolution in resolvedIds. Read the supplied receipt and '
    'previous review if present.'
)


def bind(project, folder, row, settings, kind, path=None):
    if kind not in KINDS:
        raise VerificationError("invalid review kind")
    history = reviews.review_history(folder, row["id"])
    previous = history[0][0] if history else ""
    previous_hash = file_hash(previous) if previous else ""
    document = unit_scope.mission_only(row["files"], project, folder)
    latest = "" if document else receipts.latest_receipt(folder, row["id"])[0]
    if document or not (path or latest):
        value = unit_scope.document_snapshot(project, folder, row["files"])
        if not value:
            raise VerificationError("review needs the current unit files")
        return {"kind": kind, "receipt": "", "receiptHash": "", "previousReview": previous,
                "previousReviewHash": previous_hash, "planHash": "",
                **({"document": True} if document else {})}, value, history
    path = (Path(project) / path).resolve() if path else Path(latest).resolve()
    directory = Path(folder) / "verification"
    if not inside_real_root(folder, directory) or not inside_real_root(directory, path):
        raise VerificationError("review receipt must stay inside the owned mission verification directory")
    receipts.validate_latest(folder, row["id"], path)
    before = file_hash(path)
    value = read_json(path)
    receipts.validate_receipt(project, folder, row["id"], value, settings=settings)
    plan = value["plan"]
    if (plan.get("unitBrief") != {name: row[name] for name in EDITABLE_FIELDS}
            or plan.get("unitContract") != unit_contracts.binding(folder, row)):
        raise VerificationError("verification receipt does not match the current unit brief")
    if file_hash(path) != before:
        raise VerificationError("verification receipt changed while being read")
    selected = managed_plans.current(folder, row, required=False)
    if selected is not None:
        registered_plan = read_json(managed_plans.path_for(folder, row, selected))
        if registered_plan != {key: item for key, item in plan.items() if key not in ("unitBrief", "unitContract")}:
            raise VerificationError("verify the currently registered plan before dispatching a review")
    return {"kind": kind, "receipt": str(path), "receiptHash": before, "previousReview": previous,
            "previousReviewHash": previous_hash, "planHash": selected["sha256"] if selected else ""}, value, history


def prepare(request, owner, settings, prompt):
    kind = request.pop("reviewKind", None)
    path = request.pop("reviewReceipt", None)
    if "reviewBinding" in request or (path is not None and kind is None):
        raise VerificationError("use reviewKind and an optional reviewReceipt to bind a review")
    if kind is None:
        return prompt
    if request["role"] not in REVIEW_ROLES or (path is not None and not isinstance(path, str)):
        raise VerificationError("a bound review requires a review role and an optional receipt path")
    if request.get("previous") or request.get("files"):
        raise VerificationError("a bound review must be independent and cannot have write files")
    folder = Path(owner["state"]) / owner["mission"]
    row = require_unit(read_table(folder / UNITS_FILE, UNIT_HEADER), request["unit"])
    binding, receipt, history = bind(request["project"], folder, row, settings, kind, path)
    extra = ""
    if binding.get("document") and history:
        diff = followup_diff(request["project"], folder, row["id"], receipt["snapshot"], history)
        binding.update(followup=True, followupDiff=diff)
        extra = ("Resolve each prior finding and review only the diff. "
                 "A fix that lowers a stated goal is a finding, not a resolution.\n") + "\n".join(
            f"{item.get('id')}: {item.get('reason')}"
            for item in history[0][1].get("findings") or []
            if isinstance(item, dict)
        ) + f"\nDiff: {diff['path'] or 'none'}"
        if diff["path"] and inside_real_root(request["project"], diff["path"]):
            relative = Path(diff["path"]).resolve().relative_to(Path(request["project"]).resolve()).as_posix()
            request["inputPaths"] = [*request.get("inputPaths", []), relative]
    request.update(independent=True, reviewBinding=binding,
                   inputPaths=[*request.get("inputPaths", []), *receipt["plan"]["inputs"]])
    receipt_line = f"Verified receipt: {binding['receipt']}\n" if binding["receipt"] else ""
    body = extra or prompt
    return f"{body}\n\n{OUTPUT}\n{receipt_line}Previous review: {binding['previousReview'] or 'none'}"


def payload(result):
    value = result.get("review", result.get("result"))
    if isinstance(value, str):
        fenced = re.fullmatch(r"\s*`{3}(?:json)?[ \t]*\r?\n(.*?)\r?\n`{3}\s*", value, re.DOTALL | re.IGNORECASE)
        if fenced:
            value = fenced[1]
        try:
            value = json.loads(value)
        except ValueError as error:
            raise VerificationError("reviewer must return a structured JSON result") from error
    if (not isinstance(value, dict) or type(value.get("schema")) is not int or value["schema"] != 1
            or not isinstance(value.get("report"), str) or not value["report"].strip()
            or len(value["report"]) > 2000
            or not all(isinstance(value.get(field), list) for field in ("findings", "resolvedIds", "suggestions"))
            or len(value["findings"]) > 8):
        raise VerificationError("review result requires schema, report and findings/resolvedIds/suggestions arrays")
    return {field: value[field] for field in ("schema", "report", "findings", "resolvedIds", "suggestions")}


def record(project, folder, row, settings, runtime, session, key, store):
    from chef.workers import controller, identity

    job = controller.require_record(store, key)
    request = job["request"]
    expected = {"mission": Path(folder).name, "unit": row["id"], "ownerRuntime": runtime, "ownerSession": session}
    if (not session or not same_path(request["project"], project)
            or any(request.get(field) != value for field, value in expected.items())):
        raise VerificationError("review job does not belong to this project, mission, unit and owner session")
    adapter, owner = controller.ownership(request)
    frozen = identity.frozen_adapter(store.root, job["key"], job["token"], adapter)
    if (not same_path(Path(owner["state"]) / owner["mission"], folder)
            or controller.digest(frozen) != request.get("adapterDigest")):
        raise VerificationError("review job adapter or mission state changed")
    binding = request.get("reviewBinding")
    result = job.get("result") or {}
    if (request["role"] not in REVIEW_ROLES or not binding or job["status"] != "completed"
            or result.get("ok") is not True or result.get("after") != request["before"]):
        raise VerificationError("a successful bound read-only review job is required")
    if controller.input_snapshot(project, request["inputPaths"]) != request["before"]:
        raise VerificationError("review job inputs changed since dispatch")
    current, receipt, history = bind(project, folder, row, settings, binding["kind"], binding["receipt"] or None)
    if history and history[0][1].get("workerJob") == key and history[0][1].get("receiptHash") == current["receiptHash"]:
        return history[0][0]
    if current != {name: value for name, value in binding.items() if name not in ("followup", "followupDiff")}:
        raise VerificationError("review job receipt, registered plan, or prior review changed since dispatch")
    diff = binding.get("followupDiff") or {}
    if diff.get("path") and (not Path(diff["path"]).is_file() or file_hash(diff["path"]) != diff["sha256"]):
        raise VerificationError("follow-up diff changed since dispatch")
    value = payload(result)
    report = value.pop("report")
    status = "findings" if any(not isinstance(item, dict) or item.get("severity") != "low" for item in value["findings"]) else "clean"
    reviews.structured_findings(value, history, status, -1, -1, require_structured=True)
    proof = references.resolve_path(folder, f"verification/{row['id']}-worker-{controller.digest(report)}.md")
    proof.parent.mkdir(exist_ok=True)
    if not proof.exists():
        write_text(proof, report)
    if proof.read_bytes() != report.encode("utf-8"):
        raise VerificationError("stored worker report changed")
    inputs = None if binding["receipt"] else receipt["plan"]["inputs"]
    return reviews.record_review(project, folder, row["id"], binding["receipt"], proof,
                                 f"{job['route']['runtime']}/{request['actualRole']}", binding["kind"], status,
                                 findings_input=value, settings=settings, require_structured=True, worker_job=key,
                                 inputs=inputs)


def review_record_state(directory, record):
    from chef.workers.controller import process_owner_alive, read_json

    if not record["request"].get("recordReview") or record["status"] != "completed":
        return record
    marker = directory / "review-record.json"
    if marker.is_file():
        return {**record, "reviewRecord": read_json(marker)}
    launch = directory / "launch.json"
    if launch.is_file() and process_owner_alive(read_json(launch)):
        review = {"status": "pending"}
    else:
        review = {"status": "interrupted", "error": "supervisor stopped before confirming the review record",
                  "path": str(marker)}
    return {**record, "reviewRecord": review}


def finalize_review(store, record):
    from chef.infrastructure.errors import UsageError
    from chef.infrastructure.locking import LockBusy
    from chef.infrastructure.storage import atomic_write_json
    from chef.mission.contracts import StateError
    from chef.workers.controller import attempt_directory

    marker = attempt_directory(store, record) / "review-record.json"
    try:
        path = record_owned(record["request"], record["key"], store)
        recorded = {"status": "recorded", "path": path}
    except (VerificationError, StateError, UsageError, LockBusy, ValueError, OSError) as error:
        recorded = {"status": "blocked", "error": str(error), "path": str(marker)}
    atomic_write_json(marker, recorded, durable=True)
    return {**record, "reviewRecord": recorded}


def record_owned(request, key, store):
    from chef.workers import controller

    adapter, owner = controller.ownership(request)
    state = Path(owner["state"])
    folder = state / owner["mission"]
    lock = state / ".locks" / f"{owner['mission']}.lock"
    with FileLock(str(lock), "mission review", timeout=10), execution.unit_execution_lock(folder, request["unit"]):
        row = require_unit(read_table(folder / UNITS_FILE, UNIT_HEADER), request["unit"])
        return record(request["project"], folder, row, adapter.get("verify") or {},
                      owner["runtime"], owner["session"], key, store)
