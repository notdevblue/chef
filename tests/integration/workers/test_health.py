"""Shared role compilation and optional provider maintenance without model calls."""
import json
import os
import sys
from pathlib import Path

import pytest

from chef.health import service
from chef.infrastructure import user_config
from chef.roles import bindings
from chef.workers import admission, backends, role_settings

def make_project(tmp_path, monkeypatch):
    root = tmp_path / "workspace"
    root.mkdir()
    monkeypatch.setattr(user_config, "path", lambda: tmp_path / "home/config.json")
    monkeypatch.setenv("CHEF_WORKERS_HOME", str(tmp_path / "workers"))
    role_settings.ensure_global()
    return root

@pytest.fixture
def project(tmp_path, monkeypatch):
    return make_project(tmp_path, monkeypatch)

def definition(root):
    path = root / "reader.toml"
    path.write_text('model = "old-model"\nmodel_reasoning_effort = "low"\ndeveloper_instructions = "Read assigned files."\n')
    return path

def adapter(root):
    return {"roles": {"research": "example-reader"}, "slots": {"codexAgentConfigs": {
        "example-reader": {"configFile": str(definition(root)), "description": "Reader"}}},
        "workers": {"mode": "codex", "runtimes": ["codex"]}}

def test_extension_provider_uses_current_host_and_fingerprints_execution_authority(project, monkeypatch):
    entrypoint = project.parent / "registered-extension.py"
    entrypoint.write_text("""import json, sys
from pathlib import Path
import chef
request = json.load(sys.stdin)
print(json.dumps({'schema': 1, 'project': request['project'], 'status': 'healthy',
                  'watch': [str(Path(request['project']) / 'generated.txt')],
                  'arguments': sys.argv[1:], 'loadedChef': str(Path(chef.__file__).resolve())}))
""", encoding="utf-8")
    (project / "generated.txt").write_text("existing generated output")
    shadow = project / "chef"
    shadow.mkdir()
    (shadow / "__init__.py").write_text("raise RuntimeError('workspace package shadow was imported')")
    arguments = ["--literal", "$(not-executed); 한글", ""]
    spec = {"id": "declared", "extension": service.extension_host.declaration(entrypoint, arguments)}
    assert service.provider_specs({"health": {"providers": [spec]}}) == [spec]
    calls = []
    original = service.cli_process.run

    def observe(argv, *args, **options):
        calls.append(list(argv))
        return original(argv, *args, **options)

    monkeypatch.setattr(service.cli_process, "run", observe)
    first = service.provider(spec, project, "codex", repair=True, context={})
    assert first["arguments"] == arguments
    assert Path(first["loadedChef"]) == Path(service.__file__).parents[1] / "__init__.py"
    assert calls == [service.extension_host.resolve(spec, legacy_key="command")]
    assert "command" not in spec and "extension_host.py" not in json.dumps(spec)
    assert service.provider(spec, project, "codex", repair=True, context={})["cached"]
    entrypoint.write_text(entrypoint.read_text() + "\n# new registered code bytes\n")
    assert not service.provider(spec, project, "codex", repair=True, context={}).get("cached")
    assert len(calls) == 2
    monkeypatch.setattr(service, "execution_digest", lambda: "different-current-core-bytes")
    assert not service.provider(spec, project, "codex", repair=True, context={}).get("cached")
    assert len(calls) == 3

from tests.support import scenario

def test_managed_health_1(tmp_path, capsys):
    # Each named row starts with a fresh directory, setup factory and patch scope.
    rows = [
        ('test_native_registration_alone_supplies_worker_definition', [{}]),
        ('test_conflicting_declarations_fail_before_any_write', [{}]),
        ('test_disabled_runtime_does_not_require_launch_context', [{}]),
        ('test_global_headers_compile_without_changing_role_body_or_source', [{}]),
        ('test_provider_is_optional_and_inspection_creates_no_cache', [{}]),
    ]
    table_root = tmp_path
    for case_index, (case_id, variants) in enumerate(rows):
        for row_index, values in enumerate(variants):
            with scenario('managed_health_1', (case_id, row_index, values)):
                with pytest.MonkeyPatch.context() as monkeypatch:
                    tmp_path = table_root / str(case_index) / str(row_index)
                    tmp_path.mkdir(parents=True)
                    capsys.readouterr()
                    project = make_project(tmp_path, monkeypatch)
                    if case_id == 'test_native_registration_alone_supplies_worker_definition':
                        value = adapter(project)
                        path, custom = backends.definition_path("codex", "researcher", bindings.settings(value, project))
                        assert custom and path == project / "reader.toml"
                        assert bindings.native_entries(value, project)[0][1] == str(path)
                    if case_id == 'test_conflicting_declarations_fail_before_any_write':
                        value = adapter(project)
                        value["workers"]["roleDefinitions"] = {"codex": {"example-reader": str(project / "different.toml")}}
                        with pytest.raises(ValueError, match="conflict"):
                            bindings.settings(value, project)
                        assert not service.state_directory(project).exists()
                    if case_id == 'test_disabled_runtime_does_not_require_launch_context':
                        value = {"slots": {"codexAgentConfigs": {"chef:researcher": {
                            "configFile": "{unknown}/reader.toml", "description": "Reader"}}}}
                        bindings.settings(value, project, runtimes=("claude",))
                        with pytest.raises(ValueError, match="launch context"):
                            bindings.settings(value, project, runtimes=("codex",))
                    if case_id == 'test_global_headers_compile_without_changing_role_body_or_source':
                        value = adapter(project)
                        source = (project / "reader.toml").read_bytes()
                        first = service.run(project, "codex", adapter=value, roles=("researcher",))
                        assert first["status"] == "stale" and not service.state_directory(project).exists()
                        second = service.run(project, "codex", adapter=value, roles=("researcher",), repair=True)
                        assert second["status"] == "repaired"
                        path = Path(second["roleDefinitions"]["codex"]["researcher"])
                        rendered = backends.read_definition("codex", path)
                        assert rendered["instructions"] == backends.read_definition("codex", project / "reader.toml")["instructions"]
                        assert (project / "reader.toml").read_bytes() == source
                        assert service.run(project, "codex", adapter=value, roles=("researcher",), repair=True)["status"] == "healthy"
                        path.unlink()
                        assert service.run(project, "codex", adapter=value, roles=("researcher",), repair=True)["status"] == "repaired"
                    if case_id == 'test_provider_is_optional_and_inspection_creates_no_cache':
                        result = service.run(project, "codex", adapter={}, materialize=False)
                        assert result["status"] == "healthy" and not result["executionChecked"]
                        assert result["providers"] == [] and not service.state_directory(project).exists()
                        assert not admission.project_path(project).parent.exists()

