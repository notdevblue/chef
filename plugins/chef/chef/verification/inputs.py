"""Resolve verification paths once and select inputs without nested scans.

A command declaration is one path or glob. Matching it by resolving the project
root again and walking every plan root and every file key makes the cost grow
with the product of those counts. Callers that already hold the resolved root
use ``rooted_path``. Selection indexes file keys and their parent folders, and
only globs and ``.`` still walk the file list.
"""

import os
import re
from pathlib import Path

from chef.verification.contracts import VerificationError, file_hash


def rejected_control(text):
    return any(ord(char) < 32 or 127 <= ord(char) < 160 for char in text)


def require_no_control(text):
    if rejected_control(text):
        raise VerificationError("경로에 제어 문자를 쓸 수 없음")


def rooted_path(root, value):
    if not isinstance(value, str) or not value:
        raise VerificationError("비어 있지 않은 문자열 경로가 필요함")
    require_no_control(value)
    path = (root / value).resolve()
    if not path.is_relative_to(root):
        raise VerificationError(f"프로젝트 밖 경로: {value}")
    return path


def project_path(project, value):
    return rooted_path(Path(project).resolve(), value)


def snapshot(project, inputs):
    if not isinstance(inputs, list) or not inputs or not all(isinstance(item, str) and item for item in inputs):
        raise VerificationError("inputs 에 검증에 영향을 주는 파일·폴더를 지정할 것")
    files = {}
    root = Path(project).resolve()
    require_no_control(str(root))
    for value in inputs:
        path = rooted_path(root, value)
        if path.is_dir():
            pairs = [(candidate, rooted_path(root, str(candidate))) for candidate in sorted(path.rglob("*"))]
        else:
            pairs = [(path, path)]
        for candidate, resolved in pairs:
            if resolved.is_dir():
                continue
            key = candidate.relative_to(root).as_posix()
            require_no_control(key)
            files[key] = file_hash(resolved) if resolved.is_file() else "missing"
    if not files or all(value == "missing" for value in files.values()):
        raise VerificationError("검증 inputs 에 실제 파일이 없음")
    return files


def rooted_input_entry(root, value):
    if not isinstance(value, str) or not value:
        raise VerificationError("command.inputs 는 비어 있지 않은 경로·글롭 문자열 배열이어야 함")
    text = value.replace(os.sep, "/")
    while text.startswith("./"):
        text = text[2:]
    if (
        not text
        or rejected_control(text)
        or text.startswith("/")
        or re.match(r"[A-Za-z]:", text)
        or ".." in text.split("/")
    ):
        raise VerificationError(f"command.inputs 경로 형식 오류: {value}")
    if any(char in text for char in "*?["):
        return "glob", text
    return "path", rooted_path(root, text).relative_to(root).as_posix()


def parse_input_entry(project, value):
    return rooted_input_entry(Path(project).resolve(), value)


def glob_regex(pattern):
    regex, index = "", 0
    while index < len(pattern):
        char = pattern[index]
        if pattern.startswith("**/", index):
            regex += "(?:.*/)?"
            index += 3
            continue
        if pattern.startswith("**", index):
            regex += ".*"
            index += 2
            continue
        end = pattern.find("]", index + 2) if char == "[" else -1
        body = pattern[index + 1 : end] if end != -1 else ""
        if char == "*":
            regex += "[^/]*"
        elif char == "?":
            regex += "[^/]"
        elif end != -1 and body.lstrip("!"):
            regex += (
                "["
                + ("^" if body.startswith("!") else "")
                + re.sub(r"([\\^\[])", r"\\\1", body.lstrip("!"))
                + "]"
            )
            index = end
        else:
            regex += re.escape(char)
        index += 1
    return regex


def glob_ignores_case():
    return os.name == "nt"


def input_matcher(kind, text):
    if kind == "glob":
        flags = re.IGNORECASE if glob_ignores_case() else 0
        try:
            pattern = re.compile(glob_regex(text), flags)
        except re.error as error:
            raise VerificationError(f"command.inputs 글롭 형식 오류: {text}: {error}") from error
        return lambda key: pattern.fullmatch(key) is not None
    if text == ".":
        return lambda key: True
    return lambda key: key == text or key.startswith(text + "/")


def folder_keys(key):
    parts = key.split("/")
    return ["/".join(parts[:count]) for count in range(1, len(parts))]


def step_inputs(project, command, before):
    if "inputs" not in command:
        return before
    root = Path(project).resolve()
    paths, matchers = set(), []
    for value in command["inputs"]:
        kind, text = rooted_input_entry(root, value)
        if kind == "path":
            paths.add(text)
        else:
            matchers.append(input_matcher(kind, text))
    def selected(key):
        return (
            "." in paths
            or key in paths
            or not paths.isdisjoint(folder_keys(key))
            or any(matcher(key) for matcher in matchers)
        )

    return {key: value for key, value in before.items() if selected(key)}


def _inside_plan_inputs(root, text, roots):
    target = root / text
    return target in roots or not roots.isdisjoint(target.parents)


def validate_command_inputs(project, plan, files, require_matches=False):
    root = Path(project).resolve()
    roots = {rooted_path(root, value) for value in plan["inputs"]}
    folders = {folder for key in files for folder in folder_keys(key)}
    seen = set()
    for command in plan["commands"]:
        if "inputs" not in command:
            continue
        declared = command["inputs"]
        if not isinstance(declared, list) or not declared:
            raise VerificationError("command.inputs 는 비어 있지 않은 경로·글롭 배열이어야 함")
        for value in declared:
            if isinstance(value, str) and value in seen:
                continue
            kind, text = rooted_input_entry(root, value)
            seen.add(value)
            if kind == "path" and not _inside_plan_inputs(root, text, roots):
                raise VerificationError(f"command.inputs 는 계획 inputs 안의 경로여야 함: {value}")
            if not require_matches:
                continue
            if kind == "glob" or text == ".":
                matched = any(input_matcher(kind, text)(key) for key in files)
            else:
                matched = text in files or text in folders
            if not matched:
                raise VerificationError(f"command.inputs 가 계획 inputs 의 파일과 일치하지 않음: {value}")
