"""Mission gates that read question records, spec.md, units, and the ledger."""

import os

from chef.mission.contracts import (
    APPROVED,
    CONFIRM_FILE,
    CONFIRM_KEY,
    HEADER_FIELD,
    INSERTABLE_KEYS,
    LEDGER_FILE,
    LEDGER_HEADER,
    SKIPPED,
    UNIT_HEADER,
    UNITS_FILE,
    StateError,
)
from chef.mission.documents import require_question_integrity, unanswered_questions
from chef.mission.storage import (
    header_end,
    header_fields,
    header_index,
    poc_relative_path,
    read_table,
    read_text,
    require_text,
    stage_and_confirms,
    write_text,
)
from chef.mission import spec as mission_spec
from chef.questions import records as question_records


def confirm_name(key):
    return f"confirm-{key}.md"


def confirm_key(name):
    match = CONFIRM_FILE.fullmatch(name)
    return (match.group(1) + match.group(2)) if match else ""


def confirm_records(folder):
    found = []
    try:
        names = question_records.document_names(folder)
    except question_records.QuestionRecordError:
        return found
    for name in names:
        if CONFIRM_FILE.fullmatch(name):
            found.append(question_records.read_document(folder, name))
    return found


def record_approved(record):
    return record["approval"]["status"] == "complete" and not any(
        item["status"] == "pending" for item in record["items"]
    )


def pending_confirms(folder):
    return [name for name in unanswered_questions(folder, {}) if name.startswith("confirm-")]


def live_header(folder, fields):
    fields = dict(fields)
    for record in confirm_records(folder):
        key = confirm_key(f"{record['id']}.md")
        if not key:
            continue
        label = f"확인 {key}"
        if record_approved(record):
            fields[label] = APPROVED
        elif record["approval"]["status"] == "pending" or any(
            item["status"] == "pending" for item in record["items"]
        ):
            fields.setdefault(label, "대기")
            if fields.get(label, "").startswith(APPROVED):
                fields[label] = "대기"
    return fields


def write_header(path, changes):
    lines = read_text(path).split("\n")
    for key, value in changes:
        index = header_index(lines, key)
        if index >= 0:
            lines[index] = f"{key}: {value}"
            continue
        if not (key.startswith("확인 ") or key in INSERTABLE_KEYS):
            raise StateError(f"mission.md 헤더에 '{key}:' 줄이 없음: {path}")
        confirm_lines = [
            i
            for i in range(header_end(lines))
            if HEADER_FIELD.match(lines[i]) and lines[i].startswith("확인 ")
        ]
        anchor = max(confirm_lines + [header_index(lines, "현재 단계")])
        if anchor < 0:
            raise StateError(f"mission.md 헤더에 '확인 ' 줄도 '현재 단계:' 줄도 없음: {path}")
        lines.insert(anchor + 1, f"{key}: {value}")
    write_text(path, "\n".join(lines))
    return header_fields(lines)


def sync_confirm_headers(folder):
    path = os.path.join(folder, "mission.md")
    if not os.path.isfile(path):
        return
    changes = []
    fields = header_fields(read_text(path).split("\n"))
    for record in confirm_records(folder):
        key = confirm_key(f"{record['id']}.md")
        if not key:
            continue
        label = f"확인 {key}"
        if record_approved(record):
            value = APPROVED
        elif record["approval"]["status"] == "pending" or any(
            item["status"] == "pending" for item in record["items"]
        ):
            value = "대기"
        else:
            continue
        if fields.get(label) != value:
            changes.append((label, value))
    if changes:
        write_header(path, changes)


def require_spec(folder, force=False):
    if force or mission_spec.load(folder):
        return
    raise StateError("비어 있지 않은 spec.md 가 필요함")


def approved_confirms(folder):
    return [record for record in confirm_records(folder) if record_approved(record)]


def require_confirm_match(folder, key, value):
    name = confirm_name(key)
    path = question_records.source_path(folder, name)
    if not path.is_file():
        if value.startswith(APPROVED):
            raise StateError(f"{name} 승인 기록이 없음")
        return
    record = question_records.read_document(folder, name)
    approved = record_approved(record)
    if value.startswith(APPROVED) and not approved:
        raise StateError(f"{name} 가 승인되지 않음")
    if value.startswith(SKIPPED):
        return
    if approved and not value.startswith(APPROVED):
        raise StateError(f"{name} 승인과 --confirm 값이 다름")


