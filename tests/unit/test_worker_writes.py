"""Worker write scope, scratch space, and durable evidence."""

import json
from pathlib import Path

from chef.mission import spec
from chef.workers import context


def worker(tmp_path, role="dev-small", files=None):
    scratch = tmp_path / "scratch"
    evidence = tmp_path / "state/garden/workers/evidence/U1"
    scratch.mkdir()
    evidence.mkdir(parents=True)
    return {
        "phase": "work", "role": role, "backend": "codex", "cwd": str(tmp_path),
        "scratch": str(scratch), "evidence": str(evidence),
        "owner": {"session": "owner", "runtime": "codex", "state": str(tmp_path / "state"),
                  "mission": "garden", "unit": "U1", "files": files or ["assigned.txt"]},
    }


def payload(data, tool, **inputs):
    return {"han_worker": data, "cwd": data["cwd"], "tool_name": tool, "tool_input": inputs}


def test_sink_redirects_are_not_worker_writes(tmp_path):
    data = worker(tmp_path, role="researcher", files=[])
    command = "cd /d/Projects/garden 2>/dev/null; pwd; echo 'a > b'"
    assert context.denial(payload(data, "Bash", command=command)) == ""
    denied = context.denial(payload(data, "Bash", command="echo hi > notes.txt"))
    assert denied and str(data["scratch"]) in denied
    scratch_write = f"echo hi > {Path(data['scratch']) / 'args.txt'}"
    assert context.denial(payload(data, "Bash", command=scratch_write)) == ""
    evidence_write = f"echo hi > {Path(data['evidence']) / 'note.txt'}"
    assert context.denial(payload(data, "Bash", command=evidence_write))


def test_dev_shell_and_write_share_assigned_scratch_and_evidence_scope(tmp_path):
    data = worker(tmp_path)
    (tmp_path / "assigned.txt").write_text("ok\n", encoding="utf-8")
    assert context.denial(payload(data, "Write", file_path="assigned.txt")) == ""
    assert context.denial(payload(data, "Bash", command="echo hi > assigned.txt")) == ""
    assert context.denial(payload(data, "Write", file_path="other.txt"))
    assert context.denial(payload(data, "Bash", command="echo hi > other.txt"))
    scratch = str(Path(data["scratch"]) / "tmp.py")
    evidence = str(Path(data["evidence"]) / "artifact.txt")
    assert context.denial(payload(data, "Write", file_path=scratch)) == ""
    assert context.denial(payload(data, "Write", file_path=evidence)) == ""
    assert context.denial(payload(data, "Bash", command=f"echo hi > {scratch}")) == ""
    assert context.denial(payload(data, "Bash", command=f"echo hi > {evidence}")) == ""


def test_scratch_is_removed_on_settle_and_evidence_remains(tmp_path):
    data = {"owner": {"state": str(tmp_path / "state"), "mission": "garden", "unit": "U1"}}
    context.prepare_workspace(data, tmp_path / "attempt")
    scratch, evidence = Path(data["scratch"]), Path(data["evidence"])
    (scratch / "tmp.txt").write_text("temp\n", encoding="utf-8")
    (evidence / "keep.txt").write_text("keep\n", encoding="utf-8")
    env = context.workspace_env(data)
    assert env["CHEF_WORKER_SCRATCH"] == str(scratch)
    assert env["CHEF_WORKER_EVIDENCE"] == str(evidence)
    context.clean_scratch(data)
    assert not scratch.exists()
    assert (evidence / "keep.txt").read_text(encoding="utf-8") == "keep\n"


def test_fixed_prompt_names_scratch_and_evidence_variables(tmp_path):
    folder = tmp_path / "state/garden"
    folder.mkdir(parents=True)
    adapter = tmp_path / ".codex/orchestrator"
    adapter.mkdir(parents=True)
    (adapter / "adapter.json").write_text("{}", encoding="utf-8")
    request = {"project": str(tmp_path), "unit": "U1", "role": "researcher", "prompt": "Count fruit."}
    owner = {"runtime": "codex", "state": str(tmp_path / "state"), "mission": "garden",
             "brief": {"goal": "Count ripe apples", "done": "A written count", "human": "-"}}
    spec.assemble(request, owner, {"verify": {"coordinatorChecks": [
        {"grade": "lint", "commands": [{"argv": ["python", "crate_lint.py"]}]}]}})
    prompt = request["prompt"]
    assert "Count ripe apples" in prompt and "A written count" in prompt
    assert "python crate_lint.py" in prompt
    assert "CHEF_WORKER_SCRATCH" in prompt and "CHEF_WORKER_EVIDENCE" in prompt
    assert request["scratch"] in prompt and request["evidence"] in prompt
    assert Path(request["scratch"]).is_absolute() and Path(request["evidence"]).is_absolute()
    other = {"project": str(tmp_path), "unit": "U3", "role": "researcher", "prompt": "Count fruit."}
    spec.assemble(other, {"runtime": "codex", "state": str(tmp_path / "state"), "mission": "garden",
                          "brief": owner["brief"]}, {})
    assert Path(request["evidence"]).name == "U1" and Path(other["evidence"]).name == "U3"
    launched = context.prepare_workspace(
        {"owner": {"scratch": request["scratch"], "evidence": request["evidence"], "unit": "U1"}},
        tmp_path / "attempt")
    env = context.workspace_env(launched)
    assert env["CHEF_WORKER_SCRATCH"] == request["scratch"]
    assert env["CHEF_WORKER_EVIDENCE"] == request["evidence"]
    assert request["scratch"] != other["scratch"]


def test_identical_scope_denial_is_counted_after_the_hint(tmp_path):
    data = worker(tmp_path)
    data.update(contextPath=str(tmp_path / "context.json"), durablePath=str(tmp_path))
    denied = context.denial(payload(data, "Write", file_path="other.txt"))
    assert denied and str(data["scratch"]) in denied
    context.acknowledge(payload(data, "Write", file_path="other.txt"), denied)
    context.acknowledge(payload(data, "Write", file_path="other.txt"), denied)
    blocked = json.loads((tmp_path / "blocked.json").read_text(encoding="utf-8"))
    assert blocked["count"] == 2
    assert any(str(path).endswith("other.txt") for path in blocked["paths"])
