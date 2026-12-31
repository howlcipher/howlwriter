"""Compares the figures of a document with the material that it was written from.

A figure can be wrong in two ways that fixed rules can see. The material does not contain it at all, or the
material has it, but says it about something else: "won 7 of 18" is no better for a 7 that stands in another
table. Everything without a figure is left to the reader, and the result says how much that is.
"""

from __future__ import annotations

from collections import Counter, defaultdict
from collections.abc import Iterator
from dataclasses import asdict, dataclass, field, replace
from functools import lru_cache
import math
from pathlib import Path
import re

from howlwriter.domain.document import Document
from howlwriter.domain.markdown import iter_code_blocks
from howlwriter.domain.sentences import split_sentences
from howlwriter.evaluation.factuality import _SPELLED, Figure, blank_numbering, figures_of, subject_of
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
_MONTH = rf"(?P<month>{'|'.join(f'{name[:3]}(?:{name[3:]})?' if name[3:] else name for name in _MONTHS)})\.?"
_DATES = [
    re.compile(r"(?<![\w-])(?P<year>\d{4})(?P<mark>[-/])(?P<number>0[1-9]|1[0-2])(?P=mark)"
               r"(?P<day>0[1-9]|[12]\d|3[01])(?![\w-])"),
    re.compile(rf"\b{_MONTH} (?P<day>[12]\d|3[01]|0?[1-9])(?:st|nd|rd|th)?\b(?:,? (?P<year>\d{{4}})\b)?"),
    re.compile(rf"\b(?P<day>[12]\d|3[01]|0?[1-9])(?:st|nd|rd|th)? {_MONTH}\b(?:,? (?P<year>\d{{4}})\b)?"),
]
_OUT_OF = re.compile(r"(?<![\w/.])(\d+)/(\d+)(?![\w/])")
_GLUED = re.compile(r"(?<![\w&])#(?=\d)|(?<=\w)=(?=v?\d)")  # "#118" and "VERSION=v0.4.0"
_PATH = re.compile(r"[^\W\d_].*[/<]|[/<].*[^\W\d_]")  # the name of a branch or a file is no figure
_PERCENT_RANGE = re.compile(r"%\s?[-\N{EN DASH}]\s?(?=\d)")
_RATE = re.compile(r"(?<=\d)/(?=(?:second|sec|minute|min|hour|day|week|month|year|request|user|[smhd])s?\b)")
_SIZE = re.compile(r"(?<![\w.])(\d[\d,.]*)([KMGT]i?B|[kM]bit|\N{MULTIPLICATION SIGN})(?!\w)")  # "50MB", "2x"
_HALVES = {"one": 1, **_SPELLED}
_AND_A_HALF = re.compile(rf"\b(\d+|{'|'.join(_HALVES)}) and a half\b", re.I)
_BLOCK = re.compile(r"\n[ \t]*\n|\n(?=\s*(?:[-*+|#]|\d+[.)]\s))")
_ROW = re.compile(r"\s*\|")
_RELATED = 2  # two common words, or one common figure
_MUCH_CLOSER = 4
# The same by weight, where a rare word tells more than a common one.
_FIGURE = 6  # another figure in common
_NEARBY = 0.5  # a word of the heading or of the columns
_MUCH_LESS_CLOSE = 0.4  # further away than this is another subject
_NOTHING = 0.1
_AS_CLOSE = 0.9  # so close to the best that one word is enough
_ROUND = {"100": "hundred", "1000": "thousand", "1000000": "million", "1000000000": "billion"}
_UNDERLINE = re.compile(r"\s[=~^-]{4,}$")
_FRAGMENT = 6  # words of a cell or a label
_IN_RANGE = r"[%\w]{0,3}\s?[-–—~]\s?[+-]?\d"


@dataclass(frozen=True)
class Statement:
    """One sentence, table row or list item."""

    text: str
    line: int
    words: frozenset[str]
    figures: tuple[Figure, ...]
    #: Words of the statements around it: its heading, the names of its columns, and its neighbours.
    around: frozenset[str] = frozenset()
    #: Names such as `max_connections` in it and in its heading.
    names: frozenset[str] = frozenset()
    #: The version or the date in the heading of its section, as in a change log.
    section: tuple[Figure, ...] = ()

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
        month = int(parts.get("number") or [name[:3] for name in _MONTHS].index(parts["month"][:3]) + 1)
        dates.append(Figure(f"{month}-{int(parts['day'])}", "date", found[0]))
        return f" {parts['year'] or ''} "

    for form in _DATES:
        text = form.sub(date, text)
    text = _GLUED.sub(" ", _OUT_OF.sub(r"\1 of \2", text))
    # A dash or a mark of code beside a number is no part of it. "25%-40%" is two figures.
    text = _PERCENT_RANGE.sub("% to ", text.replace("\N{EM DASH}", " \N{EM DASH} ").replace("`", " "))
    text = _SIZE.sub(r"\1 \2", _RATE.sub(" per ", text))
    text = _AND_A_HALF.sub(lambda found: f"{_HALVES.get(found[1].lower(), found[1])}.5", text)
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


