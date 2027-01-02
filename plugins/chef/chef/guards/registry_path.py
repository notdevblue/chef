"""Resolve which adapter registry a host should read.

In-place checkout detection stays in adapters.py so tests can replace that one
function. This module owns every other registry location.
"""

import json
import os
import tomllib
from typing import NamedTuple

from chef.guards.contracts import REGISTRY_ENV, REPO_ENV, USER_CONFIG_ENV
from chef.locations import codex_home


class Registry(NamedTuple):
    path: str
    source: str


def _off(message):
    from chef.guards.adapters import GuardOff

    raise GuardOff(message)


def repo_adapters_dir():
    repo = os.environ.get(REPO_ENV, "").strip()
    if not repo:
        return ""
    path = os.path.abspath(os.path.join(repo, "adapters"))
    if not os.path.isdir(path):
        _off(f"HAN_REPO/adapters 없음: {path}")
    return path


def registry_missing_message(runtime, *, project=None, tried=()):
    from chef.guards import adapters as guard

    parts = list(tried)
    parts.append(f"{USER_CONFIG_ENV} (Claude adapters_dir)")
    parts.append("Codex config.toml shell_environment_policy.set.HAN_ADAPTERS_DIR")
    parts.append("HAN_REPO/adapters")
    env_value = os.environ.get(REGISTRY_ENV, "")
    parts.insert(0, f"{REGISTRY_ENV}={env_value or 'unset'}")
    inplace = guard.in_place_adapters_dir()
    if os.path.isdir(inplace) and not guard.project_may_use_in_place(project):
        parts.append(f"in-place={inplace} (건너뜀: 이 프로젝트는 chef 저장소가 아님)")
    elif os.path.isdir(inplace):
        parts.append(f"in-place={inplace}")
    return "레지스트리 경로 미설정 (" + "; ".join(parts) + ")"


def codex_config_registry_dir():
    home = codex_home()
    path = os.path.join(home, "config.toml")
    try:
        os.stat(path)
    except FileNotFoundError:
        return ""
    except OSError as error:
        _off(f"Codex config.toml 접근 실패 ({path}: {error})")
    try:
        with open(path, "rb") as config_file:
            config = tomllib.load(config_file)
    except FileNotFoundError:
        return ""
    except (OSError, ValueError) as error:
        _off(f"Codex config.toml 읽기 실패 ({path}: {error})")
    policy = config.get("shell_environment_policy", {})
    if not isinstance(policy, dict):
        _off(f"Codex config.toml 형식 오류 ({path}): shell_environment_policy 는 객체여야 함")
    values = policy.get("set", {})
    if not isinstance(values, dict):
        _off(f"Codex config.toml 형식 오류 ({path}): shell_environment_policy.set 는 객체여야 함")
    configured = values.get(REGISTRY_ENV, "")
    if configured == "":
        return ""
    if not isinstance(configured, str):
        _off(f"Codex config.toml 형식 오류 ({path}): {REGISTRY_ENV} 는 문자열이어야 함")
    return configured


def claude_plugin_registry_dir():
    configured = os.environ.get(USER_CONFIG_ENV, "").strip()
    if configured:
        return configured
    home = os.environ.get("CLAUDE_CONFIG_DIR") or os.path.join(os.path.expanduser("~"), ".claude")
    try:
        with open(os.path.join(home, "settings.json"), encoding="utf-8") as handle:
            configs = json.load(handle).get("pluginConfigs")
    except (OSError, ValueError, AttributeError):
        return ""
    for key, value in configs.items() if isinstance(configs, dict) else ():
        options = value.get("options") if isinstance(value, dict) else None
        configured = options.get("adapters_dir") if isinstance(options, dict) else ""
        if isinstance(key, str) and key.split("@", 1)[0] == "chef" and isinstance(configured, str) and configured.strip():
            return configured.strip()
    return ""


def resolve_registry(runtime="claude", *, project=None):
    """Single registry-path resolver for CLI, plugins, chef_slot, and mission entry.

    External launchers call this instead of keeping a private copy, so start
    and later sessions agree on the path. The in-tree example adapters/
    folder is never a silent fallback for a real project. Launchers also must
    not create a per-slot adapter directory, prepend registry entries, or write a
    per-slot overlay or local.json. Slot differences are path substitution only.
    """
    from chef.guards import adapters as guard

    configured = os.environ.get(REGISTRY_ENV)
    if configured:
        return Registry(os.path.abspath(configured), "env")
    configured = claude_plugin_registry_dir()
    if configured:
        return Registry(os.path.abspath(configured), "userConfig")
    configured = codex_config_registry_dir()
    if configured:
        return Registry(os.path.abspath(configured), "codexConfig")
    configured = repo_adapters_dir()
    if configured:
        return Registry(configured, "hanRepo")
    if guard.project_may_use_in_place(project):
        return Registry(os.path.abspath(guard.in_place_adapters_dir()), "in-place")
    return Registry("", "none")


def registry_dir(runtime="claude", *, project=None):
    return resolve_registry(runtime, project=project).path


def registry_adapter_path(name, runtime="claude", *, project=None):
    return os.path.join(registry_dir(runtime, project=project), name, "adapter.json")
