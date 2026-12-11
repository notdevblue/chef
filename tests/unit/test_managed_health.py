"""Generation activation preserves user changes and recovers interrupted writes."""

import json

import pytest

from chef.health import managed

from tests.support import scenario

def test_managed_generation_recovery_1(tmp_path, capsys):
    # Each named row starts with a fresh directory, setup factory and patch scope.
    rows = [
        ('test_inspect_is_read_only_and_repair_is_idempotent', [{}]),
        ('test_corrupt_baseline_and_metadata_collisions_are_rejected', [{}]),
        ('test_user_override_survives_unrelated_source_updates', [{}]),
        ('test_unknown_edits_and_foreign_owner_are_not_overwritten', [{}]),
    ]
    table_root = tmp_path
    for case_index, (case_id, variants) in enumerate(rows):
        for row_index, values in enumerate(variants):
            with scenario('managed_generation_recovery_1', (case_id, row_index, values)):
                with pytest.MonkeyPatch.context() as monkeypatch:
                    tmp_path = table_root / str(case_index) / str(row_index)
                    tmp_path.mkdir(parents=True)
                    capsys.readouterr()
                    if case_id == 'test_inspect_is_read_only_and_repair_is_idempotent':
                        directory, output = tmp_path / "state", tmp_path / "generated.txt"
                        first = managed.reconcile(directory, "example", {output: b"one"})
                        assert first["status"] == "stale"
                        assert not directory.exists() and not output.exists()
                        assert managed.reconcile(directory, "example", {output: b"one"}, repair=True)["status"] == "repaired"
                        assert managed.reconcile(directory, "example", {output: b"one"}, repair=True)["status"] == "healthy"
                        output.unlink()
                        assert managed.reconcile(directory, "example", {output: b"one"}, repair=True)["status"] == "repaired"
                    if case_id == 'test_corrupt_baseline_and_metadata_collisions_are_rejected':
                        directory, output = tmp_path / "state", tmp_path / "output"
                        with pytest.raises(ValueError, match="metadata"):
                            managed.reconcile(directory, "example", {directory / "manifest.json": b"foreign"}, repair=True)
                        assert not directory.exists()
                        managed.reconcile(directory, "example", {output: b"owned"}, repair=True)
                        path = directory / "manifest.json"
                        baseline = json.loads(path.read_bytes())
                        baseline["files"][str(output)]["sha256"] = "incorrect"
                        path.write_bytes(managed.json_bytes(baseline))
                        with pytest.raises(managed.Conflict, match="checksum"):
                            managed.reconcile(directory, "example", {output: b"new"}, repair=True)
                        assert output.read_bytes() == b"owned"
                    if case_id == 'test_user_override_survives_unrelated_source_updates':
                        directory, output = tmp_path / "state", tmp_path / "generated.json"
                        old = {"managed": {"version": 1}, "user": {"grade": "basic"}}
                        options = {"repair": True, "editable": {str(output): ["user"]}, "managed": {str(output): ["managed"]}}
                        managed.reconcile(directory, "example", {output: managed.json_bytes(old)}, **options)
                        actual = {"managed": {"version": 1}, "user": {"grade": "custom"}}
                        output.write_bytes(managed.json_bytes(actual))
                        new = {"managed": {"version": 2}, "user": {"grade": "basic"}}
                        result = managed.reconcile(directory, "example", {output: managed.json_bytes(new)}, **options)
                        assert result["status"] == "repaired"
                        assert json.loads(output.read_bytes()) == {"managed": {"version": 2}, "user": {"grade": "custom"}}
                        assert managed.reconcile(directory, "example", {output: managed.json_bytes(new)}, **options)["status"] == "healthy"
                        conflict = {"managed": {"version": 3}, "user": {"grade": "source-change"}}
                        assert managed.reconcile(directory, "example", {output: managed.json_bytes(conflict)}, **options)["status"] == "conflict"
                        assert json.loads(output.read_bytes())["user"]["grade"] == "custom"
                    if case_id == 'test_unknown_edits_and_foreign_owner_are_not_overwritten':
                        directory, output = tmp_path / "state", tmp_path / "generated.txt"
                        output.write_bytes(b"user file")
                        assert managed.reconcile(directory, "example", {output: b"generated"}, repair=True)["status"] == "conflict"
                        managed.reconcile(directory, "example", {output: b"user file"}, repair=True)
                        output.write_bytes(b"edited")
                        assert managed.reconcile(directory, "example", {output: b"generated"}, repair=True)["status"] == "conflict"
                        with pytest.raises(managed.Conflict, match="owner"):
                            managed.reconcile(directory, "foreign", {output: b"generated"}, repair=True)
                        assert output.read_bytes() == b"edited"

