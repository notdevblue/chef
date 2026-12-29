"""verification / reviews."""

import hashlib
import os
import uuid
from datetime import datetime, timezone
from pathlib import Path

from chef.verification.contracts import (
    COPY_BUDGET,
    COPY_LIMIT,
    PASSING_REVIEW_STATUSES,
    SEVERITIES,
    VerificationError,
    digest,
    file_hash,
    read_json,
    write_json,
)
from chef.mission import unit_contracts, unit_scope
from chef.mission.contracts import EDITABLE_FIELDS
from chef.verification.inputs import rooted_path
from chef.verification.plan import snapshot
from chef.verification.receipts import validate_latest, validate_receipt
from chef.verification.scope import (
    changed_files,
    prior_review,
    read_copy,
    review_scope_diff,
    scope_side,
    text_of,
    write_scope_diff,
)


def review_history(folder, unit):
    latest = Path(folder) / "verification" / f"{unit}.review.latest.json"
    if not latest.exists():
        return []
    history = []
    path = Path(read_json(latest).get("review", ""))
    seen = set()
    while path:
        name = str(path.resolve())
        if name in seen:
            raise VerificationError("리뷰 기록 순환 참조")
        seen.add(name)
        review = read_json(path)
        if review.get("schema") != 1 or review.get("unit") != unit:
            raise VerificationError("다른 단위의 리뷰 기록임")
        evidence = Path(review.get("evidence", ""))
        if not evidence.is_file() or file_hash(evidence) != review.get("evidenceHash"):
            raise VerificationError("이전 리뷰 근거가 없거나 바뀜")
        source = review.get("findingsSource")
        if source and (not Path(source).is_file() or file_hash(source) != review.get("findingsSourceHash")):
            raise VerificationError("이전 리뷰 지적 원본이 없거나 바뀜")
        start = review.get("reviewStart")
        if start and (not Path(start).is_file() or file_hash(start) != review.get("reviewStartHash")):
            raise VerificationError("이전 리뷰 시작 기록이 없거나 바뀜")
        diff = review.get("workerDiff")
        if diff and (not Path(diff).is_file() or file_hash(diff) != review.get("workerDiffHash")):
            raise VerificationError("이전 워커의 수정 diff가 없거나 바뀜")
        history.append((name, review))
        previous = review.get("previousReview", "")
        if not previous:
            break
        path = Path(previous)
        if not path.is_file() or file_hash(path) != review.get("previousReviewHash"):
            raise VerificationError("이전 리뷰 연결이 없거나 바뀜")
    return history


def settle_low_findings(path, history):
    source = path if isinstance(path, dict) else read_json(path)
    if not isinstance(source, dict):
        raise VerificationError("지적 입력은 JSON 객체여야 함")
    findings, resolved, suggestions = source.get("findings"), source.get("resolvedIds", []), source.get("suggestions", [])
    if not isinstance(findings, list) or not isinstance(resolved, list) or not isinstance(suggestions, list):
        return dict(source)
    lows = [item for item in findings if isinstance(item, dict) and item.get("severity") == "low"]
    blocking = [item for item in findings if not (isinstance(item, dict) and item.get("severity") == "low")]
    resolved = list(resolved)
    prior_open = {finding["id"]: finding for finding in history[0][1].get("findings", [])} if history else {}
    blocking_ids = {item.get("id") for item in blocking if isinstance(item, dict)}
    for identity, finding in prior_open.items():
        if finding.get("severity") == "low" and identity not in blocking_ids and identity not in resolved:
            resolved.append(identity)
    return {**source, "findings": blocking, "resolvedIds": resolved, "suggestions": [*suggestions, *lows]}


def lowered_severity(previous, current):
    before, after = previous.get("severity"), current.get("severity")
    if before not in SEVERITIES:
        return False
    return after not in SEVERITIES or SEVERITIES.index(after) > SEVERITIES.index(before)


