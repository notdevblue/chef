"""Short, host-bound dispatch; callers never construct worker protocol files."""

import argparse
import json
import os
import re
import shlex
import time
import uuid
from pathlib import Path
from types import SimpleNamespace

from chef.guards import mission
from chef.infrastructure import configuration, user_config
from chef.infrastructure.fingerprints import execution_digest
from chef.infrastructure.locking import FileLock
from chef.infrastructure.paths import same_path
from chef.infrastructure.storage import atomic_write_json, atomic_write_text, make_private_directory
from chef.locations import PLUGIN_ROOT
from chef.workers import controller, unit_requests
from chef.workers.store import Store, reservation_released

TTL_SECONDS = 120
API_VERSION = 1


def quoted_command(argv):
    return " ".join((shlex.quote(sys_executable()), shlex.quote(str(PLUGIN_ROOT / "chef_cli.py")), *argv))


def sys_executable():
    import sys
    return sys.executable


def follow(unit, role, *flags):
    return quoted_command(["dispatch", unit, "--role", role, *flags])


def fail(message, nxt):
    error = ValueError(f"{message}: {nxt}" if nxt else message)
    error.next_command = nxt
    raise error


class _Parser(argparse.ArgumentParser):
    def error(self, message):
        fail(message, quoted_command(["dispatch", "--help"]))


def parser():
    value = _Parser(
        prog="python chef_cli.py dispatch",
        usage="%(prog)s UNIT --role ROLE [--wait] [--prompt TEXT] [--retry] [--cancel] [--reconcile] [--file PATH]",
        description="Send the stored unit, or collect it.",
        epilog="Config chooses the worker runtime. There is no --runtime on this command.\n"
               "One command from the project root: no pipes, substitution, or cd.\n"
               "Stdout is one JSON object: status, unit, role, runtime, resultFile.\n"
               "If another command is required, next is that exact command.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        allow_abbrev=False,
    )
    value.add_argument("unit")
    value.add_argument("--role", required=True, help="researcher, dev-small, dev-medium, verifier, code-reviewer, reviewer-small (research, implement, implementSmall, verify, review, audit, reviewSmall accepted)")
    value.add_argument("--prompt", default="", help="extra text stored on send; omit this on collect")
    value.add_argument("--file", action="append", help="approved write path from the unit brief, not a prompt file")
    value.add_argument("--input-path", action="append", help=argparse.SUPPRESS)
    value.add_argument("--mode", choices=controller.MODES, help=argparse.SUPPRESS)
    value.add_argument("--profile", help=argparse.SUPPRESS)
    value.add_argument("--stage", choices=("initial", "followup", "escalated"), help=argparse.SUPPRESS)
    value.add_argument("--close-low", action="store_true", help=argparse.SUPPRESS)
    value.add_argument("--wait", action="store_true", help="wait until the job finishes (up to 3600s) and write details/dispatch/<unit>-<role>.txt")
    action = value.add_mutually_exclusive_group()
    action.add_argument("--cancel", action="store_true")
    action.add_argument("--reconcile", action="store_true", help="record stopped partial edits, then the job can be retried")
    action.add_argument("--retry", action="store_true", help="new attempt after completed, failed, or cancelled")
    return value


def arguments(argv):
    args = parser().parse_args(argv)
    try:
        args.role = controller.role_name(args.role)
    except ValueError as error:
        fail(str(error), quoted_command(["dispatch", "--help"]))
    if args.close_low and args.role != "reviewer-small":
        fail("--close-low requires reviewer-small", quoted_command(["dispatch", "--help"]))
    return args


def invocation(command, tool):
    """Recognize this bundle's literal command, never a string inside a search."""
    from chef.guards.commands import control_invocation, tokens
    from chef.guards.shell import command_fragments

    found = [(script, argv) for script, argv in control_invocation(command, tool)
             if Path(script).name == "chef_cli.py" and argv[:1] == ["dispatch"]]
    if not found:
        return None
    bare = quoted_command(found[0][1]) if len(found) == 1 else quoted_command(["dispatch", "--help"])
    if len(found) != 1 or len(command_fragments(command, tool)) != 1:
        fail("chef dispatch must run as one standalone command", bare)
    script, argv = found[0]
    bare = quoted_command(argv)
    values = tokens(command)
    masked = re.sub(r'''"[^"\r\n]*"|'[^'\r\n]*' ''', "", command, flags=re.VERBOSE)
    masked = masked.lstrip().removeprefix("&").lstrip()
    if (any(char in masked for char in ";&|><(){}\n\r") or "$" in command or "`" in command
            or not values or not re.fullmatch(r"(?:python(?:\d+(?:\.\d+)*)?|py)(?:\.exe)?",
                                             re.split(r"[\\/]", values[0])[-1], re.IGNORECASE)
            or values[1:-len(argv)] not in ([script], ["-B", script])
            or not Path(script).is_absolute() or not same_path(script, PLUGIN_ROOT / "chef_cli.py")):
        fail("use this bundle's literal standalone Python chef_cli.py dispatch command", bare)
    if any(flag in argv for flag in ("--help", "-h")):
        return None
    arguments(argv[1:])
    return argv[1:]


