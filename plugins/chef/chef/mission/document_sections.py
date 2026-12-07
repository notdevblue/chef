"""Identify managed Markdown sections without depending on their visible titles."""

import re

from chef.questions.summary import markdown_prose_lines


SECTIONS = {
    "report": {
        "result": ("Current result", "지금"),
        "remaining-checks": ("Remaining checks", "남은 확인"),
        "next-step": ("Next step", "다음 일"),
    },
    "detail": {
        "scope": ("Scope", "범위"),
        "evidence": ("Evidence", "근거"),
    },
}
HEADING = re.compile(r"^ {0,3}(#{1,2})[ \t]+(.*?)[ \t]*$")
MARKER = "<!-- chef:section"
TAG = re.compile(r"<!-- chef:section ([a-z][a-z0-9-]*) -->$")
COMMENT = re.compile(r"<!--.*?-->", re.DOTALL)


def draft_headings(kind):
    return "".join(
        f"\n## {titles[0]} {MARKER} {key} -->\n\n"
        for key, titles in SECTIONS[kind].items()
    )


def read(text, kind):
    """Return section bodies by ID, whether IDs are used, and marker errors."""
    expected = SECTIONS[kind]
    aliases = {title.casefold() for titles in expected.values() for title in titles}
    explicit = False
    errors = []
    headings = []
    for index, line in markdown_prose_lines(text, keep_inline_comments=True):
        heading = HEADING.fullmatch(line)
        key = alias = None
        if heading and heading[1] == "##":
            title = re.sub(r"[ \t]+#+$", "", heading[2]).rstrip()
            if MARKER in title:
                explicit = True
                tag = TAG.search(title)
                if not tag or title.count(MARKER) != 1 or not COMMENT.sub("", title[:tag.start()]).strip():
                    errors.append(f"line {index + 1}: expected a title followed by one Chef section ID")
                elif tag[1] not in expected:
                    errors.append(f"line {index + 1}: unknown {kind} section ID: {tag[1]}")
                else:
                    key = tag[1]
            else:
                label = COMMENT.sub("", title).strip().casefold()
                alias = label if label in aliases else None
        if heading:
            headings.append((index, key, alias))

    lines = text.splitlines()
    bodies = {}
    for position, (start, key, alias) in enumerate(headings):
        section_id = key if explicit else alias
        if section_id is not None:
            end = headings[position + 1][0] if position + 1 < len(headings) else len(lines)
            body = COMMENT.sub("", "\n".join(lines[start + 1:end])).strip()
            bodies.setdefault(section_id, []).append(body)
    if not explicit:
        # Prefer the original Korean section if a legacy report also has an
        # English translation. Count duplicate headings in the selected locale.
        bodies = {key: bodies[title.casefold()] for key, titles in expected.items()
                  for title in titles if title.casefold() in bodies}
    return bodies, explicit, errors


def report_result(text):
    sections, explicit, errors = read(text, "report")
    result = sections.get("result", [])
    return result[0] if result and not errors and (not explicit or len(result) == 1) else ""
