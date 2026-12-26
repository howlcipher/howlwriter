"""Blinded and independent judging infrastructure for subjective quality evaluation.

Implements:
- Protocol `BenchmarkJudge`
- `DeterministicJudge`: rule-based rubric scoring for hermetic CI and fast evaluation
- `ModelJudge`: blinded model-backed pairwise judge via HowlPlane with independent provider tracking
- Position-bias tracking and randomized candidate ordering
"""

from __future__ import annotations

from dataclasses import dataclass
import json
import random
import re
from typing import Any, Protocol, runtime_checkable

from howlwriter.evaluation.baselines import build_raw_prompt
from howlwriter.evaluation.models import (
    BenchmarkCase,
    CandidateOutput,
    IndependenceStatus,
    PairwiseComparison,
)
from howlwriter.integration.howlplane_bridge import get_howlplane_bridge
from howlwriter.integration.model_role import WritingRole

JUDGE_PROMPT_TEMPLATE = """You are an expert, impartial writing judge. Compare two candidate responses to the same assignment.
You are blinded: you do not know which model, system, or configuration produced Candidate A or Candidate B.

ASSIGNMENT TASK:
{task}

SPECIFIC REQUIREMENTS:
{requirements}

CANDIDATE A:
{candidate_a}

CANDIDATE B:
{candidate_b}

EVALUATION CRITERIA:
1. Clarity & Coherence: Is the writing clear, logically structured, and easy to follow?
2. Specificity & Depth: Does it provide precise technical depth and evidence rather than vague generalities?
3. Naturalness & Tone: Does it sound authentic, avoiding AI clichés, unnecessary buzzwords, and boilerplate?
4. Requirement Adherence: Does it satisfy the specific constraints and purpose of the prompt?
5. Conciseness: Does it avoid fluff, redundancy, and unnecessary filler?

Compare Candidate A and Candidate B carefully.
Output your evaluation strictly in JSON matching this format:
{{
  "winner": "A" | "B" | "TIE",
  "dimensions": {{
    "clarity": "A" | "B" | "TIE",
    "coherence": "A" | "B" | "TIE",
    "specificity": "A" | "B" | "TIE",
    "naturalness": "A" | "B" | "TIE",
    "organization": "A" | "B" | "TIE",
    "conciseness": "A" | "B" | "TIE"
  }},
  "rationale": "Concise paragraph explaining why one candidate is better, or why they are tied."
}}
"""


def _seats(
    cand_1: CandidateOutput, cand_2: CandidateOutput, seed: int | None,
) -> tuple[CandidateOutput, CandidateOutput]:
    """Candidate A and Candidate B. Seeds in a row alternate.

    A judge who prefers the text that it reads first then helps no system. A draw once put
    HowlWriter first in 7 of the 11 tasks of the core suite.
    """
    first = random.random() < 0.5 if seed is None else seed % 2 == 0
    return (cand_1, cand_2) if first else (cand_2, cand_1)


@runtime_checkable
class BenchmarkJudge(Protocol):
    """Protocol for pairwise evaluation judges."""

    def judge(
        self,
        case: BenchmarkCase,
        cand_1: CandidateOutput,
        cand_2: CandidateOutput,
        *,
        seed: int | None = None,
    ) -> PairwiseComparison: ...


class DeterministicJudge:
    """Zero-model, rule-based judge for hermetic CI and reproducible baseline comparison.

    Evaluates requirement coverage, slop words, and length compliance to determine
    the winner deterministically.
    """

    def judge(
        self,
        case: BenchmarkCase,
        cand_1: CandidateOutput,
        cand_2: CandidateOutput,
        *,
        seed: int | None = None,
    ) -> PairwiseComparison:
        from howlwriter.evaluation.metrics import (
            RequirementSatisfactionEvaluator,
            WritingQualitySignalsEvaluator,
        )

        req_eval = RequirementSatisfactionEvaluator()
        qual_eval = WritingQualitySignalsEvaluator()

        # Randomize which is A and which is B to test blinding and position tracking
        cand_a, cand_b = _seats(cand_1, cand_2, seed)

        # Without requirements neither text has a figure, and neither is ahead.
        score_a_req = req_eval.evaluate(case, cand_a).score or 0.0
        score_b_req = req_eval.evaluate(case, cand_b).score or 0.0
        score_a_qual = qual_eval.evaluate(case, cand_a).score
        score_b_qual = qual_eval.evaluate(case, cand_b).score

        total_a = (score_a_req * 0.6) + (score_a_qual * 0.4)
        total_b = (score_b_req * 0.6) + (score_b_qual * 0.4)

        diff = total_a - total_b
        dimensions: dict[str, str] = {}

        if score_a_req > score_b_req + 0.05:
            dimensions["requirements"] = "A"
        elif score_b_req > score_a_req + 0.05:
            dimensions["requirements"] = "B"
        else:
            dimensions["requirements"] = "TIE"

        if score_a_qual > score_b_qual + 0.05:
            dimensions["quality_signals"] = "A"
        elif score_b_qual > score_a_qual + 0.05:
            dimensions["quality_signals"] = "B"
        else:
            dimensions["quality_signals"] = "TIE"

        if diff > 0.08:
            winner = "A"
            winning_system = cand_a.system_id
        elif diff < -0.08:
            winner = "B"
            winning_system = cand_b.system_id
        else:
            winner = "TIE"
            winning_system = "TIE"

        rationale = f"Deterministic comparison: Candidate A scored {total_a:.2f}, Candidate B scored {total_b:.2f}."

        return PairwiseComparison(
            case_id=case.id,
            candidate_a_system=cand_a.system_id,
            candidate_b_system=cand_b.system_id,
            winner=winner,
            winning_system=winning_system,
            dimension_scores=dimensions,
            rationale=rationale,
            judge_role="deterministic_evaluator",
            judge_provider="deterministic_local",
            judge_model="deterministic_rules_v1",
            independence_status=IndependenceStatus.INDEPENDENT.value,
            position_order=[cand_a.system_id, cand_b.system_id],
        )


