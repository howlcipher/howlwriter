"""Markdown body extraction and assignment word counting."""

from __future__ import annotations

from collections.abc import Iterator
import re
import textwrap

import yaml

_SHORT_FORM_REFERENCES = re.compile(
    r"^[ \t]*(?:#{1,6}[ \t]*|\*\*[ \t]*|__[ \t]*)?"
    r"(?:\d+[.)][ \t]*)?"
    r"(?:references?|bibliography|works[ \t]+cited|reference[ \t]+list|citations?)[ \t]*:?"
    r"[ \t]*(?:\*\*|__|#+)?[ \t]*:?[ \t]*(?:\r?\n|$)"
    r"(?:[ \t]*(?:=+|-+)[ \t]*(?:\r?\n|$))?",
    re.IGNORECASE | re.MULTILINE,
)
_SHORT_FORM_TITLE = re.compile(r"^(?:#[ \t]+[^\n]+|[^\n]+\n[ \t]*=+[ \t]*)(?:\n|$)")
_KEY_LINE = re.compile(r"[^\s#-][^:]*:(?:\s|$)")
_FENCE_LINE = re.compile(r"^ {0,3}(`{3,}|~{3,})([^\n]*)(?:\n|$)", re.MULTILINE)
_INDENTED_LINE = re.compile(r" {0,3}\t| {4}")
_LIST_ITEM = re.compile(r"[ \t]*(?:[-*+]|\d{1,9}[.)])(?:[ \t]|$)")
_VERBATIM_INLINE = re.compile(
    r"(?<!`)(`+)(?!`)(?:[^\n]|\n(?![ \t]*\n))*?(?<!`)\1(?!`)"  # inline code
    r"|(?<=\]\()[^()\s]*(?:\([^()\s]*\)[^()\s]*)*"  # target of a link or picture
    r"|\b(?:[a-z][a-z0-9+.-]{0,30}://|www\.)[^\s<>]+"  # address
    r"|<[a-z/!][^<>]*>",  # tag
    re.IGNORECASE,
)


def iter_fenced_blocks(text: str) -> Iterator[tuple[int, int]]:
    """Yield source spans for whole Markdown fences in newline-normalized text."""
    start = 0
    opening = ""
    for match in _FENCE_LINE.finditer(text):
        marker, tail = match.groups()
        if opening:
            if marker[0] == opening[0] and len(marker) >= len(opening) and not tail.strip():
                yield start, match.end()
                opening = ""
        elif marker[0] == "~" or "`" not in tail:
            opening = marker
            start = match.start()

    if opening:
        yield start, len(text)


def iter_code_blocks(text: str) -> Iterator[tuple[int, int]]:
    """Yield source spans of all code blocks, fenced or indented, in newline-normalized text.

    A block that is indented by four columns after an empty line is code, unless it belongs to a
    list. The line break after the last line is not part of a span.
    """
    prose_start = 0
    for start, end in [*iter_fenced_blocks(text), (len(text), len(text))]:
        yield from _indented_blocks(text, prose_start, start)
        if start < end:
            yield start, end - text.endswith("\n", start, end)
        prose_start = end


def _indented_blocks(text: str, position: int, stop: int) -> Iterator[tuple[int, int]]:
    span: tuple[int, int] | None = None
    after_empty_line, in_list = True, False
    while position < stop:
        end = text.find("\n", position, stop)
        end = stop if end < 0 else end
        line = text[position:end]
        if line.strip():
            if _INDENTED_LINE.match(line) and (span or (after_empty_line and not in_list)):
                span = (span[0] if span else position), end
            else:
                if span:
                    yield span
                    span = None
                if _LIST_ITEM.match(line):
                    in_list = True
                elif after_empty_line and not line[0].isspace():
                    in_list = False
        after_empty_line = not line.strip()
        position = end + 1
    if span:
        yield span


def code_blocks(text: str) -> list[str]:
    """The code in a text, without its fences, its common indentation and trailing whitespace."""
    blocks = []
    for start, end in iter_code_blocks(text):
        lines = [line.rstrip() for line in text[start:end].split("\n")]
        if fence := _FENCE_LINE.match(lines[0]):
            closed = len(lines) > 1 and not lines[-1].strip().strip(fence[1][0])
            lines = lines[1:-1 if closed else None]
        if code := textwrap.dedent("\n".join(lines)).strip("\n"):
            blocks.append(code)
    return blocks


