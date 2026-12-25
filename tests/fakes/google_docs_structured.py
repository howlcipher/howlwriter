"""A Google document that treats requests as the Docs API does (test support, no network).

The body is a list of UTF-16 code units, because the API counts them. A newline carries the style
of its paragraph. Requests that the API refuses are refused here, and a batch is applied as a whole
or not at all. Where Google's reference leaves a result open, ``Behaviour`` chooses it and the tests
run with every choice, so that the publisher cannot rely on one.

Reference: https://developers.google.com/docs/api/reference/rest/v1/documents/request
"""

from __future__ import annotations

import copy
import itertools
import re
from dataclasses import dataclass, field
from types import SimpleNamespace
from typing import Any, Callable

from howlwriter.publishing.base import RevisionConflictError

TEXT_FIELDS = {
    "backgroundColor", "baselineOffset", "bold", "fontSize", "foregroundColor", "italic", "link",
    "smallCaps", "strikethrough", "underline", "weightedFontFamily",
}
PARAGRAPH_FIELDS = {
    "alignment", "avoidWidowAndOrphan", "borderBetween", "borderBottom", "borderLeft", "borderRight",
    "borderTop", "direction", "indentEnd", "indentFirstLine", "indentStart", "keepLinesTogether",
    "keepWithNext", "lineSpacing", "namedStyleType", "pageBreakBefore", "shading", "spaceAbove",
    "spaceBelow", "spacingMode",
}
STRUCTURE = {"sectionBreak", "table", "tableRow", "tableCell", "tableEnd"}
PRESETS = {"BULLET_DISC_CIRCLE_SQUARE": "bullets", "NUMBERED_DECIMAL_ALPHA_ROMAN": "numbers"}
MONOSPACE = {"Courier New", "Roboto Mono", "Consolas"}
_STRIPPED = re.compile("[\x00-\x08\x0c-\x1f\ue000-\uf8ff]")


class ApiError(Exception):
    """HTTP 400 of the real API, whose exception has the status in the same place."""

    resp = SimpleNamespace(status=400)


@dataclass(frozen=True)
class Behaviour:
    """Results that the reference does not settle."""

    merged_paragraph: str = "last"  # which paragraph's style survives when two are merged
    inserted_text: str = "before"  # new text looks like the text "before" or "after" it
    named_style_clears: bool = True  # a new named style drops the other paragraph properties
    joins_lists: bool = True  # a new list right after one of the same kind continues it
    bullets_keep_level: bool = True  # of a paragraph that has one already; else its tabs are counted
    split_heading: str = "last"  # which part keeps the id, and with it the links that lead there


# Any three of these choices meet in all their combinations.
BEHAVIOURS = [
    Behaviour(("last", "first")[a], ("before", "after")[b], not c, not d, not (a ^ b ^ c),
              ("last", "first")[b ^ c ^ d])
    for a, b, c, d in itertools.product((0, 1), repeat=4)
]


@dataclass
class Unit:
    """What one index of the body holds."""

    kind: str = "text"  # "text", a kind of ParagraphElement, or one of STRUCTURE
    char: str = ""
    style: dict[str, Any] = field(default_factory=dict)
    paragraph: dict[str, Any] | None = None  # on a newline
    bullet: dict[str, Any] | None = None  # on a newline
    suggested: dict[str, list[str]] = field(default_factory=dict)

    @property
    def newline(self) -> bool:
        return self.char == "\n"


def _utf16(text: str) -> list[str]:
    data = text.encode("utf-16-le")
    return [chr(int.from_bytes(data[i:i + 2], "little")) for i in range(0, len(data), 2)]


def _string(units: list[Unit]) -> str:
    return "".join(u.char for u in units).encode("utf-16-le", "surrogatepass").decode("utf-16-le")


def _points(size: float) -> dict[str, Any]:
    return {"magnitude": size, "unit": "PT"}


# --- building a document ---


def text(value: str, suggested: dict[str, list[str]] | None = None, **style: Any) -> list[Unit]:
    return [Unit(char=c, style=dict(style), suggested=dict(suggested or {})) for c in _utf16(value)]


