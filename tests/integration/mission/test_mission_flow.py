"""A unit cannot be completed from a passing receipt alone."""
import json
from pathlib import Path

from chef.guards import mission as mission_guard
from chef.guards.contracts import MARKER, Outcome
from chef.infrastructure import configuration
from chef.health import service as health
from chef.mission import state as mission_state
from chef.verification.contracts import VerificationError
from chef.verification.reviews import validate_review
from chef.workers import controller, review_results

from tests.support import open_mission, verify_mission


def _finding(identity, severity, origin="new", related="", evidence="src.py:1"):
    item = {
        "id": identity, "kind": "defect", "origin": origin, "severity": severity,
        "reason": "checked", "evidence": evidence,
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
    adapter = configuration.read_adapter(
        root / ".claude/orchestrator/adapter.json", "claude", project=str(root)
    )
    request = {
        "project": str(root.resolve()), "mission": folder.name, "unit": unit, "role": "reviewer-small",
        "ownerRuntime": "claude", "ownerSession": "s1", "reviewKind": "unit", "inputPaths": [],
        "prompt": "", "actualRole": "chef:reviewer-small", "adapterDigest": controller.digest(adapter),
    }
    review_results.prepare(request, {"state": str(folder.parent), "mission": folder.name}, {}, "")
    request["before"] = controller.input_snapshot(request["project"], request["inputPaths"])
    findings = [_finding(name, "high", evidence=f"{relative}:3") for name in ("D1", "D2")]
    job = {
        "key": "a" * 64, "token": "b" * 32, "status": "completed", "route": {"runtime": "claude"},
        "request": request, "result": {"ok": True, "after": request["before"], "result": json.dumps({
            "schema": 1, "report": "blocking findings", "findings": findings,
            "resolvedIds": [], "suggestions": [],
        })},
    }
    monkeypatch.setattr(controller, "require_record", lambda store, key: job)
    return review_results.record(
        str(root), folder, {"id": unit, "files": json.dumps([relative])}, {},
        "claude", "s1", job["key"], type("Store", (), {"root": str(folder / "workers")})(),
    )


def test_complete_without_review_is_rejected(tmp_path, monkeypatch, capsys):
    root, folder, _plan = open_mission(tmp_path, monkeypatch)
    (folder / "details").mkdir()
    plan_doc = folder / "details/plan.md"
    plan_doc.write_text("# Plan\n\nKeep the orchard count.\n", encoding="utf-8")
    relative = plan_doc.relative_to(root).as_posix()
    assert mission_state.main([
        "unit", "add", "P1", "--goal", "계획", "--files", json.dumps([relative]), "--done", "문서",
        "--verify", "none", "--timebox", "30", "--forbid", "submit",
    ]) == 0
    assert mission_state.main(["unit", "set", "P1", "--status", "doing"]) == 0
    assert not (folder / "verification").exists()
    path = _worker_doc_review(root, folder, "P1", relative, monkeypatch)
    recorded = json.loads(Path(path).read_text(encoding="utf-8"))
    assert recorded["status"] == "findings" and [item["id"] for item in recorded["findings"]] == ["D1", "D2"]
    follow = root / "reclass-findings.json"
    follow.write_text(json.dumps({
        "schema": 1, "resolvedIds": [], "suggestions": [],
        "findings": [
            {**_finding("D1", "medium", "unresolved", evidence=f"{relative}:3"), "kind": "rule_violation"},
            _finding("D2", "high", "unresolved", evidence=f"{relative}:3"),
        ],
    }), encoding="utf-8")
    follow_evidence = root / "reclass-review.txt"
    follow_evidence.write_text("follow-up reviewed\n", encoding="utf-8")
    assert mission_state.main([
        "review", "P1", "--evidence", str(follow_evidence), "--reviewer", "reviewer",
        "--kind", "unit", "--status", "findings", "--findings-input", str(follow),
    ]) == 0
    latest = json.loads(Path(json.loads(
        (folder / "verification/P1.review.latest.json").read_text(encoding="utf-8")
    )["review"]).read_text(encoding="utf-8"))
    by_id = {item["id"]: item for item in latest["findings"]}
    assert latest["round"] == 2 and by_id["D1"]["kind"] == "rule_violation" and by_id["D1"]["severity"] == "medium"
    other = folder / "details/notes.md"
    other.write_text("# Notes\n\nKeep the harvest notes.\n", encoding="utf-8")
    other_rel = other.relative_to(root).as_posix()
    assert mission_state.main([
        "unit", "add", "P2", "--goal", "메모", "--files", json.dumps([other_rel]), "--done", "문서",
        "--verify", "none", "--timebox", "30", "--forbid", "submit",
    ]) == 0
    other_evidence = root / "other-review.txt"
    other_evidence.write_text("other reviewed\n", encoding="utf-8")
    other_source = root / "other-findings.json"
    other_source.write_text(json.dumps({
        "schema": 1, "resolvedIds": [], "suggestions": [],
        "findings": [_finding("E9", "medium", evidence=f"{other_rel}:3")],
    }), encoding="utf-8")
    assert mission_state.main([
        "review", "P2", "--evidence", str(other_evidence), "--reviewer", "reviewer",
        "--kind", "unit", "--status", "findings", "--findings-input", str(other_source),
    ]) == 0
    other_review = json.loads((folder / "verification/P2.review.latest.json").read_text(encoding="utf-8"))["review"]
    plan_doc.write_text("# Plan\n\nKeep the orchard count after harvest.\n", encoding="utf-8")
    monkeypatch.setattr(health, "run", lambda *a, **k: {"status": "healthy"})
    prepared, _, _ = controller.prepare({
        "requestId": "follow-p1", "project": str(root.resolve()), "mission": folder.name, "unit": "P1",
        "role": "reviewer-small", "ownerRuntime": "claude", "ownerSession": "s1",
        "reviewKind": "unit", "useStoredBrief": True, "prompt": "review the plan",
    })
    prompt, binding = prepared["prompt"], prepared["reviewBinding"]
    prior = json.loads(Path(binding["previousReview"]).read_text(encoding="utf-8"))
    other_findings = json.loads(Path(other_review).read_text(encoding="utf-8"))
    assert binding["followup"] and review_results.OUTPUT in prompt
    assert prepared["stage"] == "followup" and prepared["role"] == "reviewer-small"
    assert prior["unit"] == "P1" and binding["previousReview"] in prompt
    assert all(item["id"] in prompt for item in prior["findings"])
    assert all(item["id"] not in prompt for item in other_findings["findings"])
    assert other_review not in prompt and other_findings["unit"] == "P2"
    assert mission_state.main(["unit", "set", "P2", "--status", "held"]) == 0
    assert mission_state.main([
        "ledger", "record", "P2", "--status", "blocked", "--grade", "needs-human",
        "--evidence", "other unit",
    ]) == 0
    monkeypatch.setattr(health, "run", lambda *a, **k: {"status": "healthy"})
    bound, _, _ = controller.prepare({
        "requestId": "review-m1", "project": str(root.resolve()), "mission": folder.name, "unit": "M1",
        "role": "code-reviewer", "ownerRuntime": "claude", "ownerSession": "s1",
        "reviewKind": "unit", "useStoredBrief": True, "prompt": "review the unit",
    })
    assert bound["reviewBinding"]["receipt"] == "" and "src.py" in bound["inputPaths"]
    evidence = root / "early-review.txt"
    evidence.write_text("reviewed without a receipt\n", encoding="utf-8")
    early = root / "early-findings.json"
    early.write_text(json.dumps({
        "schema": 1, "findings": [], "resolvedIds": [], "suggestions": [],
    }), encoding="utf-8")
    assert mission_state.main([
        "review", "M1", "--evidence", str(evidence), "--reviewer", "reviewer",
        "--kind", "unit", "--status", "clean", "--findings-input", str(early),
    ]) == 0
    early_review = json.loads((folder / "verification/M1.review.latest.json").read_text(encoding="utf-8"))["review"]
    assert mission_state.main([
        "complete", "M1", "--review", early_review, "--done-evidence", "checked",
    ]) != 0
    code, receipt = verify_mission(root, folder)
    assert code == 0
    (root / "src.py").write_text("value = 2\n", encoding="utf-8")
    try:
        controller.prepare({
            "requestId": "stale-m1", "project": str(root.resolve()), "mission": folder.name, "unit": "M1",
            "role": "code-reviewer", "ownerRuntime": "claude", "ownerSession": "s1",
            "reviewKind": "integration", "useStoredBrief": True, "prompt": "review the unit",
        })
        raise AssertionError("stale receipt bound a review")
    except VerificationError:
        pass
    (root / "src.py").write_text("value = 1\n", encoding="utf-8")
    assert mission_state.main(["complete", "M1", "--receipt", str(receipt), "--done-evidence", "checked"]) != 0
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
    assert mission_state.main([
        "unit", "add", "M2", "--goal", "조사", "--files", "notes.txt", "--done", "기록",
        "--verify", "none", "--timebox", "30", "--forbid", "submit",
    ]) == 0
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
        "ledger", "record", "M2", "--status", "blocked", "--grade", "needs-human",
        "--evidence", "research only",
    ]) == 0
    capsys.readouterr()
    assert mission_state.main(["question", "check"]) == 0
    assert "research only" in capsys.readouterr().out
    assert mission_state.main(["unit", "add", "M3", "--goal", "남음", "--files", "todo.txt", "--done", "기록",
                               "--verify", "none", "--timebox", "30", "--forbid", "submit"]) == 0
    assert mission_state.main(["mission", "set", "--state", "닫힘"]) != 0
    assert mission_state.main(["unit", "set", "M3", "--status", "held"]) == 0
    assert mission_state.main(["mission", "set", "--state", "닫힘"]) != 0
    assert mission_state.main([
        "ledger", "record", "M3", "--status", "blocked", "--grade", "needs-human",
        "--evidence", "later",
    ]) == 0
    assert mission_state.main(["mission", "set", "--state", "닫힘"]) == 0
