"""MLA 9."""

from __future__ import annotations

from collections import Counter
import re
from datetime import date

from howlwriter.citations.common import (
    MLA_SMALL_WORDS,
    MONTHS,
    Name,
    Style,
    Work,
    alphabetical_key,
    day_of,
    double_quoted,
    inverted,
    month_of,
    natural,
    page_label,
    same_author_key,
    set_label_names,
    short_range,
    sentences,
    skip_article,
    sort_text,
    terminate,
)
from howlwriter.domain.source import SourceType

_MONTHS = tuple(
    name if name in ("May", "June", "July") else f"{name[:4 if name == 'September' else 3]}."
    for name in MONTHS
)


def _date(day: date) -> str:
    month = month_of(day)
    words = [str(day_of(day) or ""), _MONTHS[month - 1] if month else "", str(day.year)]
    return " ".join(w for w in words if w)


def _container(work: Work) -> tuple[list[str], bool]:
    """The parts between the title and the date, and whether the publisher is among them."""
    if work.kind is SourceType.JOURNAL_ARTICLE:
        journal, volume, issue = work.journal, work.volume, work.issue
        parts = [work.italic(journal), volume and f"vol. {volume}", issue and f"no. {issue}"]
        return parts, journal.casefold() == work.publisher.casefold()
    container, publisher = work.container, work.publisher
    other = publisher if publisher.casefold() != container.casefold() else ""
    if work.kind is SourceType.NEWS_ARTICLE:
        return [work.italic(container or publisher)], not (container and other)
    if work.kind is SourceType.WEBSITE and not container:
        return [work.italic(publisher)], True
    return [work.italic(container), work.text(other)], True


def _names(work: Work) -> list[Name]:
    """An organisation that is also the printed publisher is not repeated as author."""
    if work.publisher_is_author and _container(work)[1]:
        return []
    return work.names


def _title(work: Work, title: str, mark: str = ".") -> str:
    title = work.headline(MLA_SMALL_WORDS, title)
    if work.standalone:
        return work.italic(title)
    return double_quoted(work.text(title), mark)


def _short_title(work: Work) -> str:
    title = _title(work, skip_article(work.short_title), mark="")
    return f"{title} [{work.detail}]" if work.detail else title


def _facts(work: Work) -> list[str]:
    """What the entry prints after the title, in that order."""
    day = [str(work.date.year), _date(work.date)] if work.date else []
    return [fact for fact in (*_container(work)[0], *day, _pages(work)) if fact]


def _pages(work: Work) -> str:
    if work.kind not in (SourceType.JOURNAL_ARTICLE, SourceType.NEWS_ARTICLE):
        return ""
    pages = work.pages
    return f"{page_label(pages)} {short_range(pages)}" if pages else ""


def _who(names: list[Name], surnames: list[str], others: str) -> str:
    if len(names) > 2:
        return f"{surnames[0]} {others}"
    return " and ".join(surnames[:len(names)])


class MLAFormatter(Style):
    def sort_key(self, work: Work) -> tuple:
        names = _names(work)
        others = len(names) > 2
        author, exact, year, title, position = alphabetical_key(work, names[:1] if others else names)
        # Entries with "et al." follow the first author's other works and are ordered by title.
        return author + (("\U0010ffff", ""),) * others, exact, title, year, position

    def entry(self, work: Work, *, repeated: bool = False) -> str:
        work.note_missing()
        link = f"https://doi.org/{work.doi}" if work.doi else re.sub(r"^https?://", "", work.url)
        details = ", ".join(filter(None, [
            *_container(work)[0],
            _date(work.date) if work.date else "",
            _pages(work),
            link,
        ]))
        if details.startswith(("vol.", "no.", "p.", "pp.")):
            details = details[0].upper() + details[1:]
        accessed = ""
        if work.date is None and work.url and not work.doi:
            work.note_access_date()
            if work.source.access_date:
                day = work.source.access_date
                accessed = f"Accessed {day.day} {_MONTHS[day.month - 1]} {day.year}"
        author = "---" if repeated else work.text(self._authors(_names(work)))
        return sentences(author, _title(work, work.title) if work.title else "", details, accessed)

    @staticmethod
    def _authors(names: list[Name]) -> str:
        if not names:
            return ""
        first = inverted(names[0])
        if len(names) == 1:
            return first
        return f"{first}, and {natural(names[1])}" if len(names) == 2 else f"{first}, et al."

    def page_entries(self, ordered: list[Work]) -> list[str]:
        entries = []
        previous: tuple = ()
        for work in ordered:
            names = same_author_key(_names(work))
            entries.append(self.entry(work, repeated=bool(names) and names == previous))
            previous = names
        return entries

    def assign_labels(self, works: list[Work]) -> None:
        set_label_names(works, _names)
        alike: dict[tuple[str, str], list[Work]] = {}
        for work in works:
            title = sort_text(skip_article(work.short_title))
            alike.setdefault((_who(_names(work), work.surnames, "et al."), title), []).append(work)
        for group in alike.values():
            if len(group) > 1:
                common = Counter(fact for work in group for fact in set(_facts(work)))
                for work in group:
                    work.detail = next((fact for fact in _facts(work) if common[fact] == 1), "")
                same = [work for work in group if not work.detail]
                for work in same if len(same) > 1 else []:
                    work.warn("title", "Another work has the same label, and nothing recorded tells them apart.")

    def _label(self, work: Work, works: list[Work], others: str) -> tuple[str, str]:
        """The author part and, where another work would read the same, a short title."""
        work.note_authors()
        names = _names(work)
        if not names:
            return "", _short_title(work)
        labels = [_who(_names(w), w.surnames, "et al.") for w in works]
        shared = labels.count(labels[work.position]) > 1
        surnames = [work.text(s) for s in work.surnames]
        return _who(names, surnames, others), _short_title(work) if shared else ""

    def in_text(self, work: Work, works: list[Work]) -> str:
        return f"({', '.join(filter(None, self._label(work, works, 'et al.')))})"

    def narrative_form(self, work: Work, works: list[Work]) -> str:
        who, title = self._label(work, works, "and others")
        if who and title:
            return f"{who} ({title})"
        return who or terminate(title, "")
