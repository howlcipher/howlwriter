"""Minimum-sufficient-coverage checking for explicit assignment requirements.

spec.requirements is a free-text checklist that is fed into the WRITER prompt
verbatim but, until this module existed, was never actually verified against
the resulting document -- an assignment could ask for "include tools and
defensive telemetry" and the pipeline would report READY even if the final
draft silently dropped one of those elements during compression.

This deliberately reuses check_outline_conformance()'s spirit (lexical
presence, not semantic understanding) but is coarser than outline matching:
requirements are often full sentences spanning multiple paragraphs (e.g.
"Compare eBPF runtime security against ptrace and LSM hooks"), so matching is
done via content-word overlap against the whole document body rather than
per-heading/per-topic-sentence matching.
"""

from __future__ import annotations

from dataclasses import dataclass, field
import re

from howlwriter.academic.outline_bridge import author_content
from howlwriter.academic.stated_rules import content_of
from howlwriter.domain.document import Document
from howlwriter.domain.serialization import DataClassSerializationMixin

#: A word counts in the singular and in the plural: "policies", "breaches", "analyses".
_ENDINGS = tuple((re.compile(ending), singular) for ending, singular in (
    (r"ies?$", "y"), (r"(?<![isu])s$|(?<=s)is$", ""), (r"(?:(?<=[sxz])|(?<=[cs]h))e$", "")))
_DEFAULT_OVERLAP_THRESHOLD = 0.6
#: Every paper has "what" and "does". Of the words that say something, "VPN" of "Explain what a VPN does",
#: the text needs this share.
_TELLING_THRESHOLD = 0.5
_FUNCTION_WORDS = frozenset("""
    about across after against all also and any are because been before being between both but can could did
    does doing done during each for from had has have her his how into its just may might must not one only
    onto other our out over own per same shall should six some still such ten than that the their them then
    there these they this those through too two under upon use used uses using very via was were what when
    where whether which while who why will with within without would you your
""".split())
#: "Discuss at least three causes": the text has to have the causes, and does not have to count them.
_HOW_MANY = frozenset("least most exactly three four five seven eight nine".split())


@dataclass
class RequirementResult(DataClassSerializationMixin):
    requirement: str
    status: str  # "PASS" | "FAIL"
    overlap_ratio: float = 0.0
    reason: str = ""
    # "content_overlap" (this module's own word-overlap verdict) |
    # "identifier_specificity" (downgraded by
    # academic/requirements.py's apply_identifier_specificity_overrides).
    kind: str = "content_overlap"


@dataclass
class CoverageResult(DataClassSerializationMixin):
    status: str
    required_count: int = 0
    present_count: int = 0
    requirement_results: list[RequirementResult] = field(default_factory=list)


def _singular(word: str) -> str:
    for ending, singular in _ENDINGS:
        word = ending.sub(singular, word)
    return word


def _content_words(text: str, shortest: int = 4) -> set[str]:
    return {_singular(word) for word in re.findall(rf"\b\w{{{shortest},}}\b", text.lower())}


def _telling_words(text: str) -> set[str]:
    """The words that are about the subject, also short ones such as "TLS", "tax" and "AI"."""
    words = set(re.findall(r"\b(?!\d{1,3}\b)\w{3,}\b", text.lower())) - _FUNCTION_WORDS
    short = {word.lower() for word in re.findall(r"\b[A-Z][A-Z\d]\b", text)}
    return {_singular(word) for word in words} | short


def check_requirements_coverage(
    document: Document,
    requirements: list[str],
    overlap_threshold: float = _DEFAULT_OVERLAP_THRESHOLD,
) -> CoverageResult:
    """Checks whether each explicit assignment requirement is represented
    somewhere in the document body, via content-word overlap.

    This is intentionally not a semantic matcher -- it is the same fidelity
    bar as check_outline_conformance()'s topic-sentence matching, just
    applied against the whole body instead of per-paragraph.
    """
    if not requirements:
        return CoverageResult(status="PASS", required_count=0, present_count=0)

    # A text with "bay" has the "bays" of the assignment.
    body_words, telling_body_words = _content_words(document.text, shortest=3), _telling_words(document.text)

    results: list[RequirementResult] = []
    present_count = 0
    for requirement in requirements:
        content = author_content(requirement) or content_of(requirement)
        req_words, telling_words = _content_words(content) - _HOW_MANY, _telling_words(content) - _HOW_MANY
        if not req_words and not telling_words:
            # A requirement with no meaningful content words (e.g. pure
            # punctuation) cannot be meaningfully checked; treat it as
            # trivially satisfied rather than always failing it.
            results.append(
                RequirementResult(
                    requirement=requirement,
                    status="PASS",
                    overlap_ratio=1.0,
                    reason="No checkable content words in requirement text.",
                )
            )
            present_count += 1
            continue

        overlap = len(req_words & body_words) / len(req_words) if req_words else 1.0
        telling = len(telling_words & telling_body_words) / len(telling_words) if telling_words else 1.0
        if telling < _TELLING_THRESHOLD:
            overlap = min(overlap, telling)
        if overlap >= overlap_threshold:
            results.append(
                RequirementResult(
                    requirement=requirement,
                    status="PASS",
                    overlap_ratio=round(overlap, 3),
                    reason="Sufficient content-word overlap with document body.",
                )
            )
            present_count += 1
        else:
            results.append(
                RequirementResult(
                    requirement=requirement,
                    status="FAIL",
                    overlap_ratio=round(overlap, 3),
                    reason="Requirement not clearly represented in the document body.",
                )
            )

    status = "PASS" if present_count == len(requirements) else "FAIL"
    return CoverageResult(
        status=status,
        required_count=len(requirements),
        present_count=present_count,
        requirement_results=results,
    )
