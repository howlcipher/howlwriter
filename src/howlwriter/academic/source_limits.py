"""How many sources an assignment asks for, of which kind and from which years."""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import TYPE_CHECKING

from howlwriter.academic.stated_rules import StatedLimit, limits_of, stated_limits
from howlwriter.domain.source import ORIGIN_ASSIGNMENT_MATERIALS, Source
from howlwriter.research.authority import PEER_REVIEWED, counts_as, sources_of_another_kind

if TYPE_CHECKING:
    from howlwriter.academic.spec import AssignmentSpec

#: How many sources a paper needs when the assignment says nothing about it.
DEFAULT_MINIMUM_SOURCES = 4


@dataclass(frozen=True)
class SourceLimits:
    minimum: int
    maximum: int | None = None
    #: Why no paper can have the number of sources that is asked for, or "".
    contradiction: str = ""


def resolve_source_limits(spec: "AssignmentSpec") -> SourceLimits:
    """How many sources the paper has to cite: the one place that decides it.

    The strictest of the settings `minimum_sources` and `maximum_sources` and of the sentences ("Cite at
    least five sources") counts. DEFAULT_MINIMUM_SOURCES applies only if nothing names a minimum.
    """
    given = spec.source_requirements
    stated = [limit for limit in limits_of(spec) if limit.unit == "sources" and not limit.is_aim]
    lows = [given.minimum_sources, *(limit.low for limit in stated)]
    highs = [given.maximum_sources, *(limit.high for limit in stated)]
    maximum = min((int(number) for number in highs if number is not None), default=None)
    default = DEFAULT_MINIMUM_SOURCES if maximum is None else min(DEFAULT_MINIMUM_SOURCES, maximum)
    minimum = max((int(number) for number in lows if number is not None), default=default)
    contradiction = ""
    if maximum is not None and minimum > maximum:
        said = "".join(f' or "{text}"' for text in dict.fromkeys(limit.text for limit in stated))
        contradiction = (f"the assignment asks for at least {minimum} sources and allows at most {maximum}. "
                         f"Change minimum_sources, maximum_sources{said}")
    return SourceLimits(minimum, maximum, contradiction)


def _is_from(source: Source, limit: StatedLimit) -> bool:
    """Whether the source is from the years of the limit. One without a date is from no year."""
    if limit.since is limit.until is None:
        return True
    return source.publication_date is not None and (
        (limit.since or 0) <= source.publication_date.year <= (limit.until or math.inf))


def _fits(source: Source, limit: StatedLimit) -> bool:
    return _is_from(source, limit) and (limit.kind is None or counts_as(source, limit.kind))


@dataclass(frozen=True)
class WantedSources:
    """What a search still has to find, in terms that the databases know."""

    number: int
    peer_reviewed: bool = False
    since: int | None = None
    until: int | None = None


def wanted_sources(spec: "AssignmentSpec", sources: list[Source]) -> WantedSources | None:
    """What the paper lacks beside these sources, or None if they are enough.

    What the assignment only prefers is searched for as well. The rules are met one after the other, so of
    "at least 5 sources, 3 of which must be peer-reviewed" the three come first.
    """
    stated = [limit for limit in limits_of(spec) if limit.unit == "sources"]
    for_all = [limit for limit in stated if limit.low is limit.high is None]
    usable = [source for source in sources if source.is_usable and (
        source.origin == ORIGIN_ASSIGNMENT_MATERIALS
        or all(_fits(source, limit) for limit in for_all if not limit.is_aim))]
    needs = sorted((limit for limit in stated if limit.low), key=lambda limit: not (
        limit.kind or limit.since or limit.until))
    needs.append(StatedLimit("", "sources", resolve_source_limits(spec).minimum))
    missing = {need: int(need.low or 0) - sum(_fits(source, need) for source in usable) for need in needs}
    first = next((need for need in needs if missing[need] > 0), None)
    if first is None:
        return None
    rules = [first, *for_all]
    since = max((limit.since for limit in rules if limit.since), default=None)
    until = min((limit.until for limit in rules if limit.until), default=None)
    if since and until and since > until:
        since = until = None  # No source can be from these years, and the check of the paper says so.
    return WantedSources(max(missing.values()), any(limit.kind == PEER_REVIEWED for limit in rules), since, until)


def _years_of(limit: StatedLimit) -> str:
    if limit.since and limit.until:
        return f"{limit.since} to {limit.until}" if limit.since < limit.until else str(limit.since)
    return f"{limit.since} or later" if limit.since else f"{limit.until} or earlier" if limit.until else ""


def _from_other_years(cited: list[Source], limit: StatedLimit) -> list[str]:
    """Why these sources are not from the years of the limit, one line for each that is not."""
    lines = []
    for source in cited:
        if source.origin != ORIGIN_ASSIGNMENT_MATERIALS and not _is_from(source, limit):
            date = source.publication_date
            lines.append(f"{source.title}: " + (
                f"it is from {date.year}." if date else "HowlWriter does not know from when it is."))
    if lines:
        lines.append(f"The sentence asks for {_years_of(limit)}. If a date is missing or wrong, set the "
                     "`publication_date` in the sources file.")
    return lines


def broken_source_rule(text: str, cited: list[Source], citations: int) -> list[str]:
    """Why these cited sources, or this many citations in the text, are not what the sentence asks for."""
    lines = []
    for limit in stated_limits(text):
        if limit.unit not in ("sources", "citations") or limit.is_aim:
            continue
        others = sources_of_another_kind(cited, limit.kind) if limit.kind else []
        others += _from_other_years(cited, limit)
        if limit.low is limit.high is None:
            lines += [f'The assignment says: "{text}"', *others] if others else []
            continue
        if limit.unit == "citations":
            counted, count = "citations in the text", citations
        else:
            *some, last = filter(None, ("cited", limit.kind, (years := _years_of(limit)) and f"from {years}"))
            counted = f"{', '.join(some)} and {last}" if some else last
            count = sum(_fits(source, limit) for source in cited)
        if not (limit.low or 0) <= count <= (math.inf if limit.high is None else limit.high):
            lines += [f'The assignment says: "{text}" ({counted}: {count})']
            lines += others if count < (limit.low or 0) else []
    return lines
