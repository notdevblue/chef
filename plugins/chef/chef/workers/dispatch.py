"""Short, host-bound dispatch; callers never construct worker protocol files."""

import argparse
import json
import os
import re
import sys
import time
import uuid
from pathlib import Path
from types import SimpleNamespace

from chef.guards import mission
from chef.guards.argv import render
from chef.infrastructure import configuration, user_config
from chef.infrastructure.fingerprints import execution_digest
from chef.infrastructure.locking import FileLock
from chef.infrastructure.paths import same_path
from chef.infrastructure.storage import atomic_write_json, make_private_directory
from chef.locations import PLUGIN_ROOT
from chef.workers import controller, unit_requests
from chef.workers.store import Store, open_store, reservation_released

TTL_SECONDS = 120
JOB_ID = re.compile(r"[0-9a-fA-F-]{8,64}\Z")

def command(argv, runtime="", shell=""):
    return render((sys.executable, str(PLUGIN_ROOT / "chef_cli.py"), *argv), runtime, shell=shell)


def fail(message, argv, runtime="", shell=""):
    error = ValueError(f"{message}: {command(argv, runtime, shell)}")
    error.next_command = command(argv, runtime, shell)
    raise error


class _Parser(argparse.ArgumentParser):
    def error(self, message):
        fail(message, ["dispatch", "--help"])


def parser():
    value = _Parser(prog="python chef_cli.py dispatch", allow_abbrev=False, formatter_class=argparse.RawDescriptionHelpFormatter, usage="%(prog)s UNIT --role ROLE [--prompt TEXT] [--retry] [--cancel] [--reconcile] [--file PATH] [--job ID]", description="Run the stored unit until the worker exits.", epilog="Config chooses the worker runtime. There is no --runtime on this command. One command from the project root: no pipes, substitution, or cd. Stdout is one JSON object: status, unit, role, runtime, job, resultFile. If another command is required, next is that exact command.")
    value.add_argument("unit")
    value.add_argument("--role", required=True, help="researcher, dev-small, dev-medium, verifier, code-reviewer, reviewer-small (research, implement, implementSmall, verify, review, audit, reviewSmall accepted)")
    value.add_argument("--prompt", default="", help="extra text stored with this dispatch")
    value.add_argument("--file", action="append", help="approved write path from the unit brief, not a prompt file")
    value.add_argument("--job", help="job id when several jobs exist for this unit and role")
    value.add_argument("--input-path", action="append", help=argparse.SUPPRESS)
    value.add_argument("--mode", choices=controller.MODES, help=argparse.SUPPRESS)
    value.add_argument("--profile", help=argparse.SUPPRESS)
    value.add_argument("--stage", choices=("initial", "followup", "escalated"), help=argparse.SUPPRESS)
    action = value.add_mutually_exclusive_group()
    action.add_argument("--cancel", action="store_true")
    action.add_argument("--reconcile", action="store_true", help="record stopped partial edits, then the job can be retried")
    action.add_argument("--retry", action="store_true", help="new attempt after completed, failed, or cancelled")
    return value


def arguments(argv, runtime="", shell=""):
    args = parser().parse_args(argv)
    try:
        args.role = controller.role_name(args.role)
        if args.job is not None and not JOB_ID.fullmatch(args.job):
            raise ValueError("job id must be an 8-64 character hex identifier")
    except ValueError as error:
        fail(str(error), ["dispatch", "--help"], runtime, shell)
    return args


def invocation(command, tool):
    from chef.guards.commands import control_invocation, tokens
    from chef.guards.shell import command_fragments

    found = [(script, argv) for script, argv in control_invocation(command, tool)
             if Path(script).name == "chef_cli.py" and argv[:1] == ["dispatch"]]
    if not found:
        return None
    if len(found) != 1 or len(command_fragments(command, tool)) != 1:
        fail("chef dispatch must run alone; run only this", found[0][1], shell=tool)
    script, argv = found[0]
    values = tokens(command)
    masked = re.sub(r'''"[^"\r\n]*"|'[^'\r\n]*' ''', "", command, flags=re.VERBOSE)
    masked = masked.lstrip().removeprefix("&").lstrip()
    if (any(char in masked for char in ";&|><(){}\n\r") or "$" in command or "`" in command
            or not values or not re.fullmatch(r"(?:python(?:\d+(?:\.\d+)*)?|py)(?:\.exe)?",
                                             re.split(r"[\\/]", values[0])[-1], re.IGNORECASE)
            or values[1:-len(argv)] not in ([script], ["-B", script])
            or not Path(script).is_absolute() or not same_path(script, PLUGIN_ROOT / "chef_cli.py")):
        fail("use this bundle's literal standalone Python chef_cli.py dispatch command", argv, shell=tool)
    if any(flag in argv for flag in ("--help", "-h")):
        return None
    arguments(argv[1:], shell=tool)
    return argv[1:]


