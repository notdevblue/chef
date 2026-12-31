"""Read file paths from a unit brief without treating prose as write scope."""

import json
import os
import re
from pathlib import Path, PureWindowsPath

from chef.infrastructure.paths import inside_real_root

CONTROL_DIRS = frozenset(("questions", "workers", "contracts", "briefs", "verification"))
CONTROL_DETAILS = frozenset(("history", "dispatch"))


def mission_control_file(folder, path):
    """True when a mission-relative path is Chef-owned state, control, or metadata."""
    try:
        relative = Path(os.path.relpath(os.path.realpath(path), os.path.realpath(folder)))
    except ValueError:
        return True
    parts = tuple(part.casefold() for part in relative.parts)
    if not parts or parts[0] == "..":
        return True
    name = parts[-1]
    return (len(parts) == 1 or parts[0] in CONTROL_DIRS
            or (parts[0] == "details" and len(parts) > 1 and parts[1] in CONTROL_DETAILS)
            or name.startswith("allow-once") or name.endswith((".lock", ".gate"))
            or (name.endswith(".json") and (parts[0] == "ref" or name.startswith("dispatch-inspection-")))
            or (name.startswith(("confirm-", "ask-")) and (name.endswith(".md") or (name.endswith(".json") and parts[0] != "drafts"))))



def _entry(root, entry):
    if not isinstance(entry, str) or not entry or entry != entry.strip():
        return None
    value = entry.replace("\\", "/")
    if (PureWindowsPath(value).anchor or any(char in value for char in '*?[]:"<>|')
            or any(ord(char) < 32 for char in value)
            or any(part in ("", ".", "..") for part in value.split("/"))):
        return None
    target = root / value
    if not inside_real_root(root, target) or target.resolve() != target:
        return None
    return value, target


def mission_only(cell, project, folder):
    entries, root, mission = files(project, cell), Path(project).resolve(), Path(folder).resolve()
    if not entries:
        return False
    for item in entries:
        target = (root / item).resolve()
        if not target.is_file() or not inside_real_root(mission, target):
            return False
        relative = target.relative_to(mission)
        document = ((relative.parts[0] in ("details", "drafts") and target.suffix.lower() in {".md", ".json"})
                    or (len(relative.parts) == 1 and re.fullmatch(
                        r"(?:confirm|ask)-.+\.(?:json|md)|(?:mission|spec|report)\.md", relative.name)))
        if not document:
            return False
    return True


def document_snapshot(project, folder, cell):
    from chef.questions.check import check
    from chef.verification.contracts import VerificationError
    from chef.verification.plan import snapshot

    inputs, document = files(project, cell), mission_only(cell, project, folder)
    for item in inputs if document else ():
        try:
            issues = check(Path(project) / item).get("issues") or []
        except (OSError, ValueError, TypeError) as error:
            raise VerificationError(f"document machine check failed: {error}") from error
        if issues:
            raise VerificationError("document machine check failed: " + "; ".join(issues[:3]))
    return {"plan": {"inputs": inputs}, "snapshot": snapshot(project, inputs)} if inputs else None


def completion_gate(project, folder, row, receipt_path, review_path, settings):
    from chef.mission.contracts import EDITABLE_FIELDS
    from chef.mission import unit_contracts
    from chef.verification.contracts import VerificationError, read_json
    from chef.verification.receipts import validate_latest, validate_receipt
    value = document_snapshot(project, folder, row["files"]) if mission_only(row["files"], project, folder) else None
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
    validate_review(folder, row["id"], receipt_path, review_path, current=current if value else None, project=project)
    return grade, current, receipt_path


def validate_review(folder, unit, receipt_path, review_path, current=None, project=""):
    from chef.verification.contracts import PASSING_REVIEW_STATUSES, VerificationError, file_hash, read_json
    from chef.verification.reviews import review_history
    from chef.verification.scope import changed_files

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
        current = read_json(receipt_path).get("snapshot", {})
        if review.get("receipt") and (review.get("receipt") != str(Path(receipt_path).resolve())
                or review.get("receiptHash") != file_hash(receipt_path)):
            raise VerificationError("리뷰 이후 검증 기록이 바뀜")
    elif review.get("receipt"):
        raise VerificationError("리뷰 이후 검증 기록이 바뀜")
    changed = changed_files(review.get("snapshot", {}), current or {})
    if changed and not receipt_path and project:
        from chef.questions.check import answer_only_change
        from chef.verification.scope import read_copy
        copies, kept = review.get("copies") or {}, []
        for name in changed:
            try:
                old = read_copy(copies, (review.get("snapshot") or {}).get(name))
                fresh = (Path(project) / name).read_bytes()
            except (OSError, VerificationError, KeyError, TypeError):
                kept.append(name)
                continue
            if not (name.endswith((".md", ".json")) and answer_only_change(folder, name, old, fresh)):
                kept.append(name)
        changed = kept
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


def files(project, cell):
    scope = declared_scope(project, cell)
    if not scope or any(item["kind"] != "file" for item in scope):
        return []
    return [item["path"] for item in scope]


def dispatch_files(project, cell):
    from chef.mission.contracts import NONE_CELL
    if cell in ("", NONE_CELL):
        return []
    names = files(project, cell)
    if not names:
        raise ValueError("unit files must be declared relative files, including files that do not exist yet")
    return names


def _legacy_entries(cell):
    if cell != cell.strip() or any(ord(char) < 32 for char in cell):
        return []
    entries = [entry.strip(" ") for entry in cell.split(",")]
    return entries if all(entries) else []


def declared_scope(project, cell):
    """Read exact unit files or literal legacy file and directory declarations.

    ``files`` returns the same file paths. Directories stay on this reader so
    dispatch can reject them. Clearly named creation targets are files even
    before they exist. Ambiguous new names require a structured file list.
    """
    if not isinstance(cell, str):
        return []
    if cell.startswith("["):
        try:
            entries = json.loads(cell)
        except ValueError:
            return []
        if not isinstance(entries, list):
            return []
        root, result = Path(project).resolve(), []
        for entry in entries:
            checked = _entry(root, entry)
            if checked is None or checked[1].is_dir():
                return []
            scope = {"path": checked[0], "kind": "file"}
            if scope not in result:
                result.append(scope)
        return result
    root = Path(project).resolve()
    result = []
    exact = _entry(root, cell)
    entries = [cell] if exact is not None and exact[1].is_file() else _legacy_entries(cell)
    for entry in entries:
        explicit = entry.endswith(("/", "\\"))
        checked = _entry(root, entry[:-1] if explicit else entry)
        if checked is None:
            return []
        value, target = checked
        if not explicit and target.is_file():
            kind = "file"
        elif not target.is_file() and (explicit or target.is_dir()):
            kind = "directory"
        # Preserve a clearly named legacy creation target as one exact file,
        # never a prefix. Bare words or prose require a structured file list.
        elif (not explicit and not target.exists() and not any(char.isspace() for char in value)
                and ("/" in value or Path(value).suffix)):
            kind = "file"
        else:
            return []
        scope = {"path": value, "kind": kind}
        if scope not in result:
            result.append(scope)
    return result
