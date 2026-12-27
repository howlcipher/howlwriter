"""How many sources, and which kind, an assignment asks for."""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import TYPE_CHECKING

from howlwriter.academic.stated_rules import limits_of, stated_limits
from howlwriter.domain.source import Source
from howlwriter.research.authority import counts_as, sources_of_another_kind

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
    stated = [limit for limit in limits_of(spec) if limit.unit == "sources"]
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


def broken_source_rule(text: str, cited: list[Source], citations: int) -> list[str]:
    """Why these cited sources, or this many citations in the text, are not what the sentence asks for."""
    lines = []
    for limit in stated_limits(text):
        if limit.unit not in ("sources", "citations"):
            continue
        others = sources_of_another_kind(cited, limit.kind) if limit.kind else []
        if limit.low is limit.high is None:
            lines += [f'The assignment says: "{text}"', *others] if others else []
            continue
        if limit.unit == "citations":
            counted, count = "citations in the text", citations
        else:
            counted = f"cited and {limit.kind}" if limit.kind else "cited"
            count = sum(limit.kind is None or counts_as(source, limit.kind) for source in cited)
        if not (limit.low or 0) <= count <= (math.inf if limit.high is None else limit.high):
            lines += [f'The assignment says: "{text}" ({counted}: {count})']
            lines += others if count < (limit.low or 0) else []
    return lines
