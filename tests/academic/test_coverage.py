"""Tests for minimum-sufficient-coverage checking of explicit requirements."""

import pytest

from howlwriter.academic.coverage import check_requirements_coverage
from howlwriter.domain.document import Document


def test_requirement_detected_when_content_present():
    doc_text = """# Attack Chain Analysis

## Chain One: Leaked Cloud Credentials

The actor discovered long-lived AWS access keys committed to a public
repository. Tools such as Pacu and the AWS CLI were used for discovery.
Defensive telemetry includes CloudTrail logging and GuardDuty anomaly
detection for unusual API calls tied to the compromised credentials.
"""
    doc = Document.parse(doc_text)
    requirements = ["Include tools and defensive telemetry"]
    result = check_requirements_coverage(doc, requirements)

    assert result.status == "PASS"
    assert result.required_count == 1
    assert result.present_count == 1
    assert result.requirement_results[0].status == "PASS"


def test_the_text_does_not_have_to_say_how_many():
    """"At least" made the sentence a rule for the length, and nothing looked for its topic."""
    doc = Document.parse("Tapes tear, disks wear out and rooms flood: common causes of data loss.")
    covered, missing = check_requirements_coverage(doc, [
        "Discuss at least three common causes", "Discuss at least three cheap repairs"]).requirement_results

    assert (covered.status, missing.status) == ("PASS", "FAIL")


TIDES = (
    "Every harbour follows the moon. The tides rise in a bay, and its shape decides how high. A harbour policy "
    "names the gate that closes before a flood. It cost two million, tax included.")
PHISHING = (
    "Most breaches begin with a mail that looks real. This is phishing. Training helps, and still does not stop "
    "every click, so a second factor protects each account. The VPN has one, too. An analysis of 40 cases "
    "shows what that is worth.")


@pytest.mark.parametrize("requirement, covers", [
    # the verb and the manner are no words that a paper has
    ("Describe tides", TIDES), ("Describe phishing", PHISHING), ("Discuss the moon in your own words", TIDES),
    ("Include a section on phishing", PHISHING), ("The paper must explain harbours", TIDES),
    ("Explain phishing without using jargon", PHISHING), ("1. Describe the tides (10 points)", TIDES),
    # in the singular and in the plural
    ("Describe harbour policies", TIDES), ("Explain a breach", PHISHING), ("Compare two analyses", PHISHING),
    ("Discuss the bays and their shapes", TIDES),
    # short words
    ("Explain what a VPN does", PHISHING), ("Explain the tax", TIDES),
])
def test_only_what_the_paper_has_to_have_is_looked_for(requirement, covers):
    """"Describe phishing" was missing in every paper without the word "describe"."""
    other = TIDES if covers is PHISHING else PHISHING
    found = [check_requirements_coverage(Document.parse(text), [requirement]).status for text in (covers, other)]

    assert found == ["PASS", "FAIL"]


@pytest.mark.parametrize("requirement", [
    "Explain why VPNs are not what they were", "Explain how AI does what it does",
    "Discuss what ransomware is, and why this still does not stop",
])
def test_words_that_every_paper_has_do_not_cover_a_requirement(requirement):
    result = check_requirements_coverage(Document.parse(TIDES + " What is this? It does what it still does."), [
        requirement])

    assert result.status == "FAIL"


@pytest.mark.parametrize("requirement, status", [
    ("Compare tides, harbours, glaciers and storms", "FAIL"),  # half of the words
    ("Compare tides, harbours, floods, glaciers and storms", "PASS"),  # three of five
    ("Explain what that does", "FAIL"),  # no word about a subject
])
def test_how_many_of_the_words_a_paper_needs(requirement, status):
    assert check_requirements_coverage(Document.parse(TIDES), [requirement]).status == status


def test_requirement_flagged_when_absent():
    doc_text = """# Attack Chain Analysis

## Chain One: Leaked Cloud Credentials

The actor discovered long-lived AWS access keys committed to a public
repository and used them to authenticate to the AWS console.
"""
    doc = Document.parse(doc_text)
    requirements = ["Describe defensive telemetry and detection opportunities for each stage"]
    result = check_requirements_coverage(doc, requirements)

    assert result.status == "FAIL"
    assert result.required_count == 1
    assert result.present_count == 0
    assert result.requirement_results[0].status == "FAIL"


def test_empty_requirements_pass_trivially():
    doc = Document.parse("# Title\n\nSome body text.")
    result = check_requirements_coverage(doc, [])
    assert result.status == "PASS"
    assert result.required_count == 0
    assert result.present_count == 0


def test_requirement_result_defaults_to_content_overlap_kind():
    doc_text = """# Attack Chain Analysis

## Chain One: Leaked Cloud Credentials

Tools such as Pacu and the AWS CLI were used for discovery. Defensive
telemetry includes CloudTrail logging and GuardDuty anomaly detection.
"""
    doc = Document.parse(doc_text)
    result = check_requirements_coverage(doc, ["Include tools and defensive telemetry"])

    assert result.requirement_results[0].kind == "content_overlap"
