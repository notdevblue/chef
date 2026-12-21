"""Cross-runtime worker control shared by Claude, Codex and Grok."""

import argparse
import json
import os
import sys
from pathlib import Path

from chef.cli.input_json import stdin_object
from chef.guards.adapters import GuardOff
from chef.infrastructure.errors import UsageError
from chef.mission.contracts import StateError
from chef.verification.contracts import VerificationError

from chef.workers import controller
from chef.workers.store import Store, open_store
from chef.infrastructure.storage import atomic_write_json, atomic_write_text
from chef.mission import owner_commands

REQUEST_PREFLIGHT_API_VERSION = 1


def error_payload(error):
    """Admission and worker failures keep their code and backoff expiry."""
    payload = {"error": str(error)}
    code = getattr(error, "code", None)
    if isinstance(code, str):
        payload["errorCode"] = code
    if getattr(error, "retry_after", None) is not None:
        payload["retryAfter"] = error.retry_after
    unavailable = getattr(error, "unavailable", None)
    if isinstance(unavailable, list) and unavailable:
        payload["unavailable"] = unavailable
    payload.update({"next": error.next_command} if getattr(error, "next_command", None) else {})
    return payload


def summary(value, store, *, coordinator=False):
    """Keep the coordinator summary to status, unit, role, runtime and resultFile."""
    if coordinator:
        from chef.workers.dispatch import command
        request, result = value["request"], value.get("result") if isinstance(value.get("result"), dict) else {}
        text = next((item for item in (result.get("result"), result.get("error")) if isinstance(item, str) and item), "")
        route = (value.get("route") or {}).get("runtime")
        body = {"status": value["status"], "unit": request["unit"], "role": request["role"], **({"runtime": route} if route else {})}
        if text and value["status"] not in ("reserved", "running"):
            relative = f"details/dispatch/{request['unit']}-{request['role']}.txt"
            try:
                _, owner = controller.ownership(request)
                atomic_write_text(Path(owner["state"]) / owner["mission"] / relative, text if text.endswith("\n") else text + "\n", create_parents=True)
                body["resultFile"] = relative
            except (OSError, ValueError, RuntimeError):
                pass
        step = {"needs-inspection": "--reconcile", "failed": "--retry", "cancelled": "--retry"}.get(value["status"])
        if step:
            body["next"] = command(["dispatch", request["unit"], "--role", request["role"], step], request.get("ownerRuntime", ""))
        return body
    fields = ("key", "status", "native", "actualRole", "route", "created", "cancellationRequested",
              "cancelNative", "instruction", "reviewRecord")
    output = {name: value[name] for name in fields if name in value}
    if "token" in value:
        output["token"] = value["token"]
    output["mode"] = value["request"].get("mode", "auto")
    output["explicitRolePreferences"] = value["request"].get("explicitRolePreferences", {})
    if value["request"].get("managedExecution"):
        output["execution"] = "supervised"
    output["allowedRuntimes"] = value["request"].get("allowedRuntimes", list(controller.RUNTIMES))
    frozen = value["request"].get("resolvedRoleSettings")
    if isinstance(frozen, dict) and frozen:
        output["roleRuntimes"] = frozen
    if "allowedProfiles" in value["request"]:
        output["allowedProfiles"] = value["request"]["allowedProfiles"]
    output["details"] = str(controller.attempt_directory(store, value))
    if value.get("native") and value.get("status") in ("reserved", "running"):
        output["brief"] = value.get("brief", value["request"]["prompt"])
    result = value.get("result")
    if isinstance(result, dict):
        result_path = store.root / "details" / ("result-" + controller.digest(result) + ".json")
        if not result_path.exists():
            atomic_write_json(result_path, public_result(result, result_path), create_parents=True)
        output["details"] = str(result_path)
    return output


