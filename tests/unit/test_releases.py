"""Immutable content snapshots and fail-closed publication in temporary trees."""

from concurrent.futures import ThreadPoolExecutor
import copy
import json
from pathlib import Path

import pytest

from chef.infrastructure import releases

def make_source(tmp_path):
    root = tmp_path / "source"
    root.mkdir()
    (root / "entry.py").write_text("print('ready')\n", encoding="utf-8")
    (root / "package").mkdir()
    (root / "package/설명.txt").write_text("정확한 UTF-8 자료\n", encoding="utf-8")
    return root

@pytest.fixture
def source(tmp_path):
    return make_source(tmp_path)

def test_concurrent_publish_reuses_one_complete_release(source, tmp_path):
    plan = releases.plan_tree(source, tmp_path / "releases")
    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(releases.publish, [plan, plan]))
    assert sum(result["created"] for result in results) == 1
    assert releases.verify(results[0]["root"])["manifest"] == plan["manifest"]

def test_linked_inputs_are_rejected(source, tmp_path):
    linked = source / "linked.txt"
    try:
        linked.symlink_to(source / "entry.py")
    except OSError:
        pytest.skip("Creating symbolic links is unavailable")
    with pytest.raises(releases.ReleaseError, match="Linked"):
        releases.plan_tree(source, tmp_path / "releases")

from tests.support import scenario

def test_immutable_release_1(tmp_path, capsys):
    # Each named row starts with a fresh directory, setup factory and patch scope.
    rows = [
        ('test_planning_is_read_only_and_publication_is_content_addressed', [{}]),
        ('test_changed_source_and_added_source_file_require_a_new_plan', [{}]),
        ('test_explicit_files_do_not_copy_unselected_state', [{}]),
        ('test_source_change_during_copy_never_publishes', [{}]),
    ]
    table_root = tmp_path
    for case_index, (case_id, variants) in enumerate(rows):
        for row_index, values in enumerate(variants):
            with scenario('immutable_release_1', (case_id, row_index, values)):
                with pytest.MonkeyPatch.context() as monkeypatch:
                    tmp_path = table_root / str(case_index) / str(row_index)
                    tmp_path.mkdir(parents=True)
                    capsys.readouterr()
                    source = make_source(tmp_path)
                    if case_id == 'test_planning_is_read_only_and_publication_is_content_addressed':
                        parent = tmp_path / "releases"
                        plan = releases.plan_tree(source, parent)
                        assert not parent.exists()
                        result = releases.publish(plan)
                        release = Path(result["root"])
                        assert result["created"] is True
                        assert release.name == plan["releaseId"]
                        assert (release / "package/설명.txt").read_text(encoding="utf-8") == "정확한 UTF-8 자료\n"
                        assert releases.verify(release)["manifest"] == plan["manifest"]
                        assert releases.publish(plan)["created"] is False
                        (source / "entry.py").write_text("print('new')\n", encoding="utf-8")
                        assert (release / "entry.py").read_text(encoding="utf-8") == "print('ready')\n"
                        assert releases.verify(release)
                    if case_id == 'test_changed_source_and_added_source_file_require_a_new_plan':
                        plan = releases.plan_tree(source, tmp_path / "releases")
                        (source / "new.txt").write_text("new", encoding="utf-8")
                        with pytest.raises(releases.ReleaseError, match="source changed"):
                            releases.publish(plan)
                        assert not (tmp_path / "releases").exists()
                    if case_id == 'test_explicit_files_do_not_copy_unselected_state':
                        plan = releases.plan_tree(source, tmp_path / "releases", files=["entry.py"])
                        (source / "local.json").write_text("{}", encoding="utf-8")
                        result = releases.publish(plan)
                        assert sorted(path.name for path in Path(result["root"]).iterdir()) == [releases.MANIFEST, "entry.py"]
                    if case_id == 'test_source_change_during_copy_never_publishes':
                        parent = tmp_path / "releases"
                        plan = releases.plan_tree(source, parent)
                        original = releases.shutil.copyfileobj

                        def mutate(reader, writer):
                            original(reader, writer)
                            (source / "new.txt").write_text("concurrent", encoding="utf-8")

                        monkeypatch.setattr(releases.shutil, "copyfileobj", mutate)
                        with pytest.raises(releases.ReleaseError, match="while copying"):
                            releases.publish(plan)
                        assert list(parent.iterdir()) == []

