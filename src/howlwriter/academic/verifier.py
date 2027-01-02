"""Academic claim verification, quotation integrity, and provenance graph creation."""

from __future__ import annotations

from dataclasses import dataclass, field
import re
from typing import Any

from howlwriter.academic.attack import validate_attack_mapping
from howlwriter.academic.citations import cited_sources_finder
from howlwriter.academic.freshness import (
    FreshnessFinding,
    FreshnessSeverity,
    evaluate_source_freshness_for_claim,
)
from howlwriter.academic.grounding import ClaimReview, Library, find_gap
from howlwriter.academic.statements import NOT_COMPARED, Statement, find_statements
from howlwriter.academic.identifiers import find_ungrounded_identifiers
from howlwriter.academic.telemetry import find_telemetry_mismatches_in_text
from howlwriter.domain.claim import Claim, ClaimTemporalContext, ClaimType, VerificationStatus
from howlwriter.domain.document import Document
from howlwriter.domain.provenance import ProvenanceGraph
from howlwriter.domain.serialization import DataClassSerializationMixin
from howlwriter.domain.source import (
    DEPTH_ABSTRACT,
    DEPTH_FULL_TEXT,
    DEPTH_METADATA_ONLY,
    DEPTH_PARTIAL_TEXT,
    DEPTH_UNAVAILABLE,
    RELEVANCE_DIRECT,
    RELEVANCE_SUPPORTING,
    Evidence,
    Source,
)
from howlwriter.facts.extraction import HeuristicClaimExtractor

_PAGE_NUMBER_RE = re.compile(r"\b(?:p\.|pp\.|page|pages)\s*\d+\b", re.IGNORECASE)


@dataclass
class VerificationSummary(DataClassSerializationMixin):
    total_claims: int = 0
    supported_claims: int = 0
    partially_supported_claims: int = 0
    unsupported_claims: int = 0
    contradicted_claims: int = 0
    opinion_or_inference_claims: int = 0
    quotation_claims: int = 0
    quotation_warnings: list[str] = field(default_factory=list)
    identifier_warnings: list[str] = field(default_factory=list)
    freshness_findings: list[FreshnessFinding] = field(default_factory=list)
    freshness_warnings: list[str] = field(default_factory=list)
    source_integrity_findings: list[Any] = field(default_factory=list)
    source_integrity_warnings: list[str] = field(default_factory=list)
    status: str = "PASS"  # "PASS" | "NEEDS_REVIEW" | "BLOCKED" | "REJECTED"
    #: None when only the rules compared the claims with their sources.
    model_review: ClaimReview | None = None
    #: The sentences that are no claim of the above: no number, no citation, no "according to".
    statements: list[Statement] = field(default_factory=list)

    def statements_with(self, *results: str) -> list[Statement]:
        return [statement for statement in self.statements if statement.result in results]

    @property
    def not_compared(self) -> list[Statement]:
        return self.statements_with(NOT_COMPARED)

    def count_claims(self, graph: ProvenanceGraph) -> None:
        """Count again after a review withdrew support."""
        found = [claim.verification_status for claim in graph.claims.values()]
        self.supported_claims = found.count(VerificationStatus.SUPPORTED)
        self.partially_supported_claims = found.count(VerificationStatus.PARTIALLY_SUPPORTED)
        self.unsupported_claims = found.count(VerificationStatus.UNSUPPORTED)
        self.contradicted_claims = found.count(VerificationStatus.CONTRADICTED)
        if self.status == "PASS" and self.supported_claims + self.opinion_or_inference_claims < self.total_claims:
            self.status = "NEEDS_REVIEW"

    @classmethod
    def from_dict(cls, data: dict) -> VerificationSummary:
        data = dict(data)
        if "freshness_findings" in data and isinstance(data["freshness_findings"], list):
            data["freshness_findings"] = [
                FreshnessFinding.from_dict(f) if isinstance(f, dict) else f
                for f in data["freshness_findings"]
            ]
        if isinstance(data.get("model_review"), dict):
            data["model_review"] = ClaimReview(**data["model_review"])
        data["statements"] = [Statement.from_dict(one) if isinstance(one, dict) else one
                              for one in data.get("statements") or []]
        return super().from_dict(data)