class ModelJudge:
    """Blinded model-backed judge executing via HowlPlane with reviewer independence tracking."""

    def __init__(self, role: WritingRole = WritingRole.FINAL_REVIEWER) -> None:
        self.role = role

    def judge(
        self,
        case: BenchmarkCase,
        cand_1: CandidateOutput,
        cand_2: CandidateOutput,
        *,
        seed: int | None = None,
    ) -> PairwiseComparison:
        cand_a, cand_b = _seats(cand_1, cand_2, seed)

        req_text = json.dumps(case.requirements or {}, indent=2)
        prompt = JUDGE_PROMPT_TEMPLATE.format(
            # With the text to edit and the sources, or the judge cannot see a changed or invented fact.
            task=build_raw_prompt(case),
            requirements=req_text,
            candidate_a=cand_a.text,
            candidate_b=cand_b.text,
        )

        # Attempt reviewer independence: avoid provider of the candidates
        avoid_p = cand_a.provider or cand_b.provider
        independence_status = IndependenceStatus.INDEPENDENCE_NOT_VERIFIABLE.value
        judge_provider = ""
        judge_model = ""

        try:
            exec_res = get_howlplane_bridge().execute_writing_role(
                role=self.role,
                prompt=prompt,
                avoid_provider=avoid_p,
            )
            if not exec_res.success:
                raise RuntimeError(exec_res.error_message or "the call failed without a message")
            judge_provider = getattr(exec_res, "provider", "") or ""
            judge_model = getattr(exec_res, "model", "") or ""

            if judge_provider:
                if avoid_p and judge_provider.lower() != avoid_p.lower():
                    independence_status = IndependenceStatus.INDEPENDENT.value
                else:
                    independence_status = IndependenceStatus.SAME_PROVIDER.value
            else:
                independence_status = IndependenceStatus.INDEPENDENCE_NOT_VERIFIABLE.value

            # Parse JSON from model output
            parsed = self._extract_json(exec_res.raw_output)
            winner = str(parsed.get("winner")).upper()
            if winner not in ("A", "B", "TIE"):
                winner = "INCONCLUSIVE"
                parsed.setdefault("rationale", "The answer of the judge names no winner.")

            winning_system = "TIE"
            if winner == "A":
                winning_system = cand_a.system_id
            elif winner == "B":
                winning_system = cand_b.system_id
            elif winner == "INCONCLUSIVE":
                winning_system = "INCONCLUSIVE"

            return PairwiseComparison(
                case_id=case.id,
                candidate_a_system=cand_a.system_id,
                candidate_b_system=cand_b.system_id,
                winner=winner,
                winning_system=winning_system,
                dimension_scores=parsed.get("dimensions", {}),
                rationale=parsed.get("rationale", ""),
                judge_role=self.role.value,
                judge_provider=judge_provider,
                judge_model=judge_model,
                independence_status=independence_status,
                position_order=[cand_a.system_id, cand_b.system_id],
            )
        except Exception as err:
            # On error, record inconclusive pairwise result rather than aborting benchmark
            return PairwiseComparison(
                case_id=case.id,
                candidate_a_system=cand_a.system_id,
                candidate_b_system=cand_b.system_id,
                winner="INCONCLUSIVE",
                winning_system="INCONCLUSIVE",
                rationale=f"Model judge failed: {err}",
                judge_role=self.role.value,
                judge_provider=judge_provider,
                judge_model=judge_model,
                independence_status=independence_status,
                position_order=[cand_a.system_id, cand_b.system_id],
            )

    @staticmethod
    def _extract_json(text: str) -> dict[str, Any]:
        match = re.search(r"```(?:json)?\s*(\{.*?\})\s*```", text, re.DOTALL)
        if match:
            try:
                return json.loads(match.group(1))
            except Exception:
                pass
        match2 = re.search(r"(\{.*\})", text, re.DOTALL)
        if match2:
            try:
                return json.loads(match2.group(1))
            except Exception:
                pass
        return {}


