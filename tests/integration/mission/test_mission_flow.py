"""A unit cannot be completed from a passing receipt alone."""
import json
from pathlib import Path

from chef.guards import mission as mission_guard
from chef.guards.contracts import MARKER, Outcome
from chef.infrastructure import configuration
from chef.mission import state as mission_state
from chef.verification.reviews import validate_review
from chef.workers import controller, review_results

from tests.support import open_mission, verify_mission


def _finding(identity, severity, origin="new", related="", evidence="src.py:1"):
    item = {"id": identity, "kind": "defect", "origin": origin, "severity": severity,
            "reason": "checked", "evidence": evidence}
    return {**item, "relatedId": related} if related else item


def _review(root, receipt, status, findings, resolved=()):
    evidence = root / "evidence.txt"
    evidence.write_text("reviewed\n", encoding="utf-8")
    source = root / f"findings-{len(list(root.glob('findings-*.json')))}.json"
    source.write_text(json.dumps({
        "schema": 1, "findings": list(findings), "resolvedIds": list(resolved), "suggestions": [],
    }), encoding="utf-8")
    assert mission_state.main([
        "review", "M1", "--receipt", str(receipt), "--evidence", str(evidence),
        "--reviewer", "reviewer", "--kind", "unit", "--status", status, "--findings-input", str(source),
    ]) == 0
    latest = json.loads((root / "state/m1/verification/M1.review.latest.json").read_text(encoding="utf-8"))
    return json.loads(Path(latest["review"]).read_text(encoding="utf-8")), latest["review"]


def _draft(folder, identity, title, body=""):
    path = folder / f"{identity}.json"
    path.write_text(json.dumps({
        "schema": 1, "id": identity, "revision": 1, "title": title, "intro": "", "body": body, "answers": [],
        "items": [{"id": "1", "title": title, "body": "", "status": "pending", "answer": ""}],
        "approval": {"status": "none", "reason": ""},
    }), encoding="utf-8")
    return path


def test_open_mission_records_one_doing_unit(tmp_path, monkeypatch, capsys):
    root, folder, _plan = open_mission(tmp_path, monkeypatch)
    assert "M1" in (folder / "units.tsv").read_text(encoding="utf-8") and "doing" in (folder / "units.tsv").read_text(encoding="utf-8")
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
    assert payload["doing"] == ["M1"] and "failure" in payload and "staleReceipts" in payload and "held" in payload
    (root / "state" / "ACTIVE").write_text('{"id":"m1","session":"s1","runtime":"claude"}', encoding="utf-8")
    sessions = folder / "sessions.tsv"
    before = sessions.read_text(encoding="utf-8") if sessions.exists() else ""
    outcome = Outcome()
    mission_guard.handle_marker(MARKER.fullmatch("echo han-mission resume m1"), str(root / "state"),
                                "s1", outcome, runtime="claude")
    assert outcome.code == "noop" and (sessions.read_text(encoding="utf-8") if sessions.exists() else "") == before
    spec.unlink()
    assert mission_state.main(["context"]) == 0
    assert "Keep orchard counts in fruit.txt." not in capsys.readouterr().out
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
    assert "spec.md" in capsys.readouterr().out
    assert mission_state.main(["mission", "set", "--state", "닫힘"]) != 0
    assert mission_state.main(["question", "publish", "--input", str(_draft(folder, "confirm-B", "확인 B", "Approve the orchard count design."))]) == 0
    assert "확인 B: 대기" in (folder / "mission.md").read_text(encoding="utf-8")
    assert mission_state.main(["mission", "set", "--stage", "implement"]) != 0
    assert mission_state.main([
        "question", "answer", "confirm-B.md", "--text", "yes", "--expect-revision", "1",
        "--decision", "1", "answered", "yes", "--approval", "complete", "",
    ]) == 0
    assert "확인 B: 승인" in (folder / "mission.md").read_text(encoding="utf-8")
    spec.write_text("# Spec\n\nConfirmed constraints from user answers. Overwrite a topic when it changes.\n", encoding="utf-8")
    assert mission_state.main(["mission", "set", "--stage", "implement"]) != 0
    spec.write_text("# Spec\n\nKeep orchard counts in fruit.txt.\n", encoding="utf-8")
    assert mission_state.main(["mission", "set", "--stage", "implement"]) == 0
    capsys.readouterr()
    assert mission_state.main(["context"]) == 0
    context = capsys.readouterr().out
    assert "confirm-B.md" in context and "fruit.txt" in context
    outcome = Outcome()
    mission_guard.close_mission(str(root / "state"), "m1", "s1", mission_guard.read_active(str(root / "state")), outcome)
    assert not outcome.deny
    (root / "state" / "ACTIVE").write_text('{"id":"m1","session":"s1"}', encoding="utf-8")
    code, receipt = verify_mission(root, folder)
    assert code == 0
    for origin in ("new", "unresolved", "unresolved"):
        review, _path = _review(root, receipt, "findings", [_finding("R0", "medium", origin)])
        assert review["status"] == "findings"
    blocked = root / "findings-again.json"
    blocked.write_text(json.dumps({
        "schema": 1, "findings": [_finding("R0", "medium", "unresolved")], "resolvedIds": [], "suggestions": [],
    }), encoding="utf-8")
    review_again = ["review", "M1", "--receipt", str(receipt), "--evidence", str(root / "evidence.txt"),
                    "--reviewer", "reviewer", "--kind", "unit", "--status", "findings", "--findings-input", str(blocked)]
    assert mission_state.main(review_again) != 0
    assert mission_state.main(["question", "publish", "--input", str(_draft(folder, "ask-review", "Review stop"))]) == 0
    assert mission_state.main(review_again) != 0
    assert mission_state.main(["review-start", "M1", "--plan", str(root / "plan.json")]) == 0
    passed, _path = _review(root, receipt, "findings", [_finding("L0", "low")], ["R0"])
    assert passed["status"] == "clean"
    assert mission_state.main([
        "question", "answer", "ask-review.md", "--text", "continue", "--expect-revision", "1",
        "--decision", "1", "answered", "continue",
    ]) == 0
    resumed, _path = _review(root, receipt, "findings", [_finding("R1", "medium")])
    assert resumed["status"] == "findings"


