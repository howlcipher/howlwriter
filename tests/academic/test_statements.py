"""A sentence without a number or a citation can be as false as any other. It is compared, or named as not compared."""

from __future__ import annotations

from datetime import date
import json
from types import SimpleNamespace

import pytest

from howlwriter.academic import grounding, statements
from howlwriter.academic.verifier import AcademicVerifier, VerificationSummary
from howlwriter.domain.claim import VerificationStatus
from howlwriter.domain.document import Document
from howlwriter.domain.source import Source

PUMPS = """The harbour pumps move water from the inner basin to the sea.
Each pump station has a control cabinet, a float switch and a diesel generator.
Operators must inspect the float switch every 14 days.
A station may run on its diesel generator during a power failure.
The alarm sounds when the water in the basin rises above the red mark.
An alarm stops when an operator presses the reset button in the control cabinet.
The night crew records the water level in the station log.
Two pumps run at low tide and four pumps run during a storm.
The rust on the housing is removed before the winter.
Spare contacts are stored in the workshop beside the lock gate.
Visitors wear a helmet and a life jacket on the quay.
The harbour office answers questions about the pumps.
The pumps were painted when the basin was dry.
"""
#: Longer, with more of the ordinary words, and about something else.
OFFICE = """The harbour office keeps the records of the basin, the quay, the water and the station.
The office records which operators are on duty during the night and during the winter.
A visitor asks the office before walking on the quay.
The office has a cabinet with the keys of every station and every workshop.
The operators send the log of the station to the office when the month ends.
The office answers questions about the water in the basin and about the lock gate.
A new operator gets a helmet, a jacket and a key from the office.
The office closes during a storm.
Every record has the name of the operator and the water level of that night.
The crew of the office paints the doors before the winter.
The gate of the quay opens when the office is open.
The office removes old records from the cabinet.
"""


def _sources() -> list[Source]:
    return [Source(id=one, title=title, authors=[author], publication_date=date(2021, 1, 1), retrieved_text=text,
                   evidence_depth="FULL_TEXT")
            for one, title, author, text in (("S001", "Office handbook", "Smit, B.", OFFICE),
                                             ("S002", "Pump manual", "Vries, A.", PUMPS))]


def _verify(body: str):
    return AcademicVerifier().build_provenance_and_verify(Document.parse(f"# Paper\n\n{body}\n"), _sources())


def _ask(*rows, success=True, prompts=None):
    def ask(prompt):
        if prompts is not None:
            prompts.append(prompt)
        return SimpleNamespace(success=success, raw_output=json.dumps(list(rows)), provider="other",
                               error_message=None if success else "timed out")
    return ask


FALSE = "The alarm sounds when the water in the basin falls below the red mark."
CITED = "Operators must inspect the float switch every 14 days (Vries, 2021)."


def test_every_other_sentence_is_listed_as_not_compared():
    _, summary = _verify(f"{CITED} {FALSE} Is that enough? Yes.\n\n## Crew\n\nThe night crew writes the level down.")
    assert [one.text for one in summary.not_compared] == [FALSE, "The night crew writes the level down."]
    assert summary.total_claims == 1
    assert summary.statements[0].before == CITED and summary.statements[1].before == ""


def test_items_of_a_list_and_rows_of_a_table_are_sentences_of_their_own():
    _, summary = _verify("- The alarm sounds at night\n- The pumps move the water\n\n"
                         "| Part | Task |\n| --- | --- |\n| Float switch | It starts the pumps |\n\n"
                         "```\nrun the pumps now please\n```")
    assert [one.text for one in summary.statements] == [
        "The alarm sounds at night", "The pumps move the water", "Part: Float switch; Task: It starts the pumps;"]


def test_a_contradicted_sentence_keeps_its_quotation():
    _, summary = _verify(FALSE)
    prompts = []
    quote = "The alarm sounds when the water in the basin rises above the red mark."
    assert not statements.review_statements(summary.statements, _sources(), _ask(
        {"id": "T001", "answer": "contradicted", "quote": quote, "reason": "It rises."}, prompts=prompts))
    (one,) = summary.statements_with("contradicted")
    assert (one.source_id, one.quote, one.reason) == ("S002", quote, "It rises")
    assert quote in prompts[0] and summary.not_compared == []


