"""A metric is called calibrated only if it has scored its own controls correctly."""

from __future__ import annotations

import pytest

from howlwriter.evaluation.calibration import EvaluatorHealthChecker, get_calibration_case
from howlwriter.evaluation.metrics import EVALUATORS, StructuralDiversityEvaluator
from howlwriter.evaluation.models import EvaluatorHealth, MetricScore


def test_every_metric_has_controls():
    """Two metrics had none and were called calibrated all the same."""
    assert set(EvaluatorHealthChecker().check_all()) == set(EVALUATORS)


@pytest.mark.parametrize("name", EVALUATORS)
def test_every_metric_tells_its_good_texts_from_its_bad_ones(name):
    result = EvaluatorHealthChecker().check_metric_health(name)

    assert result.health == EvaluatorHealth.CALIBRATED, result.notes
    assert result.positive_controls_passed == result.positive_controls_total > 0
    assert result.negative_controls_passed == result.negative_controls_total > 0
    assert result.sensitivity_gap >= 0.3


@pytest.mark.parametrize("name", EVALUATORS)
@pytest.mark.parametrize("answer", [0.0, 0.5, 1.0, None])
def test_the_metric_itself_is_tested(monkeypatch, name, answer):
    """Factuality gave 0 to every whole text and was called calibrated: only a part of it was tested."""
    method = "evaluate_batch" if name == "structural_diversity" else "evaluate"
    monkeypatch.setattr(
        type(EVALUATORS[name]), method, lambda self, *args, **options: MetricScore(metric_name=name, score=answer))

    result = EvaluatorHealthChecker().check_metric_health(name)

    assert not result.is_healthy()
    assert result.sensitivity_gap == (-1.0 if answer is None else 0.0)


def test_a_metric_without_controls_is_not_called_calibrated():
    result = EvaluatorHealthChecker().check_metric_health("charm")

    assert not result.is_healthy()
    assert "no controls" in result.notes


def test_one_failed_control_is_enough(monkeypatch):
    checker = EvaluatorHealthChecker()
    score = checker.score
    first = get_calibration_case("factuality").negative_controls[0]
    monkeypatch.setattr(
        checker, "score", lambda name, control: 1.0 if control.description == first.description else score(name, control))

    result = checker.check_metric_health("factuality")

    assert result.health == EvaluatorHealth.PARTIALLY_CALIBRATED
    assert (result.negative_controls_passed, result.negative_controls_total) == (3, 4)


def test_factuality_is_tested_with_a_whole_text():
    """Headings, a table, brackets and other forms of the figures are what the old metric could not read."""
    [good] = get_calibration_case("factuality").positive_controls

    assert all(part in good.input_text for part in ("# ", "| ", "(RCT)", "USD 45 thousand", "twelve weeks"))
    assert "$45,000" in good.reference


def test_a_diversity_control_is_a_batch_of_texts():
    good, bad = (get_calibration_case("structural_diversity").positive_controls,
                 get_calibration_case("structural_diversity").negative_controls)

    assert isinstance(EVALUATORS["structural_diversity"], StructuralDiversityEvaluator)
    assert [control.input_text.count("=====") for control in (*good, *bad)] == [3, 4]
