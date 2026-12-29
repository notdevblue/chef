"""Service boundaries reject conflicts before a worker starts."""
import json
import subprocess
import time

import pytest

from chef.cli import doctor
from chef.guards import subagents
from chef.infrastructure import user_config
from chef.runtimes import accounts
from chef.workers import backends, cli, config_cli, dispatch, policy, profiles, role_settings, routing
from chef.workers.store import Store
from types import SimpleNamespace

@pytest.fixture
def preferences(tmp_path, monkeypatch):
    path = tmp_path / "preferences.json"
    monkeypatch.setattr(policy.user_config, "path", lambda: path)

    def write(workers):
        path.write_text(json.dumps({"workers": workers}), encoding="utf-8")

    return write

def test_role_pin_limits_only_that_role(preferences):
    preferences({"roleRouting": {"dev-medium": {"runtime": "claude"}}})
    assert policy.resolve({}, {}, owner_runtime="codex", role="dev-medium")["allowedRuntimes"] == ["claude"]
    assert policy.resolve({}, {}, owner_runtime="codex", role="researcher")["allowedRuntimes"] == list(policy.RUNTIMES)

def _blank_roles():
    return {role: {runtime: {"model": "m", "effort": "low"}
                   for runtime in role_settings.RUNTIMES} for role in role_settings.ROLES}

def _prepared(role="dev-small", **overrides):
    roles = _blank_roles()
    for runtime, fields in overrides.items():
        roles[role][runtime].update(fields)
    return [("global", {"roles": roles})]

def _policy(prepared, request=None, settings=None, role="dev-small"):
    resolved = policy.resolve(request or {}, settings or {}, owner_runtime="claude", role=role,
                              global_workers=prepared[0][1])
    return role_settings.enabled_policy(resolved, role, prepared, "initial")

def _service(runtime, role_priority=100, *, available=True, profile=None, account_priority=100):
    row = {"runtime": runtime, "available": available, "roles": ["dev-small"], "tools": [],
           "rolePriority": role_priority}
    if profile:
        row.update(profile=profile, priority=account_priority, accountKey=profile)
    if not available:
        row.update(unavailableReason="observed account rate-limit backoff", retryAfter=40)
    return row

def test_disabled_runtimes_drop_out_without_changing_other_roles():
    prepared = _prepared(claude={"enabled": False}, codex={"enabled": False})
    constrained, table = _policy(prepared)
    assert constrained["allowedRuntimes"] == ["grok"]
    assert table["claude"]["enabled"] is False and table["grok"]["priority"] == 100
    researcher, _ = _policy(prepared, role="researcher")
    assert researcher["allowedRuntimes"] == list(policy.RUNTIMES)

def test_disabled_pin_or_mode_conflicts_and_an_enabled_pin_ignores_priority():
    with pytest.raises(role_settings.RoutingError) as caught:
        _policy(_prepared(**{runtime: {"enabled": False} for runtime in role_settings.RUNTIMES}))
    assert caught.value.code == "routing_invalid"
    with pytest.raises(role_settings.RoutingError) as caught:
        _policy(_prepared(codex={"enabled": False}), settings={"roleRouting": {"dev-small": {"runtime": "codex"}}})
    assert caught.value.code == "routing_conflict"
    with pytest.raises(role_settings.RoutingError) as caught:
        _policy(_prepared(claude={"enabled": False}), request={"mode": "claude"})
    assert caught.value.code == "routing_conflict"
    constrained, _ = _policy(_prepared(grok={"priority": 10}),
                             settings={"roleRouting": {"dev-small": {"runtime": "codex"}}})
    assert constrained["allowedRuntimes"] == ["codex"]

def test_smaller_role_priority_wins_until_that_tier_is_unavailable():
    chosen = routing.select([_service("claude", 100), _service("grok", 10), _service("codex", 100)],
                            role="dev-small")
    assert chosen["runtime"] == "grok"
    fallen = routing.select([
        _service("grok", 10, available=False), _service("codex", 100), _service("claude", 1, available=False),
    ], role="dev-small")
    assert fallen["runtime"] == "codex"
    continued = routing.select(
        [_service("grok", 10, profile="grok"), _service("codex", 100, profile="codex")],
        role="dev-small", previous={"runtime": "codex", "profile": "codex", "accountKey": "codex"})
    assert continued["runtime"] == "codex" and continued["fresh"] is False

