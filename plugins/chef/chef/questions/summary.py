import html
import re
from dataclasses import dataclass

from chef.locations import PLUGIN_ROOT


@dataclass
class QuestionItem:
    number: str
    title: str
    status: str


@dataclass
class QuestionSummary:
    name: str
    title: str
    items: list[QuestionItem]
    pending: bool
    count_known: bool
    total_known: bool

    @property
    def pending_count(self):
        return sum(item.status == "pending" for item in self.items)


def markdown_prose_lines(text, *, keep_inline_comments=False):
    """Yield source line numbers and Markdown outside code blocks."""
    fence = ""
    comment = False
    for index, line in enumerate(text.splitlines()):
        marker = re.match(r"^ {0,3}(`{3,}|~{3,})(.*)$", line)
        if fence:
            if (
                marker
                and marker.group(1)[0] == fence[0]
                and len(marker.group(1)) >= len(fence)
                and not marker.group(2).strip()
            ):
                fence = ""
            continue
        if not comment and line.expandtabs(4).startswith("    "):
            continue
        visible = ""
        cursor = 0
        while cursor < len(line):
            if comment:
                end = line.find("-->", cursor)
                if end < 0:
                    break
                comment = False
                cursor = end + 3
            else:
                start = line.find("<!--", cursor)
                if start < 0:
                    visible += line[cursor:]
                    break
                visible += line[cursor:start]
                end = line.find("-->", start + 4) if keep_inline_comments else -1
                if end >= 0:
                    visible += line[start:end + 3]
                    cursor = end + 3
                    continue
                comment = True
                cursor = start + 4
        if visible.expandtabs(4).startswith("    "):
            continue
        marker = re.match(r"^ {0,3}(`{3,}|~{3,})(.*)$", visible)
        if marker:
            fence = marker.group(1)
            continue
        yield index, visible


def markdown_lines(text):
    return [line for _, line in markdown_prose_lines(text)]


def plain_text(text):
    code = []

    def preserve_code(match):
        code.append(match.group(2))
        return f"\x00{len(code) - 1}\x00"

    text = re.sub(r"(`+)(.*?)\1", preserve_code, text)
    text = re.sub(r"</?[A-Za-z][^>]*>", "", text)
    text = re.sub(r"!?\[([^\]]*)\]\([^)]*\)", r"\1", text)
    text = re.sub(r"!?\[([^\]]*)\]\[[^\]]*\]", r"\1", text)
    for marker in (r"\*\*", "__", "~~", r"\*"):
        text = re.sub(rf"{marker}(.+?){marker}", r"\1", text)
    text = re.sub(r"(?<!\w)_(.+?)_(?!\w)", r"\1", text)
    text = re.sub(r"\x00(\d+)\x00", lambda match: code[int(match.group(1))], text)
    return html.unescape(text).strip()


def is_answer_section(value):
    date = r"\d{4}[-./]\d{1,2}[-./]\d{1,2}"
    return bool(re.fullmatch(rf"답(?:변)?(?:\s*[:：].*|\s*\({date}(?:\s+[^)]*)?\)|\s+{date})?", value))


def answer_recorded(lines):
    inside = False
    for line in lines:
        heading = re.match(r"^(#{1,6})[ \t]+(.+?)[ \t]*$", line)
        if heading:
            value = plain_text(re.sub(r"[ \t]+#+$", "", heading.group(2)))
            if is_answer_section(value) and len(heading.group(1)) in (2, 3):
                inside = True
                continue
            if len(heading.group(1)) <= 2:
                inside = False
        if inside and line.strip() and plain_text(line) not in ("-", "---", "대기", "(대기)", "답변 대기"):
            return True
    return False
