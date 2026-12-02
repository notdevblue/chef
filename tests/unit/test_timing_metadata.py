from datetime import datetime, timezone
import json

from chef.mission.timings import Timings


def test_timing_metadata_deduplicates_and_never_retains_commands():
    start = datetime(2026, 1, 1, tzinfo=timezone.utc)
    end = datetime(2026, 1, 2, tzinfo=timezone.utc)
    collector = Timings(start, end)
    row = {"type": "system", "subtype": "stop_hook_summary", "timestamp": start.isoformat(), "uuid": "one",
           "hookInfos": [{"command": "private secret command", "durationMs": 30}, {"durationMs": None}]}
    collector.observe("sample", row)
    collector.observe("sample", row)
    collector.observe("sample", {**row, "uuid": "outside", "timestamp": end.isoformat()})
    collector.observe("sample", {"type": "system", "subtype": "compact_boundary", "uuid": "two",
                                 "timestamp": start.isoformat(), "compactMetadata": {"durationMs": 100}})
    result = collector.report()
    assert result["stopHooks"]["events"] == 1
    assert result["stopHooks"]["summedMilliseconds"] == 30
    assert result["stopHooks"]["missingDurations"] == 1
    assert result["compaction"]["summedMilliseconds"] == 100
    assert "secret" not in json.dumps(result)


def test_malformed_optional_timing_metadata_does_not_abort_collection():
    start = datetime(2026, 1, 1, tzinfo=timezone.utc)
    collector = Timings(start, datetime(2026, 1, 2, tzinfo=timezone.utc))
    collector.observe("sample", {"type": "system", "subtype": "compact_boundary",
        "timestamp": start.isoformat(), "compactMetadata": "unknown"})
    collector.observe("sample", {"type": "system", "subtype": "stop_hook_summary",
        "timestamp": start.isoformat(), "hookInfos": 12})
    assert collector.report()["compaction"]["missingDurations"] == 1
