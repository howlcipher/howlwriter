"""Change one section of a Google Docs document from Markdown. No I/O.

`plan` reads the answer of documents.get and the Markdown into the same kind of blocks, compares
them and returns the requests, the difference and the confirmation code. `verify` checks what was
read back. What cannot be written faithfully raises SectionError before anything is sent.

Only the first tab is looked at, because that is all documents.get returns in "body".
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Iterable, Iterator
from dataclasses import dataclass, replace
from difflib import SequenceMatcher
import hashlib
from itertools import zip_longest
import json
import re
from typing import Any

from howlwriter.domain.markdown import split_frontmatter
from howlwriter.publishing.google.blocks import (
    UNWRITABLE,
    Block,
    Run,
    SectionError,
    as_check,
    odd_in,
    plain,
    read_markdown,
    runs_of,
)
from howlwriter.publishing.google.lines import lines_of, printable, start_of

BULLET_PRESETS = {"bullet": "BULLET_DISC_CIRCLE_SQUARE", "number": "NUMBERED_DECIMAL_ALPHA_ROMAN"}
MONOSPACE = {"Courier New", "Roboto Mono", "Consolas", "Source Code Pro"}
INDENTS = ("indentFirstLine", "indentStart")
PARAGRAPH_FIELDS = (
    "alignment", "avoidWidowAndOrphan", "borderBetween", "borderBottom", "borderLeft", "borderRight",
    "borderTop", "direction", "indentEnd", *INDENTS, "keepLinesTogether", "keepWithNext",
    "lineSpacing", "namedStyleType", "pageBreakBefore", "shading", "spaceAbove", "spaceBelow",
    "spacingMode",
)
TEXT_FIELDS = (
    "backgroundColor,baselineOffset,bold,fontSize,foregroundColor,italic,link,smallCaps,"
    "strikethrough,underline,weightedFontFamily"
)
_NAMES = {
    "footnoteReference": "footnote", "inlineObjectElement": "image", "positionedObjectIds": "floating image",
    "person": "person chip", "richLink": "link chip", "pageBreak": "page break",
    "horizontalRule": "horizontal line", "sectionBreak": "section break",
    "tableOfContents": "table of contents",
}


@dataclass
class Line:
    """One paragraph or object of the section as it will be."""

    block: Block  # with its element if it stays as it is
    length: int
    bullet: tuple[str, str, int] | None  # list id, kind and level, first what it has, then what it gets
    new: bool = False
    remade: bool = False  # its list is made again, so its bullet and indent change


@dataclass
class Plan:
    requests: list[dict[str, Any]]  # empty when there is nothing to change
    difference: str
    code: str
    name: str
    after: list[Line]


def _units(value: str) -> int:
    return len(value.encode("utf-16-le")) // 2


# --- the document ---


def _kind_of(element: dict[str, Any]) -> str:
    """The API names what an element is by its one key beside the indexes."""
    return next((k for k in element if k not in ("startIndex", "endIndex")), "element")


def _named(element: dict[str, Any]) -> str:
    return element.get("paragraph", {}).get("paragraphStyle", {}).get("namedStyleType", "")


def _heading_level(element: dict[str, Any]) -> int:
    """0 for a heading without words too: Google Docs does not list it as one. A chip has words."""
    match = re.fullmatch(r"HEADING_([1-6])", _named(element))
    parts = element["paragraph"].get("elements", []) if match else []
    silent = ("textRun", "inlineObjectElement", "pageBreak", "columnBreak", "horizontalRule")
    return int(match[1]) if match and (
        _text_of(element) or any(_kind_of(part) not in silent for part in parts)) else 0


def _raw_text(element: dict[str, Any]) -> str:
    parts = element.get("paragraph", {}).get("elements", [])
    return "".join(part.get("textRun", {}).get("content", "") for part in parts)


def _text_of(element: dict[str, Any]) -> str:
    return _raw_text(element).strip()


def _words(value: str) -> str:
    return plain(value).casefold()


def _find_section(content: list[dict[str, Any]], section: str) -> tuple[int, int, int]:
    """Positions of the heading and of what follows the section, and the heading's level."""
    headings = [(i, _heading_level(e)) for i, e in enumerate(content) if _heading_level(e)]
    found = [(i, level) for i, level in headings if _words(_text_of(content[i])) == _words(section)]
    if not _words(section) or not found:
        names = ", ".join(f'"{_text_of(content[i])}"' for i, _ in headings)
        raise SectionError(
            f'There is no section "{section}" in the first tab of the document. '
            + (f"Its sections are: {names}." if names else "It has no headings."))
    if len(found) > 1:
        raise SectionError(f'{len(found)} headings are named "{section}". Nothing tells which is meant.')
    start, level = found[0]
    end = next((i for i, other in headings if i > start and other <= level), len(content))
    return start, end, level


