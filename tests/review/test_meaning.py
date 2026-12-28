import pytest

from howlwriter.domain.document import Document
from howlwriter.integration.model_role import ModelRoleNotConfiguredError
from howlwriter.review.meaning import (
    MeaningDiff,
    MeaningPreservationResult,
    MeaningPreservationReviewer,
    NotConfiguredMeaningReviewer,
    SemanticMeaningResult,
    findings_to_check,
)

reviewer = MeaningPreservationReviewer()


def test_identical_documents_pass_with_no_diffs():
    original = Document.parse("Sales grew by 12 percent. This may continue.", title="t")
    revised = Document.parse("Sales grew by 12 percent. This may continue.", title="t")
    result = reviewer.compare(original, revised)
    assert result.status == "PASS"
    assert result.diffs == []


def test_changed_number_is_flagged():
    original = Document.parse("Sales grew by 12 percent this year.", title="t")
    revised = Document.parse("Sales grew by 40 percent this year.", title="t")
    result = reviewer.compare(original, revised)
    assert result.status == "FLAGGED"
    kinds = {d.kind for d in result.diffs}
    assert "number_removed" in kinds
    assert "number_added" in kinds


def test_removed_hedge_word_is_flagged():
    original = Document.parse("This may be the best approach available today.", title="t")
    revised = Document.parse("This is the best approach available today.", title="t")
    result = reviewer.compare(original, revised)
    assert result.status == "FLAGGED"
    hedge_diffs = [d for d in result.diffs if d.kind == "hedge_removed"]
    assert len(hedge_diffs) == 1
    assert "may" in hedge_diffs[0].description


def test_dropped_attribution_is_flagged():
    original = Document.parse("According to the report, sales grew this quarter.", title="t")
    revised = Document.parse("Sales grew this quarter.", title="t")
    result = reviewer.compare(original, revised)
    assert any(d.kind == "attribution_removed" for d in result.diffs)


def test_filler_removal_is_a_benign_style_change():
    original = Document.parse(
        "Furthermore, the service failed repeatedly.", title="t"
    )
    revised = Document.parse("The service failed repeatedly.", title="t")
    result = reviewer.compare(original, revised)
    assert result.status == "PASS"
    assert any(d.kind == "filler_or_transition_removed" for d in result.style_diffs)


def test_conclusion_removal_is_a_benign_style_change():
    original = Document.parse(
        "In conclusion, these controls reduce the attack surface.", title="t"
    )
    revised = Document.parse("These controls reduce the attack surface.", title="t")
    result = reviewer.compare(original, revised)
    assert result.status == "PASS"
    assert any(d.kind == "filler_or_transition_removed" for d in result.style_diffs)


def test_sentence_split_is_a_benign_style_change():
    original = Document.parse(
        "The service failed repeatedly and the queue filled completely.",
        title="t",
    )
    revised = Document.parse(
        "The service failed repeatedly. The queue filled completely.",
        title="t",
    )
    result = reviewer.compare(original, revised)
    assert result.status == "PASS"
    assert any(d.kind == "sentence_split" for d in result.style_diffs)


def test_qualifier_change_is_flagged():
    original = Document.parse("This may reduce latency.", title="t")
    revised = Document.parse("This reduces latency.", title="t")
    result = reviewer.compare(original, revised)
    assert result.status == "FLAGGED"
    assert any(d.kind == "hedge_removed" for d in result.diffs)


def test_causal_escalation_is_flagged():
    original = Document.parse("X is associated with Y.", title="t")
    revised = Document.parse("X causes Y.", title="t")
    result = reviewer.compare(original, revised)
    assert result.status == "FLAGGED"
    assert any(d.kind == "causal_escalation" for d in result.diffs)


def test_number_change_is_flagged():
    original = Document.parse("The error rate was 12%.", title="t")
    revised = Document.parse("The error rate was 21%.", title="t")
    result = reviewer.compare(original, revised)
    assert result.status == "FLAGGED"
    assert any(d.kind == "number_removed" for d in result.diffs)


def test_not_configured_meaning_reviewer_raises():
    original = Document.parse("Text.", title="t")
    revised = Document.parse("Text.", title="t")
    with pytest.raises(ModelRoleNotConfiguredError):
        NotConfiguredMeaningReviewer().compare(original, revised)


