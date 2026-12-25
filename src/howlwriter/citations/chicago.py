"""Chicago 18, author-date."""

from __future__ import annotations

from datetime import date
import re

from howlwriter.citations.common import (
    CHICAGO_SMALL_WORDS,
    MONTHS,
    AuthorDateStyle,
    Name,
    Work,
    day_of,
    double_quoted,
    en_dashed,
    inverted,
    join_names,
    month_of,
    natural,
    sentences,
    skip_article,
)
from howlwriter.domain.source import SourceType


def _month_day(day: date | None) -> str:
    month = month_of(day)
    if not month:
        return ""
    return f"{MONTHS[month - 1]} {day_of(day) or ''}".strip()


def _authors(names: list[Name]) -> str:
    if not names:
        return ""
    shown = names if len(names) <= 6 else names[:3]
    words = [inverted(shown[0]), *(natural(n) for n in shown[1:])]
    if len(names) > 6:
        return ", ".join([*words, "et al."])
    if len(words) == 2:
        return f"{words[0]}, and {words[1]}"
    return join_names(words)


def _title(work: Work, title: str, mark: str = ".") -> str:
    title = work.headline(CHICAGO_SMALL_WORDS, title)
    if work.standalone:
        return work.italic(title)
    return double_quoted(work.text(title), mark)


def _article_place(work: Work) -> str:
    text = work.italic(work.journal)
    volume, number = work.volume, work.issue
    if volume:
        text = f"{text} {volume}".strip()
    if number:
        issue = f" ({number})" if volume else f", no. {number}"
        text = f"{text}{issue}" if text else f"No. {number}"
    pages = en_dashed(work.pages)
    if pages:
        joint = ": " if volume or number else ", "
        text = f"{text}{joint}{pages}" if text else pages
    return text


def _place(work: Work) -> str:
    """Where the work appeared: what follows the title."""
    if work.kind is SourceType.JOURNAL_ARTICLE:
        return _article_place(work)
    container = work.container
    site = "" if work.publisher_is_author else work.publisher
    if work.kind is SourceType.NEWS_ARTICLE:
        paper = re.sub(r"^The\s+(?=\S)", "", container or work.publisher)
        return ", ".join(filter(None, [work.italic(paper), _month_day(work.date)]))
    if work.kind is SourceType.WEBSITE:
        return ", ".join(filter(None, [work.text(container or site), _month_day(work.date)]))
    return sentences(work.italic(container), work.text(site))


class ChicagoFormatter(AuthorDateStyle):
    undated = "n.d."
    letter_joint = "-"
    limit = 2

    def join(self, names: list[str], shown: int, et_al: str = "et al.") -> str:
        if shown >= len(names):
            return join_names(names) if len(names) > 2 else " and ".join(names)
        if shown == 1:
            return f"{names[0]} {et_al}"
        return ", ".join([*names[:shown], et_al])

    def title_key(self, work: Work) -> str:
        return skip_article(work.short_title)

    def entry(self, work: Work) -> str:
        work.note_missing()
        title = _title(work, work.title) if work.title else ""
        authors = work.text(_authors(work.names))
        year = self.year(work)
        head = (authors, year, title) if authors else (title, year)
        link = f"https://doi.org/{work.doi}" if work.doi else work.url
        accessed = ""
        if work.date is None and work.url and not work.doi:
            work.note_access_date()
            day = work.source.access_date
            if day:
                accessed = f"Accessed {MONTHS[day.month - 1]} {day.day}, {day.year}"
        return sentences(*head, _place(work), accessed, link)

    def _who(self, work: Work) -> str:
        work.note_authors()
        if not work.names:
            return _title(work, self.title_key(work), mark="")
        return self.join([work.text(s) for s in work.surnames], work.shown)

    def in_text(self, work: Work, works: list[Work]) -> str:
        work.note_date()
        return f"({' '.join(filter(None, [self._who(work), self.year(work)]))})"

    def narrative_form(self, work: Work, works: list[Work]) -> str:
        work.note_date()
        return " ".join(filter(None, [self._who(work), f"({self.year(work)})"]))
