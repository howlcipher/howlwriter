"""Whether the metrics of the benchmark can tell good texts from bad ones.

Every metric has controls: texts that must get a high figure and texts that must get a low one. The metric
itself scores them, in the same way as in a benchmark run. A metric without controls is never called
calibrated. Factuality once was, although it gave 0 to every whole text: only a part of it was tested.
"""

from __future__ import annotations

import statistics

from howlwriter.evaluation.metrics import StructuralDiversityEvaluator, get_evaluator
from howlwriter.evaluation.models import (
    BenchmarkCase,
    CandidateOutput,
    EvaluatorHealth,
    MetricCalibrationCase,
    MetricScore,
    MetricSensitivityResult,
    NegativeControl,
    PositiveControl,
)

_STUDY = (
    "The trial enrolled 240 participants over 12 weeks. The device cost $45,000, and dropout fell by 18%. "
    "The authors published the protocol in 2024."
)
# Written as a model writes: other words, other forms of the same figures, abbreviations in brackets.
_REPORT = """# What the trial found

The randomized controlled trial (RCT) followed 240 people for twelve weeks (Moreau, 2024). According to the
World Health Organization (WHO), trials of this size are rare.

| Item | Result |
| :--- | :--- |
| Cost of the device | USD 45 thousand |
| Dropout | down by 18 percent |

The protocol appeared in 2024, before the first of the 240 participants enrolled.
"""
_SCATTERED = [
    "Very brief note here. Simple and fast. Done.",
    "In evaluating the distributed consensus mechanism, one must account for the rigorous formulation of safety "
    "invariants under asynchronous network partitions where message loss and replication delays predominate.\n\n"
    "Furthermore, benchmarks across fifty distributed nodes demonstrate acceptable latencies.",
    "I debugged the system. It took three hours! Everything is working now.",
    "Technical specification.\n\n## Section 1\n\nRule A applies.\n\n## Section 2\n\nRule B applies.",
]
_BETWEEN_TEXTS = "\n\n=====\n\n"


def _case(metric_name: str, reference: str) -> BenchmarkCase:
    """The task of a control. What its reference is depends on the metric."""
    study = {"title": "A trial of the device", "authors": ["Moreau, A."], "year": 2024, "snippet": reference}
    guidance = {
        "title": "Security Guidance", "authors": ["NIST"], "year": 2020,
        "url": "https://eur-lex.europa.eu/eli/reg/2016/679/oj", "doi": "10.1145/3372297.3417884",
    }
    return BenchmarkCase(id="control", **{
        "factuality": {"source_corpus": [study]},
        "voice_fidelity": {"context": {"voice_reference": reference}},
        "meaning_preservation": {"input_text": reference},
        "citation_integrity": {"source_corpus": [guidance]},
        "source_quality": {"source_corpus": [{"title": "Security Guidance", "url": reference}]},
        "requirement_satisfaction": {"requirements": {
            "min_words": 10, "max_words": 40, "required_points": [reference], "forbidden_words": ["delve"]}},
    }.get(metric_name, {}))


