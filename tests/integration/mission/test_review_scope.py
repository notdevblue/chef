"""Review scope names why a previous review dropped out of the baseline."""

import json
from pathlib import Path

from chef.mission import state as mission_state
from chef.verification.contracts import VerificationError
from chef.verification.reviews import record_review, structured_findings
from chef.workers.review_results import payload as review_payload
from chef.verification.scope import (
    EVIDENCE_CHANGED,
    PLAN_CHANGED,
    RUNNER_CHANGED,
    format_review_scope,
    review_scope_diff,
)
from tests.support import open_mission, verify_mission


def _record(root, folder, receipt):
    evidence = root / "evidence.txt"
    evidence.write_text("reviewed\n", encoding="utf-8")
    record_review(root, folder, "M1", receipt, evidence, "reviewer", "independent", "clean", 0)
    return evidence


def _rewrite_runner(folder, runner):
    latest = json.loads((folder / "verification/M1.review.latest.json").read_text(encoding="utf-8"))
    path = Path(latest["review"])
    payload = json.loads(path.read_text(encoding="utf-8"))
    previous = payload["runner"]
    payload["runner"] = runner
    path.write_text(json.dumps(payload), encoding="utf-8")
    return previous


def test_review_result_accepts_object_evidence_and_one_surrounded_json_object():
    finding = {"id": "F1", "kind": "defect", "origin": "new", "severity": "high",
               "reason": "label missing", "evidence": {"path": "crates.py", "location": 12}}
    body = {"schema": 1, "findings": [finding], "resolvedIds": [], "suggestions": []}
    parsed = review_payload({"result": "Review follows.\n" + json.dumps(body) + "\nEnd."})
    recorded = structured_findings(parsed, [], "findings", -1, -1, require_structured=True)
    assert recorded["findings"][0]["evidence"].startswith("crates.py")
    try:
        review_payload({"result": json.dumps(body) + json.dumps(body)})
    except VerificationError:
        return
    raise AssertionError("two JSON objects must not be recorded as one review")


def test_review_scope_separates_baseline_exclusion(tmp_path, monkeypatch, capsys):
    root, folder, plan = open_mission(tmp_path, monkeypatch)
    code, receipt = verify_mission(root, folder)
    assert code == 0
    evidence = _record(root, folder, receipt)
    plan = json.loads(receipt.read_text(encoding="utf-8"))["plan"]
    same = review_scope_diff(root, folder, "M1", plan, write=False)
    assert same["excluded"] == "" and same["changed"] == [] and same["contentChanged"] == []

    (root / "src.py").write_text("value = 2\n", encoding="utf-8")

    def unwritable(*_args, **_kwargs):
        raise OSError("disk")

    monkeypatch.setattr("chef.verification.scope.write_scope_diff", unwritable)
    failed = review_scope_diff(root, folder, "M1", plan)
    assert failed["excluded"] == "" and failed["changed"] == ["src.py"] and failed["failure"] == "disk"
    assert failed["contentChanged"] == [] and failed["diff"] == ""

    (root / "src.py").write_text("value = 1\n", encoding="utf-8")
    evidence.write_text("edited\n", encoding="utf-8")
    by_evidence = review_scope_diff(root, folder, "M1", plan, write=False)
    assert by_evidence["excluded"] == EVIDENCE_CHANGED
    assert by_evidence["changed"] == ["check.py", "src.py"]
    evidence.write_text("reviewed\n", encoding="utf-8")
    previous = _rewrite_runner(folder, "other-runner")
    assert review_scope_diff(root, folder, "M1", plan, write=False)["excluded"] == RUNNER_CHANGED
    _rewrite_runner(folder, previous)

    (root / "src.py").write_text("value = 2\n", encoding="utf-8")
    (root / "extra.txt").write_text("extra\n", encoding="utf-8")
    plan = {**plan, "inputs": ["src.py", "extra.txt"]}
    saved = json.loads((root / "plan.json").read_text(encoding="utf-8"))
    saved["inputs"] = plan["inputs"]
    (root / "plan.json").write_text(json.dumps(saved), encoding="utf-8")
    scope = review_scope_diff(root, folder, "M1", plan, write=False)
    assert scope["excluded"] == PLAN_CHANGED
    assert scope["contentChanged"] == ["src.py"]
    assert scope["scopeAdded"] == ["extra.txt"]
    assert scope["scopeRemoved"] == ["check.py"]
    assert scope["changed"] == ["extra.txt", "src.py"]
    lines = format_review_scope("M1", scope)
    assert lines[0].endswith(f"{len(scope['changed'])}개")
    assert PLAN_CHANGED in lines[1]
    assert "  src.py" in lines and "  extra.txt" in lines and "  check.py" in lines
    assert "src.py" in lines and "extra.txt" in lines
    assert mission_state.main(["review-scope", "M1", "--plan", str(root / "plan.json")]) == 0
    assert PLAN_CHANGED in capsys.readouterr().out
