"""What the citation styles share: warnings, names, titles, dates, journals and DOIs."""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass, field
from datetime import date

from howlwriter.domain.serialization import DataClassSerializationMixin
from howlwriter.domain.source import Source, SourceType

CITATION_METADATA_MISSING = "CITATION_METADATA_MISSING"
CITATION_TITLE_CASE = "CITATION_TITLE_CASE"
CITATION_METADATA_UNUSED = "CITATION_METADATA_UNUSED"


@dataclass
class CitationWarning(DataClassSerializationMixin):
    code: str
    field: str
    message: str


@dataclass
class CitationResult(DataClassSerializationMixin):
    text: str
    warnings: list[CitationWarning] = field(default_factory=list)


# Names

_ORG_SUFFIXES = (
    "organization",
    "association",
    "institute",
    "university",
    "inc.",
    "inc",
    "company",
    "agency",
    "foundation",
    "committee",
    "department",
    "administration",
    "corporation",
)

# Words that essentially never occur inside a person's name written in
# natural order ("Jane A. Smith") but are common in group-author names
# ("Financial Stability Oversight Council", "Office of the Director of
# National Intelligence").
_ORG_WORDS = frozenset({
    "of", "for", "the", "and", "&",
    "u.s.", "us", "united", "national", "international", "federal", "state",
    "office", "council", "board", "bureau", "commission", "committee",
    "department", "ministry", "service", "services", "fund", "bank", "center",
    "centre", "group", "union", "house", "endowment", "authority", "society",
    "association", "institute", "institution", "agency", "administration",
    "corporation", "company", "inc", "inc.", "llc", "ltd", "university",
    "college", "foundation", "team", "project", "studies", "laboratory", "lab",
    "partners", "press", "journal", "law", "register", "network", "alliance",
    "system", "systems", "forum", "consortium", "coalition", "program",
    "programme", "initiative", "trust", "exchange", "assembly", "congress",
    "senate", "parliament", "government", "secretariat", "organisation",
    "organization", "translate", "research", "news",
})

_SUFFIXES = frozenset({"jr", "sr", "ii", "iii", "iv"})
PARTICLES = frozenset({
    "van", "von", "der", "den", "de", "del", "della", "da", "di", "dos", "das",
    "la", "le", "du", "ten", "ter", "bin", "al",
})
# Chinese, Japanese and Korean names are not reordered or cut to initials.
_EAST_ASIAN = re.compile(r"[\u3040-\u30ff\u3400-\u9fff\uac00-\ud7af]")


def _words(text: str) -> list[str]:
    return [t.strip("()[]{}:;,\"'") for t in text.lower().split()]


def _is_organizational(author: str) -> bool:
    lowered = author.lower().strip()
    if any(lowered.endswith(suffix) for suffix in _ORG_SUFFIXES):
        return True
    if "," in lowered:
        # "Surname, Given" is a person. A group name with a comma shows itself by a
        # several-word head with an organisation word, or by "and"/"of" after it.
        head, tail = lowered.split(",", 1)
        long_head = len(head.split()) > 1 and any(w in _ORG_WORDS for w in _words(head))
        return long_head or any(w in ("and", "of", "&") for w in _words(tail))
    return any(t in _ORG_WORDS for t in _words(lowered))


def _is_suffix(word: str) -> bool:
    return word.strip().rstrip(".").lower() in _SUFFIXES


def split_suffix(author: str) -> tuple[str, str]:
    """Separates "Jr.", "III" and the like from a person's name."""
    parts = [p.strip() for p in author.split(",") if p.strip()]
    suffix = ""
    if len(parts) > 1 and _is_suffix(parts[-1]):
        suffix = parts.pop()
    elif parts:
        words = parts[0].split()
        if len(words) > 1 and _is_suffix(words[-1]):
            suffix = words.pop()
            parts[0] = " ".join(words)
    return ", ".join(parts), suffix


def authors_of(source: Source) -> list[str]:
    """The recorded authors. A lone "Unknown" is a placeholder, not a person."""
    authors = [" ".join(a.split()).rstrip(",;") for a in source.authors]
    authors = [a for a in authors if a]
    return [] if [a.casefold() for a in authors] == ["unknown"] else authors


@dataclass(frozen=True)
class Name:
    family: str
    given: str = ""
    suffix: str = ""
    organization: bool = False


