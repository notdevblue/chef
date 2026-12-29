"""mission / documents."""

import hashlib
import os
import re

from chef.guards import adapters
from chef.guards.logging import now_iso
from chef.guards.questions import adapter_contexts
from chef.infrastructure import paths as infrastructure_paths
from chef.locations import PLUGIN_ROOT
from chef.runtimes.hooks import participates_in_mission, read_active
from chef.mission.contracts import (
    APPROVED,
    CONFIRM_FILE,
    CONFIRM_KEY,
    adapter_stages,
    LEDGER_FILE,
    LEDGER_HEADER,
    NONE_CELL,
    QUESTION_FILE,
    SHARED_DOCUMENTS_FILE,
    SHARED_DOCUMENTS_HEADER,
    SKIPPED,
    SYSTEM_DOCUMENTS,
    UNIT_HEADER,
    UNITS_FILE,
    StateError,
)
from chef.mission.storage import (
    header_fields, held_summary, read_table, read_text, require_folder,
    require_text, stage_and_confirms, write_mission_header, write_table,
)
from chef.mission import spec as mission_spec
from chef.questions import records as question_records
from chef.questions.summary import (
    QuestionSummary,
)


def canonical_document_path(folder, name, root=None):
    raw = str(name).replace("\\", "/")
    parts = raw.split("/")
    if not raw or raw.startswith("/") or os.path.isabs(str(name)) or re.match(r"^[A-Za-z]:", raw):
        raise StateError(f"문서 경로는 미션 폴더 안의 상대 경로여야 함: {name}")
    if any(part in ("", ".", "..") or ":" in part or any(ord(char) < 32 for char in part) for part in parts):
        raise StateError(f"문서 경로 형식 오류: {name}")
    if any(part.startswith(".") for part in parts):
        raise StateError(f"숨김 경로는 공유할 수 없음: {name}")
    canonical = "/".join(parts)
    if canonical in SYSTEM_DOCUMENTS:
        raise StateError(f"시스템 파일은 공유할 수 없음: {name}")
    root = root or infrastructure_paths.request_realpath(folder)
    target = infrastructure_paths.request_realpath(os.path.join(folder, *parts))
    if not infrastructure_paths.inside_root(root, target):
        raise StateError(f"문서 경로가 미션 폴더 밖이거나 폴더 자체임: {name}")
    resolved = os.path.relpath(target, root).replace(os.sep, "/")
    resolved_parts = resolved.split("/")
    if any(part.startswith(".") for part in resolved_parts):
        raise StateError(f"숨김 경로는 공유할 수 없음: {name}")
    if resolved in SYSTEM_DOCUMENTS:
        raise StateError(f"시스템 파일은 공유할 수 없음: {name}")
    return canonical, target


def shared_document_rows(folder):
    path = os.path.join(folder, SHARED_DOCUMENTS_FILE)
    if not os.path.lexists(path):
        return []
    if not infrastructure_paths.inside_root(
        infrastructure_paths.request_realpath(folder), infrastructure_paths.request_realpath(path)
    ) or not os.path.isfile(path):
        raise StateError(f"{SHARED_DOCUMENTS_FILE} 경로가 잘못됨: {path}")
    try:
        text = read_text(path)
    except UnicodeError as error:
        raise StateError(f"{SHARED_DOCUMENTS_FILE} 인코딩 오류: {error}")
    if not text.splitlines():
        raise StateError(f"{SHARED_DOCUMENTS_FILE} 비어 있음: {path}")
    try:
        rows = read_table(path, SHARED_DOCUMENTS_HEADER)
    except UnicodeError as error:
        raise StateError(f"{SHARED_DOCUMENTS_FILE} 인코딩 오류: {error}")
    seen = set()
    for row in rows:
        canonical, _ = canonical_document_path(folder, row["path"])
        if (
            canonical != row["path"]
            or canonical in seen
            or not re.fullmatch(r"[0-9a-f]{64}", row["sha256"])
            or not row["at"].strip()
        ):
            raise StateError(f"{SHARED_DOCUMENTS_FILE} 유효하지 않은 행: {row['path']}")
        seen.add(canonical)
    return rows


def shared_documents(folder):
    rows = shared_document_rows(folder)
    shared = set()
    for row in rows:
        _, target = canonical_document_path(folder, row["path"])
        try:
            with open(target, "rb") as stream:
                digest = hashlib.sha256(stream.read()).hexdigest()
        except OSError:
            continue
        if digest == row["sha256"]:
            shared.add(row["path"])
    return shared