def structured_findings(path, history, status, findings_count, fixed_count, *, require_structured=False):
    source = path if isinstance(path, dict) else read_json(path)
    if not isinstance(source, dict):
        raise VerificationError("지적 입력은 JSON 객체여야 함")
    if source.get("schema", 1) != 1:
        raise VerificationError("지적 입력 schema 가 다름")
    findings = source.get("findings")
    resolved = source.get("resolvedIds", [])
    suggestions = source.get("suggestions", [])
    if not isinstance(findings, list) or not isinstance(resolved, list) or not isinstance(suggestions, list):
        raise VerificationError("findings·resolvedIds·suggestions 는 배열이어야 함")
    if not all(isinstance(item, str) and item.strip() for item in resolved) or len(resolved) != len(
        set(resolved)
    ):
        raise VerificationError("resolvedIds 는 중복 없는 id 배열이어야 함")
    known, ever_resolved = {}, set()
    for _, review in reversed(history):
        known.update({finding["id"]: finding for finding in review.get("findings", [])})
        ever_resolved.update(review.get("resolvedIds", []))
    prior_open = {}
    if history:
        prior_open = {finding["id"]: finding for finding in history[0][1].get("findings", [])}
    ids = set()
    for finding in findings:
        if (
            not isinstance(finding, dict)
            or not isinstance(finding.get("id"), str)
            or not finding["id"].strip()
        ):
            raise VerificationError("지적 id 가 필요함")
        identity = finding["id"]
        if identity in ids or identity in resolved:
            raise VerificationError("지적 id 중복 또는 해소·미해소 충돌")
        ids.add(identity)
        if finding.get("kind") not in ("defect", "rule_violation"):
            raise VerificationError(
                "지적 kind 는 defect 또는 rule_violation 이어야 함; 제안은 suggestions 사용"
            )
        if "severity" in finding and finding["severity"] not in SEVERITIES:
            raise VerificationError("지적 severity 는 critical·high·medium·low 이어야 함")
        if require_structured:
            if finding.get("severity") not in SEVERITIES:
                raise VerificationError("지적 severity is required")
            if not isinstance(finding.get("evidence"), str) or not finding["evidence"].strip():
                raise VerificationError("지적 evidence (path and location) is required")
        if not isinstance(finding.get("reason"), str) or not finding["reason"].strip():
            raise VerificationError("모든 지적에 근거 reason 이 필요함")
        origin = finding.get("origin")
        if origin == "new":
            if identity in known or finding.get("relatedId"):
                raise VerificationError("기존 지적을 new 로 기록할 수 없음")
        elif origin in ("unresolved", "regression"):
            related = finding.get("relatedId", identity)
            if not isinstance(related, str) or related not in known:
                raise VerificationError("반복 지적은 이전 관련 id·이유가 필요함")
            if known[related]["kind"] != finding["kind"]:
                raise VerificationError("같은 지적 id 의 kind 를 바꿀 수 없음")
            if origin == "unresolved" and lowered_severity(known[related], finding):
                raise VerificationError("같은 지적 id 의 severity 를 낮출 수 없음")
            if origin == "unresolved" and (identity not in prior_open or related != identity):
                raise VerificationError("unresolved 는 직전 미해소 지적이어야 함")
            if origin == "regression" and (
                identity in known or related not in ever_resolved or related in prior_open
            ):
                raise VerificationError("regression 은 새 id 와 이전 해소 지적의 relatedId 가 필요함")
        else:
            raise VerificationError("지적 origin 은 new·unresolved·regression 이어야 함")
    listed, fixed = len(findings), len(resolved)
    settled = settle_low_findings(
        {"findings": findings, "resolvedIds": resolved, "suggestions": suggestions}, history
    )
    findings, resolved, suggestions = settled["findings"], settled["resolvedIds"], settled["suggestions"]
    ids = {finding["id"] for finding in findings}
    if any(identity not in prior_open for identity in resolved):
        raise VerificationError("resolvedIds 는 직전 미해소 지적만 참조할 수 있음")
    if set(prior_open) != (ids & set(prior_open)) | set(resolved):
        raise VerificationError("직전 미해소 지적은 이번 지적 또는 resolvedIds 에 남겨야 함")
    if status in PASSING_REVIEW_STATUSES and findings:
        raise VerificationError("리뷰 상태와 구조화된 미해소 지적이 다름")
    if findings_count != -1 and findings_count != listed:
        raise VerificationError("findings-count 와 구조화된 지적 수가 다름")
    if fixed_count != -1 and fixed_count != fixed:
        raise VerificationError("fixed-count 와 resolvedIds 수가 다름")
    result = {
        "findings": findings,
        "resolvedIds": resolved,
        "suggestions": suggestions,
        "findingsCount": len(findings),
        "fixedCount": len(resolved),
        "newFindingsCount": sum(finding["origin"] == "new" for finding in findings),
    }
    if not isinstance(path, dict):
        result.update(findingsSource=str(Path(path).resolve()), findingsSourceHash=file_hash(path))
    return result


