"""Native filesystem identity and containment, with entirely synthetic paths."""

import json
import os

import pytest

from chef.guards.adapters import root_matches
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
    assert not inside_real_root(directory, shortcut / "future")
    assert inside_root(directory, shortcut / "future")
    assert not inside_real_root(directory, outside)

def test_missing_path_is_not_current_directory(tmp_path):
    assert not same_path("", tmp_path)

def test_volume_identity_is_one_key_for_both_windows_device_widths(monkeypatch):
    # Python 3.12 reports the 64-bit volume serial; 3.11 its low 32 bits.
    wide, narrow = type("Stat", (), {"st_dev": (7 << 32) | 0xCCDDEEFF, "st_ino": 42}), \
        type("Stat", (), {"st_dev": 0xCCDDEEFF, "st_ino": 42})
    monkeypatch.setattr(os, "name", "nt")
    assert volume_identity(wide) == volume_identity(narrow) == [0xCCDDEEFF, 42]
