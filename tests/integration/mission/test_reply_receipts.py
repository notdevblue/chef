"""Direct replies produce reusable provenance without implicit approval."""

import json

from tests.integration.mission.test_unified_cli import project, run


def test_direct_reply_derives_id_and_returns_current_record(project):
    root, folder = project
    draft = run(root, "question", "template", "--kind", "design", "--id", "confirm-A2")
    assert run(root, "question", "publish", "--input", "-", input=json.loads(draft.stdout)).returncode == 0
    path = folder / "questions/confirm-A2.json"
    before = json.loads(path.read_bytes())
    args = ("question", "answer", "confirm-A2.md", "--text", "Choose blue, keeping the existing scope.",
            "--select", "color", "blue", "Blue", "--expect-revision", "1", "--json")
    result = run(root, *args)
    assert result.returncode == 0, result.stderr
    receipt = json.loads(result.stdout)
    after = json.loads(path.read_bytes())
    assert receipt["replyId"] == after["answers"][0]["id"]
    assert receipt["approval"] == before["approval"] == after["approval"]
    replay = run(root, *args)
    assert replay.returncode == 0 and json.loads(replay.stdout) == receipt
    assert json.loads(path.read_bytes()) == after
