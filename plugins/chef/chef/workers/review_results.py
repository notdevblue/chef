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
from chef.verification.contracts import PASSING_REVIEW_STATUSES, VerificationError, file_hash, read_json
from chef.verification.plan import snapshot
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
FOLLOWUP = ("Verify each prior finding is resolved. Review only the changed parts in the diff. "
            "Unchanged text reopens only for an evidenced Medium or higher defect. Suggestions do not block.")


def bind(project, folder, row, settings, kind, path=None):
    if kind not in KINDS:
        raise VerificationError("invalid review kind")
    history = reviews.review_history(folder, row["id"])
    previous = history[0][0] if history else ""
    previous_hash = file_hash(previous) if previous else ""
    if unit_scope.document_only(row["files"], project, folder):
        unit_scope.require_document_checks(project, folder, row["files"])
        inputs = unit_scope.files(project, row["files"])
        value = {"plan": {"inputs": inputs}, "snapshot": snapshot(project, inputs)}
        return {"kind": kind, "receipt": "", "receiptHash": "", "previousReview": previous,
                "previousReviewHash": previous_hash, "planHash": "", "document": True}, value, history
    latest, _ = receipts.latest_receipt(folder, row["id"])
    if not latest:
        raise VerificationError("run verify successfully before dispatching a review")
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
        extra = (f"\n{FOLLOWUP}\nPrior findings: {json.dumps(history[0][1].get('findings', []), ensure_ascii=False)}\n"
                 f"Diff: {diff['path'] or 'none'}")
        if diff["path"] and inside_real_root(request["project"], diff["path"]):
            relative = Path(diff["path"]).resolve().relative_to(Path(request["project"]).resolve()).as_posix()
            request["inputPaths"] = [*request.get("inputPaths", []), relative]
    request.update(independent=True, reviewBinding=binding,
                   inputPaths=[*request.get("inputPaths", []), *receipt["plan"]["inputs"]])
    receipt_line = f"Verified receipt: {binding['receipt']}\n" if binding["receipt"] else ""
    return f"{prompt}\n\n{OUTPUT}\n{receipt_line}Previous review: {binding['previousReview'] or 'none'}{extra}"


def assembled_prompt(request, owner, extra, reuse):
    if request.get("reviewBinding", {}).get("followup"):
        owner.pop("brief", None)
        return extra
    if not reuse:
        return extra
    brief = owner.pop("brief")
    if request["role"] == "researcher":
        return extra.strip() or brief["goal"]
    from chef.workers.controller import READ_ONLY
    prefix = "Check only. Never write, edit, or create files.\nWhat to verify:\n" if request["role"] in READ_ONLY else ""
    return prefix + "\n".join(f"{field}: {value}" for field, value in brief.items()) + (("\n\n" + extra) if extra.strip() else "")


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
            or not all(isinstance(value.get(field), list) for field in ("findings", "resolvedIds", "suggestions"))):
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
    current, _, history = bind(project, folder, row, settings, binding["kind"], binding["receipt"] or None)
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
    if not proof.exists():
        write_text(proof, report)
    if proof.read_bytes() != report.encode("utf-8"):
        raise VerificationError("stored worker report changed")
    inputs = unit_scope.files(project, row["files"]) if binding.get("document") else None
    return reviews.record_review(project, folder, row["id"], binding["receipt"], proof,
                                 f"{job['route']['runtime']}/{request['actualRole']}", binding["kind"], status,
                                 findings_input=value, settings=settings, require_structured=True, worker_job=key,
                                 inputs=inputs)


def apply_suggestions(project, folder, row, receipt_path, evidence, reviewer, settings):
    history = reviews.review_history(folder, row["id"])
    prior = history[0][1] if history else {}
    if prior.get("status") not in PASSING_REVIEW_STATUSES or not prior.get("suggestions"):
        raise VerificationError("applying suggestions requires a passing review with recorded suggestions")
    documents = unit_scope.document_only(row["files"], project, folder)
    inputs = unit_scope.files(project, row["files"]) if documents else None
    if documents:
        unit_scope.require_document_checks(project, folder, row["files"])
        receipt_path, current = "", snapshot(project, inputs)
    elif not receipt_path:
        raise VerificationError("applying suggestions on a code unit requires the current receipt")
    else:
        receipt = read_json(receipt_path)
        receipts.validate_receipt(project, folder, row["id"], receipt, settings=settings)
        receipts.validate_latest(folder, row["id"], receipt_path)
        current = receipt.get("snapshot", {})
    if set(current) != set(prior.get("snapshot", {})) or current == prior.get("snapshot"):
        raise VerificationError("suggestion apply needs a same-file content change")
    return reviews.record_review(
        project, folder, row["id"], receipt_path, evidence, reviewer, prior.get("kind") or "unit", "clean",
        findings_input={"schema": 1, "findings": [], "resolvedIds": [], "suggestions": prior.get("suggestions", [])},
        settings=settings, inputs=inputs)


def completion_gate(project, folder, row, receipt_path, review_path, settings):
    if unit_scope.document_only(row["files"], project, folder):
        unit_scope.require_document_checks(project, folder, row["files"])
        current = snapshot(project, unit_scope.files(project, row["files"]))
        reviews.validate_review(folder, row["id"], "", review_path, current=current)
        return "doc-only", current, ""
    if not receipt_path:
        raise VerificationError("complete requires --receipt for a code unit")
    receipt = read_json(receipt_path)
    receipts.validate_receipt(project, folder, row["id"], receipt, settings=settings)
    receipts.validate_latest(folder, row["id"], receipt_path)
    if receipt.get("plan", {}).get("unitBrief") != {name: row[name] for name in EDITABLE_FIELDS}:
        raise VerificationError("검증 이후 브리프·완료 조건이 바뀜")
    contract = unit_contracts.binding(folder, row)
    if contract and receipt.get("plan", {}).get("unitContract") != contract:
        raise VerificationError("검증 이후 unit contract version 이 바뀜; reverification needed")
    if receipt.get("grade") not in (settings or {}).get("grades", []):
        raise VerificationError("검증 등급이 현재 어댑터와 다름")
    reviews.validate_review(folder, row["id"], receipt_path, review_path)
    return receipt["grade"], receipt["snapshot"], receipt_path


def record_owned(request, key, store):
    from chef.workers import controller

    adapter, owner = controller.ownership(request)
    state = Path(owner["state"])
    folder = state / owner["mission"]
    with FileLock(str(state / ".locks" / f"{owner['mission']}.lock"), "mission review", timeout=10), \
            execution.unit_execution_lock(folder, request["unit"]):
        row = require_unit(read_table(folder / UNITS_FILE, UNIT_HEADER), request["unit"])
        return record(request["project"], folder, row, adapter.get("verify") or {},
                      owner["runtime"], owner["session"], key, store)
