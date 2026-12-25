"""A basic, deterministic APA 7 formatter.

Operates only on metadata actually present on a Source. Missing metadata
never gets invented: a missing publication_date produces the APA7
undated-source form ("n.d.") plus a CITATION_METADATA_MISSING warning; a
missing author moves the title into the author position per APA7 rules,
also with a warning. A journal article with a recorded journal also gets its
volume, issue and pages; editions, editors and translators are not recorded.
"""

from __future__ import annotations

from howlwriter.citations.common import (
    CITATION_METADATA_MISSING,
    CITATION_TITLE_CASE,
    CitationResult,
    CitationWarning,
    Work,
    _is_organizational,
    _sentence_case,
    authors_of,
    clean_title,
    doi_link,
    en_dashed,
    initials,
    journal_of,
    parse_name,
    plain_letters,
    sentences,
    skip_article,
    terminate,
    year_suffix,
)
from howlwriter.domain.source import Source, SourceType


def _surname(author: str) -> str:
    return parse_name(author).family


def _format_author(author: str) -> str:
    name = parse_name(author)
    return ", ".join(filter(None, [name.family, initials(name.given), name.suffix]))


def _author_list_str(authors: list[str]) -> tuple[str, CitationWarning | None]:
    if not authors:
        warning = CitationWarning(
            code=CITATION_METADATA_MISSING,
            field="authors",
            message="Author(s) could not be verified. APA reference will lead with the title instead.",
        )
        return "", warning
    formatted = [_format_author(a) for a in authors]
    if len(formatted) == 1:
        return formatted[0], None
    if len(formatted) == 2:
        return f"{formatted[0]}, & {formatted[1]}", None
    return ", ".join(formatted[:-1]) + f", & {formatted[-1]}", None


def _year_str(source: Source) -> tuple[str, CitationWarning | None]:
    if source.publication_date is None:
        warning = CitationWarning(
            code=CITATION_METADATA_MISSING,
            field="publication_date",
            message=(
                "Publication date could not be verified. "
                "APA reference will use the appropriate undated-source format."
            ),
        )
        return "n.d.", warning
    return str(source.publication_date.year), None


def _locator_str(source: Source) -> tuple[str, CitationWarning | None]:
    link = doi_link(source) or (source.url or "").strip()
    if link:
        return link, None
    warning = CitationWarning(
        code=CITATION_METADATA_MISSING,
        field="url",
        message="No URL or DOI on file for this source; reference omits a locator.",
    )
    return "", warning


def _journal_str(work: Work) -> str:
    """Journal, volume, issue and pages of an article."""
    italic = "*{}*".format if work.markdown else str
    parts = [italic(work.journal)]
    volume, issue, pages = work.volume, work.issue, work.pages
    issue = f"({issue})" if issue else ""
    if volume:
        parts.append(italic(volume) + issue)
    elif issue:
        parts.append(issue)
    if pages:
        parts.append(en_dashed(pages))
    return ", ".join(parts)


def _venue_str(work: Work, authors: list[str]) -> str:
    """What follows the title: the journal, newspaper, site or publisher."""
    if work.kind is SourceType.JOURNAL_ARTICLE and journal_of(work.source):
        return terminate(_journal_str(work))
    sole_group = authors[0].casefold() if len(authors) == 1 and _is_organizational(authors[0]) else ""
    name = ""
    if work.kind is SourceType.NEWS_ARTICLE and work.recorded["container_title"]:
        paper, pages = work.container, work.pages
        paper = f"*{paper}*" if work.markdown else paper
        return terminate(", ".join(filter(None, [paper, en_dashed(pages)])))
    if work.kind is SourceType.WEBSITE:
        name = work.container
    # APA 7 omits a site or publisher name that is the sole group author (for example, GAO):
    # repeating it needlessly lengthens reference lists for government-heavy papers.
    name = name or work.publisher
    return "" if name.casefold() == sole_group else sentences(name)


def _short_title(title: str, *, max_words: int = 6) -> str:
    sentence_title, _ = _sentence_case(title)
    words = sentence_title.split()
    return sentence_title if len(words) <= max_words else " ".join(words[:max_words]) + "..."


def _reference_sort_key(source: Source) -> tuple:
    names = [_format_author(author) for author in authors_of(source)]
    first = tuple(plain_letters(skip_article(name)) for name in names or [source.title])
    exact = tuple(name.casefold() for name in names)  # keeps Muller's works apart from Müller's
    day = source.publication_date
    return first, exact, day.year if day else -1, skip_article(source.title).casefold(), source.id


def _year_labels(sources: list[Source]) -> list[str]:
    """The year label of each source, by position: ids in hand-written files can repeat."""
    groups: dict[tuple, list[int]] = {}
    for position in sorted(range(len(sources)), key=lambda i: _reference_sort_key(sources[i])):
        source = sources[position]
        label = tuple(a.casefold() for a in authors_of(source)) or _short_title(source.title).casefold()
        groups.setdefault((label, _year_str(source)[0]), []).append(position)

    labels = [""] * len(sources)
    for (_, year), group in groups.items():
        for index, position in enumerate(group):
            suffix = ""
            if len(group) > 1:
                suffix = ("-" if year == "n.d." else "") + year_suffix(index)
            labels[position] = year + suffix
    return labels


