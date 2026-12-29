"""APA 7 in-text citation extraction, reference matching, and bibliography construction."""

from __future__ import annotations

from dataclasses import dataclass, field, replace
import re
from typing import Callable

from howlwriter.citations.apa7 import APA7Formatter, CitationWarning, _short_title, citation_years
from howlwriter.citations.common import PARTICLES, Name, authors_of, parse_name, plain_letters
from howlwriter.citations.extract import _InTextCitation, extract_in_text_citations, name_words
from howlwriter.domain.document import Document
from howlwriter.domain.serialization import DataClassSerializationMixin
from howlwriter.domain.source import Source


CITATION_UNRESOLVED = "CITATION_UNRESOLVED"
CITATION_NO_IN_TEXT_CITATIONS = "CITATION_NO_IN_TEXT_CITATIONS"
CITATION_TOO_MANY_SOURCES = "CITATION_TOO_MANY_SOURCES"


# How well a citation names a work.
_NOT, _SHORTENED, _IN_FULL = range(3)

# Words with a capital only because they open a sentence: "As Harbour Agency (2020) found".
_OPENERS = frozenset(
    "After Although As At Before Both But By For From If In Like On Since So The Then Though To Under Unlike "
    "When Where While With Yet".split()
)


def _plain_words(text: str) -> list[str]:
    return name_words(plain_letters(text))


def _said_last(tokens: list[str], words: list[str], read=name_words) -> tuple[int, str]:
    """How many of the last words of a name the text says last, and the word before them."""
    count, before = 0, ""
    for at in range(len(tokens) - 1, -1, -1):
        said = read(tokens[at])
        if said and words[: len(words) - count][-len(said):] != said:
            break
        if said:
            count, before = count + len(said), tokens[at - 1] if at else ""
        if count == len(words):
            break
    return count, before


def _is_other_name(before: str, author: Name) -> bool:
    """Does the word before a shortened name belong to a longer name, of someone else?"""
    before = before.lstrip("*_([\"“'‘")
    if not author.organization:
        return before.casefold() in PARTICLES  # "van den | Berg" is not "van der Berg"
    if before in ("of", "for", "and", "&"):
        return True  # "Institute of | Technology"
    ends_phrase = re.search(r"[,;:!?)]$|\w\w\.$", before)
    return before[:1].isupper() and before not in _OPENERS and not ends_phrase  # "Maritime Safety | Agency"


def _fit_author(citation: _InTextCitation, author: Name) -> int:
    words = name_words(author.family)
    spoken = re.sub(r"\s*\[[^\]]*\]|\s+et\s+al\.?$", "", f"{citation.before} {citation.names}").split()
    if not words:
        return _NOT
    # Whole words, all of them: "Rosen" is not "Rose", nor "Brien" "O'Brien".
    if set(words) <= set(name_words(citation.names)) or _said_last(spoken, words)[0] == len(words):
        return _IN_FULL
    # "Harbour Agency" for the National Harbour Agency, "Berg" for "van der Berg", "Muller" for "Müller".
    parts = author.family.split()
    endings = {len(_plain_words(" ".join(parts[i:]))) for i in range(len(parts))}
    count, before = _said_last(spoken, _plain_words(author.family), _plain_words)
    return _SHORTENED if count and count in endings and not _is_other_name(before, author) else _NOT


def _fit(citation: _InTextCitation, source: Source) -> int:
    authors = authors_of(source)
    if authors:
        quoted_title = citation.names[:1] in ('"', "“")
        return _NOT if quoted_title else max(_fit_author(citation, parse_name(author)) for author in authors)
    said, title = name_words(citation.names), name_words(source.title)
    if said == name_words(_short_title(source.title)):
        return _IN_FULL
    length = min(len(said), len(title))
    return _SHORTENED if said[:length] == title[:length] and len("".join(said)) > 4 else _NOT


def _label_names(formatter: APA7Formatter, source: Source, year: str) -> set[str]:
    """What stands before the year in the label the writer was given."""
    name = formatter.narrative(source, year=year).text[: -len(f" ({year})")]
    return {name, name.removeprefix("The ")}


def _resolve(
    citation: _InTextCitation, sources: list[Source], years: dict[str, str], labels: list[set[str]]
) -> list[int]:
    """The positions of the works a citation stands for.

    The label given to the writer decides, then a name in full. A shortened or
    differently spelled name counts only if it fits a single work.
    """
    if citation.source_id is not None:
        return [i for i, source in enumerate(sources) if source.id == citation.source_id]
    dated = [i for i, source in enumerate(sources) if citation.year in (None, years[source.id])]
    labelled = [i for i in dated if citation.names in labels[i]]
    if labelled:
        return labelled
    fits = [(_fit(citation, sources[i]), i) for i in dated]
    shortened = [i for fit, i in fits if fit == _SHORTENED]
    return [i for fit, i in fits if fit == _IN_FULL] or (shortened if len(shortened) == 1 else [])


def cited_sources_finder(sources: list[Source]) -> Callable[[str], list[Source]]:
    """A function that gives the sources which a passage cites, in the order of the list.

    It reads citations as the References page does, so that both name the same works.
    """
    usable = [s for s in sources if s.is_usable]
    years = citation_years(usable)
    labels = [_label_names(APA7Formatter(), s, years[s.id]) for s in usable]
    known = set().union(*labels)

    def find(text: str) -> list[Source]:
        cited = {i for c in extract_in_text_citations(text, known) for i in _resolve(c, usable, years, labels)}
        return [usable[i] for i in sorted(cited)]

    return find