def parse_name(author: str) -> Name:
    if _is_organizational(author):
        return Name(author, organization=True)
    base, suffix = split_suffix(author)
    if "," in base:
        family, given = base.split(",", 1)
        return Name(family.strip(), given.strip(), suffix)
    words = base.split()
    if len(words) < 2 or _EAST_ASIAN.search(base):
        return Name(base, suffix=suffix)
    start = next((i for i, w in enumerate(words) if w in PARTICLES), len(words) - 1)
    return Name(" ".join(words[start:]), " ".join(words[:start]), suffix)


def initials(given: str, separator: str = " ") -> str:
    """"Jean-Paul K." gives "J.-P. K."; a particle ("Johann von") stays a word."""
    text = ""
    for part in re.findall(r"-?[^\s.\-]+", given):
        if part in PARTICLES:
            text += f" {part}" if text else part
            continue
        letter = next((c for c in part if c.isalpha()), "")
        if letter:
            joint = "-" if part.startswith("-") else separator
            text += f"{joint if text else ''}{letter}."
    return text


def inverted(name: Name) -> str:
    """"Family, Given, Jr."."""
    return ", ".join(p for p in (name.family, name.given, name.suffix) if p)


def natural(name: Name) -> str:
    """"Given Family Jr."."""
    return " ".join(p for p in (name.given, name.family, name.suffix) if p)


def join_names(names: list[str], last: str = "and", *, serial: bool = True) -> str:
    if len(names) < 3:
        return f" {last} ".join(names)
    comma = "," if serial else ""
    return f"{', '.join(names[:-1])}{comma} {last} {names[-1]}"


# Titles

# Word separators that signal a new sentence or subtitle.
_TITLE_PUNCTUATION = frozenset({".", ":", ";", "?", "!", "—"})

# Dotted initialisms ("U.S.", "D.C.", "Ph.D.") are one token: splitting them on
# the periods used to turn "U.S. Financial" into "u.S. Financial" because each
# period looked like a sentence boundary.
_TITLE_TOKEN = re.compile(r"(?:[^\W\d_]\.){2,}|[\w'’-]+|[^\w'’-]+")
_WORD_RUN = re.compile(r"(?:[^\W\d_]\.){2,}|[\w'’-]+")

#: Words that stay capitalized inside a sentence-case title.
_ALWAYS_CAPITALIZED = frozenset({
    "january", "february", "march", "april", "may", "june", "july", "august",
    "september", "october", "november", "december", "jan", "feb", "mar", "apr",
    "jun", "jul", "aug", "sep", "sept", "oct", "nov", "dec",
})

_ARTICLES = frozenset({"a", "an", "the"})
_CONJUNCTIONS = frozenset({"and", "but", "or", "nor", "for"})

#: MLA 9 writes every preposition and coordinating conjunction small.
MLA_SMALL_WORDS = _ARTICLES | _CONJUNCTIONS | frozenset("""
    so yet about above across after against along amid among around as at before behind
    below beneath beside besides between beyond by concerning despite down during except
    from in inside into like near of off on onto opposite out outside over past per
    regarding round since than through throughout till to toward towards under underneath
    unlike until up upon versus vs via with within without
""".split())

#: Chicago 18 writes small only the prepositions of up to four letters.
CHICAGO_SMALL_WORDS = _ARTICLES | _CONJUNCTIONS | frozenset("""
    as at by down from in into like near of off on onto out over past per than till to
    up upon via vs with
""".split())


#: A period after one of these belongs to the word and ends no sentence.
_ABBREVIATIONS = frozenset({
    "al", "bros", "co", "corp", "dr", "etc", "inc", "jr", "ltd", "mr", "mrs", "ms", "sr", "st", "v", "vs",
})

#: Written small after the apostrophe that stands for their missing letters.
ELISIONS = ("n", "em", "til", "tis", "twas", "cause")


def _is_latin(word: str) -> bool:
    """Capitals are only changed in the Latin alphabet: titles are treated as English."""
    letter = next((c for c in word if c.isalpha()), "")
    return unicodedata.name(letter, "").startswith("LATIN")


def _ends_abbreviation(text: str) -> bool:
    words = re.findall(r"\w+", text)
    return text.endswith(".") and bool(words) and words[-1].lower() in _ABBREVIATIONS