def native_call(payload):
    values = [payload[key] for key in ("tool_use_id", "tool_call_id", "call_id") if key in payload]
    if not values:
        raise ValueError("chef dispatch requires a native tool call id")
    if any(not isinstance(value, str) or not value.strip() or any(char in value for char in "\x00\r\n")
           for value in values) or len(set(values)) != 1:
        raise ValueError("chef dispatch has invalid or conflicting native tool call ids")
    return values[0]


def receipt_directory():
    return user_config.path().parent / "dispatch"


def receipt_path(cwd, args, call, argv=None):
    identity = {"cwd": os.path.normcase(os.path.realpath(cwd)), "unit": args.unit, "role": args.role,
                "call": call, "argv": list(argv) if argv is not None else None}
    return receipt_directory() / (controller.digest(identity) + ".json")


def options(args):
    return {key: value for key, value in vars(args).items() if key not in ("cancel", "reconcile", "retry", "job")}


def current(payload, args):
    if (payload.get("agent_id") or payload.get("han_worker")
            or not payload.get("session_id") or payload.get("han_runtime") not in controller.RUNTIMES):
        raise ValueError("chef dispatch requires the native coordinator's host identity")
    cwd = payload.get("cwd")
    located = configuration.locate(cwd, payload["han_runtime"])
    if not cwd or not same_path(cwd, located.project):
        raise ValueError(f"run chef dispatch from the project root: {located.project}")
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
        fail(str(error), ["dispatch", args.unit, "--role", args.role], payload.get("han_runtime", ""))
    request["managedExecution"] = True
    if args.role in ("code-reviewer", "reviewer-small"):
        request["recordReview"] = True
    for key in ("mode", "profile", "stage"):
        if getattr(args, key) is not None:
            request[key] = getattr(args, key)
    return request, {"active": active._asdict(), "adapter": controller.digest(adapter)}


def check(payload, command, tool):
    argv = invocation(command, tool)
    return None if argv is None else current(payload, arguments(argv, payload.get("han_runtime", ""), tool))[0]


def existing(request, store):
    submission, _ = controller.submission_paths(store, request)
    if not submission.is_file():
        return None
    return controller.status(controller.read_json(submission)["key"], store=store)


def short_id(job):
    return job["key"][:12]


def job_matches(job, token):
    request = job.get("request") or {}
    request_id = str(request.get("requestId") or "").replace("-", "")
    wanted = token.replace("-", "").lower()
    return job.get("key", "").startswith(wanted) or request_id.startswith(wanted)


def _matches(candidate, mission, unit, role):
    return (isinstance(candidate, dict) and candidate.get("mission") == mission
            and candidate.get("unit") == unit and candidate.get("role") == role)


def mission_jobs(request, unit, role, store):
    found = []
    for job in store.list():
        candidate = job.get("request") or {}
        if _matches(candidate, request["mission"], unit, role):
            found.append(job)
    return found


def bind_job(request, args, store, runtime=""):
    jobs = mission_jobs(request, args.unit, args.role, store)
    if args.job:
        matched = [job for job in jobs if job_matches(job, args.job)]
        if len(matched) != 1:
            fail("job id does not match exactly one dispatch for this unit and role",
                 ["dispatch", args.unit, "--role", args.role, "--job", args.job], runtime)
        return matched[0]
    if len(jobs) == 1:
        return jobs[0]
    if not jobs:
        fail("no dispatch exists for this unit and role in the current mission",
             ["dispatch", args.unit, "--role", args.role], runtime)
    fail("several jobs exist for this unit and role; pass --job",
         ["dispatch", args.unit, "--role", args.role], runtime)


def _admitted(saved, mission, unit, role, store):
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
    with FileLock(str(path) + ".lock", "Chef dispatch context", timeout=10):
        saved = controller.read_json(path)
        if saved.get("request") == command and not saved.get("pending"):
            return
        if saved.get("pending") not in (None, command) and saved.get("request") != command:
            return
        atomic_write_json(path, {**saved, "request": command, "pending": None}, durable=True)


def _claim(cwd, argv, args):
    directory = receipt_directory()
    if not directory.is_dir():
        fail("Chef host hook did not authorize this dispatch; enable the installed Chef hook", ["dispatch", *argv])
    claimed = None
    with FileLock(str(directory / "claim.lock"), "Chef dispatch claim", timeout=10):
        matches = []
        for path in directory.glob("*.json"):
            try:
                saved = controller.read_json(path)
            except (OSError, ValueError):
                continue
            payload = saved.get("payload") or {}
            if (saved.get("schema") != 1 or saved.get("consumed") or saved.get("argv") != argv
                    or not same_path(payload.get("cwd", ""), cwd)):
                continue
            matches.append((saved.get("createdAt", 0), path, saved))
        if not matches:
            fail("Chef host hook did not authorize this dispatch; enable the installed Chef hook", ["dispatch", *argv])
        matches.sort()
        _, path, saved = matches[0]
        age = time.time() - saved.get("createdAt", 0)
        if not 0 <= age <= TTL_SECONDS or saved.get("implementation") != execution_digest():
            fail("dispatch host context is stale, consumed or belongs to another command", ["dispatch", *argv], saved.get("payload", {}).get("han_runtime", ""))
        atomic_write_json(path, {**saved, "consumed": True}, durable=True)
        claimed = path, saved
    return claimed


