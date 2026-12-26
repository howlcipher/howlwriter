"""Unit tests for report generation, file writing, and regression tracking."""

from __future__ import annotations

from pathlib import Path

import pytest

from howlwriter.evaluation.models import BenchmarkRun, CaseEvaluationResult, MetricScore
from howlwriter.evaluation.reports import (
    compare_runs,
    generate_markdown_report,
    write_benchmark_reports,
)


def test_generate_markdown_report():
    run = BenchmarkRun(
        run_id="bench-test-1",
        suite_name="core",
        timestamp="2026-09-11T12:00:00Z",
        summary={
            "total_cases_evaluated": 5,
            "systems_evaluated": ["strong_prompt", "howlwriter_full"],
            "verdicts": {
                "howlwriter_full_vs_strong_prompt": {
                    "verdict": "HOWLWRITER WINS",
                    "reason": "Statistically significant improvement.",
                }
            },
            "pairwise_outcomes": {
                "howlwriter_full_vs_strong_prompt": {"hw_wins": 4, "baseline_wins": 0, "ties": 1}
            },
            "metric_statistics": {
                "howlwriter_full": {"citation_integrity": {"mean": 0.95}},
                "strong_prompt": {"citation_integrity": {"mean": 0.50}},
            },
            "telemetry": {
                "strong_prompt": {"latency": {"median": 2.0}, "total_tokens": {"median": 100}},
                "howlwriter_full": {"latency": {"median": 6.0}, "total_tokens": {"median": 250}},
            },
            "tradeoff_multipliers": {"latency_multiplier": 3.0, "token_multiplier": 2.5},
            "structural_diversity": {
                "howlwriter_full": {"details": {"verdict": "PASS", "mean_cv": 0.28}}
            },
        },
    )

    md = generate_markdown_report(run)
    assert "# HowlWriter Benchmark Report: CORE" in md
    assert "HOWLWRITER WINS" in md
    assert "3.0x" in md
    assert "2.5x" in md


def test_write_benchmark_reports(tmp_path: Path):
    run = BenchmarkRun(
        run_id="bench-write-1",
        suite_name="test",
        timestamp="2026-09-11T12:00:00Z",
        summary={"total_cases_evaluated": 0},
    )

    out_dir = tmp_path / "eval_out"
    paths = write_benchmark_reports(run, output_dir=out_dir)

    assert paths["markdown"].is_file()
    assert paths["json"].is_file()
    assert (out_dir / "cases").is_dir()


def test_compare_runs_detects_regressions():
    run_ref = BenchmarkRun(
        run_id="ref_run",
        suite_name="core",
        timestamp="2026-09-10T12:00:00Z",
        prepared_texts=False,
        summary={
            "metric_statistics": {
                "howlwriter_full": {
                    "citation_integrity": {"mean": 0.95},
                    "factuality": {"mean": 0.90},
                }
            }
        },
    )

    # Current run has regressed on citation integrity
    run_curr = BenchmarkRun(
        run_id="curr_run",
        suite_name="core",
        prepared_texts=False,
        timestamp="2026-09-11T12:00:00Z",
        summary={
            "metric_statistics": {
                "howlwriter_full": {
                    "citation_integrity": {"mean": 0.70},  # Regressed
                    "factuality": {"mean": 0.92},
                }
            }
        },
    )

    comp = compare_runs(run_curr, run_ref)
    assert comp["status"] == "REGRESSION_DETECTED"
    assert len(comp["regressions"]) == 1
    assert comp["regressions"][0]["metric"] == "citation_integrity"


def test_generate_markdown_report_separated_quality_assurance_and_denominators():
    run = BenchmarkRun(
        run_id="bench-cal-1",
        suite_name="core",
        timestamp="2026-09-11T12:00:00Z",
        summary={
            "total_cases_evaluated": 11,
            "systems_evaluated": ["strong_prompt", "howlwriter_full"],
            "denominators": {
                "suite_total_cases": 36,
                "evaluated_cases": 11,
                "failed_evaluations_count": 0,
            },
            "metric_statistics": {
                "howlwriter_full": {
                    "factuality": {"mean": 0.88},
                    "voice_fidelity": {"mean": 0.79},
                    "citation_integrity": {"mean": 0.98},
                    "red_pen": {"mean": 0.95},
                },
                "strong_prompt": {
                    "factuality": {"mean": 0.85},
                    "voice_fidelity": {"mean": 0.52},
                    "citation_integrity": {"mean": 0.60},
                    "red_pen": {"mean": 0.70},
                },
            },
            "telemetry": {
                "howlwriter_full": {
                    "latency": {"median": 4.5},
                    "total_tokens": {"median": 1200},
                    "stage_timings": {"draft": 1.8, "verification": 0.9, "red_pen": 0.9},
                },
                "strong_prompt": {
                    "latency": {"median": 1.5},
                    "total_tokens": {"median": 500},
                    "stage_timings": {"writer": 1.5},
                },
            },
        },
    )

    md = generate_markdown_report(run)
    # Check denominator disclosure
    assert "suite total: 36" in md
    assert "11 (suite total: 36, failures: 0)" in md

    # Check separation of quality vs assurance
    assert "3.1 Final Output Quality" in md
    assert "3.2 Assurance & Verification Coverage" in md
    assert "Stage Latency Breakdown" in md


def finished(prepared_texts: bool | None = False, **summary) -> BenchmarkRun:
    return BenchmarkRun(
        run_id="r", suite_name="core", timestamp="t", prepared_texts=prepared_texts, summary=summary)


