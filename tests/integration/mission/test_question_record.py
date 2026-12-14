"""Structured question records, not surrounding prose, decide what is pending."""
import json

from chef.mission import state as mission_state
from chef.questions import records as question_records
from chef.questions.summary import summarize_question

def publish(folder, name, title, items, approval="none", answer="", intro="", body=""):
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
    publish(tmp_path, "confirm-A2.md", "확인 A2", [("결정", "pending")], answer="조건부 승인")
    fields = {"확인 A": "승인", "확인 A2": "승인"}
    assert mission_state.unanswered_questions(str(tmp_path), fields) == ["confirm-A2.md"]

