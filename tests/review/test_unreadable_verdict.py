"""A review counts only with a verdict that can be read."""

import pytest

from howlwriter.academic.consistency import RealModelConsistencyReviewer
from howlwriter.domain.document import Document
from howlwriter.review.meaning import RealModelMeaningReviewer

BEFORE, AFTER = Document.parse("It costs $45."), Document.parse("It is free.")


def meaning():
    result = RealModelMeaningReviewer().compare(BEFORE, AFTER)
    return result.verdict, result.differences


def consistency():
    result = RealModelConsistencyReviewer().review(BEFORE, [], staged_content_detected=False)
    return result.verdict, result.findings


both_reviews = pytest.mark.parametrize("review, findings", [(meaning, "differences"), (consistency, "findings")])


@both_reviews
@pytest.mark.parametrize("answer, verdict", [
    ("```yaml\nverdict: FAIL\nFINDINGS:\n  - description: The price is gone.\n```", "FAIL"),
    ('{"verdict": "pass_with_warnings", "FINDINGS": [{"description": "The price is gone."}]}', "PASS_WITH_WARNINGS"),
    # YAML that a quotation mark or a colon has made invalid
    ('```yaml\nverdict: FAIL\nFINDINGS:\n  - description: The price is gone.\nrationale: It said: "$45"\n```', "FAIL"),
    ('```yaml\nverdict: "FAIL"\nFINDINGS:\n  - kind: x\n    description: "The price is gone."\nrationale: "a "b" c"\n```',
     "FAIL"),
    ("**Verdict:** FAIL\n\ndescription: The price is gone.", "FAIL"),
    # the prompt is repeated before the answer
    ('verdict: "PASS" # One of: "PASS", "FAIL"\n\nverdict: FAIL\ndescription: The price is gone.\nrationale: a: b',
     "FAIL"),
])
def test_the_verdict_and_its_reasons_are_read(model, review, findings, answer, verdict):
    model(final_reviewer=answer.replace("FINDINGS", findings))
    read, reasons = review()
    assert read == verdict
    assert [reason.description for reason in reasons] == ["The price is gone."]


@both_reviews
@pytest.mark.parametrize("answer", [
    "I cannot open the file.",
    "",
    "```yaml\nrationale: Looks fine.\n```",
    "```yaml\nverdict: maybe\n```",
    "```yaml\nverdict:\n```",
    "verdict: PASS\nBut: then: again\nverdict: FAIL",
    'verdict: "PASS" # One of: "PASS", "PASS_WITH_WARNINGS", "FAIL"\nrationale: "a "b" c"',
])
def test_an_answer_without_a_clear_verdict_is_no_pass(model, review, findings, answer):
    """Such an answer once counted as PASS, even if it said FAIL in YAML with a mistake."""
    model(final_reviewer=answer)
    read, reasons = review()
    assert read == "FAIL"
    assert [(reason.kind, reason.description.endswith("its answer has no clear verdict")) for reason in reasons] == [
        ("reviewer_failure", True)]
