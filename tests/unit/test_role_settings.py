"""Model settings are layered data, not a second source of role instructions."""

import json
from pathlib import Path

import pytest

from chef.infrastructure import user_config
from chef.roles import projection
from chef.workers import backends, config_cli, role_settings
from tests.support import scenario

def make_isolated_preferences(monkeypatch, tmp_path):
    monkeypatch.setattr(user_config, "path", lambda: tmp_path / "preferences.json")
    monkeypatch.setenv("CODEX_HOME", str(tmp_path / "codex"))

@pytest.fixture(autouse=True)
def isolated_preferences(monkeypatch, tmp_path):
    return make_isolated_preferences(monkeypatch, tmp_path)

def save(workers):
    user_config.path().write_text(json.dumps({"workers": workers}), encoding="utf-8")

def test_initialization_is_serialized_across_concurrent_runtime_starts():
    from concurrent.futures import ThreadPoolExecutor

    with ThreadPoolExecutor(max_workers=8) as pool:
        results = list(pool.map(lambda _: role_settings.ensure_global(), range(8)))
    assert sum(row["status"] == "created" for row in results) == 1
    assert all(row["config"] == results[0]["config"] for row in results)

def assert_v1_migration_preserves_all_settings_and_only_parent_writes(monkeypatch):
    from concurrent.futures import ThreadPoolExecutor

    roles = role_settings.initial_config()["workers"]["roles"]
    del roles["code-reviewer"]["claude"]["stages"]  # Absence is an existing choice.
    for role, entries in roles.items():
        for runtime, config in entries.items():
            config["model"] = f"sample-{runtime}-{role}"
    roles["researcher"]["grok"]["model"] = "inherit"
    roles["dev-small"]["codex"]["stages"] = {
        "initial": {"effort": "xhigh"}, "followup": {"model": "inherit"},
        "escalated": {"model": "sample-escalation", "effort": "max"},
    }
    routing = {"mode": "auto", "runtimes": ["codex", "grok"],
               "roleRouting": {"researcher": {"runtime": "grok"}},
               "profiles": {"sample": {"runtime": "codex"}}}
    source = user_config.path()
    source.write_text(json.dumps({"configVersion": 1, "other": [True], "workers": {
        **routing, **{runtime + "Roles": {role: roles[role][runtime] for role in roles}
                      for runtime in role_settings.RUNTIMES}}}), encoding="utf-8")
    before = source.read_bytes()
    monkeypatch.setattr(role_settings, "initial_config", lambda: pytest.fail("v1 migration read the template"))

    projected = projection.snapshot()
    assert projected.source_bytes == before == source.read_bytes()
    assert not source.with_suffix(".lock").exists()
    with ThreadPoolExecutor(max_workers=3) as pool:
        states = list(pool.map(lambda _: role_settings.ensure_global()["status"], range(3)))
    assert sorted(states) == ["migrated", "ready", "ready"]
    assert user_config.read() == {"configVersion": 2, "other": [True], "workers": {**routing, "roles": roles}}
    published = source.read_text(encoding="utf-8")
    assert '"codex": {"model": "sample-codex-researcher", "effort": "inherit"}' in published
    assert '"followup": {"model": "inherit"}' in published
    assert '"profiles": {\n      "sample": {\n        "runtime": "codex"' in published
    for role, entries in roles.items():
        for runtime, config in entries.items():
            for stage in role_settings.STAGES:
                expected = {**config, **config.get("stages", {}).get(stage, {})}
                result = role_settings.resolve(runtime, role, stage=stage)
                assert result == role_settings.resolve(runtime, role, stage=stage, prepared=projected.layers)
                assert (result["model"], result["effort"]) == (expected["model"], expected["effort"])

