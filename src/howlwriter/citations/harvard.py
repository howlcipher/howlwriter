"""Harvard as Cite Them Right gives it."""

from __future__ import annotations

from bisect import bisect_left
from datetime import date
import re

from howlwriter.citations.common import (
    ELISIONS,
    MONTHS,
    AuthorDateStyle,
    Name,
    Work,
    day_of,
    en_dashed,
    initials,
    join_names,
    month_of,
    page_label,
    terminate,
)
from howlwriter.domain.source import SourceType


def _name(name: Name) -> str:
    if name.organization:
        return name.family
    return ", ".join(filter(None, [name.family, initials(name.given, ""), name.suffix]))


def _et_al(work: Work) -> str:
    return work.italic("et al.")


def _authors(work: Work) -> str:
    if len(work.names) > 10:
        return f"{work.text(_name(work.names[0]))} {_et_al(work)}"
    return work.text(join_names([_name(n) for n in work.names], serial=False))


_OPENING_QUOTE = re.compile(
    rf"(?<![^\s(\[—–/-])['‘](?!(?:{'|'.join(ELISIONS)})(?!\w)|\d)(?=\S)", re.IGNORECASE
)
_CLOSING_QUOTE = re.compile(r"(?<=\S)['’](?!\w)")


def _double_quotes(title: str) -> str:
    """Turns single quotation marks into double ones and leaves apostrophes alone."""
    openings = [m.start() for m in _OPENING_QUOTE.finditer(title)]
    closings = [m.start() for m in _CLOSING_QUOTE.finditer(title)]
    marks = list(title)
    for start, limit in zip(openings, [*openings[1:], len(title)]):
        # The last one before the next opening: "'the pilots' boat'" keeps its possessive.
        last = bisect_left(closings, limit) - 1
        if last >= 0 and closings[last] > start:
            marks[start] = marks[closings[last]] = '"'
    return "".join(marks)


def _title(work: Work) -> str:
    if not work.title:
        return ""
    title = work.sentence()
    if work.kind not in (SourceType.JOURNAL_ARTICLE, SourceType.NEWS_ARTICLE):
        return work.italic(title)
    return f"'{work.text(_double_quotes(title))}'"


def _day_month(day: date | None) -> str:
    month = month_of(day)
    if not month:
        return ""
    return f"{day_of(day) or ''} {MONTHS[month - 1]}".strip()


def _details(work: Work) -> str:
    """What stands between the title and the link."""
    if work.kind is SourceType.JOURNAL_ARTICLE:
        journal, volume, issue = work.journal, work.volume, work.issue
        volume += f"({issue})" if issue else ""
        return ", ".join(filter(None, [work.italic(journal), volume, _pages(work)]))
    if work.kind is SourceType.NEWS_ARTICLE:
        paper = work.italic(work.container or work.publisher)
        return ", ".join(filter(None, [paper, _day_month(work.date), _pages(work)]))
    linked = work.url or work.doi
    online = work.kind not in (SourceType.BOOK, SourceType.REPORT)
    if work.publisher_is_author or (online and linked):
        return ""
    return work.text(work.publisher)


def _pages(work: Work) -> str:
    pages = work.pages
    return f"{page_label(pages)} {en_dashed(pages)}" if pages else ""


class HarvardFormatter(AuthorDateStyle):
    undated = "no date"
    letter_joint = " "
    limit = 3
    initial_separator = ""

    def join(self, names: list[str], shown: int, et_al: str = "et al.") -> str:
        if shown >= len(names):
            return join_names(names, serial=False)
        return f"{', '.join(names[:shown])} {et_al}"

    def title_key(self, work: Work) -> str:
        return work.title

    def entry(self, work: Work) -> str:
        work.note_missing()
        title = _title(work)
        details = _details(work)
        year = f"({self.year(work)})"
        quoted = title.startswith("'")
        if work.names:
            head = f"{_authors(work)} {year}"
            if quoted and details:
                body = f"{head} {title}, {terminate(details)}"
            else:
                body = " ".join(filter(None, [head, terminate(title), terminate(details)]))
        else:
            body = " ".join(filter(None, [title, year, terminate(details)]))
        return " ".join(filter(None, [body, self._available(work)]))

    @staticmethod
    def _available(work: Work) -> str:
        if work.doi:
            return f"Available at: https://doi.org/{work.doi}"
        if not work.url:
            return ""
        work.note_access_date()
        day = work.source.access_date
        if not day:
            return f"Available at: {work.url}"
        return f"Available at: {work.url} (Accessed: {day.day} {MONTHS[day.month - 1]} {day.year})."

    def _who(self, work: Work) -> str:
        work.note_authors()
        if not work.names:
            return _title(work)
        return self.join([work.text(s) for s in work.surnames], work.shown, _et_al(work))

    def in_text(self, work: Work, works: list[Work]) -> str:
        work.note_date()
        return f"({', '.join(filter(None, [self._who(work), self.year(work)]))})"

    def narrative_form(self, work: Work, works: list[Work]) -> str:
        work.note_date()
        return " ".join(filter(None, [self._who(work), f"({self.year(work)})"]))
