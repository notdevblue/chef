"""Verification input selection stays linear and rejects resolved control characters."""

import os
import sys
from pathlib import Path

import pytest

from chef.verification.contracts import VerificationError, file_hash
from chef.verification.plan import command_runtime
from chef.verification.inputs import (
    input_matcher,
    parse_input_entry,
    snapshot,
    step_inputs,
    validate_command_inputs,
)


def _files(root, count):
    root.mkdir()
    names = []
    for index in range(count):
        name = f"src/f{index}.txt"
        path = root / name
        path.parent.mkdir(exist_ok=True)
        path.write_text("x", encoding="utf-8")
        names.append(name)
    return names


def test_command_inputs_resolve_once_per_declaration(tmp_path, monkeypatch):
    root = tmp_path / "project"
    names = _files(root, 30)
    plan = {"inputs": ["src"], "commands": [{"inputs": names}, {"inputs": names}]}
    calls = {"count": 0}
    original = Path.resolve

    def counting(self, *args, **kwargs):
        calls["count"] += 1
        return original(self, *args, **kwargs)

    monkeypatch.setattr(Path, "resolve", counting)
    files = snapshot(root, plan["inputs"])
    calls["count"] = 0
    validate_command_inputs(root, plan, files, require_matches=True)
    assert calls["count"] < len(names) + 8
    outside = tmp_path / "other.txt"
    outside.write_text("z", encoding="utf-8")
    plan["commands"] = [{"inputs": ["../other.txt"]}]
    with pytest.raises(VerificationError):
        validate_command_inputs(root, plan, files, require_matches=True)
    before = {name: "hash" for name in names}
    before["src/nested/extra.txt"] = "hash"
    selected = step_inputs(root, {"inputs": ["src/f0.txt", "src/f1.txt", "src/nested"]}, before)
    oracle = {}
    for key, value in before.items():
        if any(input_matcher(*parse_input_entry(root, item))(key) for item in ("src/f0.txt", "src/f1.txt", "src/nested")):
            oracle[key] = value
    assert selected == oracle == {"src/f0.txt": "hash", "src/f1.txt": "hash", "src/nested/extra.txt": "hash"}
    if os.name == "nt":
        # A coordinator check names the python a worker ran: this interpreter's folder comes first.
        other = tmp_path / "bin"
        other.mkdir()
        (other / "python.exe").write_bytes(b"other")
        monkeypatch.setenv("PATH", str(other))
        resolved = command_runtime(str(root), {"argv": ["python", "-V"]})["executable"]
        assert Path(resolved).parent == Path(sys.executable).absolute().parent
    else:
        from chef.infrastructure.python import python_environment
        parent = command_runtime(str(root), {"argv": ["python3", "-V"]})
        monkeypatch.setenv("PATH", python_environment()["PATH"])
        assert command_runtime(str(root), {"argv": ["python3", "-V"]}) == parent


def test_snapshot_rejects_control_characters_on_resolved_paths(tmp_path):
    root = tmp_path / "project"
    root.mkdir()
    ok = root / "ok.txt"
    ok.write_text("ok", encoding="utf-8")
    target = root / "bad\x7f.txt"
    target.write_text("x", encoding="utf-8")
    (root / "link").symlink_to(target.name)
    with pytest.raises(VerificationError):
        snapshot(root, ["link"])
    assert snapshot(root, ["ok.txt"]) == {"ok.txt": file_hash(ok)}
    dirty = tmp_path / "dir\x7f"
    dirty.mkdir()
    (dirty / "ok.txt").write_text("ok", encoding="utf-8")
    with pytest.raises(VerificationError):
        snapshot(dirty, ["ok.txt"])