@pytest.mark.parametrize("prepared, says", [
    (True, "No model wrote these texts"),
    (None, "An earlier version of HowlWriter wrote these results"),
])
def test_the_top_of_the_report_names_figures_that_measure_nothing(prepared, says):
    top = generate_markdown_report(finished(prepared)).split("## 1.")[0]
    assert says in top
    assert says not in generate_markdown_report(finished())


def test_unknown_figures_are_shown_as_unknown():
    unknown = {"latency": {"median": None}, "total_tokens": {"median": None}, "model_calls": {"median": None},
               "failures_count": 3, "success_rate": 0.0}
    report = generate_markdown_report(finished(
        systems_evaluated=["howlwriter_full"], telemetry={"howlwriter_full": unknown},
        tradeoff_multipliers={"latency_multiplier": None, "call_multiplier": None, "token_multiplier": None},
        structural_diversity={"howlwriter_full": {
            "score": None, "details": {"verdict": "NOT_EVALUATED", "samples": 0}}},
    ))
    assert "| `howlwriter_full` | unknown | unknown | unknown | 3 | 0.0% |" in report
    assert "| `howlwriter_full` | **NOT_EVALUATED** | unknown | unknown | unknown |" in report
    assert report.count("Multiplier:** unknown") == 3


def test_every_failure_is_listed_with_its_reason():
    failures = [{"system": "howlwriter_full", "case_id": "tides", "classification": "PROVIDER_TIMEOUT",
                 "reason": "Provider timed out\nafter 300s"}]
    report = generate_markdown_report(finished(
        systems_evaluated=["howlwriter_full"], denominators={"failures": failures}))
    assert "- `howlwriter_full`, case `tides`: Provider timed out after 300s (PROVIDER_TIMEOUT)" in report
    assert "## 6. Failures" not in generate_markdown_report(finished())


def test_the_report_praises_nothing_that_was_not_measured():
    """It once ended with five fixed findings, whatever the figures were."""
    report = generate_markdown_report(finished(systems_evaluated=["howlwriter_full"])).lower()
    for claim in ("near-perfect", "parity", "systematically", "by design", "tighter variance", "incurs"):
        assert claim not in report


def scored(prepared_texts: bool | None = False, success_rate: float = 1.0, **means: float) -> BenchmarkRun:
    return finished(
        prepared_texts, telemetry={"howlwriter_full": {"success_rate": success_rate}},
        metric_statistics={"howlwriter_full": {name: {"mean": mean} for name, mean in means.items()}})


@pytest.mark.parametrize("current, status", [
    (scored(factuality=0.9), "PASS"),
    (scored(factuality=0.7), "REGRESSION_DETECTED"),
    (scored(factuality=0.9, success_rate=0.5), "REGRESSION_DETECTED"),
    (scored(success_rate=0.0), "REGRESSION_DETECTED"),
    (scored(voice_fidelity=0.9), "NOT_COMPARABLE"),
    (scored(True, factuality=0.9), "NOT_COMPARABLE"),
    (scored(None, factuality=0.9), "NOT_COMPARABLE"),
])
def test_only_a_run_that_can_be_compared_passes(current, status):
    """A run in which HowlWriter failed on every case once passed: it had no figure that was worse."""
    comparison = compare_runs(current, scored(factuality=0.9))
    assert comparison["status"] == status
    assert comparison["not_comparable"] or status != "NOT_COMPARABLE"


def test_two_results_without_a_figure_are_no_pass():
    assert compare_runs(finished(), finished())["status"] == "NOT_COMPARABLE"


def test_a_metric_that_measured_nothing_has_no_figure_in_the_report():
    """A middle value stood there: 0.5 for the voice of a text without a reference, 1.0 for a missing original."""
    empty = {"mean": None, "n": 0}
    report = generate_markdown_report(finished(
        systems_evaluated=["raw_model", "howlwriter_full"],
        metric_statistics={"raw_model": {"factuality": empty}, "howlwriter_full": {"factuality": {"mean": 0.75, "n": 2}}},
        figures_to_check={"raw_model": 12, "howlwriter_full": None}))

    assert "| **factuality** | unknown | 0.750 (n=2) |" in report
    assert "names the reason for each text" in report
    assert "| **to be checked by a person** | 12 | unknown |" in report
    assert "names the reason for each text" not in generate_markdown_report(scored(factuality=0.9))


def test_a_metric_that_measures_in_another_way_is_not_compared():
    """Otherwise the new factuality metric would look like a better HowlWriter, or like a worse one."""
    def run(version: str, **means: float) -> BenchmarkRun:
        result = scored(**means)
        result.case_results = [CaseEvaluationResult(case_id="c", metric_scores={"howlwriter_full": {
            "factuality": MetricScore(metric_name="factuality", score=means["factuality"], metric_version=version)}})]
        return result

    comparison = compare_runs(
        run("factuality/v3", factuality=0.2, voice_fidelity=0.9), run("factuality/v2", factuality=0.9, voice_fidelity=0.9))

    assert (comparison["status"], comparison["regressions"]) == ("NOT_COMPARABLE", [])
    assert comparison["not_comparable"] == ["HowlWriter measures factuality in another way since the reference run."]
    same = compare_runs(run("factuality/v3", factuality=0.2), run("factuality/v3", factuality=0.9))
    assert same["status"] == "REGRESSION_DETECTED"
