"""Block boundaries shared by the document renderers."""

from collections.abc import Iterator
import re

_FENCE = re.compile(r" {0,3}(?:(?P<backticks>`{3,})[^`]*|(?P<tildes>~{3,}).*)")


def _opening_fence(line: str) -> str:
    """The marker if the line opens a code block, otherwise nothing."""
    match = _FENCE.fullmatch(line)
    return match[match.lastgroup] if match else ""


def _closes_fence(line: str, opening: str) -> bool:
    return _opening_fence(line).startswith(opening) and not line.strip().strip(opening[0])


def is_fenced_code(lines: list[str]) -> bool:
    """Recognize a complete fence of backticks or tildes, including longer closing markers."""
    opening = _opening_fence(lines[0])
    return bool(len(lines) > 1 and opening and _closes_fence(lines[-1], opening))


def markdown_blocks(text: str, *, max_heading_level: int) -> Iterator[str]:
    """Separate headings and page breaks while keeping fenced blocks intact."""
    heading = re.compile(rf"^#{{1,{max_heading_level}}} ")
    current: list[str] = []
    fence = ""
    for line in text.splitlines():
        if fence:
            current.append(line)
            if _closes_fence(line, fence):
                yield "\n".join(current)
                current = []
                fence = ""
        elif opening := _opening_fence(line):
            if current:
                yield "\n".join(current)
            current = [line]
            fence = opening
        elif not line.strip() or line.strip() == "<!-- pagebreak -->" or heading.match(line.strip()):
            if current:
                yield "\n".join(current)
                current = []
            if line.strip():
                yield line
        else:
            current.append(line)
    if current:
        yield "\n".join(current)