def auto_question_document(folder, name, root=None, nested=False):
    try:
        canonical, target = canonical_document_path(folder, name, root)
        root = root or infrastructure_paths.request_realpath(folder)
        resolved = os.path.relpath(target, root).replace(os.sep, "/")
        if os.path.normcase(canonical) != os.path.normcase(resolved) or not os.path.isfile(target):
            return False
        parts = canonical.split("/")
        if len(parts) == 1 and QUESTION_FILE.fullmatch(canonical):
            return True
        if nested:
            return bool(QUESTION_FILE.fullmatch(parts[-1])) and (
                len(parts) == 2 and parts[0] == "details" or len(parts) == 3 and parts[:2] == ["details", "history"]
            )
        if len(parts) == 2 and parts[0] == "details" and QUESTION_FILE.fullmatch(parts[1]):
            return auto_question_document(folder, parts[1], root)
        if len(parts) == 3 and parts[:2] == ["details", "history"] and QUESTION_FILE.fullmatch(parts[2]):
            return auto_question_document(folder, parts[2], root)
        return False
    except (OSError, ValueError, StateError):
        return False


def auto_question_documents(folder):
    names, root = set(), infrastructure_paths.request_realpath(folder)
    for name in os.listdir(folder):
        if QUESTION_FILE.fullmatch(name) and auto_question_document(folder, name, root):
            names.add(name)
            for nested in (f"details/{name}", f"details/history/{name}"):
                if auto_question_document(folder, nested, root, True):
                    names.add(nested)
    return names


def share_documents(folder, names, expected_hashes=(), *, check_content=None):
    require_question_integrity(folder)
    requested = list(dict.fromkeys(canonical_document_path(folder, name)[0] for name in names))
    contents = {}
    for name in requested:
        _, target = canonical_document_path(folder, name)
        try:
            with open(target, "rb") as stream:
                content = stream.read()
        except OSError as error:
            raise StateError(f"공유할 파일을 읽을 수 없음: {name} ({error})")
        if not os.path.isfile(target):
            raise StateError(f"공유할 파일이 아님: {name}")
        contents[name] = hashlib.sha256(content).hexdigest()
        if QUESTION_FILE.fullmatch(name):
            try:
                text = content.decode("utf-8-sig")
            except UnicodeError as error:
                raise StateError(f"질문 문서 인코딩 오류: {name} ({error})") from error
            _, issue = question_records.inspect_document(folder, name, text)
            if issue:
                raise StateError(f"{name} 기록 확인 필요: {issue}")
        if check_content is not None or b"<!-- chef:document " in content or b"<!-- chef:schema-table " in content:
            if check_content is None:
                raise StateError(f"{name}: a managed document must be shared with the bundled Chef CLI")
            check_content(name, target, content)
    try:
        expected = dict(expected_hashes)
    except (TypeError, ValueError) as error:
        raise StateError(f"기대 해시 형식 오류: {error}")
    for name, digest in expected.items():
        if name not in contents or digest != contents[name]:
            raise StateError(f"문서가 바뀌었습니다: {name}")
    path = os.path.join(folder, SHARED_DOCUMENTS_FILE)
    rows = shared_document_rows(folder)
    if check_content is not None:
        for name, checked_digest in contents.items():
            _, target = canonical_document_path(folder, name)
            with open(target, "rb") as stream:
                if hashlib.file_digest(stream, "sha256").hexdigest() != checked_digest:
                    raise StateError(f"문서가 검사 중 바뀌었습니다: {name}")
    by_name = {row["path"]: row for row in rows}
    for name in requested:
        by_name[name] = {"path": name, "sha256": contents[name], "at": now_iso()}
    ordered = [by_name[row["path"]] for row in rows]
    ordered.extend(by_name[name] for name in requested if name not in {row["path"] for row in rows})
    write_table(path, SHARED_DOCUMENTS_HEADER, ordered)
    return requested


def hide_documents(folder, names):
    requested = list(dict.fromkeys(canonical_document_path(folder, name)[0] for name in names))
    path = os.path.join(folder, SHARED_DOCUMENTS_FILE)
    rows = shared_document_rows(folder)
    hidden = {row["path"] for row in rows} & set(requested)
    if hidden:
        write_table(path, SHARED_DOCUMENTS_HEADER, [row for row in rows if row["path"] not in hidden])
    return [name for name in requested if name in hidden]


