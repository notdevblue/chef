"""Living confirmed spec for one mission."""

import os
from pathlib import Path

from chef.infrastructure import configuration
from chef.infrastructure.paths import inside_real_root
from chef.mission.contracts import DECISIONS_FILE, SPEC_FILE, TEMPLATES_DIR
from chef.mission.storage import read_text
from chef.roles.contracts import selected_doc_paths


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


DOC_CAP = 24000


def add_project_input(request, path):
    project, real = request["project"], os.path.realpath(path)
    if not inside_real_root(project, real):
        return
    relative = Path(os.path.relpath(real, os.path.realpath(project))).as_posix()
    paths = list(request.get("inputPaths") or [])
    if relative not in paths:
        paths.append(relative)
    request["inputPaths"] = paths


def resolve_doc(path, project, adapter_dir):
    roots = ("",) if os.path.isabs(path) else (adapter_dir, project)
    found = [os.path.normpath(os.path.join(root, path) if root else path) for root in roots]
    return next((item for item in found if os.path.isfile(item)), found[0])


def inline_required_docs(request, owner, adapter):
    paths = selected_doc_paths(adapter, request)
    if not paths:
        return
    project, remaining = request["project"], DOC_CAP
    adapter_dir = os.path.dirname(configuration.locate(project, owner["runtime"]).adapter_path)
    blocks = ["Required project docs (inlined; follow these rules):",
              "Inlined project rules take precedence over existing code precedent and must be followed."]
    if request.get("role") in {"code-reviewer", "reviewer-small"}:
        blocks.append("Check the change against these required docs. Cite the doc path on each rule_violation finding.")
    for declared in paths:
        resolved = resolve_doc(declared, project, adapter_dir)
        if not os.path.isfile(resolved):
            raise ValueError("required doc is missing: " + resolved)
        text, note = read_text(resolved), "[truncated required doc: " + resolved + "]"
        if remaining <= 0 or len(text) > remaining:
            if remaining > 0:
                blocks.extend(("--- " + resolved + " ---", text[:remaining]))
            blocks.append(note)
            remaining = 0
        else:
            blocks.extend(("--- " + resolved + " ---", text.rstrip()))
            remaining -= len(text)
        add_project_input(request, resolved)
    prompt = request.get("prompt") or ""
    if blocks[0] not in prompt:
        body = "\n".join(blocks)
        request["prompt"] = f"{body}\n\n{prompt.lstrip()}" if prompt.strip() else f"{body}\n"


def attach(request, owner, adapter, followup=False):
    found = None if followup else load(os.path.join(owner["state"], owner["mission"]))
    if found:
        path, _text = found
        add_project_input(request, path)
        if request.get("role") != "researcher":
            prompt, pointer = request.get("prompt") or "", f"Confirmed spec: {path}"
            if pointer not in prompt:
                request["prompt"] = f"{prompt.rstrip()}\n\n{pointer}\n" if prompt.strip() else f"{pointer}\n"
    inline_required_docs(request, owner, adapter)


def context_json(folder, decisions):
    found = load(folder)
    payload = {"decisionSource": os.path.join(folder, DECISIONS_FILE)}
    if found:
        payload["specSource"] = found[0]
        return payload
    payload["recentDecisions"] = [{"id": row["id"], "what": row["what"][:120]} for row in decisions[-4:]]
    return payload


def context_lines(folder, decisions):
    found = load(folder)
    if found:
        path, _text = found
        return [f"확정 스펙: {path}"]
    return [f"{row['id']}: {row['what'][:120]} → {row['chosen'][:180]}" for row in decisions[-4:]]
