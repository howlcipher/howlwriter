"""HowlWriter empirical evaluation and benchmarking package."""

from howlwriter.evaluation.fixtures import (
    get_benchmark_suite,
    load_all_cases,
)
from howlwriter.evaluation.judges import (
    BenchmarkJudge,
    DeterministicJudge,
    ModelJudge,
    ScriptedJudge,
)
from howlwriter.evaluation.models import (
    BaselineType,
    BenchmarkCase,
    BenchmarkRun,
    BenchmarkSuite,
    CandidateOutput,
    CaseEvaluationResult,
    IndependenceStatus,
    MetricScore,
    PairwiseComparison,
)
from howlwriter.evaluation.reports import (
    compare_runs,
    generate_markdown_report,
    write_benchmark_reports,
)
from howlwriter.evaluation.runner import BenchmarkRunner

__all__ = [
    "BaselineType",
    "BenchmarkCase",
    "BenchmarkJudge",
    "BenchmarkRun",
    "BenchmarkRunner",
    "BenchmarkSuite",
    "CandidateOutput",
    "CaseEvaluationResult",
    "DeterministicJudge",
    "IndependenceStatus",
    "MetricScore",
    "ModelJudge",
    "PairwiseComparison",
    "ScriptedJudge",
    "compare_runs",
    "generate_markdown_report",
    "get_benchmark_suite",
    "load_all_cases",
    "write_benchmark_reports",
]