def _table_cells(table: dict[str, Any]) -> tuple[tuple[str, ...], ...]:
    def cell_text(cell: dict[str, Any]) -> str:
        return plain(" ".join(_text_of(element) for element in cell.get("content", [])))

    return tuple(
        tuple(cell_text(cell) for cell in row.get("tableCells", [])) for row in table.get("tableRows", []))


def _bullet_of(document: dict[str, Any], block: Block | None) -> tuple[str, str, int] | None:
    """The id of its list, the kind of its mark and its level."""
    bullet = block.element.get("paragraph", {}).get("bullet") if block and block.element else None
    if not bullet:
        return None
    level = bullet.get("nestingLevel", 0)
    levels = document.get("lists", {}).get(bullet.get("listId"), {})
    levels = levels.get("listProperties", {}).get("nestingLevels", [])
    glyph = levels[level] if level < len(levels) else {}
    if glyph.get("glyphSymbol"):
        return bullet.get("listId"), "bullet", level
    numbered = glyph.get("glyphType") not in (None, "", "NONE", "GLYPH_TYPE_UNSPECIFIED")
    return bullet.get("listId"), "number" if numbered else "check", level


def _inside(element: dict[str, Any]) -> list[str]:
    """What a paragraph holds beside text that can be written."""
    paragraph = element["paragraph"]
    floating = ["positionedObjectIds"] * len(paragraph.get("positionedObjectIds", []))
    kinds = [*floating, *(_kind_of(part) for part in paragraph.get("elements", []))]
    special = ["special character"] * len(UNWRITABLE.findall(_raw_text(element)))
    return [_NAMES.get(kind, kind) for kind in kinds if kind != "textRun"] + special


def _document_block(document: dict[str, Any], element: dict[str, Any]) -> Block:
    block = Block("text", start=element.get("startIndex", 0), end=element["endIndex"], element=element)
    if "table" in element:
        return replace(block, kind="table", cells=_table_cells(element["table"]))
    if "paragraph" not in element:
        kind = _kind_of(element)
        return replace(block, kind="other", cells=((_NAMES.get(kind, kind),),))

    chars: list[Run] = []
    holds = ""
    for part in element["paragraph"].get("elements", []):
        run = part.get("textRun", {})
        style = run.get("textStyle", {})
        link = style.get("link") or {}
        if link and "url" not in link:
            holds = "a link to a place in the document"
        font = style.get("weightedFontFamily", {}).get("fontFamily")
        marks = (bool(style.get("bold")), bool(style.get("italic")), font in MONOSPACE, link.get("url"),
                 bool(style.get("strikethrough")))
        chars += [Run(c, *marks) for c in run.get("content", "").removesuffix("\n")]
    runs, inside = runs_of(chars), _inside(element)
    if inside:
        holds = f"{'an' if inside[0][0] in 'aeiou' else 'a'} {inside[0]}"
    if not runs:
        kind = "space" if not inside else "image" if set(inside) == {"image"} else "other"
        return replace(block, kind=kind, holds=holds, cells=((inside[0],),) if kind == "other" else ())

    block = replace(block, runs=runs, holds=holds, odd=odd_in(_raw_text(element)))
    level, bullet = _heading_level(element), _bullet_of(document, block)
    if level and "\v" in block.text:  # Markdown has headings of one line only
        runs = runs_of(run._replace(text=c) for run in runs for c in run.text.replace("\v", " "))
        block = replace(block, runs=runs, holds=holds or "a line break")
    if level:
        what = "a number" if bullet else ""
        return replace(block, kind="heading", level=level, holds=block.holds or what)
    if bullet:
        what = "a check box" if bullet[1] == "check" else ""
        return as_check(replace(block, kind=bullet[1], level=bullet[2], holds=holds or what))
    return replace(block, holds="the style of a title") if _named(element) in ("TITLE", "SUBTITLE") else block


def _level(block: Block) -> int | None:
    """The level of a list item in the document, which for a new one is that in the file. Else None."""
    if not block.element:
        return block.level if block.listed else None
    bullet = block.element.get("paragraph", {}).get("bullet")
    return bullet.get("nestingLevel", 0) if bullet else None


def _levels(blocks: Iterable[Block]) -> Iterator[tuple[int, int | None]]:
    """For each list item its level as Markdown counts it, which is by the items above it, and the
    level in the document of the last item that Markdown has beside it.

    An item without words, such as one with only a chip, is none that Markdown could have above
    another. Text ends a list, and so does a table, an image or a line that the file has, too.
    """
    above: list[tuple[int, bool]] = []  # the items that hold the next one: level, and if it has words
    for block in blocks:
        level = _level(block)
        if block.kind in ("text", "heading") or block.said:
            above = []
        beside = next((other for other, words in above if words and other >= (level or 0)), None)
        above = [item for item in above if level is None or item[0] < level]
        yield sum(words for _, words in above), beside
        if level is not None:
            above.append((level, block.listed))


def _as_markdown(blocks: list[Block]) -> list[Block]:
    """The blocks with the levels that a file can give them."""
    return [
        replace(block, level=level, holds=block.holds or "a list level that Markdown cannot say")
        if block.listed and level != block.level else block
        for block, (level, _) in zip(blocks, _levels(blocks))]