@lru_cache(maxsize=100_000)
def _digits(figure: Figure) -> str:
    number = re.search(r"\d[\d,.]*", figure.text)
    return number[0].replace(",", "").rstrip(".") if number else figure.value


def _same(one: Figure, other: Figure) -> bool:
    """Whether two figures are equal. A table may leave the unit to its heading."""
    if one.key == other.key:
        return True
    return "" in (one.unit, other.unit) and _digits(one) == _digits(other)


def _names_it(figure: Figure, other: Figure) -> bool:
    """Whether they are equal, or one is the series of the other: "3.0" of 3.0.35."""
    digits = _digits(figure)
    return _same(figure, other) or (
        "." in digits and not figure.unit and other.unit == "name" and other.value.startswith(f"{digits}."))


def has_figure(place: Statement, figure: Figure) -> bool:
    glued = rf"(?<![\d.]){re.escape(figure.value)}(?!\w|\.\d)"
    if figure.unit == "name" and re.search(glued, place.text, re.I):
        return True  # also in "openssl-3.5.9" and in a link
    return any(_names_it(figure, other) for other in place.figures) or _is_written_otherwise(place, figure)


def _is_written_otherwise(place: Statement, figure: Figure) -> bool:
    """"+4% ~ +13%" has a 4 and a 13%, and "one thousand" is 1,000."""
    digits = _digits(figure)
    if digits in _ROUND and re.search(rf"\b(?:a|one) {_ROUND[digits]}\b", place.text, re.I):
        return True
    if digits not in place.text:
        return False
    digits = re.escape(digits)
    return bool(re.search(rf"(?<![\d.]){digits}{_IN_RANGE}|\d[%\w]{{0,3}}\s?[-–—~]\s?[+-]?{digits}(?![\d]|\.\d)",
                          place.text))


def _is_fragment(place: Statement) -> bool:
    return len(place.text.split()) <= _FRAGMENT and not place.text.rstrip().endswith((".", "!", "?"))


def _in_context(places: list[Statement]) -> list[Statement]:
    """A table or a list names its subject once, in its first row or its heading, not beside each figure."""
    result, heading, columns, names, section = [], frozenset(), frozenset(), frozenset(), ()
    for at, place in enumerate(places):
        if place.text.startswith("#") or _is_fragment(place) and not place.is_row and not place.figures:
            heading, names = place.words, _names(place.text)
        if _opens_section(place):
            section = tuple(figure for figure in place.figures if figure.unit in ("name", "date", "year", ""))
        if place.is_row and not (at and places[at - 1].is_row):
            columns = place.words
        if _is_fragment(place) and not place.is_row:
            # A table that lost its lines: the name stands alone, and its value follows.
            before = [other.words for other in places[max(0, at - 2):at] if not other.is_row]
            place = replace(place, words=place.words.union(*before))
        neighbours = places[max(0, at - 1):at + 2]
        beside = [columns] if place.is_row else [other.words for other in neighbours if not other.is_row]
        result.append(replace(place, around=heading.union(*beside) - place.words,
                              names=names | _names(place.text), section=section))
    return result


def _opens_section(place: Statement) -> bool:
    """"## 2.1", "26.0 (2026-01-30) =====" and "2026/12/23 : 3.0.35"."""
    if not place.figures or place.is_row or place.text.startswith(("- ", "* ", "+ ")):
        return False
    return place.text.startswith("#") or bool(_UNDERLINE.search(place.text)) or (
        _is_fragment(place) and any(figure.unit in ("name", "date") for figure in place.figures))


def _names(text: str) -> frozenset[str]:
    return frozenset(re.findall(r"\w+_\w+", text)) if "_" in text else frozenset()


def _is_own_count(figure: Figure, said: Statement) -> bool:
    """Whether a number in words may count parts of the document itself: "three lessons", but not "three of 18"."""
    return figure.spelled and not re.search(rf"\b{re.escape(figure.text)} (?:of|out of|to)\b", said.text, re.I)


def _name_with(figure: Figure, place: Statement) -> str | None:
    """The name that a number belongs to: "gate 4" for the 4 of "Gate 4 was missed", and "node.js 22"."""
    found = re.search(rf"\b([A-Z][\w.]+ {re.escape(figure.text)})(?![\w,.]*\d)", place.text)
    return found[1].lower() if found else None