def public_result(result, result_path):
    """Lead with the outcome and park bulky snapshot hashes in a sidecar."""
    snapshots = {name: result[name] for name in ("before", "after", "files") if name in result}
    compact = {key: item for key, item in result.items() if key not in snapshots}
    ordered = {key: compact.pop(key) for key in ("ok", "errorCode", "error", "result", "runtime") if key in compact}
    if snapshots:
        sidecar = Path(result_path).with_name(Path(result_path).stem + "-snapshots.json")
        if not sidecar.exists():
            atomic_write_json(sidecar, snapshots, create_parents=True)
        ordered["snapshotFile"] = str(sidecar)
        ordered["snapshotDigest"] = controller.digest(snapshots)
    ordered.update(compact)
    return ordered


def unit_options(parser):
    parser.add_argument("--role")
    parser.add_argument("--runtime", choices=controller.RUNTIMES,
                        help="owning coordinator runtime; this does not select the worker runtime")
    parser.add_argument("--session", help="current coordinator session ID")
    parser.add_argument("--request-id", help="stable ID for retrying this same dispatch")
    parser.add_argument("--project")
    parser.add_argument("--file", action="append", help="select an approved implementation file")
    parser.add_argument("--input-path", action="append", help="additional read-only input to fingerprint")
    parser.add_argument("--required-tool", action="append")
    parser.add_argument("--previous", help="prior job key for same-role follow-up work")
    parser.add_argument("--prompt", help="extra instructions specific to this worker")
    parser.add_argument("--review-kind", choices=("poc", "unit", "integration"))
    parser.add_argument("--receipt", help="review receipt, defaults to the latest successful verification")
    parser.add_argument(
        "--mode", choices=controller.MODES,
        help="worker runtime: auto (config priority), native (this host), claude, codex, or grok",
    )
    parser.add_argument("--worker-runtime", choices=controller.RUNTIMES,
                        help="pin the worker to this runtime; omit to keep auto priority routing")
    parser.add_argument("--profile", help="pin a registered account profile, or auto")
    parser.add_argument("--allowed-profile", action="append", help="restrict eligible registered accounts")
    parser.add_argument("--stage", choices=("initial", "followup", "escalated"), default=None)


class _StrictParser(argparse.ArgumentParser):
    def __init__(self, *args, **kwargs):
        kwargs["allow_abbrev"] = False
        kwargs["add_help"] = False
        super().__init__(*args, **kwargs)

    def error(self, message):
        raise ValueError("invalid worker command: " + message)


def argument_parser(*, strict=False):
    """Return the CLI grammar without opening worker state or running a job."""
    parser = (_StrictParser if strict else argparse.ArgumentParser)(description=__doc__)
    parser.add_argument("--home", help="private shared worker state directory")
    sub = parser.add_subparsers(dest="command", required=True)
    dispatch = sub.add_parser("dispatch", allow_abbrev=False)
    dispatch.add_argument("unit", nargs="?", help="dispatch from the saved unit brief and ACTIVE mission")
    dispatch.add_argument("--request", help="explicit request JSON file, or - for standard input")
    dispatch.add_argument("--stored-brief", action="store_true", help="reuse the approved unit brief")
    unit_options(dispatch)
    dispatch.add_argument("--host-role", action="append")
    dispatch.add_argument("--host-tool", action="append")
    run = sub.add_parser("run", allow_abbrev=False, help="dispatch and collect a supervised worker")
    run.add_argument("unit")
    unit_options(run)
    run.set_defaults(host_role=None, host_tool=None, stored_brief=False)
    run.add_argument("--record-review", action="store_true", help="record the completed bound review automatically")
    for name in ("native-result", "supervise"):
        command = sub.add_parser(name)
        command.add_argument("--key", required=True)
        command.add_argument("--token", required=True)
        command.add_argument("--details", action="store_true", help="include the complete stored request and result")
        if name == "native-result":
            command.add_argument("--result", required=True, help="result JSON file, or - for standard input")
    return parser


def run_request(args):
    """Build the registered unit request, without health, admission or launch."""
    from chef.workers.unit_requests import build

    if args.command != "run":
        raise ValueError("expected the worker run operation")
    request = build(args, managed=True)
    request["managedExecution"] = True
    if args.record_review:
        request["recordReview"] = True
    return _dispatch_options(args, request)


