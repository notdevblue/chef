"""Native filesystem identity and containment, with entirely synthetic paths."""

import json
import os

import pytest

from chef.guards.adapters import AdapterNotFound, find_adapter, root_matches
from chef.guards.slot_binding import AdapterTie, select_entry, selection_warnings
from chef.infrastructure.paths import inside_real_root, inside_root, normalize_path, same_path, volume_identity

def alias(link, target):
    try:
        link.symlink_to(target, target_is_directory=True)
    except OSError:
        pytest.skip("directory symlinks are unavailable")

def test_containment_resolves_aliases_before_authorizing(tmp_path):
    directory = tmp_path / "garden"
    outside = tmp_path / "field"
    directory.mkdir()
    outside.mkdir()
    shortcut = directory / "shortcut"
    alias(shortcut, outside)
    assert root_matches(directory, directory) and not root_matches(directory, outside)
    assert root_matches(r"C:\Garden\Slot", "c:/garden/slot") and root_matches(r"C:\Garden\Slot1", r"c:\garden\*")
    assert not root_matches(r"C:\Garden\Slot", r"D:\Garden\Slot")
    assert not inside_real_root(directory, shortcut / "future")
    assert inside_root(directory, shortcut / "future")
    assert not inside_real_root(directory, outside)
    from chef.workers.context import worker_state_denial
    from chef.workers.controller import project_paths

    state, mission, cwd = directory / "state", "garden", directory
    folder = state / mission
    (folder / "drafts").mkdir(parents=True)
    (state / "ACTIVE").write_text("{}", encoding="utf-8")
    (folder / "mission.md").write_text("# Garden\n", encoding="utf-8")
    draft = "state/garden/drafts/q1.json"
    assert worker_state_denial(cwd / draft, state, mission, [draft], cwd) == ""
    assert worker_state_denial(cwd / "state/garden/details/notes.md", state, mission, ["state/garden/details/notes.md"], cwd) == ""
    assert worker_state_denial(cwd / "state/garden/details/x.json", state, mission, ["state/garden/details/x.json"], cwd) == ""
    assert worker_state_denial(cwd / "state/garden/drafts/confirm-A.json", state, mission, ["state/garden/drafts/confirm-A.json"], cwd) == ""
    assert worker_state_denial(cwd / "state/garden/drafts/other.json", state, mission, [draft], cwd)
    assert worker_state_denial(cwd / draft, state, mission, [], cwd)
    for name in ("state/ACTIVE", "state/garden/mission.md", "state/garden/units.tsv", "state/garden/questions/q.json",
                 "state/garden/details/confirm-A.json", "state/garden/details/history/x.json",
                 "state/garden/details/dispatch/x.txt", "state/garden/details/dispatch-inspection-1.json",
                 "state/garden/ref/x.json", "state/other/drafts/q1.json"):
        assert worker_state_denial(cwd / name, state, mission, [name], cwd)
    escaped = folder / "drafts/escape.json"
    try:
        escaped.symlink_to(folder / "mission.md")
        assert worker_state_denial(escaped, state, mission, ["state/garden/drafts/escape.json"], cwd)
    except OSError:
        pass
    assert project_paths(str(cwd), [draft], "files") == [draft]

def test_missing_path_is_not_current_directory(tmp_path):
    assert not same_path("", tmp_path)
    slot = tmp_path / "north-slot"
    (slot / ".chef").mkdir(parents=True)
    missing = tmp_path / "registry" / "shared" / "adapter.json"
    (slot / ".chef" / "binding.json").write_text(json.dumps({
        "schema": 1, "registry": str(tmp_path / "registry"), "adapterPath": str(missing),
    }), encoding="utf-8")
    with pytest.raises(AdapterNotFound):
        find_adapter({"cwd": str(slot), "han_runtime": "claude"})
    assert not missing.exists()

def test_volume_identity_is_one_key_for_both_windows_device_widths(monkeypatch):
    # Python 3.12 reports the 64-bit volume serial; 3.11 its low 32 bits.
    wide, narrow = type("Stat", (), {"st_dev": (7 << 32) | 0xCCDDEEFF, "st_ino": 42}), \
        type("Stat", (), {"st_dev": 0xCCDDEEFF, "st_ino": 42})
    monkeypatch.setattr(os, "name", "nt")
    assert volume_identity(wide) == volume_identity(narrow) == [0xCCDDEEFF, 42]
