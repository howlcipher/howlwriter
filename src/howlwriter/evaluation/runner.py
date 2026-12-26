"""Benchmark execution engine coordinating baselines, metrics, and judging."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Callable, Sequence

from howlwriter.diagnostic.run_record import (
    generate_run_id,
    get_git_revision,
    get_howlwriter_version,
)
from howlwriter.evaluation.baselines import BaselineRunner
from howlwriter.evaluation.judges import (
    BenchmarkJudge,
    DeterministicJudge,
    ModelJudge,
)
from howlwriter.evaluation.metrics import (
    EVALUATORS,
    StructuralDiversityEvaluator,
    get_evaluator,
)
from howlwriter.evaluation.models import (
    BenchmarkRun,
    BenchmarkSuite,
    CandidateOutput,
    CaseEvaluationResult,
    MetricScore,
    PairwiseComparison,
)
from howlwriter.evaluation.statistics import (
    compute_descriptive_stats,
    determine_verdict,
)


class BenchmarkRunner:
    """Coordinates running a benchmark suite against baselines and judging results."""

    def __init__(
        self,
        judge: BenchmarkJudge | None = None,
        mock_generator: Callable[[str, str], str] | None = None,
        deterministic_only: bool = False,
    ) -> None:
        # A model that judges prepared texts would cost quota and say nothing.
        self.deterministic_only = deterministic_only or (mock_generator is not None and judge is None)
        self.judge = DeterministicJudge() if self.deterministic_only else judge or ModelJudge()
        self.baseline_runner = BaselineRunner(mock_generator=mock_generator)

    def run_suite(
        self,
        suite: BenchmarkSuite,
        baselines: Sequence[str] = ("raw_model", "strong_prompt", "howlwriter_full"),
        repeat: int = 1,
        seed: int = 42,
    ) -> BenchmarkRun:
        """Executes the benchmark suite across all requested systems and repetitions."""
        systems = self.baseline_runner.systems
        unknown = [name for name in baselines if name not in systems]
        if unknown:
            raise ValueError(f"Unknown baseline: {', '.join(unknown)}. Choose from: {', '.join(systems)}.")

        run_id = generate_run_id().replace("hw-", "bench-")
        timestamp = datetime.now(timezone.utc).isoformat()
        git_commit = get_git_revision()
        hw_version = get_howlwriter_version()

        case_results: list[CaseEvaluationResult] = []
        outputs_by_system: dict[str, list[CandidateOutput]] = {b: [] for b in baselines}
        metric_failures: list[dict[str, Any]] = []

        for rep in range(repeat):
            for number, case in enumerate(suite.cases):
                cand_outputs: dict[str, CandidateOutput] = {}
                metric_scores: dict[str, dict[str, MetricScore]] = {}

                # 1. Execute each system
                for baseline_id in baselines:
                    cand = systems[baseline_id](case)
                    cand_outputs[baseline_id] = cand
                    outputs_by_system[baseline_id].append(cand)

                # 2. Evaluate deterministic metrics for the texts that exist
                for sys_id, cand in cand_outputs.items():
                    if not cand.success:
                        continue
                    metric_scores[sys_id] = {}
                    # Factuality also lists the figures that a person should check, so every text gets it.
                    metrics_to_run = dict.fromkeys([*(case.metrics or EVALUATORS), "factuality"])
                    for metric_name in metrics_to_run:
                        if metric_name == "structural_diversity":
                            continue  # Evaluated over batches
                        evaluator = get_evaluator(metric_name)
                        if evaluator is not None:
                            try:
                                score = evaluator.evaluate(case, cand)
                                metric_scores[sys_id][metric_name] = score
                            except Exception as err:
                                metric_failures.append({
                                    "system": sys_id,
                                    "case_id": case.id,
                                    "classification": "METRIC_FAILURE",
                                    "reason": f"The metric {metric_name} could not be computed: {err}",
                                })

                # 3. Blinded Pairwise Judging (Full HW vs Strong Prompt, Full HW vs Raw Model)
                pairwise_comps: list[PairwiseComparison] = []
                primary_hw = "howlwriter_full" if "howlwriter_full" in cand_outputs else None
                if primary_hw and cand_outputs[primary_hw].success:
                    for n, comp_sys in enumerate(("strong_prompt", "raw_model", "howlwriter_minimal")):
                        if comp_sys in cand_outputs and cand_outputs[comp_sys].success:
                            comp = self.judge.judge(
                                case=case,
                                cand_1=cand_outputs[primary_hw],
                                cand_2=cand_outputs[comp_sys],
                                seed=seed + rep + number + n,
                            )
                            pairwise_comps.append(comp)

                case_res = CaseEvaluationResult(
                    case_id=case.id,
                    repetition_index=rep,
                    candidate_outputs=cand_outputs,
                    metric_scores=metric_scores,
                    pairwise_comparisons=pairwise_comps,
                )
                case_results.append(case_res)

        # 4. Batch Structural Diversity Evaluation per system
        diversity_evaluator = StructuralDiversityEvaluator()
        structural_diversity_scores: dict[str, MetricScore] = {}
        for sys_id, outputs in outputs_by_system.items():
            structural_diversity_scores[sys_id] = diversity_evaluator.evaluate_batch(outputs)

        # 5. Statistical Aggregation & Summary
        summary = self._build_summary(
            case_results=case_results,
            systems=list(baselines),
            diversity_scores=structural_diversity_scores,
            outputs_by_system=outputs_by_system,
            metric_failures=metric_failures,
            suite=suite,
        )

        return BenchmarkRun(
            run_id=run_id,
            suite_name=suite.name,
            timestamp=timestamp,
            git_commit=git_commit,
            howlwriter_version=hw_version,
            baselines=list(baselines),
            repeat=repeat,
            deterministic_only=self.deterministic_only,
            prepared_texts=self.baseline_runner.mock_generator is not None,
            case_results=case_results,
            summary=summary,
        )

    def _build_summary(
        self,
        case_results: list[CaseEvaluationResult],
        systems: list[str],
        diversity_scores: dict[str, MetricScore],
        outputs_by_system: dict[str, list[CandidateOutput]],
        metric_failures: list[dict[str, Any]],
        suite: BenchmarkSuite | None = None,
    ) -> dict[str, Any]:
        """Aggregates win/loss/tie outcomes, statistics, cost/latency tradeoffs."""
        total_cases = len(case_results)
        suite_total_cases = len(suite.cases) if suite is not None else total_cases

        # Metric averages per system
        metric_values_by_sys: dict[str, dict[str, list[float]]] = {s: {} for s in systems}
        for res in case_results:
            for s, metrics in res.metric_scores.items():
                for m_name, m_score in metrics.items():
                    values = metric_values_by_sys[s].setdefault(m_name, [])
                    if m_score.score is not None:
                        values.append(m_score.score)

        metric_stats_by_sys: dict[str, dict[str, Any]] = {s: {} for s in systems}
        for s in systems:
            for m_name, vals in metric_values_by_sys[s].items():
                metric_stats_by_sys[s][m_name] = compute_descriptive_stats(vals)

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

        # Pairwise win/loss/tie aggregation (Full HW vs Strong Prompt)
        pairwise_outcomes: dict[str, dict[str, Any]] = {}
        for res in case_results:
            for comp in res.pairwise_comparisons:
                pair_key = f"{comp.candidate_a_system}_vs_{comp.candidate_b_system}"
                # Normalize pair key
                if "howlwriter_full" in (comp.candidate_a_system, comp.candidate_b_system):
                    other = comp.candidate_b_system if comp.candidate_a_system == "howlwriter_full" else comp.candidate_a_system
                    canonical_key = f"howlwriter_full_vs_{other}"
                else:
                    canonical_key = pair_key

                stats_bucket = pairwise_outcomes.setdefault(
                    canonical_key,
                    {
                        "hw_wins": 0,
                        "baseline_wins": 0,
                        "ties": 0,
                        "inconclusive": 0,
                        "total_comparisons": 0,
                        "eligible_cases": total_cases,
                    },
                )
                stats_bucket["total_comparisons"] += 1
                if comp.winning_system == "howlwriter_full":
                    stats_bucket["hw_wins"] += 1
                elif comp.winning_system == "TIE":
                    stats_bucket["ties"] += 1
                elif comp.winning_system == "INCONCLUSIVE":
                    stats_bucket["inconclusive"] += 1
                else:
                    stats_bucket["baseline_wins"] += 1

        # Verdicts for primary comparisons
        verdicts: dict[str, Any] = {}
        for pair_key, counts in pairwise_outcomes.items():
            verdicts[pair_key] = determine_verdict(
                wins_hw=counts["hw_wins"],
                wins_baseline=counts["baseline_wins"],
                ties=counts["ties"],
            )

        failures_list = [
            {
                "system": system,
                "case_id": res.case_id,
                "classification": output.failure_classification,
                "reason": output.failure_reason,
            }
            for system in systems
            for res in case_results
            if not (output := res.candidate_outputs[system]).success
        ]
        denominators = {
            "suite_total_cases": suite_total_cases,
            "evaluated_cases": total_cases,
            "failed_evaluations_count": len(failures_list),
            "failures": failures_list + metric_failures,
        }

        # Latency & Cost Multipliers
        telemetry_by_sys: dict[str, dict[str, Any]] = {}
        for s, outputs in outputs_by_system.items():
            latencies = [o.latency_seconds for o in outputs if o.success]
            calls = [o.model_calls for o in outputs if o.success]
            tokens = [o.token_usage.get("total_tokens") for o in outputs if o.success]
            failures = sum(1 for o in outputs if not o.success)

            # Stage timings breakdown
            stage_acc: dict[str, list[float]] = {}
            for o in outputs:
                if o.success and o.stage_timings:
                    for stg, dur in o.stage_timings.items():
                        stage_acc.setdefault(stg, []).append(dur)
            stage_timings_avg = {
                stg: round(sum(durs) / len(durs), 3)
                for stg, durs in stage_acc.items()
                if durs
            }

            telemetry_by_sys[s] = {
                "latency": compute_descriptive_stats(latencies),
                # The median of the few known figures would not describe the system.
                "model_calls": compute_descriptive_stats([] if None in calls else calls),
                "total_tokens": compute_descriptive_stats([] if None in tokens else tokens),
                "failures_count": failures,
                "success_rate": round(len(latencies) / len(outputs), 4) if outputs else 0.0,
                "stage_timings": stage_timings_avg,
            }

        # Calculate multipliers relative to strong_prompt
        def multiplier(figure: str) -> float | None:
            full, strong = (
                telemetry_by_sys.get(system, {}).get(figure, {}).get("median")
                for system in ("howlwriter_full", "strong_prompt")
            )
            return round(full / strong, 2) if full and strong else None

        multipliers = {
            "latency_multiplier": multiplier("latency"),
            "call_multiplier": multiplier("model_calls"),
            "token_multiplier": multiplier("total_tokens"),
        }

        # No metric can say whether these figures are right.
        new_figures = {
            s: [len(scores["factuality"].details["new_figures"]) for res in case_results
                if "factuality" in (scores := res.metric_scores.get(s, {}))] for s in systems
        }

        # Structural diversity comparisons
        diversity_summary = {
            s: score.to_dict() for s, score in diversity_scores.items()
        }

        return {
            "total_cases_evaluated": total_cases,
            "systems_evaluated": systems,
            "denominators": denominators,
            "quality_metrics": {s: {m: v for m, v in metric_stats_by_sys[s].items() if m in QUALITY_METRIC_NAMES} for s in systems},
            "assurance_metrics": {s: {m: v for m, v in metric_stats_by_sys[s].items() if m in ASSURANCE_METRIC_NAMES} for s in systems},
            "metric_statistics": metric_stats_by_sys,
            "figures_to_check": {s: sum(counts) if counts else None for s, counts in new_figures.items()},
            "pairwise_outcomes": pairwise_outcomes,
            "verdicts": verdicts,
            "telemetry": telemetry_by_sys,
            "tradeoff_multipliers": multipliers,
            "structural_diversity": diversity_summary,
        }