def request_for_run(argv):
    """Strict, read-only command preflight shared with policy extensions."""
    args = argument_parser(strict=True).parse_args(argv)
    request = run_request(args)
    args.logical_role = controller.role_name(args.role)
    return args, request


def _dispatch_options(args, request):
    worker = getattr(args, "worker_runtime", None)
    mode = getattr(args, "mode", None)
    if worker and mode and mode not in ("auto", worker):
        raise ValueError("--worker-runtime conflicts with --mode")
    if worker:
        request["mode"] = worker
    for field, name in (("mode", "mode"), ("profile", "profile"),
                        ("allowed_profile", "allowedProfiles"), ("stage", "stage")):
        value = getattr(args, field)
        if value is not None and not (field == "mode" and worker):
            request[name] = value
    return request


def dispatch_request(args):
    """Build a saved-unit dispatch request without admission or worker state."""
    from chef.workers.unit_requests import build

    if args.command != "dispatch" or not args.unit or args.request:
        raise ValueError("dispatch preflight requires a saved unit, without --request")
    return _dispatch_options(args, build(args))


def request_for_dispatch(argv):
    """Strict saved-unit preflight shared by the CLI and policy extensions."""
    args = argument_parser(strict=True).parse_args(argv)
    request = dispatch_request(args)
    args.logical_role = controller.role_name(args.role)
    return args, request


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    args = argument_parser().parse_args(argv)
    try:
        exit_code = 0
        if args.command == "run":
            request = run_request(args)
        elif args.command == "dispatch":
            if bool(args.unit) == bool(args.request):
                raise ValueError("supply a unit or --request, exactly one")
            if args.unit:
                request = dispatch_request(args)
            else:
                if any(getattr(args, field) is not None for field in (
                    "role", "runtime", "session", "request_id", "project", "file", "input_path",
                    "host_role", "host_tool", "required_tool", "previous", "prompt", "review_kind", "receipt",
                )):
                    raise ValueError("unit dispatch options cannot be combined with --request")
                request = stdin_object() if args.request == "-" else controller.read_json(args.request)
                if args.stored_brief:
                    request["useStoredBrief"] = True
                request = _dispatch_options(args, request)
        if args.command in ("run", "dispatch"):
            _owner_operation(argv, request)
            store = Store(args.home) if args.home else open_store(request)
            value = controller.dispatch(request, store=store)
            if args.command == "run" and (value["status"] in ("failed", "cancelled", "needs-inspection") or value.get(
                    "reviewRecord", {}).get("status") in ("blocked", "interrupted")):
                exit_code = 1
        else:
            store = _store_for_key(args.key, args.home)
            value = _existing_operation(args, store)
        report = value if getattr(args, "details", False) else summary(value, store)
        print(json.dumps(report, ensure_ascii=False))
        return exit_code
    except (OSError, ValueError, RuntimeError, GuardOff, UsageError, StateError, VerificationError) as error:
        print(json.dumps(error_payload(error), ensure_ascii=False))
        return 1


def _owner_operation(argv, request):
    owner_commands.consume("worker", argv, project=request.get("project"), mission=request.get("mission"),
                           runtime=request.get("ownerRuntime"), session=request.get("ownerSession"))


def _store_for_key(key, home):
    if home:
        return Store(home)
    from chef.infrastructure import configuration
    from chef.workers import admission
    from chef.workers.store import machine_directory
    try:
        roots = admission.known_stores(configuration.locate(os.getcwd()).project)
    except (OSError, ValueError, UsageError):
        roots = [machine_directory()]
    for root in roots:
        try:
            found = Store(root, create=False)
            if found.path.is_file() and found.inspect_records(key=key):
                return found
        except (OSError, ValueError):
            continue
    return Store()


def _existing_operation(args, store):
    if args.command == "native-result":
        result = stdin_object() if args.result == "-" else controller.read_json(args.result)
        return controller.native_result(args.key, args.token, result, store=store)
    return controller.supervise(args.key, args.token, store=store)