def _token_is_likely_acronym(token: str) -> bool:
    """Preserves all-uppercase initialisms/acronyms (e.g., HTTP, NASA, U.S.)."""
    return token.isupper() and len(token) > 1


def _has_internal_upper(word: str) -> bool:
    """Mixed-case words ("iPhone", "McDonald") are probable proper nouns; the
    check runs per hyphen part so Title-Cased compounds ("Pre-Mortem") are not
    mistaken for them."""
    return any(any(c.isupper() for c in piece[1:]) for piece in word.split("-"))


def _looks_title_cased(title: str) -> bool:
    """True when most words are capitalized, i.e. the title needs converting.

    A title whose words are mostly lowercase is already sentence case, and the
    capitals it does carry ("China", "Microsoft", "Yellen") are the author's
    proper nouns. Converting such a title would only strip those, so it is
    left alone; no mechanical rule can tell "Financial" from "China" in a
    Title-Cased string, which is why the decision is made per title.
    """
    # Skip the first word and words after sentence punctuation: those are
    # capitalized in sentence case too and carry no signal. Acronyms and
    # mixed-case words are preserved either way, so they carry none either.
    signal: list[str] = []
    capitalize_expected = True
    for part in _TITLE_TOKEN.findall(title):
        if not _WORD_RUN.fullmatch(part):
            if any(p in part for p in _TITLE_PUNCTUATION):
                capitalize_expected = True
            continue
        if capitalize_expected:
            capitalize_expected = False
            continue
        if not part[0].isalpha() or not _is_latin(part):
            continue
        if _token_is_likely_acronym(part) or _has_internal_upper(part):
            continue
        signal.append(part)
    if not signal:
        return False
    capitalized = sum(1 for w in signal if w[0].isupper())
    return capitalized / len(signal) >= 0.5


def _sentence_case(title: str) -> tuple[str, bool]:
    """Converts a work title to sentence case.

    Returns the transformed title and a flag indicating whether any change was
    made. All-uppercase acronyms/initialisms (including dotted ones such as
    "U.S.") are preserved; words that already contain internal capitals (e.g.
    "iPhone") are left as-is to avoid mangling proper nouns. Other words are
    lowercased except the first word and the first word after a
    colon/semicolon/question/exclamation/dash. A title that is already in
    sentence case is returned unchanged so its proper nouns survive.
    """
    title = unicodedata.normalize("NFC", title)
    if not title or not _looks_title_cased(title):
        return title, False

    # Preserve hyphenated words, apostrophes and dotted initialisms as single tokens.
    parts = _TITLE_TOKEN.findall(title)
    changed = False
    capitalize_next = True
    result: list[str] = []

    for part in parts:
        # Non-word runs are punctuation/whitespace.
        if not _WORD_RUN.fullmatch(part):
            result.append(part)
            if any(p in part for p in _TITLE_PUNCTUATION):
                # Next alphabetic token after punctuation gets capitalized if
                # it is not already an acronym/proper noun.
                capitalize_next = True
            continue

        # Acronyms and mixed-case tokens are probable proper nouns.
        other_script = part[0].isalpha() and not _is_latin(part)
        if other_script or _token_is_likely_acronym(part) or _has_internal_upper(part):
            result.append(part)
            capitalize_next = False
            continue

        if capitalize_next or part.lower() in _ALWAYS_CAPITALIZED:
            new_part = part[0].upper() + part[1:].lower()
            capitalize_next = False
        else:
            new_part = part.lower()

        if new_part != part:
            changed = True
        result.append(new_part)

    return "".join(result), changed


def _headline_word(word: str, small: frozenset[str], forced: bool) -> str:
    """Cases one word or hyphenated part; names, acronyms and numbers stay."""
    letters = re.sub(r"^\W+|\W+$", "", word)
    if not letters or not letters[0].isalpha() or any(c.isupper() for c in letters[1:]):
        return word
    elided = word[:1] in "'’" and letters in ELISIONS
    if elided or not _is_latin(letters) or (len(letters) == 1 and letters.islower() and letters != "a"):
        return word
    start = word.index(letters)
    first = letters[0].lower() if letters.lower() in small and not forced else letters[0].upper()
    return word[:start] + first + word[start + 1:]