def bold(value: str) -> list[Unit]:
    return text(value, bold=True)


def italic(value: str) -> list[Unit]:
    return text(value, italic=True)


def link(value: str, url: str) -> list[Unit]:
    return text(value, link={"url": url}, underline=True)


def inline(kind: str = "inlineObjectElement") -> list[Unit]:
    """An image, or another thing inside a paragraph: "footnoteReference", "person", ..."""
    return [Unit(kind=kind)]


def p(*parts: str | list[Unit], named: str = "NORMAL_TEXT", bullet: dict[str, Any] | None = None,
      **style: Any) -> list[Unit]:
    units = [u for part in parts for u in (text(part) if isinstance(part, str) else part)]
    last = dict(units[-1].style) if units and units[-1].kind == "text" else {}
    last.pop("link", None)
    return [*units, Unit(char="\n", style=last, paragraph={"namedStyleType": named, **style}, bullet=bullet)]


def h(level: int, value: str, **style: Any) -> list[Unit]:
    return p(value, named=f"HEADING_{level}", headingId="h." + value.lower().replace(" ", "-"), **style)


def li(*parts: str | list[Unit], level: int = 0, kind: str = "bullets", name: str = "") -> list[Unit]:
    """A list item. Items of one kind belong to one list unless they are given different names."""
    return p(*parts, bullet={"listId": f"kix.{kind}{name}", "nestingLevel": level},
             indentStart=_points(36 * (level + 1)), indentFirstLine=_points(36 * level + 18))


def num(*parts: str | list[Unit], level: int = 0, name: str = "") -> list[Unit]:
    return li(*parts, level=level, kind="numbers", name=name)


def table(*rows: list[str]) -> list[Unit]:
    cells = [[Unit("tableRow"), *(u for cell in row for u in (Unit("tableCell"), *p(cell)))] for row in rows]
    return [Unit("table"), *itertools.chain(*cells), Unit("tableEnd")]


def section_break() -> list[Unit]:
    return [Unit("sectionBreak")]


# --- the document and its API ---