def citation_years(sources: list[Source]) -> dict[str, str]:
    """Allocate stable citation labels over the evidence given to the writer."""
    return {source.id: year for source, year in zip(sources, _year_labels(sources))}


class APA7Formatter:
    def reference_entry(self, source: Source, *, markdown: bool = False, year: str | None = None) -> CitationResult:
        warnings: list[CitationWarning] = []
        authors = authors_of(source)

        author_str, author_warning = _author_list_str(authors)
        if author_warning:
            warnings.append(author_warning)

        year_str, year_warning = _year_str(source)
        year_str = year or year_str
        if year_warning:
            warnings.append(year_warning)

        # APA 7 article/work titles use sentence case. Preserve acronyms and
        # mixed-case proper nouns; surface a warning so any mis-cased proper
        # noun can be reviewed.
        title, title_was_changed = _sentence_case(clean_title(source.title))
        if title_was_changed:
            warnings.append(
                CitationWarning(
                    code=CITATION_TITLE_CASE,
                    field="title",
                    message=(
                        "Title was converted to APA 7 sentence case. "
                        "Proper nouns may need manual review."
                    ),
                )
            )

        if markdown and source.source_type in {
            SourceType.BOOK, SourceType.DATASET, SourceType.REPORT, SourceType.WEBSITE,
        }:
            title = f"*{title}*"

        segments: list[str] = []
        if author_str:
            segments.append(f"{author_str} ({year_str}).")
            segments.append(terminate(title))
        else:
            # APA7: with no known author, the title moves into the author position.
            segments.append(f"{title} ({year_str}).")

        work = Work(source, 0, markdown)
        venue = _venue_str(work, authors)
        if venue:
            segments.append(venue)
        work.note_article_gaps()
        work.note_unused()
        warnings.extend(work.warnings)

        locator, locator_warning = _locator_str(source)
        if locator:
            segments.append(locator)
        if locator_warning:
            warnings.append(locator_warning)

        return CitationResult(text=" ".join(segments), warnings=warnings)

    def in_text_parenthetical(self, source: Source, *, year: str | None = None) -> CitationResult:
        year_str, year_warning = _year_str(source)
        year_str = year or year_str
        warnings = [year_warning] if year_warning else []
        authors = authors_of(source)

        if not authors:
            warnings.append(
                CitationWarning(
                    code=CITATION_METADATA_MISSING,
                    field="authors",
                    message="Author(s) could not be verified. In-text citation uses a shortened title.",
                )
            )
            return CitationResult(text=f'("{_short_title(source.title)}", {year_str})', warnings=warnings)

        surnames = [_surname(a) for a in authors]
        if len(surnames) == 1:
            who = surnames[0]
        elif len(surnames) == 2:
            who = f"{surnames[0]} & {surnames[1]}"
        else:
            who = f"{surnames[0]} et al."
        return CitationResult(text=f"({who}, {year_str})", warnings=warnings)

    def narrative(self, source: Source, *, year: str | None = None) -> CitationResult:
        year_str, year_warning = _year_str(source)
        year_str = year or year_str
        warnings = [year_warning] if year_warning else []
        authors = authors_of(source)

        if not authors:
            warnings.append(
                CitationWarning(
                    code=CITATION_METADATA_MISSING,
                    field="authors",
                    message="Author(s) could not be verified. Narrative citation uses a shortened title.",
                )
            )
            return CitationResult(text=f'"{_short_title(source.title)}" ({year_str})', warnings=warnings)

        surnames = [_surname(a) for a in authors]
        if len(surnames) == 1:
            who = surnames[0]
        elif len(surnames) == 2:
            who = f"{surnames[0]} and {surnames[1]}"
        else:
            who = f"{surnames[0]} et al."
        return CitationResult(text=f"{who} ({year_str})", warnings=warnings)

    def reference_entries(self, sources: list[Source], *, markdown: bool = False) -> list[CitationResult]:
        return [
            self.reference_entry(source, markdown=markdown, year=year)
            for source, year in zip(sources, _year_labels(sources))
        ]

    def in_text_citations(self, sources: list[Source], *, markdown: bool = False) -> list[CitationResult]:
        return [self.in_text_parenthetical(s, year=y) for s, y in zip(sources, _year_labels(sources))]

    def narratives(self, sources: list[Source], *, markdown: bool = False) -> list[CitationResult]:
        return [self.narrative(s, year=y) for s, y in zip(sources, _year_labels(sources))]

    def reference_page(
        self, sources: list[Source], *, markdown: bool = False, years: dict[str, str] | None = None,
    ) -> CitationResult:
        """Alphabetize references, then order one author's works by year."""
        labels = _year_labels(sources) if years is None else [years[s.id] for s in sources]
        warnings: list[CitationWarning] = []
        entries: list[str] = []
        for source, year in sorted(zip(sources, labels), key=lambda pair: _reference_sort_key(pair[0])):
            result = self.reference_entry(source, markdown=markdown, year=year)
            entries.append(result.text)
            warnings.extend(result.warnings)
        return CitationResult(text=("\n\n" if markdown else "\n").join(entries), warnings=warnings)