def _suggestions(value: Any) -> bool:
    if isinstance(value, dict):
        return any(k.startswith("suggested") and v for k, v in value.items()) or any(
            map(_suggestions, value.values()))
    return isinstance(value, list) and any(map(_suggestions, value))


# --- what the file says about this section ---


def _wanted(markdown: str, section: str, level: int) -> tuple[list[Block], list[str]]:
    """The blocks for the section, and what a person should know about the rest."""
    source = markdown.removeprefix("\ufeff").replace("\r\n", "\n").replace("\r", "\n")
    front, source = split_frontmatter(source)
    blocks = read_markdown(source)
    headings = [i for i, block in enumerate(blocks) if block.kind == "heading" and block.runs]
    named = [i for i in headings if _words(blocks[i].text) == _words(section)]
    notes = []
    if front.strip():
        keys = ", ".join(re.findall(r"(?m)^([^\s#-].*?):(?:\s|$)", front))
        notes.append(f"The front matter at the top of the file is not used: {printable(keys)}.")
    shift = 0
    if len(named) > 1:
        raise SectionError(f'The file has {len(named)} headings named "{section}".')
    if named:
        first = blocks[named[0]].level
        end = next((i for i in headings if i > named[0] and blocks[i].level <= first), len(blocks))
        if any(block.kind not in ("heading", "other") for block in blocks[:named[0]] + blocks[end:]):
            notes.append("The file also has text outside this section. It is not used.")
        shift = level - first
        blocks = blocks[named[0] + 1:end]
    elif any(blocks[i].level <= level for i in headings):
        raise SectionError(
            f'The file has headings, but none named "{section}" around its text. Put the new text under '
            f'a heading "{section}", or give a file with the text of that section alone.')
    for block in blocks:
        if block.kind == "error":
            raise SectionError(f"In the file, {block.cells[0][0]}.")
        if block.kind == "heading" and not block.runs:
            raise SectionError("In the file, a heading without text cannot be written.")
    if all(block.kind == "other" for block in blocks):  # nothing, or horizontal lines
        raise SectionError(f'The file has no text for the section "{section}".')
    shifted = [replace(b, level=b.level + shift) if b.kind == "heading" else b for b in blocks]
    if any(b.kind == "heading" and b.level > 6 for b in shifted):
        raise SectionError("A heading in the file would be deeper than heading 6 in the document.")
    if any(b.kind == "image" for b in blocks):
        notes.append("An image in the file only marks its place. The picture is not compared.")
    if any(b.kind == "table" and b.holds for b in blocks):
        notes.append("Of a table only the words are compared, not their formatting or links.")
    if any(b.kind == "number" and b.number != 1 for b in blocks):
        notes.append("Google Docs numbers its lists itself. The number in the file is not compared.")
    return shifted, notes


# --- the change ---


def _anchors(old: list[Block], new: list[Block]) -> list[tuple[int, int]]:
    """Where the tables, images and horizontal lines of the file are in the document and in the file.
    They have to be there already, in this order. Only lines at the end of the file may be left over.
    """
    found, i = [], 0
    for j, block in enumerate(new):
        if not block.fixed:
            continue
        while i < len(old) and old[i].key != block.key:
            i += 1
        if i == len(old) and all(other.kind == "other" for other in new[j:]):
            break
        if i == len(old):
            what = "horizontal line (---)" if block.kind == "other" else f"{block.kind} {lines_of(block)[0]}"
            raise SectionError(
                f"The {what} in the file is not in the section as it is there. The command cannot "
                "write or change a table, an image or a horizontal line.")
        found.append((i, j))
        i += 1
    return found


def _pairs(old: list[Block], new: list[Block]) -> dict[int, int]:
    """Which new paragraph replaces which old one, in order: the one that shares the most words with it,
    then one of the same kind. So a revised text stays on its side of a picture that the file leaves out.
    """
    if len(old) * len(new) > 1_000_000:  # it would take seconds to compare each with each
        return {n: n for n in range(min(len(old), len(new)))}
    words = [[set(re.findall(r"\w+", block.text.casefold())) for block in blocks] for blocks in (old, new)]

    def worth(i: int, j: int) -> int:
        same_kind = (old[i].kind, old[i].level) == (new[j].kind, new[j].level)
        return 10 * len(words[0][i] & words[1][j]) + same_kind

    best = [[0] * (len(new) + 1) for _ in range(len(old) + 1)]  # of what follows i and j
    for i in reversed(range(len(old))):
        for j in reversed(range(len(new))):
            best[i][j] = max(best[i + 1][j + 1] + worth(i, j), best[i + 1][j], best[i][j + 1])
    found, i, j = {}, 0, 0
    while i < len(old) and j < len(new):
        if best[i][j] == best[i + 1][j + 1] + worth(i, j):
            found[j] = i
            i, j = i + 1, j + 1
        elif best[i][j] == best[i + 1][j]:
            i += 1
        else:
            j += 1
    return found