def test_route_keeps_account_priority_beside_role_priority(tmp_path, monkeypatch, capsys):
    store = Store(tmp_path / "workers")
    request = {"project": str(tmp_path), "mission": "m", "unit": "U", "role": "dev-small",
               "inputDigest": "digest", "ownerRuntime": "claude", "ownerSession": "owner"}
    job = store.reserve(request, [
        _service("grok", 10, profile="later", account_priority=7),
        _service("grok", 10, profile="sooner", account_priority=3),
    ])
    assert job["route"]["profile"] == "sooner"
    assert job["route"]["priority"] == 3 and job["route"]["rolePriority"] == 10
    with pytest.raises(role_settings.RoutingError) as caught:
        store.reserve({**request, "unit": "limited"}, [_service(runtime, available=False)
                                                       for runtime in role_settings.RUNTIMES])
    assert caught.value.code == "rate_limited" and caught.value.retry_after == 40
    started = time.time()
    expiries = [store.note_rate_limit(runtime, {"errorCode": "rate_limited"})["retryAfter"]
                for runtime in ("claude", "grok")]
    assert all(started + 59 <= expiry <= time.time() + 61 for expiry in expiries)
    store.note_rate_limit("claude", {"errorCode": "rate_limited"}, profile="ladder")
    doubled = store.note_rate_limit("claude", {"errorCode": "rate_limited"}, profile="ladder")["retryAfter"]
    assert started + 119 <= doubled <= time.time() + 121
    quota_at = store.note_rate_limit("grok", {"errorCode": "rate_limited", "kind": "quota"}, profile="quota")["retryAfter"]
    assert started + routing.RATE_LIMIT_COOLDOWN - 1 <= quota_at <= time.time() + routing.RATE_LIMIT_COOLDOWN
    delayed = store.note_rate_limit("claude", {"errorCode": "rate_limited", "retryAfter": 42}, profile="orchard")
    assert started + 41 <= delayed["retryAfter"] <= time.time() + 43
    parsed = backends.parse_result("codex", subprocess.CompletedProcess(
        [], 1, json.dumps({"type": "turn.failed", "error": {
            "code": "usage_limit_reached", "retry_after_seconds": 42}}), ""), "dev-small")
    bare = backends.parse_result("codex", subprocess.CompletedProcess(
        [], 1, json.dumps({"type": "turn.failed", "error": {"code": "usage_limit_reached"}}), ""), "dev-small")
    transient = backends.parse_result("codex", subprocess.CompletedProcess(
        [], 1, json.dumps({"type": "turn.failed", "error": {"code": "rate_limit_exceeded"}}), ""), "dev-small")
    assert parsed.get("retryAfter") == 42 and parsed.get("kind") == bare.get("kind") == "quota"
    assert "retryAfter" not in bare and transient.get("kind") == "transient"
    missing = {"runtime": "codex", "available": False, "roles": ["dev-small"], "tools": [],
               "error": "codex CLI is not on PATH", "rolePriority": 100}
    with pytest.raises(role_settings.RoutingError) as mixed:
        store.reserve({**request, "unit": "mixed"}, [_service("claude"), _service("grok"), missing])
    assert mixed.value.code == "rate_limited" and mixed.value.retry_after == min(expiries)
    assert mixed.value.unavailable == [{"runtime": "codex", "reason": "codex CLI is not on PATH"}]
    expiries.append(store.note_rate_limit("codex", {"errorCode": "rate_limited"})["retryAfter"])
    with pytest.raises(role_settings.RoutingError) as health_limited:
        store.reserve({**request, "unit": "health"}, [_service(runtime) for runtime in role_settings.RUNTIMES])
    assert health_limited.value.code == "rate_limited" and health_limited.value.retry_after == min(expiries)
    assert health_limited.value.unavailable is None
    profile_at = store.note_rate_limit("grok", {"errorCode": "rate_limited"}, profile="grove")["retryAfter"]
    with pytest.raises(role_settings.RoutingError) as profiled:
        store.reserve({**request, "unit": "profiled"}, [_service("grok", profile="grove")])
    assert profiled.value.code == "rate_limited" and profiled.value.retry_after == profile_at
    source_error = "read-only source changed: /fictional/notes.txt"
    blocked = [{"runtime": runtime, "available": False, "roles": ["dev-small"], "tools": [],
                "error": source_error, "rolePriority": 100} for runtime in role_settings.RUNTIMES]
    with pytest.raises(ValueError, match="no available worker") as hidden:
        store.reserve({**request, "unit": "sources"}, blocked)
    reported = cli.error_payload(hidden.value)
    assert reported["errorCode"] == "worker_unavailable"
    assert {row["reason"] for row in reported["unavailable"]} == {source_error}
    with pytest.raises(ValueError, match="original worker profile is unavailable") as retry:
        profiles.continue_candidate([{**blocked[0], "runtime": "grok", "profile": "grove"}],
                                    {"runtime": "grok", "profile": "grove"})
    assert cli.error_payload(retry.value)["unavailable"] == [
        {"runtime": "grok", "profile": "grove", "reason": source_error}]

    def deny(_argv):
        raise role_settings.RoutingError("rate_limited", min(expiries), mixed.value.unavailable)

    monkeypatch.setattr(dispatch, "execute", deny)
    assert dispatch.main(["U9", "--role", "dev-small"]) == 1
    reported = json.loads(capsys.readouterr().out)
    assert reported["errorCode"] == "rate_limited" and reported["retryAfter"] == min(expiries)
    assert reported["unavailable"][0]["runtime"] == "codex"
    home = tmp_path / "claude-home"
    home.mkdir()
    alias = str(home / ".." / home.name)
    assert accounts.same_profile_dir(alias, str(home))
    current = {"runtime": "claude", "profile": "claude", "available": True, "accountKey": "now",
               "binding": {"profileDir": str(home.resolve())}}
    prior = {"runtime": "claude", "profile": "claude", "accountKey": "then",
             "binding": {"profileDir": alias}}
    assert profiles.continue_candidate([current], prior)["accountKey"] == "now"
    owner = cli._dispatch_options(SimpleNamespace(mode=None, profile=None, allowed_profile=None, stage=None),
                                  {"ownerRuntime": "grok"})
    pinned = cli._dispatch_options(SimpleNamespace(mode="grok", profile=None, allowed_profile=None, stage=None),
                                   {"ownerRuntime": "claude"})
    assert "mode" not in owner and pinned["mode"] == "grok"