def headline_case(title: str, small: frozenset[str]) -> str:
    chunks = re.split(r"(\s+)", unicodedata.normalize("NFC", title))
    words = [i for i, chunk in enumerate(chunks) if re.search(r"\w", chunk)]
    for position, index in enumerate(words):
        chunk = chunks[index]
        if re.search(r"\w\.\w", chunk):  # "example.org", "e.g."
            continue
        before = "".join(chunks[max(0, index - 10):index]).rstrip(" \t\"'“”‘’")  # the last words suffice
        stops = before.endswith(".") and not _ends_abbreviation(before)
        opens = position == 0 or stops or before.endswith((":", "?", "!", "—"))
        closes = position == len(words) - 1 or chunk.endswith(":")
        pieces = re.split(r"([-–—/]+)", chunk)
        for i in range(0, len(pieces), 2):
            forced = (opens and i == 0) or (closes and i == len(pieces) - 1)
            pieces[i] = _headline_word(pieces[i], small, forced)
        chunks[index] = "".join(pieces)
    return "".join(chunks)


def clean_title(title: str) -> str:
    """One line, without a final period that the style will add itself."""
    title = " ".join(title.split()).rstrip(",;:")
    initialism = re.search(r"(?:\w\.){2}$", title) or _ends_abbreviation(title)
    if title.endswith(".") and not title.endswith("..") and not initialism:
        title = title[:-1]
    return title


def skip_article(title: str) -> str:
    return re.sub(r"^\W*(?:a|an|the)\s+(?=\S)", "", title, flags=re.IGNORECASE)


#: Letters that Unicode does not take apart into a plain letter and a mark.
_PLAIN = str.maketrans({
    "æ": "ae", "đ": "d", "ð": "d", "ħ": "h", "ı": "i", "ł": "l", "ø": "o", "œ": "oe", "þ": "th", "ŧ": "t",
})


def plain_letters(text: str) -> str:
    """Small letters without their marks: "Ørsted" gives "orsted"."""
    decomposed = unicodedata.normalize("NFKD", text.casefold()).translate(_PLAIN)
    return "".join(c for c in decomposed if not unicodedata.combining(c))


def sort_text(text: str) -> str:
    return "".join(c for c in plain_letters(text) if c.isalnum() or c.isspace()).strip()


# Punctuation

_ENDS_SENTENCE = re.compile(r"[.?!][*\"'”’]*$")


def terminate(text: str, mark: str = ".") -> str:
    """Adds the mark unless the text already ends a sentence."""
    return text if not text or _ENDS_SENTENCE.search(text) else text + mark


def sentences(*parts: str) -> str:
    return " ".join(terminate(p) for p in parts if p)


def escape_markdown(text: str) -> str:
    return re.sub(r"([*_])", r"\\\1", text)


# Publication facts

def clean_doi(doi: str | None) -> str:
    return re.sub(
        r"^(?:\s*(?:https?://(?:dx\.)?doi\.org/|doi:))+\s*", "", (doi or "").strip(), flags=re.IGNORECASE
    )


def doi_link(source: Source) -> str:
    doi = clean_doi(source.doi)
    return f"https://doi.org/{doi}" if doi else ""


_PERIODICAL = re.compile(
    r"\b(?:journal|review|proceedings|transactions|quarterly|annals|bulletin|magazine|letters)\b",
    re.IGNORECASE,
)


def journal_of(source: Source) -> str:
    """The recorded journal, or a publisher whose own name says it is a periodical."""
    if source.container_title:
        return " ".join(source.container_title.split())
    publisher = " ".join((source.publisher or "").split())
    return publisher if _PERIODICAL.search(publisher) else ""


def number(value: str | None) -> str:
    """A volume, issue or page range without the label a person may have typed."""
    text = re.sub(r"^(?:vol|no|pp?)\.\s*", "", str(value or "").strip(), flags=re.IGNORECASE)
    return re.sub(r"\s*[-–—]+\s*", "-", text).rstrip(".,;")


def en_dashed(pages: str) -> str:
    return re.sub(r"(?<=\d)-(?=[A-Za-z]?\d)", "\u2013", pages)


def short_range(pages: str) -> str:
    """MLA's second number: 300-14, but 103-04 and 1198-204."""

    def shorten(match: re.Match) -> str:
        first, last = match.group(1), match.group(2)
        if len(first) != len(last) or int(last) <= int(first):
            return match.group(0)
        differs = next(i for i, (a, b) in enumerate(zip(first, last)) if a != b)
        return f"{first}-{last[min(differs, len(last) - 2):]}"

    return re.sub(r"(?<![\w-])(\d{3,})-(\d{3,})(?![\w-])", shorten, pages)