class _Change:
    """Which blocks of the section are kept, written again, removed, and added."""

    def __init__(self, real: list[Block], new: list[Block], after: Block | None) -> None:
        anchors = _anchors(real, new)
        said = {i for i, _ in anchors}
        self.unused = sum(block.fixed for block in new) - len(anchors)  # horizontal lines at the end
        new = new[:len(new) - self.unused]
        self.real = real  # with the levels that the document shows
        self.old = old = _as_markdown(
            [replace(block, said=True) if i in said else block for i, block in enumerate(real)])
        self.after = after  # what follows the section in the body
        self.inserts: list[list[Block]] = [[] for _ in range(len(old) + 1)]  # before old[i]
        self.rewrites: dict[int, Block] = {}
        self.removed: set[int] = set()
        self.emptied: set[int] = set()  # the API cannot remove them
        self._compare(new, anchors)
        for i in sorted(self.removed | set(self.rewrites)):
            if old[i].holds:
                raise SectionError(
                    f'The paragraph "{start_of(old[i])}" holds {old[i].holds} and would be changed or '
                    "removed, which cannot be done. To keep it, leave it in the file as it is:\n"
                    + "\n".join(lines_of(old[i], copy=True)))
        for block in [*self.rewrites.values(), *(b for added in self.inserts for b in added)]:
            if block.holds:
                raise SectionError(f"In the file, {block.holds}.")
            if block.kind == "check":
                raise SectionError(f'A check box cannot be written: "{start_of(block)}" is new or changed.')
        self._keep_last_newlines()
        self._space()
        self._check_levels()

    def _compare(self, new: list[Block], anchors: list[tuple[int, int]]) -> None:
        for (i0, j0), (i1, j1) in zip([(-1, -1), *anchors], [*anchors, (len(self.old), len(new))]):
            where = [i for i in range(i0 + 1, i1) if not self.old[i].fixed and self.old[i].kind != "space"]
            added = new[j0 + 1:j1]
            matcher = SequenceMatcher(
                None, [self.old[i].key for i in where], [b.key for b in added], autojunk=False)
            for tag, a0, a1, b0, b1 in matcher.get_opcodes():
                if tag == "equal":  # a tab that only the file has is written; the document keeps its own
                    self.rewrites.update((i, block) for i, block in zip(where[a0:a1], added[b0:b1])
                                         if not Counter(block.odd) <= Counter(self.old[i].odd))
                    continue
                pairs = _pairs([self.old[i] for i in where[a0:a1]], added[b0:b1])
                self.removed.update(where[a0:a1])
                gap = where[a0 - 1] + 1 if a0 else where[0] if where else i1
                for n, block in enumerate(added[b0:b1]):
                    if n in pairs:
                        i = where[a0 + pairs[n]]
                        self.rewrites[i] = block
                        self.removed.remove(i)
                        gap = i + 1
                    else:
                        self.inserts[gap].append(block)

    def _keep_last_newlines(self) -> None:
        """The API cannot remove a paragraph right before a table, a break or the end."""
        for i in sorted(self.removed):
            following = self.old[i + 1] if i + 1 < len(self.old) else self.after
            if following and following.paragraph:
                continue
            self.removed.remove(i)
            before = i - 1
            while before in self.removed:
                before -= 1
            if before in self.rewrites:  # its text can move here, and it can be removed instead
                self.rewrites[i] = self.rewrites.pop(before)
                self.removed.add(before)
            else:
                self.emptied.add(i)

    def sequence(self) -> list[tuple[int, int | None, Block]]:
        """The section afterwards as (gap or position, number of the insert or None, block)."""
        found: list[tuple[int, int | None, Block]] = []
        for i, added in enumerate(self.inserts):
            found += [(i, n, block) for n, block in enumerate(added)]
            if i < len(self.old) and i not in self.removed:
                block = Block("space") if i in self.emptied else self.rewrites.get(i, self.old[i])
                found.append((i, None, block))
        return found

    def _space(self) -> None:
        """Where the section has empty lines between paragraphs, new paragraphs get them too."""
        filled = [i for i, block in enumerate(self.old) if block.kind != "space"]
        if not any(j > i + 1 and self.old[i].kind == self.old[j].kind == "text"
                   for i, j in zip(filled, filled[1:])):
            return
        sequence = self.sequence()
        wanted: list[tuple[int, int]] = []
        for (i, n, block), (j, m, following) in zip(sequence, sequence[1:]):
            if (n is None and m is None) or "space" in (block.kind, following.kind):
                continue
            if "text" not in (block.kind, following.kind) or "heading" in (block.kind, following.kind):
                continue
            wanted.append((j, m) if m is not None else (i, n + 1))
        for gap, position in reversed(wanted):
            self.inserts[gap].insert(position, Block("space"))

    def _check_levels(self) -> None:
        """Items that Markdown has beside or below one another have to come out like that."""
        sequence = self.sequence()
        for (i, n, block), (level, beside) in zip(sequence, _levels(block for *_, block in sequence)):
            own = _level(block)
            placed = n is not None or own != _level(self.real[i])  # there by this change
            if block.listed and (level != block.level or placed and beside not in (None, own)):
                raise SectionError(
                    f'Near "{start_of(block)}" an item is on a level that Markdown cannot say, so the '
                    "list would not get the levels of the file. Make this change in Google Docs.")

    @property
    def changes(self) -> bool:
        return bool(self.rewrites or self.removed or self.emptied or any(self.inserts))

    def difference(self) -> list[str]:
        found: list[str] = []
        minus: list[str] = []
        plus: list[str] = []

        def flush() -> None:
            found.extend([f"- {line}" for line in minus] + [f"+ {line}" for line in plus])
            minus.clear()
            plus.clear()

        for i, added in enumerate(self.inserts):
            for block in added:
                plus += lines_of(block) if block.kind != "space" else []
            if i == len(self.old):
                break
            block = self.old[i]
            if block.kind == "space":
                continue
            if i in self.rewrites or i in self.removed or i in self.emptied:
                minus += lines_of(block)
                plus += lines_of(self.rewrites[i]) if i in self.rewrites else []
            else:
                flush()
                found += [f"  {line}" for line in lines_of(block, copy=True)]
        flush()
        return found