def require_stage(folder, force=False):
    pending = pending_confirms(folder)
    if pending:
        raise StateError("미답 확인 문서: " + ", ".join(pending))
    if approved_confirms(folder):
        require_spec(folder, force)


def require_implementation(folder, row, force=False):
    if row["status"] != "doing":
        raise StateError("구현 파견은 doing 단위만 허용")
    pending = pending_confirms(folder)
    if pending:
        raise StateError("미답 확인 문서: " + ", ".join(pending))
    if approved_confirms(folder) or not force:
        require_spec(folder, force)


def completion_issues(folder):
    issues = []
    fields = live_header(folder, header_fields(read_text(os.path.join(folder, "mission.md")).split("\n")))
    if not str(fields.get("확인 C", "")).startswith(APPROVED):
        issues.append("확인 C")
    units = read_table(os.path.join(folder, UNITS_FILE), UNIT_HEADER)
    unfinished = [row["id"] for row in units if row["status"] != "done"]
    if unfinished:
        issues.append("미완료 단위 " + ", ".join(unfinished))
    ledger = read_table(os.path.join(folder, LEDGER_FILE), LEDGER_HEADER)
    if units and not ledger:
        issues.append("빈 원장")
    return issues


def require_complete_close(folder, force=False):
    if force:
        return
    issues = completion_issues(folder)
    if issues:
        raise StateError("닫힘 조건 미충족: " + ", ".join(issues))


def close_denial(state_dir, mission_id):
    folder = os.path.join(state_dir, mission_id)
    mission_md = os.path.join(folder, "mission.md")
    if not os.path.isfile(mission_md):
        return ""
    fields = header_fields(read_text(mission_md).split("\n"))
    state = fields.get("상태", "")
    if state == "중단":
        return ""
    if state != "닫힘":
        return "mission.md 상태가 닫힘 또는 중단이 아님"
    try:
        require_complete_close(folder)
    except StateError as error:
        return str(error)
    return ""


def apply_mission_set(ctx, args):
    from chef.mission.storage import require_folder

    require_folder(ctx)
    force = bool(getattr(args, "force", False))
    if args.stage is not None or args.confirm or args.state in ("진행", "닫힘"):
        require_question_integrity(ctx.folder)
    path = ctx.path("mission.md")
    changes = []
    if args.stage is not None:
        stage = require_text("--stage", args.stage)
        known = [s.get("id") for s in ctx.adapter.get("stages") or [] if isinstance(s, dict) and s.get("id")]
        if known and stage not in known:
            raise StateError(f"--stage 허용 값: {', '.join(known)} (어댑터 stages)")
        require_stage(ctx.folder, force)
        changes.append(("현재 단계", stage))
    for item in args.confirm:
        key, separator, value = item.partition("=")
        if not separator or not CONFIRM_KEY.fullmatch(key.strip()):
            raise StateError(f"--confirm 형식은 K=V (K 는 A·B·C·A1 처럼): {item}")
        key, value = key.strip(), require_text(f"--confirm {key.strip()} 값", value)
        require_confirm_match(ctx.folder, key, value)
        changes.append((f"확인 {key}", value))
    if args.state:
        if args.state == "닫힘":
            fields = header_fields(read_text(path).split("\n"))
            if fields.get("상태") != "중단":
                require_complete_close(ctx.folder, force)
        changes.append(("상태", args.state))
    if args.poc is not None:
        changes.append(("PoC", poc_relative_path(ctx.project, args.poc)))
    if not changes:
        raise StateError("바꿀 값 없음: --stage, --confirm K=V, --state, --poc 중 하나 이상")
    fields = write_header(path, changes)
    return [f"상태 {fields.get('상태', '?')} | {stage_and_confirms(fields)}"]


def context_records(folder):
    lines = []
    for record in confirm_records(folder):
        approval = "승인" if record_approved(record) else record["approval"]["status"]
        pending = sum(item["status"] == "pending" for item in record["items"])
        lines.append(f"{record['id']}.md 승인 {approval} · 미답 {pending}")
        if record.get("answers") and mission_spec.needs_update(folder):
            lines.append("명세 갱신 필요")
            break
    units = read_table(os.path.join(folder, UNITS_FILE), UNIT_HEADER)
    counts = {}
    for row in units:
        counts[row["status"]] = counts.get(row["status"], 0) + 1
    if counts:
        lines.append("단위 " + ", ".join(f"{name} {count}" for name, count in counts.items()))
    return lines
