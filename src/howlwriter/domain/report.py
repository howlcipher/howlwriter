"""The end-of-run Writing Report.

Every metric field is Optional. render_text() omits a metric line entirely
when its value is None, rather than printing a fake 0 or N/A -- printing
"unsupported claims: 0" when fact-checking never ran would falsely claim
verification happened. This is the concrete mechanism behind the project's
"no fake precision" rule: a metric that cannot be honestly computed yet is
left out, not approximated.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Literal

from howlwriter.domain.serialization import DataClassSerializationMixin
from howlwriter.domain.source import Source

# Keeps a pathological run from burying the rest of the report.
_MAX_RENDERED_WARNINGS = 10


def _bullets(findings: list[str], limit: int | None = None) -> list[str]:
    lines = [f"    - {' '.join(finding.split())}" for finding in findings[:limit]]
    if (remaining := len(findings) - len(lines)) > 0:
        lines.append(f"    ... {remaining} more")
    return lines


Status = Literal["READY", "NEEDS_REVIEW", "BLOCKED", "REJECTED"]
MeaningPreservationStatus = Literal["PASS", "FLAGGED", "NOT_EVALUATED"]


@dataclass
class ChangeRecord(DataClassSerializationMixin):
    description: str
    reason: str = ""


@dataclass
class Reason(DataClassSerializationMixin):
    """Why a text is not READY: the check that holds it back, and what that check found."""

    category: str
    title: str
    findings: list[str] = field(default_factory=list)
    severity: Literal["blocked", "critical", "warning"] = "warning"


@dataclass
class WritingReport(DataClassSerializationMixin):
    status: Status = "NEEDS_REVIEW"
    #: Why a paper is not READY. The status follows from them.
    reasons: list[Reason] = field(default_factory=list)
    run_id: str | None = None
    mode: str | None = None
    writer_provider: str | None = None
    researcher_provider: str | None = None
    humanizer_provider: str | None = None
    meaning_reviewer_provider: str | None = None
    reviewer_independence: str | None = None
    voice_match: float | None = None
    #: Set together with `voice_match` when the voice is an identity profile
    #: with a calibration. `voice_match` is then a 0-1 percentile against the
    #: author's held-out writing (never an authorship probability); the band
    #: and basis say what it is. When the score was withheld, `voice_match`
    #: stays None and the basis says why.
    voice_match_band: str | None = None
    voice_match_basis: str | None = None
    unsupported_claims: int | None = None
    contradicted_claims: int | None = None
    verified_claims: int | None = None
    #: Sentences without a number or citation that a reviewer read beside the sources.
    sentences_compared: int | None = None
    #: The ones that nothing compared with any source.
    sentences_not_compared: list[str] = field(default_factory=list)
    #: The ones that no source says, or only in part. They can be conclusions of the author.
    sentences_without_source: list[str] = field(default_factory=list)
    supported_claims: int | None = None
    partially_supported_claims: int | None = None
    sources_used: int | None = None
    sources_retrieved: int | None = None
    sources_required: int | None = None
    citation_errors: int | None = None
    citation_warnings: int | None = None
    citation_warning_messages: list[str] = field(default_factory=list)
    unmatched_in_text_citations: list[str] = field(default_factory=list)
    citation_style: str | None = None
    in_text_citations: int | None = None
    reference_entries: int | None = None
    target_words: int | None = None
    min_words: int | None = None
    max_words: int | None = None
    hard_max_words: int | None = None
    target_pages_min: float | None = None
    target_pages_max: float | None = None
    max_pages: float | None = None
    actual_body_words: int | None = None
    word_count_status: str | None = None
    required_outline_topics: int | None = None
    present_outline_topics: int | None = None
    outline_status: str | None = None
    required_criteria_count: int | None = None
    present_criteria_count: int | None = None
    requirements_coverage_status: str | None = None
    prohibition_requirements_count: int | None = None
    prohibition_requirements_passed: int | None = None
    source_requirements_count: int | None = None
    source_requirements_passed: int | None = None
    citation_requirements_count: int | None = None
    citation_requirements_passed: int | None = None
    #: Rules of the assignment that nothing checks. The author has to.
    unchecked_requirements: list[str] = field(default_factory=list)
    length_requirement_items_count: int | None = None
    length_requirement_items_passed: int | None = None
    style_requirements_count: int | None = None
    style_requirements_passed: int | None = None
    banned_words: int | None = None
    ai_style_warnings: int | None = None
    quotation_warnings: int | None = None
    identifier_warnings: int | None = None
    freshness_warnings: int | None = None
    freshness_findings: list[Any] = field(default_factory=list)
    redundancy_findings_count: int | None = None
    workflow_leakage_findings: int | None = None
    genre_findings: int | None = None
    citation_changes_after_edit: int | None = None
    sources_with_instruction_like_text: int | None = None
    citation_metadata_status: str | None = None
    citation_metadata_findings: list[Any] = field(default_factory=list)
    reply_grounding: str | None = None
    reply_grounding_findings: int | None = None
    lint_before_count: int | None = None
    lint_after_count: int | None = None
    meaning_preservation: MeaningPreservationStatus = "NOT_EVALUATED"
    semantic_meaning_status: str | None = None
    #: What the author should look at, one sentence each.
    meaning_findings: list[str] = field(default_factory=list)
    consistency_review_status: str | None = None
    consistency_findings_count: int | None = None
    consistency_findings: list[str] = field(default_factory=list)
    writer_duration_seconds: float | None = None
    researcher_duration_seconds: float | None = None
    humanizer_duration_seconds: float | None = None
    meaning_reviewer_duration_seconds: float | None = None
    total_duration_seconds: float | None = None
    changes: list[ChangeRecord] = field(default_factory=list)
    change_count: int | None = None
    sources: list[Source] = field(default_factory=list)
    source_integrity_status: str | None = None
    source_integrity_warnings: int | None = None
    source_integrity_findings: list[Any] = field(default_factory=list)
    # Where sources came from: {"assignment_materials": n, "user_supplied": n, "automatic_research": n}.
    source_origin_counts: dict[str, int] | None = None
    # Assignment-materials ledger rollup (counts by role/status), never file text.
    materials_summary: dict[str, Any] | None = None
    # Per-provider outcome of external research, including failures.
    research_diagnostics: dict[str, Any] | None = None
    local_outputs: list[dict[str, Any]] = field(default_factory=list)
    publication_results: list[dict[str, Any]] = field(default_factory=list)
    #: What the models noticed about the text and what was done with their work.
    warnings: list[str] = field(default_factory=list)
    #: What the text needs and only the author knows.
    gaps: list[str] = field(default_factory=list)
    #: Statements that came from the model, not from the author or a source.
    facts_to_check: list[str] = field(default_factory=list)

    def beside_the_reasons(self, findings: list[str]) -> list[str]:
        """The findings that no reason names, so that a report does not list them twice."""
        named = {finding for reason in self.reasons for finding in reason.findings}
        return [finding for finding in findings if finding not in named]

    def render_text(self) -> str:
        report_title = (
            "HOWLWRITER ACADEMIC REPORT"
            if self.mode == "academic" or self.target_words is not None
            else "HOWLWRITER REPORT"
        )
        lines = [report_title, ""]

        if self.run_id:
            lines.append(f"Run ID:                {self.run_id}")
        if self.mode:
            lines.append(f"Mode:                  {self.mode}")
        if self.writer_provider:
            lines.append(f"Writer:                {self.writer_provider}")
        if self.researcher_provider:
            lines.append(f"Researcher:            {self.researcher_provider}")
        if self.humanizer_provider:
            lines.append(f"Humanizer:             {self.humanizer_provider}")
        if self.meaning_reviewer_provider:
            lines.append(f"Meaning Reviewer:      {self.meaning_reviewer_provider}")
        if self.reviewer_independence:
            lines.append(f"Reviewer Independence: {self.reviewer_independence}")
        has_header_info = any([
            self.run_id,
            self.mode,
            self.writer_provider,
            self.researcher_provider,
            self.humanizer_provider,
            self.meaning_reviewer_provider,
            self.reviewer_independence,
        ])
        if has_header_info:
            lines.append("")

        if (
            self.writer_duration_seconds is not None
            or self.researcher_duration_seconds is not None
            or self.humanizer_duration_seconds is not None
            or self.meaning_reviewer_duration_seconds is not None
            or self.total_duration_seconds is not None
        ):
            lines.append("Latency:")
            if self.researcher_duration_seconds is not None:
                lines.append(
                    f"  Researcher:          {self.researcher_duration_seconds:.1f}s"
                )
            if self.writer_duration_seconds is not None:
                lines.append(
                    f"  Writer:              {self.writer_duration_seconds:.1f}s"
                )
            if self.humanizer_duration_seconds is not None:
                lines.append(
                    f"  Humanizer:           {self.humanizer_duration_seconds:.1f}s"
                )
            if self.meaning_reviewer_duration_seconds is not None:
                lines.append(
                    f"  Meaning Review:      {self.meaning_reviewer_duration_seconds:.1f}s"
                )
            if self.total_duration_seconds is not None:
                lines.append(
                    f"  Total:               {self.total_duration_seconds:.1f}s"
                )
            lines.append("")

        # Academic Word Count Section
        if self.target_words is not None or self.actual_body_words is not None:
            lines.append("Word Count:")
            if self.target_pages_min is not None and self.target_pages_max is not None:
                lines.append(
                    f"  Target Pages:        {self.target_pages_min:g}–{self.target_pages_max:g}"
                )
            if self.max_pages is not None:
                lines.append(f"  Maximum Pages:       {self.max_pages:g}")
            if self.target_words is not None:
                lines.append(f"  Target Words:        {self.target_words}")
            if self.min_words is not None and self.max_words is not None:
                lines.append(f"  Allowed Range:       {self.min_words}–{self.max_words}")
            if self.hard_max_words is not None:
                lines.append(f"  Hard Maximum Words:  {self.hard_max_words}")
            if self.actual_body_words is not None:
                lines.append(f"  Actual Body Words:   {self.actual_body_words}")
            if self.word_count_status is not None:
                lines.append(f"  Status:              {self.word_count_status}")
            lines.append("")

        # Academic Outline Section
        if self.required_outline_topics is not None:
            lines.append("Outline Conformance:")
            lines.append(f"  Required Topics:     {self.required_outline_topics}")
            if self.present_outline_topics is not None:
                lines.append(f"  Present Topics:      {self.present_outline_topics}")
            if self.outline_status is not None:
                lines.append(f"  Status:              {self.outline_status}")
            lines.append("")

        # Requirements Coverage Section -- required_criteria_count/
        # present_criteria_count/requirements_coverage_status reflect ONLY
        # positive-content requirements (see academic/requirements.py);
        # prohibition/length/style requirements are scored by their own
        # dedicated validators and reported in the lines below instead of
        # being folded into this same word-overlap coverage fraction.
        if (
            self.required_criteria_count is not None
            or self.prohibition_requirements_count is not None
            or self.source_requirements_count is not None
            or self.citation_requirements_count is not None
            or self.length_requirement_items_count is not None
            or self.style_requirements_count is not None
        ):
            lines.append("Requirements Coverage:")
            if self.required_criteria_count is not None:
                lines.append(f"  Required Criteria:   {self.required_criteria_count}")
                if self.present_criteria_count is not None:
                    lines.append(
                        f"  Coverage:            {self.present_criteria_count}/{self.required_criteria_count}"
                    )
                if self.requirements_coverage_status is not None:
                    lines.append(f"  Status:              {self.requirements_coverage_status}")
            for label, name in (
                ("Prohibitions:", "prohibition_requirements"),
                ("Length Requirements:", "length_requirement_items"),
                ("Source Requirements:", "source_requirements"),
                ("Citation Rules:", "citation_requirements"),
                ("Style Requirements:", "style_requirements"),
            ):
                passed, count = getattr(self, f"{name}_passed"), getattr(self, f"{name}_count")
                if count is not None:
                    lines.append(f"  {label:<21}{passed}/{count} passed")
            lines.append("")

        # Academic Sources Section
        if self.sources_retrieved is not None or self.sources_used is not None:
            lines.append("Sources:")
            if self.sources_retrieved is not None:
                lines.append(f"  Retrieved:           {self.sources_retrieved}")
            if self.sources_used is not None:
                lines.append(f"  Used In Paper:       {self.sources_used}")
            if self.sources_required is not None:
                lines.append(f"  Minimum Required:    {self.sources_required}")
            lines.append("")

        if self.source_origin_counts:
            origin_labels = {
                "assignment_materials": "Assignment materials",
                "user_supplied": "Manually supplied",
                "automatic_research": "Automatic research",
            }
            lines.append("Source Origins:")
            for key, count in self.source_origin_counts.items():
                lines.append(f"  {origin_labels.get(key, key)}: {count}")
            lines.append("")

        if self.materials_summary:
            m = self.materials_summary
            lines.append("Assignment Materials:")
            lines.append(f"  Files Inventoried:   {m.get('total', 0)}")
            lines.append(f"  Text Extracted:      {m.get('text_extracted', 0)}")
            lines.append(f"  Usable As Evidence:  {m.get('usable_as_evidence', 0)}")
            lines.append(f"  Requirement Docs:    {m.get('usable_as_requirements', 0)}")
            not_read = {
                k: v for k, v in (m.get("by_status") or {}).items() if k != "OK"
            }
            for status, count in sorted(not_read.items()):
                lines.append(f"  {status}: {count}")
            lines.append("")

        if self.research_diagnostics and self.research_diagnostics.get("total_queries"):
            rd = self.research_diagnostics
            lines.append("External Research:")
            for provider, p in sorted(rd.get("providers", {}).items()):
                lines.append(
                    f"  {provider}: {p['queries']} queries, {p['sources']} sources, "
                    f"{p['no_results']} empty, {p['failed']} FAILED"
                )
            for f in rd.get("failures", [])[:5]:
                retry = {True: "retryable", False: "not retryable", None: "retryability unknown"}[f.get("retryable")]
                lines.append(
                    f"  ! {f['provider']} failed ({f['category']}, {retry}): {f['message']} "
                    "- continued without it"
                )
            lines.append("")

        # Academic Claims Section
        if (
            self.supported_claims is not None
            or self.partially_supported_claims is not None
            or self.unsupported_claims is not None
            or self.contradicted_claims is not None
            or self.quotation_warnings is not None
            or self.identifier_warnings is not None
        ):
            lines.append("Claims Verification:")
            if self.supported_claims is not None:
                lines.append(f"  Supported:           {self.supported_claims}")
            if self.partially_supported_claims is not None:
                lines.append(f"  Partially Supported: {self.partially_supported_claims}")
            if self.unsupported_claims is not None:
                lines.append(f"  Unsupported:         {self.unsupported_claims}")
            if self.contradicted_claims is not None:
                lines.append(f"  Contradicted:        {self.contradicted_claims}")
            if self.sentences_compared is not None:
                lines.append(f"  Other Sentences:     {self.sentences_compared} compared, "
                             f"{len(self.sentences_not_compared)} not compared with any source")
            if self.quotation_warnings is not None:
                lines.append(f"  Quotation Warnings:  {self.quotation_warnings}")
            if self.identifier_warnings is not None:
                lines.append(f"  Identifier Warnings: {self.identifier_warnings}")
            if self.freshness_warnings is not None:
                lines.append(f"  Freshness Warnings:  {self.freshness_warnings}")
            lines.append("")

        if self.freshness_findings:
            lines.append("Source Freshness Warnings:")
            for f in self.freshness_findings:
                if isinstance(f, dict):
                    src = f.get("source_title") or f.get("source_id", "Unknown Source")
                    status = f.get("freshness_status", "UNKNOWN")
                    sup = f.get("superseded_by")
                    claim_text = f.get("claim_text")
                    action = f.get("action")
                else:
                    src = getattr(f, "source_title", None) or getattr(f, "source_id", "Unknown Source")
                    status = getattr(f, "freshness_status", "UNKNOWN")
                    if hasattr(status, "value"):
                        status = status.value
                    sup = getattr(f, "superseded_by", None)
                    claim_text = getattr(f, "claim_text", "")
                    action = getattr(f, "action", "")

                lines.append(f"  Source:        {src}")
                lines.append(f"  Status:        {status}")
                if sup:
                    lines.append(f"  Superseded by: {sup}")
                if claim_text:
                    lines.append(f'  Claim:         "{claim_text}"')
                if action:
                    lines.append(f"  Action:        {action}")
                lines.append("")

        has_citation_section = (
            self.citation_style is not None
            or self.in_text_citations is not None
            or self.reference_entries is not None
        )
        if has_citation_section:
            lines.append("Citations & References:")
            if self.citation_style is not None:
                lines.append(f"  Style:               {self.citation_style.upper()}")
            if self.in_text_citations is not None:
                lines.append(f"  In-Text Citations:   {self.in_text_citations}")
            if self.reference_entries is not None:
                lines.append(f"  Reference Entries:   {self.reference_entries}")
            if self.citation_warnings is not None:
                lines.append(f"  Warnings:            {self.citation_warnings}")
            if self.unmatched_in_text_citations:
                lines.append(
                    f"  Unresolved Citations: {len(self.unmatched_in_text_citations)}"
                )
            # A count alone leaves the writer with no way to act on a failed
            # citation check, so the messages themselves are listed here.
            # Unresolved citations sort first: they are the only citation
            # warning that means the text is untrustworthy, and formatting
            # notices are numerous enough to push them past the cap.
            ordered = sorted(
                self.citation_warning_messages,
                key=lambda m: 0 if "does not resolve" in m else 1,
            )
            lines += [*_bullets(ordered, _MAX_RENDERED_WARNINGS), ""]

        if self.lint_before_count is not None or self.lint_after_count is not None:
            lines.append("Deterministic Lint:")
            if self.lint_before_count is not None:
                lines.append(f"  Before:              {self.lint_before_count} findings")
            if self.lint_after_count is not None:
                lines.append(f"  After:               {self.lint_after_count} findings")
            lines.append("")

        metrics: list[tuple[str, int | float | None]] = [
            ("Voice match", self.voice_match),
            ("Banned words", self.banned_words),
            ("AI-style warnings", self.ai_style_warnings),
            ("Redundancy findings", self.redundancy_findings_count),
            ("Workflow-commentary leakage", self.workflow_leakage_findings),
            ("Genre-convention findings", self.genre_findings),
            ("Citation changes after edit", self.citation_changes_after_edit),
            ("Sources w/ embedded instructions", self.sources_with_instruction_like_text),
        ]
        has_metrics = any(v is not None for _, v in metrics)
        if has_metrics:
            for label, value in metrics:
                if value is None:
                    continue
                if label == "Voice match":
                    band = f" {self.voice_match_band}" if self.voice_match_band else ""
                    rendered = f"{value * 100:.0f}/100 percentile{band}"
                else:
                    rendered = str(value)
                lines.append(f"{label:<28}{rendered}")
        if self.citation_metadata_status is not None:
            lines.append(f"{'Citation metadata':<28}{self.citation_metadata_status}")
            for item in self.citation_metadata_findings:
                if item.get("state") != "VERIFIED":
                    lines.append(f"  {item['state']}: {item['title'][:60]}")
                    for f in item.get("findings", [])[:3]:
                        if f.get("severity") != "info":
                            lines.append(f"    {f['code']}: {f['message'][:100]}")
        if self.reply_grounding is not None:
            lines.append(f"{'Reply grounding':<28}{self.reply_grounding} "
                         f"({self.reply_grounding_findings or 0} findings)")
        if self.voice_match_basis:
            if self.voice_match is None:
                lines.append(f"{'Voice match':<28}unavailable")
            lines.append(f"  {self.voice_match_basis}")

        if self.semantic_meaning_status is not None:
            lines.append("Meaning Preservation:")
            lines.append(f"  Deterministic:       {self.meaning_preservation}")
            by_the_writer = " (the provider that wrote the text, so a weak check)"
            lines.append(f"  Semantic Review:     {self.semantic_meaning_status}"
                         f"{by_the_writer if self.reviewer_independence == 'SAME_PROVIDER' else ''}")
        elif self.meaning_preservation != "NOT_EVALUATED":
            lines.append(f"{'Meaning preservation':<28}{self.meaning_preservation}")
        lines += _bullets(self.beside_the_reasons(self.meaning_findings), _MAX_RENDERED_WARNINGS)

        if self.consistency_review_status is not None:
            lines.append("")
            lines.append("Consistency Review:")
            lines.append(f"  Verdict:             {self.consistency_review_status}")
            if self.consistency_findings_count is not None:
                lines.append(f"  Findings:            {self.consistency_findings_count}")
            lines += _bullets(self.beside_the_reasons(self.consistency_findings), _MAX_RENDERED_WARNINGS)

        if self.changes:
            lines.append("")
            lines.append("Changes:")
            for change in self.changes:
                if change.reason:
                    lines.append(f"- [{change.reason}] {change.description}")
                else:
                    lines.append(f"- {change.description}")

        if self.sources and self.sources_retrieved is None:
            lines.append("")
            lines.append("Sources:")
            for index, source in enumerate(self.sources, start=1):
                lines.append(f"[{index}] {source.title}")

        if self.source_integrity_status is not None or self.source_integrity_warnings is not None:
            lines.append("")
            lines.append("Source Integrity:")
            if self.source_integrity_status is not None:
                lines.append(f"  Status:              {self.source_integrity_status}")
            if self.source_integrity_warnings is not None:
                lines.append(f"  Warnings:            {self.source_integrity_warnings}")
            for finding in self.source_integrity_findings[:5]:
                if isinstance(finding, dict):
                    lines.append(
                        f"  - [{finding.get('source_id')}] {finding.get('source_title', '')[:50]}: "
                        f"Access {finding.get('access_status')}, Meta {finding.get('metadata_status')}"
                    )

        if self.local_outputs:
            lines.append("")
            lines.append("Local Deliverables:")
            for out in self.local_outputs:
                lines.append(f"  - [{out.get('format', '').upper()}] {out.get('path')}")

        if self.publication_results:
            lines.append("")
            lines.append("Publications:")
            for pub in self.publication_results:
                status_symbol = "✓" if pub.get("status") == "SUCCESS" else "✗"
                lines.append(f"  {status_symbol} Destination: {pub.get('destination_type')} ({pub.get('status')})")
                if pub.get("url"):
                    lines.append(f"    URL: {pub.get('url')}")
                if pub.get("artifact_id"):
                    lines.append(f"    ID:  {pub.get('artifact_id')}")

        # All of them, here and below: a list that is cut off would hide a fact that nobody checked.
        for title, remarks in (
            ("Warnings:", self.warnings),
            ("Only you can add:", self.gaps),
            ("Check these facts, which the model added:", self.facts_to_check),
            ("No source says these sentences, or only in part. Check them, unless they are your own conclusions:",
             self.sentences_without_source),
            # Where nothing was compared, the count above says it.
            ("These sentences were not compared with any source:",
             self.sentences_not_compared if self.sentences_compared else []),
            ("HowlWriter does not check these rules, or only in part:", self.unchecked_requirements),
        ):
            if remarks:
                lines += ["", title, *(f"  - {' '.join(remark.split())}" for remark in remarks)]

        lines.append("")
        lines.append(f"STATUS: {self.status}")
        for reason in self.reasons:
            lines += [f"  {reason.title}", *_bullets(reason.findings)]
        return "\n".join(lines)
