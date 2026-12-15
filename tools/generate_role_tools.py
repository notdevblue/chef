"""Project native role tool lines from chef.roles.tool_policy.

Claude and Grok frontmatter `tools` lines are rewritten from that table.
Codex agent TOML has no tool allowlist; a hand-added tools key fails this check.
The sandbox for Codex is the CLI flag from the same table. Regenerate Claude
long profiles with tools/generate_claude_profiles.py after writing these lines.
"""

import argparse
import sys
import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "plugins/chef"))

from chef.roles import tool_policy
from chef.workers import backends


def project_markdown(source, names):
    opening, header, body = source.split("---", 2)
    if opening.strip():
        raise ValueError("invalid role frontmatter")
    line = "tools: " + ", ".join(names)
    rows = [row for row in header.splitlines() if not row.startswith("tools:")]
    insert = len(rows)
    for index, row in enumerate(rows):
        if row.startswith("description:"):
            insert = index + 1
            break
    rows.insert(insert, line)
    rebuilt = "\n".join(rows)
    if not rebuilt.endswith("\n"):
        rebuilt += "\n"
    return "---" + rebuilt + "---" + body


def generate(write=False):
    mismatches = []
    for role in tool_policy.known_roles():
        for runtime in ("claude", "grok"):
            path, custom = backends.definition_path(runtime, role, {})
            if custom:
                continue
            expected = project_markdown(path.read_text(encoding="utf-8"),
                                        tool_policy.tools(runtime, role, native=True))
            if expected != path.read_text(encoding="utf-8"):
                mismatches.append(str(path.relative_to(ROOT)))
                if write:
                    path.write_text(expected, encoding="utf-8", newline="\n")
        path, custom = backends.definition_path("codex", role, {})
        if custom:
            continue
        parsed = tomllib.loads(path.read_text(encoding="utf-8"))
        if "tools" in parsed:
            mismatches.append(str(path.relative_to(ROOT)) + " (Codex agent TOML has no tool allowlist)")
    return mismatches


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--write", action="store_true")
    args = parser.parse_args()
    mismatches = generate(args.write)
    for path in mismatches:
        print(path)
    return 0 if args.write or not mismatches else 1


if __name__ == "__main__":
    raise SystemExit(main())
