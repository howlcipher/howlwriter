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

from howlwriter.academic.spec import AssignmentSpec
from howlwriter.academic.writer import ModelAcademicWriter
from howlwriter.config.defaults import default_config
from howlwriter.diagnostic.run_record import classify_failure
from howlwriter.domain.document import Document
from howlwriter.domain.generation_provenance import ModelCallRecord
from howlwriter.domain.report import WritingReport
from howlwriter.domain.source import Source
from howlwriter.evaluation.models import BenchmarkCase, CandidateOutput
from howlwriter.humanize.rewriter import ModelHumanizerRewriter
from howlwriter.integration.howlplane_bridge import get_howlplane_bridge
from howlwriter.integration.model_role import ModelRoleNotConfiguredError, WritingRole
from howlwriter.integration.provenance_capture import ProvenanceRecorder


def build_raw_prompt(case: BenchmarkCase) -> str:
    """Builds prompt for the raw model baseline (minimal framing)."""
    parts = [case.task]
    if case.input_text:
        parts.append(f"\nOriginal text:\n{case.input_text}")
    if case.source_corpus:
        parts.append("\nReference material:")
        for s in case.source_corpus:
            parts.append(f"- {s.get('title', '')}: {s.get('snippet', s.get('summary', ''))}")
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
    if reqs.get("min_words") or reqs.get("max_words"):
        lines.append(f"- Length: Exactly between {reqs.get('min_words', 0)} and {reqs.get('max_words', 1000)} words.")
    if reqs.get("required_sections"):
        lines.append(f"- Mandatory Sections (use markdown headings): {', '.join(reqs['required_sections'])}")
    if reqs.get("required_points"):
        lines.append("- Mandatory Content Points to Cover:")
        for pt in reqs["required_points"]:
            lines.append(f"  * {pt}")
    if reqs.get("verbatim_phrases"):
        lines.append(f"- Verbatim Phrases to Preserve: {', '.join(repr(p) for p in reqs['verbatim_phrases'])}")
    if reqs.get("citations") == "required":
        lines.append("- Citations: Required. Use in-text APA 7 format and include a References list at the end.")
        lines.append("  Ground all factual claims strictly in the provided reference sources. Do not fabricate citations.")
    elif reqs.get("citations") == "prohibited":
        lines.append("- Citations: Do not include citations or bibliographic references.")
    if reqs.get("forbidden_words"):
        lines.append(f"- Banned Style Words (do not use): {', '.join(reqs['forbidden_words'])}")

    lines.append("- Style: Professional, concise, authoritative, and direct. Avoid generic AI clichés, buzzwords, and vague padding.\n")

    if case.source_corpus:
        lines.append("PROVIDED REFERENCE SOURCES (use these for evidence and citations):")
        for s in case.source_corpus:
            title = s.get("title", "")
            authors = ", ".join(s.get("authors", []))
            year = s.get("year", "")
            url = s.get("url", "")
            doi = s.get("doi", "")
            snippet = s.get("snippet", s.get("summary", ""))
            cite_hint = f"({authors}, {year})" if authors and year else ""
            lines.append(f"- Title: {title} {cite_hint}")
            if doi:
                lines.append(f"  DOI: {doi}")
            if url:
                lines.append(f"  URL: {url}")
            if snippet:
                lines.append(f"  Excerpt: {snippet}")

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


def _assignment(case: BenchmarkCase) -> AssignmentSpec:
    reqs = case.requirements or {}
    return AssignmentSpec(
        title=case.task[:60],
        topic=case.task,
        target_words=reqs.get("target_words", reqs.get("min_words", 350)),
        requirements=reqs.get("required_points", []),
        outline=reqs.get("required_sections", []),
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
            role=WritingRole.WRITER, prompt=build_prompt(case), system_instruction=instruction)
    if not result.success:
        raise RuntimeError(result.error_message or "The model call failed without a message.")
    return {"text": result.raw_output, **_measured_calls(recorder.calls)}


def _first_step(case: BenchmarkCase) -> dict[str, Any]:
    """HowlWriter's draft for a task, or its rewrite of a text to edit."""
    with ProvenanceRecorder() as recorder:
        if case.input_text:
            text = Document.parse(case.input_text, mode=case.resolved_mode())
            # No voice profile takes part in the benchmark, so there are no voice targets either.
            result = ModelHumanizerRewriter().rewrite(text, default_config(), realization=None)
        else:
            result = ModelAcademicWriter().draft_paper(
                _assignment(case), _sources(case), config=default_config())
    return {"text": result.document.text, "calls": recorder.calls, **_measured_calls(recorder.calls)}


def _pipeline(case: BenchmarkCase) -> dict[str, Any]:
    """The academic pipeline for a paper, else the editing pipeline: on the given text or on a draft."""
    from howlwriter.academic.pipeline import run_academic_pipeline
    from howlwriter.pipeline.howl import run_howl_pipeline

    # Without a model both pipelines go on with their rules alone. That is not the whole pipeline.
    for role in (WritingRole.WRITER, WritingRole.HUMANIZER):
        if not get_howlplane_bridge().is_role_configured(role):
            raise ModelRoleNotConfiguredError(role)

    calls: list[ModelCallRecord] = []
    if not case.input_text and (case.mode == "academic" or "academic" in case.category):
        result = run_academic_pipeline(
            _assignment(case), config=default_config(), existing_sources=_sources(case), seed=42)
    else:
        text = case.input_text
        if not text:
            draft = _first_step(case)
            text, calls = draft["text"], draft["calls"]
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "text.md"
            path.write_text(text, encoding="utf-8")
            result = run_howl_pipeline(path, default_config(), writing_mode=case.resolved_mode())
    return {
        "text": result.final_document.text,
        "stage_timings": _measured_stages(result.report),
        "extra_artifacts": {"report": result.report.to_dict()},
        **_measured_calls([*calls, *result.provenance.calls]),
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
                known.pop("calls", None)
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
