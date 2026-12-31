"""Structured question records, not surrounding prose, decide what is pending."""
import hashlib
import json
from types import SimpleNamespace

import pytest

from chef.cli import question_commands as question_cli
from chef.mission import state as mission_state
from chef.questions import check as question_check
from chef.questions import records as question_records
from chef.questions.blocks import QuestionRecordError

def publish(folder, name, title, items, approval="none", answer="", intro="", body=""):
    if name.startswith("confirm-") and not str(body).strip():
        body = "Current fictional contract."
    record = {
        "schema": 1, "id": name[:-3], "revision": 1, "title": title, "intro": intro, "body": body,
        "items": [{"id": str(number), "title": item_title, "body": "", "status": "pending", "answer": ""}
                  for number, (item_title, _status) in enumerate(items, 1)],
        "approval": {"status": "none", "reason": ""}, "answers": [],
    }
    if record["id"].startswith("confirm-A"):
        source = question_records.source_path(folder, name)
        source.parent.mkdir(exist_ok=True)
        source.write_text(json.dumps(record), encoding="utf-8")
    question_records.publish_document(folder, record, "")
    updates = [{"id": item["id"], "status": status, "answer": answer if status != "pending" else ""}
               for item, (_, status) in zip(record["items"], items)]
    return question_records.answer_document(folder, name, {
        "schema": 1, "id": "answer-1", "revision": 1, "at": "2026-10-26T10:00:00+09:00",
        "text": answer or "Record the fictional question states.", "updates": updates,
        "approval": {"status": approval, "reason": "최종 승인 필요" if approval == "pending" else ""},
    })

