"""Inspect effective model settings and register missing Codex roles."""

import argparse
import json

from chef.guards.adapters import GuardOff
from chef.infrastructure import configuration, user_config
from chef.infrastructure.errors import UsageError
from chef.workers import backends, codex_registration, role_settings


def inspect(runtime=None, role=None, *, project=None, stage="initial"):
    initialized = role_settings.ensure_global()
    result = {"global": str(user_config.path()), "initialization": initialized["status"],
              "globalExists": user_config.path().is_file(), "stage": stage, "adapters": {}, "roles": {}}
    for target in ((runtime,) if runtime else role_settings.RUNTIMES):
        adapter = {}
        if project is not None:
            located = configuration.locate(project, target)
            adapter = configuration.read_adapter(located.adapter_path, target, project=located.project)
            result["adapters"][target] = str(located.adapter_path)
        result["roles"][target] = {}
        prepared = None
        if project is not None:
            prepared = role_settings.layers(located.project, runtime=target, adapter_path=located.adapter_path)
        for selected in ((backends.role_name(role),) if role else role_settings.ROLES):
            settings = {**backends.bindings.settings(adapter, located.project if project is not None else None,
                                                    runtimes=(target,)), "stage": stage}
            config = role_settings.resolve(target, selected, stage=stage, prepared=prepared)
            row = result["roles"][target][selected] = {
                key: config[key] for key in ("model", "effort", "enabled", "priority", "sources")}
            if target == "codex":
                bare = {key: value for key, value in settings.items() if key != "resolvedRoleDefinitions"}
                try:
                    path, custom = backends.definition_path(target, selected, bare)
                except (OSError, ValueError, KeyError):
                    continue
                if not custom:
                    found = codex_registration.state(codex_registration.agents_directory() / path.name)
                    row.update(nativeRegistration=found.removeprefix("conflict: "),
                               nativeRegistrationRequired=found != "registered")
    return result


def parser():
    result = argparse.ArgumentParser(description=__doc__)
    sub = result.add_subparsers(dest="command", required=True)
    show = sub.add_parser("show")
    show.add_argument("--runtime", choices=role_settings.RUNTIMES)
    show.add_argument("--role", choices=role_settings.ROLES)
    show.add_argument("--project", help="include the selected project's role definitions and overrides")
    show.add_argument("--stage", choices=role_settings.STAGES, default="initial")
    register = sub.add_parser("register-native")
    register.add_argument("--runtime", choices=("codex",), required=True)
    return result


def main(argv=None):
    args = parser().parse_args(argv)
    try:
        if args.command == "register-native":
            value = codex_registration.register()
        else:
            value = inspect(args.runtime, args.role, project=args.project, stage=args.stage)
        print(json.dumps(value, ensure_ascii=False))
        return 1 if value.get("conflicts") else 0
    except (OSError, ValueError, KeyError, RuntimeError, UsageError, GuardOff) as error:
        print(json.dumps({"error": str(error)}, ensure_ascii=False))
        return 1