# Markers that tend to escalate a claim beyond the evidence in a source.
# These are conservative, deterministic heuristics for common overreaches.
_CERTAINTY_ESC_MARKERS = frozenset({
    "will", "must", "always", "never", "all", "every", "entirely",
    "universally", "proves", "proven", "definitely", "certainly",
})
_CAUSAL_ESC_MARKERS = (
    "causes", "caused", "causing", "causation", "leads to",
    "resulted in", "produces", "produced",
)
_CORRELATIONAL_MARKERS = (
    "associated with", "correlated with", "correlation", "linked to",
    "related to", "connected to",
)
_LIVE_OBSERVATION = re.compile(
    r"(?<!not )(?<!never )\b(?:observed|confirmed|verified)\s+(?:in\s+)?(?:the\s+)?live\b"
    r"|\blive\s+(?:[\w-]+\s+){1,4}(?:was|were)\s+(?:observed|confirmed|verified)\b"
)
_SCOPE_ESC_MARKERS = frozenset({
    "all", "every", "always", "never", "none", "entire", "universal",
    "across all", "in every",
})


def _source_has_causal_language(source_text: str) -> bool:
    lowered = source_text.lower()
    return any(_has_marker(lowered, m) for m in _CAUSAL_ESC_MARKERS)


def _has_marker(text: str, marker: str) -> bool:
    """Word- or phrase-boundary match for an escalation marker."""
    return bool(re.search(rf"\b{re.escape(marker)}\b", text))


def _claim_escalates_evidence(claim: Claim, source_text: str) -> bool:
    """True if the claim uses stronger language than the retrieved source."""
    claim_lower = claim.text.lower()
    source_lower = source_text.lower()

    # Lexical overlap with an example or plan cannot establish a live result.
    if _LIVE_OBSERVATION.search(claim_lower):
        subject = re.sub(r"\b(?:live|observed|confirmed|verified)\b", "", claim_lower)
        passage = _best_snippet(subject, source_lower)
        if not _LIVE_OBSERVATION.search(passage):
            return True

    # Certainty escalation
    for marker in _CERTAINTY_ESC_MARKERS:
        if _has_marker(claim_lower, marker) and not _has_marker(source_lower, marker):
            return True

    # Scope expansion
    for marker in _SCOPE_ESC_MARKERS:
        if _has_marker(claim_lower, marker) and not _has_marker(source_lower, marker):
            return True

    # Correlation -> causation
    if any(_has_marker(claim_lower, m) for m in _CAUSAL_ESC_MARKERS):
        if not _source_has_causal_language(source_text):
            # If the source only uses correlational language, the claim may not
            # infer causation.
            if any(_has_marker(source_lower, m) for m in _CORRELATIONAL_MARKERS):
                return True

    return False


_PERCENTAGE = re.compile(
    r"(\d*\.?\d+)\s*(?:%|percent\b|percentage points?\b)", re.IGNORECASE
)
_THOUSANDS = re.compile(r"(?<=\d),(?=\d{3}\b)")
_ANY_NUMBER = re.compile(r"\d*\.?\d+")


def _percentages(text: str) -> list[float]:
    """Every value in the text written as a percentage."""
    cleaned = _THOUSANDS.sub("", text)
    values = []
    for match in _PERCENTAGE.finditer(cleaned):
        try:
            values.append(float(match.group(1)))
        except ValueError:
            continue
    return values


def _rounds_to(candidate: float, claimed: str) -> bool:
    """Does the candidate round to the claimed figure at its own precision?

    Papers round: a source reporting 41.2% supports a claim of 41%. Comparing
    the strings rejected that, so the tolerance is taken from how precisely the
    claim was stated.
    """
    decimals = len(claimed.split(".")[1]) if "." in claimed else 0
    return abs(candidate - float(claimed)) <= 0.5 * (10 ** -decimals)


def _claim_asserts_ungrounded_quantity(claim: Claim, source_text: str) -> bool:
    """True if the claim states a percentage the source does not report.

    Claims are matched to sources by shared vocabulary, so a sentence about the
    right subject matter matches a source whether or not the source contains
    the figure it reports. A fabricated statistic therefore inherited the
    source's authority: "mTLS cut insider breaches 41 percent (Author, 2026)"
    was marked SUPPORTED against an abstract holding no such number. A figure
    is the whole substance of a statistical claim, so if the evidence does not
    report it, the claim is not supported by it.

    The claimed figure is matched against percentages in the source, or against
    its decimal equivalent (a source reporting 0.05 supports a claim of 5%).
    Matching bare numbers instead let a reference marker like "[41]" or a
    "Section 4.1" heading stand in for a statistic that was never measured.

    Scope: percentages only. Fabricated counts, currencies, durations and
    multipliers are not covered here -- checking every number would reject
    claims for years, page counts and sample sizes -- so this narrows the gap
    rather than closing it.
    """
    cleaned_claim = _THOUSANDS.sub("", claim.text)
    claimed = [m.group(1) for m in _PERCENTAGE.finditer(cleaned_claim)]
    if not claimed:
        return False

    source_percentages = _percentages(source_text)
    # A source stating a rate as a decimal ("0.05") reports the same fact as a
    # claim stating it as a percentage ("5%").
    cleaned_source = _THOUSANDS.sub("", source_text)
    decimal_equivalents = []
    for token in _ANY_NUMBER.findall(cleaned_source):
        try:
            value = float(token)
        except ValueError:
            continue
        if 0 < value < 1:
            decimal_equivalents.append(value * 100)

    candidates = source_percentages + decimal_equivalents
    return any(
        not any(_rounds_to(candidate, value) for candidate in candidates)
        for value in claimed
    )


