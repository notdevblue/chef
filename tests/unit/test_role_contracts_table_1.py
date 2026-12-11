import copy
import json
import ntpath
import os
import posixpath
from pathlib import Path
from types import SimpleNamespace
import pytest
from chef.guards import adapters
from chef.roles import bindings, contracts
from tests.unit.role_setup import declaration
from tests.support import scenario

def test_task_contract_1(tmp_path, capsys):
    # Each named row starts with a fresh directory, setup factory and patch scope.
    rows = [
        ('test_loader_keeps_required_membership_after_local_and_platform_replacement', [{'runtime': runtime} for runtime in ['claude']]),
        ('test_only_selected_runtime_and_platform_requirements_apply', [{}]),
        ('test_requirements_survive_raw_runtime_layers_before_os_merging', [{'runtime': runtime} for runtime in ['claude']]),
        ('test_task_grades_are_available_without_replacing_verification_settings', [{}]),
        ('test_existing_grade_strings_keep_the_original_membership_contract', [{}]),
        ('test_required_grade_can_be_used_by_the_real_plan_template', [{}]),
    ]
    table_root = tmp_path
    for case_index, (case_id, variants) in enumerate(rows):
        for row_index, values in enumerate(variants):
            with scenario('task_contract_1', (case_id, row_index, values)):
                with pytest.MonkeyPatch.context() as monkeypatch:
                    tmp_path = table_root / str(case_index) / str(row_index)
                    tmp_path.mkdir(parents=True)
                    capsys.readouterr()
                    if case_id == 'test_loader_keeps_required_membership_after_local_and_platform_replacement':
                        runtime = values['runtime']
                        monkeypatch.setattr(adapters, "platform_name", lambda: "linux")
                        base = {
                            "schema": 1,
                            "requirements": {"verifyGrades": ["base-pass"], "workerCapabilities": ["read.file"]},
                            "verify": {"backend": "cli", "grades": ["optional"], "resources": ["resource-a"]},
                            "platforms": {"linux": {"requirements": {"verifyGrades": ["platform-pass"]}}},
                            "runtimes": {runtime: {"requirements": {"verifyGrades": ["runtime-pass"]}}},
                        }
                        local = {"requirements": {"verifyGrades": []}, "verify": {"grades": ["local-only"], "readiness": {"ready": True}}}
                        path = tmp_path / "adapter.json"
                        base["health"] = {"providers": [{"extension": {"arguments": ["--slot", "{name}"]}}]}
                        base["guard"] = {"missionPolicyCommand": ["{slot}/.temp/lane-policy.json"]}
                        base["workers"] = {
                            "guardCommand": ["{slot}/.temp/lane-policy.json"],
                            "roleDefinitions": {"codex": {"dev-medium": "{slot}\\.codex\\agents\\dev.toml"}},
                            "readOnlyQueries": {"orchard": {
                                "command": ["{slot}\\.temp\\lane-policy.json", "--project", "{slot}"],
                                "authorityFiles": {"{slot}\\.temp\\lane-policy.json": "generated"},
                            }},
                            "roleContracts": {"dev": {"path": "roles/{name}.toml"}},
                        }
                        path.write_text(json.dumps(base), encoding="utf-8")
                        (tmp_path / "local.json").write_text(json.dumps(local), encoding="utf-8")
                        loaded = adapters.load_adapter(str(path), runtime=runtime)
                        assert loaded["verify"] == {
                            "backend": "cli", "grades": ["local-only", "base-pass", "platform-pass", "runtime-pass"],
                            "resources": ["resource-a"], "readiness": {"ready": True},
                        }
                        assert loaded["requirements"]["workerCapabilities"] == ["read.file"]
                        assert json.loads(path.read_text(encoding="utf-8")) == base
                        assert loaded["guard"]["missionPolicyCommand"][0].startswith("{slot}")
                        slot = tmp_path / "north-slot"
                        (slot / ".chef").mkdir(parents=True)
                        (slot / ".chef" / "binding.json").write_text(json.dumps({
                            "schema": 1, "registry": str(tmp_path), "slot": "north",
                            "project": str(tmp_path), "adapter": "shared", "adapterPath": str(path),
                        }), encoding="utf-8")
                        expanded = adapters.load_adapter(str(path), runtime=runtime, project=str(slot))
                        native = os.path.abspath(slot)
                        forward, backward = native.replace("\\", "/"), native.replace("/", "\\")
                        assert expanded["verify"]["grades"] == loaded["verify"]["grades"]
                        assert expanded["health"]["providers"][0]["extension"]["arguments"][1] == "north"
                        assert expanded["guard"]["missionPolicyCommand"] == [forward + "/.temp/lane-policy.json"]
                        assert expanded["workers"]["roleDefinitions"]["codex"]["dev-medium"] == backward + "\\.codex\\agents\\dev.toml"
                        query = expanded["workers"]["readOnlyQueries"]["orchard"]
                        policy = backward + "\\.temp\\lane-policy.json"
                        assert query["command"][0] == policy and query["command"][2] == native
                        assert query["authorityFiles"] == {policy: "generated"}
                        assert expanded["workers"]["roleContracts"]["dev"]["path"] == "roles/north.toml"
                        path.write_text(json.dumps({**base, "guard": {"missionPolicyCommand": ["{not_a_token}"]}}), encoding="utf-8")
                        with pytest.raises(adapters.GuardOff):
                            adapters.load_adapter(str(path), runtime=runtime, project=str(slot))
                    if case_id == 'test_only_selected_runtime_and_platform_requirements_apply':
                        monkeypatch.setattr(adapters, "platform_name", lambda: "windows")
                        source = {"schema": 1, "platforms": {"linux": {"requirements": {"verifyGrades": ["linux-only"]}}},
                                  "runtimes": {"grok": {"requirements": {"verifyGrades": ["grok-only"]}}}}
                        path = tmp_path / "adapter.json"
                        path.write_text(json.dumps(source), encoding="utf-8")
                        assert adapters.load_adapter(str(path), runtime="codex") == source
                    if case_id == 'test_requirements_survive_raw_runtime_layers_before_os_merging':
                        runtime = values['runtime']
                        monkeypatch.setattr(adapters, "platform_name", lambda: "linux")

                        def requirement(name):
                            return {"verifyGrades": [name + "-pass"], "workerCapabilities": ["read." + name]}

                        def source(prefix):
                            return {
                                "requirements": requirement(prefix + "-base"),
                                "runtimes": {runtime: {
                                    "requirements": requirement(prefix + "-runtime"),
                                    "platforms": {"linux": {"requirements": requirement(prefix + "-runtime-os")}},
                                }},
                                "platforms": {"linux": {
                                    "requirements": requirement(prefix + "-os"),
                                    "runtimes": {runtime: {
                                        "requirements": requirement(prefix + "-os-runtime"),
                                        "platforms": {"linux": {"requirements": requirement(prefix + "-os-runtime-os")}},
                                    }},
                                }},
                            }

                        adapter = {"schema": 1, "verify": {"grades": ["optional"]}, **source("adapter")}
                        path = tmp_path / "adapter.json"
                        path.write_text(json.dumps(adapter), encoding="utf-8")
                        (tmp_path / "local.json").write_text(json.dumps(source("local")), encoding="utf-8")
                        loaded = adapters.load_adapter(str(path), runtime=runtime)
                        layers = [prefix + "-" + layer for prefix in ("adapter", "local")
                                  for layer in ("base", "runtime", "runtime-os", "os", "os-runtime", "os-runtime-os")]
                        assert set(loaded["requirements"]["verifyGrades"]) == {name + "-pass" for name in layers}
                        assert set(loaded["requirements"]["workerCapabilities"]) == {"read." + name for name in layers}
                        assert set(loaded["verify"]["grades"]) == {"optional", *(name + "-pass" for name in layers)}
                    if case_id == 'test_task_grades_are_available_without_replacing_verification_settings':
                        adapter = declaration(tmp_path)
                        adapter["verify"] = {"backend": "cli", "grades": ["optional"], "resources": {"build": 1}}
                        result = contracts.apply_requirements(adapter)
                        assert result["verify"] == {"backend": "cli", "grades": ["optional", "package-pass", "guide-pass"],
                                                    "resources": {"build": 1}}
                        assert adapter["verify"]["grades"] == ["optional"]
                    if case_id == 'test_existing_grade_strings_keep_the_original_membership_contract':
                        from chef.mission import managed_plans

                        original = ["manual review", "수동 확인", "manual review"]
                        adapter = {"schema": 1, "verify": {"grades": original},
                                   "requirements": {"verifyGrades": ["package-pass"]}}
                        path = tmp_path / "adapter.json"
                        path.write_text(json.dumps(adapter), encoding="utf-8")
                        loaded = adapters.load_adapter(str(path))
                        assert loaded["verify"]["grades"] == [*original, "package-pass"]
                        for grade in original:
                            assert managed_plans.template(str(tmp_path), {"files": "-"}, loaded["verify"]["grades"], grade)["grade"] == grade
                    if case_id == 'test_required_grade_can_be_used_by_the_real_plan_template':
                        from chef.mission import managed_plans

                        adapter = contracts.apply_requirements({"schema": 1, "verify": {"grades": ["optional"]},
                                                               "requirements": {"verifyGrades": ["package-pass"]}})
                        plan = managed_plans.template(str(tmp_path), {"files": "-"}, adapter["verify"]["grades"], "package-pass")
                        assert plan["grade"] == "package-pass"