def test_dropped_negation_is_flagged_as_meaning_change():
    """A rewrite that deletes a negation inverts the claim and must not pass."""
    original = Document.parse(
        "The vulnerability allows unauthorized read access to session tokens. "
        "It does not permit arbitrary code execution, nor does it allow write "
        "access to database records."
    )
    revised = Document.parse(
        "The vulnerability allows unauthorized read access to session tokens. "
        "It permits arbitrary code execution, and it allows write access to "
        "database records."
    )

    result = MeaningPreservationReviewer().compare(original, revised)

    assert result.status == "FLAGGED"
    kinds = {d.kind for d in result.diffs}
    assert "negation_removed" in kinds


def test_added_negation_is_flagged_as_meaning_change():
    original = Document.parse("The service retries failed requests.")
    revised = Document.parse("The service does not retry failed requests.")

    result = MeaningPreservationReviewer().compare(original, revised)

    assert result.status == "FLAGGED"
    assert "negation_added" in {d.kind for d in result.diffs}


def test_negated_hedge_is_treated_as_a_hedge():
    """"unlikely" is a distinct token from "likely" and was previously missed."""
    original = Document.parse("The race condition permits token disclosure.")
    revised = Document.parse(
        "The race condition is unlikely to permit token disclosure."
    )

    result = MeaningPreservationReviewer().compare(original, revised)

    assert result.status == "FLAGGED"
    assert "hedge_added" in {d.kind for d in result.diffs}


def test_contracted_and_uncontracted_negation_are_equivalent():
    """Rewriting "does not" as "doesn't" is style, not a polarity change."""
    original = Document.parse("The parser does not accept trailing commas.")
    revised = Document.parse("The parser doesn't accept trailing commas.")

    result = MeaningPreservationReviewer().compare(original, revised)

    assert [d for d in result.diffs if d.kind.startswith("negation_")] == []


def test_identical_text_reports_no_polarity_change():
    text = Document.parse(
        "It does not permit arbitrary code execution, nor does it allow writes."
    )

    result = MeaningPreservationReviewer().compare(text, text)

    assert result.status == "PASS"


def test_moving_a_negation_between_sentences_is_not_cancelled_out():
    """Total negation counts cancel; what each negation governs does not."""
    original = Document.parse(
        "The firewall does not log SSH. The firewall logs HTTP traffic."
    )
    revised = Document.parse(
        "The firewall logs SSH. The firewall does not log HTTP traffic."
    )

    result = MeaningPreservationReviewer().compare(original, revised)

    assert result.status == "FLAGGED"
    kinds = {d.kind for d in result.diffs}
    assert "negation_removed" in kinds
    assert "negation_added" in kinds


def test_not_blocking_is_permitting():
    original = Document.parse("The firewall does not block SSH. The firewall permits HTTP traffic.")
    revised = Document.parse("The firewall permits SSH. The firewall does not block HTTP traffic.")

    assert MeaningPreservationReviewer().compare(original, revised).diffs == []


def test_curly_apostrophe_negation_is_still_tracked():
    original = Document.parse("The service doesn’t allow anonymous execution.")
    revised = Document.parse("The service allows anonymous execution.")

    result = MeaningPreservationReviewer().compare(original, revised)

    assert result.status == "FLAGGED"
    assert "negation_removed" in {d.kind for d in result.diffs}


def test_apostrophe_style_change_alone_is_not_a_meaning_change():
    original = Document.parse("The service doesn't allow execution.")
    revised = Document.parse("The service doesn’t allow execution.")

    result = MeaningPreservationReviewer().compare(original, revised)

    assert [d for d in result.diffs if d.kind.startswith("negation_")] == []


def test_a_reworded_negation_is_not_reported():
    """"not considered a valid source" and "not treated as a valid source"
    negate the same proposition."""
    original = Document.parse("Model memory is never considered a valid source.")
    revised = Document.parse("Model memory is never treated as a valid source.")

    result = MeaningPreservationReviewer().compare(original, revised)

    assert (result.status, result.diffs) == ("PASS", [])


CODE = "def f():\n    a = 1\n\n    return a"