_INCREASE_MARKERS = (
    "increase", "increased", "increases", "rose", "rise", "risen", "grew",
    "grow", "growth", "gain", "gained", "higher", "boost", "boosted",
    "up", "more", "greater", "accelerated", "surge", "surged",
    "gains", "rising", "growing", "increasing",
)
_DECREASE_MARKERS = (
    "decrease", "decreased", "decreases", "reduce", "reduced", "reduction",
    "drop", "dropped", "fell", "fall", "decline", "declined", "lower",
    "cut", "fewer", "less", "slowed", "shrank", "down",
    "loss", "losses", "lost", "fall", "falling", "dropping", "reducing",
)
# Nouns that name a metric as often as they name a movement: "packet loss
# increased" is a rise in loss, not a fall. When a clause also carries a verb
# form, the verb decides and these are treated as part of the metric's name,
# because a clause carrying both read as self-contradictory and switched the
# whole check off.
_AMBIGUOUS_METRIC_NOUNS = frozenset({
    "loss", "losses", "gain", "gains", "growth", "drop", "cut", "decline",
    "increase", "decrease", "reduction", "rise", "surge", "fall",
    # Comparatives are quantifying, not reporting a movement: "no less than a
    # 15% increase" is a rise. Treating them as strong markers made that
    # clause read as a fall.
    "more", "less", "fewer", "greater", "lower", "higher", "up", "down",
})
_SENTENCE_SPLIT = re.compile(r"(?<=[.!?])\s+")
_PARENTHETICAL = re.compile(r"\([^()]*\)")
# Clauses inside one sentence can report different metrics moving different
# ways: "Latency fell by 10% and throughput grew by 20%."
_CLAUSE_SPLIT = re.compile(
    r"\s+(?:and|but|while|whereas|although|though)\s+|[;,]\s+"
)
# Only a negation sitting immediately before a direction word reverses it:
# "did not increase" is not a rise. The window is one token on purpose.
# Widening it to three turned litotes ("a not insignificant increase of 15%")
# and quantifiers ("with no overhead latency fell") into contradictions, and
# only verbal negators are listed because "no" and "none" are usually
# quantifying something other than the verb.
_DIRECTION_NEGATORS = frozenset({
    "not", "never", "cannot", "cant", "dont", "doesnt", "didnt",
    "isnt", "arent", "wasnt", "werent", "wont",
})
# "not only fell" is an emphasis idiom, not a negation of the verb.
_NEGATION_IDIOM_FOLLOWERS = frozenset({"only", "just", "merely", "solely"})
# A direction noun can itself be the subject of a passive prevention verb:
# "a 15% increase was prevented" denies the increase it names. Keeping the
# auxiliary window to one token avoids treating active or unrelated prevention
# framing as a reversal.
_PASSIVE_PREVENTER_AUXILIARIES = frozenset({"was", "were", "been", "be", "is", "are"})
_PASSIVE_PREVENTERS = frozenset({"prevented", "avoided", "blocked", "stopped"})
_DIRECTION_TOKEN = re.compile(r"[A-Za-z']+")


_SUBJECT_STOPWORDS = frozenset({
    "a", "an", "the", "of", "in", "on", "at", "by", "to", "for", "with",
    "and", "or", "but", "that", "this", "these", "those", "it", "its",
    "was", "were", "is", "are", "be", "been", "being", "has", "have", "had",
    "did", "does", "do", "we", "our", "they", "their", "percent", "percentage",
    "points", "point", "observed", "reported", "found", "showed", "study",
    "results", "result", "analysis", "there", "which", "who", "when",
    # Reporting verbs are not the metric. Without these the head noun of
    # "the fund recorded a 15% gain" was "recorded", which matched nothing.
    "recorded", "suffered", "saw", "experienced", "posted", "measured",
    "achieved", "exhibited", "produced", "yielded", "registered", "noted",
})


def _stem(word: str) -> str:
    """Fold a plural onto its singular so "latencies" matches "latency"."""
    if word.endswith("ies") and len(word) > 4:
        return word[:-3] + "y"
    if word.endswith("ses") or word.endswith("xes") or word.endswith("ches"):
        return word[:-2]
    if word.endswith("s") and not word.endswith("ss") and len(word) > 3:
        return word[:-1]
    return word