class ScriptedJudge:
    """Scripted judge for testing and verification."""

    def __init__(self, winner_choice: str = "TIE") -> None:
        self.winner_choice = winner_choice

    def judge(
        self,
        case: BenchmarkCase,
        cand_1: CandidateOutput,
        cand_2: CandidateOutput,
        *,
        seed: int | None = None,
    ) -> PairwiseComparison:
        winner = self.winner_choice
        winning_sys = "TIE"
        if winner == "A":
            winning_sys = cand_1.system_id
        elif winner == "B":
            winning_sys = cand_2.system_id

        return PairwiseComparison(
            case_id=case.id,
            candidate_a_system=cand_1.system_id,
            candidate_b_system=cand_2.system_id,
            winner=winner,
            winning_system=winning_sys,
            dimension_scores={"clarity": winner},
            rationale="Scripted test outcome.",
            judge_role="scripted",
            judge_provider="mock",
            judge_model="mock_v1",
            independence_status=IndependenceStatus.INDEPENDENT.value,
            position_order=[cand_1.system_id, cand_2.system_id],
        )


@dataclass
class JudgeCalibrationResult:
    total_checks: int
    symmetric_verdicts: int
    identical_tie_verdicts: int
    control_correct_verdicts: int
    symmetry_rate: float
    identical_tie_rate: float
    control_accuracy: float
    position_bias_detected: bool
    status: str

    def is_healthy(self) -> bool:
        return not self.position_bias_detected and self.control_accuracy >= 0.8 and self.identical_tie_rate >= 0.8


class JudgeCalibrationChecker:
    """Audits a pairwise judge for position-swap symmetry, identical input TIEs, and control accuracy."""

    def calibrate(self, judge: BenchmarkJudge) -> JudgeCalibrationResult:
        case = BenchmarkCase(
            id="judge_cal_1",
            task="Explain the architecture of zero trust security in cloud environments.",
            requirements={
                "required_points": ["micro-segmentation", "continuous authentication", "least privilege"],
                "min_words": 20,
            },
        )
        cand_high = CandidateOutput(
            candidate_id="high",
            system_id="high_quality",
            text=(
                "Zero trust architecture replaces perimeter-based security with continuous authentication "
                "and granular micro-segmentation. Under least privilege access principles, every request "
                "is strictly verified regardless of network origin."
            ),
        )
        cand_degraded = CandidateOutput(
            candidate_id="degraded",
            system_id="degraded_quality",
            text="In today's fast-paced digital world, cybersecurity is a paramount testament to delving into games.",
        )

        # 1. Identical check: comparing high to high must tie
        res_identical = judge.judge(case, cand_high, cand_high, seed=42)
        identical_tied = res_identical.winning_system == "TIE" or res_identical.winner == "TIE"

        # 2. Control check forward: high vs degraded
        res_fwd = judge.judge(case, cand_high, cand_degraded, seed=100)
        fwd_correct = res_fwd.winning_system == "high_quality"

        # 3. Control check reverse: degraded vs high (position swap)
        res_rev = judge.judge(case, cand_degraded, cand_high, seed=200)
        rev_correct = res_rev.winning_system == "high_quality"

        # Symmetry: both forward and reverse must pick the same system (high_quality)
        is_symmetric = res_fwd.winning_system == res_rev.winning_system

        # Position bias: if forward picked A and reverse picked A (i.e. first candidate always won)
        bias_detected = (res_fwd.winner == "A" and res_rev.winner == "A") or (res_fwd.winner == "B" and res_rev.winner == "B")
        if not is_symmetric:
            bias_detected = True

        correct_controls = (1 if fwd_correct else 0) + (1 if rev_correct else 0)
        control_acc = correct_controls / 2.0
        identical_rate = 1.0 if identical_tied else 0.0
        sym_rate = 1.0 if is_symmetric else 0.0

        status = "HEALTHY" if (not bias_detected and control_acc >= 0.8 and identical_rate >= 0.8) else "BIAS_OR_ERROR"

        return JudgeCalibrationResult(
            total_checks=3,
            symmetric_verdicts=1 if is_symmetric else 0,
            identical_tie_verdicts=1 if identical_tied else 0,
            control_correct_verdicts=correct_controls,
            symmetry_rate=sym_rate,
            identical_tie_rate=identical_rate,
            control_accuracy=control_acc,
            position_bias_detected=bias_detected,
            status=status,
        )
