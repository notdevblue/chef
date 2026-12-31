from chef.locations import PLUGIN_ROOT
from chef.workers import backends, role_settings


def test_session_default_stays_native_and_any_other_value_uses_the_same_cli(tmp_path, monkeypatch):
    source = (PLUGIN_ROOT / "codex/agents/chef-dev-medium.toml").read_text(encoding="utf-8")
    source = source.replace('name = "chef:dev-medium"', 'name = "sample-builder"')
    source = source.replace("Inlined project rules take precedence over existing code precedent and must be followed.",
                            "Follow PROJECT-RULES.md.", 1)
    path = tmp_path / "sample-builder.toml"
    path.write_text(source, encoding="utf-8")
    role = "dev-medium"
    original_auth = backends.auth
    monkeypatch.setattr(backends, "auth", lambda *args, **kwargs: "codex")

    def candidate(model, effort):
        settings = role_settings.initial_config()["workers"]
        settings["roles"][role]["codex"] = {"model": model, "effort": effort}
        prepared = [("global", settings)]
        adapter = {
            "roles": {"implement": "sample-builder"},
            "workers": {
                "roleDefinitions": {"codex": {"sample-builder": str(path)}},
                "resolvedRoleSettings": {"codex": role_settings.resolve("codex", role, prepared=prepared)},
            },
        }
        found, = backends.candidates(adapter, str(tmp_path), role, native="codex",
                                     host_tools=("Read",), allowed_runtimes=("codex",))
        assert found["available"], found.get("error")
        assert (found["model"], found["effort"]) == (model, effort)
        assert "nativeSyncRequired" not in found and "executionReason" not in found
        return found

    native = candidate("inherit", "inherit")
    assert native.get("native", True) is True and native["tools"] == ["Read"]
    pinned = candidate("alternate-model", "xhigh")
    assert pinned["native"] is False and pinned["tools"] != ["Read"]
    settings = role_settings.initial_config()["workers"]
    settings["roles"][role]["codex"] = {"model": "alternate-model", "effort": "xhigh"}
    prepared = [("global", settings)]
    adapter = {
        "roles": {"implement": "sample-builder"},
        "workers": {
            "roleDefinitions": {"codex": {"sample-builder": str(path)}},
            "resolvedRoleSettings": {"codex": role_settings.resolve("codex", role, prepared=prepared)},
        },
    }
    worker = backends.bindings.settings(adapter, tmp_path, runtimes=("codex",))
    external = backends.role_config("codex", role, worker)
    argv = backends.command("codex", "codex", role, external, str(tmp_path), tmp_path, worker)
    assert argv[argv.index("--model") + 1] == "alternate-model"
    assert 'model_reasoning_effort="xhigh"' in argv
    assert any("PROJECT-RULES.md" in arg for arg in argv)
    from chef.infrastructure import user_config
    monkeypatch.setattr(user_config, "path", lambda: tmp_path / "home/config.json")
    calls = []
    monkeypatch.setattr(backends.shutil, "which", lambda name: "codex")
    monkeypatch.setattr(backends.process, "run", lambda *args, **kwargs: calls.append(args) or type("R", (), {
        "returncode": 0, "stdout": "Logged in using ChatGPT", "stderr": ""})())
    monkeypatch.setattr(backends, "extra_arguments", lambda *_args, **_kwargs: [])
    monkeypatch.setattr(backends, "auth", original_auth)
    home = tmp_path / "codex-home"
    home.mkdir()

    def profile(**extra):
        return {"activeProfile": {"runtime": "codex", "profileDir": str(home), "priority": 100, **extra}}

    first = profile()
    assert backends.auth("codex", str(tmp_path), first) == "codex"
    observed = first["activeProfile"]["accountKey"]
    second = profile()
    assert backends.auth("codex", str(tmp_path), second) == "codex" and len(calls) == 1
    assert second["activeProfile"]["accountKey"] == observed
    try:
        backends.auth("codex", str(tmp_path), profile(accountKey="0" * 64))
    except backends.AccountChanged:
        pass
    else:
        raise AssertionError("pre-set accountKey must still detect AccountChanged")
    cache = next((tmp_path / "home/auth-cache").glob("auth-*.json"))
    blob = cache.read_text(encoding="utf-8").lower()
    assert "token" not in blob and "accountkey" not in blob