def receipt_path(cwd, args):
    # Queries and collection use the same unit handle; transport IDs stay private.
    identity = {"cwd": os.path.normcase(os.path.realpath(cwd)), "unit": args.unit, "role": args.role}
    return user_config.path().parent / "dispatch" / (controller.digest(identity) + ".json")


def options(args):
    return {key: value for key, value in vars(args).items() if key not in ("wait", "cancel", "reconcile", "retry")}


def current(payload, args):
    """Public extension check: inspect the caller and unit without admitting a job."""
    if (payload.get("agent_id") or payload.get("han_worker") or payload.get("han_hermes_worker")
            or not payload.get("session_id") or payload.get("han_runtime") not in controller.RUNTIMES):
        raise ValueError("chef dispatch requires the native coordinator's host identity")
    cwd = payload.get("cwd")
    located = configuration.locate(cwd, payload["han_runtime"])
    if not cwd or not same_path(cwd, located.project):
        raise ValueError("run chef dispatch from the project root")
    adapter = configuration.read_adapter(located.adapter_path, payload["han_runtime"], project=located.project)
    active = mission.read_active(mission.state_dir_of(located.project, adapter))
    if active.corrupt or active.session != payload["session_id"] or active.runtime != payload["han_runtime"]:
        raise ValueError("chef dispatch caller does not own the ACTIVE mission")
    supplied = SimpleNamespace(**vars(args), runtime=payload["han_runtime"], session=payload["session_id"],
                               project=located.project, request_id="pending-dispatch", stored_brief=False,
                               host_role=None, host_tool=None, required_tool=None, previous=None,
                               review_kind=None, receipt=None)
    if args.cancel or args.reconcile:
        request = {"project": located.project, "mission": active.id, "unit": args.unit, "role": args.role,
                   "ownerRuntime": payload["han_runtime"], "ownerSession": payload["session_id"]}
        controller.ownership(request)
        return request, {"active": active._asdict(), "adapter": controller.digest(adapter)}
    try:
        request = unit_requests.build(supplied, managed=True)
    except ValueError as error:
        fail(str(error), follow(args.unit, args.role))
    request["managedExecution"] = True
    if args.role in ("code-reviewer", "reviewer-small"):
        request["recordReview"] = True
    if args.close_low:
        request["closeLow"] = True
    for key in ("mode", "profile", "stage"):
        if getattr(args, key) is not None:
            request[key] = getattr(args, key)
    return request, {"active": active._asdict(), "adapter": controller.digest(adapter)}


def check(payload, command, tool):
    """Extension API 1: validate a short invocation without writing or admitting work."""
    argv = invocation(command, tool)
    return None if argv is None else current(payload, arguments(argv))[0]


def existing(request, store):
    submission, _ = controller.submission_paths(store, request)
    if not submission.is_file():
        return None
    return controller.status(controller.read_json(submission)["key"], store=store)


def _matches(candidate, mission, unit, role):
    return (isinstance(candidate, dict) and candidate.get("mission") == mission
            and candidate.get("unit") == unit and candidate.get("role") == role)


def _admitted(saved, mission, unit, role, store):
    """The last request that reserved a job. An unadmitted retry is not a handle."""
    if saved.get("snapshot", {}).get("active", {}).get("id") != mission:
        return None

    def accept(candidate):
        if not _matches(candidate, mission, unit, role) or existing(candidate, store) is None:
            return None
        return candidate

    found = accept(saved.get("pending")) or accept(saved.get("request"))
    if found is not None:
        return found
    request = saved.get("request")
    previous = request.get("previous") if isinstance(request, dict) else None
    if not isinstance(previous, str) or not previous:
        return None
    try:
        job = store.get(previous, reconcile=False)
    except (OSError, ValueError):
        return None
    return accept(job.get("request"))


