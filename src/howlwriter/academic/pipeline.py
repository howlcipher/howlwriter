"""The complete academic paper pipeline:
ASSIGNMENT -> RESEARCH -> DRAFT -> LENGTH CORRECTION -> OUTLINE CHECK ->
COVERAGE CHECK -> VERIFY -> HUMANIZE -> LINT -> RED PEN -> MEANING REVIEW ->
CONSISTENCY REVIEW -> REFERENCES -> REPORT.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
import re
import time
from typing import Any, Callable

from howlwriter.integration.improvement import observe, validation
from howlwriter.academic.citations import (
    AcademicCitationManager,
    CitationAnalysis,
    CitationWarning,
    CITATION_TOO_MANY_SOURCES,
)
from howlwriter.academic.consistency import (
    ConsistencyReviewResult,
    RealModelConsistencyReviewer,
    has_staged_content,
)
from howlwriter.academic.detection_coverage import evaluate_technique_detection_coverage
from howlwriter.academic.coverage import CoverageResult, check_requirements_coverage
from howlwriter.academic.length import (
    count_body_words,
    evaluate_word_count_bounds,
    resolve_length_bounds,
)
from howlwriter.academic.outline import OutlineResult, check_outline_conformance
from howlwriter.academic.redundancy import RedundancyResult, detect_redundancy
from howlwriter.academic.requirements import (
    apply_identifier_specificity_overrides,
    classify_requirements,
    is_identifier_fabrication_prohibition,
    is_source_fabrication_prohibition,
)
from howlwriter.academic.source_limits import broken_source_rule, resolve_source_limits
from howlwriter.academic.stated_rules import rules_of, unchecked_in_the_topic
from howlwriter.academic.materials_intake import apply_materials, resolve_materials_dir
from howlwriter.academic.research import AcademicResearcher
from howlwriter.academic.research_diagnostics import summarize as summarize_research
from howlwriter.academic.ai_disclosure import build_ai_use_statement
from howlwriter.academic.spec import AssignmentSpec, FormattingSpec, contradictions, load_assignment_spec
from howlwriter.domain.claim import VerificationStatus
from howlwriter.domain.generation_provenance import (
    GenerationProvenance,
    normalize_reviewer_independence,
    sha256_text as prov_sha256,
)
from howlwriter.integration.provenance_capture import ProvenanceRecorder
from howlwriter.outline.claims import (
    CONNECTIVE_PROSE,
    LOGICAL_EXPANSION,
    classify_addition,
    facts_to_check,
    review_additions,
)
from howlwriter.outline.coverage import (
    check_coverage,
    paragraph_structure_changed,
    preserved_violations,
)
from howlwriter.provenance.assemble import (
    build_contribution,
    save_provenance,
    summarize_outline,
)
from howlwriter.academic.grounding import review_claims
from howlwriter.academic.statements import review_statements
from howlwriter.academic.verifier import AcademicVerifier, VerificationSummary
from howlwriter.academic.writer import ModelAcademicWriter
from howlwriter.config.defaults import default_config
from howlwriter.config.schema import HowlWriterConfig
from howlwriter.diagnostic.run_record import (
    RunRecord,
    compute_sha256,
    generate_run_id,
)
from howlwriter.domain.document import Document
from howlwriter.domain.modes import WritingMode
from howlwriter.domain.provenance import ProvenanceGraph
from howlwriter.domain.report import Reason, WritingReport
from howlwriter.domain.source import (
    DEPTH_METADATA_ONLY,
    ORIGIN_AUTOMATIC_RESEARCH,
    FreshnessStatus,
    RELEVANCE_IRRELEVANT,
    Source,
)
from howlwriter.humanize.rewriter import ModelHumanizerRewriter, SafeRewriter
from howlwriter.integration.howlplane_bridge import get_howlplane_bridge
from howlwriter.integration.model_role import WritingRole
from howlwriter.linting.engine import LintEngine
from howlwriter.linting.rules import AI_STYLE_BANNED_WORD, RuleMatch
from howlwriter.citations.revalidation import citation_delta
from howlwriter.citations.verification import (
    CitationState,
    RecordFileProvider,
    registry_providers,
    verify_sources as verify_citation_metadata,
    worst_state,
)
from howlwriter.domain.genres import check_genre_conformance, parse_genre
from howlwriter.replies.grounding import GroundingState, SourcePost, check_reply
from howlwriter.replies.untrusted import scan_untrusted
from howlwriter.research.authority import SCHOLARLY_OR_AUTHORITATIVE, sources_of_another_kind
from howlwriter.review.leakage import detect_leakage
from howlwriter.redpen.critic import RedPenEngine, RedPenFinding
from howlwriter.review.meaning import (
    MeaningPreservationReviewer,
    RealModelMeaningReviewer,
    SemanticMeaningResult,
    findings_to_check,
    meaning_reasons,
)
from howlwriter.voice.selection import provenance_record, require_loaded

# A redundancy result is treated as a real deficiency (feeding NEEDS_REVIEW)
# only once it clears one of these thresholds -- a single incidental overlap
# is noise, not a rubric-evidence-restatement problem.
_REDUNDANCY_TABLE_RESTATEMENT_GATE = 1
_REDUNDANCY_NEAR_DUPLICATE_GATE = 2


def _normalize_claim_entries(entries: list[Any] | None) -> list[dict[str, Any]]:
    """Normalize a provider claim list without changing its semantics."""
    normalized: list[dict[str, Any]] = []
    for entry in entries or []:
        if isinstance(entry, dict):
            claim = str(entry.get("claim") or entry.get("claim_text") or "").strip()
            if not claim:
                continue
            source_id = str(entry.get("source_id") or "").strip()
            snippet = str(entry.get("evidence_snippet") or "").strip()
            default_basis = (
                f"retrieved source {source_id}" if source_id else "model inference"
            )
            normalized.append(
                {
                    "claim": claim,
                    "source_id": source_id,
                    "evidence_snippet": snippet,
                    "basis": str(entry.get("basis") or default_basis).strip(),
                }
            )
        elif isinstance(entry, str) and entry.strip():
            normalized.append({"claim": entry.strip(), "basis": "model inference"})
    return normalized


def _model_added_claims(
    claims_made: list[dict[str, Any]],
    claimed_additions: list[dict[str, Any]],
    outline: Any | None,
) -> list[dict[str, Any]]:
    """Conservatively separate all claims from model-introduced claims.

    The provider's explicit added-claims list is useful evidence but not
    trusted as the sole authority: omitted additions are recovered from
    claims-made, while claims traceable to an authorship outline are not
    relabelled as model contributions.
    """
    combined: dict[str, dict[str, Any]] = {}
    for entry in [*claims_made, *claimed_additions]:
        combined.setdefault(entry["claim"], entry)

    if outline is None:
        return list(combined.values())

    additions: list[dict[str, Any]] = []
    for entry in combined.values():
        classification = classify_addition(entry["claim"], outline).classification
        if classification not in (LOGICAL_EXPANSION, CONNECTIVE_PROSE):
            additions.append(entry)
    return additions


def _record_preserve_rejection(
    provenance: GenerationProvenance,
    *,
    stage: str,
    violations: list[Any],
) -> None:
    ids = [finding.node_id for finding in violations]
    event = {
        "stage": stage,
        "action": "REJECTED_CANDIDATE_AND_RETAINED_PRIOR_ARTIFACT",
        "preserved_ids": ids,
    }
    provenance.review.setdefault("preserve_guard", []).append(event)
    provenance.warnings.append(
        f"{stage} output was rejected because it altered or removed preserved "
        f"passage(s): {', '.join(ids)}. The prior artifact was retained."
    )


@dataclass
class AcademicPipelineResult:
    spec: AssignmentSpec
    final_document: Document
    sources: list[Source]
    provenance_graph: ProvenanceGraph
    verification_summary: VerificationSummary
    citation_analysis: CitationAnalysis
    outline_result: OutlineResult
    coverage_result: CoverageResult
    redundancy_result: RedundancyResult
    lint_matches: list[RuleMatch]
    red_pen_findings: list[RedPenFinding]
    semantic_meaning_result: SemanticMeaningResult | None
    consistency_review_result: ConsistencyReviewResult | None
    report: WritingReport
    #: Present only when an authorship outline drove the run.
    authorship_coverage: Any | None = None
    provenance: Any | None = None
    ai_use_statement: Any | None = None
    local_deliverables: list[Any] = field(default_factory=list)
    publish_result: Any | None = None
    source_integrity_report: Any | None = None
    #: Assignment-materials ledger (MaterialLedger) when a materials directory was used.
    materials_ledger: Any | None = None
    #: Structured outcome of external research lookups (ResearchDiagnostic list).
    research_diagnostics: list[Any] = field(default_factory=list)


def run_academic_pipeline(
    assignment: AssignmentSpec | str | Path | dict[str, Any] | None,
    *args: Any,
    **kwargs: Any,
) -> AcademicPipelineResult:
    """Public entry point. Guarantees the provenance recorder is released.

    The recorder is activated inside the pipeline body rather than around it,
    because the spec has to be resolved before the record can describe the run.
    That leaves an exception path where the ContextVar would stay set and the
    next run's model calls would be recorded against this one, so the reset is
    made unconditional here. The signature stays fully positional-compatible:
    every existing caller passes config and the rest positionally.
    """
    from howlwriter.integration.provenance_capture import reset_recorder

    try:
        with observe("document") as observation:
            result = _run_academic_pipeline(assignment, *args, **kwargs)
            if result.report.status != "READY":
                observation.result = "incomplete"
                observation.detail = "validation"
            if result.publish_result is not None and not result.publish_result.is_success:
                observation.result = "failed"
            return result
    finally:
        reset_recorder()


def _run_academic_pipeline(
    assignment: AssignmentSpec | str | Path | dict[str, Any] | None,
    config: HowlWriterConfig | None = None,
    existing_sources: list[Source] | None = None,
    deterministic_only: bool = False,
    custom_backend: Any | None = None,
    run_id: str | None = None,
    cwd: Path | str | None = None,
    max_length_retries: int = 2,
    stage_callback: Callable[[str, str, dict[str, Any]], None] | None = None,
    outline: Any | None = None,
    seed: int | None = None,
    verify_sources: bool = False,
    citation_records: list[str] | None = None,
    citation_providers: list[Any] | None = None,
    integrity_verifier: Any | None = None,
    output_dir: Path | str | None = None,
    output_formats: list[str] | None = None,
    publish_destination: str | None = None,
    publish: str | None = None,
    publish_title: str | None = None,
    publish_folder: str | None = None,
    publish_update_doc_id: str | None = None,
    update_doc_id: str | None = None,
    publish_update_mode: str = "create",
    update_mode: str | None = None,
    overwrite: bool = False,
    allow_unverified_publish: bool = False,
    allow_unverified: bool = False,
    materials_dir: Path | str | None = None,
    materials_exclude: list[Path | str] | None = None,
) -> AcademicPipelineResult:
    """Executes the full researched academic paper pipeline.

    An authorship outline, when supplied, is translated into the assignment
    spec rather than routed around it, so source relevance and sufficiency,
    evidence depth, identifier grounding, claim verification, APA formatting,
    requirement classification, the soft target against the hard ceiling,
    redundancy, consistency and quotation validation all still run. What the
    outline adds -- verbatim retention, ordering, claim-to-source assignment --
    is checked afterwards on the finished document.
    """
    start_time = time.time()
    active_run_id = run_id or generate_run_id()
    cfg = config or default_config()

    def _notify(stage_id: str, status: str, label: str, data: dict[str, Any] | None = None) -> None:
        """Report pipeline progress to an optional observer (the local web job
        manager). Never allowed to affect the pipeline: a misbehaving observer
        is swallowed, not propagated."""
        if stage_callback is not None:
            try:
                payload: dict[str, Any] = {"label": label}
                if data:
                    payload.update(data)
                stage_callback(stage_id, status, payload)
            except Exception:
                pass

    if assignment is None and outline is None:
        raise ValueError(
            "run_academic_pipeline needs either an assignment spec or an outline"
        )
    if assignment is None:
        # An outline carries the title, topic, length and requirements, so it
        # can stand alone. The bridge below fills the spec from it.
        spec = AssignmentSpec()
    elif isinstance(assignment, AssignmentSpec):
        spec = assignment
    else:
        spec = load_assignment_spec(assignment)

    recorder = ProvenanceRecorder(run_id=active_run_id)
    provenance = GenerationProvenance(
        run_id=active_run_id,
        workflow="paper-outline" if outline is not None else "paper",
        writing_mode="academic",
        outline_present=outline is not None,
        voice_profile=provenance_record(cfg),
    )
    if outline is not None:
        from howlwriter.academic.outline_bridge import (
            research_questions,
            spec_from_outline,
        )
        from howlwriter.outline.freedom import assess_freedom

        spec = spec_from_outline(outline, base=spec)
    # A spec (or an outline folded into it) may name a voice that no caller
    # resolved -- the web route and programmatic callers pass the spec as-is.
    # Resolve it strictly here rather than letting a bare name load nothing.
    if not cfg.voice_profile and spec.voice_profile:
        from howlwriter.voice.selection import apply_selection

        apply_selection(cfg, spec_value=spec.voice_profile, spec_source="spec", mode="academic")
        provenance.voice_profile = provenance_record(cfg)
    if outline is not None:
        assessment = assess_freedom(outline)
        provenance.generation_freedom = assessment.freedom.value
        provenance.outline_sha256 = prov_sha256(outline.to_json())
        provenance.outline_summary = summarize_outline(outline)
        provenance.research["requested"] = research_questions(outline)

    # Assignment materials: instructions/rubrics enrich requirements; extracted
    # reference text joins the evidence pool ahead of manually supplied sources.
    materials_intake = apply_materials(
        spec,
        existing_sources,
        resolve_materials_dir(spec, materials_dir, cwd),
        exclude=materials_exclude,
    )
    spec = materials_intake.spec
    # The outline and the material can add sentences that were not there when the assignment was read.
    if errors := contradictions(spec):
        raise ValueError(f"invalid assignment spec: {'; '.join(errors)}")
    existing_sources = materials_intake.sources
    material_scan = materials_intake.scan
    if material_scan is not None:
        provenance.research["materials"] = {
            "root_label": material_scan.ledger.root_label,
            "counts": material_scan.ledger.counts(),
            "derived_requirements": len(material_scan.ledger.derived_requirements),
        }
    recorder_token = recorder.activate()

    realization = None
    if cfg.voice_profile:
        from howlwriter.humanize.rewriter import _load_voice_profile
        from howlwriter.voice.realization import derive_structural_realization

        profile = _load_voice_profile(cfg.voice_profile)
        require_loaded(cfg, profile)
        provenance.voice_profile = provenance_record(cfg, loaded=profile is not None)
        if profile is not None:
            realization = derive_structural_realization(
                profile=profile,
                mode=WritingMode.ACADEMIC,
                outline=outline,
                target_words=resolve_length_bounds(spec).target_words,
                input_text=spec.topic,
                seed=seed,
                freedom=provenance.generation_freedom,
            )
            if realization:
                provenance.structural_realization = realization.to_dict()

    _notify("validate", "DONE", "Assignment Validated", {
        "title": spec.title,
        "topic": spec.topic,
        "target_words": resolve_length_bounds(spec).target_words,
        "minimum_sources": resolve_source_limits(spec).minimum,
    })

    bridge = get_howlplane_bridge()
    can_use_models = not deterministic_only and (
        bridge.is_available() or custom_backend is not None
    )

    # 1. RESEARCH & SOURCE COLLECTION
    _notify("research", "RUNNING", "Research & Source Discovery")
    t_res_start = time.time()
    researcher = AcademicResearcher(existing_sources=existing_sources)
    sources = researcher.execute_research(spec)
    researcher_duration = round(time.time() - t_res_start, 2)
    external_used = any(s.origin == ORIGIN_AUTOMATIC_RESEARCH for s in sources)
    if external_used:
        researcher_provider = "scholarly_api"
    elif sources:
        researcher_provider = "local_sources"
    else:
        researcher_provider = "none"
    research_summary = summarize_research(researcher.diagnostics)
    provenance.research["external_lookups"] = research_summary
    origin_counts: dict[str, int] = {}
    for s in sources:
        if s.origin:
            origin_counts[s.origin] = origin_counts.get(s.origin, 0) + 1

    if not sources:
        # If no sources found at all, create an honest fallback marker that is
        # explicitly not eligible for citation. It does not count toward the
        # minimum and cannot be used to support claims.
        sources = [
            Source(
                id="S001",
                title=f"Preliminary Research Notes: {spec.title}",
                authors=["Staff Researcher"],
                publication_date=None,
                retrieved_text=f"Core topic overview: {spec.topic}",
                relevance=RELEVANCE_IRRELEVANT,
                evidence_depth=DEPTH_METADATA_ONLY,
            )
        ]
    _notify("research", "DONE", "Research & Source Discovery", {
        "sources_count": len(sources),
        "duration": researcher_duration,
        "provider": researcher_provider,
    })

    # 2. DRAFTING (WRITER ROLE)
    _notify("drafting", "RUNNING", "Drafting Paper")
    t_writer_start = time.time()
    writer_provider: str | None = None
    writer_stated_claims: list[dict] = []
    writer_added_claims: list[dict] = []

    if can_use_models:
        writer = ModelAcademicWriter()
        draft_res = writer.draft_paper(
            spec,
            sources,
            config=cfg,
            cwd=cwd,
            custom_backend=custom_backend,
            run_id=active_run_id,
            realization=realization,
        )
        draft_doc = draft_res.document
        writer_provider = draft_res.provider
        provenance.warnings.extend(draft_res.warnings)
        writer_stated_claims = _normalize_claim_entries(draft_res.claims_stated)
        writer_added_claims = _normalize_claim_entries(draft_res.added_claims)
        provenance.added_claims = _model_added_claims(
            writer_stated_claims, writer_added_claims, outline
        )
    else:
        # Deterministic drafting fallback: structured sections with evidence placeholders
        body_sections: list[str] = [f"# {spec.title}\n"]
        for topic in spec.outline:
            body_sections.append(f"## {topic}\n\nAnalysis and discussion of {topic.lower()}.")
        if outline is not None:
            body_sections[1:1] = [
                node.text for node in outline.preserved() if node.text.strip()
            ]
        body_text = "\n\n".join(body_sections)
        draft_doc = Document.parse(body_text, title=spec.title, mode=WritingMode.ACADEMIC)

    initial_preserve_violations = preserved_violations(outline, draft_doc.text)
    if initial_preserve_violations:
        ids = ", ".join(f.node_id for f in initial_preserve_violations)
        raise RuntimeError(
            "Academic writer violated the verbatim-preserve contract for "
            f"outline passage(s): {ids}. No altered artifact was accepted."
        )

    writer_duration = round(time.time() - t_writer_start, 2)
    _notify("drafting", "DONE", "Drafting Paper", {
        "duration": writer_duration,
        "provider": writer_provider,
        "claims_stated": len(writer_stated_claims),
    })

    # 3. WORD COUNT & BOUNDED LENGTH CORRECTION
    _notify("length_check", "RUNNING", "Word Count & Length Check")
    bounds = resolve_length_bounds(spec)
    provenance.warnings.extend(
        f'The assignment says "{text}", but its settings or another sentence set the length to '
        f"{bounds.target_words} words." for text in bounds.other_aims)
    actual_words = count_body_words(draft_doc.text)
    min_words, max_words = bounds.min_words, bounds.max_words
    wc_status, wc_reason = evaluate_word_count_bounds(
        actual_words,
        bounds.min_words,
        bounds.max_words,
        bounds.target_words,
        hard_max_words=bounds.hard_max_words,
    )

    pre_correction_redundancy = detect_redundancy(draft_doc)

    if can_use_models and wc_status != "PASS" and max_length_retries > 0:
        retries = 0
        while retries < max_length_retries and wc_status != "PASS":
            direction = "EXPAND" if wc_status == "TOO_SHORT" else "TIGHTEN"
            corr_res = ModelAcademicWriter().correct_length(
                draft_doc,
                spec,
                sources,
                direction=direction,
                current_words=actual_words,
                cwd=cwd,
                custom_backend=custom_backend,
                run_id=active_run_id,
                redundancy_hint=(
                    pre_correction_redundancy if direction == "TIGHTEN" else None
                ),
            )
            candidate_doc = corr_res.document
            provenance.warnings.extend(corr_res.warnings)
            violations = preserved_violations(outline, candidate_doc.text)
            if violations:
                _record_preserve_rejection(
                    provenance, stage="length_correction", violations=violations
                )
                break
            draft_doc = candidate_doc
            actual_words = count_body_words(draft_doc.text)
            wc_status, wc_reason = evaluate_word_count_bounds(
                actual_words,
                bounds.min_words,
                bounds.max_words,
                bounds.target_words,
                hard_max_words=bounds.hard_max_words,
            )
            retries += 1

    _notify("length_check", "DONE", "Word Count & Length Check", {
        "actual_words": actual_words,
        "target_words": bounds.target_words,
        "min_words": bounds.min_words,
        "max_words": bounds.max_words,
        "hard_max_words": bounds.hard_max_words,
        "status": wc_status,
        "reason": wc_reason,
    })

    # 4. OUTLINE CONFORMANCE CHECK
    _notify("outline_check", "RUNNING", "Outline Conformance")
    outline_res = check_outline_conformance(draft_doc, spec.outline)
    _notify("outline_check", "DONE", "Outline Conformance", {
        "status": outline_res.status,
        "required": outline_res.required_topics_count,
        "present": outline_res.present_topics_count,
    })

    # 4a. REQUIREMENT CLASSIFICATION & GROUNDING CORPUS (shared by coverage
    # and identifier verification below -- see academic/requirements.py for
    # why positive/prohibition/length/style requirements are routed to
    # different validators instead of all being scored by word overlap).
    grounding_texts = [s.retrieved_text or "" for s in sources]
    grounding_texts.extend([spec.topic, *spec.requirements, *spec.known_identifiers])
    req_buckets = classify_requirements(rules_of(spec))
    req_buckets.unchecked += unchecked_in_the_topic(spec)

    # 4b. MINIMUM-SUFFICIENT-COVERAGE CHECK (positive requirements only --
    # prohibition/length/style requirements are scored by their own
    # dedicated validators below, not by word overlap).
    coverage_res = check_requirements_coverage(draft_doc, req_buckets.positive)
    coverage_res = apply_identifier_specificity_overrides(
        coverage_res, draft_doc, grounding_texts
    )

    # 4c. REDUNDANCY CHECK (final, post-correction)
    redundancy_res = detect_redundancy(draft_doc)
    has_redundancy_deficiency = (
        sum(1 for f in redundancy_res.findings if f.kind == "table_restatement")
        >= _REDUNDANCY_TABLE_RESTATEMENT_GATE
        or sum(1 for f in redundancy_res.findings if f.kind == "near_duplicate_paragraph")
        >= _REDUNDANCY_NEAR_DUPLICATE_GATE
    )

    # 5. CLAIM VERIFICATION & PROVENANCE GRAPH
    _notify("claim_verification", "RUNNING", "Claim & Provenance Verification")
    verifier = AcademicVerifier()
    provenance_graph, verif_summary = verifier.build_provenance_and_verify(
        draft_doc,
        sources,
        stated_claims=writer_stated_claims,
        additional_grounding_texts=[spec.topic, *spec.requirements, *spec.known_identifiers],
        spec=spec,
    )
    if can_use_models and bridge.is_role_configured(WritingRole.FINAL_REVIEWER):
        def ask_reviewer(prompt: str, stage: str = "claim_review") -> Any:
            return bridge.execute_writing_role(
                role=WritingRole.FINAL_REVIEWER, prompt=prompt, timeout_seconds=300, cwd=cwd,
                custom_backend=custom_backend, context={"stage": stage, "run_id": active_run_id},
            )

        verif_summary.model_review = review_claims(provenance_graph, sources, ask_reviewer)
        if failure := review_statements(
                verif_summary.statements, sources, lambda prompt: ask_reviewer(prompt, "statement_review")):
            provenance.warnings.append(f"Sentences without a citation were not all compared: {failure}.")
        verif_summary.count_claims(provenance_graph)
        if claim_reviewer := verif_summary.model_review.provider:
            provenance.reviewer_independence_by_stage["claim_review"] = (
                "SAME_PROVIDER" if claim_reviewer == writer_provider else "INDEPENDENT")
    if verif_summary.supported_claims and not (verif_summary.model_review and verif_summary.model_review.reviewed):
        provenance.warnings.append(
            "Only fixed rules compared the claims with their sources. They do not notice a sentence that turns "
            "the meaning of its source round or names the wrong actor.")
    unsupported_ids = {c.id for c in provenance_graph.unsupported_claims()}
    supported_additions = {
        claim.text
        for claim in provenance_graph.claims.values()
        if claim.id not in unsupported_ids
    }
    claim_review = review_additions(
        provenance.added_claims,
        outline,
        research_backed=True,
        supported_claims=supported_additions,
    )
    provenance.review["model_additions"] = claim_review.to_dict()
    provenance.warnings.extend(claim_review.notes)
    source_integrity_report = None
    if verify_sources:
        from howlwriter.research.integrity import SourceIntegrityVerifier

        _notify("source_integrity", "RUNNING", "Source Integrity Verification")
        verifier_int = integrity_verifier or SourceIntegrityVerifier()
        source_integrity_report = verifier_int.verify_all(sources)
        verif_summary.source_integrity_findings = [
            f.to_dict() for f in source_integrity_report.findings
        ]
        for f in source_integrity_report.findings:
            if f.severity in ("BLOCKING", "WARNING"):
                verif_summary.source_integrity_warnings.extend(f.diagnostics)
        _notify("source_integrity", "DONE", "Source Integrity Verification", {
            "status": source_integrity_report.status,
            "blocking": source_integrity_report.blocking_count,
            "warnings": source_integrity_report.warning_count,
        })

    _notify("claim_verification", "DONE", "Claim & Provenance Verification", {
        "supported": verif_summary.supported_claims,
        "partially_supported": verif_summary.partially_supported_claims,
        "unsupported": verif_summary.unsupported_claims,
        "contradicted": verif_summary.contradicted_claims,
        "freshness_warnings": len(verif_summary.freshness_warnings),
        "source_integrity_warnings": len(verif_summary.source_integrity_warnings),
        "total_claims": len(provenance_graph.claims),
    })

    # 6. HUMANIZE (ACADEMIC CONTEXT)
    _notify("humanizing", "RUNNING", "Safe Prose Humanizing")
    lint_before = LintEngine().run(draft_doc, cfg)
    humanizer_provider: str | None = None
    humanize_duration: float | None = None

    if can_use_models and bridge.is_role_configured(WritingRole.HUMANIZER):
        humanize_res = ModelHumanizerRewriter().rewrite(
            draft_doc,
            cfg,
            cwd=cwd,
            custom_backend=custom_backend,
            run_id=active_run_id,
            realization=realization,
        )
        candidate_doc = humanize_res.document
        provenance.warnings.extend(humanize_res.warnings)
        violations = preserved_violations(outline, candidate_doc.text)
        structure_changed = bool(
            realization
            and realization.guidance_level == "none"
            and paragraph_structure_changed(draft_doc.text, candidate_doc.text)
        )
        if violations:
            _record_preserve_rejection(
                provenance, stage="humanizer", violations=violations
            )
            transformed_doc = draft_doc
        elif structure_changed:
            provenance.review.setdefault("authority_guard", []).append(
                {
                    "stage": "humanizer",
                    "action": "REJECTED_CANDIDATE_AND_RETAINED_PRIOR_ARTIFACT",
                    "near_complete_structure_changed": True,
                }
            )
            provenance.warnings.append(
                "Humanizer output was rejected because it restructured a "
                "near-complete draft whose authority level permits no sampled "
                "structural rewrite. The prior artifact was retained."
            )
            transformed_doc = draft_doc
        else:
            transformed_doc = candidate_doc
        humanizer_provider = humanize_res.provider
        humanize_duration = humanize_res.duration_seconds
    else:
        safe_res = SafeRewriter().rewrite(draft_doc, cfg)
        candidate_doc = safe_res.document
        violations = preserved_violations(outline, candidate_doc.text)
        structure_changed = bool(
            realization
            and realization.guidance_level == "none"
            and paragraph_structure_changed(draft_doc.text, candidate_doc.text)
        )
        if violations:
            _record_preserve_rejection(
                provenance, stage="safe_rewriter", violations=violations
            )
            transformed_doc = draft_doc
        elif structure_changed:
            provenance.review.setdefault("authority_guard", []).append(
                {
                    "stage": "safe_rewriter",
                    "action": "REJECTED_CANDIDATE_AND_RETAINED_PRIOR_ARTIFACT",
                    "near_complete_structure_changed": True,
                }
            )
            provenance.warnings.append(
                "Safe rewriter output was rejected because it restructured a "
                "near-complete draft. The prior artifact was retained."
            )
            transformed_doc = draft_doc
        else:
            transformed_doc = candidate_doc
    _notify("humanizing", "DONE", "Safe Prose Humanizing", {
        "provider": humanizer_provider or "deterministic",
        "duration": humanize_duration,
    })

    # 7. LINT & RED PEN ON TRANSFORMED DOCUMENT
    _notify("lint_redpen", "RUNNING", "Deterministic Lint & Red Pen")
    lint_after = LintEngine().run(transformed_doc, cfg)
    claims_for_redpen = list(provenance_graph.claims.values())
    red_pen_findings = RedPenEngine().critique(transformed_doc, claims=claims_for_redpen)
    _notify("lint_redpen", "DONE", "Deterministic Lint & Red Pen", {
        "lint_count": len(lint_after),
        "red_pen_count": len(red_pen_findings),
    })

    # 8. MEANING / SEMANTIC REVIEW
    _notify("meaning_review", "RUNNING", "Meaning Preservation Review")
    meaning_det = MeaningPreservationReviewer().compare(draft_doc, transformed_doc)
    semantic_res: SemanticMeaningResult | None = None
    meaning_reviewer_provider: str | None = None
    reviewer_independence: str | None = None
    meaning_review_duration: float | None = None

    if can_use_models and bridge.is_role_configured(WritingRole.FINAL_REVIEWER):
        semantic_res = RealModelMeaningReviewer().compare(
            draft_doc,
            transformed_doc,
            humanizer_provider=humanizer_provider,
            cwd=cwd,
            custom_backend=custom_backend,
            run_id=active_run_id,
        )
        meaning_reviewer_provider = semantic_res.provider
        reviewer_independence = normalize_reviewer_independence(
            semantic_res.independence_status
        )
        if getattr(semantic_res, "fallback_record", None):
            provenance.reviewer_fallbacks.append(semantic_res.fallback_record)
        provenance.reviewer_independence_by_stage["meaning_review"] = (
            reviewer_independence or "UNKNOWN"
        )
        meaning_review_duration = semantic_res.duration_seconds
    elif humanizer_provider is not None:
        reviewer_independence = "NO_REVIEWER"
        provenance.reviewer_independence_by_stage["meaning_review"] = "NO_REVIEWER"

    # 8b. CONSISTENCY REVIEW (sequence/dependency + heading/label + citation fit)
    consistency_res: ConsistencyReviewResult | None = None
    if can_use_models and bridge.is_role_configured(WritingRole.FINAL_REVIEWER):
        consistency_res = RealModelConsistencyReviewer().review(
            transformed_doc,
            sources,
            staged_content_detected=has_staged_content(transformed_doc),
            cwd=cwd,
            custom_backend=custom_backend,
            run_id=active_run_id,
        )
        if getattr(consistency_res, "fallback_record", None):
            provenance.reviewer_fallbacks.append(consistency_res.fallback_record)
            consistency_indep = normalize_reviewer_independence(
                consistency_res.fallback_record.independence_status
            )
        else:
            reviewer, author = consistency_res.provider, humanizer_provider or writer_provider
            consistency_indep = (
                "NO_REVIEWER" if not reviewer
                else "UNKNOWN" if not author
                else "SAME_PROVIDER" if reviewer == author
                else "INDEPENDENT_PROVIDER"
            )
        provenance.reviewer_independence_by_stage["consistency_review"] = consistency_indep
    else:
        provenance.reviewer_independence_by_stage["consistency_review"] = "NO_REVIEWER"
    reviewer_independence = provenance.reviewer_independence()
    _notify("meaning_review", "DONE", "Meaning Preservation Review", {
        "deterministic_status": meaning_det.status,
        "semantic_status": semantic_res.verdict if semantic_res else None,
        "reviewer_provider": meaning_reviewer_provider,
        "independence": reviewer_independence,
        "consistency_status": consistency_res.verdict if consistency_res else None,
    })

    # 9. APA 7 CITATIONS & REFERENCES SECTION ATTACHMENT
    _notify("citations_references", "RUNNING", "APA 7 Citations & References")
    citation_mgr = AcademicCitationManager()
    citation_analysis = citation_mgr.analyze_and_build_references(
        transformed_doc, sources
    )
    final_document = citation_mgr.attach_references(
        transformed_doc, citation_analysis
    )

    # Surface a non-blocking warning when a spec sets an upper bound on sources
    # and the paper exceeds it. This helps short-form assignments (e.g.,
    # discussion posts) avoid reference bloat without failing the run.
    max_sources = spec.source_requirements.maximum_sources
    if max_sources is not None and len(citation_analysis.used_sources) > max_sources:
        citation_analysis.warnings.append(
            CitationWarning(
                code=CITATION_TOO_MANY_SOURCES,
                field="references",
                message=(
                    f"Paper cites {len(citation_analysis.used_sources)} sources, "
                    f"but the assignment sets a maximum of {max_sources}. Consider "
                    "focusing the reference list on the most relevant sources."
                ),
            )
        )

    final_preserve_violations = preserved_violations(outline, final_document.text)
    if final_preserve_violations:
        ids = ", ".join(f.node_id for f in final_preserve_violations)
        raise RuntimeError(
            "A post-processing stage violated the verbatim-preserve contract "
            f"for passage(s): {ids}. No altered final artifact was accepted."
        )
    _notify("citations_references", "DONE", "APA 7 Citations & References", {
        "in_text_citations": citation_analysis.in_text_citation_count,
        "references_count": len(citation_analysis.used_sources),
        "warnings_count": len(citation_analysis.warnings),
    })

    # 9b. CITATION METADATA against authoritative records (with --verify-sources). A resolving
    # DOI is not evidence that author, year and edition are right, so this compares them.
    citation_metadata_state: CitationState | None = None
    citation_metadata_summary: list[dict[str, Any]] = []
    if verify_sources:
        providers = list(citation_providers) if citation_providers is not None else [
            *[RecordFileProvider(path, name=Path(path).name) for path in (citation_records or [])],
            *registry_providers(),
        ]
        verifications = verify_citation_metadata(list(citation_analysis.used_sources), providers)
        citation_metadata_summary = [v.to_summary() for v in verifications]
        citation_metadata_state = worst_state(verifications) if verifications else None

    # 10. FINAL READINESS. Each check that holds the paper back is a reason with what it found, and the
    # reasons decide the status, so that no paper is held back without one. Notes hold nothing back: a
    # length over the target but under a hard maximum, a review that passes with warnings, and text in a
    # source that looks like an instruction.
    banned_word_count = sum(
        1 for m in lint_after if m.rule_code == AI_STYLE_BANNED_WORD
    )
    ai_style_count = len(lint_after) - banned_word_count

    # Technique detection coverage validation
    attack_ids = sorted(set(re.findall(r"\bT\d{4}(?:\.\d{3})?\b", final_document.body_text)))
    requires_detection = any(
        any(k in r.lower() for k in ("detection", "telemetry", "defensive", "sensor", "observability", "logging", "choke point"))
        for r in (spec.requirements or []) + [spec.topic, spec.title]
    )
    if requires_detection and attack_ids:
        detection_summary = evaluate_technique_detection_coverage(final_document, attack_ids)
        if detection_summary.status == "FAIL":
            for m in detection_summary.missing_techniques:
                verif_summary.identifier_warnings.append(
                    f"Technique detection coverage missing for {m}: no mapped detection telemetry or observability analysis."
                )

    # Internal workflow commentary in reader-facing prose (provenance notes,
    # status codes, task instructions) holds the paper for human review; the
    # detector reports and never edits, so the author decides what stays.
    genre = parse_genre(spec.genre)
    leakage_findings = detect_leakage(final_document.text, genre=genre.value if genre else "")
    genre_findings = check_genre_conformance(final_document.text, genre)
    # Instruction-like text inside retrieved sources is reported, not acted on, and does not hold the paper
    # by itself: a source about prompt injection legitimately quotes such text.
    source_instruction_hits = sum(1 for src in sources if src.retrieved_text and scan_untrusted(src.retrieved_text))
    reply_grounding = None
    if genre is not None and genre.value == "academic_peer_reply":
        reply_grounding = check_reply(
            final_document.text,
            [SourcePost(text=p.get("text", ""), author=p.get("author", ""), label=p.get("label", ""))
             for p in (spec.peer_posts or [])],
            min_words=bounds.min_words, max_words=bounds.max_words,
            extra_quotable_text=" ".join(s.retrieved_text or "" for s in sources),
        )
    # Re-check citations on the text that will actually ship: a transformation after the
    # draft (humanizing, editing) may have dropped, added or changed one.
    citation_changes = [c for c in citation_delta(draft_doc.text, final_document.text).changes
                        if c.severity != "info"]
    authorship_coverage = None
    if outline is not None:
        authorship_coverage = check_coverage(outline, final_document.text)
        provenance.coverage = authorship_coverage.to_dict()

    reasons: list[Reason] = []

    def hold(category: str, title: str, findings: Iterable[str], severity: str = "warning") -> None:
        reasons.append(Reason(category, title, list(dict.fromkeys(findings)), severity))

    if wc_status in ("TOO_SHORT", "HARD_LIMIT_FAILURE"):
        hold("WORD_COUNT", "The length is outside the limits",
             [wc_reason, *(f'About the length the assignment says: "{text}"' for text in bounds.stated)])
    if outline_res.status != "PASS":
        hold("OUTLINE", "Topics of the outline are missing",
             [topic.topic for topic in outline_res.topic_results if topic.status != "PASS"])
    cites = bool(citation_analysis.used_sources)
    if coverage_res.status != "PASS" or req_buckets.citation and not cites:
        hold("OUTLINE", "Requirements are not covered",
             [item.requirement for item in coverage_res.requirement_results if item.status != "PASS"]
             + ([] if cites else req_buckets.citation))
    if authorship_coverage is not None and authorship_coverage.status == "FAIL":
        hold("OUTLINE", "The text does not follow the outline", authorship_coverage.problems)
    cited, minimum = len(citation_analysis.used_sources), resolve_source_limits(spec).minimum
    in_text = citation_analysis.in_text_citation_count
    broken_rules = {text: broken_source_rule(text, citation_analysis.used_sources, in_text)
                    for text in [*req_buckets.sources, *req_buckets.length]}
    broken_lines = [line for lines in broken_rules.values() for line in lines]
    if cited < minimum:
        hold("RESEARCH_SUFFICIENCY", "Too few sources are cited",
             [f"Cited: {cited}. Required: {minimum}. Collected: {len(sources)}.", *broken_lines], "critical")
    elif broken_lines:
        hold("RESEARCH_SUFFICIENCY", "The sources may not be what the assignment asks for", broken_lines)
    if spec.source_requirements.scholarly_or_authoritative:
        if doubts := sources_of_another_kind(citation_analysis.used_sources, SCHOLARLY_OR_AUTHORITATIVE):
            hold("RESEARCH_SUFFICIENCY", f"Cited sources may not be {SCHOLARLY_OR_AUTHORITATIVE}", doubts)
    # An in-text citation that resolves to no collected source is either
    # fabricated or orphaned. Either way the paper is not ready.
    unmatched = citation_analysis.unmatched_in_text_citations
    if unmatched:
        near = citation_analysis.near_misses
        hold("CITATIONS", "Citations fit none of the collected sources",
             [f"{raw}: {near[raw]}" if raw in near else raw for raw in unmatched], "critical")
    # A citation without a source fits no reference entry either, which is said once.
    changed = [change for change in citation_changes if change.before not in unmatched]
    if changed:
        hold("CITATIONS", "Citations changed in the edit or do not fit the reference list",
             [change.message for change in changed])
    if citation_metadata_state not in (None, CitationState.VERIFIED):
        hold("CITATIONS", "Records do not confirm the cited works", [
            f"{work.title}: {finding}"
            for work in verifications if work.state is not CitationState.VERIFIED
            for finding in [f.message for f in work.findings if f.severity != "info"]
            or [f.message for f in work.findings]
        ], "blocked" if citation_metadata_state is CitationState.MISMATCH else "warning")
    if verif_summary.unsupported_claims or verif_summary.contradicted_claims:
        hold("SOURCE_CLAIM_SUPPORT", "Claims without support in the sources", [
            " ".join([claim.text, *(item.notes for item in provenance_graph.evidence_for_claim(claim.id))])
            for claim in provenance_graph.claims.values()
            if claim.verification_status in (VerificationStatus.UNSUPPORTED, VerificationStatus.CONTRADICTED)
        ], "critical")
    if contradicted := verif_summary.statements_with("contradicted"):
        hold("SOURCE_CLAIM_SUPPORT", "Sentences without a citation that a source contradicts", [
            f'{one.text} {one.source_id} says: "{one.quote}"' for one in contradicted], "critical")
    if verif_summary.partially_supported_claims:
        hold("SOURCE_CLAIM_SUPPORT", "Claims that the sources carry only in part", [
            " ".join([claim.text, *(item.notes for item in provenance_graph.evidence_for_claim(claim.id))])
            for claim in provenance_graph.claims.values()
            if claim.verification_status == VerificationStatus.PARTIALLY_SUPPORTED
        ])
    if verif_summary.model_review and verif_summary.model_review.unanswered:
        hold("SOURCE_CLAIM_SUPPORT", "Claims that no reviewer compared with their source",
             [f"{verif_summary.model_review.unanswered} claims passed the rules only. "
              f"{verif_summary.model_review.error}".strip()])
    if claim_review.blocks_readiness:
        hold("SOURCE_CLAIM_SUPPORT", "The writer added facts without a source",
             facts_to_check(claim_review, supported_additions), "critical")
    if verif_summary.quotation_warnings:
        hold("SOURCE_CLAIM_SUPPORT", "Quotations are in none of the sources",
             verif_summary.quotation_warnings)
    if verif_summary.identifier_warnings:
        hold("SOURCE_CLAIM_SUPPORT", "Exact details are in none of the sources",
             verif_summary.identifier_warnings)
    outdated = [f for f in verif_summary.freshness_findings if f.severity != "PASS"]
    if outdated:
        hold("SOURCE_CLAIM_SUPPORT", "Sources may be out of date for what they support",
             [f'{f.source_title or f.source_id}: {f.reason} "{f.claim_text}"' for f in outdated],
             "blocked" if any(f.severity == "BLOCKED" for f in outdated) else "warning")
    doubtful = [f for f in verif_summary.source_integrity_findings
                if f["severity"] in ("BLOCKING", "WARNING")]
    if doubtful:
        hold("SOURCE_INTEGRITY", "Sources could not be confirmed",
             [" ".join([f"{f['source_title']}:", *filter(None, f["diagnostics"])]) for f in doubtful],
             "blocked" if any(f["severity"] == "BLOCKING" for f in doubtful) else "warning")
    reasons += meaning_reasons(meaning_det, semantic_res, by_model=humanizer_provider is not None)
    if consistency_res is not None and consistency_res.verdict == "FAIL":
        hold("SEMANTIC_REVIEW", "The review of the consistency did not pass",
             [f.description for f in consistency_res.findings if f.severity != "info"]
             or filter(None, [consistency_res.rationale]))
    if leakage_findings:
        hold("OTHER", "Working notes are left in the text",
             [f'{finding.message} "{finding.sentence}"' for finding in leakage_findings])
    if genre_findings:
        hold("OTHER", "The text does not fit its kind", [finding.message for finding in genre_findings])
    if reply_grounding is not None and reply_grounding.state is not GroundingState.GROUNDED:
        hold("OTHER", "The reply does not rest on the post it answers",
             [finding.message for finding in reply_grounding.findings if finding.severity != "info"])
    if has_redundancy_deficiency:
        hold("OTHER", "The text repeats itself", [finding.description for finding in redundancy_res.findings])
    if humanizer_provider is not None and banned_word_count:
        hold("OTHER", "Banned words are left in the text",
             [match.matched_text for match in lint_after if match.rule_code == AI_STYLE_BANNED_WORD])

    severities, categories = {r.severity for r in reasons}, {r.category for r in reasons}
    final_status = "BLOCKED" if "blocked" in severities else "NEEDS_REVIEW" if reasons else "READY"

    validation("format", not (genre_findings or outline_res.status != "PASS"))
    if "CITATIONS" in categories:
        validation("citations", False)
    else:
        validation("citations", True if citation_metadata_state is CitationState.VERIFIED else None)
    validation("fidelity", not categories & {"SOURCE_CLAIM_SUPPORT", "SOURCE_INTEGRITY"})
    validation("meaning", meaning_det.status == "PASS")

    total_duration = round(time.time() - start_time, 2)
    _notify("final_report", "DONE", "Final Report & Dogfood Record", {
        "status": final_status,
        "run_id": active_run_id,
        "total_duration": total_duration,
    })

    # 10b. REQUIREMENT-BUCKET OBSERVABILITY: how many rules of each kind are kept, and which ones
    # nothing checks. These are figures, not further gates: what holds the paper back is in `reasons`.
    prohibitions = {
        rule: verif_summary.identifier_warnings if is_identifier_fabrication_prohibition(rule) else unmatched
        for rule in req_buckets.prohibition
        if is_identifier_fabrication_prohibition(rule) or is_source_fabrication_prohibition(rule)}
    prohibition_requirements_count = len(prohibitions) or None
    prohibition_requirements_passed = (
        sum(not found for found in prohibitions.values()) if prohibitions else None)
    unchecked_requirements = [
        *(rule for rule in req_buckets.prohibition if rule not in prohibitions), *req_buckets.unchecked]
    source_requirements_count = len(req_buckets.sources) or None
    source_requirements_passed = (
        sum(not broken_rules[rule] for rule in req_buckets.sources) if req_buckets.sources else None)
    citation_requirements_count = len(req_buckets.citation) or None
    citation_requirements_passed = (
        len(req_buckets.citation) if cites and not unmatched else 0) if req_buckets.citation else None

    length_requirement_items_count = len(req_buckets.length) or None
    length_requirement_items_passed = (
        sum(wc_status in ("PASS", "TARGET_MISS") and rule not in bounds.other_aims and not broken_rules[rule]
            for rule in req_buckets.length)
        if req_buckets.length
        else None
    )

    style_requirements_count = len(req_buckets.style) or None
    style_requirements_passed = (
        (0 if has_redundancy_deficiency else len(req_buckets.style))
        if req_buckets.style
        else None
    )

    report = WritingReport(
        status=final_status,
        reasons=reasons,
        run_id=active_run_id,
        mode="academic",
        writer_provider=writer_provider,
        researcher_provider=researcher_provider,
        humanizer_provider=humanizer_provider,
        meaning_reviewer_provider=meaning_reviewer_provider,
        reviewer_independence=reviewer_independence,
        lint_before_count=len(lint_before),
        lint_after_count=len(lint_after),
        banned_words=banned_word_count,
        ai_style_warnings=ai_style_count,
        workflow_leakage_findings=len(leakage_findings),
        citation_changes_after_edit=len(citation_changes),
        citation_metadata_status=(citation_metadata_state.value if citation_metadata_state
                                  else ("NOT_APPLICABLE" if verify_sources else None)),
        citation_metadata_findings=citation_metadata_summary,
        sources_with_instruction_like_text=source_instruction_hits,
        genre_findings=len(genre_findings) if genre else None,
        reply_grounding=reply_grounding.state.value if reply_grounding else None,
        reply_grounding_findings=len(reply_grounding.findings) if reply_grounding else None,
        meaning_preservation=meaning_det.status,
        semantic_meaning_status=semantic_res.verdict if semantic_res else None,
        meaning_findings=findings_to_check(meaning_det, semantic_res),
        consistency_review_status=consistency_res.verdict if consistency_res else None,
        consistency_findings_count=(
            len(consistency_res.findings) if consistency_res else None
        ),
        consistency_findings=[f.description for f in consistency_res.findings] if consistency_res else [],
        target_words=bounds.target_words,
        min_words=min_words,
        max_words=max_words,
        hard_max_words=bounds.hard_max_words,
        target_pages_min=spec.length_constraints.target_page_min,
        target_pages_max=spec.length_constraints.target_page_max,
        max_pages=spec.length_constraints.max_pages,
        actual_body_words=actual_words,
        word_count_status=wc_status,
        required_outline_topics=outline_res.required_topics_count,
        present_outline_topics=outline_res.present_topics_count,
        outline_status=outline_res.status,
        required_criteria_count=coverage_res.required_count,
        present_criteria_count=coverage_res.present_count,
        requirements_coverage_status=coverage_res.status,
        prohibition_requirements_count=prohibition_requirements_count,
        prohibition_requirements_passed=prohibition_requirements_passed,
        source_requirements_count=source_requirements_count,
        source_requirements_passed=source_requirements_passed,
        citation_requirements_count=citation_requirements_count,
        citation_requirements_passed=citation_requirements_passed,
        unchecked_requirements=unchecked_requirements,
        length_requirement_items_count=length_requirement_items_count,
        length_requirement_items_passed=length_requirement_items_passed,
        style_requirements_count=style_requirements_count,
        style_requirements_passed=style_requirements_passed,
        redundancy_findings_count=len(redundancy_res.findings),
        sources_retrieved=len(sources),
        sources_used=len(citation_analysis.used_sources),
        sources_required=minimum,
        supported_claims=verif_summary.supported_claims,
        partially_supported_claims=verif_summary.partially_supported_claims,
        unsupported_claims=verif_summary.unsupported_claims,
        contradicted_claims=verif_summary.contradicted_claims,
        sentences_compared=len(verif_summary.statements) - len(verif_summary.not_compared),
        sentences_not_compared=[one.text for one in verif_summary.not_compared],
        sentences_without_source=[
            f"{one.text} ({one.reason or 'no source says it'})"
            for one in verif_summary.statements_with("not_stated", "partly")],
        quotation_warnings=len(verif_summary.quotation_warnings),
        identifier_warnings=len(verif_summary.identifier_warnings),
        freshness_warnings=len(verif_summary.freshness_warnings) or None,
        freshness_findings=[f.to_dict() for f in verif_summary.freshness_findings],
        citation_style=spec.citation_style,
        in_text_citations=citation_analysis.in_text_citation_count,
        reference_entries=len(citation_analysis.used_sources),
        citation_warnings=len(citation_analysis.warnings),
        citation_warning_messages=[w.message for w in citation_analysis.warnings],
        unmatched_in_text_citations=list(
            citation_analysis.unmatched_in_text_citations
        ),
        writer_duration_seconds=writer_duration,
        researcher_duration_seconds=researcher_duration,
        humanizer_duration_seconds=humanize_duration,
        meaning_reviewer_duration_seconds=meaning_review_duration,
        total_duration_seconds=total_duration,
        sources=citation_analysis.used_sources or sources,
        source_integrity_status=source_integrity_report.status if source_integrity_report else None,
        source_integrity_warnings=len(verif_summary.source_integrity_warnings) if verif_summary.source_integrity_warnings else None,
        source_integrity_findings=verif_summary.source_integrity_findings,
        source_origin_counts=origin_counts or None,
        materials_summary=material_scan.ledger.counts() if material_scan else None,
        research_diagnostics=research_summary if researcher.diagnostics else None,
        warnings=list(provenance.warnings),
        gaps=list(provenance.gaps),
        facts_to_check=facts_to_check(claim_review, supported_additions),
    )
    from howlwriter.evaluation.personal import attach_voice_match

    with observe("voice") as voice_observation:
        attach_voice_match(report, cfg.voice_profile, final_document.text)
        if report.voice_match is None:
            voice_observation.result = "unavailable"
        else:
            voice_observation.voice_match_bps = round(report.voice_match * 10000)

    # 11. RECORD DOGFOOD DIAGNOSTIC ARTIFACT
    record = RunRecord(
        run_id=active_run_id,
        command="paper",
        writing_mode="academic",
        success=True,
        status=final_status,
        humanizer_provider=humanizer_provider,
        meaning_reviewer_provider=meaning_reviewer_provider,
        reviewer_independence=reviewer_independence,
        lint_before_count=len(lint_before),
        lint_after_count=len(lint_after),
        banned_words=banned_word_count,
        ai_style_warnings=ai_style_count,
        meaning_preservation=meaning_det.status,
        semantic_meaning_status=semantic_res.verdict if semantic_res else None,
        length_hard_ceiling_exceeded=(wc_status == "HARD_LIMIT_FAILURE"),
        requirements_coverage_status=coverage_res.status,
        redundancy_flagged=has_redundancy_deficiency,
        identifier_grounding_flagged=bool(verif_summary.identifier_warnings),
        source_freshness_flagged=bool(verif_summary.freshness_findings),
        consistency_review_status=consistency_res.verdict if consistency_res else None,
        humanizer_duration_seconds=humanize_duration,
        meaning_reviewer_duration_seconds=meaning_review_duration,
        total_duration_seconds=total_duration,
        input_path=str(assignment) if isinstance(assignment, (str, Path)) else None,
        input_chars=len(str(spec.topic)),
        input_sha256=compute_sha256(str(spec.topic)),
        output_chars=len(final_document.text),
        output_sha256=compute_sha256(final_document.text),
        exit_code=0,
    )
    try:
        record.save()
    except Exception:
        pass

    recorder.deactivate(recorder_token)
    provenance.calls = list(recorder.calls)
    provenance.artifact_sha256 = compute_sha256(final_document.text)
    provenance.completed_at = datetime.now(timezone.utc).isoformat()
    # Every read below is a contract with another stage's result dataclass.
    # Keep these accesses explicit so a result-schema mismatch fails loudly
    # in the pipeline contract tests instead of being silently omitted.
    provenance.review.update({
        "meaning_preservation": meaning_det.status,
        "semantic_meaning": semantic_res.verdict if semantic_res else None,
        "consistency": consistency_res.verdict if consistency_res else None,
        "readiness": final_status,
        "source_freshness": "PASS" if not verif_summary.freshness_findings else verif_summary.status,
        "freshness_findings_count": len(verif_summary.freshness_findings),
    })
    if verif_summary.freshness_findings:
        provenance.review["freshness_findings"] = [
            f.to_dict() for f in verif_summary.freshness_findings
        ]
    provenance.research.update(
        {
            "sources_retrieved": len(sources),
            "claims_verified": len(provenance_graph.claims),
            "unsupported_claims": len(provenance_graph.unsupported_claims()),
            "superseded_sources": sum(
                1 for s in sources if s.freshness.freshness_status == FreshnessStatus.SUPERSEDED
            ),
            "current_sources": sum(
                1 for s in sources if s.freshness.freshness_status == FreshnessStatus.CURRENT
            ),
        }
    )
    if outline is not None and authorship_coverage is None:
        authorship_coverage = check_coverage(outline, final_document.text)
        provenance.coverage = authorship_coverage.to_dict()

    provenance.contribution = build_contribution(
        outline,
        coverage=provenance.coverage,
        artifact_text=final_document.text,
        added_claims=provenance.added_claims,
        gaps=provenance.gaps,
        research_grounded=sum(
            1
            for finding in claim_review.new_factual
            if finding.claim in supported_additions
        ),
        unsupported=sum(
            1
            for finding in claim_review.new_factual
            if finding.claim not in supported_additions
        ),
    )
    provenance.complete = True
    save_provenance(provenance)
    ai_statement = build_ai_use_statement(provenance)

    # 12. LOCAL DELIVERABLE RENDERING & MANIFEST GENERATION
    local_deliverables = []
    resolved_formats = output_formats or (
        spec.output.local.formats if getattr(spec, "output", None) and spec.output.local else None
    )
    if resolved_formats:
        from howlwriter.output.manager import LocalOutputManager
        from howlwriter.rendering.base import RenderContext
        from howlwriter.rendering.docx import DocxRenderer
        from howlwriter.rendering.markdown import MarkdownRenderer
        from howlwriter.rendering.pdf import PdfRenderer

        target_dir = output_dir or (
            spec.output.local.directory if getattr(spec, "output", None) and spec.output.local else "output"
        )
        should_overwrite = overwrite or (
            spec.output.local.overwrite if getattr(spec, "output", None) and spec.output.local else False
        )
        out_mgr = LocalOutputManager(output_dir=target_dir, overwrite=should_overwrite)

        formatting = getattr(spec, "formatting", None) or FormattingSpec()
        render_ctx = RenderContext(
            title=spec.title,
            citation_style=spec.citation_style,
            include_ai_disclosure=ai_statement is not None,
            ai_disclosure_text=ai_statement.render() if ai_statement else None,
            run_id=active_run_id,
            font_family=formatting.font_family,
            font_size_pt=formatting.font_size_pt,
            line_spacing=formatting.line_spacing,
            margin_top_in=formatting.margin_top_in,
            margin_bottom_in=formatting.margin_bottom_in,
            margin_left_in=formatting.margin_left_in,
            margin_right_in=formatting.margin_right_in,
            page_numbers=bool(formatting.page_numbers),
            title_page=formatting.title_page,
        )

        for fmt in resolved_formats:
            fmt_clean = fmt.lower().lstrip(".")
            if fmt_clean in ("md", "markdown"):
                rendered = MarkdownRenderer().render(final_document, render_ctx)
            elif fmt_clean == "docx":
                rendered = DocxRenderer().render(final_document, render_ctx)
            elif fmt_clean == "pdf":
                rendered = PdfRenderer().render(final_document, render_ctx)
            else:
                continue

            deliv = out_mgr.write_deliverable(
                rendered.content,
                format_extension=rendered.filename_extension,
                title_or_slug=spec.title,
                overwrite=should_overwrite,
            )
            local_deliverables.append(deliv)

        if local_deliverables:
            out_mgr.write_manifest(
                run_id=active_run_id,
                title=spec.title,
                authorized_artifact_hash=compute_sha256(final_document.text),
                deliverables=local_deliverables,
            )

    # 13. OPTIONAL PUBLICATION
    publish_result = None
    pub_type = (
        publish
        or publish_destination
        or (spec.output.publish.type if getattr(spec, "output", None) and spec.output.publish else None)
    )
    if pub_type:
        from howlwriter.publishing.base import (
            PublicationArtifact,
            PublishContext,
            PublishDestination,
        )
        from howlwriter.publishing.registry import get_publisher

        pub_title = (
            publish_title
            or (spec.output.publish.title if getattr(spec, "output", None) and spec.output.publish else None)
            or spec.title
        )
        pub_folder = publish_folder or (
            spec.output.publish.folder if getattr(spec, "output", None) and spec.output.publish else None
        )
        pub_update_doc_id = (
            update_doc_id
            or publish_update_doc_id
            or (spec.output.publish.update_doc_id if getattr(spec, "output", None) and spec.output.publish else None)
        )
        pub_update_mode = (
            update_mode
            or publish_update_mode
            or (spec.output.publish.update_mode if getattr(spec, "output", None) and spec.output.publish else "create")
        )
        pub_allow_unverified = allow_unverified or allow_unverified_publish

        pub = get_publisher(pub_type)
        pub_art = PublicationArtifact(
            title=pub_title,
            content=final_document.text,
            format="md",
            source_run_id=active_run_id,
            authorized_sha256=compute_sha256(final_document.text),
            metadata={"status": final_status},
        )
        pub_dest = PublishDestination(
            destination_type=pub_type,
            target=pub_folder or pub_title,
            folder=pub_folder,
            update_doc_id=pub_update_doc_id,
            update_mode=pub_update_mode,
        )
        pub_ctx = PublishContext(
            run_id=active_run_id,
            allow_unverified=pub_allow_unverified,
            # Keep a record of exactly what was approved beside the local deliverables, and
            # have the destination read back against the same length limits as the paper.
            extra={
                **({"record_dir": str(Path(local_deliverables[0].path).parent)} if local_deliverables else {}),
                "min_words": bounds.min_words,
                "max_words": bounds.max_words,
            },
        )
        with observe("publish") as publication:
            publish_result = pub.publish(pub_art, pub_dest, pub_ctx)
            if not publish_result.is_success:
                publication.result = "failed"

    # Update report and record with local deliverables & publication results
    report.local_outputs = [d.to_dict() for d in local_deliverables]
    if publish_result is not None:
        report.publication_results = [publish_result.to_dict()]

    record.authorized_artifact_hash = compute_sha256(final_document.text)
    record.local_outputs = [d.to_dict() for d in local_deliverables]
    if publish_result is not None:
        record.publication_records = [publish_result.to_dict()]
    if source_integrity_report is not None:
        record.source_integrity_status = source_integrity_report.status
        record.source_integrity_findings_count = len(source_integrity_report.findings)
        record.sources_verified_count = source_integrity_report.total_sources

    try:
        record.save()
    except Exception:
        pass

    return AcademicPipelineResult(
        authorship_coverage=authorship_coverage,
        provenance=provenance,
        ai_use_statement=ai_statement,
        spec=spec,
        final_document=final_document,
        sources=sources,
        provenance_graph=provenance_graph,
        verification_summary=verif_summary,
        citation_analysis=citation_analysis,
        outline_result=outline_res,
        coverage_result=coverage_res,
        redundancy_result=redundancy_res,
        lint_matches=lint_after,
        red_pen_findings=red_pen_findings,
        semantic_meaning_result=semantic_res,
        consistency_review_result=consistency_res,
        report=report,
        local_deliverables=local_deliverables,
        publish_result=publish_result,
        source_integrity_report=source_integrity_report,
        materials_ledger=material_scan.ledger if material_scan else None,
        research_diagnostics=list(researcher.diagnostics),
    )
