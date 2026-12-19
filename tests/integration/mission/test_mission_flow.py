"""A unit cannot be completed from a passing receipt alone."""
import json

from chef.mission import state as mission_state

from tests.support import open_mission, verify_mission


def test_open_mission_records_one_doing_unit(tmp_path, monkeypatch, capsys):
    _root, folder, _plan = open_mission(tmp_path, monkeypatch)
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


def test_complete_without_review_is_rejected(tmp_path, monkeypatch):
    root, folder, _plan = open_mission(tmp_path, monkeypatch)
    code, receipt = verify_mission(root, folder)
    assert code == 0
    assert mission_state.main([
        "complete", "M1", "--receipt", str(receipt), "--done-evidence", "checked",
    ]) != 0