def _continue_session(job):
    if reservation_released(job):
        return False
    session = (job.get("result") or {}).get("session_id")
    return isinstance(session, str) and bool(session.strip())


def _remember(path, command):
    """Publish the unit handle only after the attempt has a job."""
    with FileLock(str(path) + ".lock", "Chef dispatch context", timeout=10):
        saved = controller.read_json(path)
        if saved.get("request") == command and not saved.get("pending"):
            return
        if saved.get("pending") not in (None, command) and saved.get("request") != command:
            return
        atomic_write_json(path, {**saved, "request": command, "pending": None}, durable=True)


def prepare(payload, argv):
    """Called by the native hook after ordinary Chef command policy succeeds."""
    args = arguments(argv)
    request, snapshot = current(payload, args)
    path = receipt_path(payload["cwd"], args)
    make_private_directory(path.parent)
    with FileLock(str(path) + ".lock", "Chef dispatch context", timeout=10):
        saved = controller.read_json(path) if path.exists() else {}
        mission_id = snapshot["active"]["id"]
        same_mission = saved.get("snapshot", {}).get("active", {}).get("id") == mission_id
        store = Store()
        prior = _admitted(saved, mission_id, args.unit, args.role, store)
        collecting = args.cancel or args.reconcile
        attached = collecting or bool(args.wait)
        if collecting and prior is None:
            fail("no dispatch exists for this unit and role in the current mission", follow(args.unit, args.role))
        # A host can invoke the same pre-tool hook more than once for one call.
        call = payload.get("tool_use_id") or payload.get("tool_call_id") or payload.get("call_id")
        reuse = (args.retry and call and saved.get("retryCall") == call and same_mission
                 and isinstance(saved.get("pending"), dict))
        inflight = saved.get("request")
        anchor = prior or (inflight if same_mission and _matches(inflight, mission_id, args.unit, args.role)
                           and not inflight.get("previous") else None)
        pending = None
        if reuse:
            request = saved["pending"]
            pending = request
        elif anchor is not None:
            if options(args) != saved["options"] and not (attached or args.retry):
                fail("dispatch instructions changed", follow(args.unit, args.role, "--retry"))
            if (not (attached or args.retry) and anchor.get("unitContract") != request.get("unitContract")):
                fail("unit brief changed", follow(args.unit, args.role, "--retry"))
            job = existing(anchor, store)
            new_retry = args.retry and (not call or saved.get("retryCall") != call)
            if new_retry and job is not None:
                if job["status"] not in ("completed", "failed", "cancelled"):
                    fail("previous dispatch is active or needs inspection", follow(args.unit, args.role, "--reconcile"))
                request["requestId"] = str(uuid.uuid4())
                if args.role not in ("code-reviewer", "reviewer-small") and _continue_session(job):
                    request["previous"] = job["key"]
                pending = request
            else:
                request = anchor
        if request["requestId"] == "pending-dispatch":
            request["requestId"] = str(uuid.uuid4())
        atomic_write_json(path, {"schema": 1, "createdAt": time.time(), "consumed": False,
                                "implementation": execution_digest(), "snapshot": snapshot,
                                "payload": {key: payload[key] for key in ("cwd", "session_id", "han_runtime")},
                                "argv": argv, "options": saved["options"] if attached and prior is not None else options(args),
                                "request": prior if pending is not None else request, "pending": pending,
                                "retryCall": call if pending is not None else None}, durable=True)