def _worker_doc_review(root, folder, unit, relative, monkeypatch):
    (root / "state/ACTIVE").write_text('{"id":"m1","session":"s1","runtime":"claude"}', encoding="utf-8")
    adapter = configuration.read_adapter(root / ".claude/orchestrator/adapter.json", "claude", project=str(root))
    request = {"project": str(root.resolve()), "mission": folder.name, "unit": unit, "role": "reviewer-small",
               "ownerRuntime": "claude", "ownerSession": "s1", "reviewKind": "unit", "inputPaths": [],
               "prompt": "", "actualRole": "chef:reviewer-small", "adapterDigest": controller.digest(adapter)}
    review_results.prepare(request, {"state": str(folder.parent), "mission": folder.name}, {}, "")
    request["before"] = controller.input_snapshot(request["project"], request["inputPaths"])
    findings = [_finding(name, "high", evidence=f"{relative}:3") for name in ("D1", "D2")]
    job = {"key": "a" * 64, "token": "b" * 32, "status": "completed", "route": {"runtime": "claude"},
           "request": request, "result": {"ok": True, "after": request["before"], "result": json.dumps({
               "schema": 1, "report": "blocking findings", "findings": findings, "resolvedIds": [], "suggestions": []})}}
    monkeypatch.setattr(controller, "require_record", lambda store, key: job)
    return review_results.record(str(root), folder, {"id": unit, "files": json.dumps([relative])}, {},
                                 "claude", "s1", job["key"], type("Store", (), {"root": str(folder / "workers")})())


