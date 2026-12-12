"""Shared lightweight Liberty metadata readers; the EDA tools own timing semantics."""
import gzip
import re
from pathlib import Path


def matching_brace(text: str, start: int) -> int:
    """Return the matching closing brace while ignoring strings and comments."""

    depth = 0
    quote = False
    escape = False
    line_comment = False
    block_comment = False
    i = start
    while i < len(text):
        ch = text[i]
        nxt = text[i + 1] if i + 1 < len(text) else ""
        if line_comment:
            if ch == "\n":
                line_comment = False
            i += 1
            continue
        if block_comment:
            if ch == "*" and nxt == "/":
                block_comment = False
                i += 2
            else:
                i += 1
            continue
        if quote:
            if escape:
                escape = False
            elif ch == "\\":
                escape = True
            elif ch == '"':
                quote = False
            i += 1
            continue
        if ch == "/" and nxt == "/":
            line_comment = True
            i += 2
            continue
        if ch == "/" and nxt == "*":
            block_comment = True
            i += 2
            continue
        if ch == '"':
            quote = True
        elif ch == "{":
            depth += 1
        elif ch == "}":
            depth -= 1
            if depth == 0:
                return i
        i += 1
    raise ValueError("unterminated Liberty group")


def liberty_groups(text: str, keyword: str):
    """Yield ``(name, body)`` for named Liberty groups of one kind."""

    pattern = re.compile(rf"\b{re.escape(keyword)}\s*\(\s*(?:\"([^\"]+)\"|([^\s)]+))\s*\)\s*\{{")
    pos = 0
    while True:
        match = pattern.search(text, pos)
        if match is None:
            return
        brace = text.find("{", match.start())
        end = matching_brace(text, brace)
        yield (match.group(1) or match.group(2), text[brace + 1:end])
        pos = end + 1


def liberty_attr(body: str, name: str) -> str | None:
    """Read one scalar Liberty attribute from a group body."""
    match = re.search(rf"\b{re.escape(name)}\s*:\s*(?:\"([^\"]*)\"|([^;\s]+))\s*;", body)
    if match is None:
        return None
    return match.group(1) if match.group(1) is not None else match.group(2)


def cell_interfaces(path: Path) -> dict:
    """Read named standard-cell signal pins and directions for a conservative compatibility check."""
    with (gzip.open(path, "rt", encoding="utf-8") if path.suffix == ".gz" else path.open(encoding="utf-8")) as stream:
        text = stream.read()
    cells = {}
    for name, body in liberty_groups(text, "cell"):
        if name in cells:
            raise ValueError(f"duplicate Liberty cell {name} in {path}")
        pins = {}
        for pin, pin_body in liberty_groups(body, "pin"):
            direction = liberty_attr(pin_body, "direction")
            if direction not in ("input", "output", "inout", "internal") or pin in pins:
                raise ValueError(f"ambiguous Liberty signal pin {name}/{pin} in {path}")
            pins[pin] = direction
        cells[name] = pins
    if not cells:
        raise ValueError(f"no Liberty cells found in {path}")
    return cells
