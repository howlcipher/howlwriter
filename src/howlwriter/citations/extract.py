"""In-text APA citation extraction, shared by drafting checks, revalidation and the registry.

Lives apart from howlwriter.academic so that citation tooling can use it without
importing the academic pipeline.
"""

from __future__ import annotations

from collections.abc import Iterable, Iterator
from dataclasses import dataclass
from functools import lru_cache
import re
import unicodedata

from howlwriter.citations.common import PARTICLES

_YEAR = r"(?:\d{4}[a-z]*|n\.d\.(?:-[a-z]+)?)(?![\w-])"
# A page such as 1021 and the 9001 of "ISO 9001" are no years.
_LIKELY = r"(?=1[5-9]|20|n\.)"
# Several works of the same authors: "2019, 2020a".
_YEARS = rf"{_YEAR}(?:(?:\s*[,;]\s*|,?\s+(?:and|&)\s+){_LIKELY}{_YEAR}(?=\s*(?:[,;)]|and\b|&|$)))*"
_YEAR_TOKEN = re.compile(rf"\b{_YEAR}")
_WORD_TOKEN = re.compile(r"[^\W_]+")
_PARENTHETICAL_GROUP = re.compile(r"\(([^()\n]{3,300})\)")
_PARTICLE = rf"(?i:{'|'.join(sorted(PARTICLES))})"
# A surname, with the particles before it. Whether it starts with a capital is checked after.
_SURNAME = rf"(?:{_PARTICLE}\s+){{0,3}}[^\W\d_][\w'’-]+"
# Narrative form: Author (2024), Author et al. (2024a), Author (2024, p. 12).
_NARRATIVE_PATTERN = re.compile(
    rf"(?<![\w'’-])({_SURNAME}(?:\s+(?:and|&)\s+{_SURNAME}|\s+et\s+al\.)?)"
    rf"\s+\(({_YEARS})(?:,\s*[^()\n]{{0,40}})?\)"
)
_PARTICLE_LEAD = re.compile(rf"(?:{_PARTICLE}\s+){{1,3}}(?=[^\W\d_])")
_QUOTED = re.compile(r'["“][^"“”]*["”]')
# A quoted short title before its year, whatever the title starts with.
_QUOTED_TITLE = re.compile(rf'["“].+?(?:["”],|,["”])\s*(?={_YEAR})')
_SECONDARY = r"(?:as\s+)?(?:cited|quoted)\s+in"
_LEAD_IN = rf"(?i:(?:see(?:\s+also)?|cf\.|e\.g\.,?|{_SECONDARY})\s+)"
# "Quill, 2020, as cited in Gadd, 2021" names two works.
_BEFORE_SECONDARY = re.compile(rf"(?<!\bas),?\s+(?={_SECONDARY}\s)")
# One citation of a group. A semicolon in a quoted title or before a lone year does not end it.
_SEGMENT = re.compile(rf'(?:["“][^"“”]*["”]|[^;]|;(?=\s*{_YEAR}\s*(?:[,;]|$)))+')
_NO_MARKS = str.maketrans("", "", "\"“”'‘’,")
_CO_AUTHOR = re.compile(r"([\w'’.-]+)\s+(?:and|&)\s+$")
_SOURCE_ID_PATTERN = re.compile(r"\b(S\d{3})\b")
# Parentheticals that carry a year but are not citations.
_NON_CITATION_LEADS = (
    "see", "e.g", "i.e", "cf", "figure", "fig", "table", "section", "chapter",
    "appendix", "eq", "equation", "note", "compare", "as of", "since", "until",
)
# What stands before the year of a date: "(December 2021)", "(In 2021, it changed.)". A comma after
# the month makes it a name: "(May, 2020)".
_NO_NAME = re.compile(
    r"(?i:(?:(?:after|and|around|as|at|before|between|by|circa|during|early|from|in|late|mid|of|on|since|the|to|"
    r"until|spring|summer|autumn|fall|winter|q[1-4]|jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|june?|"
    r"july?|aug(?:ust)?|sept?(?:ember)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?|"
    r"(?:mon|tues|wednes|thurs|fri|satur|sun)day,?|\d{1,2}(?:st|nd|rd|th)?,?)(?:[.\s–-]+|$))+)"
)


@dataclass
class _InTextCitation:
    """One in-text citation, kept in the structured form needed to resolve it."""

    raw: str
    names: str
    year: str | None
    source_id: str | None = None
    #: Running text only: what stands before the names. The name of a group may begin there.
    before: str = ""


def name_words(text: str) -> list[str]:
    """A name for comparing: "O’Brien's" gives "obrien", "the U.S. Bureau" gives "us", "bureau"."""
    text = unicodedata.normalize("NFC", text).casefold()
    text = re.sub(r"['’]", "", re.sub(r"['’]s\b", "", text))
    text = re.sub(r"\b(\w)\.(?=\w\b|\s|$)", r"\1", text)
    return [w for w in _WORD_TOKEN.findall(text) if w not in ("a", "an", "and", "the")]


def _starts_name(text: str) -> bool:
    particles = _PARTICLE_LEAD.match(text)
    return text[particles.end() if particles else 0:][:1].isupper()


def _years(text: str) -> list[str]:
    match = re.match(_YEARS, text)
    return re.findall(_YEAR, match[0]) if match else []


