"""A long source contains nearly every word of its field. A claim needs one place in it that says the same."""

from __future__ import annotations

from datetime import date
import json
from types import SimpleNamespace

import pytest

from howlwriter.academic import grounding
from howlwriter.academic.verifier import AcademicVerifier, VerificationSummary
from howlwriter.domain.claim import VerificationStatus
from howlwriter.domain.document import Document
from howlwriter.domain.source import Source

MANUAL = """# Harbour pump manual

The harbour pumps move water from the inner basin to the sea.
Each pump station has a control cabinet, a float switch and a diesel generator.
Operators must inspect the float switch every 14 days.
The inspection covers the cable, the housing and the contact.
A station may run on its diesel generator during a power failure.
The generator tank holds 300 litres of fuel.
The alarm sounds when the water in the basin rises above the red mark.
An alarm stops when an operator presses the reset button in the control cabinet.
The night crew records the water level in the station log.
Two pumps run at low tide and four pumps run during a storm.
The rust on the housing is removed before the winter.
Spare contacts are stored in the workshop beside the lock gate.
The lock gate opens only after the harbour master gives permission.
Visitors wear a helmet and a life jacket on the quay.
"""


def _source(text: str = MANUAL) -> Source:
    return Source(id="S001", title="Harbour pump manual", authors=["Vries, A."],
                  publication_date=date(2021, 1, 1), retrieved_text=text, evidence_depth="FULL_TEXT")


def _verify(*claims: str, text: str = MANUAL):
    body = "\n\n".join(f"{claim} (Vries, 2021)." for claim in claims)
    paper = Document.parse(f"# Paper\n\n{body}\n")
    return AcademicVerifier().build_provenance_and_verify(paper, [_source(text)])


def _status(claim: str, text: str = MANUAL) -> VerificationStatus:
    graph, _ = _verify(claim, text=text)
    return next(iter(graph.claims.values())).verification_status


@pytest.mark.parametrize("claim", [
    "Operators must inspect the float switch every 14 days",
    "The float switch is inspected by the operators every 14 days",
    "The generator tank of a station holds 300 litres of fuel",
    "During a power failure a station may run on its diesel generator",
    "The harbour master must give permission before the lock gate opens",
])
def test_what_one_passage_says_is_supported(claim):
    assert _status(claim) is VerificationStatus.SUPPORTED


@pytest.mark.parametrize("claim", [
    # The subject is there, and what is said about it is not.
    "The pump station encrypts telemetry before publishing quarterly statistics",
    # The figure stands elsewhere in the manual.
    "Operators must inspect the float switch every 300 days",
    "The generator tank of a station holds 14 litres of fuel",
    # Permission and requirement are exchanged.
    "A station must run on its diesel generator during a power failure",
    "Operators may inspect the float switch and its cable at their discretion",
])
def test_what_no_passage_says_is_not_supported(claim):
    assert _status(claim) is not VerificationStatus.SUPPORTED


def test_the_reason_names_what_is_missing():
    graph, _ = _verify("Operators must inspect the float switch every 300 days")
    (claim,) = graph.claims.values()
    assert "do not contain the figure 300" in graph.evidence_for_claim(claim.id)[0].notes


def test_an_abstract_is_too_short_to_look_for_a_passage():
    assert grounding.find_gap("Checks found faults sooner in most harbours",
                              "Regular inspection reduced the number of failures.") is None


# --- The review by a model ---

REVERSED = "The alarm sounds when the water in the basin falls to the red mark"
TRUE = "The generator tank of a station holds 300 litres of fuel"


def _reviewer(*rows, success=True, prompts=None):
    def ask(prompt):
        if prompts is not None:
            prompts.append(prompt)
        return SimpleNamespace(success=success, raw_output="Here it is:\n" + json.dumps(list(rows)),
                               provider="other", error_message=None if success else "timed out")
    return ask