class _Material:
    """The statements of the material, by their words and by their figures."""

    def __init__(self, sources: list[tuple[str, Statement]]) -> None:
        self.sources = sources
        self.places = [place for _, place in sources]
        self._with_word, self._around = defaultdict(list), defaultdict(list)
        for at, place in enumerate(self.places):
            for word in place.words:
                self._with_word[word].append(at)
            for word in place.around:
                self._around[word].append(at)
        self._holding: dict[tuple, frozenset[int]] = {}

    def holding(self, figure: Figure) -> frozenset[int]:
        """The statements with this figure, in them or in the heading of their section."""
        key = (figure.key, figure.text)
        if key not in self._holding:
            self._holding[key] = frozenset(
                at for at, place in enumerate(self.places)
                if has_figure(place, figure) or any(_names_it(figure, other) for other in place.section))
        return self._holding[key]

    def weight(self, word: str) -> float:
        """A rare word tells more about the subject than one that stands in every second statement."""
        return math.log(1 + len(self.places) / len(self._with_word[word])) if word in self._with_word else 0.0

    def compare(self, said: Statement, without: Figure) -> tuple[Counter, Counter]:
        """What each statement has in common with `said` besides one figure: a plain count, and by weight."""
        count, weight = Counter(), Counter()
        for word in said.words:
            rare = self.weight(word)
            for at in self._with_word.get(word, ()):
                count[at] += 1
                weight[at] += rare
            for at in self._around.get(word, ()):
                weight[at] += _NEARBY * rare
        for other in {figure.key: figure for figure in said.figures}.values():
            if not _same(other, without):
                for at in self.holding(other):
                    count[at] += 2
                    weight[at] += _FIGURE
        return count, weight


def _continues(following: list[Statement], said: Statement) -> bool:
    """Whether the next sentence may speak about the same. A row of a table speaks about its own subject."""
    return any(not one.is_row and (one.words | one.around) & said.words for one in following)


def _problem(figure: Figure, said: Statement, material: _Material) -> str | None:
    if _is_own_count(figure, said):
        return None
    holding = material.holding(figure)
    if not holding:
        return NOT_IN_MATERIAL
    if figure.unit == "date":
        return None  # a date is unmistakable
    places = material.places
    if (name := _name_with(figure, said)) and any(name == _name_with(figure, places[at]) for at in holding):
        return None
    names = _names(said.text)
    if names and any(places[at].names & names for at in holding):
        return None  # the material says it under the name that this statement uses
    count, weight = material.compare(said, figure)
    best = max(weight.values(), default=0)
    if any(value == best and _continues(places[at + 1:at + 2], said) and at + 1 in holding
           for at, value in weight.items()):
        return None  # "It limits the threads. The cap is 64." The second sentence says it about the first.
    fit = max(count[at] + bool(places[at].around & said.words) for at in holding)
    held = max(weight[at] for at in holding)
    if figure.unit == "name":  # a version is wrong only where the material has nothing of the rest
        return SAID_OF_SOMETHING_ELSE if held < _NOTHING * best else None
    if fit < _RELATED and not (held and held >= _AS_CLOSE * best):
        return SAID_OF_SOMETHING_ELSE
    # Another statement has much more of this one, and another figure in this place.
    if max(count.values(), default=0) - fit >= _MUCH_CLOSER or held < _MUCH_LESS_CLOSE * best:
        return SAID_OF_SOMETHING_ELSE
    return None


def check_material(document: str, material: dict[str, str]) -> MaterialCheck:
    """`material` maps a name, such as the path of a file, to its text."""
    known = _Material([(name, place) for name, text in material.items()
                       for place in _in_context(list(read_statements(text)))])
    result = MaterialCheck()
    for said in read_statements(_without_code(document)):
        if not said.figures:
            result.sentences_without_figures += bool(said.words) and not said.text.startswith("#")
            continue
        result.figures += len(said.figures)
        wrong = {}
        for figure in said.figures:
            if problem := _problem(figure, said, known):
                wrong.setdefault((figure.key, problem), figure)
        if not wrong and said.is_row and (figure := _moved(said, known.places)):
            wrong[figure.key, OTHER_ORDER] = figure
        for (_, problem), figure in wrong.items():
            count, _ = known.compare(said, figure)
            at = min(count, key=lambda one: (-count[one], one), default=None)
            nearest = ("", "")
            if at is not None and count[at] >= _RELATED:
                name, near = known.sources[at]
                nearest = (near.text, name)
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
