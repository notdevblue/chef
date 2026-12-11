"""Resolve which adapter registry a host should read.

In-place checkout detection stays in adapters.py so tests can replace that one
function. This module owns every other registry location.
"""

import os
from typing import NamedTuple

from chef.guards.contracts import REGISTRY_ENV, REPO_ENV, USER_CONFIG_ENV
from chef.runtimes.hermes.home import active_home


class Registry(NamedTuple):
    path: str
    source: str


def _off(message):
    from chef.guards.adapters import GuardOff

    raise GuardOff(message)


def han_repo_adapters_dir():
    repo = os.environ.get(REPO_ENV, "").strip()
    if not repo:
        return ""
    path = os.path.abspath(os.path.join(repo, "adapters"))
    if not os.path.isdir(path):
        _off(f"HAN_REPO/adapters 없음: {path}")
    return path


def hermes_registry_dir():
    return os.path.abspath(active_home() / "chef" / "adapters")


def registry_missing_message(runtime, *, project=None, tried=()):
    from chef.guards import adapters as guard

    parts = list(tried)
    if runtime == "hermes":
        parts.append(f"HERMES_HOME/chef/adapters={hermes_registry_dir()}")
    elif runtime == "codex":
        parts.append("Codex config.toml shell_environment_policy.set.HAN_ADAPTERS_DIR")
    elif runtime == "grok":
        parts.append("HAN_REPO/adapters")
    else:
        parts.append(f"{USER_CONFIG_ENV} (Claude adapters_dir)")
    env_value = os.environ.get(REGISTRY_ENV, "")
    parts.insert(0, f"{REGISTRY_ENV}={env_value or 'unset'}")
    inplace = guard.in_place_adapters_dir()
    if os.path.isdir(inplace) and not guard.project_may_use_in_place(project):
        parts.append(f"in-place={inplace} (건너뜀: 이 프로젝트는 chef 저장소가 아님)")
    elif os.path.isdir(inplace):
        parts.append(f"in-place={inplace}")
    return "레지스트리 경로 미설정 (" + "; ".join(parts) + ")"


def codex_config_registry_dir():
    codex_home = os.environ.get("CODEX_HOME") or os.path.join(os.path.expanduser("~"), ".codex")
    path = os.path.join(codex_home, "config.toml")
    try:
        os.stat(path)
    except FileNotFoundError:
        return ""
    except OSError as error:
        _off(f"Codex config.toml 접근 실패 ({path}: {error})")
    try:
        import tomllib
    except ImportError:
        _off(f"Codex config.toml 을 읽으려면 Python 3.11 이상이 필요함 ({path})")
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


def resolve_registry(runtime="claude", *, project=None):
    """Single registry-path resolver for CLI, plugins, chef_slot, and mission entry.

    External launchers call this instead of keeping a private copy, so start
    and later sessions agree on the path. The in-tree example adapters/
    folder is never a silent fallback for a real project. Launchers also must
    not create a per-slot adapter directory, prepend registry entries, or write a
    per-slot overlay or local.json. Slot differences are path substitution only.
    """
    from chef.guards import adapters as guard

    sources = [("env", REGISTRY_ENV)]
    if runtime == "claude":
        sources.append(("userConfig", USER_CONFIG_ENV))
    for source, variable in sources:
        configured = os.environ.get(variable)
        if configured:
            return Registry(os.path.abspath(configured), source)
    if runtime == "codex":
        configured = codex_config_registry_dir()
        if configured:
            return Registry(os.path.abspath(configured), "codexConfig")
    if runtime == "grok":
        configured = han_repo_adapters_dir()
        if configured:
            return Registry(configured, "hanRepo")
    if runtime == "hermes":
        return Registry(hermes_registry_dir(), "hermesHome")
    if guard.project_may_use_in_place(project):
        return Registry(os.path.abspath(guard.in_place_adapters_dir()), "in-place")
    return Registry("", "none")


def registry_dir(runtime="claude", *, project=None):
    return resolve_registry(runtime, project=project).path


def registry_adapter_path(name, runtime="claude", *, project=None):
    return os.path.join(registry_dir(runtime, project=project), name, "adapter.json")