def prepare(payload, argv):
    args = arguments(argv, payload.get("han_runtime", ""))
    request, snapshot = current(payload, args)
    call = native_call(payload)
    path = receipt_path(payload["cwd"], args, call, argv)
    make_private_directory(path.parent)
    with FileLock(str(path) + ".lock", "Chef dispatch context", timeout=10):
        saved = controller.read_json(path) if path.exists() else {}
        mission_id = snapshot["active"]["id"]
        same_mission = saved.get("snapshot", {}).get("active", {}).get("id") == mission_id
        store = open_store(request)
        prior = _admitted(saved, mission_id, args.unit, args.role, store) if same_mission else None
        collecting = args.cancel or args.reconcile
        call_reuse = same_mission and saved.get("call") == call and isinstance(saved.get("request"), dict)
        reuse = (args.retry and call_reuse and saved.get("retryCall") == call and isinstance(saved.get("pending"), dict))
        pending = None
        if reuse:
            request = saved["pending"]
            pending = request
        elif call_reuse and not collecting:
            if not args.retry and options(args) != saved.get("options"):
                fail("dispatch instructions changed", ["dispatch", args.unit, "--role", args.role, "--retry"], payload.get("han_runtime", ""))
            fresh = request
            request = saved.get("pending") if isinstance(saved.get("pending"), dict) else saved["request"]
            if request.get("unitContract") and fresh.get("unitContract") and request.get("unitContract") != fresh.get("unitContract"):
                fail("unit brief changed", ["dispatch", args.unit, "--role", args.role, "--retry"], payload.get("han_runtime", ""))
        elif collecting or args.retry:
            bound = bind_job({**request, "mission": mission_id}, args, store, payload.get("han_runtime", ""))
            anchor = bound["request"]
            if collecting:
                request = anchor
                prior = anchor
            else:
                job = bound
                if job["status"] not in ("completed", "failed", "cancelled"):
                    fail("previous dispatch is active or needs inspection",
                         ["dispatch", args.unit, "--role", args.role, "--reconcile", "--job", short_id(job)],
                         payload.get("han_runtime", ""))
                request["requestId"] = str(uuid.uuid4())
                if args.role not in ("code-reviewer", "reviewer-small") and _continue_session(job):
                    request["previous"] = job["key"]
                pending = request
                prior = anchor
        elif prior is None:
            jobs = mission_jobs({**request, "mission": mission_id}, args.unit, args.role, store)
            live = [job for job in jobs if job.get("status") in ("reserved", "running", "needs-inspection")]
            chosen = live or jobs
            if len(chosen) == 1:
                request, prior = chosen[0]["request"], chosen[0]["request"]
            elif len(chosen) > 1:
                fail("several jobs exist for this unit and role; pass --job",
                     ["dispatch", args.unit, "--role", args.role], payload.get("han_runtime", ""))
            else:
                request["requestId"] = str(uuid.uuid4())
        if request.get("requestId") == "pending-dispatch":
            request["requestId"] = str(uuid.uuid4())
        atomic_write_json(path, {"schema": 1, "createdAt": time.time(), "consumed": False, "call": call,
                                "implementation": execution_digest(), "snapshot": snapshot,
                                "payload": {key: payload[key] for key in ("cwd", "session_id", "han_runtime")},
                                "argv": argv, "options": saved["options"] if collecting and saved.get("options") is not None else options(args),
                                "request": prior if pending is not None else request, "pending": pending,
                                "retryCall": call if pending is not None else None}, durable=True)


def execute(argv):
    args = arguments(argv)
    path, saved = _claim(os.getcwd(), argv, args)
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
    request = command
    store = open_store(request)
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
            fail("this dispatch has not started", ["dispatch", args.unit, "--role", args.role], payload.get("han_runtime", ""))
        if args.cancel:
            job = controller.cancel(job["key"], job["token"], store=store)
        else:
            job = controller.reconcile(job["key"], job["token"], store=store)
    elif job is None:
        request = {**request, "ownerRuntime": payload["han_runtime"], "ownerSession": payload["session_id"]}
        job = controller.dispatch(request, store=store)
    else:
        job = controller.settle(store, job)
    _remember(path, command)
    return job


def main(argv=None):
    from chef.guards.adapters import GuardOff
    from chef.infrastructure.errors import UsageError
    from chef.mission.contracts import StateError
    from chef.verification.contracts import VerificationError
    from chef.workers.cli import error_payload, summary

    argv = list(sys.argv[1:] if argv is None else argv)
    if "--help" in argv or "-h" in argv:
        parser().print_help()
        return 0
    try:
        job = execute(argv)
        print(json.dumps(summary(job, Store(), coordinator=True), ensure_ascii=False))
        return int(job["status"] in ("failed", "cancelled", "needs-inspection")
                   or job.get("reviewRecord", {}).get("status") in ("blocked", "interrupted"))
    except (OSError, ValueError, RuntimeError, GuardOff, UsageError, StateError, VerificationError) as error:
        print(json.dumps(error_payload(error), ensure_ascii=False))
        return 1