def _model_kind(block: Block) -> str:
    return "code" if block.runs and all(run.code for run in block.runs) else block.kind


def _model(block: Block, at: int, replaced: Block | None, old: list[Block],
           body: list[Block]) -> Block | None:
    """The paragraph that new text should look like."""
    kind = _model_kind(block)
    if replaced is not None and replaced.runs and (_model_kind(replaced), replaced.level) == (
            kind, block.level):
        return replaced

    def nearest(blocks: list[Block], position: int, *wanted: Any) -> Block | None:
        found = [
            (abs(i - position), i, b) for i, b in enumerate(blocks)
            if b.runs and (_model_kind(b), b.level)[:len(wanted)] == wanted
        ]
        return min(found, key=lambda f: f[:2])[2] if found else None

    here = next((i for i, b in enumerate(body) if old and b.start == old[0].start), 0) + at
    if kind == "heading":
        return nearest(old, at, kind, block.level) or nearest(body, here, kind, block.level)
    return (nearest(old, at, kind, block.level) or nearest(old, at, kind)
            or nearest(old, at, "text") or nearest(body, here, "text"))


def _indented(block: Block, model: Block | None) -> Block:
    """With the tabs or spaces that the paragraph it should look like begins with. Nobody sees them in
    Markdown, but without them it would stand out."""
    if model is None or not model.element or _model_kind(block) != "text" or _model_kind(model) != "text":
        return block
    if "textRun" not in model.element["paragraph"]["elements"][0]:
        return block
    indent = re.match(r"[^\S\v]*", _raw_text(model.element))
    return replace(block, runs=(Run(indent[0]), *block.runs)) if indent and indent[0] else block


def _main_style(model: Block | None, code: bool) -> dict[str, Any]:
    """Font, size and colour of most of the model's text."""
    count: dict[str, int] = {}
    for part in (model.element["paragraph"]["elements"] if model else []):
        run = part.get("textRun")
        if run is None or "link" in run.get("textStyle", {}):
            continue
        style = {
            k: v for k, v in run.get("textStyle", {}).items()
            if k in ("weightedFontFamily", "fontSize", "foregroundColor")
        }
        marked = json.dumps(style, sort_keys=True)
        count[marked] = count.get(marked, 0) + len(run.get("content", "").strip())
    style = json.loads(max(count, key=count.__getitem__)) if count else {}
    if not code and style.get("weightedFontFamily", {}).get("fontFamily") in MONOSPACE:
        del style["weightedFontFamily"]
    return style


def _request(name: str, start: int, end: int, **body: Any) -> dict[str, Any]:
    return {name: {"range": {"startIndex": start, "endIndex": end}, **body}}


def _insert(index: int, text: str) -> dict[str, Any]:
    return {"insertText": {"location": {"index": index}, "text": text}}


def _no_bullets(start: int, end: int, indents: dict[str, Any]) -> list[dict[str, Any]]:
    """The API leaves an indent where a bullet was."""
    return [
        _request("deleteParagraphBullets", start, end),
        _request("updateParagraphStyle", start, end, paragraphStyle=indents, fields=",".join(INDENTS)),
    ]


