"""The figures of a benchmark run are measured, or they are missing."""

from __future__ import annotations

import pytest

from howlwriter.evaluation import runner as runner_module
from howlwriter.evaluation.models import BenchmarkCase, BenchmarkSuite
from howlwriter.evaluation.runner import BenchmarkRunner

TEXT = "The tide rises twice a day because the Moon pulls on the sea."
SUITE = BenchmarkSuite(name="tides", cases=[
    BenchmarkCase(id=f"case-{number}", task="Explain the tides.", mode="technical") for number in range(3)
])


def test_a_system_that_failed_has_no_scores(model):
    """The writer answers, the humanizer does not: only the full pipeline fails."""
    model(writer=TEXT)

    run = BenchmarkRunner(deterministic_only=True).run_suite(SUITE, ["strong_prompt", "howlwriter_full"])

    assert [sorted(result.metric_scores) for result in run.case_results] == [["strong_prompt"]] * 3
    assert run.summary["metric_statistics"]["howlwriter_full"] == {}
    assert run.summary["pairwise_outcomes"] == {}
    figures = run.summary["telemetry"]["howlwriter_full"]
    assert (figures["failures_count"], figures["success_rate"]) == (3, 0.0)
    assert (figures["latency"]["median"], figures["model_calls"]["median"]) == (None, None)
    failures = run.summary["denominators"]["failures"]
    assert [(failure["system"], failure["case_id"]) for failure in failures] == [
        ("howlwriter_full", case.id) for case in SUITE.cases
    ]
    assert all("timed out" in failure["reason"] for failure in failures)


def test_the_judge_reads_howlwriter_first_in_every_second_comparison(model):
    """A judge who prefers the first text would otherwise help one system."""
    stand_in = model(writer="Text.", humanizer="Text.", final_reviewer='{"winner": "A", "meaning_preserved": true}')
    cases = [BenchmarkCase(id=f"task-{n}", task="Explain the tides.", mode="technical") for n in range(4)]

    result = BenchmarkRunner().run_suite(
        BenchmarkSuite(name="four", cases=cases), ["raw_model", "strong_prompt", "howlwriter_full"], repeat=2)

    assert "final_reviewer" in stand_in.roles
    first = {(p.case_id, c.repetition_index, p.candidate_a_system if p.candidate_a_system != "howlwriter_full"
              else p.candidate_b_system): p.position_order[0] == "howlwriter_full"
             for c in result.case_results for p in c.pairwise_comparisons}
    assert len(first) == 16
    for (case, repetition, other), howlwriter_first in first.items():
        third = "raw_model" if other == "strong_prompt" else "strong_prompt"
        assert first[case, 1 - repetition, other] is not howlwriter_first
        assert first[case, repetition, third] is not howlwriter_first
    for other in ("raw_model", "strong_prompt"):
        assert sum(first[f"task-{n}", 0, other] for n in range(4)) == 2


def test_a_comparison_needs_both_figures(model):
    model(writer=TEXT, humanizer=TEXT, final_reviewer='{"meaning_preserved": true}')
    systems = ["strong_prompt", "howlwriter_full"]

    summary = BenchmarkRunner(deterministic_only=True).run_suite(SUITE, systems).summary
    calls = summary["telemetry"]["howlwriter_full"]["model_calls"]["median"]
    assert summary["tradeoff_multipliers"]["call_multiplier"] == calls > 1
    assert summary["tradeoff_multipliers"]["token_multiplier"] is None

    alone = BenchmarkRunner(deterministic_only=True).run_suite(SUITE, ["howlwriter_full"]).summary
    assert set(alone["tradeoff_multipliers"].values()) == {None}


def test_tokens_are_missing_if_one_call_did_not_report_them(model):
    stand_in = model(tokens=50, writer=TEXT)
    reported = BenchmarkRunner(deterministic_only=True).run_suite(SUITE, ["raw_model"]).summary
    assert reported["telemetry"]["raw_model"]["total_tokens"]["median"] == 50

    execute = stand_in.execute

    def forgetful(request, custom_backend=None):
        result = execute(request)
        if len(stand_in.requests) % 3 == 0:
            result.metadata.clear()
        return result

    stand_in.execute = forgetful
    partly = BenchmarkRunner(deterministic_only=True).run_suite(SUITE, ["raw_model"]).summary
    assert partly["telemetry"]["raw_model"]["total_tokens"]["median"] is None


def test_prepared_texts_are_marked_and_cost_no_model_call(model):
    stand_in = model(final_reviewer='{"winner": "A"}')
    systems = ["strong_prompt", "howlwriter_full"]

    run = BenchmarkRunner(mock_generator=lambda system, prompt: TEXT).run_suite(SUITE, systems)

    assert (run.prepared_texts, run.deterministic_only, stand_in.requests) == (True, True, [])
    assert len(run.case_results[0].pairwise_comparisons) == 1


def test_an_unknown_system_is_an_error():
    """It was once run as the strong prompt and reported under the wrong name."""
    with pytest.raises(ValueError, match="Unknown baseline: howlwriter-full. Choose from: raw_model"):
        BenchmarkRunner().run_suite(SUITE, ["raw_model", "howlwriter-full"])


def test_a_metric_that_crashes_gives_no_score(model, monkeypatch):
    model(writer=TEXT)
    find = runner_module.get_evaluator

    class Crash:
        def evaluate(self, case, candidate):
            raise ZeroDivisionError("division by zero")

    monkeypatch.setattr(
        runner_module, "get_evaluator", lambda name: Crash() if name == "factuality" else find(name))

    summary = BenchmarkRunner(deterministic_only=True).run_suite(SUITE, ["raw_model"]).summary

    assert "factuality" not in summary["metric_statistics"]["raw_model"]
    assert "requirement_satisfaction" in summary["metric_statistics"]["raw_model"]
    assert summary["telemetry"]["raw_model"]["success_rate"] == 1.0
    [failure, *_] = summary["denominators"]["failures"]
    assert failure["reason"] == "The metric factuality could not be computed: division by zero"


def test_a_metric_without_a_figure_does_not_change_the_mean(model):
    """Only the second task has material to compare with. The first would once have added a made-up value."""
    model(writer="The trial had 240 participants, and 9 of them left.")
    cases = [
        BenchmarkCase(id="without", task="Describe the trial."),
        BenchmarkCase(id="with", task="Describe the trial.", metrics=["requirement_satisfaction"],
                      source_corpus=[{"title": "The trial", "snippet": "The trial had 240 participants."}]),
    ]

    run = BenchmarkRunner(deterministic_only=True).run_suite(BenchmarkSuite(name="two", cases=cases), ["raw_model"])

    without, with_material = (result.metric_scores["raw_model"] for result in run.case_results)
    assert (without["factuality"].score, with_material["factuality"].score) == (None, 1.0)
    figures = run.summary["metric_statistics"]["raw_model"]
    assert (figures["factuality"]["mean"], figures["factuality"]["n"]) == (1.0, 1)
    assert (figures["voice_fidelity"]["mean"], figures["meaning_preservation"]["mean"]) == (None, None)
    assert run.summary["figures_to_check"] == {"raw_model": 3}  # 240 and 9 without material, 9 with it
