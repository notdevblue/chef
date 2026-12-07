"""Checks for draft and shared mission documents."""

import hashlib
import json
import re
from pathlib import Path
from urllib.parse import unquote, urlsplit

from chef.infrastructure.paths import inside_real_root
from chef.mission import document_sections, schema_tables
from chef.mission.contracts import StateError
from chef.questions.authored import AuthoringInput
from chef.questions.blocks import QuestionRecordError

KIND_MARKER = "<!-- chef:document "
LINK = re.compile(r"\]\((?:<([^>\n]+)>|([^\s()]+))(?:[ \t]+\"[^\"\n]*\")?\)")
SCHEMA_NAME = re.compile(r"[a-zA-Z0-9][a-zA-Z0-9_-]{0,70}")


def draft(kind, title):
    if not title.strip() or any(char in title for char in "\r\n\x00"):
        raise StateError("document title is required and must be one line")
    sections = document_sections.draft_headings(kind)
    return f"# {title.strip()}\n\n{KIND_MARKER}{kind} -->\n{sections}"


def schema_text(block):
    issues = AuthoringInput()
    issues.block(block, "schema-table")
    if issues.issues:
        raise StateError("; ".join(issues.issues))
    if block["type"] != schema_tables.SCHEMA_TABLE:
        raise StateError("schema documents require a single schema-table block")
    # Escape HTML comment delimiters in metadata without changing the JSON values.
    payload = json.dumps(block, ensure_ascii=False, sort_keys=True).replace("-", "\\u002d")
    return f"# {block['title']}\n\n{schema_tables.TABLE_MARKER}{payload} -->\n\n{schema_tables.render(block)}\n"


def check(name, path, content, folder, project, adapter):
    result = {"path": name, "sha256": hashlib.sha256(content).hexdigest(),
              "issues": [], "schemaChecks": []}
    if not name.casefold().endswith(".md"):
        result["checked"] = "attachment"
        return result
    result["checked"] = "markdown"
    try:
        text = content.decode("utf-8-sig").replace("\r\n", "\n")
    except UnicodeError:
        result["issues"].append("document is not UTF-8")
        return result
    errors = result["issues"]
    markers = [line for line in text.splitlines() if line.startswith(schema_tables.TABLE_MARKER)]
    if markers:
        try:
            if len(markers) != 1 or not markers[0].endswith(" -->"):
                raise StateError("schema document needs exactly one table block")
            block = json.loads(markers[0][len(schema_tables.TABLE_MARKER):-4])
            if schema_text(block) != text:
                raise StateError("schema document differs from its generated table")
            result["schemaChecks"] = [schema_tables.check_block(block, project, adapter)]
        except (StateError, QuestionRecordError, ValueError, OSError) as error:
            errors.append(str(error))
        return result
    if not re.search(r"^# [^\s].*", text, re.MULTILINE):
        errors.append("document needs a level-one title")
    if name == "report.md" and "doc-id=report revision=<rN>" in text and re.search(r"^# <", text, re.MULTILINE):
        errors.append("replace the report template placeholders before sharing")
    kinds = re.findall(r"^<!-- chef:document (report|detail) -->$", text, re.MULTILINE)
    if KIND_MARKER in text and (len(kinds) != 1 or text.count(KIND_MARKER) != 1):
        errors.append("document needs one valid kind marker")
    if len(kinds) == 1 or name == "report.md":
        kind = kinds[0] if len(kinds) == 1 else "report"
        sections, explicit, section_errors = document_sections.read(text, kind)
        if kinds or explicit:
            errors.extend(section_errors)
            for expected in document_sections.SECTIONS[kind]:
                bodies = sections.get(expected, [])
                if len(bodies) != 1:
                    errors.append(f"expected one section: {expected}")
                elif not bodies[0]:
                    errors.append(f"empty section: {expected}")
    prose = re.sub(r"(?ms)^ *(```+|~~~+).*?^ *\1[ \t]*$", "", text)
    if re.search(r"<\s*table\b", prose, re.IGNORECASE):
        errors.append("use Markdown for comparison tables or generated documents for schema definitions")
    lines = prose.splitlines()
    for index, line in enumerate(lines[:-1]):
        if "|" in line and re.fullmatch(r"[ |:\-]+", lines[index + 1]) and "-" in lines[index + 1]:
            if schema_tables.schema_columns(line.strip().strip("|").split("|")):
                errors.append(f"line {index + 1}: use a generated schema-table document for table definitions")
    for match in LINK.finditer(prose):
        raw = match[1] or match[2]
        try:
            parsed = urlsplit(raw)
            if parsed.scheme in ("http", "https") and parsed.netloc:
                continue
            link = unquote(parsed.path)
            if not link and not parsed.netloc and not parsed.scheme:
                continue
            if (parsed.scheme or parsed.netloc or Path(link).is_absolute() or "\\" in link
                    or not inside_real_root(folder, Path(path).parent / link)):
                errors.append(f"link leaves the mission folder: {raw}")
            elif not (Path(path).parent / link).is_file():
                errors.append(f"missing link target: {raw}")
        except (OSError, ValueError) as error:
            errors.append(f"invalid link {raw}: {error}")
    return result