def execute(argv):
    args = arguments(argv)
    path = receipt_path(os.getcwd(), args)
    if not path.is_file():
        fail("Chef host hook did not authorize this dispatch; use native subagents or enable the installed Chef hook",
             quoted_command(["dispatch", *argv]))
    with FileLock(str(path) + ".lock", "Chef dispatch context", timeout=10):
        saved = controller.read_json(path)
        age = time.time() - saved.get("createdAt", 0)
        if (saved.get("schema") != 1 or saved.get("consumed") or saved.get("argv") != argv
                or not 0 <= age <= TTL_SECONDS or saved.get("implementation") != execution_digest()):
            fail("dispatch host context is stale, consumed or belongs to another command", quoted_command(["dispatch", *argv]))
        payload = saved["payload"]
        if not same_path(payload["cwd"], os.getcwd()):
            raise ValueError("dispatch working directory changed")
        _, snapshot = current(payload, args)
        if snapshot != saved["snapshot"]:
            raise ValueError("mission owner or adapter changed after dispatch authorization")
        command = saved["pending"] if isinstance(saved.get("pending"), dict) else saved["request"]
        if not (args.cancel or args.reconcile):
            controller.ownership({**command, "ownerRuntime": payload["han_runtime"],
                                  "ownerSession": payload["session_id"]})
        atomic_write_json(path, {**saved, "consumed": True}, durable=True)
    request = command
    store = Store()
    job = existing(request, store)
    if job is not None:
        if reservation_released(job):
            _remember(path, request)
            return job
        if any(job["request"][key] != payload[value] for key, value in (
                ("ownerRuntime", "han_runtime"), ("ownerSession", "session_id"))):
            controller.recover_owner(job["key"], job["token"], payload["han_runtime"], payload["session_id"], store=store)
            job = controller.status(job["key"], store=store)
    if args.cancel or args.reconcile:
        if job is None:
            fail("this dispatch has not started", follow(args.unit, args.role))
        if args.cancel:
            job = controller.cancel(job["key"], job["token"], store=store)
        elif args.reconcile:
            owner = job["request"]
            _, bound = controller.ownership(owner)
            evidence = Path(bound["state"]) / owner["mission"] / "details" / ("dispatch-inspection-" + str(uuid.uuid4()) + ".json")
            atomic_write_json(evidence, {"status": job["status"], "result": job.get("result"),
                              "files": controller.observed_snapshot(owner["project"], owner["files"])}, create_parents=True)
            job = controller.reconcile(job["key"], job["token"], [str(evidence.relative_to(owner["project"]))], store=store)
    elif job is None:
        request = {**request, "ownerRuntime": payload["han_runtime"], "ownerSession": payload["session_id"]}
        job = controller.dispatch(request, store=store)
        job = controller.status(job["key"], store=store)
    _remember(path, command)
    if args.wait and job["status"] in ("reserved", "running"):
        job = controller.wait(job["key"], seconds=3600, store=store)
    if job.get("reviewRecord", {}).get("status") == "interrupted":
        job = controller.finalize_review(store, job)
    return job


def result_file(job):
    result = job.get("result") if isinstance(job.get("result"), dict) else {}
    text = result.get("result") if isinstance(result.get("result"), str) else ""
    if not text and isinstance(result.get("error"), str):
        text = result["error"]
    request = job.get("request") or {}
    if not text or job.get("status") in ("reserved", "running") or "unit" not in request:
        return None
    try:
        _, owner = controller.ownership(request)
    except (OSError, ValueError, RuntimeError):
        return None
    relative = f"details/dispatch/{request['unit']}-{request['role']}.txt"
    body = text if text.endswith("\n") else text + "\n"
    atomic_write_text(Path(owner["state"]) / owner["mission"] / relative, body, create_parents=True)
    return relative


def public(job):
    request = job["request"]
    body = {"status": job["status"], "unit": request["unit"], "role": request["role"]}
    runtime = (job.get("route") or {}).get("runtime")
    if runtime:
        body["runtime"] = runtime
    path = result_file(job)
    if path:
        body["resultFile"] = path
    if job["status"] in ("reserved", "running"):
        body["next"] = follow(request["unit"], request["role"], "--wait")
    elif job["status"] == "needs-inspection":
        body["next"] = follow(request["unit"], request["role"], "--reconcile")
    elif job["status"] in ("failed", "cancelled"):
        body["next"] = follow(request["unit"], request["role"], "--retry")
    return body


def main(argv=None):
    import sys
    from chef.guards.adapters import GuardOff
    from chef.infrastructure.errors import UsageError
    from chef.mission.contracts import StateError
    from chef.verification.contracts import VerificationError
    from chef.workers.cli import error_payload

    argv = list(sys.argv[1:] if argv is None else argv)
    if "--help" in argv or "-h" in argv:
        parser().print_help()
        return 0
    try:
        job = execute(argv)
        print(json.dumps(public(job), ensure_ascii=False))
        return int(job["status"] in ("failed", "cancelled", "needs-inspection")
                   or job.get("reviewRecord", {}).get("status") in ("blocked", "interrupted"))
    except (OSError, ValueError, RuntimeError, GuardOff, UsageError, StateError, VerificationError) as error:
        payload = error_payload(error)
        nxt = getattr(error, "next_command", "")
        if nxt:
            payload["next"] = nxt
        print(json.dumps(payload, ensure_ascii=False))
        return 1
