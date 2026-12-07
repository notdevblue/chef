import json

import pytest

from chef.infrastructure import user_config
from chef.locations import PLUGIN_ROOT
from chef.roles import projection
from chef.workers import backends, role_settings


@pytest.mark.parametrize(("runtime", "template", "effort"), [
    ("codex", "codex/agents/chef-dev-medium.toml", "xhigh"),
    ("claude", "agents/dev-medium-long.md", "max"),
    ("grok", "grok/agents/dev-medium.md", "medium"),
])
def test_project_extension_uses_global_settings_without_replacing_role_body(tmp_path, monkeypatch, runtime, template, effort):
    config = tmp_path / "config.json"
    monkeypatch.setattr(user_config, "path", lambda: config)
    initial = projection.snapshot()
    assert initial.source_bytes is None and not config.exists()

    data = role_settings.initial_config()
    data["workers"]["roles"]["dev-medium"][runtime] = {
        "model": "alternate-model", "effort": effort,
        "stages": {"followup": {"model": "followup-model"}},
    }
    raw = json.dumps(data).encode("utf-8")
    config.write_bytes(raw)
    saved = projection.snapshot()
    source = (PLUGIN_ROOT / template).read_text(encoding="utf-8")
    if runtime == "codex":
        source = source.replace('name = "chef:dev-medium"', 'name = "sample-builder"')
        source = source.replace("description = ", '# The word developer_instructions is not an assignment.\\n' + "description = ", 1)
    base = "chef:dev-medium-long" if runtime == "claude" else "chef:dev-medium"
    logical = projection.logical_role(runtime, base)
    assert logical == "dev-medium"
    result = projection.project(runtime, logical, source, prepared=saved.layers)
    expected = {"model": "alternate-model", "effort": effort,
                "instructions": backends.parse_definition(runtime, source)["instructions"]}
    assert backends.parse_definition(runtime, result) == expected
    if runtime == "claude":
        assert "cacheTtl: 1h" in result
    followup = projection.project(runtime, logical, source, prepared=saved.layers, stage="followup")
    assert backends.parse_definition(runtime, followup)["model"] == "followup-model"
    assert saved.source_bytes == config.read_bytes() == raw
    with pytest.raises(ValueError, match="Chef base role"):
        projection.logical_role(runtime, "sample-builder")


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
