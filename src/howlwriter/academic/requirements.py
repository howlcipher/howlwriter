"""Classifies free-text assignment requirements and routes each kind to the
validator actually suited to check it, instead of forcing every requirement
through coverage.py's content-word-overlap checker.

spec.requirements is a flat list of natural-language texts. One can hold
several sentences, and stated_rules.py says for each what it is. Some are
positive content asks ("include tools and defensive telemetry") that
coverage.py's word-overlap matcher is well suited to verify. Others are
prohibitions ("do not invent identifiers"), length/scope asks ("maximum 10
pages"), or style asks ("keep concise") that structurally cannot score well
under word overlap even when the document fully complies -- overlap can only
confirm content words appeared somewhere, not that a prohibition was
honored or that prose is in fact concise. Running those through coverage.py
anyway produces a misleading "N/M requirements covered" figure.

This module does NOT build a general requirements engine: classification is
a small, deterministic dispatch over fixed buckets. Rules about length, sources
and citing are read by stated_rules.py and scored against the paper's own
numbers. Two kinds of prohibition are validated, invented identifiers and
invented sources, and style uses the redundancy findings. Any other
prohibition, any limit that stated_rules.py cannot read and any other rule
about the writing, such as its tone or the look of the paper, is named in the
report as not checked, rather than silently mis-scored.
"""

from __future__ import annotations

from dataclasses import dataclass, field
import re
from typing import Literal

from howlwriter.academic.coverage import CoverageResult, RequirementResult
from howlwriter.academic.identifiers import identifier_kinds_present
from howlwriter.academic.outline_bridge import author_content
from howlwriter.academic.stated_rules import (
    asks_for_content,
    content_of,
    forbids,
    says_how_to_cite,
    says_how_to_write,
    says_more_than_it_checks,
    split_rules,
    split_what_is_forbidden,
    stated_limits,
)
from howlwriter.domain.document import Document
from howlwriter.domain.serialization import DataClassSerializationMixin

RequirementKind = Literal[
    "positive", "prohibition", "length", "sources", "citation", "style", "unchecked"]

# A number that no word of the text can show: a limit that stated_rules.py did not read, because it is
# about a part of the paper ("The introduction must be at least 200 words"), or a count of something other
# than topics ("at most two quotations"). "Two sources of error" are a topic.
_NUMBER = r"(?:\d+|one|two|three|four|five|six|seven|eight|nine|ten)"
_OTHER_LIMIT_RE = re.compile(
    rf"\b(?:word|page) (?:limit|count)\b|\b{_NUMBER}[ -]+(?:[a-z-]+,? ){{0,3}}(?:"
    r"(?:pages?|words?|paragraphs?|sentences?|quot(?:es?|ations?)|examples?|(?:sub)?headings?|classmates?|"
    r"peers|footnotes?|slides?)\b|"
    r"(?:sources?|citations?|references?|articles?|figures?|tables?|charts?|graphs?|images?|diagrams?|"
    r"visuals?|sections?|questions?)\b(?! of\b))|\bpages? \d|"
    r"\b(?:at least|at most|maximum|minimum|no more than|no fewer than)\b.*"
    r"(?:\b(?:characters?|days?|drafts?|hours?|minutes?|once|times|twice|weeks?)\b|%|\bpercent\b)",
    re.IGNORECASE,
)
_STYLE_RE = re.compile(
    r"\b(?:concise(?:ly|ness)?|elaborat\w*|padding|redundan\w*|brief|succinct)\b",
    re.IGNORECASE,
)
#: Of what is forbidden, only this is looked for: a repetition in the paper.
_REPETITION_RE = re.compile(r"\b(?:elaborat\w*|padding|redundan\w*|repeat\w*|repetiti\w*)\b", re.IGNORECASE)


def classify_requirement(text: str) -> RequirementKind:
    """Deterministically classifies a single requirement sentence.

    A limit for the length or the sources comes first, because its words can also be a prohibition ("Do not
    exceed 10 pages"), then a rule about citing. "Explain ..." asks for content, whatever else its words are.
    A sentence that no other kind fits is content, too.
    """
    if limits := stated_limits(text):
        return "length" if any(limit.unit in ("words", "pages") for limit in limits) else "sources"
    if says_how_to_cite(text):
        return "citation"
    if forbids(text):
        return "style" if _REPETITION_RE.search(text) else "prohibition"
    if _STYLE_RE.search(text) and not asks_for_content(text):
        return "style"
    # "Describe three causes in two pages" asks for the causes, and only the number of pages is not checked.
    return "unchecked" if says_how_to_write(text) or _OTHER_LIMIT_RE.search(content_of(text)) else "positive"


@dataclass
class RequirementClassification(DataClassSerializationMixin):
    positive: list[str] = field(default_factory=list)
    prohibition: list[str] = field(default_factory=list)
    length: list[str] = field(default_factory=list)
    sources: list[str] = field(default_factory=list)
    citation: list[str] = field(default_factory=list)
    style: list[str] = field(default_factory=list)
    unchecked: list[str] = field(default_factory=list)


