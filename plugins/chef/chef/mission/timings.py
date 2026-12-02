"""Read reported local timing metadata without retaining hook commands or messages."""

from collections import Counter
from datetime import datetime
import hashlib
import math


class Timings:
    def __init__(self, start, end):
        self.start, self.end = start, end
        self.seen = set()
        self.compaction = Counter()
        self.hooks = Counter()
        self.commands = {}

    @staticmethod
    def duration(value):
        return (value if isinstance(value, (int, float)) and not isinstance(value, bool)
                and math.isfinite(value) and value >= 0 else None)

    def observe(self, label, row):
        if row.get("type") != "system" or row.get("subtype") not in ("compact_boundary", "stop_hook_summary"):
            return
        try:
            at = datetime.fromisoformat(row["timestamp"].replace("Z", "+00:00"))
            if not self.start <= at < self.end:
                return
        except (KeyError, ValueError, TypeError, AttributeError):
            return
        key = (label, row.get("uuid") or (row.get("sessionId"), row["timestamp"], row["subtype"]))
        if key in self.seen:
            return
        self.seen.add(key)
        if row["subtype"] == "compact_boundary":
            metadata = row.get("compactMetadata")
            value = self.duration(metadata.get("durationMs") if isinstance(metadata, dict) else None)
            self.compaction["count"] += 1
            self.compaction["missingDurations" if value is None else "reportedDurations"] += 1
            self.compaction["summedMilliseconds"] += value or 0
            return
        self.hooks["events"] += 1
        hooks = row.get("hookInfos")
        for index, hook in enumerate(hooks if isinstance(hooks, list) else []):
            if not isinstance(hook, dict):
                continue
            digest = hashlib.sha256(str(hook.get("command", index)).encode("utf-8")).hexdigest()[:16]
            group = self.commands.setdefault(digest, Counter())
            value = self.duration(hook.get("durationMs"))
            for target in (self.hooks, group):
                target["hookCount"] += 1
                target["missingDurations" if value is None else "reportedDurations"] += 1
                target["summedMilliseconds"] += value or 0

    def report(self):
        return {"compaction": dict(self.compaction), "stopHooks": dict(self.hooks),
                "byCommandDigest": [{"digest": key, **value} for key, value in sorted(self.commands.items())],
                "limitations": ["Reported sums include parallel overlap and are not user wall time or avoidable waste.",
                                "Command digests group reported labels; they do not prove the underlying hook identity."]}