@dataclass
class CitationAnalysis(DataClassSerializationMixin):
    in_text_citation_count: int = 0
    used_sources: list[Source] = field(default_factory=list)
    unused_sources: list[Source] = field(default_factory=list)
    unmatched_in_text_citations: list[str] = field(default_factory=list)
    #: The collected source that some of them would fit, and why they do not.
    near_misses: dict[str, str] = field(default_factory=dict)
    warnings: list[CitationWarning] = field(default_factory=list)
    references_section_text: str = ""


class AcademicCitationManager:
    """Manages APA 7 in-text citation matching and deterministic References section generation."""

    def __init__(self, formatter: APA7Formatter | None = None) -> None:
        self.formatter = formatter or APA7Formatter()

    def analyze_and_build_references(
        self,
        document: Document,
        available_sources: list[Source],
    ) -> CitationAnalysis:
        """Finds in-text citations in the paper, matches them to sources, and generates APA 7 References."""
        text = document.text

        # Only sources that pass the relevance gate are eligible for use.
        eligible_sources = [s for s in available_sources if s.is_usable]

        years = citation_years(eligible_sources)
        labels = [_label_names(self.formatter, s, years[s.id]) for s in eligible_sources]
        extracted = extract_in_text_citations(text, set().union(*labels))
        all_warnings: list[CitationWarning] = []

        # Both directions are decided by the same per-citation matcher. When a
        # source was matched by whole-text search while a citation was matched
        # per-citation, the two could disagree -- a source could be listed in
        # the References page while the only citation naming it was
        # simultaneously reported unresolvable, or a cited work could be left
        # out of the references entirely.
        resolved = [_resolve(c, eligible_sources, years, labels) for c in extracted]
        cited = {position for positions in resolved for position in positions}
        used_sources = [s for i, s in enumerate(eligible_sources) if i in cited]
        unused_sources = [s for i, s in enumerate(eligible_sources) if i not in cited]

        # Build the References Section from the sources the paper actually
        # cites. APA 7 admits only cited works, so a paper that cites nothing
        # gets no page rather than a list of everything that was
        # retrieved -- publishing uncited works as references misrepresents
        # them as having supported the text.
        ref_page_result = self.formatter.reference_page(used_sources, markdown=True, years=years)
        all_warnings.extend(ref_page_result.warnings)
        if eligible_sources and not used_sources:
            all_warnings.append(
                CitationWarning(
                    code=CITATION_NO_IN_TEXT_CITATIONS,
                    field="references",
                    message=(
                        f"{len(eligible_sources)} source(s) were collected but "
                        "none are cited in the text, so there is no References "
                        "page. Cite the sources you used."
                    ),
                )
            )

        references_markdown = f"# References\n\n{ref_page_result.text}\n" if used_sources else ""

        # Resolve the opposite direction. An in-text citation that matches no
        # eligible source is either fabricated or points at a source that was
        # dropped from the set; either way the reader is being shown a citation
        # that cannot be traced to a source object. Deduplicate by the raw
        # citation text so a claim repeated three times is reported once.
        unmatched = list(dict.fromkeys(c.raw for c, positions in zip(extracted, resolved) if not positions))
        near_misses = {}
        for citation, positions in zip(extracted, resolved):
            if positions or citation.source_id is not None:
                continue
            other_years = _resolve(replace(citation, year=None), eligible_sources, years, labels)
            if near := [eligible_sources[i].id for i in other_years]:
                near_misses[citation.raw] = "; ".join(
                    f"{near_id} fits, but has no date" if years[near_id].startswith("n.d.")
                    else f"{near_id} fits except for the year, which is {years[near_id]}" for near_id in near)

        for raw in unmatched:
            all_warnings.append(
                CitationWarning(
                    code=CITATION_UNRESOLVED,
                    field="in_text_citation",
                    message=(
                        f"In-text citation \u201c{raw}\u201d does not resolve to any "
                        "collected source. It must be removed or backed by a real "
                        "source; it cannot appear in the References page."
                        + (f" {near_misses[raw]}." if raw in near_misses else "")
                    ),
                )
            )

        return CitationAnalysis(
            in_text_citation_count=len(extracted),
            used_sources=used_sources,
            unused_sources=unused_sources,
            unmatched_in_text_citations=unmatched,
            near_misses=near_misses,
            warnings=all_warnings,
            references_section_text=references_markdown,
        )

    def attach_references(
        self, document: Document, analysis: CitationAnalysis
    ) -> Document:
        """Appends the deterministic References section to the end of the document text."""
        # Strip any pre-existing References block first
        clean_text = document.text
        ref_match = re.search(r"(?:^|\n)#{1,3}\s*References(?:\s*\n|\Z)", clean_text, re.IGNORECASE)
        if ref_match:
            clean_text = clean_text[:ref_match.start()].strip()

        combined = f"{clean_text.strip()}\n\n{analysis.references_section_text}".strip() + "\n"
        return Document.parse(combined, title=document.title, mode=document.mode)
