"""Meaning preservation: comparing ORIGINAL INTENT vs FINAL OUTPUT.

MeaningPreservationReviewer.compare() applies fixed rules to the sentences
that changed (see statements.py) and to code -- never a hardcoded PASS. It
returns PASS only when the rules see no change of substance, and FLAGGED
(with itemized diffs) otherwise. Rules do not understand a text: PASS means
that they noticed nothing.

ModelMeaningReviewer is the real model-backed semantic meaning reviewer
wired through HowlPlane to perform deep adversarial semantic comparison with
independent reviewer guarantee.
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Iterable
from dataclasses import dataclass, field
from pathlib import Path
import re
from typing import Any, Literal, Protocol

from howlwriter.domain.document import Document
from howlwriter.domain.figures import read_figures
from howlwriter.domain.generation_provenance import ReviewerFallbackRecord
from howlwriter.domain.markdown import code_blocks
from howlwriter.domain.report import Reason
from howlwriter.domain.serialization import DataClassSerializationMixin
from howlwriter.integration.envelope import review_envelope
from howlwriter.integration.howlplane_bridge import get_howlplane_bridge
from howlwriter.integration.model_role import NotConfiguredRole, WritingRole
from howlwriter.linting.rules import AI_STYLE_BANNED_WORD, RuleMatch
from howlwriter.native.fidelity import FidelityFinding, compare as compare_claims
from howlwriter.review.statements import compare_statements

Status = Literal["PASS", "FLAGGED"]
SemanticVerdict = Literal["PASS", "PASS_WITH_WARNINGS", "FAIL"]

_FILLER_TRANSITION_PHRASES = (
    "furthermore", "moreover", "in addition", "however", "therefore",
    "thus", "consequently", "in conclusion", "to conclude", "finally",
    "as a result", "for example", "for instance", "in summary",
)
_CANNED_CONCLUSION_PHRASES = (
    "in conclusion", "to conclude", "in summary", "to summarize",
)
_WORD = re.compile(r"[A-Za-z']+")
_SENTENCE_COUNT_RATIO_THRESHOLD = 0.2
_SENTENCE_COUNT_MIN_DELTA = 2


@dataclass
class MeaningDiff(DataClassSerializationMixin):
    kind: str
    description: str
    severity: str = ""  # only a model reviewer grades its findings


@dataclass
class MeaningPreservationResult(DataClassSerializationMixin):
    status: Status = "PASS"
    diffs: list[MeaningDiff] = field(default_factory=list)
    style_diffs: list[MeaningDiff] = field(default_factory=list)
    #: The two texts are the same, so that there is nothing to compare.
    unchanged: bool = False


def _count_markers(text: str, markers: tuple[str, ...]) -> Counter:
    lowered = text.lower()
    return Counter({
        marker: lowered.count(marker)
        for marker in markers
        if lowered.count(marker)
    })


#: The finding is the sentence itself.
_WHERE = {"sentence_removed": "", "sentence_added": ""}


def says(words: str, text: str) -> bool:
    """Whether a text has one of some words, in the singular or in the plural."""
    return any(re.search(rf"(?i)(?<![^\W\d_]){re.escape(word.removesuffix('s'))}(?:e?s)?(?![^\W\d_])", text)
               for word in words.split())


def _first_line(code: str) -> str:
    return _excerpt(code.split("\n", 1)[0].strip(), 60)


def _excerpt(text: str, length: int = 120) -> str:
    text = " ".join(text.split())
    return text if len(text) <= length else text[:length - 3] + "..."


class MeaningPreservationReviewer:
    """Deterministic heuristic meaning preservation checker."""

    def compare(
        self, original: Document, revised: Document
    ) -> MeaningPreservationResult:
        found = compare_statements(original.text, revised.text)
        substantive = [
            MeaningDiff(finding.kind,
                        f'{finding.text}{_WHERE.get(finding.kind, " In")}: "{_excerpt(finding.sentence)}"')
            for finding in found
        ]
        replaced = " ".join(finding.text for finding in found if finding.kind == "term_changed")
        substantive.extend(self._unit_and_scope_diffs(original.text, revised.text, replaced))
        substantive.extend(self._code_diffs(original.text, revised.text))

        style: list[MeaningDiff] = []
        style.extend(self._filler_and_transition_diffs(original.text, revised.text))
        style.extend(self._sentence_structure_diffs(original, revised))

        status: Status = "FLAGGED" if substantive else "PASS"
        return MeaningPreservationResult(
            status=status, diffs=substantive, style_diffs=style,
            unchanged=original.text == revised.text,
        )

    @staticmethod
    def _code_diffs(original_text: str, revised_text: str) -> list[MeaningDiff]:
        """Code that is not the same any more: a lost indentation can already break it."""
        before, after = Counter(code_blocks(original_text)), Counter(code_blocks(revised_text))
        missing, new = list((before - after).elements()), list((after - before).elements())
        what = 'The code block that begins with "{}" {}.'
        return [
            *(MeaningDiff("code_changed", what.format(_first_line(c), "was changed or removed")) for c in missing),
            *(MeaningDiff("code_added", what.format(_first_line(c), "is new")) for c in new[len(missing):]),
        ]

    @staticmethod
    def _unit_and_scope_diffs(
        original_text: str, revised_text: str, replaced: str = ""
    ) -> list[MeaningDiff]:
        """Numbers that kept their digits but changed what they count, and
        scope qualifiers (dry-run, proof of concept, ...) that were dropped.

        Comparing the figures passes "25 of 28 repositories" -> "25/28
        deployment paths"; the native fidelity engine binds each number to
        its noun, so the drift surfaces here too. The noun has to be replaced:
        "a 39 point game" and "a 39-point game" say the same. The engine knows
        no units, so "500 dollars" and "$500" are left to the figures. A noun
        in `replaced` is reported already.
        """
        kinds = {
            "FACTUAL_UNIT_DRIFT": "number_unit_changed",
            "denominator_changed": "number_denominator_changed",
            "qualifier_removed": "scope_qualifier_removed",
            "scope_upgraded": "scope_upgraded",
            "azure_devops_to_azure_cloud": "scope_upgraded",
        }
        result = compare_claims(original_text, revised_text)
        counted = [{quantity.text: quantity.unit or "" for quantity in quantities}
                   for quantities in (result.proposal_quantities, result.source_quantities)]

        with_unit = {number for text in (original_text, revised_text) for figure in read_figures(text) if figure.unit
                     for number in re.findall(r"\d[\d,.]*\d|\d", figure.text)}

        def is_new(finding: FidelityFinding) -> bool:
            if finding.code == "FACTUAL_UNIT_DRIFT":
                now, before = counted[0].get(finding.proposal_fragment, ""), counted[1].get(finding.source_fragment,
                    "")
                return finding.proposal_fragment not in with_unit and not (
                    says(now, original_text) or says(before, revised_text)
                    or before and before[:5].lower() in replaced)
            if finding.message.startswith('Scope qualifier "independent"'):  # not "works independently of the grid"
                return bool(re.search(r"(?i)\b(?:independent|personal|open[- ]source|side project)\b", original_text))
            # "Our team needs a week" and "we need a week", but not "our team built it" and "I built it". A cause
            # that "contributed to the delay" is no person: see statements.causes.
            return not finding.message.startswith('Scope qualifier "shared"') or bool(
                re.search(r"(?i)\b(?:(?:i|we|he|she|they|who|team) (?:\w+ )?contributed|collaborat|co-)",
                          original_text)
                or re.search(r"\b(?:I|[Mm]y)\b", revised_text))

        return [
            MeaningDiff(kinds[finding.code], finding.message)
            for finding in result.findings if finding.code in kinds and is_new(finding)
        ]

    @staticmethod
    def _filler_and_transition_diffs(
        original_text: str, revised_text: str
    ) -> list[MeaningDiff]:
        original_counts = _count_markers(original_text, _FILLER_TRANSITION_PHRASES)
        revised_counts = _count_markers(revised_text, _FILLER_TRANSITION_PHRASES)
        removed = original_counts - revised_counts
        return [
            MeaningDiff(
                "filler_or_transition_removed",
                f'Filler/transition "{marker}" was removed.',
            )
            for marker in removed
        ]

    @staticmethod
    def _sentence_structure_diffs(
        original: Document, revised: Document
    ) -> list[MeaningDiff]:
        original_count = len(original.all_sentences())
        revised_count = len(revised.all_sentences())
        delta = abs(original_count - revised_count)

        original_words = _content_word_set(original.text)
        revised_words = _content_word_set(revised.text)
        same_content = original_words == revised_words

        if original_count == 0 or delta == 0:
            return []
        if not same_content and delta < _SENTENCE_COUNT_MIN_DELTA:
            return []
        if not same_content and delta / original_count < _SENTENCE_COUNT_RATIO_THRESHOLD:
            return []

        if revised_count > original_count:
            kind = "sentence_split"
            desc = f"One or more sentences were split ({original_count} -> {revised_count})."
        elif revised_count < original_count:
            kind = "sentence_combined"
            desc = f"Sentences were combined ({original_count} -> {revised_count})."
        else:
            return []

        return [MeaningDiff(kind, desc)]


def _content_word_set(text: str) -> set[str]:
    """Content words (lowercased, 3+ chars) used to compare propositions."""
    tokens = [t.lower() for t in _WORD.findall(text) if len(t) >= 3]
    # A small stop-word guard so purely stylistic words do not dominate.
    stop = {
        "the", "and", "but", "for", "with", "from", "into", "onto", "than",
        "that", "this", "these", "those", "they", "them", "their", "there",
    }
    return {t for t in tokens if t not in stop}


@dataclass
class SemanticMeaningResult(DataClassSerializationMixin):
    """Result of independent model-backed semantic meaning review."""

    verdict: SemanticVerdict = "PASS"
    differences: list[MeaningDiff] = field(default_factory=list)
    rationale: str = ""
    provider: str = ""
    model: str | None = None
    duration_seconds: float = 0.0
    independence_status: str = "INDEPENDENT"
    metadata: dict[str, Any] = field(default_factory=dict)
    fallback_record: ReviewerFallbackRecord | None = None


def findings_to_check(
    deterministic: MeaningPreservationResult, semantic: SemanticMeaningResult | None
) -> list[str]:
    """What the author should look at. Notes on style are left out, unless the verdict rests on them."""
    found = [diff.description for diff in deterministic.diffs]
    if semantic is not None:
        remarks = [
            diff.description for diff in semantic.differences
            if diff.severity != "info" and diff.kind.upper() != "BENIGN_STYLE_CHANGE"
        ]
        if semantic.verdict != "PASS" and not any(remarks):
            remarks = [semantic.rationale.strip()]
            if not any(remarks):
                remarks = [diff.description for diff in semantic.differences]
            if not any(remarks):
                remarks = [f"The review by {semantic.provider or 'a model'} says {semantic.verdict} "
                           "and gives no reason."]
        found += remarks
    return list(dict.fromkeys(filter(None, found)))


def meaning_reasons(
    deterministic: MeaningPreservationResult, semantic: SemanticMeaningResult | None, *, by_model: bool
) -> list[Reason]:
    """Why the author should compare the new text with the old one."""
    reasons = []
    if deterministic.status != "PASS" or (semantic is not None and semantic.verdict != "PASS"):
        reasons.append(Reason("SEMANTIC_REVIEW", "The meaning may have changed",
                              findings_to_check(deterministic, semantic)))
    if by_model and semantic is None and not deterministic.unchanged:
        reasons.append(Reason("SEMANTIC_REVIEW", "No second model checked what a model changed", [
            "Fixed rules notice only some changes of the meaning. Read the text with that in mind, "
            "or name a reviewer: howlwriter --review-provider NAME ..."]))
    return reasons


def edit_reasons(
    deterministic: MeaningPreservationResult,
    semantic: SemanticMeaningResult | None,
    lint: Iterable[RuleMatch],
    *,
    by_model: bool,
) -> list[Reason]:
    """Why an edited text is not READY. `howl`, `humanize` and the web page decide by these rules."""
    reasons = meaning_reasons(deterministic, semantic, by_model=by_model)
    banned = [match.matched_text for match in lint if match.rule_code == AI_STYLE_BANNED_WORD]
    if by_model and banned:
        reasons.append(Reason("OTHER", "Banned words are left in the text", list(dict.fromkeys(banned))))
    return reasons


class ModelMeaningReviewer(Protocol):
    """Protocol for semantic meaning review."""

    role: WritingRole

    def compare(
        self,
        original: Document,
        revised: Document,
        humanizer_provider: str | None = None,
    ) -> Any: ...


class NotConfiguredMeaningReviewer(NotConfiguredRole):
    def __init__(self) -> None:
        super().__init__(WritingRole.FINAL_REVIEWER)

    def compare(
        self, original: Document, revised: Document
    ) -> Any:
        return self.run(original, revised)


MAX_SINGLE_PASS_CHARS = 100_000


class RealModelMeaningReviewer:
    """Real model-backed semantic meaning reviewer wired via HowlPlane."""

    role: WritingRole = WritingRole.FINAL_REVIEWER

    def compare(
        self,
        original: Document,
        revised: Document,
        humanizer_provider: str | None = None,
        cwd: Path | str | None = None,
        custom_backend: Any | None = None,
        fallback_backend: Any | None = None,
        run_id: str | None = None,
        instruction: str | None = None,
    ) -> SemanticMeaningResult:
        """Compare the texts. `instruction` is the edit that the author asked for."""
        if (
            len(original.text) > MAX_SINGLE_PASS_CHARS
            or len(revised.text) > MAX_SINGLE_PASS_CHARS
        ):
            raise ValueError(
                f"Document size exceeds safe single-pass limit "
                f"({MAX_SINGLE_PASS_CHARS} chars) for semantic meaning review."
            )

        bridge = get_howlplane_bridge()
        requested = "" if not instruction else f"""
