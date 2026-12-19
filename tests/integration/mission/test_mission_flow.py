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


def test_open_mission_records_one_doing_unit(tmp_path, monkeypatch):
    _root, folder, _plan = open_mission(tmp_path, monkeypatch)
    text = (folder / "units.tsv").read_text(encoding="utf-8")
    assert "M1" in text and "doing" in text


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
