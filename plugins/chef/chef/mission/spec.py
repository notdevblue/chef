"""Living confirmed spec for one mission."""

import os
from pathlib import Path

from chef.infrastructure.paths import inside_real_root
from chef.mission.contracts import DECISIONS_FILE, SPEC_FILE, TEMPLATES_DIR
from chef.mission.storage import read_text


def load(folder):
    path = os.path.join(folder, SPEC_FILE)
    if not os.path.isfile(path):
        return None
    text = read_text(path)
    if not text.strip():
        return None
    return path, text


def needs_update(folder):
    found = load(folder)
    if not found:
        return True
    template = read_text(os.path.join(TEMPLATES_DIR, SPEC_FILE)).strip()
    return found[1].strip() == template


def premise_path(project, runtime, adapter):
    from chef.infrastructure import configuration
    try:
        located = configuration.locate(project, runtime)
    except (OSError, ValueError):
        return ""
    named = adapter.get("premise") if isinstance(adapter, dict) else ""
    folder = os.path.dirname(located.adapter_path)
    path = named if isinstance(named, str) and named.strip() else "adapter.md"
    if not os.path.isabs(path):
        path = os.path.join(folder, path)
    return path if os.path.isfile(path) else ""


def sources(folder, values):
    found = load(folder)
    if not found or found[0] in values:
        return values
    return [*values, found[0]]


def attach(request, owner):
    found = load(os.path.join(owner["state"], owner["mission"]))
    if not found:
        return
    path, text = found
    project = request["project"]
    real = os.path.realpath(path)
    if inside_real_root(project, real):
        relative = Path(os.path.relpath(real, os.path.realpath(project))).as_posix()
        paths = list(request.get("inputPaths") or [])
        if relative not in paths:
            paths.append(relative)
        request["inputPaths"] = paths
    if request.get("role") == "researcher":
        return
    block = text.strip()
    prompt = request.get("prompt") or ""
    if block not in prompt:
        request["prompt"] = f"{prompt.rstrip()}\n\n{block}\n" if prompt.strip() else f"{block}\n"


def context_json(folder, decisions):
    found = load(folder)
    payload = {"decisionSource": os.path.join(folder, DECISIONS_FILE)}
    if found:
        payload["specSource"] = found[0]
        payload["spec"] = found[1]
        return payload
    payload["recentDecisions"] = [{"id": row["id"], "what": row["what"][:120]} for row in decisions[-4:]]
    return payload


def context_lines(folder, decisions):
    found = load(folder)
    if found:
        path, text = found
        return [f"확정 스펙: {path}", *text.strip().split("\n")]
    return [f"{row['id']}: {row['what'][:120]} → {row['chosen'][:180]}" for row in decisions[-4:]]
