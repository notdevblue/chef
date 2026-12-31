"""Cross-runtime dispatch refuses a different Chef install before the worker starts."""

import json
import os
from pathlib import Path
from types import SimpleNamespace

import pytest

from chef.workers import backends, cli, context, releases


def test_same_runtime_skips_the_install_comparison(monkeypatch):
    def fail(*args, **kwargs):
        raise AssertionError("install lookup")

    monkeypatch.setattr(releases, "install_of", fail)
    releases.require_compatible("grok", "grok", ".", {})
    releases.require_compatible("", "grok", ".", {})


def test_dispatch_refuses_a_different_target_install(tmp_path, monkeypatch):
    workspace = tmp_path / "project"
    state = workspace / "state"
    state.mkdir(parents=True)
    (state / "ACTIVE").write_text("{}", encoding="utf-8")
    monkeypatch.setattr(backends, "auth", lambda *_args: "grok")
    monkeypatch.setattr(backends, "role_config", lambda *_args: {
        "instructions": "Read the orchard handbook.", "model": "inherit", "effort": "inherit"})
    monkeypatch.setattr(releases, "install_of", lambda *_args, **_kwargs: {
        "root": str(tmp_path / "other"), "version": "0.0.1"})
    calls = []
    monkeypatch.setattr(backends.process, "run", lambda *args, **kwargs: calls.append(args))
    owner = {"runtime": "claude", "session": "owner", "mission": "fixture", "state": str(state)}
    with pytest.raises(releases.InstallMismatch) as caught:
        backends.run("grok", "researcher", "Count the fruit.", cwd=str(workspace), owner=owner,
                     context_dir=tmp_path / "attempt")
    assert calls == []
    assert caught.value.owner_runtime == "claude"
    assert caught.value.worker_runtime == "grok"
    assert caught.value.worker_version == "0.0.1"
    assert caught.value.owner_version == releases.manifest_version()


def test_recorded_install_mismatch_is_distinct_from_a_missing_session(tmp_path, monkeypatch):
    workspace = tmp_path / "project"
    state = workspace / "state"
    state.mkdir(parents=True)
    (state / "ACTIVE").write_text(json.dumps({"id": "fixture", "session": "owner", "runtime": "claude"}),
                                  encoding="utf-8")
    monkeypatch.setattr(backends, "auth", lambda *_args: "native")
    monkeypatch.setattr(backends, "role_config", lambda *_args: {
        "instructions": "Read the orchard handbook.", "model": "inherit", "effort": "inherit"})

    def reject(_argv, _prompt, *, env, **_kwargs):
        data = json.loads(Path(env[context.ENV]).read_text(encoding="utf-8"))
        (Path(data["contextPath"]).parent / releases.REJECTION_NAME).write_text(json.dumps({
            "code": "install_mismatch",
            "writerRuntime": "claude",
            "readerRuntime": "claude",
            "writerVersion": "9.9.9",
            "readerVersion": "0.0.2",
        }), encoding="utf-8")
        return SimpleNamespace(returncode=0, stdout="", stderr="")

    monkeypatch.setattr(backends.process, "run", reject)
    owner = {"runtime": "claude", "session": "owner", "mission": "fixture", "state": str(state)}
    with pytest.raises(releases.InstallMismatch) as caught:
        backends.run("claude", "researcher", "Count the fruit.", cwd=str(workspace), owner=owner,
                     context_dir=tmp_path / "attempt")
    assert caught.value.owner_version == "9.9.9"
    assert caught.value.worker_version == "0.0.2"
    assert caught.value.owner_runtime == "claude"


def test_worker_context_records_a_different_installation(tmp_path, monkeypatch):
    path = tmp_path / "context.json"
    payload = {
        "schema": 1, "pid": os.getpid(), "digest": "0" * 64, "backend": "grok",
        "release": "9.9.9", "contextPath": str(path), "owner": {"runtime": "claude"},
    }
    path.write_text(json.dumps(payload), encoding="utf-8")
    monkeypatch.setenv(context.ENV, str(path))
    with pytest.raises(releases.InstallMismatch) as caught:
        context.read()
    saved = json.loads((tmp_path / releases.REJECTION_NAME).read_text(encoding="utf-8"))
    assert saved["code"] == "install_mismatch"
    assert saved["readerVersion"] == releases.manifest_version()
    assert caught.value.owner_runtime == "claude"
    assert caught.value.owner_version == "9.9.9"
    assert caught.value.worker_runtime == "grok"
    assert caught.value.worker_version == releases.manifest_version()


def test_cross_runtime_compare_uses_the_host_inventory(tmp_path, monkeypatch):
    from chef.cli import onboard
    from chef.infrastructure import native_inventory
    from chef.locations import PLUGIN_ROOT

    other = tmp_path / "installed"
    (other / ".grok-plugin").mkdir(parents=True)
    (other / ".grok-plugin" / "plugin.json").write_text(json.dumps({"version": "0.0.9"}), encoding="utf-8")
    (other / "chef").mkdir()
    (other / "chef" / "marker.py").write_text("marker = 1\n", encoding="utf-8")
    listed = [{"name": "chef", "marketplace": "chef", "path": str(other), "enabled": True, "version": "0.0.9"}]
    inspected = {"plugins": [{"name": "chef", "path": str(other), "enabled": True}]}
    monkeypatch.setattr(releases.shutil, "which", lambda *_args, **_kwargs: "grok")
    monkeypatch.setattr(native_inventory, "native_json", lambda *_args, **_kwargs: inspected)
    monkeypatch.setattr(onboard, "read_host_json", lambda *_args: listed)
    with pytest.raises(releases.InstallMismatch) as caught:
        releases.require_compatible("claude", "grok", str(tmp_path), {})
    assert caught.value.worker_version == "0.0.9"
    assert caught.value.owner_runtime == "claude"
    assert caught.value.worker_runtime == "grok"

    matching = {"plugins": [{"name": "chef", "path": str(PLUGIN_ROOT), "enabled": True}]}
    monkeypatch.setattr(native_inventory, "native_json", lambda *_args, **_kwargs: matching)
    monkeypatch.setattr(onboard, "read_host_json", lambda *_args: [
        {"name": "chef", "marketplace": "chef", "path": str(PLUGIN_ROOT), "enabled": True}])
    releases._INSTALLS.clear()
    releases.require_compatible("claude", "grok", str(tmp_path), {})
    monkeypatch.setenv("GROK_HOME", str(tmp_path / "grok-home"))
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(tmp_path / "claude-home"))
    env = backends.environment("grok", str(tmp_path))
    assert "GROK_HOME" in env and "CLAUDE_CONFIG_DIR" not in env and env["CHEF_PLUGIN_ROOT"]
    missing = tmp_path / "empty-install"
    missing.mkdir()
    monkeypatch.setattr(releases, "PLUGIN_ROOT", missing)
    with pytest.raises(ValueError):
        releases.require_compatible("grok", "grok", str(tmp_path), {})
    bulky = {"before": {f"file-{index}.txt": "a" * 64 for index in range(40)},
             "after": {}, "files": {}, "ok": False, "error": "worker stopped", "errorCode": "worker_failed"}
    result_path = tmp_path / "result.json"
    saved = cli.public_result(bulky, result_path)
    assert next(iter(saved)) in ("ok", "errorCode", "error") and "before" not in saved and Path(saved["snapshotFile"]).is_file()
