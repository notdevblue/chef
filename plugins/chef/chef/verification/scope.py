"""Review-scope baseline, diff, and the lines the mission command prints.

A previous review is a baseline only while its plan, runner, and evidence still
match. The first mismatch drops that baseline. Content changes are files that
remain in both snapshots with a different hash. Files that entered or left
because the plan inputs changed are a separate set. Diff-write failure stays on
the result so the command can still print the file lists.
"""

import difflib
import hashlib
import io
import re
import uuid
from pathlib import Path

from chef.verification.contracts import COPY_LIMIT, VerificationError, digest, file_hash, read_json
from chef.verification.inputs import rooted_path, snapshot
from chef.verification.plan import runtime_key

PLAN_CHANGED = "계획·브리프 변경"
RUNNER_CHANGED = "실행 환경 변경"
EVIDENCE_CHANGED = "리뷰 근거 파일 변경"


def changed_files(before, after):
    return [name for name in sorted(set(before) | set(after)) if before.get(name) != after.get(name)]


def text_of(data):
    if len(data) > COPY_LIMIT or b"\0" in data:
        return None
    try:
        return data.decode("utf-8")
    except UnicodeDecodeError:
        return None


def review_exclusion(project, plan, settings, review):
    if review.get("planHash") != digest(plan):
        return PLAN_CHANGED
    if review.get("runner") != runtime_key(project, plan, settings):
        return RUNNER_CHANGED
    evidence = Path(review.get("evidence", ""))
    if not evidence.is_file() or file_hash(evidence) != review.get("evidenceHash"):
        return EVIDENCE_CHANGED
    return ""


def prior_review(project, folder, unit, plan, settings=None):
    latest = Path(folder) / "verification" / f"{unit}.review.latest.json"
    if not latest.exists():
        return {}, ""
    review = read_json(read_json(latest)["review"])
    return review, review_exclusion(project, plan, settings, review)


def read_copy(copies, expected):
    if not re.fullmatch(r"[0-9a-f]{64}", str(expected)):
        raise VerificationError("리뷰 시점 사본 해시가 올바르지 않음")
    path = Path(copies["dir"]) / expected
    try:
        return read_snapshot_bytes(path, expected)
    except (OSError, VerificationError) as error:
        raise VerificationError("리뷰 시점 사본이 없거나 바뀜") from error


def read_snapshot_bytes(path, expected):
    data = path.read_bytes()
    if hashlib.sha256(data).hexdigest() != expected:
        raise VerificationError("검증 입력 해시가 바뀜")
    return data


def scope_side(read):
    try:
        text = text_of(read())
    except (VerificationError, OSError) as error:
        return None, str(error)
    if text is None:
        return None, "바이너리·대용량"
    return text, ""


def scope_diff_lines(project, prior, current, copies, changed):
    root = Path(project).resolve()
    lines = []
    for key in changed:
        old_name, new_name = f"a/{key}", f"b/{key}"
        old, old_reason, new, new_reason = "", "", "", ""
        if prior.get(key, "missing") == "missing":
            old_name = "/dev/null"
        elif key in copies.get("files", []):
            old, old_reason = scope_side(lambda: read_copy(copies, prior[key]))
        else:
            old, old_reason = None, "리뷰 시점 사본 없음"
        if current.get(key, "missing") == "missing":
            new_name = "/dev/null"
        else:
            new, new_reason = scope_side(lambda: read_snapshot_bytes(rooted_path(root, key), current[key]))
        if old is None or new is None:
            lines.append(f"# 비교 불가({old_reason or new_reason}): {key}\n")
            continue
        for line in difflib.unified_diff(
            io.StringIO(old, newline="").readlines(),
            io.StringIO(new, newline="").readlines(),
            fromfile=old_name,
            tofile=new_name,
        ):
            if line.endswith("\n"):
                lines.append(line)
            else:
                lines.append(line + "\n\\ No newline at end of file\n")
    return lines


def write_scope_diff(project, folder, unit, prior, current, copies, changed):
    path = Path(folder) / "verification" / f"{unit}-reviewdiff-{uuid.uuid4().hex}.diff"
    path.write_bytes("".join(scope_diff_lines(project, prior, current, copies, changed)).encode("utf-8"))
    return str(path)


def followup_diff(project, folder, unit, current, history):
    prior = history[0][1] if history else {}
    changed = changed_files(prior.get("snapshot", {}), current)
    copies = prior.get("copies") if isinstance(prior.get("copies"), dict) else {}
    if not changed:
        return {"path": "", "sha256": "", "changed": []}
    path = write_scope_diff(project, folder, unit, prior.get("snapshot", {}), current, copies, changed)
    return {"path": path, "sha256": file_hash(path), "changed": changed}


def review_scope_diff(project, folder, unit, plan, settings=None, write=True):
    current = snapshot(project, plan["inputs"])
    review, excluded = prior_review(project, folder, unit, plan, settings)
    scope = {
        "changed": [],
        "diff": "",
        "failure": "",
        "excluded": excluded,
        "contentChanged": [],
        "scopeAdded": [],
        "scopeRemoved": [],
    }
    if excluded:
        reviewed = review.get("snapshot", {})
        scope["contentChanged"] = [
            name for name in sorted(set(reviewed) & set(current)) if reviewed[name] != current[name]
        ]
        scope["scopeAdded"] = sorted(set(current) - set(reviewed))
        scope["scopeRemoved"] = sorted(set(reviewed) - set(current))
        review = {}
    prior = review.get("snapshot", {})
    scope["changed"] = changed_files(prior, current)
    copies = review.get("copies")
    if not write or not scope["changed"] or not isinstance(copies, dict):
        return scope
    try:
        scope["diff"] = write_scope_diff(project, folder, unit, prior, current, copies, scope["changed"])
    except OSError as error:
        scope["failure"] = str(error)
    return scope


def format_review_scope(unit, scope):
    lines = [f"리뷰 변경 범위 {unit}: {len(scope['changed'])}개"]
    if scope["excluded"]:
        lines.append(f"직전 리뷰를 비교 기준에서 제외함({scope['excluded']}): 범위는 모든 입력임")
        lines.append(f"직전 리뷰 이후 내용 변경 {len(scope['contentChanged'])}개")
        lines.extend(f"  {path}" for path in scope["contentChanged"])
        for key, title in (("scopeAdded", "리뷰 범위에 새로 든 파일"), ("scopeRemoved", "리뷰 범위에서 빠진 파일")):
            if scope[key]:
                lines.append(f"{title} {len(scope[key])}개")
                lines.extend(f"  {path}" for path in scope[key])
    lines.extend(scope["changed"])
    if scope["failure"]:
        lines.append(f"diff 쓰기 실패: {scope['failure']}")
    if scope["diff"]:
        lines.append(f"리뷰 변경 diff: {scope['diff']}")
    return lines
