"""The four systems that the benchmark compares.

1. raw_model: the task alone
2. strong_prompt: one prompt with every requirement and source
3. howlwriter_minimal: HowlWriter's first step alone
4. howlwriter_full: the whole pipeline
"""

from __future__ import annotations

from datetime import date
from functools import partial
from pathlib import Path
import tempfile
import time
from typing import Any, Callable

from howlwriter.academic.spec import AssignmentSpec, SourceRequirements
from howlwriter.academic.writer import ModelAcademicWriter
from howlwriter.config.defaults import default_config
from howlwriter.diagnostic.run_record import classify_failure
from howlwriter.domain.document import Document
from howlwriter.domain.generation_provenance import ModelCallRecord
from howlwriter.domain.modes import WritingMode
from howlwriter.domain.outline import NodeKind, Outline, OutlineNode
from howlwriter.domain.report import WritingReport
from howlwriter.domain.source import Source
from howlwriter.evaluation.models import BenchmarkCase, CandidateOutput
from howlwriter.humanize.rewriter import ModelHumanizerRewriter
from howlwriter.integration.howlplane_bridge import get_howlplane_bridge
from howlwriter.integration.model_role import ModelRoleNotConfiguredError, WritingRole
from howlwriter.integration.provenance_capture import ProvenanceRecorder
from howlwriter.outline.writer import OutlineWriter

#: The judge compares texts. HowlWriter drops what a model says around its text, so the
#: plain prompts ask for the text alone.
TEXT_ONLY = "Answer with the finished text alone, without a comment before or after it."


def _word_range(case: BenchmarkCase) -> tuple[int, int] | None:
    """The shortest and the longest text that the task allows, or None if it does not say."""
    reqs = case.requirements or {}
    if not (reqs.get("min_words") or reqs.get("max_words")):
        return None
    return reqs.get("min_words", 0), reqs.get("max_words", 1000)


def _wording_rules(case: BenchmarkCase) -> list[str]:
    """What the task says about the wording. The strong prompt and HowlWriter get the same lines."""
    reqs = case.requirements or {}
    rules = []
    if reqs.get("verbatim_phrases"):
        phrases = ", ".join(repr(phrase) for phrase in reqs["verbatim_phrases"])
        rules.append(f"Verbatim Phrases to Preserve: {phrases}")
    if reqs.get("citations") == "prohibited":
        rules.append("Citations: Do not include citations or bibliographic references.")
    if reqs.get("forbidden_words"):
        rules.append(f"Banned Style Words (do not use): {', '.join(reqs['forbidden_words'])}")
    return rules


def _source_lines(case: BenchmarkCase) -> list[str]:
    """Every source of the task with all that a citation of it needs."""
    lines = []
    for s in case.source_corpus:
        authors, year = ", ".join(s.get("authors", [])), s.get("year", "")
        cite_hint = f"({authors}, {year})" if authors and year else ""
        lines.append(f"- Title: {s.get('title', '')} {cite_hint}")
        for label, value in (("DOI", s.get("doi")), ("URL", s.get("url")),
                             ("Excerpt", s.get("snippet", s.get("summary")))):
            if value:
                lines.append(f"  {label}: {value}")
    return lines


def build_raw_prompt(case: BenchmarkCase) -> str:
    """The task and its material, without any advice. The judge gets this too."""
    parts = [case.task]
    if case.input_text:
        parts.append(f"\nOriginal text:\n{case.input_text}")
    if case.source_corpus:
        parts += ["\nReference material:", *_source_lines(case)]
    return "\n".join(parts)


def build_strong_prompt(case: BenchmarkCase) -> str:
    """Builds an expert single-turn prompt containing all task requirements."""
    reqs = case.requirements or {}
    lines = [
        "You are an expert professional author and subject matter specialist.",
        "Your task is to produce exceptional, rigorously accurate, and polished writing according to the assignment below.\n",
        f"ASSIGNMENT:\n{case.task}\n",
    ]

    if case.input_text:
        lines.append(f"ORIGINAL DRAFT TO EDIT/REVISE:\n{case.input_text}\n")

    lines.append("STRICT REQUIREMENTS & CONSTRAINTS:")
    if length := _word_range(case):
        lines.append(f"- Length: Exactly between {length[0]} and {length[1]} words.")
    if reqs.get("required_sections"):
        lines.append(f"- Mandatory Sections (use markdown headings): {', '.join(reqs['required_sections'])}")
    if reqs.get("required_points"):
        lines.append("- Mandatory Content Points to Cover:")
        for pt in reqs["required_points"]:
            lines.append(f"  * {pt}")
    if reqs.get("citations") == "required":
        lines.append("- Citations: Required. Use in-text APA 7 format and include a References list at the end.")
        lines.append("  Ground all factual claims strictly in the provided reference sources. Do not fabricate citations.")
    lines += [f"- {rule}" for rule in _wording_rules(case)]

    lines.append("- Style: Professional, concise, authoritative, and direct. Avoid generic AI clichés, buzzwords, and vague padding.\n")

    if case.source_corpus:
        lines += ["PROVIDED REFERENCE SOURCES (use these for evidence and citations):", *_source_lines(case)]

    return "\n".join(lines)


