"""Compares the figures of a document with the material that it was written from.

A figure can be wrong in two ways that fixed rules can see. The material does not contain it at all, or the
material has it, but says it about something else: "won 7 of 18" is no better for a 7 that stands in another
table. Everything without a figure is left to the reader, and the result says how much that is.
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Iterator
from dataclasses import asdict, dataclass, field, replace
from pathlib import Path
import re

from howlwriter.domain.document import Document
from howlwriter.domain.markdown import iter_code_blocks
from howlwriter.domain.sentences import split_sentences
from howlwriter.evaluation.factuality import Figure, blank_numbering, figures_of, subject_of
from howlwriter.voice.corpus.extract import PLAIN_SUFFIXES, extract

NOT_IN_MATERIAL = "not_in_material"
SAID_OF_SOMETHING_ELSE = "said_of_something_else"
OTHER_ORDER = "other_order"

MESSAGES = {
    NOT_IN_MATERIAL: "is not in the material",
    SAID_OF_SOMETHING_ELSE: "is in the material, but not in a statement about this",
    OTHER_ORDER: "stands in another order in the material",
}
LIMITATION = (
    "Only figures are compared. A sentence without one was not checked, and a figure that was found "
    "can still be used in a wrong sense."
)

_MONTHS = ("January February March April May June July August September October November December").split()
_MONTH = rf"(?P<month>{'|'.join(_MONTHS)})"
_DATES = [
    re.compile(r"(?<![\w-])(?P<year>\d{4})-(?P<number>0[1-9]|1[0-2])-(?P<day>0[1-9]|[12]\d|3[01])(?![\w-])"),
    re.compile(rf"\b{_MONTH} (?P<day>[12]\d|3[01]|0?[1-9])(?:st|nd|rd|th)?\b(?:,? (?P<year>\d{{4}})\b)?"),
    re.compile(rf"\b(?P<day>[12]\d|3[01]|0?[1-9])(?:st|nd|rd|th)? {_MONTH}\b(?:,? (?P<year>\d{{4}})\b)?"),
]
_OUT_OF = re.compile(r"(?<![\w/.])(\d+)/(\d+)(?![\w/])")
_GLUED = re.compile(r"(?<![\w&])#(?=\d)|(?<=\w)=(?=v?\d)")  # "#118" and "VERSION=v0.4.0"
_PATH = re.compile(r"[^\W\d_].*[/<]|[/<].*[^\W\d_]")  # the name of a branch or a file is no figure
_BLOCK = re.compile(r"\n[ \t]*\n|\n(?=\s*(?:[-*+|#]|\d+[.)]\s))")
_ROW = re.compile(r"\s*\|")
_RELATED = 2  # two common words, or one common figure
_MUCH_CLOSER = 4


@dataclass(frozen=True)
class Statement:
    """One sentence, table row or list item."""

    text: str
    line: int
    words: frozenset[str]
    figures: tuple[Figure, ...]
    #: Words of the statements around it: its heading, the names of its columns, and its neighbours.
    around: frozenset[str] = frozenset()

    @property
    def is_row(self) -> bool:
        return bool(_ROW.match(self.text))


@dataclass(frozen=True)
class Finding:
    figure: str
    problem: str
    line: int
    sentence: str
    nearest: str = ""  # what the material says that comes closest
    nearest_source: str = ""

    @property
    def message(self) -> str:
        return f"line {self.line}: {self.figure} {MESSAGES[self.problem]}: {self.sentence}"


@dataclass
class MaterialCheck:
    figures: int = 0
    findings: list[Finding] = field(default_factory=list)
    sentences_without_figures: int = 0

    def to_dict(self) -> dict:
        return {
            "figures": self.figures,
            "findings": [asdict(finding) for finding in self.findings],
            "sentences_without_figures": self.sentences_without_figures,
            "limitation": LIMITATION,
        }


def _read_figures(text: str) -> tuple[Figure, ...]:
    """The figures of a sentence. A date is one figure, however it is written, and "3/11" is "3 of 11"."""
    dates = []

    def date(found: re.Match) -> str:
        parts = found.groupdict()
        month = int(parts.get("number") or _MONTHS.index(parts["month"]) + 1)
        dates.append(Figure(f"{month}-{int(parts['day'])}", "date", found[0]))
        return f" {parts['year'] or ''} "

    for form in _DATES:
        text = form.sub(date, text)
    text = _GLUED.sub(" ", _OUT_OF.sub(r"\1 of \2", text))
    return (*(figure for figure in figures_of(text) if not _PATH.search(figure.text)), *dates)


def read_statements(text: str) -> Iterator[Statement]:
    start = 0
    gaps = [(gap.start(), gap.end()) for gap in _BLOCK.finditer(text)]
    for end, following in [*gaps, (len(text), len(text))]:
        block, at = text[start:end], start
        start = following
        # A row stays whole, also after "p = 0.01.". The number of a heading is no figure.
        for sentence in [block.strip()] if _ROW.match(block) else split_sentences(blank_numbering(block)):
            if not sentence.strip():
                continue
            found = text.find(sentence.strip()[:20], at)
            at = found if found >= 0 else at
            yield Statement(" ".join(sentence.split()), text.count("\n", 0, at) + 1,
                            subject_of(sentence), _read_figures(sentence))


def _without_code(text: str) -> str:
    """The body without code blocks and references. The lines keep their numbers."""
    body = Document.parse(text).body_text
    if text.find(body) != 0:
        body = text
    for start, end in reversed(list(iter_code_blocks(body))):
        body = body[:start] + "\n" * body.count("\n", start, end) + body[end:]
    return body


def _digits(figure: Figure) -> str:
    number = re.search(r"\d[\d,.]*", figure.text)
    return number[0].replace(",", "").rstrip(".") if number else figure.value


def _same(one: Figure, other: Figure) -> bool:
    """Whether two figures are equal. A table may leave the unit to its heading."""
    if one.key == other.key:
        return True
    return "" in (one.unit, other.unit) and _digits(one) == _digits(other)


def has_figure(place: Statement, figure: Figure) -> bool:
    return any(_same(figure, other) for other in place.figures)


def _shared(place: Statement, said: Statement, without: Figure) -> int:
    """How much two statements have in common besides one figure. A figure counts as much as two words."""
    figures = sum(has_figure(place, other) for other in {f.key: f for f in said.figures}.values()
                  if not _same(other, without))
    return 2 * figures + len(place.words & said.words)


def _in_context(places: list[Statement]) -> list[Statement]:
    """A table or a list names its subject once, in its first row or its heading, not beside each figure."""
    result, heading, columns = [], frozenset(), frozenset()
    for at, place in enumerate(places):
        if place.text.startswith("#"):
            heading = place.words
        if place.is_row and not (at and places[at - 1].is_row):
            columns = place.words
        neighbours = places[max(0, at - 1):at + 2]
        beside = [columns] if place.is_row else [other.words for other in neighbours if not other.is_row]
        result.append(replace(place, around=heading.union(*beside) - place.words))
    return result


def _is_own_count(figure: Figure, said: Statement) -> bool:
    """Whether a number in words may count parts of the document itself: "three lessons", but not "three of 18"."""
    return figure.spelled and not re.search(rf"\b{re.escape(figure.text)} (?:of|out of|to)\b", said.text, re.I)


def _name_with(figure: Figure, place: Statement) -> str | None:
    """The name that a number belongs to: "gate 4" for the 4 of "Gate 4 was missed"."""
    found = re.search(rf"\b([A-Z]\w{{2,}} {re.escape(figure.text)})(?![\w,.]*\d)", place.text)
    return found[1].lower() if found else None


def _problem(figure: Figure, said: Statement, places: list[Statement]) -> str | None:
    if _is_own_count(figure, said):
        return None
    holding = [place for place in places if has_figure(place, figure)]
    if not holding:
        return NOT_IN_MATERIAL
    if figure.unit in ("name", "date"):
        return None  # a version or a date is unmistakable
    if (name := _name_with(figure, said)) and any(name == _name_with(figure, place) for place in holding):
        return None
    fit = max(_shared(place, said, figure) + min(_RELATED, len(place.around & said.words))
              for place in holding)
    if fit < _RELATED:
        return SAID_OF_SOMETHING_ELSE
    # Another statement has all the rest of this one, and another figure in this place.
    best = max(_shared(place, said, figure) for place in places)
    return SAID_OF_SOMETHING_ELSE if best - fit >= _MUCH_CLOSER else None


def check_material(document: str, material: dict[str, str]) -> MaterialCheck:
    """`material` maps a name, such as the path of a file, to its text."""
    sources = [(name, place) for name, text in material.items()
               for place in _in_context(list(read_statements(text)))]
    places = [place for _, place in sources]
    result = MaterialCheck()
    for said in read_statements(_without_code(document)):
        if not said.figures:
            result.sentences_without_figures += bool(said.words) and not said.text.startswith("#")
            continue
        result.figures += len(said.figures)
        wrong = {}
        for figure in said.figures:
            if problem := _problem(figure, said, places):
                wrong.setdefault((figure.key, problem), figure)
        if not wrong and said.is_row and (figure := _moved(said, places)):
            wrong[figure.key, OTHER_ORDER] = figure
        for (_, problem), figure in wrong.items():
            name, near = max(sources, key=lambda at: _shared(at[1], said, figure), default=("", None))
            close = near is not None and _shared(near, said, figure) >= _RELATED
            nearest = (near.text, name) if close else ("", "")
            result.findings.append(Finding(figure.text, problem, said.line, said.text, *nearest))
    return result


def _moved(said: Statement, places: list[Statement]) -> Figure | None:
    """The first figure of a row that all rows with the same figures have elsewhere."""
    row = [_digits(figure) for figure in said.figures]
    orders = [
        order for place in places if place.is_row
        if Counter(order := [_digits(figure) for figure in place.figures]) == Counter(row)
    ]
    if len(row) < 2 or not orders or row in orders:
        return None
    return next(figure for figure, digit in zip(said.figures, orders[0]) if _digits(figure) != digit)


def read_material(paths: list[str]) -> dict[str, str]:
    """The text of each file. A file that cannot be read is an error: a check without it would mislead."""
    texts = {}
    for path in paths:
        target = Path(path).expanduser()
        if target.suffix.lower() in PLAIN_SUFFIXES:
            text = target.read_text(encoding="utf-8")
        else:
            result = extract(target)
            if not result.ok:
                raise ValueError(f"could not read {path}: {result.reason}")
            text = result.text
        if not text.strip():
            raise ValueError(f"{path} contains no text")
        texts[path] = text
    return texts
