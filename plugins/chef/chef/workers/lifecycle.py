"""Pinned project callbacks around one owned worker attempt; no model calls."""

import json
import time
from pathlib import Path

from chef.infrastructure.process import child_env
from chef.verification.contracts import file_hash
from chef.verification.plan import command_runtime, executable_identity
from chef.workers import process

MAX_REPLY = 65536
WORKER_LIFECYCLE_API = 1


def bind(project, settings):
    value = settings.get("lifecycle")
    if value is None:
        return None
    if not isinstance(value, dict) or set(value) - {"argv", "timeout", "inputs"}:
        raise ValueError("workers.lifecycle accepts argv, timeout and inputs")
    argv, timeout = value.get("argv"), value.get("timeout", 30)
    if (not isinstance(argv, list) or len(argv) < 2
            or not all(isinstance(x, str) and x and "\x00" not in x for x in argv)
            or not Path(argv[0]).is_absolute() or not Path(argv[1]).is_absolute()
            or type(timeout) is not int or not 1 <= timeout <= 120):
        raise ValueError("lifecycle needs an absolute executable/script argv and timeout 1..120")
    identity = command_runtime(project, {"argv": argv, "cwd": "."})
    if str(Path(argv[1]).resolve()) not in identity["tools"]:
        raise ValueError("lifecycle script must be fingerprinted")
    inputs = value.get("inputs", [])
    if not isinstance(inputs, list) or any(not isinstance(path, str) or not Path(path).is_absolute()
                                          or not Path(path).is_file() for path in inputs):
        raise ValueError("lifecycle inputs must be absolute files")
    for path in [*inputs, *(arg for arg in argv[2:] if Path(arg).is_absolute() and Path(arg).is_file())]:
        identity["tools"][str(Path(path).resolve())] = file_hash(path)
    return {"argv": argv, "timeout": timeout, "tools": identity["tools"]}


def invoke(binding, event, record, *, result=None, home=None):
    if binding is None:
        return None
    def unchanged():
        executable = str(Path(binding["argv"][0]).resolve())
        return all((executable_identity(path) if path == executable else file_hash(path)) == sha
                   for path, sha in binding["tools"].items())

    if not unchanged():
        raise ValueError("worker lifecycle executable or script changed")
    request = record["request"]
    payload = {"schema": 1, "event": event, "key": record["key"], "token": record["token"],
               "project": request["project"], "mission": request["mission"], "unit": request["unit"],
               "ownerRuntime": request["ownerRuntime"], "ownerSession": request["ownerSession"],
               "role": request["role"], "actualRole": request["actualRole"], "route": record["route"],
               "files": request["files"], "inputPaths": request["inputPaths"],
               "unitContract": request["unitContract"], "verification": request.get("verification"),
               "projectAssignment": request.get("projectAssignment"),
               "result": {key: result[key] for key in ("ok", "errorCode") if key in (result or {})}}
    if home is not None:
        payload["workerHome"] = str(home)
    # Do not pass account bindings, login paths, credentials or raw model output.
    payload["route"] = {key: payload["route"][key] for key in ("runtime", "profile") if key in payload["route"]}
    started = time.monotonic()
    completed = process.run(binding["argv"], json.dumps(payload), cwd=request["project"],
                            env=child_env(request["project"]), timeout=binding["timeout"])
    if completed.returncode or len(completed.stdout.encode("utf-8")) > MAX_REPLY:
        detail = completed.stderr[:1000]
        if len(completed.stdout.encode("utf-8")) <= MAX_REPLY:
            try:
                reply = json.loads(completed.stdout)
                if isinstance(reply, dict) and isinstance(reply.get("error"), str):
                    detail = reply["error"][:1000]
            except ValueError:
                pass
        raise ValueError("project worker lifecycle failed: " + detail)
    value = json.loads(completed.stdout)
    if not isinstance(value, dict) or value.get("ok") is not True:
        reason = value.get("error", "invalid reply") if isinstance(value, dict) else "invalid reply"
        raise ValueError("project worker lifecycle denied: " + str(reason)[:1000])
    if not unchanged():
        raise ValueError("worker lifecycle changed during execution")
    instructions = value.get("instructions", "")
    if not isinstance(instructions, str) or len(instructions) > 4000:
        raise ValueError("project lifecycle instructions exceed the bounded reply contract")
    return {"event": event, "seconds": round(time.monotonic() - started, 3),
            "receipt": value.get("receipt"), "instructions": instructions}
