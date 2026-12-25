"""IEEE, numbered in the order of the source list."""

from __future__ import annotations

from datetime import date

from howlwriter.citations.common import (
    CHICAGO_SMALL_WORDS,
    Name,
    Style,
    Work,
    day_of,
    double_quoted,
    en_dashed,
    initials,
    join_names,
    month_of,
    page_label,
    sentences,
    terminate,
)
from howlwriter.domain.source import SourceType

_MONTHS = (
    "Jan.", "Feb.", "Mar.", "Apr.", "May", "Jun.", "Jul.", "Aug.", "Sep.", "Oct.", "Nov.", "Dec.",
)


def _date(day: date | None) -> str:
    if day is None:
        return ""
    month = month_of(day)
    if not month:
        return str(day.year)
    if not day_of(day):
        return f"{_MONTHS[month - 1]} {day.year}"
    return f"{_MONTHS[month - 1]} {day.day}, {day.year}"


def _accessed(day: date) -> str:
    return f"Accessed: {_MONTHS[day.month - 1]} {day.day}, {day.year}."


def _name(name: Name) -> str:
    if name.organization:
        return name.family
    return " ".join(filter(None, [initials(name.given), name.family, name.suffix]))


def _authors(names: list[Name]) -> str:
    if len(names) > 6:
        return f"{_name(names[0])} et al."
    return join_names([_name(n) for n in names])


def _is_web_page(work: Work) -> bool:
    return not work.standalone and work.kind not in (
        SourceType.JOURNAL_ARTICLE, SourceType.NEWS_ARTICLE,
    )


def _prints_access_day(work: Work) -> bool:
    return bool(
        work.url and not work.doi and work.source.access_date
        and work.kind is not SourceType.NEWS_ARTICLE
    )


class IEEEFormatter(Style):
    def sort_key(self, work: Work) -> tuple:
        return (work.position,)

    def entry(self, work: Work) -> str:
        work.note_missing()
        authors = "" if not work.names else work.text(_authors(work.names))
        body = self._web(work, authors) if _is_web_page(work) else self._published(work, authors)
        return f"[{work.position + 1}] {self._with_link(work, body)}"

    def _web(self, work: Work, authors: str) -> str:
        title = double_quoted(work.text(work.sentence())) if work.title else ""
        container = work.container
        site = "" if work.publisher_is_author else work.publisher
        # A day of access dates the page; without one the entry states its own date.
        dated = "" if _prints_access_day(work) else _date(work.date) or "(n.d.)"
        doi = f"doi: {work.doi}" if work.doi else ""
        return sentences(authors, title, work.text(container or site), dated, doi)

    def _published(self, work: Work, authors: str) -> str:
        publisher = "" if work.publisher_is_author else work.text(work.publisher)
        when = _date(work.date)
        undated = "" if work.date or _prints_access_day(work) else "(n.d.)"
        lead = [authors]
        if work.kind in (SourceType.BOOK, SourceType.REPORT):
            details = [publisher, when]
        elif work.kind is SourceType.DATASET:
            if authors and undated:
                lead, undated = [sentences(authors, undated)], ""
            elif authors:
                lead.append(when)
            details = [publisher, "" if authors else when]
        elif work.kind is SourceType.NEWS_ARTICLE:
            details = [work.italic(work.container or work.publisher), when]
        else:
            journal, volume, issue, pages = work.journal, work.volume, work.issue, work.pages
            details = [
                work.italic(journal),
                volume and f"vol. {volume}",
                issue and f"no. {issue}",
                pages and f"{page_label(pages)} {en_dashed(pages)}",
                when,
            ]
        # "(n.d.)" stands between periods, so a DOI after it starts anew.
        doi = f"doi: {work.doi}" if work.doi else ""
        if doi and not undated:
            details.append(doi)
            doi = ""
        details = ", ".join(filter(None, details))
        joint = " " if lead[0].endswith("(n.d.).") else ", "
        lead = "".join(f"{part}{joint}" for part in lead if part)
        if not work.title:
            head = lead + terminate(details)
        else:
            if work.kind is SourceType.BOOK:
                title = terminate(work.italic(work.headline(CHICAGO_SMALL_WORDS)))
            else:
                title = double_quoted(work.text(work.sentence()), "," if details else ".")
            head = " ".join(filter(None, [lead + title, terminate(details)]))
        return sentences(head, undated, doi)

    def _with_link(self, work: Work, body: str) -> str:
        if work.doi or not work.url:
            return body
        accessed = ""
        if work.kind is not SourceType.NEWS_ARTICLE:
            work.note_access_date()
            if work.source.access_date:
                accessed = _accessed(work.source.access_date)
        return " ".join(filter(None, [body, accessed, f"[Online]. Available: {work.url}"]))

    def in_text(self, work: Work, works: list[Work]) -> str:
        return f"[{work.position + 1}]"

    def narrative_form(self, work: Work, works: list[Work]) -> str:
        work.note_authors()
        families = [work.text(n.family) for n in work.names]
        who = f"{families[0]} et al." if len(families) > 2 else " and ".join(families)
        return " ".join(filter(None, [who, self.in_text(work, works)]))
