import hashlib
import io
import json
import os
import subprocess
import sys
from types import SimpleNamespace
import pytest
from chef.guards import mission
from chef.locations import PLUGIN_ROOT
from chef.mission.state import readonly_arguments
from chef.runtimes import hooks
from chef.workers import context, read_operations, verification
from tests.integration.workers.control_setup import WORKER_READ_COMMANDS, owner_arguments, wrong_selector, read_arguments, worker, command, payload
from tests.support import scenario
from tests.integration.workers.control_setup import make_worker

def test_owner_control_1(tmp_path, capsys):
    # Each named row starts with a fresh directory, setup factory and patch scope.
    rows = [
        ('test_every_worker_read_binds_all_execution_selectors', [{'unified': unified, 'runtime': runtime, 'operation': operation} for unified in [False, True] for runtime in ['claude'] for operation in WORKER_READ_COMMANDS]),
        ('test_worker_read_table_covers_the_complete_handler_catalogue', [{}]),
        ('test_allowed_owner_namespace_selects_the_same_adapter_as_execution', [{'unified': unified, 'runtime': runtime} for unified in [False, True] for runtime in ['claude']]),
        ('test_active_is_parent_only_even_with_an_explicit_mission', [{'unified': unified} for unified in [False, True]]),
        ('test_verification_uses_the_same_explicit_owner_contract', [{'unified': unified, 'runtime': runtime} for unified in [False, True] for runtime in ['claude']]),
    ]
    table_root = tmp_path
    for case_index, (case_id, variants) in enumerate(rows):
        for row_index, values in enumerate(variants):
            with scenario('owner_control_1', (case_id, row_index, values)):
                with pytest.MonkeyPatch.context() as monkeypatch:
                    tmp_path = table_root / str(case_index) / str(row_index)
                    tmp_path.mkdir(parents=True)
                    capsys.readouterr()
                    worker = make_worker(tmp_path)
                    if case_id == 'test_every_worker_read_binds_all_execution_selectors':
                        unified = values['unified']
                        runtime = values['runtime']
                        operation = values['operation']
                        worker["role"] = "researcher"
                        worker["owner"]["runtime"] = runtime
                        (tmp_path / "draft.json").write_text("{}", encoding="utf-8")
                        (tmp_path / "references.json").write_text('{"sources":[]}', encoding="utf-8")
                        (tmp_path / "state/garden/draft.json").write_text("{}", encoding="utf-8")
                        nested = tmp_path / "nested"
                        nested.mkdir()
                        # Discovery must not silently consume either another cwd or Claude's host env.
                        from chef.guards.adapters import adapter_relatives

                        nested_adapter = nested.joinpath(*adapter_relatives(runtime)[0])
                        nested_adapter.parent.mkdir(parents=True)
                        nested_adapter.write_text("{}", encoding="utf-8")
                        other = tmp_path / "other"
                        other.mkdir()
                        monkeypatch.setenv("CLAUDE_PROJECT_DIR", str(other))
                        (tmp_path / "state/ACTIVE").write_text("other-mission", encoding="utf-8")
                        script = verification.UNIFIED if unified else verification.LEGACY
                        selectors = owner_arguments(worker)
                        # Absolute scope inputs keep the invocation's cwd independent of file lookup.
                        operation = [str(tmp_path / value) if value in ("draft.json", "references.json") else value for value in operation]
                        if operation[:2] == ["document", "check"]:
                            operation[2] = str(tmp_path / "state/garden/draft.json")
                        args = read_arguments(operation, selectors, unified)
                        assert verification.control_read(str(script), args, worker, cwd=str(nested))
                        for offset in (0, 2, 4):
                            missing = selectors[:offset] + selectors[offset + 2:]
                            assert not verification.control_read(str(script), read_arguments(operation, missing, unified), worker, cwd=str(nested))
                            wrong = selectors.copy()
                            wrong[offset + 1] = str(nested) if offset == 0 else wrong_selector(worker, selectors[offset])
                            assert not verification.control_read(str(script), read_arguments(operation, wrong, unified), worker, cwd=str(nested))
                            duplicate = selectors + selectors[offset:offset + 2]
                            assert not verification.control_read(str(script), read_arguments(operation, duplicate, unified), worker, cwd=str(nested))
                    if case_id == 'test_worker_read_table_covers_the_complete_handler_catalogue':
                        from chef.mission import state

                        covered = {state.readonly_request(operation, unified=True).handler for operation in WORKER_READ_COMMANDS}
                        allowed = {handler for name, handler in vars(state).items()
                                   if name.startswith("cmd_") and state.worker_read_handler(SimpleNamespace(handler=handler))}
                        assert covered == allowed
                    if case_id == 'test_allowed_owner_namespace_selects_the_same_adapter_as_execution':
                        unified = values['unified']
                        runtime = values['runtime']
                        from chef.guards.adapters import adapter_relatives
                        from chef.infrastructure import configuration

                        worker["owner"]["runtime"] = runtime
                        nested, other = tmp_path / "nested", tmp_path / "other"
                        for project in (tmp_path, nested, other):
                            adapter = project.joinpath(*adapter_relatives(runtime)[0])
                            adapter.parent.mkdir(parents=True)
                            adapter.write_text("{}", encoding="utf-8")
                        monkeypatch.chdir(nested)
                        monkeypatch.setenv("CLAUDE_PROJECT_DIR", str(other))
                        script = verification.UNIFIED if unified else verification.LEGACY
                        arguments = read_arguments(["context"], owner_arguments(worker), unified)
                        assert verification.control_read(str(script), arguments, worker, cwd=str(nested))
                        namespace = verification._read_request(str(script), arguments)
                        located = configuration.locate(namespace.project, namespace.runtime)
                        assert located.project == str(tmp_path)
                        assert located.adapter_path == str(tmp_path.joinpath(*adapter_relatives(runtime)[0]))
                        assert os.environ["CLAUDE_PROJECT_DIR"] == str(other)
                        relative = arguments.copy()
                        relative[relative.index("--project") + 1] = "."
                        assert not verification.control_read(str(script), relative, worker, cwd=str(nested))
                    if case_id == 'test_active_is_parent_only_even_with_an_explicit_mission':
                        unified = values['unified']
                        from chef.mission import state

                        (tmp_path / "state/ACTIVE").write_text("other-mission", encoding="utf-8")
                        operation = ["mission", "active"] if unified else ["active"]
                        args = operation + owner_arguments(worker) if unified else owner_arguments(worker) + operation
                        script = verification.UNIFIED if unified else verification.LEGACY
                        assert not verification.control_read(str(script), args, worker)
                        # The ordinary CLI retains its standalone ACTIVE query.
                        assert state.readonly_handler(state.build_parser().parse_args(["active"]))
                    if case_id == 'test_verification_uses_the_same_explicit_owner_contract':
                        unified = values['unified']
                        runtime = values['runtime']
                        worker["owner"]["runtime"] = runtime
                        selectors = owner_arguments(worker)
                        operation = ["verify", "Q1", "--plan", worker["owner"]["verification"]["path"]]
                        script = verification.UNIFIED if unified else verification.LEGACY
                        arguments = operation + selectors if unified else selectors + operation
                        assert verification.permitted(str(script), arguments, worker)
                        for offset in (0, 2, 4):
                            missing = selectors[:offset] + selectors[offset + 2:]
                            args = operation + missing if unified else missing + operation
                            assert not verification.permitted(str(script), args, worker)
                            wrong = selectors.copy()
                            wrong[offset + 1] = wrong_selector(worker, selectors[offset])
                            args = operation + wrong if unified else wrong + operation
                            assert not verification.permitted(str(script), args, worker)
                            duplicate = selectors + selectors[offset:offset + 2]
                            args = operation + duplicate if unified else duplicate + operation
                            assert not verification.permitted(str(script), args, worker)
                        for extra in (["--force", "true"], ["--plan", operation[-1]]):
                            assert not verification.permitted(str(script), arguments + extra, worker)
                        relative = arguments.copy()
                        relative[relative.index("--plan") + 1] = "state/garden/plan.json"
                        assert not verification.permitted(str(script), relative, worker)
                        relative = arguments.copy()
                        relative[relative.index("--project") + 1] = "."
                        assert not verification.permitted(str(script), relative, worker)

