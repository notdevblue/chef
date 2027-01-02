"""Living confirmed spec for one mission."""

import os
import re
from pathlib import Path

from chef.infrastructure import configuration
from chef.infrastructure.errors import UsageError
from chef.infrastructure.paths import inside_real_root
from chef.mission.contracts import DECISIONS_FILE, NONE_CELL, SPEC_FILE, TEMPLATES_DIR, UNIT_HEADER, UNITS_FILE
from chef.mission.storage import StateError, read_table, read_text, require_unit
from chef.roles.contracts import doc_cap, doc_selection_keys, selected_doc_paths, task_contracts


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


def add_project_input(request, path):
    project, real = request["project"], os.path.realpath(path)
    if not inside_real_root(project, real):
        return
    relative = Path(os.path.relpath(real, os.path.realpath(project))).as_posix()
    paths = list(request.get("inputPaths") or [])
    if relative not in paths:
        paths.append(relative)
    request["inputPaths"] = paths


def resolve_docs(paths, project, adapter_dir, *, missing_ok=False):
    resolved, missing = [], []
    for declared in paths:
        roots = ("",) if os.path.isabs(declared) else (adapter_dir, project)
        found = [os.path.normpath(os.path.join(root, declared) if root else declared) for root in roots]
        path = next((item for item in found if os.path.isfile(item)), found[0])
        (resolved if os.path.isfile(path) else missing).append(path)
    if missing and not missing_ok:
        raise ValueError("required doc is missing: " + missing[0])
    return resolved, missing


def spec_excerpt(text, unit):
    sections = re.split(r"(?m)(?=^#{1,6} )", text)
    token = re.compile(r"(?<![A-Za-z0-9_-])" + re.escape(unit) + r"(?![A-Za-z0-9_-])")
    shared = re.compile(r"(?i)^(constraints|shared constraints|shared|공통|제약)\b")
    picked, unit_hit = [], False
    for section in sections:
        heading = section.split("\n", 1)[0]
        if heading.startswith("#") and token.search(heading):
            picked.append(section.strip())
            unit_hit = True
        elif heading.startswith("#") and shared.search(heading.lstrip("# ").strip()):
            picked.append(section.strip())
    lines = text.splitlines()
    for index, line in enumerate(lines):
        cells = [cell.strip() for cell in line.strip().strip("|").split("|")]
        if len(cells) < 2 or cells[0] not in {"id", "unit"}:
            continue
        column = cells.index("id") if "id" in cells else cells.index("unit")
        for row in lines[index + 1:]:
            values = [cell.strip() for cell in row.strip().strip("|").split("|")]
            if len(values) <= column or set(values[column]) <= {"-", ":"}:
                continue
            if values[column] == unit:
                picked.extend((line.strip(), row.strip()))
                unit_hit = True
                break
        break
    return "\n\n".join(picked) if unit_hit else ""


def check_commands(verify):
    commands = []
    if not isinstance(verify, dict):
        return commands
    for item in verify.get("coordinatorChecks") or []:
        if not isinstance(item, dict):
            continue
        for command in item.get("commands") or []:
            argv = command.get("argv") if isinstance(command, dict) else None
            if isinstance(argv, list) and argv and all(isinstance(part, str) and part for part in argv):
                commands.append(" ".join(argv))
    return commands


def adapter_dir(project, runtime, fallback=None):
    try:
        return os.path.dirname(configuration.locate(project, runtime).adapter_path)
    except (OSError, ValueError, RuntimeError, UsageError):
        if fallback is None:
            raise
        return fallback


def inline_docs(adapter, request, project, runtime, *, missing_ok=False, directory=None):
    folder = directory or adapter_dir(project, runtime, project)
    return resolve_docs(selected_doc_paths(adapter, request), project, folder, missing_ok=missing_ok)


def doc_bytes(paths):
    return sum(len(read_text(path)) for path in paths)


def doc_cap_rows(adapter, project, runtime, directory=None):
    try:
        cap, contracts = doc_cap(adapter), task_contracts(adapter)
        directory = directory or adapter_dir(project, runtime, project)
    except (OSError, ValueError) as error:
        return [("WARN", str(error))]
    rows = []
    for kind, contract in contracts.items():
        request = {"taskContract": contract}
        _resolved, missing = inline_docs(adapter, request, project, runtime, missing_ok=True, directory=directory)
        if missing:
            rows.append(("WARN", "taskContracts." + kind + " required docs missing: " + ", ".join(missing)))
        worst = None
        for key in doc_selection_keys(contract):
            paths, _missing = inline_docs(
                adapter, {**request, "docKey": key}, project, runtime, missing_ok=True, directory=directory)
            used = doc_bytes(paths)
            if worst is None or used > worst[0]:
                worst = (used, key, paths)
        if worst and worst[0] > cap:
            chosen = worst[1] or "no docs key"
            rows.append(("WARN", "taskContracts." + kind + " required docs exceed requiredDocsCap "
                         + str(cap) + " (" + chosen + "): " + ", ".join(worst[2])))
    return rows