def _paragraph_requests(start: int, block: Block, model: Block | None,
                        replaced: Block | None) -> list[dict[str, Any]]:
    """Every style that the new paragraph at `start` relies on."""
    end = start + _units(block.text) + 1
    style: dict[str, Any] = {}
    if model:
        style = dict(model.element["paragraph"].get("paragraphStyle", {}))
        for name in ("headingId", "tabStops", "namedStyleType"):
            style.pop(name, None)
        if model is not replaced:
            style.pop("pageBreakBefore", None)
        if block.listed and (model.kind, model.level) != (block.kind, block.level):
            for name in INDENTS:
                style.pop(name, None)
    style["namedStyleType"] = f"HEADING_{block.level}" if block.kind == "heading" else "NORMAL_TEXT"
    fields = [f for f in PARAGRAPH_FIELDS if not (block.listed and f in INDENTS and f not in style)]
    base = _main_style(model, False)
    found = [
        _request("updateParagraphStyle", start, end, paragraphStyle=style, fields=",".join(fields)),
        _request("updateTextStyle", start, end, textStyle=base, fields=TEXT_FIELDS),
    ]
    position = start
    for run in block.runs:
        following = position + _units(run.text)
        marks: dict[str, Any] = {}
        if run.bold:
            marks["bold"] = True
        if run.italic:
            marks["italic"] = True
        if run.struck:
            marks["strikethrough"] = True
        if run.code:
            code = _main_style(model, True).get("weightedFontFamily", {})
            keep = code.get("fontFamily") in MONOSPACE
            marks["weightedFontFamily"] = code if keep else {"fontFamily": "Courier New", "weight": 400}
        if run.link:
            marks["link"] = {"url": run.link}  # the API adds the colour and the underline
        if marks:
            found.append(_request(
                "updateTextStyle", position, following, textStyle=marks, fields=",".join(marks)))
        position = following
    return found


def _text_requests(document: dict[str, Any], change: _Change, heading: Block,
                   body: list[Block]) -> tuple[list[dict[str, Any]], list[Line], list[str]]:
    """From the end of the section to its start, so that earlier indexes stay valid."""
    old, real = change.old, change.real
    requests: list[dict[str, Any]] = []
    lines: list[Line] = []
    notes: list[str] = []
    following = change.after  # what stands at the current position
    following_bullet = _bullet_of(document, following)

    def write(start: int, block: Block, inherited: Any, model: Block | None, replaced: Block | None) -> None:
        """Style the text at `start` and note the line with the bullet it has then."""
        nonlocal following, following_bullet
        fits = inherited is not None and inherited[1:] == (block.kind, block.level)
        if inherited is not None and not fits:
            requests.append(_request("deleteParagraphBullets", start, start + _units(block.text) + 1))
        requests.extend(_paragraph_requests(start, block, model, replaced))
        following_bullet = inherited if fits else None
        following = replace(block, element={"paragraph": {}})
        lines.append(Line(block, _units(block.text) + 1, following_bullet, new=bool(block.runs)))

    for i in range(len(old), -1, -1):
        if i < len(old):
            block, bullet = old[i], _bullet_of(document, old[i])
            if i in change.removed:
                requests.append(_request("deleteContentRange", block.start, block.end))
            elif i in change.rewrites or i in change.emptied:
                new = change.rewrites.get(i, Block("space"))
                model = _model(new, i, block, real, body)
                new = _indented(new, model)
                if block.end - 1 > block.start:
                    requests.append(_request("deleteContentRange", block.start, block.end - 1))
                if new.runs:
                    requests.append(_insert(block.start, new.text))
                write(block.start, new, bullet, model, block)
            else:
                lines.append(Line(block, block.end - block.start, bullet))
                following, following_bullet = block, bullet

        previous = old[i - 1] if i else heading
        cursor = previous.end
        for new in reversed(change.inserts[i]):
            model = _model(new, i, None, real, body)
            new = _indented(new, model)
            places = []  # index, text, the bullet it gets there, what is split for it
            if following and following.paragraph:
                places.append((cursor, new.text + "\n", following_bullet, following))
            if previous.paragraph:
                places.append((cursor - 1, "\n" + new.text, _bullet_of(document, previous), previous))
            if not places:
                raise SectionError(
                    "There is no paragraph next to the place where the new text belongs, so it "
                    "cannot be added there.")
            # Best in its own list. A heading comes last: it may get a new id when it is split.
            index, text, inherited, split = min(places, key=lambda place: (
                not (new.listed and place[2] and place[2][1:] == (new.kind, new.level)),
                place[3].kind == "heading"))
            if split.kind == "heading" and split.end:  # one of the document, not a new one
                notes.append(f'New text has to be split off the heading "{start_of(split)}". If Google '
                             "gives the heading a new id for that, links to it lead nowhere.")
            requests.append(_insert(index, text))
            write(cursor, new, inherited, model, None)
    return requests, lines[::-1], notes