def _measured_stages(report: WritingReport) -> dict[str, float]:
    """Seconds of the stages that the pipeline timed. A stage without a time is left out."""
    times = {
        "research": report.researcher_duration_seconds,
        "draft": report.writer_duration_seconds,
        "humanizer": report.humanizer_duration_seconds,
        "meaning_review": report.meaning_reviewer_duration_seconds,
    }
    return {stage: seconds for stage, seconds in times.items() if seconds is not None}


def _measured_calls(calls: list[ModelCallRecord]) -> dict[str, Any]:
    """What was recorded of these calls. Tokens are known only if the provider reported them for each."""
    tokens = [(call.token_usage or {}).get("total_tokens") for call in calls]
    known = bool(tokens) and all(isinstance(count, int) for count in tokens)
    return {
        "provider": calls[0].provider if calls else None,
        "model": calls[0].model if calls else None,
        "model_calls": len(calls),
        "token_usage": {"total_tokens": sum(tokens)} if known else {},
    }


def _is_paper(case: BenchmarkCase) -> bool:
    """Whether the task needs the academic pipeline. It alone works with sources."""
    academic = case.resolved_mode() is WritingMode.ACADEMIC or "academic" in case.category
    return not case.input_text and (academic or bool(case.source_corpus))


def _tolerance(low: int, high: int) -> float:
    """How many percent the ends of the range are away from its middle."""
    return 100 * (high - low) / (high + low)


def _assignment(case: BenchmarkCase) -> AssignmentSpec:
    """The task as an assignment for a paper, with every requirement that the strong prompt has."""
    reqs = case.requirements or {}
    low, high = _word_range(case) or (315, 385)
    return AssignmentSpec(
        topic=case.task,
        target_words=round((low + high) / 2),
        word_tolerance_percent=_tolerance(low, high),
        requirements=[*reqs.get("required_points", []), *_wording_rules(case)],
        outline=reqs.get("required_sections", []),
        # The sources of the task are enough. Works that HowlWriter finds online would be
        # unknown to the other systems, and to the judge they would look invented.
        source_requirements=SourceRequirements(minimum_sources=len(case.source_corpus)),
    )


def _length_rule(case: BenchmarkCase) -> list[str]:
    """The range itself, as in the strong prompt. An aim in its middle gives shorter texts."""
    length = _word_range(case)
    return [f"Length: between {length[0]} and {length[1]} words."] if length else []


def _instruction(case: BenchmarkCase) -> str:
    """The task as an instruction for its text, with every requirement that the strong prompt has."""
    lines = [case.task, *_length_rule(case)]
    lines += [f"The text must cover: {point}" for point in case.requirements.get("required_points", [])]
    lines += [f"The text needs the section: {title}" for title in case.requirements.get("required_sections", [])]
    return "\n".join([*lines, *_wording_rules(case)])


def _outline(case: BenchmarkCase) -> Outline:
    """The task as an outline for any other text, with every requirement that the strong prompt has."""
    reqs = case.requirements or {}
    entries = [
        *((NodeKind.HEADING, title) for title in reqs.get("required_sections", [])),
        *((NodeKind.REQUIRED_POINT, point) for point in reqs.get("required_points", [])),
        *((NodeKind.STYLE_NOTE, rule) for rule in [*_length_rule(case), *_wording_rules(case)]),
    ]
    return Outline(
        topic=case.task,
        mode=case.mode,
        max_words=(_word_range(case) or (None, None))[1],
        nodes=[OutlineNode(kind=kind, id=f"n{number}", text=text)
               for number, (kind, text) in enumerate(entries, start=1)],
        # The task does not say in which order its points come.
        enforce_order=False,
    )


def _sources(case: BenchmarkCase) -> list[Source]:
    return [
        Source(
            id=f"S{number:03d}",
            title=source.get("title", f"Source {number}"),
            authors=source.get("authors", []),
            publication_date=date(int(source["year"]), 1, 1) if source.get("year") else None,
            url=source.get("url"),
            doi=source.get("doi"),
            publisher=source.get("publisher"),
            retrieved_text=source.get("snippet", source.get("summary", "")),
            relevance="DIRECT",
            evidence_depth="FULL_TEXT",
        )
        for number, source in enumerate(case.source_corpus, start=1)
    ]