def test_local_layer_overrides_one_key_and_a_lower_stage(tmp_path, monkeypatch):
    monkeypatch.setattr(user_config, "path", lambda: tmp_path / "config.json")
    config = role_settings.initial_config()
    config["workers"]["roles"]["dev-small"]["claude"]["stages"] = {"followup": {"priority": 10}}
    user_config.path().write_text(json.dumps(config), encoding="utf-8")
    folder = tmp_path / "project"
    folder.mkdir()
    adapter = folder / "adapter.json"
    local = folder / "local.json"
    adapter.write_text(json.dumps({"workers": {"roles": {"dev-small": {"claude": {"priority": 50}}}}}), encoding="utf-8")
    local.write_text(json.dumps({"workers": {"roles": {"dev-small": {
        "claude": {"enabled": False}, "grok": {"priority": 10}}}}}), encoding="utf-8")
    prepared = role_settings.layers(str(folder), runtime="claude", adapter_path=str(adapter))
    claude = role_settings.resolve("claude", "dev-small", stage="followup", prepared=prepared)
    grok = role_settings.resolve("grok", "dev-small", prepared=prepared)
    codex = role_settings.resolve("codex", "dev-small", prepared=prepared)
    assert claude["priority"] == 50 and claude["sources"]["priority"] == str(adapter)
    assert claude["enabled"] is False and claude["sources"]["enabled"] == str(local)
    assert claude["sources"]["model"] == str(user_config.path())
    assert grok["priority"] == 10 and grok["sources"]["priority"] == str(local)
    assert codex["sources"]["model"] == str(user_config.path()) and codex["sources"]["priority"] == "default"
    with pytest.raises(ValueError, match="only in"):
        role_settings.layers(str(folder), {"roles": {}}, runtime="claude", adapter_path=str(adapter))
    adapter.write_text(json.dumps({"workers": {"roles": {"dev-small": {"claude": {"model": "other"}}}}}), encoding="utf-8")
    with pytest.raises(role_settings.RoutingError) as caught:
        role_settings.layers(str(folder), runtime="claude", adapter_path=str(adapter))
    assert caught.value.code == "routing_invalid"

