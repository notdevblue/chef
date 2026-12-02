"""Small execution-stage measurements; raw provider counters are not billing."""

import json
import math


def usage(stdout):
    latest = None
    for line in stdout.splitlines():
        try:
            event = json.loads(line)
        except ValueError:
            continue
        if not isinstance(event, dict):
            continue
        value = event.get("usage") if event.get("type") in ("result", "end", "turn.completed") else None
        payload = event.get("payload") or {}
        if isinstance(payload, dict) and payload.get("type") == "token_count":
            info = payload.get("info")
            value = info.get("total_token_usage") if isinstance(info, dict) else None
        if isinstance(value, dict):
            latest = {name: count for name, count in value.items()
                      if isinstance(count, (int, float)) and not isinstance(count, bool)
                      and math.isfinite(count) and count >= 0}
    return latest