def _bullet_requests(document: dict[str, Any], lines: list[Line],
                     start: int) -> tuple[list[dict[str, Any]], list[str]]:
    """Make the lists with new items come out as one list each, with the right levels."""
    starts = []
    for line in lines:
        starts.append(start)
        start += line.length

    groups: list[list[int]] = []  # neighbouring list items, empty lines between them included
    open_group = False
    for i, line in enumerate(lines):
        if line.block.kind in BULLET_PRESETS:
            if not open_group:
                groups.append([])
            groups[-1].append(i)
            open_group = True
        elif line.block.kind != "space":
            open_group = False

    requests: list[dict[str, Any]] = []
    notes: list[str] = []
    for group in reversed(groups):
        runs: list[list[int]] = [[group[0]]]
        for i, j in zip(group, group[1:]):
            a, b = lines[i].block, lines[j].block
            if a.kind == b.kind:
                runs[-1].append(j)
                continue
            if b.level and any(lines[k].new for k in group):
                raise SectionError("A list that mixes numbers and bullets in one another cannot be written.")
            runs.append([j])

        for run in reversed(runs):
            items = [lines[i] for i in run]
            if not any(item.new for item in items):
                continue
            kept = [item for item in items if not item.new]
            first = items[0].block
            if first.kind == "number" and not kept and first.number != 1:
                raise SectionError(f"A new numbered list can only start at 1, not at {first.number}.")
            ids = {item.bullet[0] if item.bullet else None for item in items}
            if None not in ids and (len(ids) == 1 or ids <= {item.bullet[0] for item in kept if item.bullet}):
                continue  # the new items joined the list that is there
            if kept:
                notes.append(f'The list with "{start_of(kept[0].block)}" is made again with '
                             f"Google's standard {'numbering' if first.kind == 'number' else 'bullets'}.")
                if first.kind == "number" and _used_elsewhere(document, kept):
                    notes.append("That list also has items elsewhere; their numbering may change.")
            requests += _remade(lines, starts, run[0], run[-1], first.kind)
    return requests, notes


def _remade(lines: list[Line], starts: list[int], first: int, last: int,
            kind: str) -> list[dict[str, Any]]:
    """One new list over these lines. The API counts the tabs before an item as its level."""
    begin, end = starts[first], starts[last] + lines[last].length
    requests = _no_bullets(begin, end, {}) if any(line.bullet for line in lines[first:last + 1]) else []
    for i in range(last, first - 1, -1):
        line = lines[i]
        text = _raw_text(line.block.element) if line.block.element else line.block.text
        if text.startswith("\t"):
            raise SectionError("A list item begins with a tab, so its list cannot be made again.")
        if level := _level(line.block):
            requests.append(_insert(starts[i], "\t" * level))
            end += level
    requests.append(_request("createParagraphBullets", begin, end, bulletPreset=BULLET_PRESETS[kind]))
    for i in range(first, last + 1):
        line = lines[i]
        level = _level(line.block)
        line.remade = level is not None
        if level is not None:
            line.bullet = ("", kind, level)
        else:  # an empty line between the items
            own = line.block.element["paragraph"].get("paragraphStyle", {}) if line.block.element else {}
            requests += _no_bullets(starts[i], starts[i] + 1, {k: own[k] for k in INDENTS if k in own})
    return requests


def _used_elsewhere(document: dict[str, Any], kept: list[Line]) -> bool:
    ids = {line.bullet[0] for line in kept if line.bullet}
    here = {line.block.start for line in kept}
    return any(
        element.get("paragraph", {}).get("bullet", {}).get("listId") in ids
        and element.get("startIndex", 0) not in here
        for element in document["body"]["content"])


def _stays(blocks: list[Block]) -> str:
    names: list[str] = []
    for block in blocks:
        if block.paragraph:
            names += _inside(block.element)
        else:
            names.append("table" if block.kind == "table" else block.cells[0][0])
    return ", ".join(f"{names.count(n)} {n}{'s' if names.count(n) > 1 else ''}" for n in dict.fromkeys(names))


def _looks_beyond_markdown(blocks: list[Block]) -> list[str]:
    """Names of the formatting in these paragraphs that new text cannot get from Markdown."""
    found: set[str] = set()
    for block in blocks:
        plain_looks = set()
        for part in block.element["paragraph"].get("elements", []):
            style = part.get("textRun", {}).get("textStyle", {})
            if not part.get("textRun", {}).get("content", "").strip():
                continue
            found.update(name for name, on in {
                "underline": style.get("underline") and not style.get("link"),
                "superscript": style.get("baselineOffset") == "SUPERSCRIPT",
                "subscript": style.get("baselineOffset") == "SUBSCRIPT",
                "small capitals": style.get("smallCaps"),
                "highlighting": (style.get("backgroundColor") or {}).get("color"),
            }.items() if on)
            if not style.get("link") and (
                    style.get("weightedFontFamily", {}).get("fontFamily") not in MONOSPACE):
                plain_looks.add(json.dumps(
                    [style.get(k) for k in ("weightedFontFamily", "fontSize", "foregroundColor")],
                    sort_keys=True))
        if len(plain_looks) > 1:
            found.add("fonts, sizes or colours of single words")
    return sorted(found)


def _moved(value: Any, by: int) -> Any:
    """Elements or requests with other indexes, so that text above the section does not count."""
    if isinstance(value, dict):
        return {k: v + by if k in ("index", "startIndex", "endIndex") else _moved(v, by)
                for k, v in value.items()}
    return [_moved(v, by) for v in value] if isinstance(value, list) else value


