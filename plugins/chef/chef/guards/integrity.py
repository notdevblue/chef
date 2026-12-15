"""Stop gate. Question records load only after this event is a participating Stop."""

import json
import sys

from chef.runtimes.hooks import normalize_payload

sys.dont_write_bytecode = True


def decide(payload, runtime=""):
    if not isinstance(payload, dict):
        return {}
    payload = normalize_payload(payload, runtime)
    runtime = payload["han_runtime"]
    if payload.get("hook_event_name") != "Stop" or payload.get("stop_hook_active"):
        return {}
    if not isinstance(payload.get("session_id"), str) or not payload["session_id"]:
        return {}
    from chef.mission.documents import stop_issues

    return stop_issues(payload, runtime)


def main(runtime=""):
    try:
        payload = json.loads(sys.stdin.buffer.read().decode("utf-8-sig"))
    except (OSError, ValueError, UnicodeError):
        output = {}
    else:
        output = decide(payload, runtime)
    if output:
        sys.stdout.write(json.dumps(output, ensure_ascii=True))
        sys.stdout.flush()
    return 0


if __name__ == "__main__":
    sys.exit(main())
