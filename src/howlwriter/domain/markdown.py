"""Markdown body extraction and assignment word counting."""

from __future__ import annotations

from collections.abc import Iterator
import re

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


def iter_fenced_blocks(text: str) -> Iterator[tuple[int, int]]:
    """Yield source spans for whole Markdown fences in newline-normalized text."""
    start = 0
    opening = ""
    for match in _FENCE_LINE.finditer(text):
        marker, tail = match.groups()
        if opening:
            if marker[0] == opening[0] and len(marker) >= len(opening) and not tail.strip(" \t"):
                yield start, match.end()
                opening = ""
        elif marker[0] == "~" or "`" not in tail:
            opening = marker
            start = match.start()

    if opening:
        yield start, len(text)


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
