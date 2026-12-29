"""What fixed rules can say about the facts in a text.

The material of a task contains figures and sources. Rules can decide whether a text gives such a figure as
the material does or puts another one in its place, and whether it cites works that the task contains. All
else in a text may be right or wrong, and `new_figures` tells a person where to look.
"""

from __future__ import annotations

from collections.abc import Iterable, Iterator
from dataclasses import dataclass, field
from decimal import Decimal
import re

from howlwriter.academic.citations import AcademicCitationManager
from howlwriter.citations.extract import extract_in_text_citations, name_words
from howlwriter.domain.document import Document
from howlwriter.domain.markdown import iter_code_blocks
from howlwriter.domain.sentences import split_sentences
from howlwriter.evaluation.models import BenchmarkCase, CandidateOutput, MetricScore

_SCALES = {"thousand": 3, "k": 3, "million": 6, "m": 6, "billion": 9, "bn": 9}
_UNITS = {
    **dict.fromkeys(("%", "percent", "percentage"), "percent"),
    **dict.fromkeys(("€", "eur", "euro", "euros"), "eur"),
    **dict.fromkeys(("$", "usd", "dollar", "dollars"), "usd"),
    **dict.fromkeys(("£", "gbp", "pound", "pounds"), "gbp"),
}
# 5 minutes are 300 seconds.
_SPANS = {
    "second": ("time", 1), "minute": ("time", 60), "hour": ("time", 3600), "day": ("time", 86400),
    "week": ("time", 604800), "month": ("months", 1), "year": ("months", 12),
    "sec": ("time", 1), "min": ("time", 60), "hr": ("time", 3600),
}
# "One" is left out: it is seldom a number.
_ONES = {word: n for n, word in enumerate("two three four five six seven eight nine".split(), 2)}
_TENS = {word: 10 * n for n, word in enumerate(
    "twenty thirty forty fifty sixty seventy eighty ninety".split(), 2)}
_SPELLED = {
    **_ONES, "ten": 10, "eleven": 11, "twelve": 12, **_TENS,
    **{f"{tens}-{ones}": _TENS[tens] + n for tens in _TENS for ones, n in {**_ONES, "one": 1}.items()},
}
# Words whose number is a name: "Article 83" does not count articles.
_LABELS = frozenset(
    "annex appendix art article chapter clause control figure level paragraph part phase port recital "
    "release requirement rule section step table tier version".split()
)
# Words that say nothing about the subject of a sentence.
_COMMON = frozenset([*_SCALES, *_UNITS, *_SPELLED, *(
    "about after all also and any are been before between both but can could did does each for from had has have "
    "how into its least less may might more most must not now only other our over per shall should such than that "
    "the their them then there these they this those through under until upon was were what when where which while "
    "who will with within without would you your".split()
)])
_EDGES = ".,;:!?()[]{}<>|\"'“”‘’*_`~+=≈≥≤"
_NUMBER = re.compile(r"([€$£]?)(\d{1,3}(?:,\d{3})+(?:\.\d+)?|\d+(?:\.\d+)?)(k|m|bn)?(%|[€$£])?", re.IGNORECASE)
_WITH_NOUN = re.compile(r"(\w+)-([^\W\d_]{3,})\b.*")
_RANGE = re.compile(r"(?<=\d)[–—](?=[€$£]?\d)|(?<=\d)-(?=[€$£])|(?<![\w-])(?<=\d)-(?=\d{1,3}(?![\w-]))")
# The number of a heading or of a list item.
_NUMBERING = re.compile(
    r"(?m)^[ \t]*(?:#{1,6}[ \t]+(?:\*\*)?\d+(?:\.\d+)*[.)]?|(?:[-*+][ \t]+)?(?:\*\*)?\d{1,3}(?:\.\d+)*[.)])\s")
_LINK = re.compile(r"\]\([^()\s]*\)|<?https?://\S+")
_YEAR = re.compile(r"(?:1[5-9]|20)\d\d")


@dataclass(frozen=True)
class Figure:
    value: str
    unit: str  # "percent", "eur", "year", "time", "months", "name" (a version, a CVE number), or "" for a count
    text: str
    spelled: bool = False
    counts: frozenset[str] = frozenset()  # what a count counts, or the label of a number

    @property
    def key(self) -> tuple[str, str]:
        return self.unit, self.value

    def measures(self, other: Figure) -> bool:
        """Whether both figures could stand in the same place."""
        if self.unit == other.unit == "name":  # "2.16.0" and "2.17.1", or two CVE numbers
            return re.sub(r"\d+", "0", self.value) == re.sub(r"\d+", "0", other.value)
        return self.unit == other.unit and (
            self.unit not in ("", "time", "months") or bool(self.counts & other.counts))


@dataclass(frozen=True)
class _Statement:
    words: frozenset[str]
    figures: tuple[Figure, ...]