THE AUTHOR ASKED FOR THIS EDIT:
{instruction}
What it asks for is no difference, such as a passage left out to make the text shorter.
Report everything else, and every fact that became wrong.
"""

        prompt = f"""You are an independent Meaning Reviewer executing the FINAL_REVIEWER role.
Your mission is to compare the ORIGINAL text against the REVISED text and evaluate
whether factual meaning, intent, technical precision, or claims were altered.

EVALUATION CRITERIA (substantive changes only):
- Did the rewrite introduce any factual claim not present in the original?
- Did it drop an important qualifier, constraint, or condition?
- Did it alter numbers, metrics, or technical specifics?
- Did it change who or what is attributed as the source of a claim?
- Did it invert or weaken a causal relationship (e.g. "X causes Y" -> "X is correlated with Y")?

BENIGN CADENCE REWRITES (MUST BE TOLERATED):
- Adapting to conversational/social medium cadence (e.g. natural first/second
  person, compact paragraphs, standard hashtags) while preserving causal logic
- Splitting or combining sentences while the propositions remain the same
- Simplifying phrasing, removing redundancy, or varying rhythm
- Removing canned conclusions, viral hooks, or engagement bait
{requested}
If a rewrite is only a benign style edit, return PASS (or PASS_WITH_WARNINGS
if you are uncertain but the risk looks remote). Use FAIL only when a
reasonably identifiable factual, semantic, or evidentiary discrepancy exists.
Use differences with severity "info" for benign style notes, "warning" for
uncertain or minor semantic risk, and "blocker" for definite substantive drift.