def question_inspections(folder):
    inspected = []
    try:
        names = set(question_records.document_names(folder))
    except question_records.QuestionRecordError as error:
        names = set()
        inspected.append(("questions", QuestionSummary("questions", "", [], False, False, False), str(error)))
    names.update(name for name in auto_question_documents(folder) if QUESTION_FILE.fullmatch(name))
    for name in sorted(names):
        try:
            _, target = canonical_document_path(folder, name)
            with open(target, "rb") as stream:
                text = stream.read().decode("utf-8-sig")
        except FileNotFoundError:
            text = ""
        except (OSError, UnicodeError, StateError) as error:
            inspected.append(
                (
                    name,
                    QuestionSummary(name, "", [], False, False, False),
                    f"{name} 읽기 실패: {error}; question render {name} 으로 복구할 것",
                )
            )
            continue
        summary, issue = question_records.inspect_document(folder, name, text)
        inspected.append((name, summary, issue))
    return inspected


def unanswered_questions(folder, fields):
    return [name for name, summary, issue in question_inspections(folder) if not issue and summary.pending]


def stop_issues(payload, runtime):
    script = str(PLUGIN_ROOT / "skills/mission/scripts/mission_state.py")
    try:
        contexts = adapter_contexts(payload, [], adapters)
    except Exception:
        return {}
    for located, adapter in contexts:
        try:
            state_dir = adapters.state_dir_of(located.project, adapter)
            active = read_active(state_dir)
        except Exception:
            return {}
        if not participates_in_mission(active, payload):
            continue
        folder = os.path.join(state_dir, active.id)
        try:
            root = infrastructure_paths.request_realpath(state_dir)
            resolved = infrastructure_paths.request_realpath(folder)
            if not infrastructure_paths.inside_root(root, resolved):
                raise ValueError(f"미션 폴더가 stateDir 밖을 가리킴: {folder}")
            issues = [f"{name}: {issue}" for name, _, issue in question_inspections(folder) if issue]
        except Exception as error:
            issues = [f"검사 실패 ({type(error).__name__}: {error})"]
        if not issues:
            continue
        command = f'python "{script}" --runtime {runtime} question check --project "{located.project}" --mission "{active.id}"'
        text = (
            f"질문 기록 확인 필요: {folder}. {command} 로 확인할 것. "
            "Markdown에만 남은 답·승인은 먼저 원문을 별도 보존하고 실제 답·대상 개정을 확인할 것. "
            "질문 정의·개정이 그대로이고 답 기록만 빠졌으면 question answer <문서.md> --input <reply.json> 으로 사용자 원문과 updates를 기록할 것. "
            "정본에 누락된 문항·설계까지 복구해야 하면 독립 검토한 JSON으로 question restore --input <reviewed.json> --source <saved-original.md> --expect-revision <revision> --expect-sha256 <sha256> 를 사용할 것. "
            "현재 JSON이 올바르고 생성본만 잘못됐으면 question render <문서.md>, 질문 개정은 question publish --input <draft.json> 를 사용할 것. JSON 누락·손상은 신뢰할 수 있는 원본·백업과 대조해 명시적으로 복구할 것. 답·승인을 추론하거나 ACTIVE를 인계하지 말 것."
        )
        return {"systemMessage": "\n".join([*issues, text])}
    return {}


def confirm_records(folder):
    return [question_records.read_document(folder, name) for name in question_records.document_names(folder) if CONFIRM_FILE.fullmatch(name)]


def confirm_approved(record):
    return record["approval"]["status"] == "complete" and not any(item["status"] == "pending" for item in record["items"])


def confirm_header_values(folder):
    values = {}
    for record in confirm_records(folder):
        match = CONFIRM_FILE.fullmatch(f"{record['id']}.md")
        label, pending = f"확인 {match.group(1)}{match.group(2)}", record["approval"]["status"] == "pending" or any(item["status"] == "pending" for item in record["items"])
        if confirm_approved(record):
            values[label] = APPROVED
        elif pending:
            values[label] = "대기"
    return values


def sync_confirm_headers(folder):
    path = os.path.join(folder, "mission.md")
    if not os.path.isfile(path):
        return
    fields = header_fields(read_text(path).split("\n"))
    changes = [(key, value) for key, value in confirm_header_values(folder).items() if fields.get(key) != value]
    if changes:
        write_mission_header(path, changes)