def _clause_direction_and_subject(
    text: str,
) -> tuple[str | None, tuple[str, frozenset[str], frozenset[str]]]:
    """Which way a clause says a quantity moved, and what it says moved.

    The subject is the head noun standing before the direction word -- the
    last thing named before the verb. That is what distinguishes "Latency fell by 15%" from "throughput grew by 15%"
    in one sentence: trailing boilerplate is shared between them, so only the
    words leading up to the verb identify the metric.

    Direction is "up", "down", or None when the clause carries neither or
    both. Ambiguous words are left out on purpose: "improved latency" means
    down while "improved throughput" means up, so treating either as
    directional would invent a disagreement.

    Parentheticals are dropped first. Direction belongs to the prose, and an
    author named Rose in "(Rose, 2024)" otherwise reads as the verb "rose".

    A negation immediately before the direction word flips it: "Deployment
    velocity did not increase by 15%" otherwise read as a rise and agreed with
    a source reporting one. A direction noun subject to a passive preventer
    also flips: "a 15% increase was prevented" denies that rise. This only
    applies when no explicit directional verb governs the clause, preserving
    "avoided deadlock by increasing timeouts by 15%" and ordinary directional
    verbs followed by unrelated prevention framing.
    """
    lowered = _PARENTHETICAL.sub(" ", text).lower()
    tokens = [t.replace("'", "") for t in _DIRECTION_TOKEN.findall(lowered)]

    has_verb_form = any(
        (t in _INCREASE_MARKERS or t in _DECREASE_MARKERS)
        and t not in _AMBIGUOUS_METRIC_NOUNS
        for t in tokens
    )

    up = False
    down = False
    first_marker: int | None = None
    for index, token in enumerate(tokens):
        if has_verb_form and token in _AMBIGUOUS_METRIC_NOUNS:
            continue
        if token in _INCREASE_MARKERS:
            polarity = "up"
        elif token in _DECREASE_MARKERS:
            polarity = "down"
        else:
            continue
        if first_marker is None:
            first_marker = index

        previous = tokens[index - 1] if index else ""
        negated = previous in _DIRECTION_NEGATORS and not (
            previous == "not"
            and index + 1 < len(tokens)
            and tokens[index + 1] in _NEGATION_IDIOM_FOLLOWERS
        )
        passively_prevented = (
            not has_verb_form
            and token in _AMBIGUOUS_METRIC_NOUNS
            and any(
                tokens[i] in _PASSIVE_PREVENTER_AUXILIARIES
                and tokens[i + 1] in _PASSIVE_PREVENTERS
                for i in range(index + 1, len(tokens) - 1)
            )
        )
        if negated or passively_prevented:
            polarity = "down" if polarity == "up" else "up"

        if polarity == "up":
            up = True
        else:
            down = True

    if up == down:
        return None, ("", frozenset(), frozenset())

    marker_index = first_marker if first_marker is not None else 0

    def content(words: list[str]) -> list[str]:
        return [
            t
            for t in words
            if t not in _SUBJECT_STOPWORDS
            and t not in _DIRECTION_NEGATORS
            and len(t) > 2
        ]

    # The metric is the noun closest to the percentage. For active clauses it
    # is the last content word before the value preposition; for intransitive
    # or passive clauses it falls back to the leading head or the first word
    # after the percentage. Stopwords and boilerplate after the percentage are
    # intentionally kept out of the head, so shared context ("across clusters")
    # does not ground a claim by itself.
    trailing_tokens = tokens[marker_index + 1:]
    value_prep_index = None
    for i, t in enumerate(trailing_tokens):
        if t in ("by", "of", "to"):
            value_prep_index = i
            break
    before_value = content(
        trailing_tokens[:value_prep_index]
        if value_prep_index is not None
        else trailing_tokens
    )
    leading = content(tokens[:marker_index])
    leading_stems = [_stem(t) for t in leading]
    trailing_stems = [_stem(t) for t in before_value]
    if trailing_stems:
        # Active: "reduced lateral movement by 41%" -> metric is "incidents".
        head = trailing_stems[-1]
    elif leading_stems:
        # Intransitive: "throughput grew by 15%" -> metric is "throughput".
        head = leading_stems[-1]
    else:
        # Passive: "an increase of 15% in latency" -> metric is "latency".
        after_value = trailing_tokens[value_prep_index + 1:] if value_prep_index is not None else trailing_tokens
        passive_metric = [
            t
            for t in after_value
            if t not in ("percent", "percentage")
            and t not in _SUBJECT_STOPWORDS
            and t not in _DIRECTION_NEGATORS
            and len(t) > 2
        ]
        if not passive_metric:
            return ("up" if up else "down"), ("", frozenset(), frozenset())
        head = _stem(passive_metric[0])
        trailing_stems = [head]
    all_words = frozenset(leading_stems + trailing_stems)
    subject = (head, all_words, frozenset(trailing_stems))
    return ("up" if up else "down"), subject


