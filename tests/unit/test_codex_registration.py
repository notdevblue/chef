"""First-install Codex registration adds missing roles and never overwrites user files."""

import json
import os
from pathlib import Path

import pytest

from chef.infrastructure import user_config
from chef.workers import backends, codex_registration, config_cli, role_settings

@pytest.fixture(autouse=True)
def isolated(monkeypatch, tmp_path):
    monkeypatch.setattr(user_config, "path", lambda: tmp_path / "preferences.json")
    monkeypatch.setenv("CODEX_HOME", str(tmp_path / "codex"))

def agents():
    return Path(os.environ["CODEX_HOME"]) / "agents"

def names():
    return ["chef-" + role + ".toml" for role in role_settings.ROLES]

def test_register_adds_all_roles_with_effective_settings_then_is_idempotent():
    user_config.path().write_text(json.dumps({"workers": {"codexRoles": {"dev-small": {"model": "preferred-model"}}}}),
                                  encoding="utf-8")
    result = codex_registration.register()
    assert len(result["added"]) == len(names()) and not result["conflicts"] and result["reloadRequired"]
    assert "Restart" in result["instruction"]
    registered = (agents() / "chef-dev-small.toml").read_text(encoding="utf-8")
    assert "model" not in registered.split("developer_instructions", 1)[0]
    assert backends.read_definition("codex", agents() / "chef-dev-small.toml")["model"] == ""
    assert not [path for path in agents().iterdir() if path.name.endswith(".tmp")]
    shown = config_cli.inspect("codex", "dev-small")["roles"]["codex"]["dev-small"]
    assert shown["nativeRegistration"] == "registered" and not shown["nativeRegistrationRequired"]
    again = codex_registration.register()
    assert not again["added"] and len(again["existing"]) == len(names()) and not again["reloadRequired"]

def test_symlinks_and_non_files_are_conflicts_and_never_followed(tmp_path):
    agents().mkdir(parents=True)
    outside = tmp_path / "outside.toml"
    outside.write_text("keep", encoding="utf-8")
    (agents() / "chef-dev-small.toml").symlink_to(outside)
    (agents() / "chef-verifier.toml").mkdir()
    (agents() / "alternate.toml").write_text('name = "chef:researcher"')
    (agents() / "chef-dev-medium.toml").write_text('name = "wrong"')
    result = codex_registration.register()
    assert {Path(row["path"]).name for row in result["conflicts"]} == {
        "chef-dev-small.toml", "chef-verifier.toml", "chef-dev-medium.toml", "chef-researcher.toml"}
    assert outside.read_text(encoding="utf-8") == "keep"
    assert len(result["added"]) == len(names()) - 4
    assert config_cli.main(["register-native", "--runtime", "codex"]) == 1

def test_concurrent_creation_is_not_overwritten(monkeypatch):
    original = codex_registration.create_exclusive

    def racing(target, text):
        if target.name == "chef-dev-small.toml":
            target.write_text("raced", encoding="utf-8")
        original(target, text)

    monkeypatch.setattr(codex_registration, "create_exclusive", racing)
    result = codex_registration.register()
    assert (agents() / "chef-dev-small.toml").read_text(encoding="utf-8") == "raced"
    assert [Path(row["path"]).name for row in result["conflicts"]] == ["chef-dev-small.toml"]

def test_main_rejects_worker_control_read():
    from chef.workers.verification import UNIFIED, control_read

    assert not control_read(UNIFIED, ["config", "register-native", "--runtime", "codex"])