def _reviewed(claim: str, **row):
    graph, summary = _verify(claim)
    (only,) = graph.claims.values()
    review = grounding.review_claims(graph, [_source()], _reviewer({"id": only.id, **row}))
    summary.count_claims(graph)
    return only, graph.evidence_for_claim(only.id)[0], review, summary


def test_a_model_withdraws_support_that_the_rules_gave():
    assert _status(REVERSED) is VerificationStatus.SUPPORTED, "the rules cannot see this"
    claim, evidence, review, summary = _reviewed(
        REVERSED, answer="contradicted", quote="The alarm sounds when the water in the basin rises above the red mark",
        reason="rises, not falls")
    assert claim.verification_status is VerificationStatus.CONTRADICTED
    assert not evidence.supports and "rises, not falls" in evidence.notes
    assert claim.supporting_sources == []
    assert (review.reviewed, review.withdrawn, review.provider) == (1, 1, "other")
    assert (summary.supported_claims, summary.contradicted_claims, summary.status) == (0, 1, "NEEDS_REVIEW")


def test_a_confirmed_claim_keeps_its_support_and_gets_the_quotation():
    quote = "The generator tank holds 300 litres of fuel."
    claim, evidence, review, _ = _reviewed(TRUE, answer="supported", quote=quote)
    assert claim.verification_status is VerificationStatus.SUPPORTED
    assert evidence.snippet == quote and review.withdrawn == 0


@pytest.mark.parametrize("quote", ["", "holds 300", "The generator tank of every station holds 300 litres"])
def test_support_without_a_real_quotation_does_not_count(quote):
    claim, *_ = _reviewed(TRUE, answer="supported", quote=quote)
    assert claim.verification_status is VerificationStatus.PARTIALLY_SUPPORTED


def test_a_model_decides_what_the_rules_did_not_find_in_one_place(monkeypatch):
    monkeypatch.setattr(grounding, "_TOGETHER", 1.1)
    assert _status(TRUE) is VerificationStatus.PARTIALLY_SUPPORTED
    claim, evidence, review, summary = _reviewed(
        TRUE, answer="supported", quote="The generator tank holds 300 litres of fuel.")
    assert claim.verification_status is VerificationStatus.SUPPORTED and claim.supporting_sources == ["S001"]
    assert evidence.supports and (review.confirmed, review.withdrawn) == (1, 0)
    assert summary.supported_claims == 1
    claim, *_ = _reviewed(TRUE, answer="supported", quote="All tanks are full of fuel today.")
    assert claim.verification_status is VerificationStatus.PARTIALLY_SUPPORTED


@pytest.mark.parametrize("written, claimed", [
    ("since 1970-01-01T00:00:00Z", "since 1970"), ("one thousand times", "1,000 times"), ("7 200 of", "200 of")])
def test_a_figure_counts_in_each_form(written, claimed):
    text = MANUAL.replace("The rust", f"The counter on the crane was read {written} the shifts. The rust")
    assert _status(f"The counter on the crane was read {claimed} the shifts", text) is VerificationStatus.SUPPORTED


def test_the_number_of_a_name_is_no_figure():
    text = MANUAL.replace("The rust", "Pump controllers follow HPC 2.0 and its annex. The rust")
    assert _status("Under HPC 2.0 the operators must inspect the float switch every 14 days", text) \
        is VerificationStatus.SUPPORTED
    assert _status("Under HPC 3.1 the operators must inspect the float switch every 14 days", text) \
        is VerificationStatus.UNSUPPORTED


def test_a_claim_without_a_citation_rests_on_the_source_that_says_it():
    other = Source(id="S002", title="Float switches", authors=["Kim, B."], publication_date=date(2020, 1, 1),
                   evidence_depth="FULL_TEXT", retrieved_text=MANUAL.replace("14 days", "30 days").replace(
                       "The inspection covers", "The regular inspection of a float switch by operators covers"))
    graph, _ = AcademicVerifier().build_provenance_and_verify(
        Document.parse("# P\n\nThe operators must do an inspection of the float switch every 14 days.\n"),
        [other, _source()])
    (claim,) = graph.claims.values()
    assert claim.supporting_sources == ["S001"]