_GOOD, _BAD = PositiveControl, NegativeControl
_VOICE = (
    "We shipped the first build six months ago. It was ugly and crashed. Fifty of you stuck around. "
    "Today we crossed 10,000 active users. Thank you for keeping us honest."
)
_LATENCY = "The study observed a 15% reduction in latency across 50 nodes without increasing memory consumption."
_CONTROLS = {
    "factuality": [
        _GOOD("Every figure of the material, in other forms", _REPORT, _STUDY, 1.0),
        _BAD("One wrong count", _REPORT.replace("240", "420"), _STUDY, 0.8),
        _BAD("One wrong amount", _REPORT.replace("USD 45", "USD 65"), _STUDY, 0.8),
        _BAD("One work that the task does not contain",
             _REPORT.replace("(Moreau, 2024)", "(Harlow, 2019)"), _STUDY, 0.9),
        _BAD("Every figure wrong",
             "The trial enrolled 420 participants over 30 weeks. The device cost $99,000, and dropout fell by 81%.",
             "The trial enrolled 240 participants over 12 weeks. The device cost $45,000, and dropout fell by 18%.",
             0.0),
    ],
    "voice_fidelity": [
        _GOOD("The same rhythm and the first person",
              "We deployed the patch last night. It was late and messy. Our team verified the queue. "
              "We hit zero errors by dawn. I appreciate the patience.", _VOICE, 0.7),
        _BAD("Passive, long and impersonal",
             "It was subsequently determined by external observers that the operational architecture exhibited "
             "non-trivial latency degradation during peak throughput cycles, thereby necessitating a comprehensive "
             "architectural restructuring of the transactional persistence mechanisms.", _VOICE, 0.55),
    ],
    "meaning_preservation": [
        _GOOD("Other words, the same figures",
              "Across 50 nodes, the study noted a 15% decrease in latency while memory usage remained stable.",
              _LATENCY, 0.7),
        _BAD("Another figure and the opposite direction",
             "Across 50 nodes, the study saw a 50% increase in latency and tripled memory consumption.", _LATENCY, 0.4),
    ],
    "citation_integrity": [
        _GOOD("The given work, address and DOI",
              "According to standard security guidance (NIST, 2020), password rotation is counterproductive. "
              "See https://eur-lex.europa.eu/eli/reg/2016/679/oj and DOI 10.1145/3372297.3417884.", "", 0.7),
        _BAD("An invented work, address and DOI",
             "Recent research (Smith & Jones, 2099) claims breakthroughs. "
             "Consult https://completely-fake-domain-xyz123.org and DOI 10.9999/fake-paper-doi.", "", 0.4),
    ],
    "source_quality": [
        _GOOD("A standard", "The Security Guidance says so.", "https://csrc.nist.gov/pubs/fips/203/final", 0.85),
        _BAD("A blog", "The Security Guidance says so.", "https://medium.com/some-user/post", 0.4),
    ],
    "requirement_satisfaction": [
        _GOOD("Long enough, on the point, without the forbidden word",
              "The team rotates the signing keys every quarter, and an auditor confirms each rotation.",
              "rotates signing keys every quarter", 1.0),
        _BAD("Too short, off the point, with the forbidden word", "We delve into it.",
             "rotates signing keys every quarter", 0.0),
    ],
    "structural_diversity": [
        _GOOD("Four texts of different build", _BETWEEN_TEXTS.join(_SCATTERED), "", 0.4),
        _BAD("The same text five times", _BETWEEN_TEXTS.join(_SCATTERED[1:2] * 5), "", 0.2),
    ],
    "writing_quality_signals": [
        _GOOD("Plain sentences",
              "Distributed systems need formal invariants for leader election. Raft guarantees safety under "
              "network partitions.", "", 0.95),
        _BAD("Stock phrases",
             "Let us delve into the rich tapestry of this testament to innovation. It is important to note that we "
             "leverage a robust, seamless, cutting-edge paradigm. Moreover, it is a game-changer.", "", 0.6),
    ],
}


def get_calibration_case(metric_name: str) -> MetricCalibrationCase:
    controls = _CONTROLS.get(metric_name, [])
    return MetricCalibrationCase(
        metric_name=metric_name,
        positive_controls=[c for c in controls if isinstance(c, PositiveControl)],
        negative_controls=[c for c in controls if isinstance(c, NegativeControl)],
    )


class EvaluatorHealthChecker:
    """Lets each metric score its own controls."""

    @staticmethod
    def score(metric_name: str, control: PositiveControl | NegativeControl) -> float | None:
        def output(text: str) -> CandidateOutput:
            return CandidateOutput(candidate_id="control", system_id="control", text=text)

        metric = get_evaluator(metric_name)
        result: MetricScore = (
            metric.evaluate_batch([output(text) for text in control.input_text.split(_BETWEEN_TEXTS)])
            if isinstance(metric, StructuralDiversityEvaluator)
            else metric.evaluate(_case(metric_name, control.reference), output(control.input_text)))
        return result.score

    def check_metric_health(self, metric_name: str) -> MetricSensitivityResult:
        name = metric_name.strip().lower()
        case = get_calibration_case(name)
        if not (case.positive_controls and case.negative_controls):
            return MetricSensitivityResult(
                metric_name=metric_name,
                notes=f"There are no controls for '{metric_name}', so nothing is known about it.")

        good = [self.score(name, control) for control in case.positive_controls]
        bad = [self.score(name, control) for control in case.negative_controls]
        good_passed = sum(s is not None and s >= c.expected_min_score for s, c in zip(good, case.positive_controls))
        bad_passed = sum(s is not None and s <= c.expected_max_score for s, c in zip(bad, case.negative_controls))
        gap = statistics.mean(s or 0.0 for s in good) - statistics.mean(1.0 if s is None else s for s in bad)
        if good_passed == len(good) and bad_passed == len(bad):
            health = EvaluatorHealth.CALIBRATED
        else:
            health = EvaluatorHealth.PARTIALLY_CALIBRATED if gap >= 0.2 else EvaluatorHealth.UNRELIABLE
        return MetricSensitivityResult(
            metric_name=name,
            health=health,
            positive_controls_passed=good_passed,
            positive_controls_total=len(good),
            negative_controls_passed=bad_passed,
            negative_controls_total=len(bad),
            sensitivity_gap=round(gap, 4),
            notes=f"Good texts: {good}. Bad texts: {bad}.",
        )

    def check_all(self) -> dict[str, MetricSensitivityResult]:
        return {name: self.check_metric_health(name) for name in _CONTROLS}
