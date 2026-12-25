"""What a section of a document consists of, and how the blocks are read from Markdown. No I/O.

Markdown is read by markdown-it-py (CommonMark with tables), which the extra "gdocs" installs.
Whatever a section cannot take becomes a block of the kind "error", so that only the errors of
the section that is changed count. Nothing in the file is dropped without a word.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable, Iterator
from dataclasses import dataclass, replace
from functools import cached_property, lru_cache
import re
from typing import Any, NamedTuple
import unicodedata

DEEPEST_LEVEL = 8  # of a list in Google Docs, counted from 0
#: What the API removes from inserted text, and other characters without a meaning in a text. In a
#: document Google and other programs use the private ones for chips, marks and symbols.
UNWRITABLE = re.compile("[\x00-\x08\x0c-\x1f\x7f-\x9f\u2028\u2029\ue000-\uf8ff\ufdd0-\ufdef\ufffe\uffff]")
_ODD = re.compile(rf"[^\S \v\n]|{UNWRITABLE.pattern}")
_LISTS = {"bullet_list": "bullet", "ordered_list": "number"}
_REFUSED = {
    "blockquote": "a quotation (>) cannot be written",
    "html_block": "HTML cannot be written",
}


class SectionError(Exception):
    """Why the section cannot be changed as asked. The message is for the person."""


class Run(NamedTuple):
    text: str
    bold: bool = False
    italic: bool = False
    code: bool = False
    link: str | None = None
    struck: bool = False


@dataclass(frozen=True)
class Block:
    """A paragraph, or something that stays where it is: a table, an image, a section break."""

    kind: str  # "text" "heading" "bullet" "number" "check" "space" "table" "image" "other" "error"
    level: int = 0  # of a heading (1 to 6) or of a list item (0 and up)
    runs: tuple[Run, ...] = ()
    cells: tuple[tuple[str, ...], ...] = ()  # a table; for "other" and "error" what it is
    start: int = 0  # document only, as are the next three
    end: int = 0
    element: dict[str, Any] | None = None
    said: bool = False  # the file has this table, image or line, too
    #: Why a document paragraph cannot be written again, or a paragraph of the file not at all if
    #: the document does not have it yet. Of a table in the file: what it has beside words.
    holds: str = ""
    odd: tuple[tuple[int, str], ...] = ()  # see `odd_in`
    number: int = 1  # file only: where its numbered list starts

    @cached_property
    def key(self) -> tuple[Any, ...]:
        """What is compared."""
        return self.kind, self.level, compared(self.runs), self.cells

    @property
    def text(self) -> str:
        return "".join(run.text for run in self.runs)

    @property
    def paragraph(self) -> bool:
        """Whether the API can insert text into it."""
        return bool(self.element and "paragraph" in self.element)

    @property
    def fixed(self) -> bool:
        return self.kind in ("table", "image", "other")

    @property
    def listed(self) -> bool:
        return self.kind in ("bullet", "number", "check")


def _merged(chars: Iterable[Run]) -> tuple[Run, ...]:
    merged: list[Run] = []
    for c in chars:
        if merged and merged[-1][1:] == c[1:]:
            merged[-1] = merged[-1]._replace(text=merged[-1].text + c.text)
        else:
            merged.append(c)
    return tuple(merged)


def _settled(chars: list[Run], as_neighbours: bool = False) -> list[Run]:
    """The white space between two words keeps a mark only if all of it and both words have it.

    Elsewhere nobody can see a mark on it. With `as_neighbours` it gets every mark that both words
    have. So does a line break always, because Markdown can give it none.
    """
    words = [i for i, c in enumerate(chars) if not c.text.isspace()]
    for i, j in zip(words, words[1:]):
        if j == i + 1:
            continue
        having = [chars[i], chars[j]] if as_neighbours else [c for c in chars[i:j + 1] if c.text != "\v"]
        marks = [value if all(c[n] == value for c in having) else Run("")[n]
                 for n, value in enumerate(chars[i]) if n]
        chars[i + 1:j] = [Run(c.text, *marks) for c in chars[i + 1:j]]
    return chars


def runs_of(chars: Iterable[Run]) -> tuple[Run, ...]:
    """One Run per character in, merged runs out. No white space at the ends, except the indent of code."""
    kept = _settled([c for c in chars if not UNWRITABLE.match(c.text)])
    words = [i for i, c in enumerate(kept) if not c.text.isspace()]
    if not words:
        return ()
    first = words[0]
    while first and kept[first].code and kept[first - 1].code and kept[first - 1].text != "\v":
        first -= 1
        kept[first] = kept[words[0]]._replace(text=kept[first].text)
    return _merged(kept[first:words[-1] + 1])


def _narrow(chars: Iterable[Run], every: bool = False) -> list[Run]:
    """Several spaces become one, and none stays beside a line break. Code keeps its own.

    With `every`, a tab and the like is a space, too.
    """
    kept: list[Run] = []
    for c in chars:
        if every and c.text.isspace() and c.text != "\v":
            c = c._replace(text=" ")
        if c.text == "\v":
            while kept and kept[-1].text == " ":
                kept.pop()
        elif not c.code and c.text in " \n":
            if not kept or kept[-1].text in " \v" and not kept[-1].code:
                continue
            c = c._replace(text=" ")
        kept.append(c)
    return kept


def compared(runs: tuple[Run, ...]) -> tuple[Run, ...]:
    """What has to be the same for a paragraph to stay. White space only has to be there."""
    chars = [run._replace(text=c) for run in runs for c in unicodedata.normalize("NFC", run.text)]
    return _merged(_settled(_narrow(chars, every=True), as_neighbours=True))


def odd_in(text: str) -> tuple[tuple[int, str], ...]:
    """The tabs and special characters that `compared` passes over, each with the number of letters
    before it. A file that has them asks for them."""
    found, letters = [], 0
    if _ODD.search(text):
        for c in unicodedata.normalize("NFC", text):
            if _ODD.match(c):
                found.append((letters, c))
            else:
                letters += not c.isspace()
    return tuple(found)


def plain(text: str) -> str:
    """The words alone, as the cells of a table are compared."""
    return " ".join(unicodedata.normalize("NFC", UNWRITABLE.sub("", text)).split())


@lru_cache(maxsize=1)
def _parser() -> Callable[[str], Any]:
    """What makes a tree of nodes from Markdown."""
    try:
        from markdown_it import MarkdownIt
        from markdown_it.tree import SyntaxTreeNode
    except ImportError as exc:
        raise SectionError(
            "Reading the file needs one more package. Run: pip install 'howlwriter[gdocs]'") from exc
    parser = MarkdownIt("commonmark", {"maxNesting": 100, "store_labels": True, "inline_definitions": True})
    # Escaped characters stay apart: "\\[" begins no footnote and no check box.
    parser.enable(["table", "strikethrough"]).disable("text_join")
    # Addresses stay as they were typed, and `_unwritable` judges them.
    parser.normalizeLink = parser.normalizeLinkText = lambda url: url
    parser.validateLink = lambda url: True

    def tree(source: str) -> Any:
        tokens, lines = parser.parse(source), source.split("\n")
        for token in tokens:
            if token.type == "tr_open":
                token.meta["cells"] = _cells(lines[token.map[0]])
        used = {
            (part.meta.get("label"), part.attrs.get("href", part.attrs.get("src")))
            for token in tokens for part in token.children or () if part.type in ("link_open", "image")
        }
        # A definition that a link uses has done its work. Any other would vanish without a word.
        return SyntaxTreeNode([
            t for t in tokens if t.type != "definition" or (t.meta["id"], t.meta["url"]) not in used])

    return tree


def _cells(row: str) -> int:
    """How many cells a row of a table has. The parser drops those that the first row does not have."""
    parts = re.split(r"(?<!\\)\|", row.strip())
    return len(parts) - (not parts[0]) - (len(parts) > 1 and not parts[-1])


def read_markdown(source: str) -> list[Block]:
    """The blocks of a text without front matter."""
    return [block for node in _parser()(source).children for block in _blocks(node)]


def _error(what: str) -> Block:
    return Block("error", cells=((what,),))


def _chars(node: Any, like: Run = Run("")) -> Iterator[Run]:
    """The characters of a line, each as a Run with its marks."""
    for child in node.children:
        if child.type in ("text", "text_special", "code_inline"):
            if child.type == "text" and (note := re.search(r"\[\^[^\]\s]+\]", child.content)):
                raise SectionError(
                    f"a footnote cannot be written ({note[0]}). If it is none, write \\{note[0]}")
            code = child.type == "code_inline"
            yield from (like._replace(text=c, code=code) for c in child.content)
        elif child.type in ("softbreak", "hardbreak"):
            yield like._replace(text=" " if child.type == "softbreak" else "\v")
        elif child.type == "strong":
            yield from _chars(child, like._replace(bold=True))
        elif child.type == "em":
            yield from _chars(child, like._replace(italic=True))
        elif child.type == "s":
            yield from _chars(child, like._replace(struck=True))
        elif child.type == "link":
            url = str(child.attrs.get("href", ""))
            if child.meta.get("label", "").startswith("^"):
                raise SectionError("a footnote cannot be written")
            if url.startswith("#"):
                raise SectionError(f"a link to a place in the document cannot be written ({url})")
            if child.attrs.get("title"):
                raise SectionError(f'the title of a link cannot be written ("{child.attrs["title"]}")')
            words = list(_chars(child, like._replace(link=url)))
            if not words:
                raise SectionError(f'the link "{url}" has no text')
            yield from words
        elif child.type == "image":
            raise SectionError("an image inside a line of text cannot be written")
        else:
            raise SectionError(f"HTML cannot be written ({child.content[:40]})")


def _unwritable(chars: list[Run]) -> str:
    """Why the document cannot get this text. If it has it already, that does not matter."""
    for c in chars:
        if UNWRITABLE.match(c.text):
            return f"the character U+{ord(c.text):04X} cannot be written, because Google Docs removes it"
        if c.link and not re.match(r"(?i)(https?://|mailto:)[^\s/]", c.link):
            return f'the link "{c.link}" is not a full web or mail address'
    if any(c.text.isspace() and not c.code for c in chars[:1] + chars[-1:]):
        return "white space at the start or the end of a paragraph cannot be written"
    return ""


def _written(block: Block, node: Any) -> Block:
    """The block with the text of a node, or what is wrong with it."""
    try:
        chars = list(_chars(node.children[0]))
    except SectionError as error:
        return _error(str(error))
    odd = odd_in("".join(c.text for c in chars))
    block = replace(block, runs=runs_of(_narrow(chars)), holds=_unwritable(chars), odd=odd)
    if chars and not block.runs:
        return _error(block.holds or "a paragraph without words cannot be written")
    if block.kind == "heading" and "\v" in block.text:
        return _error("a line break in a heading cannot be written")
    return block


def _blocks(node: Any) -> Iterator[Block]:
    if node.type == "heading":
        block = _written(Block("heading", int(node.tag[1])), node)
        if block.kind == "error":
            # A heading still needs its name, or the sections of the file cannot be told apart.
            source = node.children[0].content
            yield Block("heading", int(node.tag[1]), runs_of(Run(c) for c in source))
        yield block
    elif node.type == "paragraph":
        parts = node.children[0].children
        images = [part for part in parts if part.type == "image"]
        blank = [part for part in parts if part.type == "text" and not part.content.strip()]
        if images and len(images) + len(blank) + sum(p.type == "softbreak" for p in parts) == len(parts):
            yield from (Block("image") for _ in images)
        else:
            yield _written(Block("text"), node)
    elif node.type in ("fence", "code_block"):
        chars = [Run(c, code=True) for c in node.content.removesuffix("\n").replace("\n", "\v")]
        if runs := runs_of(chars):
            yield Block("text", runs=runs, holds=_unwritable(chars), odd=odd_in(node.content))
    elif node.type in _LISTS:
        yield from _items(node, 0)
    elif node.type == "table":
        yield _table(node)
    elif node.type == "hr":  # named as in a document
        yield Block("other", cells=(("horizontal line",),))
    elif node.type == "definition" and node.meta["id"].startswith("^"):
        yield _error("a footnote cannot be written")
    elif node.type == "definition":
        line = f"[{node.meta['label']}]: {node.meta['url']}"
        yield _error(f'"{line}" defines a link, but nothing uses it, so it would be lost')
    elif node.type == "html_block" and re.search("page-?break", node.content):
        yield _error("a page break cannot be written")
    else:
        yield _error(_REFUSED.get(node.type, f"this cannot be written: {node.type}"))


def _items(node: Any, level: int) -> Iterator[Block]:
    kind, number = _LISTS[node.type], int(node.attrs.get("start", 1))
    if level > DEEPEST_LEVEL:
        yield _error(f"a list with more than {DEEPEST_LEVEL + 1} levels cannot be written")
        return
    for item in node.children:
        if not item.children:
            yield _error("an empty list item cannot be written")
        for position, part in enumerate(item.children):
            if part.type in _LISTS and position:
                yield from _items(part, level + 1)
            elif part.type == "paragraph" and not position:
                yield _item(Block(kind, level, number=number), part)
            elif part.type == "definition":
                yield from _blocks(part)
            elif position:
                yield _error("a list item that holds more than its text and lists below it cannot be written")
            else:
                yield _error("a list item that does not begin with text cannot be written")


def _item(block: Block, node: Any) -> Block:
    block, first = _written(block, node), node.children[0].children[:1]
    if block.runs and first[0].type == "text" and re.match(r"\[[ xX]\](?:\s|$)", first[0].content):
        chars = [run._replace(text=c) for run in block.runs for c in run.text]
        odd = tuple((letters - 2, c) for letters, c in block.odd)  # without the brackets
        block = as_check(replace(block, kind="check", runs=runs_of(chars[3:]), odd=odd))
    return block


def as_check(block: Block) -> Block:
    """A box with all its text struck through is only ticked, and the API does not tell which are."""
    if block.kind != "check" or not all(run.struck for run in block.runs):
        return block
    return replace(block, runs=tuple(run._replace(struck=False) for run in block.runs))


def _table(node: Any) -> Block:
    found = [row for part in node.children for row in part.children]
    if any(row.meta["cells"] > len(row.children) for row in found):
        return _error("a row of a table has more cells than its first row, so they would be lost")
    try:
        rows = [[list(_chars(cell.children[0])) for cell in row.children] for row in found]
    except SectionError as error:
        return _error(str(error))
    marked = any(c != Run(c.text) or _ODD.match(c.text) for row in rows for cell in row for c in cell)
    words = tuple(tuple(plain("".join(c.text for c in cell)) for cell in row) for row in rows)
    return Block("table", cells=words, holds="marks" if marked else "")