@dataclass
class Facts:
    """What a text does with the figures and the sources of its task."""

    given: list[str] = field(default_factory=list)  # figures of the material, as the material has them
    changed: list[str] = field(default_factory=list)  # not in the text, which has another figure in the place
    unknown_sources: list[str] = field(default_factory=list)  # citations of works that the task does not have
    new_figures: list[str] = field(default_factory=list)  # neither in the task nor in its material


def _stem(word: str) -> str:
    for ending in ("ies", "ing", "ed", "es", "s", "e", "y"):
        if word.endswith(ending) and len(word) - len(ending) >= 3:
            return word[: -len(ending)]
    return word


def subject_of(text: str) -> frozenset[str]:
    return frozenset(_stem(word) for word in re.findall(r"[^\W\d_]{3,}", text.lower()) if word not in _COMMON)


def _counted(words: list[str], at: int, after: list[str]) -> frozenset[str]:
    """The label before a number ("Article 83"), or else the words after it ("240 adult participants")."""
    before = words[at - 1] if at else ""
    capitals = sum(c.isupper() for c in before)
    named = capitals > (at == 1) and before.lower() not in _COMMON and before.lower() not in _UNITS
    if len(before) > 2 and (named or before.lower() in _LABELS):
        return subject_of(before)
    noun = []
    for word in after[:3]:
        if len(word) < 3 or word.lower() in _COMMON or not word[0].isalpha():
            break
        noun.append(word)
    return subject_of(" ".join(noun))


def figures_of(sentence: str) -> Iterator[Figure]:
    tokens = _RANGE.sub(" to ", re.sub(r"(?i)\bper cent\b", "percent", re.sub(r"\bUS\s?\$", "$", sentence)))
    words = [word for token in re.split(r"[\s|]+", tokens) if (word := token.strip(_EDGES))]
    for at, word in enumerate(words):
        word = re.split(r"[(\[]|:(?=\d{4}$)", word)[0]  # "83(5)", "27002:2022"
        after = words[at + 1:]
        if len(after) > 1 and after[0] in ("to", "and", "or") and _NUMBER.fullmatch(after[1]):
            after = after[2:]  # "10 to 20 percent"
        noun = _WITH_NOUN.fullmatch(word)  # "8-character", "eight-character"
        if noun and word.lower() not in _SPELLED and (noun[1].isdigit() or noun[1].lower() in _SPELLED):
            word, after = noun[1], [noun[2], *after]
        spelled = _SPELLED.get(word.lower())
        if spelled and {"hundred", "point"} & {near.lower() for near in words[max(0, at - 2):at + 2]}:
            continue  # "two hundred and fifty" is more than this reads
        number = _NUMBER.fullmatch(str(spelled or word))
        if not number:
            # "2.15.0", "CVE-2021-44228" and "2016/679", but not "base64" and "SHA-256".
            if sum(c.isdigit() for c in word) > 3 or re.search(r"\d\.\d", word):
                yield Figure(word.lower().removeprefix("v"), "name", word, counts=_counted(words, at, after))
            continue
        sign, digits, scale, end = number.groups()
        shown = [word]
        if not scale and after and after[0].lower() in ("thousand", "million", "billion"):
            scale, after = after[0], after[1:]
            shown.append(scale)
        unit = _UNITS.get(sign or end or (words[at - 1].lower() if at else ""))
        if unit == "percent" and not end:
            unit = None  # "percent 5" is no unit
        if not unit and after and (unit := _UNITS.get(after[0].lower())):
            shown.append(after[0])
        if scale == "m" and not unit:
            continue  # "10m" may be a length
        value = digits.replace(",", "")
        factor = 10 ** _SCALES[scale.lower()] if scale else 1
        counts = frozenset() if unit else _counted(words, at, after)
        span = after[0].lower().removesuffix("s") if after and not unit else ""
        if span in _SPANS:
            unit, length = _SPANS[span]
            factor *= length
            counts = frozenset([span])
            shown.append(after[0])
        elif not unit and not scale and _YEAR.fullmatch(digits):
            unit = "year"
        if unit or scale:
            value = f"{(Decimal(value) * factor).normalize():f}"
        yield Figure(value, unit or "", " ".join(shown), spelled is not None, counts)


def blank_numbering(text: str) -> str:
    """The text without the numbers of headings and list items, and without the targets of links."""
    return _LINK.sub("]", _NUMBERING.sub("\n", text))


def _statements(text: str) -> list[_Statement]:
    """The sentences of a text, its table rows and its list items."""
    parts = re.split(r"\n\s*\n|\n(?=\s*(?:[-*+|#]|\d+[.)]\s))", blank_numbering(text))
    return [
        _Statement(subject_of(sentence), tuple(figures_of(sentence)))
        for part in parts for sentence in split_sentences(part)
    ]


def _prose(text: str) -> str:
    """The text without references, code and citations in parentheses."""
    body = Document.parse(text).body_text
    for start, end in reversed(list(iter_code_blocks(body))):
        body = f"{body[:start]}\n\n{body[end:]}"
    return re.sub(r"\([^()\n]*\)", lambda group: " " if extract_in_text_citations(group[0]) else group[0], body)