def _direction_of(text: str) -> str | None:
    """Direction alone, for callers that do not care what moved."""
    return _clause_direction_and_subject(text)[0]


def _directed_figures(
    text: str,
) -> list[tuple[float, str, tuple[str, frozenset[str], frozenset[str]]]]:
    """Each percentage paired with the way its clause moved and what moved.

    Pairing per clause is what lets a single sentence report two metrics
    moving opposite ways. Carrying the subject is what keeps them apart: with
    direction alone, "Latency fell by 15% while throughput grew by 15%" agreed
    with a claim that latency grew, because the claim's figure found an
    agreeing clause belonging to the other metric.
    """
    figures: list[tuple[float, str, tuple[str, frozenset[str], frozenset[str]]]] = []
    for sentence in _SENTENCE_SPLIT.split(text):
        for clause in _CLAUSE_SPLIT.split(sentence):
            direction, subject = _clause_direction_and_subject(clause)
            if direction is None:
                continue
            for value in _percentages(clause):
                figures.append((value, direction, subject))
    return figures


def _claim_reverses_source_direction(claim: Claim, source_text: str) -> bool:
    """True if the claim moves a figure the opposite way from its source.

    The figure and the subject matter can both match while the claim says the
    opposite of what was found: a source reporting that enforcement increased
    deployment velocity 15% supported a claim that it decreased it 15%. The
    citation resolves, the number checks out, and the sentence asserts the
    reverse of the evidence.

    Each figure is compared against the clauses reporting that same figure, so
    a source can report two metrics moving opposite ways and support a claim
    about either. A claim is only reversed when nothing reporting its figure
    agrees and something contradicts it.
    """
    claimed = _directed_figures(claim.text)
    if not claimed:
        return False
    source_figures = _directed_figures(source_text)
    if not source_figures:
        return False

    for value, claim_direction, claim_subject in claimed:
        agrees = False
        contradicts = False
        for source_value, source_direction, source_subject in source_figures:
            if not _rounds_to(source_value, f"{value:g}"):
                continue
            # Only clauses about the same thing can agree or disagree. Where
            # neither names a subject, fall back to comparing on the figure
            # alone rather than losing the check entirely.
            claim_head, claim_words, _ = claim_subject
            source_head, source_words, _ = source_subject
            if claim_head and source_head:
                # Head nouns settle it, but a postmodified phrasing moves the
                # head: "latency for requests" heads on "requests" while
                # "request latency" heads on "latency". Accepting either head
                # naming the other clause keeps those together, without the
                # shared-modifier false positives that matching every word
                # produced.
                if not (
                    claim_head == source_head
                    or claim_head in source_words
                    or source_head in claim_words
                ):
                    continue
            if source_direction == claim_direction:
                agrees = True
            else:
                contradicts = True
        if contradicts and not agrees:
            return True
    return False


def _claim_subject_grounded_in_source(claim: Claim, source_text: str) -> bool:
    """Does the source explicitly discuss the metric a directed claim reports?

    If the source has no directed figures (e.g. simple percentage statements),
    we fall back to the existing quantity and keyword checks. Otherwise the
    source must name a metric that also appears in the claim text, with the
    same figure.
    """
    source_figures = _directed_figures(source_text)
    if not source_figures:
        return True
    claim_values = _percentages(claim.text)
    if not claim_values:
        return True
    claim_words = {
        _stem(t)
        for t in re.findall(r"\b\w{4,}\b", claim.text.lower())
        if t not in _SUBJECT_STOPWORDS
    }
    for source_value, _source_direction, (source_head, _source_words, source_trailing) in source_figures:
        if not source_head:
            continue
        if not any(_rounds_to(source_value, f"{v:g}") for v in claim_values):
            continue
        relevant = {source_head} | source_trailing
        if any(w in claim_words for w in relevant):
            return True
    return False


def _best_snippet(claim_text: str, source_text: str) -> str:
    """The sentence of the source that comes closest to the claim.

    The snippet is the record of what a claim rests on, so handing every claim
    the opening 200 characters of the abstract made the provenance graph say
    the same thing about all of them -- and for most, the quoted text did not
    mention the claim's subject at all. Picking the sentence with the most
    words in common keeps the evidence pointed at the passage that actually
    bears on the claim.
    """
    if not source_text:
        return ""
    sentences = [s.strip() for s in _SENTENCE_SPLIT.split(source_text) if s.strip()]
    if not sentences:
        return source_text[:200]

    claim_words = set(re.findall(r"\b\w{4,}\b", claim_text.lower()))
    if not claim_words:
        return sentences[0][:200]

    best = max(
        sentences,
        key=lambda sentence: len(
            claim_words & set(re.findall(r"\b\w{4,}\b", sentence.lower()))
        ),
    )
    return best[:300]


