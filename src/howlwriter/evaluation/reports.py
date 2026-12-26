"""Reporting engine generating human-readable Markdown and machine-readable JSON."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from howlwriter.domain.io import atomic_write_text
from howlwriter.evaluation.models import BenchmarkRun
from howlwriter.voice.corpus.diversity import NOT_EVALUATED

DEFAULT_EVAL_OUTPUT_DIR = Path("output/evaluation")

#: What stands at the top of a report whose figures measure no system, by `prepared_texts`.
WARNINGS = {
    True: "> **Prepared texts.** This run used `--mock-models`. No model wrote these texts, so no figure "
    "below says anything about a system.\n",
    None: "> **Old results.** An earlier version of HowlWriter wrote these results. It scored prepared texts "
    "and failed calls like real ones, so no figure below can be relied on.\n",
}

QUALITY_METRIC_NAMES = {
    "factuality",
    "voice_fidelity",
    "meaning_preservation",
    "structural_diversity",
    "requirement_satisfaction",
    "length_compliance",
}
ASSURANCE_METRIC_NAMES = {
    "citation_integrity",
    "source_quality",
    "red_pen",
    "style_lint",
}


def _shown(value: float | None, form: str = "{}") -> str:
    return "unknown" if value is None else form.format(value)


def _metric_table(title: str, metrics: list[str], systems: list[str], stats: dict[str, Any]) -> list[str]:
    """Means over the texts that exist, with their number."""
    def cell(system: str, metric: str) -> str:
        figure = stats.get(system, {}).get(metric, {})
        return _shown(figure.get("mean"), "{:.3f}") + (f" (n={figure['n']})" if figure.get("n") else "")

    lines = [
        *_table_head(title, systems),
        *(f"| **{name}** | " + " | ".join(cell(s, name) for s in systems) + " |" for name in metrics),
        "",
    ]
    if any(stats.get(system, {}).get(name, {}).get("mean") is None for name in metrics for system in systems):
        lines.append("*unknown: nothing could be measured. `benchmark-results.json` names the reason for each text.*\n")
    return lines


def _table_head(title: str, systems: list[str]) -> list[str]:
    return [
        f"| {title} | " + " | ".join(f"`{system}`" for system in systems) + " |",
        "| :--- | " + " | ".join(":---:" for _ in systems) + " |",
    ]


def generate_markdown_report(run: BenchmarkRun) -> str:
    """Renders a comprehensive Markdown summary of the benchmark run."""
    summary = run.summary
    telemetry = summary.get("telemetry", {})
    multipliers = summary.get("tradeoff_multipliers", {})
    pairwise = summary.get("pairwise_outcomes", {})
    verdicts = summary.get("verdicts", {})
    diversity = summary.get("structural_diversity", {})
    stats = summary.get("metric_statistics", {})
    denominators = summary.get("denominators", {})

    suite_total = denominators.get("suite_total_cases", summary.get("total_cases_evaluated", 0))
    evaluated_cases = summary.get("total_cases_evaluated", 0)
    failed_evals = denominators.get("failed_evaluations_count", 0)

    lines = [
        f"# HowlWriter Benchmark Report: {run.suite_name.upper()}\n",
        *([WARNINGS[run.prepared_texts]] if run.prepared_texts in WARNINGS else []),
        f"**Run ID:** `{run.run_id}`  ",
        f"**Timestamp:** `{run.timestamp}`  ",
        f"**Git Commit:** `{run.git_commit or 'unknown'}`  ",
        f"**HowlWriter Version:** `{run.howlwriter_version}`  ",
        f"**Total Cases Evaluated:** {evaluated_cases} (suite total: {suite_total}, failures: {failed_evals})  ",
        f"**Repetitions:** {run.repeat}  ",
        f"**Judge:** {'fixed rules' if run.deterministic_only else 'a model'}  \n",
        "---",
        "\n## 1. Executive Summary & Verdicts\n",
    ]

    for pair_key, verd_info in verdicts.items():
        verd = verd_info.get("verdict", "INCONCLUSIVE")
        reason = verd_info.get("reason", "")
        p_val = verd_info.get("p_value")
        p_str = f" (p={p_val:.4f})" if p_val is not None else ""
        lines.append(f"### Comparison: `{pair_key}`")
        lines.append(f"**Verdict:** **{verd}**{p_str}")
        lines.append(f"> {reason}\n")

    if not verdicts:
        lines.append("No verdict: no two systems gave a text for the same case.\n")

    lines.append("\n## 2. Pairwise Blinded Comparison Outcomes\n")
    lines.append("| Baseline Comparison | HW Wins | Baseline Wins | Ties | Inconclusive | Total (n) | HW Win Rate |")
    lines.append("| :--- | :---: | :---: | :---: | :---: | :---: | :---: |")

    for pair_key, counts in pairwise.items():
        total = counts.get("total_comparisons") or (counts["hw_wins"] + counts["baseline_wins"] + counts["ties"] + counts.get("inconclusive", 0))
        hw_rate = (counts["hw_wins"] / total * 100) if total else 0.0
        lines.append(
            f"| `{pair_key}` | {counts['hw_wins']} | {counts['baseline_wins']} | {counts['ties']} | {counts.get('inconclusive', 0)} | {total} | {hw_rate:.1f}% |"
        )

    lines.append("\n## 3. Dimensional Metric Comparison\n")
    systems = summary.get("systems_evaluated", [])
    all_metrics = set()
    for s in systems:
        all_metrics.update(stats.get(s, {}).keys())

    quality_metrics = sorted([m for m in all_metrics if m in QUALITY_METRIC_NAMES])
    assurance_metrics = sorted([m for m in all_metrics if m in ASSURANCE_METRIC_NAMES])
    other_metrics = sorted([m for m in all_metrics if m not in QUALITY_METRIC_NAMES and m not in ASSURANCE_METRIC_NAMES])

    if not all_metrics:
        lines.append("No text was scored.\n")

    if quality_metrics:
        lines.append("### 3.1 Final Output Quality (Mean Scores [0.0 - 1.0])\n")
        lines.append("*Measures intrinsic quality of produced prose: factual accuracy, voice fidelity, meaning preservation, and requirement compliance.*\n")
        lines += _metric_table("Quality Metric", quality_metrics, systems, stats)

    if to_check := summary.get("figures_to_check"):
        lines += [
            "*Factuality covers only what the material of a task states. These figures are in neither the task nor "
            "its material, so nobody has checked them:*\n",
            *_table_head("Figures in all texts", systems),
            "| **to be checked by a person** | " + " | ".join(_shown(to_check.get(s)) for s in systems) + " |",
            "",
        ]

    if assurance_metrics:
        lines.append("### 3.2 Assurance & Verification Coverage (Mean Scores [0.0 - 1.0])\n")
        lines.append("*Measures verification depth, citation integrity, Red Pen enforcement, and style lint compliance.*\n")
        lines += _metric_table("Assurance Metric", assurance_metrics, systems, stats)

    if other_metrics:
        lines.append("### 3.3 Other Diagnostic Metrics\n")
        lines += _metric_table("Metric", other_metrics, systems, stats)

    lines.append("## 4. Cost, Latency & Reliability Tradeoffs\n")
    lines.append("| System | Median Latency | Median Model Calls | Median Tokens | Failures | Success Rate |")
    lines.append("| :--- | :---: | :---: | :---: | :---: | :---: |")
    for s in systems:
        figures = telemetry.get(s, {})
        latency, calls, tokens = (
            _shown(figures.get(name, {}).get("median"), form)
            for name, form in (("latency", "{:.2f}s"), ("model_calls", "{:g}"), ("total_tokens", "{:.0f}"))
        )
        success = _shown(figures.get("success_rate"), "{:.1%}")
        failures = _shown(figures.get("failures_count"))
        lines.append(f"| `{s}` | {latency} | {calls} | {tokens} | {failures} | {success} |")

    # Stage timing breakdown if present
    has_stage_timings = any(bool(telemetry.get(s, {}).get("stage_timings")) for s in systems)
    if has_stage_timings:
        lines.append("\n**Stage Latency Breakdown (Mean Seconds):**\n")
        all_stages = sorted({stage for s in systems for stage in telemetry.get(s, {}).get("stage_timings", {}).keys()})
        stg_header = "| System | " + " | ".join(f"`{stg}`" for stg in all_stages) + " |"
        stg_sep = "| :--- | " + " | ".join(":---:" for _ in all_stages) + " |"
        lines.append(stg_header)
        lines.append(stg_sep)
        for s in systems:
            stg_map = telemetry.get(s, {}).get("stage_timings", {})
            stg_vals = [f"{stg_map[stg]:.2f}s" if stg in stg_map else "-" for stg in all_stages]
            lines.append(f"| `{s}` | " + " | ".join(stg_vals) + " |")

    lines.append("\n**Architecture Tradeoff Multipliers (vs Strong Prompt):**")
    for name in ("latency", "call", "token"):
        shown = _shown(multipliers.get(f"{name}_multiplier"), "`{}x`")
        lines.append(f"- **{name.capitalize()} Multiplier:** {shown}")

    lines.append("\n## 5. Structural Diversity & Reference Distribution Distance\n")
    lines.append("| System | Verdict | Score [0-1] | Mean Raw CV | Converged Dimensions |")
    lines.append("| :--- | :---: | :---: | :---: | :--- |")

    for s in systems:
        d_info = diversity.get(s, {}).get("details", {})
        verdict = d_info.get("verdict", NOT_EVALUATED)
        score = cv = dimensions = "unknown"
        if verdict != NOT_EVALUATED:
            score = _shown(diversity[s].get("score"), "{:.3f}")
            cv = _shown(d_info.get("mean_raw_cv", d_info.get("mean_cv")), "{:.3f}")
            dimensions = ", ".join(d_info.get("converged_dimensions", [])) or "None"
        lines.append(f"| `{s}` | **{verdict}** | {score} | {cv} | {dimensions} |")

    if denominators.get("failures"):
        lines.append("\n## 6. Failures\n")
    for failure in denominators.get("failures", []):
        reason = " ".join((failure.get("reason") or "no reason recorded").split())
        lines.append(
            f"- `{failure['system']}`, case `{failure.get('case_id', 'unknown')}`: {reason} "
            f"({failure['classification']})")

    return "\n".join(lines) + "\n"


def write_benchmark_reports(
    run: BenchmarkRun,
    output_dir: Path | str | None = None,
) -> dict[str, Path]:
    """Writes JSON, Markdown summary, and per-case results to output/evaluation/."""
    out_dir = Path(output_dir) if output_dir else DEFAULT_EVAL_OUTPUT_DIR
    out_dir.mkdir(parents=True, exist_ok=True)
    cases_dir = out_dir / "cases"
    cases_dir.mkdir(parents=True, exist_ok=True)

    # 1. Markdown summary
    md_content = generate_markdown_report(run)
    md_path = out_dir / "benchmark-summary.md"
    atomic_write_text(md_path, md_content)

    # 2. Complete results JSON
    json_path = out_dir / "benchmark-results.json"
    atomic_write_text(json_path, run.to_json(indent=2))

    # 3. Individual case JSONs
    for res in run.case_results:
        case_path = cases_dir / f"{res.case_id}.json"
        atomic_write_text(case_path, json.dumps(res.to_dict(), indent=2, default=str))

    return {
        "markdown": md_path,
        "json": json_path,
        "cases_dir": cases_dir,
    }


def compare_runs(
    current_run: BenchmarkRun,
    reference_run: BenchmarkRun,
) -> dict[str, Any]:
    """Compares howlwriter_full in two runs. A run passes only if every figure can be compared."""
    def figures(run: BenchmarkRun) -> dict[str, float]:
        stats = run.summary.get("metric_statistics", {}).get("howlwriter_full", {})
        means = {name: figure["mean"] for name, figure in stats.items() if figure.get("mean") is not None}
        success = run.summary.get("telemetry", {}).get("howlwriter_full", {}).get("success_rate")
        return means if success is None else {**means, "success_rate": success}

    def versions(run: BenchmarkRun) -> dict[str, str]:
        return {
            name: score.get("metric_version", "v1")
            for result in run.to_dict()["case_results"]
            for scores in result.get("metric_scores", {}).values() for name, score in scores.items()
        }

    current, reference = figures(current_run), figures(reference_run)
    not_comparable = []
    before, now = versions(reference_run), versions(current_run)
    if remade := sorted(name for name in before.keys() & now.keys() if before[name] != now[name]):
        not_comparable.append(f"HowlWriter measures {', '.join(remade)} in another way since the reference run.")
        current, reference = ({k: v for k, v in run.items() if k not in remade} for run in (current, reference))
    if current_run.prepared_texts is None or reference_run.prepared_texts is None:
        not_comparable.append("An earlier version of HowlWriter wrote one of the files, with wrong figures.")
    elif current_run.prepared_texts != reference_run.prepared_texts:
        not_comparable.append("One of the runs used prepared texts.")
    missing = sorted(set(reference) - set(current))
    if missing or not reference:
        what = ", ".join(missing) or "any figure of howlwriter_full"
        not_comparable.append(f"The {'current' if missing else 'reference'} run does not have {what}.")

    changes = [
        {"metric": name, "previous": reference[name], "current": current[name],
         "delta": round(current[name] - reference[name], 4)}
        for name in current if name in reference
    ]
    regressions = [change for change in changes if change["delta"] < -0.05]
    return {
        "current_run_id": current_run.run_id,
        "reference_run_id": reference_run.run_id,
        "regressions": regressions,
        "improvements": [change for change in changes if change["delta"] > 0.05],
        "not_comparable": not_comparable,
        "status": "REGRESSION_DETECTED" if regressions else "NOT_COMPARABLE" if not_comparable else "PASS",
    }