def page_label(pages: str) -> str:
    return "pp." if re.search(r"[-,]", pages) else "p."


MONTHS = (
    "January", "February", "March", "April", "May", "June", "July", "August",
    "September", "October", "November", "December",
)


def month_of(day: date | None) -> int | None:
    """January 1 is how a date known only by its year is stored."""
    if day is None or (day.month, day.day) == (1, 1):
        return None
    return day.month


def day_of(day: date | None) -> int | None:
    """The first of a month may stand for an unknown day."""
    return None if day is None or day.day == 1 else day.day


def year_suffix(index: int) -> str:
    prefix, letter = divmod(index, 26)
    return (year_suffix(prefix - 1) if prefix else "") + chr(ord("a") + letter)


# The styles

_STANDALONE = frozenset({SourceType.BOOK, SourceType.DATASET, SourceType.REPORT})


#: The optional facts about where a work appeared, as a warning names them.
_PLACE_FIELDS = {"container_title": "container title", "volume": "volume", "issue": "issue", "pages": "pages"}


class Work:
    """One source as one style is about to print it.

    Reading `container`, `journal`, `volume`, `issue` or `pages` counts as printing it, so
    read them only to print them.
    """

    def __init__(self, source: Source, position: int, markdown: bool) -> None:
        self.source = source
        self.position = position
        self.markdown = markdown
        self.recorded = {
            "container_title": " ".join((source.container_title or "").split()),
            "volume": number(source.volume),
            "issue": number(source.issue),
            "pages": number(source.pages),
        }
        self.used: set[str] = set()
        self.kind = source.source_type
        numbered = any(self.recorded[name] for name in ("volume", "issue", "pages"))
        if self.kind is SourceType.OTHER and self.recorded["container_title"] and numbered:
            self.kind = SourceType.JOURNAL_ARTICLE
        self.standalone = self.kind in _STANDALONE
        self.names = [parse_name(a) for a in authors_of(source)]
        self.title = clean_title(source.title)
        self.publisher = " ".join((source.publisher or "").split())
        self.url = (source.url or "").strip()
        self.doi = clean_doi(source.doi)
        self.date = source.publication_date
        #: The letter that tells apart works whose labels and years are the same.
        self.letter = ""
        #: Set for the whole list: surnames as the text names them, and the title in short.
        self.surnames = [n.family for n in self.names]
        self.short_title = self.title
        self.shown = len(self.names)
        #: MLA only: the fact that tells this work from another one with the same label.
        self.detail = ""
        self.warnings: list[CitationWarning] = []

    def _read(self, name: str) -> str:
        self.used.add(name)
        return self.recorded[name]

    @property
    def container(self) -> str:
        return self._read("container_title")

    @property
    def volume(self) -> str:
        return self._read("volume")

    @property
    def issue(self) -> str:
        return self._read("issue")

    @property
    def pages(self) -> str:
        return self._read("pages")

    @property
    def journal(self) -> str:
        if self.kind is not SourceType.JOURNAL_ARTICLE:
            return ""
        self.used.add("container_title")
        return journal_of(self.source)

    @property
    def publisher_is_author(self) -> bool:
        return (
            len(self.names) == 1
            and self.names[0].organization
            and self.publisher.casefold() == self.names[0].family.casefold()
        )

    def text(self, value: str) -> str:
        return escape_markdown(value) if self.markdown else value

    def italic(self, value: str) -> str:
        if not value:
            return ""
        return f"*{self.text(value)}*" if self.markdown else value

    def warn(self, field_name: str, message: str) -> None:
        self.warnings.append(CitationWarning(CITATION_METADATA_MISSING, field_name, message))

    def note_authors(self) -> None:
        if not self.names:
            self.warn("authors", "No author is recorded; the title stands in its place.")

    def note_date(self) -> None:
        if self.date is None:
            self.warn("publication_date", "No publication date is recorded.")

    def note_access_date(self) -> None:
        if self.source.access_date is None:
            self.warn("access_date", "No access date is recorded for this link.")

    def note_article_gaps(self) -> None:
        if self.kind is not SourceType.JOURNAL_ARTICLE:
            return
        if not journal_of(self.source):
            self.warn("container_title", "No journal name is recorded.")
            return
        for name in ("volume", "issue", "pages"):
            if not self.recorded[name]:
                self.warn(name, f"No {name} recorded for this article.")

    def note_unused(self) -> None:
        """Names what is recorded and was not printed. Call it after the entry is built."""
        for name, plain in _PLACE_FIELDS.items():
            if self.recorded[name] and name not in self.used:
                self.warnings.append(CitationWarning(
                    CITATION_METADATA_UNUSED, name,
                    f"The recorded {plain} is not printed in this kind of entry.",
                ))

    def note_missing(self) -> None:
        """Names what a full reference entry needs and the source does not record."""
        self.note_authors()
        self.note_date()
        if not self.title:
            self.warn("title", "No title is recorded.")
        self.note_article_gaps()
        if self.kind is not SourceType.JOURNAL_ARTICLE:
            if not self.publisher and not self.recorded["container_title"]:
                self.warn("publisher", "No publisher or site name is recorded.")
        if not (self.url or self.doi) and self.kind not in (SourceType.BOOK, SourceType.INTERVIEW):
            self.warn("url", "No URL or DOI is recorded.")

    def cased(self, converted: str, style: str) -> str:
        if converted != self.title:
            self.warnings.append(CitationWarning(
                CITATION_TITLE_CASE, "title",
                f"Title was converted to {style}. Proper nouns may need manual review.",
            ))
        return converted

    def headline(self, small: frozenset[str], title: str | None = None) -> str:
        title = self.title if title is None else title
        converted = headline_case(title, small)
        if converted != title:
            self.cased(converted, "headline capitals")
        return converted

    def sentence(self) -> str:
        return self.cased(_sentence_case(self.title)[0], "sentence case")


