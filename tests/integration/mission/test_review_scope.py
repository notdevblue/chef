"""Review scope names why a previous review dropped out of the baseline."""

import json
from pathlib import Path

from chef.mission import state as mission_state
from chef.verification.reviews import record_review
from chef.verification.scope import (
    EVIDENCE_CHANGED,
    PLAN_CHANGED,
    RUNNER_CHANGED,
    format_review_scope,
    review_scope_diff,
    write_scope_diff,
)
from chef.workers.review_results import assembled_prompt, prepare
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
    monkeypatch.setattr("chef.verification.scope.write_scope_diff", write_scope_diff)

    details = folder / "details"
    details.mkdir(exist_ok=True)
    plan_doc = details / "plan.md"
    plan_doc.write_text("# Plan\n\nKeep the orchard count.\n", encoding="utf-8")
    relative = plan_doc.relative_to(root).as_posix()
    assert mission_state.main([
        "unit", "add", "P1", "--goal", "계획", "--files", json.dumps([relative]), "--done", "문서",
        "--verify", "none", "--timebox", "30", "--forbid", "submit",
    ]) == 0
    owner = {"state": str(folder.parent), "mission": folder.name}
    brief = {"goal": "계획", "files": relative, "done": "문서", "verify": "none", "forbid": "submit", "human": ""}
    first_req = {"project": str(root), "unit": "P1", "role": "reviewer-small", "reviewKind": "unit",
                 "inputPaths": [], "prompt": "review the plan"}
    first = prepare(first_req, owner, {}, "review the plan")
    assert not first_req["reviewBinding"].get("followup") and not first_req["reviewBinding"]["receipt"]
    assert "계획" in assembled_prompt(first_req, {**owner, "brief": brief}, first, True)
    evidence.write_text("document reviewed\n", encoding="utf-8")
    source = root / "doc-findings.json"
    source.write_text(json.dumps({
        "schema": 1, "resolvedIds": [], "suggestions": [],
        "findings": [{"id": "D1", "kind": "defect", "origin": "new", "severity": "medium",
                      "reason": "missing harvest", "evidence": f"{relative}:3"}],
    }), encoding="utf-8")
    record_review(root, folder, "P1", "", evidence, "reviewer", "unit", "findings",
                  findings_input=source, inputs=[relative])
    plan_doc.write_text("# Plan\n\nKeep the orchard count after harvest.\n", encoding="utf-8")
    follow_req = {"project": str(root), "unit": "P1", "role": "reviewer-small", "reviewKind": "unit",
                  "inputPaths": [], "prompt": "review the plan"}
    follow = prepare(follow_req, owner, {}, "review the plan")
    diff = Path(follow_req["reviewBinding"]["followupDiff"]["path"])
    prompt = assembled_prompt(follow_req, {**owner, "brief": brief}, follow, True)
    spec = (folder / "spec.md").read_text(encoding="utf-8")
    first_prompt = assembled_prompt(first_req, {**owner, "brief": brief}, first, True)
    assert follow_req["reviewBinding"]["followup"] and diff.is_file() and "harvest" in diff.read_text(encoding="utf-8")
    assert "D1" in prompt and "계획" not in prompt and spec.strip() not in prompt
    assert len(prompt) < len(first_prompt)