def record_review(
    project,
    folder,
    unit,
    receipt_path,
    evidence,
    reviewer,
    kind,
    status,
    findings_count=-1,
    fixed_count=-1,
    findings_input="",
    settings=None,
    *,
    require_structured=False,
    worker_job="",
    inputs=None,
):
    if findings_count < -1 or fixed_count < -1:
        raise VerificationError("지적·해소 수는 0 이상 또는 미기록(-1)이어야 함")
    if receipt_path:
        receipt = read_json(receipt_path)
        validate_receipt(project, folder, unit, receipt, settings=settings)
        validate_latest(folder, unit, receipt_path)
        receipt_name, receipt_hash = str(Path(receipt_path).resolve()), file_hash(receipt_path)
        current, plan, runner = receipt["snapshot"], receipt["plan"], receipt["runner"]
    elif inputs:
        current = snapshot(project, inputs)
        plan, runner, receipt_name, receipt_hash = {"inputs": list(inputs)}, "", "", ""
    else:
        raise VerificationError("통과한 같은 마일스톤의 검증 기록이 필요함")
    report = Path(evidence).resolve()
    if not report.is_file() or not reviewer.strip():
        raise VerificationError("독립 리뷰어 이름과 실제 리뷰 결과 파일이 필요함")
    history = review_history(folder, unit)
    if not findings_input and (
        status in PASSING_REVIEW_STATUSES
        and findings_count > 0
        or status == "findings"
        and findings_count == 0
    ):
        raise VerificationError("리뷰 상태와 남은 지적 수가 다름")
    if status == "closed-low" and not findings_input:
        raise VerificationError("closed-low 는 직전 지적을 해소한 findings-input 이 필요함")
    if not findings_input and history and history[0][1].get("findings"):
        raise VerificationError("직전 구조화된 미해소 지적은 findings-input 으로 해소·이월해야 함")
    review = {
        "schema": 1,
        "unit": unit,
        "kind": kind,
        "status": status,
        "reviewer": reviewer,
        "recordedAt": datetime.now(timezone.utc).isoformat(),
        "findingsCount": findings_count,
        "fixedCount": fixed_count,
        "receipt": receipt_name,
        "receiptHash": receipt_hash,
        "evidence": str(report),
        "evidenceHash": file_hash(report),
        "snapshot": current,
        "planHash": digest(plan),
        "runner": runner,
        "round": len(history) + 1,
        "previousReview": "",
        "previousReviewHash": "",
        "diagnostics": [],
    }
    if worker_job:
        review["workerJob"] = worker_job
    if history:
        review["previousReview"] = history[0][0]
        review["previousReviewHash"] = file_hash(history[0][0])
    if findings_input:
        review.update(
            structured_findings(
                findings_input, history, status, findings_count, fixed_count,
                require_structured=require_structured,
            )
        )
        if not review["findings"] and review["status"] != "clean":
            review["status"] = status = "clean"
    fails = next(
        (i for i, (_, item) in enumerate(history) if item.get("status") in PASSING_REVIEW_STATUSES),
        len(history),
    )
    stamp = history[0][1].get("recordedAt", "") if history else ""
    if review["status"] not in PASSING_REVIEW_STATUSES and fails >= 3 and not any(
        answer.get("at", "") > stamp
        and any(update.get("status") == "answered" for update in answer.get("updates") or [])
        for path in (Path(folder) / "questions").glob("*.json")
        for answer in read_json(path).get("answers") or []
    ):
        raise VerificationError("리뷰 3회 실패 뒤에는 사용자 답변이 있어야 다시 검토할 수 있음")
    if review["round"] >= 3 and status not in PASSING_REVIEW_STATUSES:
        review["diagnostics"].append("리뷰 3회 이상: 남은 지적의 원인·해소 근거·범위를 진단한 뒤 질문할 것")
    if any(finding["origin"] in ("unresolved", "regression") for finding in review.get("findings", [])):
        review["diagnostics"].append("반복 지적: 원인과 이전 해소 근거를 다시 확인할 것")
    name = f"{unit}-review-{uuid.uuid4().hex}"
    directory = Path(folder) / "verification"
    start_path, start = pending_review_start(folder, unit, history)
    if start:
        if worker_job and start.get("snapshot") != current:
            raise VerificationError("리뷰 시작 기록이 워커 검증 입력과 다름: review-start 를 다시 기록할 것")
        if start.get("inputs") != plan.get("inputs"):
            raise VerificationError(
                "리뷰 시작 기록의 inputs 가 검증 계획과 다름: review-start 를 다시 기록할 것"
            )
        review.update(
            snapshot=start["snapshot"],
            copies=start["copies"],
            reviewStart=start_path,
            reviewStartHash=file_hash(start_path),
        )
        changed = changed_files(start["snapshot"], current)
        if changed:
            review["inputChangedDuringReview"] = changed
            review["diagnostics"].append(
                f"리뷰 중 입력 변경 {len(changed)}개({', '.join(changed[:5])}): 리뷰는 시작 시점 기준으로 기록함; "
                "변경분은 다음 review-scope 범위에 들어가며 재리뷰 전에는 complete 할 수 없음"
            )
    else:
        review["copies"] = copy_snapshot_files(project, current, copy_store(folder, unit))
    if isinstance(findings_input, dict):
        source = directory / f"{unit}-findings-{uuid.uuid4().hex}.json"
        write_json(source, settle_low_findings(findings_input, history))
        review.update(findingsSource=str(source.resolve()), findingsSourceHash=file_hash(source))
    path = directory / f"{name}.json"
    write_json(path, review)
    write_json(directory / f"{unit}.review.latest.json", {"review": str(path)})
    return str(path)