def double_quoted(title: str, mark: str = ".") -> str:
    if not title:
        return ""
    inner = re.sub(r"[\"“”]", "'", title)
    if mark == ",":
        # The comma follows the period of an abbreviation too.
        inner += "" if inner.endswith(("?", "!")) else mark
    elif mark:
        inner = terminate(inner, mark)
    return f'"{inner}"'


class Style:
    """Renders a whole source list, because labels depend on the other entries.

    Lists are keyed by position: ids in hand-written files can repeat.
    """

    def reference_entries(self, sources: list[Source], *, markdown: bool = False) -> list[CitationResult]:
        results = []
        for work in self._works(sources, markdown):
            text = self.entry(work)
            work.note_unused()
            results.append(self._result(text, work))
        return results

    def in_text_citations(self, sources: list[Source], *, markdown: bool = False) -> list[CitationResult]:
        works = self._works(sources, markdown)
        return [self._result(self.in_text(w, works), w) for w in works]

    def narratives(self, sources: list[Source], *, markdown: bool = False) -> list[CitationResult]:
        works = self._works(sources, markdown)
        return [self._result(self.narrative_form(w, works), w) for w in works]

    def reference_page(self, sources: list[Source], *, markdown: bool = False) -> CitationResult:
        ordered = sorted(self._works(sources, markdown), key=self.sort_key)
        entries = self.page_entries(ordered)
        for work in ordered:
            work.note_unused()
        warnings = [warning for w in ordered for warning in w.warnings]
        return CitationResult(("\n\n" if markdown else "\n").join(entries), warnings)

    def reference_entry(self, source: Source, *, markdown: bool = False) -> CitationResult:
        return self.reference_entries([source], markdown=markdown)[0]

    def in_text_parenthetical(self, source: Source, *, markdown: bool = False) -> CitationResult:
        return self.in_text_citations([source], markdown=markdown)[0]

    def narrative(self, source: Source, *, markdown: bool = False) -> CitationResult:
        return self.narratives([source], markdown=markdown)[0]

    def _works(self, sources: list[Source], markdown: bool) -> list[Work]:
        works = [Work(source, i, markdown) for i, source in enumerate(sources)]
        self.assign_labels(works)
        return works

    @staticmethod
    def _result(text: str, work: Work) -> CitationResult:
        return CitationResult(text, work.warnings)

    def assign_labels(self, works: list[Work]) -> None:
        """Sets what a label needs to know about the other works of the list."""

    def page_entries(self, ordered: list[Work]) -> list[str]:
        return [self.entry(w) for w in ordered]

    def sort_key(self, work: Work) -> tuple:
        raise NotImplementedError

    def entry(self, work: Work) -> str:
        raise NotImplementedError

    def in_text(self, work: Work, works: list[Work]) -> str:
        raise NotImplementedError

    def narrative_form(self, work: Work, works: list[Work]) -> str:
        raise NotImplementedError


