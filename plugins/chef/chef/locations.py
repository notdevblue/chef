"""Installed resources, independent of working directory and source layout."""

import os
from pathlib import Path

PLUGIN_ROOT = Path(__file__).resolve().parents[1]


def codex_home(environment=None):
    env = os.environ if environment is None else environment
    selected = env.get("CODEX_HOME")
    if isinstance(selected, str) and selected:
        return selected
    return os.path.join(os.path.expanduser("~"), ".codex")