def _read_segment(segment: str) -> tuple[str, list[str]]:
    """The names and the years of a parenthetical citation. Without years it is an aside.

    A citation carries a year and opens with a name or a quoted short title. The
    lead-word exclusions keep asides like "(see Figure 2, 2024)" from being
    reported as unresolvable citations.
    """
    lead_in = re.match(_LEAD_IN, segment)
    if lead_in:
        segment = segment[lead_in.end():]
    title = _QUOTED_TITLE.match(segment)
    if title:
        start = title.end()
    else:
        # The year is located by pattern rather than by position, so that a pinpoint
        # ("Rose, 2020, p. 15") is not read as the year. A year in a quoted phrase is not it either.
        found = [m.start() for m in _YEAR_TOKEN.finditer(segment)]
        quoted = [m.span() for m in _QUOTED.finditer(segment)]
        outside = [at for at in found if not any(a < at < b for a, b in quoted)]
        opening = segment.lstrip("“‘\"'")
        # "(see May 2024)" is an aside; "(see Rose, 2024)" cites.
        if not found or (lead_in and "," not in segment) or not _starts_name(opening):
            return "", []
        if opening.split(",")[0].split()[0].rstrip(".").lower() in _NON_CITATION_LEADS:
            return "", []
        likely = [at for at in outside if re.match(_LIKELY, segment[at:])]
        start = (likely or outside or found)[0]
        if _NO_NAME.fullmatch(segment[:start].lstrip("“‘\"'")):
            return "", []
    return segment[:start].strip().rstrip(",").strip(), _years(segment[start:])


def _parenthetical(text: str) -> Iterator[_InTextCitation]:
    for group in _PARENTHETICAL_GROUP.finditer(text):
        # One set of parentheses can hold several citations separated by
        # semicolons; each is its own citation and must resolve on its own.
        for part in _SEGMENT.findall(group.group(1)):
            for segment in _BEFORE_SECONDARY.split(part):
                segment = segment.strip()
                names, years = _read_segment(segment)
                for year in years:
                    raw = segment if len(years) == 1 else f"{names}, {year}"
                    yield _InTextCitation(raw=raw, names=names, year=year)


def _narrative(text: str) -> Iterator[_InTextCitation]:
    for match in _NARRATIVE_PATTERN.finditer(text):
        names = re.sub(r"['’]s$", "", match.group(1).strip())
        if not _starts_name(names):
            continue
        before = text[max(0, match.start() - 120):match.start()]
        for year in _years(match.group(2)):
            yield _InTextCitation(raw=f"{names} ({year})", names=names, year=year, before=before)


def _as_written(name: str) -> str:
    """A pattern for a name with any white space and quotation marks, and "&" for "and"."""
    marks = {**dict.fromkeys('"“”', "[\"“”'‘’]"), **dict.fromkeys("'‘’", "['‘’]")}
    words = [
        "(?:&|and)" if word in ("&", "and") else "".join(marks.get(c) or re.escape(c) for c in word)
        for word in name.split()
    ]
    if words[0] == "The":
        words[0] = "[Tt]he"
    pattern = r"\s+".join(words)
    if name[0] in '"“':
        # A title may get other capitals, and the comma may stand inside its quotation marks.
        return rf"(?i:{pattern.removesuffix(marks['”'])},?{marks['”']})"
    return pattern  # a surname without its capital may be an ordinary word


def _plain(text: str) -> str:
    """Equal for all the ways `_as_written` lets a name be written."""
    return " ".join(text.translate(_NO_MARKS).split()).replace("&", "and").casefold()


_plain_name = lru_cache(maxsize=4096)(_plain)


@lru_cache(maxsize=4096)
def _known_name(name: str) -> tuple[tuple[re.Pattern[str], str], ...]:
    """How a citation of this name reads in parentheses and in running text."""
    who = _as_written(name)
    return (
        (re.compile(rf"((?<=[(;])\s*{_LEAD_IN}?){who}(?:,\s*|\s+{_LIKELY})({_YEARS})"), "{}, {}"),
        (re.compile(rf"(?<![\w'’-]){who}(?:['’]s?)?\s+(\()\s*({_YEARS})"), "{} ({})"),
    )


def _take_known(text: str, name: str, extracted: list[_InTextCitation]) -> str:
    """Moves the citations of one name from the text to the list."""
    for pattern, form in _known_name(name):
        def take(match: re.Match[str], form: str = form) -> str:
            other = _CO_AUTHOR.search(match.string[max(0, match.start() - 60):match.start()])
            if other and other[1][:1].isupper() and _starts_name(name):
                return match[0]  # "Baker and Rose (2020)" is not a work by Rose alone
            extracted.extend(
                _InTextCitation(raw=form.format(name, year), names=name, year=year) for year in _years(match[2])
            )
            return f"{match[1]},"

        text = pattern.sub(take, text)
    return text


def extract_in_text_citations(text: str, known_names: Iterable[str] = ()) -> list[_InTextCitation]:
    """Every in-text citation in `text`, in the structured form used to resolve it.

    Parenthetical groups may hold several semicolon-separated citations; narrative
    forms ("Author (2024)") and bare source ids are included.

    Running text does not show where the name of a group begins: "The National Harbour
    Agency (2024)" reads as "Agency (2024)". Names and quoted short titles given as
    `known_names` are found whole.
    """
    extracted: list[_InTextCitation] = []
    if "(" in text:
        plain = _plain(text)
        present = [name for name in filter(None, set(known_names)) if _plain_name(name) in plain]
        for name in sorted(present, key=lambda n: (-len(n), n)):
            text = _take_known(text, name, extracted)
    extracted.extend(_parenthetical(text))
    extracted.extend(_narrative(text))
    for match in _SOURCE_ID_PATTERN.finditer(text):
        raw = match.group(1).strip()
        extracted.append(_InTextCitation(raw=raw, names="", year=None, source_id=raw))
    return extracted
