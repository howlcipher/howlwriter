"""Deterministic word count calculation, tolerance bounds, and text cleaning."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
import math
from typing import TYPE_CHECKING

from howlwriter.academic.stated_rules import StatedLimit, limits_of
from howlwriter.domain.markdown import (
    count_body_words as count_body_words,
    extract_body_text as extract_body_text,
    strip_frontmatter as strip_frontmatter,
)
from howlwriter.domain.serialization import DataClassSerializationMixin

__all__ = [
    "DEFAULT_WORDS_PER_PAGE",
    "ResolvedLengthBounds",
    "calculate_word_tolerance",
    "count_body_words",
    "evaluate_word_count",
    "evaluate_word_count_bounds",
    "extract_body_text",
    "pages_to_words",
    "resolve_length_bounds",
    "strip_frontmatter",
]

if TYPE_CHECKING:
    from howlwriter.academic.spec import AssignmentSpec

DEFAULT_WORDS_PER_PAGE = 275.0
#: What a paper aims at when neither the assignment nor the outline says anything about its length.
DEFAULT_TARGET_WORDS = 2000
#: Pages are an estimate, so a paper may miss the pages that a sentence of the assignment names by this much.
_PAGE_MARGIN = 0.1


def calculate_word_tolerance(
    target_words: int, tolerance_percent: float = 10.0
) -> tuple[int, int]:
    """Calculates min and max allowed words given target and tolerance percentage."""
    if target_words <= 0:
        return (0, 0)
    delta = target_words * (tolerance_percent / 100.0)
    min_words = max(1, math.floor(target_words - delta))
    max_words = math.ceil(target_words + delta)
    return (min_words, max_words)


def evaluate_word_count(
    actual_words: int, target_words: int, tolerance_percent: float = 10.0
) -> tuple[str, str]:
    """Evaluates whether actual word count is within bounds.

    Returns (status, explanation) where status is 'PASS', 'TOO_SHORT', or 'TOO_LONG'.
    """
    min_words, max_words = calculate_word_tolerance(target_words, tolerance_percent)
    if actual_words < min_words:
        return (
            "TOO_SHORT",
            (
                f"Body word count ({actual_words}) is below the minimum allowed "
                f"({min_words} words; target: {target_words} ±{tolerance_percent:.0f}%)."
            ),
        )
    if actual_words > max_words:
        return (
            "TOO_LONG",
            (
                f"Body word count ({actual_words}) exceeds the maximum allowed "
                f"({max_words} words; target: {target_words} ±{tolerance_percent:.0f}%)."
            ),
        )
    return (
        "PASS",
        (
            f"Body word count ({actual_words}) is within the acceptable range "
            f"({min_words}–{max_words} words; target: {target_words})."
        ),
    )


def pages_to_words(pages: float, words_per_page: float = DEFAULT_WORDS_PER_PAGE) -> int:
    """Converts an approximate page count to a word count using a planning estimate.

    This is planning guidance, not a rendering guarantee -- actual pagination
    depends on formatting, tables, and headings that this estimate ignores.
    """
    return max(0, round(pages * words_per_page))


@dataclass
class ResolvedLengthBounds(DataClassSerializationMixin):
    """The effective word-count target/min/max for an assignment, after
    reconciling target_words/word_tolerance_percent with any explicit
    length_constraints (hard word/page ceilings, soft page ranges)."""

    target_words: int
    min_words: int
    max_words: int
    hard_max_words: int | None = None
    source: str = "words"  # "words" | "pages"
    #: The sentences of the assignment that were read as a limit.
    stated: list[str] = field(default_factory=list)
    #: Why no paper can have the length that is asked for, or "".
    contradiction: str = ""
    #: The sentences that name a length at which the paper does not aim.
    other_aims: list[str] = field(default_factory=list)


def resolve_length_bounds(spec: "AssignmentSpec") -> ResolvedLengthBounds:
    """How long the paper should be: the one place that decides it.

    The length that the author sets, as `target_page_min` and `target_page_max` or as `target_words`, is the
    aim. `max_words`, `max_pages` and the sentences of the assignment ("3 to 5 pages", "at least 1500 words")
    limit it. If no length is set, the paper aims at the length that a sentence names, a little above a
    minimum, or at DEFAULT_TARGET_WORDS, and at what the limits allow if that is something else.

    Where the set length and the limits exclude each other, or two sentences name different lengths and
    none is set, `contradiction` says so, and validate_assignment_spec refuses the assignment before a model
    is called. "Write a 1500-word essay" is no limit: a length that is set counts instead, and `other_aims`
    has the sentence.
    """
    lc = spec.length_constraints
    words_per_page = lc.words_per_page or DEFAULT_WORDS_PER_PAGE
    stated = [limit for limit in limits_of(spec) if limit.unit in ("words", "pages")]

    def in_words(number_of: Callable[[StatedLimit], float | None]) -> tuple[dict[str, float], float]:
        """The numbers by their sentence, and how far off they may be. Words count before the pages."""
        for unit, factor, margin in (("words", 1.0, 0.0), ("pages", words_per_page, _PAGE_MARGIN)):
            if found := {limit.text: number * factor for limit in stated
                         if limit.unit == unit and (number := number_of(limit)) is not None}:
                return found, margin
        return {}, 0.0

    aims, aim_margin = in_words(lambda limit: limit.low if limit.is_aim else None)
    lows, low_margin = in_words(lambda limit: None if limit.is_aim else limit.low)
    highs, high_margin = in_words(lambda limit: limit.high)
    low, ceiling = max(lows.values(), default=0), min(highs.values(), default=math.inf)
    floor = round(low * (1 - low_margin))
    stated_max = math.inf if ceiling == math.inf else round(ceiling * (1 + high_margin))
    hard = min(
        math.inf if lc.max_words is None else lc.max_words,
        math.inf if lc.max_pages is None else pages_to_words(lc.max_pages, words_per_page), stated_max)

    source = "words"
    if lc.target_page_min is not None and lc.target_page_max is not None:
        source = "pages"
        min_words = pages_to_words(lc.target_page_min, words_per_page)
        max_words = pages_to_words(lc.target_page_max, words_per_page)
        # Aim near the lower-middle of the requested range, not its midpoint
        # and never its maximum -- a requested 6-9 page range should be
        # planned around ~7-8 pages, not padded toward 9.
        target_words = min_words + round((max_words - min_words) * 0.4)
    else:
        target_words = spec.target_words or round(next(iter(aims.values()), DEFAULT_TARGET_WORDS))
        ceiling = min(ceiling, hard)
        is_range = 0 < floor <= ceiling < math.inf
        if not spec.target_words and (floor and not aims or not floor <= target_words <= ceiling):
            between = low + (ceiling - low) * 0.4 if is_range else low * 1.1 or ceiling * 0.9
            target_words = round(min(between, ceiling))
        min_words, max_words = calculate_word_tolerance(target_words, spec.word_tolerance_percent)
        if not spec.target_words and is_range:
            min_words, max_words = floor, round(ceiling)

    about = max(spec.word_tolerance_percent, 10) / 100 + aim_margin
    other_aims = [text for text, aim in aims.items() if abs(target_words - aim) > aim * about]
    min_words, max_words = max(min_words, floor), min(max_words, hard)
    contradiction = ""
    if floor > hard or not floor <= target_words <= stated_max:
        said = " and ".join(f'"{text}"' for text in dict.fromkeys(limit.text for limit in stated))
        contradiction = f"the assignment says {said}, but " + (
            f"allows at most {hard} words" if floor > hard else f"its length is set to {target_words} words")
        contradiction += ". Change one of them" + (
            f", or length_constraints.words_per_page if a page does not have {words_per_page:g} words"
            if any(limit.unit == "pages" for limit in stated) else "")
    elif source == "words" and not spec.target_words and any(
            abs(aim - other) > other * about for aim in aims.values() for other in aims.values()):
        said = " and ".join(f'"{text}"' for text in aims)
        contradiction = (
            f"the assignment names different lengths: {said}. Set target_words to the one that counts")
    elif min_words > max_words:
        contradiction = (
            "length_constraints produce a contradictory range: the resolved minimum "
            f"({min_words} words) exceeds the resolved maximum ({max_words} words).")

    return ResolvedLengthBounds(
        target_words=min(target_words, max_words),
        min_words=min_words,
        max_words=max_words,
        hard_max_words=None if hard == math.inf else hard,
        source=source,
        stated=list(dict.fromkeys(limit.text for limit in stated)),
        contradiction=contradiction,
        other_aims=other_aims,
    )


def evaluate_word_count_bounds(
    actual_words: int,
    min_words: int,
    max_words: int,
    target_words: int,
    hard_max_words: int | None = None,
) -> tuple[str, str]:
    """Evaluates whether actual word count is within externally supplied bounds.

    Against bounds already resolved elsewhere (e.g. via resolve_length_bounds
    or a caller-supplied target_words/max_words pair), rather than
    recomputing symmetric tolerance bounds internally.

    hard_max_words is optional and distinguishes an absolute, non-negotiable
    ceiling from the soft target ceiling represented by max_words:

    - hard_max_words is None: legacy two-tier PASS/TOO_SHORT/TOO_LONG
      semantics, unchanged for callers that only ever had a single ceiling
      (e.g. the general howl pipeline's word-tolerance-only length hook).
    - hard_max_words is set: three-tier semantics distinguishing a soft
      target miss from a genuine hard-limit breach. Exceeding max_words
      while still at or under hard_max_words returns TARGET_MISS (a
      preference miss -- warrants tightening, not automatic rejection).
      Only exceeding hard_max_words returns HARD_LIMIT_FAILURE.
    """
    if actual_words < min_words:
        return (
            "TOO_SHORT",
            (
                f"Body word count ({actual_words}) is below the minimum allowed "
                f"({min_words} words; target: {target_words})."
            ),
        )
    if hard_max_words is None:
        if actual_words > max_words:
            return (
                "TOO_LONG",
                (
                    f"Body word count ({actual_words}) exceeds the maximum allowed "
                    f"({max_words} words; target: {target_words})."
                ),
            )
    else:
        if actual_words > hard_max_words:
            return (
                "HARD_LIMIT_FAILURE",
                (
                    f"Body word count ({actual_words}) exceeds the hard maximum "
                    f"({hard_max_words} words; target: {target_words})."
                ),
            )
        if actual_words > max_words:
            return (
                "TARGET_MISS",
                (
                    f"Body word count ({actual_words}) exceeds the preferred target "
                    f"ceiling ({max_words} words) but is within the hard maximum "
                    f"({hard_max_words} words; target: {target_words})."
                ),
            )
    return (
        "PASS",
        (
            f"Body word count ({actual_words}) is within the acceptable range "
            f"({min_words}–{max_words} words; target: {target_words})."
        ),
    )
