"""Cross-runtime worker control shared by Claude, Codex and Grok."""

import argparse
import json
import time

from chef.cli.input_json import stdin_object
from chef.guards.adapters import GuardOff
from chef.infrastructure.errors import UsageError
from chef.mission.contracts import StateError
from chef.verification.contracts import VerificationError

from chef.workers import controller
from chef.workers.store import Store
from chef.infrastructure.storage import atomic_write_json


def summary(value, store):
    """Keep polling output small while preserving complete local evidence."""
    fields = ("key", "token", "status", "native", "actualRole", "route", "created", "cancellationRequested",
              "cancelNative", "instruction", "reviewRecord")
    output = {name: value[name] for name in fields if name in value}
    output["mode"] = value["request"].get("mode", "auto")
    if value["request"].get("managedExecution"):
        output["execution"] = "supervised"
    output["allowedRuntimes"] = value["request"].get("allowedRuntimes", list(controller.RUNTIMES))
    if "allowedProfiles" in value["request"]:
        output["allowedProfiles"] = value["request"]["allowedProfiles"]
    directory = controller.attempt_directory(store, value)
    output["details"] = str(directory)
    if value.get("native") and value.get("status") in ("reserved", "running"):
        output["brief"] = value.get("brief", value["request"]["prompt"])
    result = value.get("result")
    if isinstance(result, dict):
        result_path = store.root / "details" / ("result-" + controller.digest(result) + ".json")
        if not result_path.exists():
            atomic_write_json(result_path, result, create_parents=True)
        output["details"] = str(result_path)
        compact = {name: result[name] for name in ("ok", "errorCode", "session_id", "exit_code") if name in result}
        if "stages" in result:
            compact["stages"] = result["stages"]
        if isinstance(result.get("projectLifecycle"), dict):
            compact["projectLifecycle"] = {key: result["projectLifecycle"][key]
                                           for key in ("event", "seconds") if key in result["projectLifecycle"]}
        truncated = False
        for name in ("result", "error"):
            text = result.get(name)
            if isinstance(text, str):
                compact[name] = text[:2000]
                truncated = truncated or len(text) > 2000
        for name in ("evidence", "files"):
            evidence = result.get(name)
            if isinstance(evidence, dict):
                compact[name] = dict(list(evidence.items())[:20])
                truncated = truncated or len(evidence) > 20
        compact["truncated"] = truncated
        if value["request"].get("reviewBinding") and result.get("ok") is True:
            compact["review"] = {"findingsCount": len(result["review"]["findings"]),
                                 "resolvedCount": len(result["review"]["resolvedIds"])}
        output["result"] = compact
    return output


def unit_options(parser):
    parser.add_argument("--role")
    parser.add_argument("--runtime", choices=controller.RUNTIMES)
    parser.add_argument("--session", help="current coordinator session ID")
    parser.add_argument("--request-id", help="stable operation ID; unit requests derive one when omitted")
    parser.add_argument("--project")
    parser.add_argument("--file", action="append", help="select an approved implementation file")
    parser.add_argument("--input-path", action="append", help="additional read-only input to fingerprint")
    parser.add_argument("--required-tool", action="append")
    parser.add_argument("--previous", help="prior job key for same-role follow-up work")
    parser.add_argument("--prompt", help="extra instructions specific to this worker")
    parser.add_argument("--review-kind", choices=("poc", "unit", "integration"))
    parser.add_argument("--receipt", help="review receipt, defaults to the latest successful verification")
    parser.add_argument("--mode", choices=controller.MODES, help="choose the eligible worker service")
    parser.add_argument("--profile", help="pin a registered account profile, or auto")
    parser.add_argument("--allowed-profile", action="append", help="restrict eligible registered accounts")