def _one_call(
    build_prompt: Callable[[BenchmarkCase], str], instruction: str, case: BenchmarkCase,
) -> dict[str, Any]:
    """The answer of the model to one prompt."""
    with ProvenanceRecorder() as recorder:
        result = get_howlplane_bridge().execute_writing_role(
            role=WritingRole.WRITER, prompt=build_prompt(case),
            system_instruction=f"{instruction} {TEXT_ONLY}")
    if not result.success:
        raise RuntimeError(result.error_message or "The model call failed without a message.")
    return {"text": result.raw_output, **_measured_calls(recorder.calls)}


def _first_step(case: BenchmarkCase) -> dict[str, Any]:
    """HowlWriter's draft for a task, or its rewrite of a text to edit."""
    with ProvenanceRecorder() as recorder:
        if case.input_text:
            text = Document.parse(case.input_text, mode=case.resolved_mode())
            # No voice profile takes part in the benchmark, so there are no voice targets either.
            result = ModelHumanizerRewriter().rewrite(
                text, default_config(), realization=None, instruction=_instruction(case))
        elif _is_paper(case):
            result = ModelAcademicWriter().draft_paper(
                _assignment(case), _sources(case), config=default_config())
        else:
            result = OutlineWriter().draft(_outline(case))
    return {"text": result.document.text, **_measured_calls(recorder.calls)}


def _pipeline(case: BenchmarkCase) -> dict[str, Any]:
    """The academic pipeline for a paper, else the editing pipeline: on the given text or on an outline."""
    from howlwriter.academic.pipeline import run_academic_pipeline
    from howlwriter.pipeline.howl import run_howl_pipeline

    # Without a model both pipelines go on with their rules alone. That is not the whole pipeline.
    for role in (WritingRole.WRITER, WritingRole.HUMANIZER):
        if not get_howlplane_bridge().is_role_configured(role):
            raise ModelRoleNotConfiguredError(role)

    if _is_paper(case):
        result = run_academic_pipeline(
            _assignment(case), config=default_config(), existing_sources=_sources(case), seed=42)
    elif case.input_text:
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "text.md"
            path.write_text(case.input_text, encoding="utf-8")
            result = run_howl_pipeline(
                path, default_config(), writing_mode=case.resolved_mode(), instruction=_instruction(case))
    else:
        limits = {}
        if length := _word_range(case):
            limits = {"target_words": round(sum(length) / 2), "word_tolerance_percent": _tolerance(*length),
                      "max_words": length[1]}
        result = run_howl_pipeline(
            None, default_config(), writing_mode=case.resolved_mode(), outline=_outline(case), **limits)
    return {
        "text": result.final_document.text,
        "stage_timings": _measured_stages(result.report),
        "extra_artifacts": {"report": result.report.to_dict()},
        **_measured_calls(result.provenance.calls),
    }


class BaselineRunner:
    """Runs the compared systems. A system that cannot run has failed: nothing stands in for its text.

    What was not measured stays unknown. With `mock_generator` the texts are prepared.
    """

    def __init__(self, mock_generator: Callable[[str, str], str] | None = None) -> None:
        self.mock_generator = mock_generator
        self.systems: dict[str, Callable[[BenchmarkCase], CandidateOutput]] = {
            "raw_model": self.run_raw_model,
            "strong_prompt": self.run_strong_prompt,
            "howlwriter_minimal": self.run_howlwriter_minimal,
            "howlwriter_full": self.run_howlwriter_full,
        }

    def run_raw_model(self, case: BenchmarkCase) -> CandidateOutput:
        write = partial(_one_call, build_raw_prompt, "You are a helpful writing assistant.")
        return self._run("raw_model", case, write)

    def run_strong_prompt(self, case: BenchmarkCase) -> CandidateOutput:
        instruction = "You are an expert technical author following rigorous specifications."
        return self._run("strong_prompt", case, partial(_one_call, build_strong_prompt, instruction))

    def run_howlwriter_minimal(self, case: BenchmarkCase) -> CandidateOutput:
        return self._run("howlwriter_minimal", case, _first_step)

    def run_howlwriter_full(self, case: BenchmarkCase) -> CandidateOutput:
        return self._run("howlwriter_full", case, _pipeline)

    def _run(
        self, system_id: str, case: BenchmarkCase, write: Callable[[BenchmarkCase], dict[str, Any]],
    ) -> CandidateOutput:
        start = time.perf_counter()
        try:
            if self.mock_generator:
                known = {"text": self.mock_generator(system_id, build_strong_prompt(case))}
            else:
                known = write(case)
            if not known["text"].strip():
                raise RuntimeError("The model gave an empty answer.")
        except Exception as error:
            known = {
                "success": False,
                "failure_classification": classify_failure(error),
                "failure_reason": str(error) or type(error).__name__,
            }
        seconds = round(time.perf_counter() - start, 3)
        return CandidateOutput(candidate_id=system_id, system_id=system_id, latency_seconds=seconds, **known)