def copy_store(folder, unit):
    return Path(folder) / "verification" / f"{unit}.copies"


def store_blob(directory, name, data):
    destination = directory / name
    if destination.is_file() and file_hash(destination) == name:
        return
    directory.mkdir(parents=True, exist_ok=True)
    temporary = directory / f"{uuid.uuid4().hex}.tmp"
    try:
        temporary.write_bytes(data)
        os.replace(temporary, destination)
    finally:
        temporary.unlink(missing_ok=True)


def copy_snapshot_files(project, files, directory, budget=COPY_BUDGET):
    directory = Path(directory).resolve()
    root = Path(project).resolve()
    copied, skipped = [], {}
    used = 0
    for key, expected in files.items():
        if expected == "missing":
            continue
        try:
            source = rooted_path(root, key)
            if source.stat().st_size > COPY_LIMIT:
                skipped[key] = "large"
                continue
            data = source.read_bytes()
        except OSError:
            skipped[key] = "unreadable"
            continue
        if hashlib.sha256(data).hexdigest() != expected:
            skipped[key] = "changed"
        elif text_of(data) is None:
            skipped[key] = "binary"
        elif used + len(data) > budget:
            skipped[key] = "budget"
        else:
            try:
                store_blob(directory, expected, data)
            except OSError:
                skipped[key] = "unwritable"
                continue
            used += len(data)
            copied.append(key)
    return {"dir": str(directory), "files": copied, "skipped": skipped}


def record_review_start(project, folder, unit, plan):
    files = snapshot(project, plan["inputs"])
    history = review_history(folder, unit)
    directory = Path(folder) / "verification"
    directory.mkdir(exist_ok=True)
    name = f"{unit}-reviewstart-{uuid.uuid4().hex}"
    start = {
        "schema": 1,
        "unit": unit,
        "recordedAt": datetime.now(timezone.utc).isoformat(),
        "inputs": plan["inputs"],
        "snapshot": files,
        "copies": copy_snapshot_files(project, files, copy_store(folder, unit)),
        "previousReview": history[0][0] if history else "",
    }
    path = directory / f"{name}.json"
    write_json(path, start)
    write_json(directory / f"{unit}.review-start.latest.json", {"reviewStart": str(path)})
    return str(path)