def assemble(request, owner, adapter):
    project, unit = request["project"], request["unit"]
    request["docKey"] = request.get("docKey") or owner.get("docKey") or ""
    blocks = []
    brief = owner.get("brief") if isinstance(owner.get("brief"), dict) else {}
    units = os.path.join(owner.get("state") or "", owner.get("mission") or "", UNITS_FILE)
    if not brief and os.path.isfile(units):
        try:
            row = require_unit(read_table(units, UNIT_HEADER), unit)
            brief = {field: row[field] for field in ("goal", "done", "human")}
        except (OSError, ValueError, StateError):
            brief = {}
    blocks.extend(f"{field}: {brief[field]}" for field in ("goal", "done", "human")
                  if brief.get(field) and brief[field] != NONE_CELL)
    docs, _missing = inline_docs(adapter, request, project, owner["runtime"])
    spec = load(os.path.join(owner["state"], owner["mission"]))
    excerpt = spec_excerpt(spec[1], unit) if spec else ""
    used = doc_bytes(docs) + len(excerpt)
    cap = doc_cap(adapter)
    if used > cap:
        names = [*docs, *([spec[0]] if excerpt else [])]
        error = ValueError("required docs exceed requiredDocsCap " + str(cap) + ": " + ", ".join(names))
        error.code = "required_docs_cap"
        from chef.workers.dispatch import command
        runtime = owner.get("runtime") or ""
        error.next_command = command(["health", "--runtime", runtime, "--project", project], runtime)
        raise error
    if docs:
        blocks.append("Required project docs (inlined; follow these rules):")
        blocks.append("Inlined project rules take precedence over existing code precedent and must be followed.")
        if request.get("role") in {"code-reviewer", "reviewer-small"}:
            blocks.append("Check the change against these required docs. Cite the doc path on each rule_violation finding.")
        for path in docs:
            blocks.extend(("--- " + path + " ---", read_text(path).rstrip()))
            add_project_input(request, path)
    files = request.get("files") or owner.get("taskScopeFiles") or []
    if files:
        blocks.append("Scope files: " + ", ".join(files))
    sources = []
    workers = adapter.get("workers") if isinstance(adapter.get("workers"), dict) else {}
    raw_sources = workers.get("readOnlySources") or []
    if isinstance(raw_sources, dict):
        raw_sources = list(raw_sources)
    contract = request.get("taskContract") if isinstance(request.get("taskContract"), dict) else {}
    sources = [*(raw_sources if isinstance(raw_sources, list) else []), *(contract.get("readOnlySources") or [])]
    if sources:
        blocks.append("Read-only sources: " + ", ".join(sources))
    limits = ["Do not edit files or change mission state."] if request.get("role") in {
        "researcher", "verifier", "code-reviewer", "reviewer-small"} else [
        "Do not submit, push, or broaden assigned files."]
    if contract.get("excludedPaths"):
        limits.append("Excluded paths: " + ", ".join(contract["excludedPaths"]))
    if (adapter.get("rolePolicy") or {}).get("noDelegation"):
        limits.append("Do not delegate.")
    blocks.append("Limits: " + " ".join(limits))
    if not owner.get("scratch") or not owner.get("evidence"):
        from chef.workers.context import prepare_workspace

        owner["unit"] = owner.get("unit") or unit
        prepared = prepare_workspace({"owner": owner, "unit": unit}, owner.get("state") or project)
        owner["scratch"], owner["evidence"] = prepared["scratch"], prepared["evidence"]
    request["scratch"], request["evidence"] = owner["scratch"], owner["evidence"]
    from chef.workers.context import workspace_line

    blocks.append(workspace_line(owner))
    verify = adapter.get("verify") if isinstance(adapter.get("verify"), dict) else {}
    grades = list(dict.fromkeys([*(contract.get("verifyGrades") or []), *(verify.get("grades") or [])]))
    if grades:
        blocks.append("Verify grades: " + ", ".join(str(grade) for grade in grades))
    if request.get("verificationPlan") and not request.get("managedExecution"):
        blocks.append("Run the bound plan with chef verify " + unit + " --runtime " + owner["runtime"]
                      + ' --plan "' + request["verificationPlan"] + '". Return the resulting receipt path.')
    commands = check_commands(verify)
    if commands:
        blocks.append("Checks: " + "; ".join(commands))
    if spec:
        add_project_input(request, spec[0])
        if excerpt:
            blocks.extend(("Spec for " + unit + ":", excerpt, "Spec path: " + spec[0]))
        else:
            blocks.append("Spec path: " + spec[0])
    prompt = request.get("prompt") or ""
    if blocks:
        body = "\n".join(blocks)
        request["prompt"] = f"{body}\n\n{prompt.lstrip()}" if prompt.strip() else f"{body}\n"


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