class StructuredDocs:
    """One document that takes the place of the Docs and Drive clients."""

    title = "Harbour report"

    def __init__(self, *blocks: list[Unit], behaviour: Behaviour = Behaviour()) -> None:
        self.units = [Unit("sectionBreak"), *copy.deepcopy(list(itertools.chain(*blocks)))]
        self.behaviour = behaviour
        self.revision = 1
        self.folder = "where the owner keeps it"
        self.batches: list[list[dict[str, Any]]] = []  # what was applied
        self.after_read: Callable[[StructuredDocs], None] | None = None
        self.before_write: Callable[[StructuredDocs], None] | None = None
        self.after_write: Callable[[StructuredDocs], None] | None = None
        self._ids = itertools.count(1)

    def get_document(self, doc_id: str) -> dict[str, Any]:
        found = {
            "documentId": doc_id,
            "title": self.title,
            "revisionId": f"rev-{self.revision}",
            "body": {"content": self._content(0, len(self.units))},
            "lists": self._lists(),
        }
        if self.after_read:
            self.after_read(self)
        return found

    def batch_update(self, doc_id: str, requests: list[dict[str, Any]],
                     required_revision_id: str | None = None) -> dict[str, Any]:
        if self.before_write:
            self.before_write(self)
        if required_revision_id is not None and required_revision_id != f"rev-{self.revision}":
            raise RevisionConflictError("requiredRevisionId is not the latest revision")
        kept = copy.deepcopy(self.units)
        try:
            for request in requests:
                [(name, body)] = request.items()
                self._apply(name, copy.deepcopy(body))
        except Exception:
            self.units = kept
            raise
        self.batches.append(requests)
        self.revision += 1
        if self.after_write:
            self.after_write(self)
        return {"documentId": doc_id, "replies": [{} for _ in requests],
                "writeControl": {"requiredRevisionId": f"rev-{self.revision}"}}

    def create_document(self, title: str) -> dict[str, Any]:
        raise AssertionError("a section edit creates no document")

    def move_to_folder(self, doc_id: str, folder: str) -> dict[str, Any]:
        self.folder = folder
        return {"id": doc_id}

    # --- requests ---

    def _apply(self, name: str, body: dict[str, Any]) -> None:
        if name == "insertText":
            self._insert(self._index(body.pop("location")), body.pop("text"))
        elif name == "deleteContentRange":
            self._delete(*self._range(body.pop("range")))
        elif name == "updateTextStyle":
            self._text_style(*self._range(body.pop("range")), body.pop("textStyle"), body.pop("fields", ""))
        elif name == "updateParagraphStyle":
            self._paragraph_style(
                *self._range(body.pop("range")), body.pop("paragraphStyle"), body.pop("fields", ""))
        elif name == "createParagraphBullets":
            self._create_bullets(*self._range(body.pop("range")), body.pop("bulletPreset"))
        elif name == "deleteParagraphBullets":
            self._delete_bullets(*self._range(body.pop("range")))
        else:
            raise NotImplementedError(f"this double does not know {name}")
        _need(not body, f"Unknown name in {name}: {sorted(body)}")

    def _index(self, location: dict[str, Any]) -> int:
        _need(set(location) == {"index"}, f"Unknown name in location: {location}")
        return location["index"]

    def _range(self, given: dict[str, Any]) -> tuple[int, int]:
        _need(set(given) == {"startIndex", "endIndex"}, f"Unknown name in range: {given}")
        start, end = given["startIndex"], given["endIndex"]
        _need(1 <= start < end, "The range should not be empty.")
        _need(end <= len(self.units), f"Index {end - 1} must be less than the end index of the segment.")
        return start, end

    def _insert(self, index: int, value: str) -> None:
        _need(1 <= index < len(self.units), f"Index {index} must be less than the end index of the segment.")
        here = self.units[index]
        _need(here.kind not in STRUCTURE,
              "The insertion index must be inside the bounds of an existing paragraph.")
        _need(not _low(here), "The insertion index cannot be within a grapheme cluster.")
        value = _STRIPPED.sub("", value)
        _need(bool(value), "Insert text requests must specify text to insert.")
        before = self.units[index - 1]
        like = before if self.behaviour.inserted_text == "before" and before.kind == "text" else here
        home = self.units[self._newline(index)]
        new = [Unit(char=c, style=copy.deepcopy(like.style)) for c in _utf16(value)]
        parts = [*(unit for unit in new if unit.newline), home]
        for unit in parts[:-1]:
            unit.paragraph, unit.bullet = copy.deepcopy(home.paragraph), copy.deepcopy(home.bullet)
        kept = parts[0 if self.behaviour.split_heading == "first" else -1]
        for unit in parts:
            if unit is not kept and unit.paragraph and "headingId" in unit.paragraph:
                unit.paragraph["headingId"] = f"h.new{next(self._ids)}"
        self.units[index:index] = new

    def _delete(self, start: int, end: int) -> None:
        _need(end < len(self.units),
              "The range cannot include the newline character at the end of the segment.")
        gone, after = self.units[start:end], self.units[end]
        depth = 0
        for unit in gone:
            depth += {"table": 1, "tableEnd": -1}.get(unit.kind, 0)
            inside = unit.kind not in ("tableRow", "tableCell") or depth > 0
            _need(depth >= 0 and inside, "Invalid deletion range. Cannot delete the requested range.")
        _need(depth == 0, "Invalid deletion range. Cannot delete the requested range.")
        _need(not (gone[-1].newline and after.kind in STRUCTURE),
              "Invalid deletion range. Cannot delete the newline before a table or section break.")
        _need(not _low(gone[0]) and not _low(after), "Cannot delete one code unit of a surrogate pair.")
        whole = self._starts_paragraph(start) and gone[-1].newline
        first = next((u for u in gone if u.newline), None)
        if first and not whole and after.kind not in STRUCTURE and self.behaviour.merged_paragraph == "first":
            survivor = self.units[self._newline(end)]
            survivor.paragraph, survivor.bullet = first.paragraph, first.bullet
        del self.units[start:end]

    def _text_style(self, start: int, end: int, style: dict[str, Any], fields: str) -> None:
        names = _fields(fields, TEXT_FIELDS, style)
        if style.get("link"):
            colour = {"color": {"rgbColor": {"red": 0.06, "green": 0.33, "blue": 0.8}}}
            for name, value in (("foregroundColor", colour), ("underline", True)):
                if name not in names:
                    names, style = names | {name}, {**style, name: value}
        for unit in self.units[start:end]:
            if unit.kind not in STRUCTURE:
                _set(unit.style, names, style)
        for position in self._paragraphs(start, end):
            bullet = self.units[position].bullet
            if bullet and start <= self._paragraph_start(position) and position < end:
                _set(bullet.setdefault("textStyle", {}), names, style)

    def _paragraph_style(self, start: int, end: int, style: dict[str, Any], fields: str) -> None:
        names = _fields(fields, PARAGRAPH_FIELDS, style)
        for position in self._paragraphs(start, end):
            unit = self.units[position]
            assert unit.paragraph is not None
            if "namedStyleType" in names:
                named = style.get("namedStyleType", "NORMAL_TEXT")
                changed = named != unit.paragraph["namedStyleType"]
                heading = unit.paragraph.pop("headingId", None)
                if self.behaviour.named_style_clears and changed:
                    unit.paragraph = {}
                unit.paragraph["namedStyleType"] = named
                if named.startswith("HEADING_"):
                    same = heading and not changed
                    unit.paragraph["headingId"] = heading if same else f"h.new{next(self._ids)}"
            _set(unit.paragraph, names - {"namedStyleType"}, style)

    def _create_bullets(self, start: int, end: int, preset: str) -> None:
        kind = PRESETS.get(preset)
        _need(kind is not None, f"this double does not know the preset {preset}")
        positions = self._paragraphs(start, end)
        begin = self._paragraph_start(positions[0])
        before = self.units[begin - 1]
        list_id = f"kix.{kind}-new{next(self._ids)}"
        if self.behaviour.joins_lists and before.newline and before.bullet and _kind(before.bullet) == kind:
            list_id = before.bullet["listId"]
        for position in reversed(positions):
            first, unit = self._paragraph_start(position), self.units[position]
            assert unit.paragraph is not None
            if unit.bullet and self.behaviour.bullets_keep_level:  # and tabs stay in the text
                level = unit.bullet["nestingLevel"]
            else:
                level = 0
                while self.units[first + level].char == "\t":
                    level += 1
                del self.units[first:first + level]
            unit.bullet = {"listId": list_id, "nestingLevel": min(level, 8)}
            unit.paragraph.update(
                indentStart=_points(36 * (level + 1)), indentFirstLine=_points(36 * level + 18))

    def _delete_bullets(self, start: int, end: int) -> None:
        for position in self._paragraphs(start, end):
            unit = self.units[position]
            assert unit.paragraph is not None
            if unit.bullet:
                indent = _points(36 * (unit.bullet["nestingLevel"] + 1))
                unit.paragraph.update(indentStart=indent, indentFirstLine=indent)
            unit.bullet = None

    # --- paragraphs ---

    def _newline(self, index: int) -> int:
        return next(i for i in range(index, len(self.units)) if self.units[i].newline)

    def _starts_paragraph(self, index: int) -> bool:
        return self.units[index - 1].newline or self.units[index - 1].kind in STRUCTURE

    def _paragraph_start(self, position: int) -> int:
        while not self._starts_paragraph(position):
            position -= 1
        return position

    def _paragraphs(self, start: int, end: int) -> list[int]:
        """Positions of the newlines of all paragraphs that a range touches."""
        found, index = [], start
        while index < end:
            if self.units[index].kind in STRUCTURE:
                index += 1
                continue
            index = self._newline(index)
            found.append(index)
            index += 1
        return found

    # --- the answer of documents.get ---

    def _content(self, start: int, stop: int) -> list[dict[str, Any]]:
        found, i = [], start
        while i < stop:
            kind = self.units[i].kind
            if kind == "table":
                end = self._table_end(i)
                found.append(_at(i, end, table=self._table(i, end)))
            elif kind == "sectionBreak":
                end = i + 1
                found.append(_at(i, end, sectionBreak={"sectionStyle": {}}))
            else:
                end = self._newline(i) + 1
                found.append(_at(i, end, paragraph=self._paragraph(i, end)))
            i = end
        return found

    def _table_end(self, start: int) -> int:
        return next(i for i in range(start, len(self.units)) if self.units[i].kind == "tableEnd") + 1

    def _table(self, start: int, end: int) -> dict[str, Any]:
        marks = [i for i in range(start, end) if self.units[i].kind in STRUCTURE]
        rows: list[dict[str, Any]] = []
        for i, following in zip(marks, marks[1:]):
            if self.units[i].kind == "tableRow":
                row_end = next(j for j in marks if j > i and self.units[j].kind in ("tableRow", "tableEnd"))
                rows.append(_at(i, row_end, tableCells=[]))
            elif self.units[i].kind == "tableCell":
                cell = _at(i, following, content=self._content(i + 1, following))
                rows[-1]["tableCells"].append(cell)
        return {"rows": len(rows), "columns": len(rows[0]["tableCells"]), "tableRows": rows}

    def _paragraph(self, start: int, end: int) -> dict[str, Any]:
        elements, i = [], start
        while i < end:
            unit, j = self.units[i], i + 1
            if unit.kind == "text":
                while j < end and self.units[j].kind == "text" and (
                        (self.units[j].style, self.units[j].suggested) == (unit.style, unit.suggested)):
                    j += 1
                run = {"content": _string(self.units[i:j]), "textStyle": copy.deepcopy(unit.style)}
                elements.append(_at(i, j, textRun={**run, **copy.deepcopy(unit.suggested)}))
            else:
                elements.append(_at(i, j, **{unit.kind: {"textStyle": {}, **copy.deepcopy(unit.suggested)}}))
            i = j
        last = self.units[end - 1]
        found = {"elements": elements, "paragraphStyle": copy.deepcopy(last.paragraph)}
        if last.bullet:
            found["bullet"] = {k: v for k, v in copy.deepcopy(last.bullet).items() if v != 0}
        return found

    def _lists(self) -> dict[str, Any]:
        glyph = {
            "bullets": {"glyphSymbol": "\u25cf"},
            "numbers": {"glyphType": "DECIMAL"},
            "checkboxes": {"glyphType": "GLYPH_TYPE_UNSPECIFIED"},
        }
        return {
            u.bullet["listId"]: {"listProperties": {"nestingLevels": [dict(glyph[_kind(u.bullet)])] * 9}}
            for u in self.units if u.bullet
        }

    # --- what tests look at ---

    def show(self) -> list[str]:
        """The document as lines that look like Markdown, read from the units themselves."""
        found, i = [], 1
        while i < len(self.units):
            kind = self.units[i].kind
            if kind == "table":
                end = self._table_end(i)
                found.append("[" + _string(self.units[i:end]).strip().replace("\n", " | ") + "]")
            elif kind == "sectionBreak":
                end = i + 1
                found.append("[sectionBreak]")
            else:
                end = self._newline(i) + 1
                found.append(self._prefix(end - 1) + _marked(self.units[i:end - 1]))
            i = end
        return found

    def _prefix(self, position: int) -> str:
        unit = self.units[position]
        assert unit.paragraph is not None
        named = unit.paragraph["namedStyleType"]
        if unit.bullet:
            mark = {"bullets": "- ", "numbers": "1. ", "checkboxes": "[] "}[_kind(unit.bullet)]
            return "  " * unit.bullet["nestingLevel"] + mark
        return "#" * int(named[-1]) + " " if named.startswith("HEADING_") else ""

    def find(self, value: str) -> tuple[int, int]:
        """The range of a text that occurs once."""
        wanted, chars = _utf16(value), [u.char for u in self.units]
        [start] = [i for i in range(len(chars)) if chars[i:i + len(wanted)] == wanted]
        return start, start + len(wanted)

    def styles(self, value: str) -> list[dict[str, Any]]:
        """The different text styles in a text that occurs once."""
        start, end = self.find(value)
        found: list[dict[str, Any]] = []
        for unit in self.units[start:end]:
            style = {k: v for k, v in unit.style.items() if v}
            if style not in found:
                found.append(style)
        return found

    def paragraph(self, value: str) -> Unit:
        """The newline that carries the style and the bullet of the paragraph with this text."""
        return self.units[self._newline(self.find(value)[0])]

    def around(self, heading: str) -> tuple[list[Unit], list[Unit]]:
        """Everything before a section, with its heading, and everything after it, without heading ids."""
        named = {}
        for i, unit in enumerate(self.units):
            if unit.newline and unit.paragraph and unit.paragraph["namedStyleType"].startswith("HEADING_"):
                if not self._starts_paragraph(i):  # one without text begins no section
                    named[i] = int(unit.paragraph["namedStyleType"][-1])
        start = next(i for i in named if _string(self.units[self._paragraph_start(i):i]) == heading)
        following = next((i for i in named if i > start and named[i] <= named[start]), None)
        end = len(self.units) if following is None else self._paragraph_start(following)
        parts = copy.deepcopy(self.units[:start + 1]), copy.deepcopy(self.units[end:])
        for unit in itertools.chain(*parts):
            (unit.paragraph or {}).pop("headingId", None)
        return parts

    def heading_ids(self) -> dict[str, str]:
        """What links to a heading lead to."""
        return {
            _string(self.units[self._paragraph_start(i):i]): unit.paragraph["headingId"]
            for i, unit in enumerate(self.units) if unit.newline and "headingId" in (unit.paragraph or {})
        }