def test_approved_header_does_not_clear_typed_pending(tmp_path):
    (tmp_path / "mission.md").write_text(
        "# Mission\n\n상태: 진행\n현재 단계: design\n확인 A: 대기\n확인 A2: 대기\n\n## 목표\n", encoding="utf-8")
    with pytest.raises(QuestionRecordError):
        question_records.validate_document({
            "schema": 1, "id": "confirm-A2", "revision": 1, "title": "확인 A2", "intro": "", "body": "",
            "items": [{"id": "1", "title": "결정", "body": "", "status": "pending", "answer": ""}],
            "approval": {"status": "none", "reason": ""}, "answers": [],
        })
    record = {
        "schema": 1, "id": "confirm-choice", "revision": 1, "title": "확인 선택", "intro": "", "body": "Keep the orchard count rule.",
        "items": [{"id": "1", "title": "결정", "body": "", "status": "pending", "answer": "",
                   "options": [{"id": "recommended", "label": "Keep counts"}, {"id": "other", "label": "Drop counts"}]}],
        "approval": {"status": "none", "reason": ""}, "answers": [],
    }
    question_records.publish_document(tmp_path, record, "")
    answered = question_records.answer_document(tmp_path, "confirm-choice.md", {
        "schema": 1, "id": "answer-choice", "revision": 1, "at": "2026-10-26T10:00:00+09:00",
        "text": "Use a custom orchard rule.",
        "updates": [{"id": "1", "status": "answered", "answer": "Keep counts for the custom orchard rule.", "selected": "recommended"}],
        "approval": {"status": "complete", "reason": ""},
    })
    assert "selected" not in answered["items"][0]
    markdown = (tmp_path / "confirm-choice.md").read_text(encoding="utf-8")
    assert "Keep the orchard count rule." in markdown
    assert answered.get("presentation") != "decision-pending"
    publish(tmp_path, "confirm-A2.md", "확인 A2", [("결정", "pending")], answer="조건부 승인")
    fields = {"확인 A": "승인", "확인 A2": "승인"}
    assert mission_state.unanswered_questions(str(tmp_path), fields) == ["confirm-A2.md"]
    pending_md = (tmp_path / "confirm-A2.md").read_text(encoding="utf-8")
    assert "Current fictional contract." in pending_md
    from chef.mission.contracts import StateError
    from chef.mission.documents import require_mission_progress
    with pytest.raises(StateError):
        require_mission_progress(str(tmp_path))
    pending_record = question_records.read_document(str(tmp_path), "confirm-A2.md")
    assert pending_record["items"][0]["status"] == "pending" and pending_record["approval"]["status"] == "none"
    pending = {
        "schema": 1, "id": "confirm-legacy", "revision": 1, "title": "확인 이전", "intro": "", "body": "Keep the orchard count rule.",
        "items": [{"id": "1", "title": "결정", "body": "", "status": "answered", "answer": "yes"}],
        "approval": {"status": "pending", "reason": "최종 승인 필요"},
        "answers": [{"schema": 1, "id": "legacy-1", "revision": 1, "at": "2026-10-26T10:00:00+09:00",
                     "text": "yes", "updates": [{"id": "1", "status": "answered", "answer": "yes"}]}],
        "presentation": "decision-pending",
    }
    source = question_records.source_path(tmp_path, "confirm-legacy.md")
    source.write_text(json.dumps(pending), encoding="utf-8")
    legacy = question_records._render_decision_pending(pending)
    (tmp_path / "confirm-legacy.md").write_bytes(legacy.encode("utf-8"))
    (tmp_path / "details" / "history").mkdir(parents=True, exist_ok=True)
    (tmp_path / "details" / "history" / "confirm-legacy.md").write_bytes(
        question_records.render_history_document(tmp_path, pending).encode("utf-8"))
    assert question_records.matches_current_render(pending, legacy)
    assert "Keep the orchard count rule." in question_records.render_document(pending)
    summary, issue = question_records.inspect_document(str(tmp_path), "confirm-legacy.md", legacy)
    assert not issue and summary.pending
    assert not question_check.check(tmp_path / "confirm-legacy.md", source)["issues"]
    saved = tmp_path / "saved-A2.md"
    saved.write_bytes((tmp_path / "confirm-A2.md").read_bytes())
    restored = json.loads((tmp_path / "questions" / "confirm-A2.json").read_text(encoding="utf-8"))
    restored["title"] = "확인 A2 복구"
    reviewed = tmp_path / "reviewed-A2.json"
    reviewed.write_text(json.dumps(restored), encoding="utf-8")
    (tmp_path / "mission.md").write_text(
        "# Mission\n\n상태: 진행\n현재 단계: design\n확인 A: 대기\n확인 A2: 승인\n\n## 목표\n", encoding="utf-8")
    digest = hashlib.sha256((tmp_path / "questions" / "confirm-A2.json").read_bytes()).hexdigest()
    ctx = SimpleNamespace(folder=str(tmp_path))
    question_cli.cmd_question_restore(ctx, SimpleNamespace(
        input=str(reviewed), source=str(saved), expect_revision=1, expect_sha256=digest))
    assert "확인 A2: 대기" in (tmp_path / "mission.md").read_text(encoding="utf-8")
    (tmp_path / "mission.md").write_text(
        "# Mission\n\n상태: 진행\n현재 단계: design\n확인 A: 대기\n확인 A2: 승인\n\n## 목표\n", encoding="utf-8")
    question_cli.cmd_question_render(ctx, SimpleNamespace(name="confirm-A2.md"))
    assert "확인 A2: 대기" in (tmp_path / "mission.md").read_text(encoding="utf-8")
    (tmp_path / "details").mkdir(exist_ok=True)
    (tmp_path / "details" / "confirm-A2.md").write_text("# 상세\n", encoding="utf-8")
    assert "details/confirm-A2.md" in mission_state.auto_question_documents(str(tmp_path))
    secret = tmp_path.parent / f"{tmp_path.name}-secret.json"
    escaped = tmp_path / "questions" / "ask-escape.json"
    secret.write_text("{}", encoding="utf-8")
    try:
        escaped.symlink_to(secret)
    except OSError:
        secret.unlink(missing_ok=True)
        pytest.skip("file symlinks are unavailable")
    try:
        with pytest.raises(QuestionRecordError):
            question_records.document_names(tmp_path)
    finally:
        escaped.unlink(missing_ok=True)
        secret.unlink(missing_ok=True)
    withdrawn = question_records.answer_document(tmp_path, "confirm-A2.md", {
        "schema": 1, "id": "withdraw-1", "revision": 1, "at": "2026-10-26T11:00:00+09:00",
        "text": "Coordinator closed the unanswered item.",
        "updates": [{"id": "1", "status": "withdrawn", "answer": "Withdrawn without a user reply."}],
        "approval": {"status": "none", "reason": ""},
    })
    assert withdrawn["items"][0]["status"] == "withdrawn"
    require_mission_progress(str(tmp_path))
    mixed = publish(tmp_path, "ask-mixed.md", "혼합 결정", [("범위", "answered"), ("일정", "withdrawn")], answer="Keep the fictional range.")
    answered = publish(tmp_path, "ask-done.md", "완료 결정", [("범위", "answered"), ("일정", "answered")], answer="Keep the fictional range.")
    mixed_md, answered_md = question_records.render_document(mixed), question_records.render_document(answered)
    mixed_header = next(line for line in mixed_md.splitlines() if " · 미답 " in line)
    answered_header = next(line for line in answered_md.splitlines() if " · 미답 " in line)
    assert mixed_header.split(" · ", 1)[0] == answered_header.split(" · ", 1)[0]
    approval_only = {
        "schema": 1, "id": "confirm-C", "revision": 1, "title": "결과 승인", "intro": "",
        "body": "Accept the orchard result.", "items": [],
        "approval": {"status": "pending", "reason": "결과 확인"}, "answers": [],
    }
    question_records.publish_document(tmp_path, approval_only, "")
    corrected = question_records.read_document(tmp_path, "ask-done.md")
    corrected["revision"] = 2
    corrected["items"][0]["body"] = "Keep the fictional range and the count."
    question_records.publish_document(tmp_path, corrected, 1)
    kept = question_records.read_document(tmp_path, "ask-done.md")
    assert kept["items"][0]["status"] == "answered" and kept["items"][0]["answer"]
    with pytest.raises(QuestionRecordError):
        question_records.validate_document({
            **kept, "items": [{**kept["items"][0], "options": [{"id": "only", "label": "Only"}]}],
        })
    summary = question_records.summarize_document(mixed)
    assert not summary.pending and any(item.status == "withdrawn" for item in summary.items)
    old = mixed_md.replace(mixed_header, mixed_header.replace(
        mixed_header.split(": ", 1)[1].split(" · ", 1)[0], question_records.STATUS_LABELS["withdrawn"], 1), 1)
    assert question_records.matches_current_render(mixed, old)
    summary, issue = question_records.inspect_document(str(tmp_path), "ask-mixed.md", old)
    assert not issue and not summary.pending