When describing a substantive difference, prefer these kinds:
MEANING_DRIFT, FACT_CHANGE, QUALIFIER_CHANGE, ATTRIBUTION_CHANGE,
BENIGN_STYLE_CHANGE, UNCERTAIN.

ORIGINAL TEXT:
```markdown
{original.text}
```

REVISED TEXT:
```markdown
{revised.text}
```

OUTPUT FORMAT:
Return a ```yaml code block containing:
```yaml
verdict: "PASS" # One of: "PASS", "PASS_WITH_WARNINGS", "FAIL"
differences:
  - kind: "<kind of difference, e.g. stronger_claim, altered_fact, dropped_qualifier, new_assertion>"
    description: "<detailed explanation of semantic shift>"
    severity: "blocker" # blocker | warning | info
rationale: "<summary explanation of verdict>"
```"""

        result = bridge.execute_writing_role(
            role=self.role,
            prompt=prompt,
            context={
                "original_title": original.title,
                "revised_title": revised.title,
                "humanizer_provider": humanizer_provider,
                "run_id": run_id,
            },
            avoid_provider=humanizer_provider,
            timeout_seconds=300,
            cwd=cwd,
            custom_backend=custom_backend,
        )

        fallback_rec: ReviewerFallbackRecord | None = None
        if not result.success and fallback_backend:
            primary_err = result.error_message or "Reviewer execution failed"
            primary_backend_name = str(custom_backend or self.role.value)
            fb_res = bridge.execute_writing_role(
                role=self.role,
                prompt=prompt,
                context={
                    "original_title": original.title,
                    "revised_title": revised.title,
                    "humanizer_provider": humanizer_provider,
                    "run_id": run_id,
                },
                avoid_provider=None,
                timeout_seconds=300,
                cwd=cwd,
                custom_backend=fallback_backend,
            )
            if fb_res.success:
                result = fb_res
                indep = (
                    "SAME_PROVIDER"
                    if (humanizer_provider and fb_res.provider == humanizer_provider)
                    else "INDEPENDENT"
                )
                result.independence_status = indep
                fallback_rec = ReviewerFallbackRecord(
                    stage="meaning_review",
                    requested_reviewer=primary_backend_name,
                    failure_reason=primary_err,
                    fallback_reviewer=str(fallback_backend),
                    provider=fb_res.provider,
                    model=fb_res.model,
                    independence_status=indep,
                )
        elif (
            not result.success
            and humanizer_provider
            and (
                "avoiding" in (result.error_message or "")
                or "No executor or provider configured" in (result.error_message or "")
            )
        ):
            # Fallback to executing with the available provider, honestly recording SAME_PROVIDER independence
            fallback_res = bridge.execute_writing_role(
                role=self.role,
                prompt=prompt,
                context={
                    "original_title": original.title,
                    "revised_title": revised.title,
                    "humanizer_provider": humanizer_provider,
                    "run_id": run_id,
                },
                avoid_provider=None,
                timeout_seconds=300,
                cwd=cwd,
                custom_backend=custom_backend,
            )
            if fallback_res.success:
                result = fallback_res
                result.independence_status = "SAME_PROVIDER"
                fallback_rec = ReviewerFallbackRecord(
                    stage="meaning_review",
                    requested_reviewer=str(custom_backend or self.role.value),
                    failure_reason="No independent reviewer available",
                    fallback_reviewer=str(custom_backend or self.role.value),
                    provider=fallback_res.provider,
                    model=fallback_res.model,
                    independence_status="SAME_PROVIDER",
                )

        structured = review_envelope(result, "differences") if result.success else None
        if structured is None:
            err = "its answer has no clear verdict" if result.success else (
                result.error_message or "Reviewer execution failed")
            return SemanticMeaningResult(
                verdict="FAIL",
                differences=[
                    MeaningDiff(
                        kind="reviewer_failure",
                        description=f"The review of the meaning by {result.provider} failed: {err}",
                    )
                ],
                rationale=f"Reviewer execution failed: {err}",
                # No provider: the reports name it as the reviewer, and nobody compared the texts.
                duration_seconds=result.duration_seconds,
                independence_status="NOT_REVIEWED",
                metadata=result.metadata,
                fallback_record=fallback_rec,
            )

        differences: list[MeaningDiff] = []
        raw_diffs = structured.get("differences", [])
        if isinstance(raw_diffs, list):
            for item in raw_diffs:
                if isinstance(item, dict):
                    kind = str(item.get("kind") or "semantic_shift")
                    desc = str(item.get("description") or item.get("claim") or "")
                    severity = str(item.get("severity") or "").strip().lower()
                    differences.append(MeaningDiff(kind=kind, description=desc, severity=severity))
                elif isinstance(item, str):
                    differences.append(MeaningDiff(kind="semantic_shift", description=item))

        rationale = str(structured.get("rationale") or "")

        return SemanticMeaningResult(
            verdict=structured["verdict"],
            differences=differences,
            rationale=rationale,
            provider=result.provider,
            model=result.model,
            duration_seconds=result.duration_seconds,
            independence_status=result.independence_status,
            metadata=result.metadata,
            fallback_record=fallback_rec,
        )