def test_complete_without_review_is_rejected(tmp_path, monkeypatch, capsys):
    root, folder, _plan = open_mission(tmp_path, monkeypatch)
    (folder / "details").mkdir()
    plan_doc = folder / "details/plan.md"
    plan_doc.write_text("# Plan\n\nKeep the orchard count.\n", encoding="utf-8")
    relative = plan_doc.relative_to(root).as_posix()
    assert mission_state.main([
        "unit", "add", "P1", "--goal", "계획", "--files", json.dumps([relative]), "--done", "문서",
        "--verify", "none", "--timebox", "30", "--forbid", "submit"]) == 0
    assert mission_state.main(["unit", "set", "P1", "--status", "doing"]) == 0
    assert not (folder / "verification").exists()
    path = _worker_doc_review(root, folder, "P1", relative, monkeypatch)
    recorded = json.loads(Path(path).read_text(encoding="utf-8"))
    assert recorded["status"] == "findings" and [item["id"] for item in recorded["findings"]] == ["D1", "D2"]
    plan_doc.write_text("# Plan\n\nKeep the orchard count after harvest.\n", encoding="utf-8")
    owner = {"state": str(folder.parent), "mission": folder.name}
    follow_req = {"project": str(root), "unit": "P1", "role": "reviewer-small", "reviewKind": "unit",
                  "inputPaths": [], "prompt": "review the plan"}
    follow = review_results.prepare(follow_req, owner, {}, "review the plan")
    prompt = review_results.assembled_prompt(follow_req, {**owner, "brief": {"goal": "계획"}}, follow, True)
    assert follow_req["reviewBinding"]["followup"] and "D1" in prompt and "계획" not in prompt
    code, receipt = verify_mission(root, folder)
    assert code == 0
    assert mission_state.main(["complete", "M1", "--receipt", str(receipt), "--done-evidence", "checked"]) != 0
    low, _ = _review(root, receipt, "findings", [_finding("L1", "low")])
    assert low["status"] == "clean" and low["findings"] == [] and low["suggestions"]
    medium, medium_path = _review(root, receipt, "findings", [_finding("M1", "medium")])
    assert medium["status"] == "findings" and medium["findings"][0]["id"] == "M1"
    assert mission_state.main([
        "complete", "M1", "--receipt", str(receipt), "--review", medium_path, "--done-evidence", "checked"]) != 0
    clean, path = _review(root, receipt, "findings", [_finding("L2", "low")], ["M1"])
    assert clean["status"] == "clean" and clean["resolvedIds"] == ["M1"]
    stored = json.loads(Path(path).read_text(encoding="utf-8"))
    stored["status"] = "closed-low"
    Path(path).write_text(json.dumps(stored), encoding="utf-8")
    validate_review(folder, "M1", receipt, path)
    assert mission_state.main([
        "complete", "M1", "--receipt", str(receipt), "--review", path, "--done-evidence", "checked"]) == 0
    assert mission_state.main([
        "unit", "add", "M2", "--goal", "조사", "--files", "notes.txt", "--done", "기록",
        "--verify", "none", "--timebox", "30", "--forbid", "submit"]) == 0
    evidence = root / "doc-review.txt"
    evidence.write_text("document reviewed\n", encoding="utf-8")
    plan_doc.write_text("# Plan\n\nKeep the orchard count in fruit.txt.\n", encoding="utf-8")
    resolved = root / "doc-resolved.json"
    resolved.write_text(json.dumps({
        "schema": 1, "findings": [], "resolvedIds": ["D1", "D2"], "suggestions": []}), encoding="utf-8")
    assert mission_state.main([
        "review", "P1", "--evidence", str(evidence), "--reviewer", "reviewer",
        "--kind", "unit", "--status", "clean", "--findings-input", str(resolved)]) == 0
    review_path = json.loads((folder / "verification/P1.review.latest.json").read_text(encoding="utf-8"))["review"]
    plan_doc.write_text("# Plan\n\nKeep the orchard count in fruit.txt after harvest.\n", encoding="utf-8")
    assert mission_state.main(["complete", "P1", "--review", review_path, "--done-evidence", "checked"]) != 0
    plan_doc.write_text("# Plan\n\nKeep the orchard count in fruit.txt.\n", encoding="utf-8")
    assert mission_state.main(["complete", "P1", "--review", review_path, "--done-evidence", "checked"]) == 0
    assert mission_state.main(["unit", "set", "M2", "--status", "held"]) == 0
    confirm = _draft(folder, "confirm-C", "확인 C", "Accept the orchard result.")
    capsys.readouterr()
    assert mission_state.main(["question", "publish", "--input", str(confirm)]) == 0
    assert "M2" in capsys.readouterr().out
    assert mission_state.main(["question", "check"]) == 0
    assert "M2" in capsys.readouterr().out
    assert mission_state.main(["context"]) == 0
    assert "M2" in capsys.readouterr().out
    assert mission_state.main([
        "question", "answer", "confirm-C.md", "--text", "yes", "--expect-revision", "1",
        "--decision", "1", "answered", "yes", "--approval", "complete", "",
    ]) == 0
    assert "M2" in capsys.readouterr().out
    assert mission_state.main(["mission", "set", "--state", "닫힘"]) != 0
    assert mission_state.main([
        "ledger", "record", "M2", "--status", "blocked", "--grade", "needs-human", "--evidence", "research only"]) == 0
    capsys.readouterr()
    assert mission_state.main(["question", "check"]) == 0
    assert "research only" in capsys.readouterr().out
    assert mission_state.main(["unit", "add", "M3", "--goal", "남음", "--files", "todo.txt", "--done", "기록",
                               "--verify", "none", "--timebox", "30", "--forbid", "submit"]) == 0
    assert mission_state.main(["mission", "set", "--state", "닫힘"]) != 0
    assert mission_state.main(["unit", "set", "M3", "--status", "held"]) == 0
    assert mission_state.main(["mission", "set", "--state", "닫힘"]) != 0
    assert mission_state.main([
        "ledger", "record", "M3", "--status", "blocked", "--grade", "needs-human", "--evidence", "later"]) == 0
    assert mission_state.main(["mission", "set", "--state", "닫힘"]) == 0