def parse_args(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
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
    run.add_argument("--close-low", action="store_true", help="have reviewer-small check and close the current Low IDs")
    run.add_argument("--wait-seconds", type=int, default=0, help="wait for the result, 0 returns the dispatched key")
    prepare = sub.add_parser("prepare", allow_abbrev=False, help="validate a stored unit without starting a worker")
    prepare.add_argument("unit")
    unit_options(prepare)
    prepare.set_defaults(host_role=None, host_tool=None, stored_brief=False)
    sequence = sub.add_parser("sequence", allow_abbrev=False, help="execute an explicit stored-unit phase sequence")
    sequence.add_argument("unit")
    unit_options(sequence)
    sequence.add_argument("--step", action="append", required=True,
                          choices=("research", "implement", "implementSmall", "verify", "review", "reviewSmall"))
    sequence.add_argument("--wait-seconds", type=int, default=30)
    sequence.add_argument("--close-low", action="store_true")
    sequence.set_defaults(host_role=None, host_tool=None, stored_brief=False)
    many = sub.add_parser("wait-many", allow_abbrev=False, help="collect several local jobs in one bounded wait")
    many.add_argument("--key", action="append", required=True)
    many.add_argument("--seconds", type=int, default=30)
    for name in ("status", "wait", "cancel", "native-result", "recover-owner", "reconcile", "supervise"):
        command = sub.add_parser(name)
        command.add_argument("--key", required=True)
        command.add_argument("--details", action="store_true", help="include the complete stored request and result")
        if name not in ("status", "wait"):
            command.add_argument("--token", required=True)
        if name == "native-result":
            command.add_argument("--result", required=True, help="result JSON file, or - for standard input")
        if name == "wait":
            command.add_argument("--seconds", type=int, default=30)
        if name == "recover-owner":
            command.add_argument("--runtime", choices=controller.RUNTIMES, required=True)
            command.add_argument("--session", required=True)
        if name == "reconcile":
            command.add_argument("--evidence", action="append", required=True)
    return parser.parse_args(argv)


def main(argv=None):
    args = parse_args(argv)
    try:
        store = Store(args.home)
        exit_code = 0
        if args.command == "sequence":
            from chef.workers.sequence import run

            value = run(args, store)
            print(json.dumps(value, ensure_ascii=False))
            return 1 if value["status"] in ("failed", "cancelled", "needs-inspection", "needs-decision") else 0
        elif args.command == "prepare":
            from chef.workers.unit_requests import build

            request, _, _ = controller.prepare(build(args))
            print(json.dumps({"status": "prepared", "requestId": request["requestId"],
                              "unit": request["unit"], "role": request["actualRole"],
                              "files": request["files"], "inputPaths": request["inputPaths"],
                              "verification": request.get("verification"), "started": False}, ensure_ascii=False))
            return 0
        elif args.command == "wait-many":
            if not 0 <= args.seconds <= 3600 or not 1 <= len(args.key) <= 100 or len(set(args.key)) != len(args.key):
                raise ValueError("wait-many needs 1..100 unique keys and seconds 0..3600")
            deadline = time.monotonic() + args.seconds
            while True:
                jobs = [controller.status(key, store=store) for key in args.key]
                pending = [job for job in jobs if job["status"] in ("reserved", "running")]
                if not pending or time.monotonic() >= deadline:
                    break
                time.sleep(min(0.1, max(0, deadline - time.monotonic())))
            print(json.dumps({"jobs": [summary(job, store) for job in jobs], "pending": len(pending)}, ensure_ascii=False))
            return 1 if any(job["status"] in ("failed", "cancelled", "needs-inspection") for job in jobs) else 0
        elif args.command == "run":
            from chef.workers.unit_requests import build

            if not 0 <= args.wait_seconds <= 3600:
                raise ValueError("--wait-seconds must be 0..3600")
            request = build(args)
            request["managedExecution"] = True
            if args.record_review or args.close_low:
                request["recordReview"] = True
            if args.close_low:
                request["closeLow"] = True
            if args.mode is not None:
                request["mode"] = args.mode
            if args.profile is not None:
                request["profile"] = args.profile
            if args.allowed_profile is not None:
                request["allowedProfiles"] = args.allowed_profile
            value = controller.dispatch(request, store=store)
            value = (controller.wait(value["key"], seconds=args.wait_seconds, store=store)
                     if args.wait_seconds else controller.status(value["key"], store=store))
            if value.get("reviewRecord", {}).get("status") == "interrupted":
                value = controller.finalize_review(store, value)
            if value["status"] in ("failed", "cancelled", "needs-inspection") or value.get(
                "reviewRecord", {}
            ).get("status") in ("blocked", "interrupted"):
                exit_code = 1
        elif args.command == "dispatch":
            if bool(args.unit) == bool(args.request):
                raise ValueError("supply a unit or --request, exactly one")
            if args.unit:
                from chef.workers.unit_requests import build

                request = build(args)
            else:
                if any(getattr(args, field) is not None for field in (
                    "role", "runtime", "session", "request_id", "project", "file", "input_path",
                    "host_role", "host_tool", "required_tool", "previous", "prompt", "review_kind", "receipt",
                )):
                    raise ValueError("unit dispatch options cannot be combined with --request")
                request = stdin_object() if args.request == "-" else controller.read_json(args.request)
                if args.stored_brief:
                    request["useStoredBrief"] = True
            if args.mode is not None:
                request["mode"] = args.mode
            if args.profile is not None:
                request["profile"] = args.profile
            if args.allowed_profile is not None:
                request["allowedProfiles"] = args.allowed_profile
            value = controller.dispatch(request, store=store)
        elif args.command == "status":
            value = controller.status(args.key, store=store)
        elif args.command == "cancel":
            value = controller.cancel(args.key, args.token, store=store)
        elif args.command == "wait":
            value = controller.wait(args.key, seconds=args.seconds, store=store)
        elif args.command == "recover-owner":
            value = controller.recover_owner(args.key, args.token, args.runtime, args.session, store=store)
        elif args.command == "reconcile":
            value = controller.reconcile(args.key, args.token, args.evidence, store=store)
        elif args.command == "native-result":
            result = stdin_object() if args.result == "-" else controller.read_json(args.result)
            value = controller.native_result(args.key, args.token, result, store=store)
        else:
            value = controller.supervise(args.key, args.token, store=store)
        print(json.dumps(value if getattr(args, "details", False) else summary(value, store), ensure_ascii=False))
        return exit_code
    except (OSError, ValueError, RuntimeError, GuardOff, UsageError, StateError, VerificationError) as error:
        print(json.dumps({"error": str(error)}, ensure_ascii=False))
        return 1
