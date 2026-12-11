import json

import pytest

from chef.infrastructure import user_config
from chef.locations import PLUGIN_ROOT
from chef.roles import projection
from chef.workers import backends, role_settings

def test_project_alias_uses_one_policy_for_native_and_guarded_cli(tmp_path, monkeypatch):
    source = (PLUGIN_ROOT / "codex/agents/chef-dev-medium.toml").read_text(encoding="utf-8")
    source = source.replace('name = "chef:dev-medium"', 'name = "sample-builder"')
    source = source.replace("AGENTS.md", "PROJECT-RULES.md", 1)
    settings = role_settings.initial_config()["workers"]
    settings["roles"]["dev-medium"]["codex"] = {"model": "alternate-model", "effort": "xhigh"}
    prepared = [("global", settings)]
    path = tmp_path / "sample-builder.toml"
    path.write_text(source, encoding="utf-8")
    role = "dev-medium"
    adapter = {
        "roles": {"implement": "sample-builder"},
        "workers": {
            "roleDefinitions": {"codex": {"sample-builder": str(path)}},
            "resolvedRoleSettings": {"codex": role_settings.resolve("codex", role, prepared=prepared)},
        },
    }
    monkeypatch.setattr(backends, "auth", lambda *args, **kwargs: "codex")

    def candidate(native):
        found, = backends.candidates(adapter, str(tmp_path), role, native=native,
                                     host_tools=("Read",), allowed_runtimes=("codex",))
        assert found["available"], found.get("error")
        assert (found["model"], found["effort"]) == ("alternate-model", "xhigh")
        return found

    assert candidate("codex")["nativeSyncRequired"]
    path.write_text(projection.project("codex", role, source, prepared=prepared), encoding="utf-8")
    fresh = candidate("codex")
    assert not fresh.get("nativeSyncRequired")
    worker = backends.bindings.settings(adapter, tmp_path, runtimes=("codex",))
    external = backends.role_config("codex", role, worker)
    argv = backends.command("codex", "codex", role, external, str(tmp_path), tmp_path, worker)
    assert argv[argv.index("--model") + 1] == "alternate-model"
    assert 'model_reasoning_effort="xhigh"' in argv
    assert any("PROJECT-RULES.md" in arg for arg in argv)
    adapter["workers"]["nativeReloadRequired"] = True
    assert candidate("codex")["nativeSyncRequired"]  # Writing disk does not reload an open host.