def iter_verbatim(text: str) -> Iterator[tuple[int, int]]:
    """Yield source spans that a replacement of words must not change: code, addresses and links."""
    offset = 0
    for start, end in [*iter_code_blocks(text), (len(text), len(text))]:
        for match in _VERBATIM_INLINE.finditer(text, offset, start):
            yield match.span()
        if start < end:
            yield start, end
        offset = end


def _mask_fences(text: str) -> str:
    """Keep source offsets while hiding code from body and reference searches."""
    pieces = []
    offset = 0
    for start, end in iter_fenced_blocks(text):
        pieces.append(text[offset:start])
        pieces.append(re.sub(r"[^\n]+", lambda line: " " * len(line[0]), text[start:end]))
        offset = end
    pieces.append(text[offset:])
    return "".join(pieces)


def split_frontmatter(text: str) -> tuple[str, str]:
    """The YAML block at the start of a text, and the text after it as it is.

    As in Pandoc, the block begins with a line "---" and no blank line after it, and ends with a
    line "---" or "...". It has to consist of keys: a heading or prose between two horizontal lines
    is no front matter, and nobody would notice that it was dropped.
    """
    lines = text.lstrip().split("\n")
    end = next((i for i, line in enumerate(lines) if i and line.rstrip() in ("---", "...")), 0)
    if not end or lines[0].rstrip() != "---":
        return "", text
    block = "\n".join(lines[1:end])
    if block.strip() and not (lines[1].strip() and _has_keys(block)):
        return "", text
    return block, "\n".join(lines[end + 1:])


def _has_keys(block: str) -> bool:
    try:
        return isinstance(yaml.compose(block, Loader=yaml.SafeLoader), yaml.MappingNode)
    except (yaml.YAMLError, RecursionError):  # often only a value without quotes: "title: Harbour: a guide"
        return all(map(_KEY_LINE.match, block.split("\n")))


def strip_frontmatter(text: str) -> str:
    """The text without the YAML block at its start."""
    return split_frontmatter(text)[1].strip()


def extract_body_text(text: str) -> str:
    """Extracts only the body of the academic paper, excluding References section."""
    clean = strip_frontmatter(text.replace("\r\n", "\n").replace("\r", "\n"))

    # Find where "# References" or "## References" or "### References" or "REFERENCES" starts
    ref_pattern = re.compile(
        r"(?:^|\n)(?:#{1,3}\s*|\*\*\s*)References(?:\s*\*\*)?(?:\s*\n|\Z)",
        re.IGNORECASE,
    )
    match = ref_pattern.search(_mask_fences(clean))
    if match:
        return clean[: match.start()].strip()

    return clean.strip()


def split_short_form_document(text: str) -> tuple[str, str]:
    """Separate discussion prose from an initial Markdown title and terminal references."""
    clean = strip_frontmatter(text.replace("\r\n", "\n").replace("\r", "\n"))
    masked = _mask_fences(clean)
    match = _SHORT_FORM_REFERENCES.search(masked)
    body_end = match.start() if match else len(clean)
    references = clean[match.end():] if match else ""
    title = _SHORT_FORM_TITLE.match(masked, endpos=body_end)
    body_start = title.end() if title else 0
    return clean[body_start:body_end].strip(), references


def count_body_words(text: str, *, short_form: bool = False) -> int:
    """Deterministically counts body words of an academic paper.

    Excludes frontmatter, references and Markdown syntax markers. Short-form
    review also excludes the leading document title.
    """
    body = split_short_form_document(text)[0] if short_form else extract_body_text(text)
    if not body:
        return 0

    body = _mask_fences(body)

    # Remove markdown links [text](url) -> text
    # Short-form review also processes untrusted replies. A new opening
    # delimiter bounds a failed match instead of scanning the same tail again.
    link_pattern = r"\[([^\[\]]+)\]\([^()\s]+\)" if short_form else r"\[([^\]]+)\]\([^)]+\)"
    body = re.sub(link_pattern, r"\1", body)

    # Remove inline code.
    body = re.sub(r"`[^`]+`", "", body)

    # Remove markdown heading symbols (#, ##, etc.)
    body = re.sub(r"^#{1,6}\s+", "", body, flags=re.MULTILINE)

    # Remove bold/italic markers
    body = re.sub(r"[*_]{1,3}", "", body)

    # Tokenize words using standard word boundaries
    tokens = re.findall(r"\b[\w'-]+\b", body)
    return len(tokens)