def test_native_spawn_refuses_a_disabled_host_only(tmp_path, monkeypatch):
    monkeypatch.setattr(user_config, "path", lambda: tmp_path / "config.json")
    config = role_settings.initial_config()
    config["workers"]["roles"]["dev-small"]["claude"]["enabled"] = False
    config["workers"]["roles"]["dev-small"]["grok"]["priority"] = 10
    user_config.path().write_text(json.dumps(config), encoding="utf-8")

    def spawn(runtime, name):
        tool = {"claude": "Agent", "codex": "spawn_agent", "grok": "spawn_subagent"}[runtime]
        key = "agent_type" if runtime == "codex" else "subagent_type"
        tool_input = {key: name, **({"model": "sonnet"} if runtime == "claude" else {})}
        return subagents.decide({"cwd": str(tmp_path), "han_runtime": runtime, "tool_name": tool,
                                 "tool_input": tool_input})

    small, longer = spawn("claude", "chef:dev-small"), spawn("claude", "chef:dev-small-long")
    command = dispatch.command(["dispatch", "UNIT", "--role", "dev-small"], "claude")
    assert all(item.code == "runtime_disabled" and "\n" not in item.deny and command in item.deny
               and item.deny != command and "dev-small" in item.deny and "outside a mission" not in item.deny
               and "'UNIT'" not in item.deny for item in (small, longer))
    specific = subagents.render_output(small)["hookSpecificOutput"]
    assert specific["errorCode"] == "runtime_disabled" and specific["permissionDecision"] == "deny"
    assert spawn("claude", "chef:researcher").deny == ""
    assert spawn("grok", "chef:dev-small").deny == ""
    assert spawn("codex", "general-purpose").deny == ""

    def grok_plain(name, model=None):
        tool_input = {"subagent_type": name, **({"model": model} if model else {})}
        return subagents.decide({"cwd": str(tmp_path), "han_runtime": "grok", "tool_name": "Task",
                                 "tool_input": tool_input})

    foreign = grok_plain("generalPurpose", "claude-sonnet-5-6-high")
    assert foreign.code == "foreign_model" and "dispatch" in foreign.deny
    assert grok_plain("generalPurpose").deny == grok_plain("Explore", "grok-4.7").deny == ""
    claude_plain = subagents.decide({"cwd": str(tmp_path), "han_runtime": "claude", "tool_name": "Agent",
                                     "tool_input": {"subagent_type": "general-purpose", "model": "sonnet"}})
    assert claude_plain.deny == ""

def test_native_spawn_refuses_a_disabled_role_under_its_adapter_name(tmp_path, monkeypatch):
    from chef.guards.adapters import Located

    monkeypatch.setattr(user_config, "path", lambda: tmp_path / "config.json")
    config = role_settings.initial_config()
    config["workers"]["roles"]["dev-small"]["claude"]["enabled"] = False
    user_config.path().write_text(json.dumps(config), encoding="utf-8")
    adapter = tmp_path / "adapter.json"
    adapter.write_text(json.dumps({
        "schema": 1,
        "roles": {"implementSmall": "orchard-dev-small"},
        "taskContracts": {"api": {
            "roles": {"implement": "orchard-dev-medium", "implementSmall": "orchard-contract-small"},
            "allowedPaths": ["src"],
        }},
    }), encoding="utf-8")
    located = Located(str(tmp_path), str(adapter))

    def denial(runtime, name):
        return (subagents.host_preference_denial(
            {"han_runtime": runtime, "tool_input": {"subagent_type": name, "model": "sonnet"}}, located) or (None,))[0]

    assert denial("claude", "orchard-dev-small") == "runtime_disabled"
    assert denial("claude", "orchard-contract-small") == "runtime_disabled"
    assert denial("claude", "chef:orchard-dev-small") == "runtime_disabled"
    assert denial("claude", "orchard-dev-medium") is None
    assert denial("claude", "orchard-helper") is None
    assert denial("grok", "orchard-dev-small") is None