def author_key(names: list[Name]) -> tuple:
    """For the order only: it drops accents and suffixes."""
    return tuple(
        (sort_text(skip_article(n.family) if n.organization else n.family), sort_text(n.given))
        for n in names
    )


def same_author_key(names: list[Name]) -> tuple:
    """Equal only for authors recorded under exactly the same names."""
    return tuple(
        (n.family.casefold(), n.given.casefold(), n.suffix.casefold()) for n in names
    )


def alphabetical_key(work: Work, names: list[Name]) -> tuple:
    """By author, or by title for a work without one; then by year and title."""
    title = sort_text(skip_article(work.title))
    year = work.date.year if work.date else 10000
    return author_key(names) or ((title, ""),), same_author_key(names), year, title, work.position


# Labels in the text

def _may_be_one_person(first: str, second: str) -> bool:
    """"G." may be "Grete", and "Ada" may be "Ada B."."""
    pairs = zip(*(re.findall(r"[^\s.\-]+", given.casefold()) for given in (first, second)))
    return all(
        a == b or (len(a) == 1 and b.startswith(a)) or (len(b) == 1 and a.startswith(b)) for a, b in pairs
    )


def set_label_names(works: list[Work], names_of, separator: str = " ") -> None:
    """Surnames for the text, with initials where two first authors share one, and short titles."""
    firsts = [names_of(w)[0] for w in works if names_of(w)]
    mains = [skip_article(w.title.split(":")[0].strip()).casefold() for w in works]
    for work, main in zip(works, mains):
        work.short_title = work.title if mains.count(main) > 1 else work.title.split(":")[0].strip()
        names = names_of(work)
        work.surnames = [n.family for n in names]
        if not names or names[0].organization:
            continue
        me = names[0]
        others = [
            o for o in firsts
            if not o.organization
            and o.family.casefold() == me.family.casefold()
            and not _may_be_one_person(me.given, o.given)
        ]
        if others:
            mine = initials(me.given).casefold()
            alike = any(initials(o.given).casefold() == mine for o in others)
            given = me.given if alike else initials(me.given, separator)
            work.surnames[0] = f"{given} {me.family}"


class AuthorDateStyle(Style):
    """Chicago and Harvard: (author year) labels that point to one work each."""

    undated = ""
    letter_joint = ""
    #: The most authors a label names before "et al.".
    limit = 0
    initial_separator = " "

    def sort_key(self, work: Work) -> tuple:
        return alphabetical_key(work, work.names)

    def join(self, names: list[str], shown: int, et_al: str = "et al.") -> str:
        raise NotImplementedError

    def title_key(self, work: Work) -> str:
        """What tells a work without an author apart in the text."""
        raise NotImplementedError

    def _key(self, work: Work) -> tuple:
        year = work.date.year if work.date else None
        if not work.names:
            return "", self.title_key(work).casefold(), year
        return self.join(work.surnames, work.shown), "", year

    def assign_labels(self, works: list[Work]) -> None:
        set_label_names(works, lambda w: w.names, self.initial_separator)
        for work in works:
            work.shown = len(work.names) if len(work.names) <= self.limit else 1
        self._name_more_authors(works)
        groups: dict[tuple, list[Work]] = {}
        for work in sorted(works, key=self.sort_key):
            groups.setdefault(self._key(work), []).append(work)
        for group in groups.values():
            if len(group) > 1:
                for index, work in enumerate(group):
                    work.letter = year_suffix(index)

    def _name_more_authors(self, works: list[Work]) -> None:
        """Spells out "et al." until different lists of authors of one year differ."""
        short = [self._key(w) for w in works]
        for work, key in zip(works, short):
            total = len(work.names)
            rivals = [o for o, k in zip(works, short) if k == key and o.surnames != work.surnames]
            if work.shown == total or not rivals:
                continue
            work.shown = next(
                (
                    n for n in range(2, total)
                    if all(self.join(work.surnames, n) != self.join(o.surnames, n) for o in rivals)
                ),
                total,
            )

    def year(self, work: Work) -> str:
        if work.date:
            return f"{work.date.year}{work.letter}"
        return self.undated + (self.letter_joint + work.letter if work.letter else "")