def classify_requirements(requirements: list[str]) -> RequirementClassification:
    """Sorts the requirements. A rule for the whole paper and a prohibition are taken out of a longer text."""
    result = RequirementClassification()
    for text in requirements:
        if author_content(text):
            result.positive.append(text)
            continue
        rules, rest, unused_limits = split_rules(text)
        for part in [*rules, *(split_what_is_forbidden(rest) if rest.strip() else [])]:
            kind = classify_requirement(part)
            getattr(result, kind).append(part)
            if kind in ("positive", "length", "sources", "citation") and says_more_than_it_checks(part):
                result.unchecked.append(part)
        result.unchecked += unused_limits
    return result


_IDENTIFIER_FABRICATION_RE = re.compile(
    r"\b(?:invent|fabricat\w*)\b.{0,80}\bidentifier", re.IGNORECASE | re.DOTALL
)
_IDENTIFIER_FABRICATION_KEYWORDS = (
    "cve",
    "att&ck",
    "event id",
    "finding name",
    "identifier",
)


def is_identifier_fabrication_prohibition(text: str) -> bool:
    """Narrow sub-type check: is this prohibition specifically about not
    inventing technical identifiers? It is validated by
    VerificationSummary.identifier_warnings, since academic/identifiers.py's
    find_ungrounded_identifiers already enforces exactly this. Next to it only
    is_source_fabrication_prohibition is validated. Any other prohibition is
    named in the report as not checked rather than mis-scored.
    """
    if _IDENTIFIER_FABRICATION_RE.search(text):
        return True
    lowered = text.lower()
    return "invent" in lowered and any(k in lowered for k in _IDENTIFIER_FABRICATION_KEYWORDS)


_SOURCE_FABRICATION_RE = re.compile(
    r"\b(?:invent|fabricat\w*|make up|made[- ]up|hallucinat\w*)\b.{0,40}"
    r"\b(?:sources?|references?|citations?)\b",
    re.IGNORECASE | re.DOTALL,
)


def is_source_fabrication_prohibition(text: str) -> bool:
    """Whether the sentence forbids invented sources. A citation that fits no collected source breaks it."""
    return bool(_SOURCE_FABRICATION_RE.search(text))


# Phrases that indicate a positive requirement specifically wants precise
# identifiers (not just topic/category names) of a given
# academic.identifiers._IDENTIFIER_PATTERNS kind.
_IDENTIFIER_KIND_HINTS: dict[str, str] = {
    "technique id": "mitre_attack_technique",
    "technique ids": "mitre_attack_technique",
    "cve id": "cve",
    "cve ids": "cve",
    "cve number": "cve",
    "cve numbers": "cve",
    "event id": "windows_event_id",
    "event ids": "windows_event_id",
    "finding name": "cloud_finding_name",
    "finding names": "cloud_finding_name",
}


def _required_identifier_kind(requirement_text: str) -> str | None:
    lowered = requirement_text.lower()
    for phrase, kind in _IDENTIFIER_KIND_HINTS.items():
        if phrase in lowered:
            return kind
    return None


def apply_identifier_specificity_overrides(
    coverage: CoverageResult, document: Document, grounding_texts: list[str]
) -> CoverageResult:
    """Downgrades a coverage PASS to FAIL for a positive requirement whose
    text specifically names an identifier kind (e.g. "ATT&CK technique
    IDs") when grounded identifiers of that kind are available in the
    grounding corpus but the document contains none of that kind -- generic
    tactic-name word overlap should not certify "the paper used exact
    technique IDs" when it only used category vocabulary.

    Falls back to the original word-overlap result when no grounded
    identifiers of the required kind exist anywhere in grounding_texts --
    a requirement can't be held to using an identifier that was never
    actually available.
    """
    grounding_kinds: set[str] = set()
    for text in grounding_texts:
        if text:
            grounding_kinds |= identifier_kinds_present(text)
    document_kinds = identifier_kinds_present(document.text)

    new_results: list[RequirementResult] = []
    present_count = 0
    for result in coverage.requirement_results:
        kind = _required_identifier_kind(result.requirement)
        if (
            result.status == "PASS"
            and kind is not None
            and kind in grounding_kinds
            and kind not in document_kinds
        ):
            result = RequirementResult(
                requirement=result.requirement,
                status="FAIL",
                overlap_ratio=result.overlap_ratio,
                reason=(
                    f"Word overlap suggests coverage, but no {kind}-shaped identifier "
                    "was found in the document even though grounded identifiers of "
                    "that kind are available in the sources."
                ),
                kind="identifier_specificity",
            )
        new_results.append(result)
        if result.status == "PASS":
            present_count += 1

    status = "PASS" if present_count == len(new_results) else "FAIL"
    return CoverageResult(
        status=status,
        required_count=coverage.required_count,
        present_count=present_count,
        requirement_results=new_results,
    )
