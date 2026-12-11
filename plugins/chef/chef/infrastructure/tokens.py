"""One substitution rule for `{token}` values in adapters and slot steps."""

import re


VARIABLE = re.compile(r"\{(\w+)\}")


class MissingToken(ValueError):
    def __init__(self, names):
        self.names = tuple(names)
        super().__init__(", ".join(self.names))


def _slot_spelling(value, following):
    """The separator written after `{slot}` selects that spelling of the path."""
    text = str(value)
    if following == "/":
        return text.replace("\\", "/")
    if following == "\\":
        return text.replace("/", "\\")
    return text


def expand_tokens(template, values):
    """Replace every `{name}` from values. Unknown names raise MissingToken.

    `{slot}` followed by `/` or `\\` is rewritten with that separator. A bare
    `{slot}` keeps the path spelling stored in values.
    """
    if not isinstance(template, str):
        raise MissingToken(())
    missing = sorted(set(VARIABLE.findall(template)) - set(values))
    if missing:
        raise MissingToken(missing)

    def replace(match):
        name = match.group(1)
        value = str(values[name])
        if name == "slot":
            value = _slot_spelling(value, template[match.end():match.end() + 1])
        return value

    return VARIABLE.sub(replace, template)