def test_role_preferences_1(tmp_path, capsys):
    # Each named row starts with a fresh directory, setup factory and patch scope.
    rows = [
        ('test_no_user_file_creates_one_complete_global_configuration', [{}]),
        ('test_v1_migration_preserves_all_settings_and_only_parent_writes', [{}]),
        ('test_partial_preferences_preserve_other_fields_and_other_worker_settings', [{}]),
        ('test_project_models_and_role_definition_models_cannot_override_the_global_file', [{}]),
        ('test_followup_stage_and_higher_base_setting_precedence', [{}]),
        ('test_invalid_preferences_are_rejected', [{'settings': settings} for settings in [[], {'dev-small': None}, {'unknown-role': {}}, {'dev-small': {'model': ''}}, {'dev-small': {'model': None}}, {'dev-small': {'model': 'invalid\nmodel'}}, {'dev-small': {'effort': 'typo'}}, {'dev-small': {'tools': ['Write']}}, {'dev-small': {'stages': {'typo': {}}}}, {'dev-small': {'stages': {'followup': {'instructions': 'override'}}}}]]),
    ]
    table_root = tmp_path
    for case_index, (case_id, variants) in enumerate(rows):
        for row_index, values in enumerate(variants):
            with scenario('role_preferences_1', (case_id, row_index, values)):
                with pytest.MonkeyPatch.context() as monkeypatch:
                    tmp_path = table_root / str(case_index) / str(row_index)
                    tmp_path.mkdir(parents=True)
                    capsys.readouterr()
                    make_isolated_preferences(monkeypatch, tmp_path)
                    if case_id == 'test_no_user_file_creates_one_complete_global_configuration':
                        report = config_cli.inspect()
                        assert user_config.path().is_file()
                        assert report["initialization"] == "created" and "defaults" not in report
                        assert user_config.read()["configVersion"] == user_config.CONFIG_VERSION
                        assert set(user_config.read()["workers"]) == {"roles"}
                        assert user_config.path().read_bytes() == role_settings.template_path().read_bytes()
                        assert report["roles"]["codex"]["dev-small"]["model"] == "gpt-6-luna"
                        assert report["roles"]["claude"]["verifier"]["effort"] == "low"
                        assert set(report["roles"]) == set(role_settings.RUNTIMES)
                        for rows in report["roles"].values():
                            assert set(rows) == set(role_settings.ROLES)
                    if case_id == 'test_v1_migration_preserves_all_settings_and_only_parent_writes':
                        assert_v1_migration_preserves_all_settings_and_only_parent_writes(monkeypatch)
                    if case_id == 'test_partial_preferences_preserve_other_fields_and_other_worker_settings':
                        save({"mode": "native", "profiles": {"example": {"runtime": "codex"}},
                              "codexRoles": {"dev-small": {"effort": "medium"}}})
                        result = role_settings.resolve("codex", "dev-small")
                        assert (result["model"], result["effort"]) == ("gpt-6-luna", "medium")
                        assert result["sources"]["effort"] == str(user_config.path())
                        assert user_config.read()["workers"]["mode"] == "native"
                    if case_id == 'test_project_models_and_role_definition_models_cannot_override_the_global_file':
                        save({"codexRoles": {"dev-small": {"model": "personal-model", "effort": "medium"}}})
                        result = role_settings.resolve("codex", "dev-small",
                            definition={"model": "project-model", "effort": "high", "path": "project-role.toml"},
                            project={"roles": {"dev-small": {"codex": {"effort": "low"}}}})
                        assert (result["model"], result["effort"]) == ("personal-model", "medium")
                        assert result["sources"]["model"] == str(user_config.path())
                        assert result["sources"]["effort"] == str(user_config.path())
                        assert result["enabled"] is True and result["priority"] == 100
                        assert result["sources"]["enabled"] == "default"
                        assert result["sources"]["priority"] == "default"
                        with pytest.raises(ValueError, match="only in"):
                            role_settings.resolve("codex", "dev-small",
                                request={"roles": {"dev-small": {"codex": {"model": "requested-model"}}}})
                        with pytest.raises(ValueError, match="only in"):
                            role_settings.layers(request={"codexRoles": {}})
                    if case_id == 'test_followup_stage_and_higher_base_setting_precedence':
                        initial = role_settings.resolve("claude", "code-reviewer")
                        followup = role_settings.resolve("claude", "code-reviewer", stage="followup")
                        assert initial["model"] == "claude-opus-5-5"
                        assert followup["model"] == "claude-sonnet-5-5[1m]"
                        assert followup["effort"] == "high"
                        save({"claudeRoles": {"code-reviewer": {"model": "preferred-model"}}})
                        assert role_settings.resolve("claude", "code-reviewer", stage="followup")["model"] == "preferred-model"
                    if case_id == 'test_invalid_preferences_are_rejected':
                        settings = values['settings']
                        save({"codexRoles": settings})
                        with pytest.raises(ValueError):
                            role_settings.resolve("codex", "dev-small")

def test_role_policy_fingerprint_ignores_interpreter_spelling():
    import sys
    from chef.infrastructure.python import executable_path
    from chef.workers.cli import summary
    from chef.workers.store import Store

    resolved = str(executable_path(sys.executable))
    left = {"model": "m", "effort": "low", "instructions": f'use "{resolved}"'}
    right = {"model": "m", "effort": "low", "instructions": f'use "{sys.executable}"'}
    assert backends.role_policy(left) == backends.role_policy(right)
    body = summary({"status": "failed", "key": "abcd1234abcd",
                    "request": {"unit": "U1", "role": "researcher", "ownerRuntime": "codex"},
                    "result": {"errorCode": "role_policy_changed"}}, Store(), coordinator=True)
    assert "next" not in body