def _source_can_support(source: Source) -> bool:
    """A source may support a substantive factual claim only if it is relevant
    and has some real retrieved text (not metadata only)."""
    if not source.is_substantive_evidence:
        return False
    if source.relevance not in (RELEVANCE_DIRECT, RELEVANCE_SUPPORTING):
        return False
    return True


class AcademicVerifier:
    """Verifies claims against retrieved sources and generates a connected ProvenanceGraph."""

    def __init__(self, extractor: HeuristicClaimExtractor | None = None) -> None:
        self.extractor = extractor or HeuristicClaimExtractor()

    def build_provenance_and_verify(
        self,
        document: Document,
        sources: list[Source],
        stated_claims: list[dict] | None = None,
        additional_grounding_texts: list[str] | None = None,
        spec: Any | None = None,
    ) -> tuple[ProvenanceGraph, VerificationSummary]:
        """Extracts claims from paper, cross-references with sources, and verifies evidence.

        additional_grounding_texts widens the identifier-grounding corpus
        beyond the sources' retrieved_text (e.g. the assignment's own
        topic/requirements text), so an identifier the assignment itself
        legitimately names is never flagged as ungrounded.
        """
        graph = ProvenanceGraph()
        for s in sources:
            graph.add_source(s)

        # 1. Extract claims heuristically
        extracted = self.extractor.extract(document)
        claim_map: dict[str, Claim] = {}

        for c in extracted:
            claim_map[c.id] = c

        # 2. Add writer-stated claims if provided
        if stated_claims:
            for idx, sc in enumerate(stated_claims, start=len(claim_map) + 1):
                cid = f"C{idx:03d}"
                text = str(sc.get("claim") or "")
                if text and cid not in claim_map:
                    t_ctx = sc.get("temporal_context")
                    if t_ctx and isinstance(t_ctx, str):
                        try:
                            t_ctx = ClaimTemporalContext(t_ctx)
                        except ValueError:
                            t_ctx = ClaimTemporalContext.UNKNOWN
                    elif isinstance(t_ctx, ClaimTemporalContext):
                        pass
                    else:
                        t_ctx = ClaimTemporalContext.UNKNOWN
                    claim_map[cid] = Claim(
                        id=cid,
                        text=text,
                        claim_type=ClaimType.FACTUAL,
                        verification_status=VerificationStatus.UNVERIFIABLE,
                        temporal_context=t_ctx,
                        target_version=sc.get("target_version"),
                        target_family=sc.get("target_family"),
                        intentional_historical_use=bool(sc.get("intentional_historical_use")),
                        historical_use_reason=sc.get("historical_use_reason"),
                    )

        # 3. Check direct quotations
        quotation_warnings: list[str] = []
        quotes = re.findall(r'"([^"\n]{10,250})"', document.body_text)
        for quote_text in quotes:
            # Check if this quote exists verbatim in any source's retrieved text with sufficient depth
            found_in_source = any(
                quote_text.lower() in (s.retrieved_text or "").lower()
                for s in sources
                if s.evidence_depth in (DEPTH_FULL_TEXT, DEPTH_PARTIAL_TEXT, "OTHER")
            )
            if not found_in_source:
                quotation_warnings.append(
                    f'Direct quotation "{quote_text[:60]}..." was not found verbatim in any retrieved source.'
                )

        # 3b. Check unsupported-specificity: precise technical identifiers /
        # figures that are not grounded in any source or additional
        # grounding text (e.g. the assignment's own topic/requirements).
        grounding_texts = [s.retrieved_text or "" for s in sources]
        grounding_texts.extend(additional_grounding_texts or [])
        identifier_findings = find_ungrounded_identifiers(document.body_text, grounding_texts)
        identifier_warnings = [
            f'Ungrounded {f.kind} "{f.identifier}" (context: "{f.context_snippet}") was not found '
            "in any retrieved source or assignment text."
            for f in identifier_findings
        ]

        # Check telemetry source/event misattributions
        telemetry_mismatches = find_telemetry_mismatches_in_text(document.body_text)
        identifier_warnings.extend(telemetry_mismatches)

        # Check deep semantic grounding for any ATT&CK techniques in body
        attack_ids = list(re.findall(r"\bT\d{4}(?:\.\d{3})?\b", document.body_text))
        for t_id in set(attack_ids):
            snippet = ""
            for p in document.body_paragraphs():
                if t_id.lower() in p.raw_text.lower():
                    snippet = p.raw_text
                    break
            val = validate_attack_mapping(
                t_id,
                snippet,
                sources=sources,
                additional_grounding_texts=grounding_texts,
                all_mapped_techniques=attack_ids,
            )
            if not val.is_verified:
                identifier_warnings.append(
                    f'ATT&CK Semantic Grounding failure for "{t_id}": {val.notes}'
                )

        evidence_counter = 1
        supported_count = 0
        partially_supported_count = 0
        unsupported_count = 0
        contradicted_count = 0
        opinion_count = 0
        quote_count = len(quotes)
        freshness_findings: list[FreshnessFinding] = []
        freshness_warnings: list[str] = []

        cited_in = cited_sources_finder(sources)
        library = Library(sources)

        # 4. Verify each claim against source text
        for claim_id, claim in claim_map.items():
            graph.add_claim(claim)
            claim_lower = claim.text.lower()

            # Check if claim is opinion or framing
            if claim.claim_type == ClaimType.OPINION:
                claim.verification_status = VerificationStatus.OPINION
                opinion_count += 1
                continue

            # Look for matching source
            matched_source: Source | None = None
            matched_snippet: str | None = None
            # A citation says which work the claim rests on. That another collected
            # work says it does not make the citation right.
            cited = cited_in(claim.text)
            cited_is_silent = False

            # First check if explicit source ID is attached
            for s in sources:
                if s.id.lower() in claim_lower:
                    matched_source = s
                    break

            # Search source retrieved_text for keyword overlap
            if not matched_source:
                claim_words = set(re.findall(r"\b\w{4,}\b", claim_lower))
                best = (False, 0.0)
                # Without a citation: the source that is about it, not the one that shares most words.
                candidates = cited or library.closest(claim.text)
                for place, s in enumerate(candidates):
                    s_text = (s.retrieved_text or "").lower()
                    if not s_text:
                        continue
                    s_words = set(re.findall(r"\b\w{4,}\b", s_text))
                    overlap = len(claim_words & s_words)
                    if overlap < 3:
                        continue
                    # A source with a passage that says it comes before one with only more of the words.
                    fits = find_gap(claim.text, s.retrieved_text or "", s.title) is None
                    rank = (fits, overlap if cited else len(candidates) - place)
                    if rank > best:
                        best = rank
                        matched_source = s
                        matched_snippet = _best_snippet(claim.text, s.retrieved_text or "")
                if cited and not matched_source:
                    matched_source = next((s for s in cited if s.retrieved_text), None)
                    cited_is_silent = matched_source is not None

            if matched_source and matched_source.retrieved_text:
                has_page_spec = bool(_PAGE_NUMBER_RE.search(claim.text))
                depth_inadequate_for_page = (
                    has_page_spec
                    and matched_source.evidence_depth in (DEPTH_ABSTRACT, DEPTH_METADATA_ONLY, DEPTH_UNAVAILABLE)
                )
                subject_grounded = _claim_subject_grounded_in_source(
                    claim, matched_source.retrieved_text
                )
                gap = find_gap(claim.text, matched_source.retrieved_text, matched_source.title)
                if (
                    _source_can_support(matched_source)
                    and gap is None
                    and not cited_is_silent
                    and not depth_inadequate_for_page
                    and not _claim_escalates_evidence(
                        claim, matched_source.retrieved_text
                    )
                    and not _claim_asserts_ungrounded_quantity(
                        claim, matched_source.retrieved_text
                    )
                    and not _claim_reverses_source_direction(
                        claim, matched_source.retrieved_text
                    )
                ):
                    if subject_grounded:
                        freshness_sev, f_finding = evaluate_source_freshness_for_claim(
                            claim, matched_source, spec=spec
                        )
                        if f_finding:
                            freshness_findings.append(f_finding)
                            freshness_warnings.append(f_finding.render_diagnostic())

                        if freshness_sev == FreshnessSeverity.BLOCKED:
                            ev_id = f"E{evidence_counter:03d}"
                            evidence_counter += 1
                            ev = Evidence(
                                id=ev_id,
                                source_id=matched_source.id,
                                claim_id=claim.id,
                                snippet=matched_snippet
                                or _best_snippet(
                                    claim.text, matched_source.retrieved_text
                                ),
                                supports=False,
                                notes=(
                                    f"Version mismatch with {matched_source.title}: "
                                    f"{f_finding.reason if f_finding else 'It does not match the claim.'}"
                                ),
                            )
                            graph.add_evidence(ev)
                            claim.verification_status = VerificationStatus.UNSUPPORTED
                            unsupported_count += 1
                        else:
                            ev_id = f"E{evidence_counter:03d}"
                            evidence_counter += 1
                            note = f"Corroborated by {matched_source.title}"
                            if f_finding:
                                status_str = (
                                    f_finding.freshness_status.value
                                    if hasattr(f_finding.freshness_status, "value")
                                    else str(f_finding.freshness_status)
                                )
                                note += f" [Freshness: {status_str}]"
                            ev = Evidence(
                                id=ev_id,
                                source_id=matched_source.id,
                                claim_id=claim.id,
                                snippet=matched_snippet
                                or _best_snippet(
                                    claim.text, matched_source.retrieved_text
                                ),
                                supports=True,
                                notes=note,
                            )
                            graph.add_evidence(ev)
                            claim.supporting_sources.append(matched_source.id)
                            claim.verification_status = VerificationStatus.SUPPORTED
                            supported_count += 1
                    else:
                        ev_id = f"E{evidence_counter:03d}"
                        evidence_counter += 1
                        ev = Evidence(
                            id=ev_id,
                            source_id=matched_source.id,
                            claim_id=claim.id,
                            snippet=matched_snippet
                            or _best_snippet(
                                claim.text, matched_source.retrieved_text
                            ),
                            supports=False,
                            notes=(
                                f"Matched {matched_source.title} but the source "
                                "does not discuss the metric this claim is about."
                            ),
                        )
                        graph.add_evidence(ev)
                        claim.verification_status = VerificationStatus.PARTIALLY_SUPPORTED
                        partially_supported_count += 1
                else:
                    # A match was found, but the source is either metadata-only,
                    # tangential/irrelevant, or the claim escalates beyond the
                    # evidence. Attach a non-supporting evidence note so the
                    # provenance graph is truthful.
                    ev_id = f"E{evidence_counter:03d}"
                    evidence_counter += 1
                    # Naming the specific reason matters: "the source does not
                    # report this figure" and "the source is metadata-only" ask
                    # the writer to do completely different things.
                    if _claim_reverses_source_direction(
                        claim, matched_source.retrieved_text
                    ):
                        reason = (
                            "the source reports this figure moving the "
                            "opposite way"
                        )
                    elif _claim_asserts_ungrounded_quantity(
                        claim, matched_source.retrieved_text
                    ):
                        reason = (
                            "the source does not report the figure this claim "
                            "states"
                        )
                    elif not _source_can_support(matched_source):
                        reason = (
                            "the source is metadata-only, tangential or "
                            "irrelevant"
                        )
                    elif depth_inadequate_for_page:
                        reason = (
                            "the claim cites a page but the source was only "
                            "retrieved at abstract depth"
                        )
                    elif cited_is_silent:
                        reason = "the retrieved text of this cited source does not say it"
                    elif gap is not None:
                        reason = gap.reason
                    else:
                        reason = "the claim is stronger than the source supports"
                    ev = Evidence(
                        id=ev_id,
                        source_id=matched_source.id,
                        claim_id=claim.id,
                        snippet=matched_snippet
                            or _best_snippet(
                                claim.text, matched_source.retrieved_text
                            ),
                        supports=False,
                        notes=(
                            f"Matched {matched_source.title} but {reason}."
                        ),
                    )
                    graph.add_evidence(ev)
                    if gap is not None and gap.is_partial and reason == gap.reason:
                        claim.verification_status = VerificationStatus.PARTIALLY_SUPPORTED
                        partially_supported_count += 1
                    else:
                        claim.verification_status = VerificationStatus.UNSUPPORTED
                        unsupported_count += 1
            else:
                # Factual claim without evidence is UNSUPPORTED
                if claim.claim_type in (ClaimType.STATISTICAL, ClaimType.FACTUAL):
                    claim.verification_status = VerificationStatus.UNSUPPORTED
                    unsupported_count += 1
                else:
                    claim.verification_status = VerificationStatus.INFERENCE
                    opinion_count += 1

        overall_status = "PASS"
        if (
            unsupported_count > 0
            or partially_supported_count > 0
            or contradicted_count > 0
            or quotation_warnings
            or identifier_warnings
            or any(
                f.severity in (FreshnessSeverity.NEEDS_REVIEW, FreshnessSeverity.WARNING)
                for f in freshness_findings
            )
        ):
            overall_status = "NEEDS_REVIEW"
        if any(f.severity == FreshnessSeverity.BLOCKED for f in freshness_findings):
            overall_status = "BLOCKED"

        summary = VerificationSummary(
            total_claims=len(claim_map),
            supported_claims=supported_count,
            partially_supported_claims=partially_supported_count,
            unsupported_claims=unsupported_count,
            contradicted_claims=contradicted_count,
            opinion_or_inference_claims=opinion_count,
            quotation_claims=quote_count,
            quotation_warnings=quotation_warnings,
            identifier_warnings=identifier_warnings,
            freshness_findings=freshness_findings,
            freshness_warnings=freshness_warnings,
            status=overall_status,
            statements=find_statements(document, extracted, sources),
        )

        return graph, summary

    verify = build_provenance_and_verify