def spec_update_needed(folder):
    records = confirm_records(folder)
    return bool(records and mission_spec.needs_update(folder) and any(record.get("answers") for record in records))


def context_confirm_lines(folder):
    lines = [f"{record['id']}.md 승인 {'승인' if confirm_approved(record) else record['approval']['status']} · 미답 {sum(item['status'] == 'pending' for item in record['items'])} · 철회 {sum(item['status'] == 'withdrawn' for item in record['items'])}" for record in confirm_records(folder)]
    return lines + (held_summary(folder) if any(record["id"].startswith("confirm-C") for record in confirm_records(folder)) else [])


def require_confirm_match(folder, key, value):
    name = f"confirm-{key}.md"
    path = question_records.source_path(folder, name)
    if not path.is_file():
        if value.startswith(APPROVED):
            raise StateError(f"{name} 승인 기록이 없음")
        return
    approved = confirm_approved(question_records.read_document(folder, name))
    if value.startswith(APPROVED) and not approved:
        raise StateError(f"{name} 가 승인되지 않음")
    if approved and not value.startswith(APPROVED) and not value.startswith(SKIPPED):
        raise StateError(f"{name} 승인과 --confirm 값이 다름")


def require_mission_progress(folder, force=False):
    pending = [name for name in unanswered_questions(folder, {}) if CONFIRM_FILE.fullmatch(name)]
    if pending:
        details = []
        for name in pending:
            record = question_records.read_document(folder, name)
            items = ",".join(item["id"] for item in record["items"] if item["status"] == "pending") or "-"
            details.append(f"{name} items {items} approval {record['approval']['status']}")
        raise StateError("미답 확인 문서: " + "; ".join(details) + f"; question answer {pending[0]} --input reply.json")
    if not force and any(confirm_approved(record) for record in confirm_records(folder)) and mission_spec.needs_update(folder):
        raise StateError("확인된 답을 반영한 spec.md 가 필요함")


def require_complete_state(folder, force=False):
    if force:
        return
    fields = {**header_fields(read_text(os.path.join(folder, "mission.md")).split("\n")), **confirm_header_values(folder)}
    if fields.get("상태") == "중단":
        return
    units = read_table(os.path.join(folder, UNITS_FILE), UNIT_HEADER)
    ledger = read_table(os.path.join(folder, LEDGER_FILE), LEDGER_HEADER)
    latest = {row["unit"]: row for row in ledger}
    blocked = [row["id"] for row in units if row["status"] not in ("done", "held") or (
        row["status"] == "held" and str((latest.get(row["id"]) or {}).get("evidence") or "").strip() in ("", NONE_CELL))]
    issues = (["확인 C"] if not str(fields.get("확인 C", "")).startswith(APPROVED) else [])
    issues += ["미완료 단위 " + ", ".join(blocked)] if blocked else []
    issues += ["빈 원장"] if units and not ledger else []
    if issues:
        raise StateError("닫힘 조건 미충족: " + ", ".join(issues))


def apply_mission_set(ctx, args):
    require_folder(ctx)
    force = bool(getattr(args, "force", False))
    if args.stage is not None or args.confirm or args.state in ("진행", "닫힘"):
        require_question_integrity(ctx.folder)
    changes = []
    if args.stage is not None:
        stage = require_text("--stage", args.stage)
        known = [stage_row["id"] for stage_row in adapter_stages(ctx.adapter)]
        if stage not in known:
            raise StateError(f"--stage 허용 값: {', '.join(known)} (어댑터 stages)")
        require_mission_progress(ctx.folder, force)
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
            require_complete_state(ctx.folder, force)
        changes.append(("상태", args.state))
    if not changes:
        raise StateError("바꿀 값 없음: --stage, --confirm K=V, --state 중 하나 이상")
    fields = write_mission_header(ctx.path("mission.md"), changes)
    return [f"상태 {fields.get('상태', '?')} | {stage_and_confirms(fields)}"]


def require_question_integrity(folder):
    issues = [f"{name}: {issue}" for name, _, issue in question_inspections(folder) if issue]
    if issues:
        raise StateError(
            "질문 기록 확인 필요: "
            + "; ".join(issues)
            + "; question check 후 answer/restore/render/publish 로 복구할 것"
        )