def pending_review_start(folder, unit, history):
    latest = Path(folder) / "verification" / f"{unit}.review-start.latest.json"
    if not latest.exists():
        return "", {}
    path = Path(read_json(latest).get("reviewStart", ""))
    start = read_json(path)
    if start.get("schema") != 1 or start.get("unit") != unit:
        raise VerificationError("다른 단위의 리뷰 시작 기록임")
    if start.get("previousReview", "") != (history[0][0] if history else ""):
        return "", {}
    return str(path.resolve()), start


def validate_review(folder, unit, receipt_path, review_path, current=None):
    latest = read_json(Path(folder) / "verification" / f"{unit}.review.latest.json")
    if Path(latest.get("review", "")).resolve() != Path(review_path).resolve():
        raise VerificationError("마지막 리뷰 기록이 아님: 이후 리뷰 결과를 먼저 확인할 것")
    review = read_json(review_path)
    if (
        review.get("schema") != 1
        or review.get("unit") != unit
        or review.get("status") not in PASSING_REVIEW_STATUSES
    ):
        raise VerificationError("같은 마일스톤의 clean 또는 closed-low 독립 리뷰가 필요함")
    if receipt_path:
        if (review.get("receipt") != str(Path(receipt_path).resolve())
                or review.get("receiptHash") != file_hash(receipt_path)):
            raise VerificationError("리뷰 이후 검증 기록이 바뀜")
        current = read_json(receipt_path).get("snapshot", {})
    elif review.get("receipt"):
        raise VerificationError("리뷰 이후 검증 기록이 바뀜")
    changed = changed_files(review.get("snapshot", {}), current or {})
    if changed:
        raise VerificationError(
            f"리뷰 이후 바뀐 파일이 있음({len(changed)}개): {', '.join(changed[:10])}; 변경분을 재리뷰할 것"
        )
    if review["status"] == "closed-low" and "findings" not in review:
        raise VerificationError("closed-low 리뷰에 구조화된 지적 기록이 필요함")
    evidence = Path(review.get("evidence", ""))
    if not evidence.is_file() or file_hash(evidence) != review.get("evidenceHash"):
        raise VerificationError("리뷰 근거가 없거나 바뀜")
    if "findings" in review:
        source = Path(review.get("findingsSource", ""))
        if not source.is_file() or file_hash(source) != review.get("findingsSourceHash"):
            raise VerificationError("리뷰 지적 원본이 없거나 바뀜")
        if review["findings"] or review.get("findingsCount") != 0:
            raise VerificationError(f"{review['status']} 리뷰에 미해소 지적이 있음")
    history = review_history(folder, unit)
    if (
        review["status"] == "closed-low"
        and len(history) > 1
        and history[1][1].get("inputChangedDuringReview")
    ):
        raise VerificationError(
            "직전 리뷰 중 입력이 바뀌어 closed-low 로 닫을 수 없음: 변경분을 독립 재리뷰할 것"
        )


def completion_gate(project, folder, row, receipt_path, review_path, settings):
    value = unit_scope.document_snapshot(project, folder, row["files"])
    if value:
        current, grade, receipt_path = value["snapshot"], "doc-only", ""
    elif not receipt_path:
        raise VerificationError("complete requires --receipt for a code unit")
    else:
        receipt = read_json(receipt_path)
        validate_receipt(project, folder, row["id"], receipt, settings=settings)
        validate_latest(folder, row["id"], receipt_path)
        if receipt.get("plan", {}).get("unitBrief") != {name: row[name] for name in EDITABLE_FIELDS}:
            raise VerificationError("검증 이후 브리프·완료 조건이 바뀜")
        contract = unit_contracts.binding(folder, row)
        if contract and receipt.get("plan", {}).get("unitContract") != contract:
            raise VerificationError("검증 이후 unit contract version 이 바뀜; reverification needed")
        if receipt.get("grade") not in (settings or {}).get("grades", []):
            raise VerificationError("검증 등급이 현재 어댑터와 다름")
        current, grade = receipt["snapshot"], receipt["grade"]
    validate_review(folder, row["id"], receipt_path, review_path, current=current if value else None)
    return grade, current, receipt_path