def _about(place: _Statement, said: _Statement, needed: int, figure: tuple[str, str]) -> bool:
    """Whether two sentences speak of the same thing: they share another figure, or enough of their words."""
    if {f.key for f in place.figures} & {f.key for f in said.figures} - {figure}:
        return True
    return len(place.words & said.words) >= max(needed, min(len(place.words), len(said.words)) / 4)


def _strings(value: object) -> Iterator[str]:
    if isinstance(value, dict):
        value = value.values()
    if isinstance(value, Iterable) and not isinstance(value, str):
        for item in value:
            yield from _strings(item)
    elif value is not None:
        yield str(value)


def _passages(case: BenchmarkCase) -> list[str]:
    """What the task states as facts. Its instructions, such as a length, are none."""
    sources = [source.get(key) for source in case.source_corpus for key in ("snippet", "summary")]
    return list(_strings([sources, case.context, case.input_text, case.requirements.get("required_points")]))


def _fits(citation: str, source: dict) -> bool:
    """Whether a citation names a source by its title, its publisher or an abbreviation: "(ISO, 2022)"."""
    known = [source.get("title") or "", source.get("publisher") or "", *_strings(source.get("authors"))]
    words = {word for text in known for word in name_words(text)}
    initials = ["".join(re.findall(r"\b[A-Z]", text)).lower() for text in known]
    year = str(source.get("year") or "")
    return all(
        word == year or word in words or (len(word) > 2 and any(word in letters for letters in initials))
        for word in name_words(citation)
    )


def read_citations(case: BenchmarkCase, text: str) -> tuple[list[dict], list[str]]:
    """The sources of the task that a text cites or links, and its citations that fit none of them."""
    body = Document.parse(text).body_text
    analysis = AcademicCitationManager().analyze_and_build_references(Document.parse(body), case.sources())
    cited = {int(source.id[1:]) - 1 for source in analysis.used_sources}
    cited |= {at for at, source in enumerate(case.source_corpus)
              if any(source.get(key) and source[key].lower() in body.lower() for key in ("url", "doi"))}
    unknown = []
    for citation in analysis.unmatched_in_text_citations:
        meant = [at for at, source in enumerate(case.source_corpus) if _fits(citation, source)]
        cited.update(meant)
        unknown += [] if meant else [citation]
    return [case.source_corpus[at] for at in sorted(cited)], unknown


def check_facts(case: BenchmarkCase, text: str) -> Facts:
    material = [statement for passage in _passages(case) for statement in _statements(passage)]
    told = [case.task, case.source_corpus, *(v for v in case.requirements.values() if not isinstance(v, int))]
    known = {figure.value for passage in _strings(told) for figure in figures_of(passage)}
    known |= {figure.value for statement in material for figure in statement.figures}
    said = [statement for statement in _statements(_prose(text)) if statement.figures]
    places: dict[tuple[str, str], list[tuple[Figure, _Statement]]] = {}
    for statement in material:
        for figure in statement.figures:
            places.setdefault(figure.key, []).append((figure, statement))

    present = {figure.key for at in said for figure in at.figures}
    new = [(figure, at) for at in said for figure in at.figures if figure.value not in known]
    facts = Facts(unknown_sources=read_citations(case, text)[1] if case.source_corpus else [])
    taken = set()
    for key, found in places.items():
        name = found[0][0].text
        if key in present:
            # An amount or a version is unmistakable. Another number has to stand for the same thing.
            if any(figure.key == key and (figure.unit in ("eur", "usd", "gbp", "name")
                                          or figure.counts & original.counts or _about(place, at, 1, key))
                   for original, place in found for at in said for figure in at.figures):
                facts.given.append(name)
            continue
        others = [
            (len(place.words & at.words), figure) for original, place in found for figure, at in new
            if figure.value not in taken and figure.measures(original)
            and _about(place, at, 2 if figure.unit else 1, key)
        ]
        if others:
            other = max(others, key=lambda pair: pair[0])[1]
            taken.add(other.value)
            facts.changed.append(f"{other.text} (material: {name})")
    digits = {}
    for figure, _ in new:
        if not figure.spelled:
            digits.setdefault(figure.value, figure.text)
    facts.new_figures = list(digits.values())
    return facts


class FactualityEvaluator:
    """The share of the figures and sources that a text takes from its material and gives correctly."""

    metric_name = "factuality"
    metric_version = "factuality/v3-material"

    def evaluate(self, case: BenchmarkCase, candidate: CandidateOutput) -> MetricScore:
        facts = check_facts(case, candidate.text)
        checked = len(facts.given) + len(facts.changed) + len(facts.unknown_sources)
        reason = {} if checked else {
            "reason": "The text has no figure of the material and no unknown source, so nothing can be compared."}
        return MetricScore(
            metric_name=self.metric_name,
            score=round(len(facts.given) / checked, 4) if checked else None,
            details={**vars(facts), **reason},
            metric_version=self.metric_version,
        )