@pytest.mark.parametrize("before, after, kinds", [
    (f"```py\n{CODE}\n```", f"~~~\n{CODE}  \n~~~", []),  # the same code
    (f"Text.\n\n```py\n{CODE}\n```", f"Other text.\n\n```py\n{CODE}\n```", []),
    (f"```\n{CODE}\n```", "```\n" + CODE.replace("\n\n    ", "\n\n") + "\n```", ["code_changed"]),
    (f"```\n{CODE}\n```", "Text.", ["code_changed"]),
    ("Text.", f"Text.\n\n```\n{CODE}\n```", ["code_added"]),
    ("```\na\n```\n\n```\na\n```", "```\na\n```", ["code_changed"]),
])
def test_code_must_stay_the_same(before, after, kinds):
    result = MeaningPreservationReviewer().compare(Document.parse(before), Document.parse(after))
    code = [diff for diff in result.diffs if diff.kind.startswith("code")]
    assert [diff.kind for diff in code] == kinds
    assert all('"def f():"' in diff.description or '"a"' in diff.description for diff in code)


@pytest.mark.parametrize("before, after, reasons", [
    ("It costs $45,000.", "It costs $45000.", []),
    ("It costs $1,234,567.50.", "It costs $1,234,568.50.", [
        '"$1,234,567.50" appeared 1x in the original vs 0x in the revision. In: "It costs $1,234,567.50."',
        '"$1,234,568.50" appears 1x in the revision vs 0x in the original. In: "It costs $1,234,568.50."']),
    ("In 2019,100 people came.", "In 2019, 100 people came.", []),
    ("Ports 80,443 and 8080,9090.", "Ports 80, 443, 8080 and 9090.", []),
])
def test_a_number_with_separators_is_one_number(before, after, reasons):
    result = MeaningPreservationReviewer().compare(Document.parse(before), Document.parse(after))
    assert [diff.description for diff in result.diffs if diff.kind.startswith("number_")] == reasons


def test_the_author_finds_the_place():
    """The sentence of the original for what is gone, the one of the revision for what is new."""
    before = "The pump is new. " + "Staff must " + "really " * 20 + "check it."  # shortened in the report
    result = MeaningPreservationReviewer().compare(
        Document.parse(before + " It was built in 1920."), Document.parse("The pump is new. It may leak."))
    assert [diff.description for diff in result.diffs] == [
        'This sentence was left out: "Staff must ' + "really " * 15 + 'r..."',
        '"1920" appeared 1x in the original vs 0x in the revision. In: "It was built in 1920."',
    ]


@pytest.mark.parametrize("before, after, kinds", [
    ("Validated 25 of 28 repositories.", "Validated 25 of 28 deployment paths.", ["number_unit_changed"]),
    ("The line took 3,200 callers.", "The line took 3,200 calls.", ["number_unit_changed"]),
    ("Our team built the pipeline.", "I built the pipeline.", ["scope_qualifier_removed"]),
    ("Collaborated on the design of 3 sites.", "Designed 3 sites.", ["scope_qualifier_removed"]),
    # The same figure for the same thing.
    ("He scored in a 39 point game.", "He scored in a 39-point game.", []),
    ("The boy was born on 13 january 1960.", "The boy was born on 13 January 1960.", []),
    ("Purchases over 500 dollars need a receipt.", "A receipt is needed for purchases over $500.", []),
    ("Our team needs a week.", "We need a week.", []),
])
def test_what_a_number_counts_and_who_did_it(before, after, kinds):
    result = MeaningPreservationReviewer().compare(Document.parse(before), Document.parse(after))
    assert [diff.kind for diff in result.diffs] == kinds


def test_what_the_author_should_look_at():
    checked = MeaningPreservationResult(diffs=[MeaningDiff("number_removed", '"45" is gone.')])
    reviewed = SemanticMeaningResult(differences=[
        MeaningDiff("FACT_CHANGE", "The price is gone.", "blocker"),
        MeaningDiff("FACT_CHANGE", '"45" is gone.', "warning"),
        MeaningDiff("MEANING_DRIFT", "Shorter.", "info"),
        MeaningDiff("BENIGN_STYLE_CHANGE", "Other rhythm.", "warning"),
        MeaningDiff("UNCERTAIN", ""),
    ])
    assert findings_to_check(checked, reviewed) == ['"45" is gone.', "The price is gone."]
    assert findings_to_check(MeaningPreservationResult(), None) == []