@pytest.mark.parametrize("answer", ["supported", "contradicted"])
def test_an_answer_without_a_quotation_of_the_source_does_not_count(answer):
    _, summary = _verify(FALSE)
    statements.review_statements(summary.statements, _sources(), _ask(
        {"id": "T001", "answer": answer, "quote": "The manual says nothing of this kind."}))
    (one,) = summary.statements
    assert one.result == "partly" and "no quotation" in one.reason and one.source_id == ""


@pytest.mark.parametrize("ask", [_ask(success=False), _ask(), _ask({"id": "T001", "answer": "yes"})])
def test_without_a_usable_answer_a_sentence_stays_not_compared(ask):
    _, summary = _verify(FALSE)
    assert statements.review_statements(summary.statements, _sources(), ask)
    assert [one.text for one in summary.not_compared] == [FALSE]


def test_a_sentence_that_the_answer_left_out_is_asked_about_once_more():
    _, summary = _verify(f"{FALSE} The night crew writes the level down.")
    prompts = []
    statements.review_statements(summary.statements, _sources(), _ask(
        {"id": "T001", "answer": "not_stated"}, prompts=prompts))
    assert len(prompts) == 2 and '"T001"' not in prompts[1].split("for each sentence:")[1].split("\n", 2)[2]
    assert [one.id for one in summary.not_compared] == ["T002"]


def test_a_source_that_is_not_about_the_paper_is_not_read():
    _, summary = _verify(FALSE)
    sources = _sources()
    sources[1].relevance = "IRRELEVANT"
    prompts = []
    statements.review_statements(summary.statements, sources, _ask(prompts=prompts))
    assert "red mark" not in prompts[0].split('"passages"')[1]


def test_without_a_source_to_read_nobody_is_asked():
    _, summary = _verify(FALSE)
    prompts = []
    assert statements.review_statements(summary.statements, [], _ask(prompts=prompts)) == ""
    assert prompts == [] and len(summary.not_compared) == 1


def test_the_source_that_is_about_a_sentence_comes_before_the_one_with_more_of_its_words():
    claim = "The office of the harbour says that 2 pumps run at low tide and the station log has the water of the night"
    graph, _ = _verify(f"{claim}.")
    (only,) = graph.claims.values()
    assert graph.evidence_for_claim(only.id)[0].source_id == "S002"


def test_a_claim_without_a_citation_can_rest_on_another_source_than_the_closest():
    graph, _ = _verify("The night crew records 1 level of the water.")
    (only,) = graph.claims.values()
    evidence = graph.evidence_for_claim(only.id)[0]
    evidence.source_id, only.verification_status = "S001", VerificationStatus.SUPPORTED
    only.supporting_sources[:] = ["S001"]
    grounding.review_claims(graph, _sources(), _ask(
        {"id": only.id, "answer": "supported", "quote": "The night crew records the water level in the station log."}))
    assert only.supporting_sources == [evidence.source_id] == ["S002"] and "Pump manual" in evidence.notes


def test_a_claim_with_a_citation_is_read_beside_its_source_only():
    graph, _ = _verify("The night crew records 1 level of the water (Smit, 2021).")
    (only,) = graph.claims.values()
    graph.evidence_for_claim(only.id)[0].source_id = "S001"
    only.verification_status = VerificationStatus.SUPPORTED
    prompts = []
    grounding.review_claims(graph, _sources(), _ask(
        {"id": only.id, "answer": "supported", "quote": "The night crew records the water level in the station log."},
        prompts=prompts))
    assert "station log" not in prompts[0] and only.verification_status is VerificationStatus.PARTIALLY_SUPPORTED


def test_the_statements_survive_saving():
    _, summary = _verify(FALSE)
    assert VerificationSummary.from_dict(json.loads(summary.to_json())) == summary