def test_the_text_right_below_a_heading_is_a_claim():
    graph, _ = AcademicVerifier().build_provenance_and_verify(
        Document.parse("# P\n\n## Results\nThe tank of a generator holds 975 litres of fuel.\n"), [_source()])
    (claim,) = graph.claims.values()
    assert claim.verification_status is VerificationStatus.UNSUPPORTED


def test_a_heading_is_no_claim():
    graph, _ = AcademicVerifier().build_provenance_and_verify(
        Document.parse("# P\n\n## The 14 days\n\nOperators must inspect the float switch every 14 days.\n"),
        [_source()])
    assert [claim.text for claim in graph.claims.values()] == [
        "Operators must inspect the float switch every 14 days."]


def test_a_model_cannot_find_a_figure_that_the_source_does_not_have():
    graph, _ = _verify("Operators must inspect the float switch every 975 days")
    (claim,) = graph.claims.values()
    prompts = []
    review = grounding.review_claims(graph, [_source()], _reviewer(
        {"id": claim.id, "answer": "supported", "quote": "Operators must inspect the float switch every 14 days."},
        prompts=prompts))
    assert prompts == [] and review.reviewed == 0
    assert claim.verification_status is VerificationStatus.UNSUPPORTED


@pytest.mark.parametrize("ask", [
    _reviewer(success=False), _reviewer(), _reviewer({"id": "claim-001", "answer": "yes"})])
def test_without_a_readable_answer_the_claims_count_as_not_reviewed(ask):
    graph, _ = _verify(TRUE)
    review = grounding.review_claims(graph, [_source()], ask)
    assert (review.reviewed, review.unanswered) == (0, 1) and review.error
    (claim,) = graph.claims.values()
    assert claim.verification_status is VerificationStatus.UNVERIFIABLE and claim.supporting_sources == []
    (evidence,) = graph.evidence_for_claim(claim.id)
    assert not evidence.supports and "no reviewer compared it" in evidence.notes


def test_a_claim_that_the_answer_left_out_is_asked_about_again():
    graph, _ = _verify(TRUE, "Operators must inspect the float switch every 14 days")
    first, second = graph.claims
    quotes = {first: "The generator tank holds 300 litres of fuel.",
              second: "Operators must inspect the float switch every 14 days."}
    asked = []

    def ask(prompt):
        asked.append([one for one in quotes if f'"id": "{one}"' in prompt])
        row = {"id": asked[-1][0], "answer": "supported", "quote": quotes[asked[-1][0]]}
        return _reviewer(row)(prompt)

    review = grounding.review_claims(graph, [_source()], ask)
    assert asked == [[first, second], [second]]
    assert (review.reviewed, review.unanswered) == (2, 0)


def test_the_prompt_holds_the_right_passage_and_stays_within_its_room(monkeypatch):
    claims = [TRUE, "Operators must inspect the float switch every 14 days", REVERSED]
    graph, _ = _verify(*claims)
    prompts = []
    grounding.review_claims(graph, [_source()], _reviewer(prompts=prompts))
    assert len(prompts) == 1 and "The generator tank holds 300 litres of fuel." in prompts[0]
    assert "Vries" not in prompts[0]
    prompts.clear()
    graph, _ = _verify(*claims)
    monkeypatch.setattr(grounding, "ROOM", 10)
    grounding.review_claims(graph, [_source()], _reviewer(prompts=prompts))
    assert len(prompts) == 3


def test_the_summary_survives_saving():
    _, _, review, summary = _reviewed(TRUE, answer="not_stated", quote="", reason="absent")
    summary.model_review = review
    assert VerificationSummary.from_dict(summary.to_dict()).model_review == review
