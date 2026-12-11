import hashlib
import json
import os
import sys
from pathlib import Path
from types import SimpleNamespace
import pytest
from chef.workers import backends, read_operations as queries
from tests.integration.workers.read_setup import digest, worker, provider_settings
from tests.support import scenario
from tests.integration.workers.read_setup import make_worker

def test_scoped_query_1(tmp_path, capsys):
    # Each named row starts with a fresh directory, setup factory and patch scope.
    rows = [
        ('test_read_exists_and_literal_search_preserve_unicode', [{}]),
        ('test_external_exact_reference_hash_is_frozen', [{}]),
        ('test_unregistered_parent_and_neighbor_reference_are_rejected', [{}]),
        ('test_ambiguous_or_unbounded_operations_are_rejected', [{'arguments': arguments} for arguments in [['read', '--path', 'chapter.txt', '--path', 'chapter.txt'], ['read', '--path', 'chapter.txt', '--limit', '0'], ['read', '--path', 'chapter.txt', '--limit', '1001'], ['read', '--path', 'chapter.txt', '--start', '0'], ['search', '--path', 'chapter.txt', '--text', ''], ['extension', '--provider', 'sample', '--request', '[]']]]),
        ('test_oversized_file_is_rejected', [{}]),
    ]
    table_root = tmp_path
    for case_index, (case_id, variants) in enumerate(rows):
        for row_index, values in enumerate(variants):
            with scenario('scoped_query_1', (case_id, row_index, values)):
                with pytest.MonkeyPatch.context() as monkeypatch:
                    tmp_path = table_root / str(case_index) / str(row_index)
                    tmp_path.mkdir(parents=True)
                    capsys.readouterr()
                    worker = make_worker(tmp_path)
                    if case_id == 'test_read_exists_and_literal_search_preserve_unicode':
                        result = queries.execute(worker, queries.parse(["read", "--path", "chapter.txt", "--start", "2", "--limit", "1"]))
                        assert result["lines"] == ["둘째 줄"] and result["truncated"]
                        assert not queries.execute(worker, queries.parse(["exists", "--path", "optional.txt"]))["exists"]
                        result = queries.execute(worker, queries.parse(["search", "--path", "chapter.txt", "--text", "줄", "--limit", "2"]))
                        assert [row["line"] for row in result["matches"]] == [1, 2] and result["truncated"]
                    if case_id == 'test_external_exact_reference_hash_is_frozen':
                        reference = tmp_path / "reference.txt"
                        reference.write_text("reference", encoding="utf-8")
                        worker["readOperations"] = queries.bind({"readOnlySources": {str(reference): digest(reference)}}, worker["cwd"])
                        assert queries.execute(worker, queries.parse(["read", "--path", str(reference)]))["lines"] == ["reference"]
                        reference.write_text("changed", encoding="utf-8")
                        with pytest.raises(ValueError, match="changed"):
                            queries.execute(worker, queries.parse(["read", "--path", str(reference)]))
                    if case_id == 'test_unregistered_parent_and_neighbor_reference_are_rejected':
                        outside = tmp_path / "outside.txt"
                        outside.write_text("outside")
                        for path in (str(outside), "../outside.txt"):
                            with pytest.raises(ValueError, match="outside"):
                                queries.execute(worker, queries.parse(["read", "--path", path]))
                    if case_id == 'test_ambiguous_or_unbounded_operations_are_rejected':
                        arguments = values['arguments']
                        with pytest.raises(ValueError):
                            queries.execute(worker, queries.parse(arguments))
                    if case_id == 'test_oversized_file_is_rejected':
                        Path(worker["cwd"], "large.txt").write_bytes(b"a" * (queries.MAX_BYTES + 1))
                        with pytest.raises(ValueError, match="1 MiB"):
                            queries.execute(worker, queries.parse(["read", "--path", "large.txt"]))