def plan(document: dict[str, Any], section: str, markdown: str) -> Plan:
    content = document.get("body", {}).get("content", [])
    start, end, level = _find_section(content, section)
    name = _text_of(content[start])
    if any(map(_suggestions, content[start:end])):
        raise SectionError(
            f'The section "{name}" has open suggestions. Accept or reject them in Google Docs first.')

    body = [_document_block(document, element) for element in content]
    heading = body[start]
    wanted, notes = _wanted(markdown, section, level)
    change = _Change(body[start + 1:end], wanted, body[end] if end < len(body) else None)
    if change.unused:
        notes.append("The horizontal line (---) at the end of the text only separates it from what follows. "
                     "It is not used.")
    requests: list[dict[str, Any]] = []
    lines: list[Line] = []
    if change.changes:
        requests, lines, split = _text_requests(document, change, heading, body)
        bullets, more = _bullet_requests(document, lines, heading.end)
        requests += bullets
        notes += [*split, *more]

    found = [
        f"Document: {printable(document.get('title', ''))} ({document.get('documentId')})",
        f"Section: {printable(name)}", "", *change.difference(), "",
    ]
    if stays := _stays(change.old):
        found.append(f"Stays in place: {stays}.")
    if gone := [change.old[i] for i in sorted({*change.rewrites, *change.removed, *change.emptied})]:
        found.append("Comments and bookmarks in replaced or removed paragraphs lose their place.")
        if looks := _looks_beyond_markdown(gone):
            found.append(f"Formatting there that Markdown cannot say is lost: {', '.join(looks)}.")
        if any(block.kind == "heading" for block in gone):
            found.append("A heading is replaced or removed, so links to it may lead nowhere.")
    difference = "\n".join([*found, *dict.fromkeys(notes)]).rstrip()
    code = hashlib.sha256(json.dumps(
        [_moved(content[start:end], -heading.start), _moved(requests, -heading.start), difference],
        sort_keys=True).encode()).hexdigest()[:12]
    return Plan(requests, difference, code, name, lines)


# --- after writing ---


def _bare(value: Any, *also: str) -> Any:
    """The answer without indexes, to compare what did not have to change."""
    if isinstance(value, dict):
        skip = ("startIndex", "endIndex", *also)
        return {k: _bare(v, *also) for k, v in value.items() if k not in skip}
    if isinstance(value, list):
        return [_bare(v, *also) for v in value]
    return value


def _look(element: dict[str, Any], remade: bool = False) -> Any:
    """A paragraph without what new text next to it may change: its id and the style of its newline."""
    found = _bare(element, "headingId", *(("bullet", *INDENTS) if remade else ()))
    parts = found.get("paragraph", {}).get("elements", [])
    if parts and "textRun" in parts[-1]:
        parts[-1]["textRun"]["content"] = parts[-1]["textRun"]["content"].removesuffix("\n")
        if not parts[-1]["textRun"]["content"]:
            parts.pop()
    return found


def _heading_ids(content: list[dict[str, Any]]) -> list[tuple[str, Any]]:
    """What links to headings lead to."""
    return [(_text_of(element), element["paragraph"]["paragraphStyle"].get("headingId"))
            for element in content if _heading_level(element)]


def verify(before: dict[str, Any], after: dict[str, Any], planned: Plan) -> list[str]:
    """What differs from what was meant; empty when the change is confirmed."""
    old, new = before["body"]["content"], after.get("body", {}).get("content", [])
    try:
        start, end, _ = _find_section(old, planned.name)
        new_start, new_end, _ = _find_section(new, planned.name)
    except SectionError as error:
        return [str(error)]
    found = []
    blocks = [_document_block(after, element) for element in new[new_start + 1:new_end]]
    for line, block in zip_longest(planned.after, blocks):
        if line and block:
            was, bullet = line.block.element, _bullet_of(after, block)
            same = was is None or _look(was, line.remade) == _look(block.element, line.remade)
            same = same and (bullet or ())[1:] == (line.bullet or ())[1:]  # its kind and level
            meant = replace(line.block, level=block.level) if block.listed else line.block
            if same and meant.key == block.key:
                continue
        here = (line and line.block) or block
        shown = lines_of(here)[0] if here.fixed else start_of(here) or "an empty line"
        found.append(f"The section is not as it was meant, from here on: {shown}")
        break
    if _bare(old[:start]) != _bare(new[:new_start]):
        found.append("Something before the section changed.")
    if _look(old[start]) != _look(new[new_start]):
        found.append("The heading of the section changed.")
    if _bare(old[end:], "headingId") != _bare(new[new_end:], "headingId"):
        found.append("Something after the section changed.")
    kept = [line.block.element for line in planned.after if line.block.element]
    stayed, there = [*old[:start + 1], *kept, *old[end:]], _heading_ids(new)
    return found + [f'Links to the heading "{heading[0]}" may lead nowhere now: Google gave it a new id.'
                    for heading in _heading_ids(stayed) if heading not in there]