def _need(condition: bool, message: str) -> None:
    if not condition:
        raise ApiError(f"HTTP 400: {message}")


def _low(unit: Unit) -> bool:
    return "\udc00" <= unit.char <= "\udfff"


def _kind(bullet: dict[str, Any]) -> str:
    return re.match(r"kix\.([a-z]+)", bullet["listId"])[1]  # type: ignore[index]


def _at(start: int, end: int, **what: Any) -> dict[str, Any]:
    """The API leaves out numbers that are zero."""
    return {**({"startIndex": start} if start else {}), "endIndex": end, **what}


def _fields(fields: str, known: set[str], given: dict[str, Any]) -> set[str]:
    names = known if fields == "*" else {name for name in fields.replace(" ", "").split(",") if name}
    _need(bool(names), "At least one field must be listed in 'fields'.")
    _need(names <= known, f"Invalid field: {sorted(names - known)}")
    _need(set(given) <= names, f"set but not listed in 'fields': {sorted(set(given) - names)}")
    return set(names)


def _set(target: dict[str, Any], names: set[str], given: dict[str, Any]) -> None:
    for name in names:
        if given.get(name) is None:
            target.pop(name, None)
        else:
            target[name] = copy.deepcopy(given[name])


def _marked(units: list[Unit]) -> str:
    def marks(unit: Unit) -> tuple[Any, ...]:
        font = (unit.style.get("weightedFontFamily") or {}).get("fontFamily")
        url = (unit.style.get("link") or {}).get("url")
        on = [bool(unit.style.get(name)) for name in ("italic", "bold", "strikethrough")]
        return unit.kind, url, font in MONOSPACE, *on

    found = ""
    for (kind, url, *on), group in itertools.groupby(units, key=marks):
        part = _string(list(group)) if kind == "text" else f"[{kind}]"
        for on, mark in zip(on, ("`", "*", "**", "~~")):
            part = f"{mark}{part}{mark}" if on else part
        found += f"[{part}]({url})" if url else part
    return found
