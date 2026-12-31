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


DOC_CAP = 24000


def resolve_doc(path, project, adapter_dir):
    if os.path.isabs(path):
        return os.path.normpath(path)
    for root in (adapter_dir, project):
        candidate = os.path.normpath(os.path.join(root, path))
        if os.path.isfile(candidate):
            return candidate
    return os.path.normpath(os.path.join(adapter_dir, path))


def inline_required_docs(request, owner, adapter):
    from chef.infrastructure import configuration
    from chef.roles.contracts import selected_doc_paths

    paths = selected_doc_paths(adapter, request)
    if not paths:
        return
    project, remaining = request["project"], DOC_CAP
    adapter_dir = os.path.dirname(configuration.locate(project, owner["runtime"]).adapter_path)
    blocks = ["Required project docs (inlined; follow these rules):",
              "Inlined project rules take precedence over existing code precedent and must be followed."]
    if request.get("role") in {"code-reviewer", "reviewer-small"}:
        blocks.append("Check the change against these required docs. Cite the doc path on each rule_violation finding.")
    inputs = list(request.get("inputPaths") or [])
    for declared in paths:
        resolved = resolve_doc(declared, project, adapter_dir)
        if not os.path.isfile(resolved):
            raise ValueError("required doc is missing: " + resolved)
        text, note = Path(resolved).read_text(encoding="utf-8"), "[truncated required doc: " + resolved + "]"
        if remaining <= 0:
            blocks.append(note)
        elif len(text) > remaining:
            blocks.extend(("--- " + resolved + " ---", text[:remaining], note))
            remaining = 0
        else:
            blocks.extend(("--- " + resolved + " ---", text.rstrip()))
            remaining -= len(text)
        real = os.path.realpath(resolved)
        if inside_real_root(project, real):
            relative = Path(os.path.relpath(real, os.path.realpath(project))).as_posix()
            if relative not in inputs:
                inputs.append(relative)
    request["inputPaths"] = inputs
    prompt = request.get("prompt") or ""
    if blocks[0] not in prompt:
        body = "\n".join(blocks)
        request["prompt"] = f"{prompt.rstrip()}\n\n{body}\n" if prompt.strip() else f"{body}\n"


def attach(request, owner, adapter=None, followup=False):
    found = None if followup else load(os.path.join(owner["state"], owner["mission"]))
    if found:
        path, _text = found
        project, real = request["project"], os.path.realpath(found[0])
        if inside_real_root(project, real):
            relative = Path(os.path.relpath(real, os.path.realpath(project))).as_posix()
            paths = list(request.get("inputPaths") or [])
            request["inputPaths"] = paths if relative in paths else [*paths, relative]
        if request.get("role") != "researcher":
            prompt, pointer = request.get("prompt") or "", f"Confirmed spec: {path}"
            if pointer not in prompt:
                request["prompt"] = f"{prompt.rstrip()}\n\n{pointer}\n" if prompt.strip() else f"{pointer}\n"
    if adapter is not None:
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
