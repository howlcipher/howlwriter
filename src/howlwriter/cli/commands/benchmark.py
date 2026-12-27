"""CLI command for empirical evaluation and benchmarking: `howlwriter benchmark`."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys

from howlwriter.evaluation.fixtures import get_benchmark_suite, load_all_cases
from howlwriter.evaluation.models import BenchmarkSuite
from howlwriter.evaluation.reports import (
    compare_runs,
    generate_markdown_report,
    write_benchmark_reports,
)
from howlwriter.evaluation.runner import BenchmarkRunner


def add_subparser(subparsers: argparse._SubParsersAction) -> argparse.ArgumentParser:
    parser = subparsers.add_parser(
        "benchmark",
        help="Run, inspect, and report empirical benchmarks against baselines.",
    )
    benchmark_subparsers = parser.add_subparsers(dest="benchmark_command")

    # 1. howlwriter benchmark run
    run_parser = benchmark_subparsers.add_parser("run", help="Execute benchmark suite.")
    _add_run_arguments(run_parser)
    run_parser.set_defaults(handler=handle_run)

    # 2. howlwriter benchmark list
    list_parser = benchmark_subparsers.add_parser("list", help="List available benchmark cases and suites.")
    list_parser.add_argument("--category", help="Filter by category.")
    list_parser.add_argument("--json", dest="output_json", action="store_true", help="Output machine-readable JSON.")
    list_parser.set_defaults(handler=handle_list)

    # 3. howlwriter benchmark report
    report_parser = benchmark_subparsers.add_parser("report", help="Render report from previous benchmark run.")
    report_parser.add_argument("--results-path", default="output/evaluation/benchmark-results.json", help="Path to benchmark-results.json.")
    report_parser.add_argument("--json", dest="output_json", action="store_true", help="Output JSON instead of Markdown.")
    report_parser.set_defaults(handler=handle_report)

    # 4. howlwriter benchmark compare
    compare_parser = benchmark_subparsers.add_parser("compare", help="Compare current run against reference baseline.")
    compare_parser.add_argument("--current", required=True, help="Path to current benchmark-results.json.")
    compare_parser.add_argument("--reference", required=True, help="Path to reference benchmark-results.json.")
    compare_parser.add_argument("--json", dest="output_json", action="store_true", help="Output JSON comparison.")
    compare_parser.set_defaults(handler=handle_compare)

    # 5. howlwriter benchmark validate
    validate_parser = benchmark_subparsers.add_parser(
        "validate",
        help="Validate evaluator calibration, sensitivity gaps, and judge bias.",
    )
    validate_parser.add_argument("--json", dest="output_json", action="store_true", help="Output machine-readable JSON.")
    validate_parser.set_defaults(handler=handle_validate)

    # Default if subcommand is omitted: run
    _add_run_arguments(parser)
    parser.set_defaults(handler=handle_run)
    return parser


def _add_run_arguments(parser: argparse.ArgumentParser) -> None:
    parser.add_argument(
        "--suite", default="core",
        help="Suite to run: core, core_2 (other tasks of the same kinds), all, academic, technical, "
             "rewrite, professional.",
    )
    parser.add_argument("--case", dest="case_id", help="Execute a single case by ID.")
    parser.add_argument(
        "--baseline",
        default="raw_model,strong_prompt,howlwriter_full",
        help="Comma-separated baselines: raw_model, strong_prompt, howlwriter_minimal, howlwriter_full.",
    )
    parser.add_argument("--repeat", type=int, default=1, help="Number of repetitions per case (default: 1).")
    parser.add_argument("--output", default="output/evaluation", help="Directory to save benchmark reports.")
    parser.add_argument("--deterministic-only", action="store_true", help="Run only deterministic metrics without LLM judges.")
    parser.add_argument(
        "--mock-models",
        action="store_true",
        help="Test the benchmark itself with prepared texts. No model is asked, no system is measured.",
    )
    parser.add_argument("--json", dest="output_json", action="store_true", help="Output machine-readable JSON to stdout.")


def handle_run(args: argparse.Namespace) -> int:
    suite_name = getattr(args, "suite", "core")
    case_id = getattr(args, "case_id", None)
    baselines_arg = getattr(args, "baseline", "raw_model,strong_prompt,howlwriter_full")
    repeat = getattr(args, "repeat", 1)
    out_dir = getattr(args, "output", "output/evaluation")
    deterministic_only = getattr(args, "deterministic_only", False)
    mock_models = getattr(args, "mock_models", False)
    output_json = getattr(args, "output_json", False)

    baselines = [b.strip() for b in baselines_arg.split(",") if b.strip()]

    if case_id:
        all_cases = load_all_cases()
        matching = [c for c in all_cases if c.id == case_id.strip()]
        if not matching:
            print(f"error: Case '{case_id}' not found.", file=sys.stderr)
            return 1
        suite = BenchmarkSuite(name=f"case_{case_id}", cases=matching)
    else:
        suite = get_benchmark_suite(suite_name)

    mock_gen = None
    if mock_models:
        mock_gen = lambda sys_id, prompt: f"Mock evaluation response for {sys_id}. Verifiable facts: 90 days, $45,000, 99.9% uptime SLA."

    runner = BenchmarkRunner(
        mock_generator=mock_gen,
        deterministic_only=deterministic_only,
    )

    if not output_json:
        print(f"Running HowlWriter Benchmark Suite: '{suite.name}' ({len(suite.cases)} cases, {repeat} reps)...")

    run_result = runner.run_suite(
        suite=suite,
        baselines=baselines,
        repeat=repeat,
    )

    # Write deliverables to output directory
    saved_paths = write_benchmark_reports(run_result, output_dir=out_dir)

    if output_json:
        print(run_result.to_json(indent=2))
    else:
        md_content = generate_markdown_report(run_result)
        print("\n" + md_content)
        print(f"\nBenchmark artifacts written to: {out_dir}/")
        print(f"  Summary: {saved_paths['markdown']}")
        print(f"  Full JSON: {saved_paths['json']}")

    failures = run_result.summary["denominators"]
    if failures["failed_evaluations_count"] == len(run_result.case_results) * len(baselines):
        print(f"error: no system produced a text: {failures['failures'][0]['reason']}", file=sys.stderr)
        return 1
    return 0


def handle_list(args: argparse.Namespace) -> int:
    cases = load_all_cases()
    category = getattr(args, "category", None)
    if category:
        cases = [c for c in cases if category.lower() in c.category.lower()]

    output_json = getattr(args, "output_json", False)
    if output_json:
        print(json.dumps([c.to_dict() for c in cases], indent=2))
        return 0

    print(f"Available Benchmark Cases ({len(cases)} total):\n")
    print(f"{'ID':<32} {'MODE':<12} {'CATEGORY':<28} {'REQUIREMENTS'}")
    print("-" * 95)
    for c in cases:
        req_keys = ", ".join(c.requirements.keys()) if c.requirements else "standard"
        print(f"{c.id:<32} {c.mode:<12} {c.category:<28} {req_keys}")
    return 0


def handle_report(args: argparse.Namespace) -> int:
    results_path = Path(args.results_path)
    if not results_path.is_file():
        print(f"error: Results file not found: {results_path}", file=sys.stderr)
        return 1

    from howlwriter.evaluation.models import BenchmarkRun
    data = json.loads(results_path.read_text(encoding="utf-8"))
    run = BenchmarkRun.from_dict(data)

    if getattr(args, "output_json", False):
        print(json.dumps(run.summary, indent=2))
    else:
        print(generate_markdown_report(run))
    return 0


def handle_compare(args: argparse.Namespace) -> int:
    curr_path = Path(args.current)
    ref_path = Path(args.reference)
    if not curr_path.is_file() or not ref_path.is_file():
        print("error: Current or reference results file not found.", file=sys.stderr)
        return 1

    from howlwriter.evaluation.models import BenchmarkRun
    curr_run = BenchmarkRun.from_dict(json.loads(curr_path.read_text(encoding="utf-8")))
    ref_run = BenchmarkRun.from_dict(json.loads(ref_path.read_text(encoding="utf-8")))

    comparison = compare_runs(curr_run, ref_run)
    if getattr(args, "output_json", False):
        print(json.dumps(comparison, indent=2))
    else:
        print(f"Regression Comparison: {comparison['status']}")
        if comparison["regressions"]:
            print("\nRegressions Detected:")
            for r in comparison["regressions"]:
                print(f"  - {r['metric']}: {r['previous']} -> {r['current']} (delta: {r['delta']})")
        for reason in comparison["not_comparable"]:
            print(f"Not comparable: {reason}")
        if comparison["status"] == "PASS":
            print("No mean of howlwriter_full fell by more than 0.05.")
    return 0 if comparison["status"] == "PASS" else 1


def handle_validate(args: argparse.Namespace) -> int:
    from howlwriter.evaluation.calibration import EvaluatorHealthChecker
    from howlwriter.evaluation.judges import DeterministicJudge, JudgeCalibrationChecker

    checker = EvaluatorHealthChecker()
    eval_health = checker.check_all()

    judge_checker = JudgeCalibrationChecker()
    judge_res = judge_checker.calibrate(DeterministicJudge())

    output_json = getattr(args, "output_json", False)
    if output_json:
        payload = {
            "evaluator_health": {
                name: {
                    "health": res.health.value,
                    "positive_controls_passed": res.positive_controls_passed,
                    "positive_controls_total": res.positive_controls_total,
                    "negative_controls_passed": res.negative_controls_passed,
                    "negative_controls_total": res.negative_controls_total,
                    "sensitivity_gap": res.sensitivity_gap,
                    "notes": res.notes,
                }
                for name, res in eval_health.items()
            },
            "judge_calibration": {
                "status": judge_res.status,
                "symmetry_rate": judge_res.symmetry_rate,
                "identical_tie_rate": judge_res.identical_tie_rate,
                "control_accuracy": judge_res.control_accuracy,
                "position_bias_detected": judge_res.position_bias_detected,
            },
        }
        print(json.dumps(payload, indent=2))
        all_ok = all(r.is_healthy() for r in eval_health.values()) and judge_res.is_healthy()
        return 0 if all_ok else 1

    print("=== HowlWriter Evaluator Calibration & Sensitivity Audit ===\n")
    print(f"{'METRIC':<26} {'HEALTH':<12} {'POS PASS':<10} {'NEG PASS':<10} {'GAP':<8} {'STATUS'}")
    print("-" * 75)
    all_healthy = True
    for name, res in eval_health.items():
        is_h = res.is_healthy()
        if not is_h:
            all_healthy = False
        health_str = res.health.value.upper()
        pos_str = f"{res.positive_controls_passed}/{res.positive_controls_total}"
        neg_str = f"{res.negative_controls_passed}/{res.negative_controls_total}"
        print(
            f"{name:<26} {health_str:<12} {pos_str:<10} "
            f"{neg_str:<10} {res.sensitivity_gap:<8.3f} {'PASS' if is_h else 'FAIL'}"
        )

    print("\n=== Pairwise Judge Calibration & Bias Audit ===")
    print(f"Status:                 {judge_res.status}")
    print(f"Symmetry Pass Rate:     {judge_res.symmetry_rate * 100:.1f}%")
    print(f"Identical Input TIE:    {judge_res.identical_tie_rate * 100:.1f}%")
    print(f"Control Accuracy:       {judge_res.control_accuracy * 100:.1f}%")
    print(f"Position Bias Detected: {'YES' if judge_res.position_bias_detected else 'NO'}\n")

    if all_healthy and judge_res.is_healthy():
        print("Verdict: ALL EVALUATORS AND JUDGES CALIBRATED & HEALTHY.")
        return 0
    else:
        print("Verdict: CALIBRATION FAILURE OR METRIC DEGRADATION DETECTED.", file=sys.stderr)
        return 1

