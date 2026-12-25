"""How a block is shown to the person who has to agree: as Markdown that means exactly this block.

Two blocks that differ never look the same. What cannot be seen is written as a number, and what
looks like formatting but is none is escaped. No I/O.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import replace
import re
import string
import unicodedata

from howlwriter.publishing.google.blocks import Block, Run, SectionError, plain, read_markdown

# They show nothing, though Unicode counts them as letters, marks or symbols.
_BLANK = re.compile(
    "[\u034f\u115f\u1160\u17b4\u17b5\u180b-\u180f\u2800\u3164\ufe00-\ufe0f\uffa0\U000e0100-\U000e01ef]")
# Text that a person takes for formatting, though Markdown may not: **a:**b is no bold text. Or for
# the name of something fixed: [image].
_LOOKS_MARKED = re.compile(
    r"\*(?=\S)[^*]*(?<=\S)\*|(?<!\w)_(?=\S)[^_]*(?<=\S)_|~~|\][(\[]|\A\[.*\]\Z")


def _shows(c: str, before: str, after: str) -> bool:
    """Whether a joiner or the mark of a coloured emoji does something here that can be seen."""
    def symbol(n: str) -> bool:
        return bool(n) and (n == "\ufe0f" or unicodedata.category(n) in ("So", "Sm", "Sk"))

    if c == "\ufe0f":
        return symbol(before) or after == "\u20e3"
    if c == "\u200d" and symbol(before) and symbol(after):
        return True
    # The scripts from Arabic to those of India, Khmer and Mongolian need joiners in their spelling.
    return c in "\u200c\u200d" and all(re.match("[\u0600-\u0dff\u1780-\u18af]", n) and
                                       unicodedata.category(n)[0] in "LM" for n in (before, after))


def _named(text: str, name: Callable[[str], str]) -> str:
    """The text with a name for each character that steers a terminal or cannot be seen."""
    if text.isprintable() and not _BLANK.search(text):
        return text
    return "".join(
        c if (c.isprintable() and not _BLANK.match(c)) or _shows(c, text[max(i - 1, 0):i], text[i + 1:i + 2])
        else name(c)
        for i, c in enumerate(text))


def printable(text: str) -> str:
    """Text of the document or the file, safe for a terminal."""
    return _named(text, lambda c: f"<U+{ord(c):04X}>")


def start_of(block: Block) -> str:
    """The first words of a paragraph, to name it in a message."""
    return printable(plain(block.text)[:60])


def _code(text: str) -> str:
    """In code a character reference means itself. So a name is used, and never for a text like it."""
    return printable(re.sub(r"<(?=U\+[0-9A-F]{4,6}>)", "<U+003C>", text))


def _reference(c: str) -> str:
    return f"&#x{ord(c):X};"


def _ticks(text: str, least: int) -> str:
    """A row of backticks that does not occur in the text."""
    return "`" * max([least, *(len(found) + 1 for found in re.findall("`+", text))])


def _code_span(text: str) -> str:
    ticks = _ticks(text, 1)
    # Markdown takes one space from both ends if both have one.
    pad = " " if "`" in (text[0], text[-1]) or (text[0] == text[-1] == " " and text.strip()) else ""
    return f"{ticks}{pad}{text}{pad}{ticks}"


def _markdown_of(runs: tuple[Run, ...], exact: bool, show_code: Callable[[str], str]) -> str:
    """The runs as Markdown, with "\\v" for a line break.

    With `exact` everything is escaped that could be markup. Markdown reads neither **a:**b nor a_b_
    as formatting, so there a letter beside the marks becomes a character reference.
    """
    italic = "_" if exact else "*"

    def marks_of(run: Run) -> list[tuple[str, str]]:
        """What opens and what closes each mark."""
        found = [("~~", "~~")] * run.struck + [("**", "**")] * run.bold + [(italic, italic)] * run.italic
        if run.link:
            url = "<" + re.sub(r"([\\<>&])", r"\\\1", run.link) + ">" if exact else run.link
            found.insert(0, ("[", f"]({_named(url, _reference)})"))
        return found

    parts: list[tuple[str, Run]] = []  # a mark cannot open before white space, so that stands apart
    for run in runs:
        gap = 0 if run.code else len(run.text) - len(run.text.lstrip())
        parts += [(text, run) for text in (run.text[:gap], run.text[gap:]) if text]
    marks = [*(marks_of(run) for _, run in parts), []]

    found, opened = "", []
    for i, (text, run) in enumerate([*parts, ("", Run(""))]):
        stay = next((n for n, mark in enumerate(opened) if mark not in marks[i]), len(opened))
        closing = "".join(end for _, end in reversed(opened[stay:]))
        del opened[stay:]
        new = [m for m in marks[i] if m not in opened and (run.code or not text.isspace() or m[0] == "[")]
        new.sort(key=lambda mark: next(n for n in range(i, len(marks)) if mark not in marks[n]), reverse=True)
        opened += new
        opening = "".join(begin for begin, _ in new)
        if run.code:
            shown = "".join(part if part == "\v" else _code_span(show_code(part))
                            for part in re.split("(\v)", text) if part)
        else:
            shown = re.sub(r"([\\`*_\[\]<&~|])", r"\\\1", text) if exact else text
            shown = _named(shown, lambda c: c if c == "\v" else _reference(c))
        if exact and opening[:1] in ("*", "_", "~") and not closing and _lettered(found[-1:]):
            found = found[:-1] + _reference(found[-1])
        if exact and opening[:1] == "[" and not closing and found[-1:] == "!":  # that would be an image
            found = found[:-1] + r"\!"
        if exact and closing[-1:] in ("*", "_", "~") and not opening and not run.code and (
                _lettered(shown[:1])):
            shown = _reference(shown[0]) + shown[1:]
        found += closing + opening + shown
    if exact:
        found = re.sub(r"(?<= )(?=#+$)", r"\\", found)  # what would end a heading
        # What would begin a heading, a list, a quotation or a line below a heading.
        found = re.sub(r"(?:^|\v) *(?:\d{1,9}(?=[.)])|(?=[-+>=:#]))", r"\g<0>\\", found)
    return found


def _lettered(c: str) -> bool:
    """Whether marks beside it may not count. Which symbols are safe depends on the version of the parser."""
    return bool(c) and not c.isspace() and c not in string.punctuation


def lines_of(block: Block, copy: bool = False) -> list[str]:
    """The block as lines of Markdown that mean the same in a file. Something fixed gets a name.

    In code a tab or the like cannot be said, only named. With `copy` a space takes its place, so that
    the lines can be copied into the file; in a line that is changed or removed the name has to be seen.
    """
    if block.fixed:
        cells = ": " + " | ".join(c for row in block.cells for c in row) if block.kind == "table" else ""
        return [printable(f"[{block.cells[0][0] if block.kind == 'other' else block.kind}{cells}]")]

    text = block.text
    before = {"heading": "#" * block.level + " ", "bullet": "- ", "number": "1. ", "check": "- [ ] "}.get(
        block.kind, "")
    outer, inner = ("    " * block.level, " " * len(before)) if block.listed else ("", "")
    fence = block.kind == "text" and "\v" in text and block.runs == (Run(text, code=True),)

    def spaced(code: str) -> str:
        return re.sub(r"[^\S ]", " ", code) if copy else code

    def written(exact: bool, show_code: Callable[[str], str]) -> list[str]:
        if fence:
            ticks = _ticks(text, 3)
            return [ticks, *map(show_code, text.split("\v")), ticks]
        shown = before + _markdown_of(block.runs, exact, show_code)
        return shown.replace("\v", f"\\\v{inner}").split("\v")

    key = replace(block, level=0).key if block.listed else block.key
    words = "".join(" " if run.code else run.text for run in block.runs)
    for exact in (False, True):
        lines = written(exact, spaced)
        if not exact and (_LOOKS_MARKED.search(words) or lines[-1].endswith("\\")):
            continue
        if [b.key for b in read_markdown("\n".join(lines))] == [key]:
            return [outer + line for line in written(exact, lambda code: _code(spaced(code)))]
    raise SectionError(
        f'Markdown cannot say the paragraph "{start_of(block)}" exactly, so nobody could see what '
        "would become of it. Nothing in this section is changed.")
