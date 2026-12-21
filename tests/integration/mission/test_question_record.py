"""Structured question records, not surrounding prose, decide what is pending."""
import json

import pytest

from chef.mission import gates as mission_gates
from chef.mission import state as mission_state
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
    (tmp_path / "spec.md").write_text("# Spec\n\nConfirmed constraints from user answers. Overwrite a topic when it changes.\n", encoding="utf-8")
    with pytest.raises(QuestionRecordError):
        question_records.validate_document({
            "schema": 1, "id": "confirm-A2", "revision": 1, "title": "확인 A2", "intro": "", "body": "",
            "items": [{"id": "1", "title": "결정", "body": "", "status": "pending", "answer": ""}],
            "approval": {"status": "none", "reason": ""}, "answers": [],
        })
    record = {
        "schema": 1, "id": "confirm-choice", "revision": 1, "title": "확인 선택", "intro": "",
        "body": "Keep the orchard count rule.",
        "items": [{"id": "1", "title": "결정", "body": "", "status": "pending", "answer": "",
                   "options": [{"id": "recommended", "label": "Keep counts"}, {"id": "other", "label": "Drop counts"}]}],
        "approval": {"status": "none", "reason": ""}, "answers": [], "presentation": "decision-pending",
    }
    # decision-pending without answers is invalid; publish pending first
    record.pop("presentation")
    question_records.publish_document(tmp_path, record, "")
    answered = question_records.answer_document(tmp_path, "confirm-choice.md", {
        "schema": 1, "id": "answer-choice", "revision": 1, "at": "2026-10-26T10:00:00+09:00",
        "text": "Use a custom orchard rule.",
        "updates": [{"id": "1", "status": "answered", "answer": "Use a custom orchard rule.", "selected": "recommended"}],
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
    mission_gates.sync_confirm_headers(str(tmp_path))
    header = (tmp_path / "mission.md").read_text(encoding="utf-8")
    assert "확인 A2: 대기" in header
