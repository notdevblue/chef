"""A unit cannot be completed from a passing receipt alone."""
import json
from pathlib import Path

from chef.mission import state as mission_state
from chef.verification.reviews import validate_review

from tests.support import open_mission, verify_mission


def _finding(identity, severity, origin="new", related=""):
    item = {
        "id": identity, "kind": "defect", "origin": origin, "severity": severity,
        "reason": "checked", "evidence": "src.py:1",
    }
    if related:
        item["relatedId"] = related
    return item


def _review(root, receipt, status, findings, resolved=()):
    evidence = root / "evidence.txt"
    evidence.write_text("reviewed\n", encoding="utf-8")
    source = root / f"findings-{len(list(root.glob('findings-*.json')))}.json"
    source.write_text(json.dumps({
        "schema": 1, "findings": list(findings), "resolvedIds": list(resolved), "suggestions": [],
    }), encoding="utf-8")
    assert mission_state.main([
        "review", "M1", "--receipt", str(receipt), "--evidence", str(evidence),
        "--reviewer", "reviewer", "--kind", "unit", "--status", status,
        "--findings-input", str(source),
    ]) == 0
    latest = json.loads((root / "state/m1/verification/M1.review.latest.json").read_text(encoding="utf-8"))
    return json.loads(Path(latest["review"]).read_text(encoding="utf-8")), latest["review"]


def test_open_mission_records_one_doing_unit(tmp_path, monkeypatch, capsys):
    root, folder, _plan = open_mission(tmp_path, monkeypatch)
    text = (folder / "units.tsv").read_text(encoding="utf-8")
    assert "M1" in text and "doing" in text
    spec = folder / "spec.md"
    assert spec.is_file()
    spec.write_text("# Spec\n\nKeep orchard counts in fruit.txt.\n", encoding="utf-8")
    capsys.readouterr()
    assert mission_state.main(["context"]) == 0
    shown = capsys.readouterr().out
    assert str(spec) in shown and "Keep orchard counts in fruit.txt." in shown
    assert mission_state.main(["context", "--json"]) == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["specSource"] == str(spec) and "fruit.txt" in payload["spec"]
    spec.unlink()
    assert mission_state.main(["context"]) == 0
    legacy = capsys.readouterr().out
    assert "Keep orchard counts in fruit.txt." not in legacy
    draft = folder / "ask-count.json"
    draft.write_text(json.dumps({
        "schema": 1, "id": "ask-count", "revision": 1, "title": "Count source",
        "intro": "", "body": "", "answers": [],
        "items": [{"id": "1", "title": "Where is the count?", "body": "", "status": "pending", "answer": ""}],
        "approval": {"status": "none", "reason": ""},
    }), encoding="utf-8")
    assert mission_state.main(["question", "publish", "--input", str(draft)]) == 0
    capsys.readouterr()
    assert mission_state.main(["question", "answer", "ask-count.md", "--text", "fruit.txt",
                               "--expect-revision", "1"]) == 0
    answered = capsys.readouterr().out
    assert "spec.md" in answered
    assert mission_state.main(["context"]) == 0
    shown = capsys.readouterr().out
    assert "doing" in shown
    assert mission_state.main(["mission", "set", "--state", "닫힘"]) != 0
    confirm = folder / "confirm-B.json"
    confirm.write_text(json.dumps({
        "schema": 1, "id": "confirm-B", "revision": 1, "title": "확인 B",
        "intro": "", "body": "Approve the orchard count design.", "answers": [],
        "items": [{"id": "1", "title": "Keep counts?", "body": "", "status": "pending", "answer": ""}],
        "approval": {"status": "none", "reason": ""},
    }), encoding="utf-8")
    assert mission_state.main(["question", "publish", "--input", str(confirm)]) == 0
    assert mission_state.main(["mission", "set", "--stage", "impl"]) != 0
    capsys.readouterr()
    assert mission_state.main([
        "question", "answer", "confirm-B.md", "--text", "yes", "--expect-revision", "1",
        "--decision", "1", "answered", "yes", "--approval", "complete", "",
    ]) == 0
    header = (folder / "mission.md").read_text(encoding="utf-8")
    assert "확인 B: 승인" in header
    spec.write_text("# Spec\n\nKeep orchard counts in fruit.txt.\n", encoding="utf-8")
    assert mission_state.main(["context"]) == 0
    context = capsys.readouterr().out
    assert "confirm-B.md" in context and "fruit.txt" in context
    code, receipt = verify_mission(root, folder)
    assert code == 0
    first, _path = _review(root, receipt, "findings", [_finding("R0", "medium")])
    assert first["status"] == "findings"
    for _ in range(2):
        review, _path = _review(root, receipt, "findings", [_finding("R0", "medium", "unresolved")])
        assert review["status"] == "findings"
    evidence = root / "evidence.txt"
    source = root / "findings-again.json"
    source.write_text(json.dumps({
        "schema": 1, "findings": [_finding("R0", "medium", "unresolved")], "resolvedIds": [], "suggestions": [],
    }), encoding="utf-8")
    assert mission_state.main([
        "review", "M1", "--receipt", str(receipt), "--evidence", str(evidence),
        "--reviewer", "reviewer", "--kind", "unit", "--status", "findings",
        "--findings-input", str(source),
    ]) != 0
    draft = folder / "ask-review.json"
    draft.write_text(json.dumps({
        "schema": 1, "id": "ask-review", "revision": 1, "title": "Review stop",
        "intro": "", "body": "", "answers": [],
        "items": [{"id": "1", "title": "Continue?", "body": "", "status": "pending", "answer": ""}],
        "approval": {"status": "none", "reason": ""},
    }), encoding="utf-8")
    assert mission_state.main(["question", "publish", "--input", str(draft)]) == 0
    assert mission_state.main([
        "review", "M1", "--receipt", str(receipt), "--evidence", str(evidence),
        "--reviewer", "reviewer", "--kind", "unit", "--status", "findings",
        "--findings-input", str(source),
    ]) == 0


def test_complete_without_review_is_rejected(tmp_path, monkeypatch):
    root, folder, _plan = open_mission(tmp_path, monkeypatch)
    code, receipt = verify_mission(root, folder)
    assert code == 0
    assert mission_state.main([
        "complete", "M1", "--receipt", str(receipt), "--done-evidence", "checked",
    ]) != 0

    low, _ = _review(root, receipt, "findings", [_finding("L1", "low")])
    assert low["status"] == "clean" and low["findings"] == [] and low["suggestions"]

    medium, medium_path = _review(root, receipt, "findings", [_finding("M1", "medium")])
    assert medium["status"] == "findings" and medium["findings"][0]["id"] == "M1"
    assert mission_state.main([
        "complete", "M1", "--receipt", str(receipt), "--review", medium_path, "--done-evidence", "checked",
    ]) != 0

    clean, path = _review(root, receipt, "findings", [_finding("L2", "low")], ["M1"])
    assert clean["status"] == "clean" and clean["resolvedIds"] == ["M1"]
    stored = json.loads(Path(path).read_text(encoding="utf-8"))
    stored["status"] = "closed-low"
    Path(path).write_text(json.dumps(stored), encoding="utf-8")
    validate_review(folder, "M1", receipt, path)
    assert mission_state.main([
        "complete", "M1", "--receipt", str(receipt), "--review", path, "--done-evidence", "checked",
    ]) == 0

