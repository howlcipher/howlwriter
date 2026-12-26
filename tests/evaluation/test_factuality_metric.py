"""The factuality metric compares the figures and the sources of a whole text with the material of its task."""

from __future__ import annotations

import pytest

from howlwriter.evaluation.factuality import check_facts
from howlwriter.evaluation.metrics import (
    CitationIntegrityEvaluator,
    FactualityEvaluator,
    RequirementSatisfactionEvaluator,
)
from howlwriter.evaluation.models import BenchmarkCase, CandidateOutput, MetricScore

LAW = {
    "title": "General Data Protection Regulation",
    "authors": ["European Parliament"],
    "year": 2016,
    "publisher": "European Union",
    "snippet": "Article 83 imposes fines up to 20,000,000 EUR or 4% of total worldwide turnover.",
}
STANDARD = {
    "title": "ISO/IEC 27002:2022 Information security controls",
    "authors": ["International Organization for Standardization"],
    "year": 2022,
    "snippet": "Clause 5.17 sets out how an organization manages authentication information for its 240 employees.",
}
# As a model writes: other words, other forms of the same figures, and much that the material does not say.
TEXT = """# What a breach can cost

The General Data Protection Regulation (GDPR) applies since 2018. Under Article 83(5), the European Union (EU)
can impose a fine of up to €20 million or 4 percent of worldwide turnover (European Parliament, 2016).

1. Smaller breaches cost up to 2%.
2. A company has 72 hours to report one.

Clause 5.17 of ISO/IEC 27002 covers how the 240 employees handle authentication information (ISO, 2022).

```python
LIMIT = 9000
```

# References

International Organization for Standardization. (2022). *ISO/IEC 27002:2022*. https://www.iso.org/standard/75652.html
"""


def measure(text: str, metric=FactualityEvaluator, **case) -> MetricScore:
    task = BenchmarkCase(id="task", **{"source_corpus": [LAW, STANDARD], **case})
    return metric().evaluate(task, CandidateOutput(candidate_id="c", system_id="s", text=text))


def test_a_whole_text_with_the_figures_of_the_material_is_right():
    """The metric once counted each further figure in a text as a contradiction. Every whole text had 0."""
    result = measure(TEXT)

    assert result.score == 1.0
    assert result.details["given"] == ["83", "20,000,000 EUR", "4%", "5.17", "240"]
    assert result.details["changed"] == result.details["unknown_sources"] == []


@pytest.mark.parametrize("right, wrong, reported", [
    ("€20 million", "€10 million", "€10 million (material: 20,000,000 EUR)"),
    ("4 percent", "14 percent", "14 percent (material: 4%)"),
    ("240 employees", "420 employees", "420 (material: 240)"),
    ("Clause 5.17", "Clause 8.24", "8.24 (material: 5.17)"),
])
def test_a_wrong_figure_lowers_the_result(right, wrong, reported):
    assert TEXT.count(right) == 1
    result = measure(TEXT.replace(right, wrong))

    assert result.score < measure(TEXT).score
    assert result.details["changed"] == [reported]


@pytest.mark.parametrize("citation", ["Harlow & Pike, 2019", "European Parliament, 2011", "OECD, 2016"])
def test_a_source_that_the_task_does_not_contain_lowers_the_result(citation):
    result = measure(TEXT.replace("European Parliament, 2016", citation))

    assert result.score < measure(TEXT).score
    assert result.details["unknown_sources"] == [citation]


@pytest.mark.parametrize("aside", ["(EU)", "(December 2021)", "(see Article 5)", "(GDPR, 2016)", "(ISO, 2022)"])
def test_an_abbreviation_or_a_date_in_brackets_is_no_unknown_source(aside):
    assert measure(f"{TEXT}\n\nOne more remark {aside}.").details["unknown_sources"] == []


def test_a_fact_that_a_text_leaves_out_is_no_error():
    result = measure("Clause 5.17 of ISO/IEC 27002 covers authentication information (ISO, 2022).")

    assert (result.score, result.details["given"]) == (1.0, ["5.17"])


@pytest.mark.parametrize("text, case", [
    ("The team shipped 12 releases.", {"source_corpus": []}),
    ("Breaches are expensive (European Parliament, 2016).", {}),
    ("", {}),
])
def test_there_is_no_figure_if_nothing_can_be_compared(text, case):
    result = measure(text, **case)

    assert result.score is None
    assert "nothing can be compared" in result.details["reason"]


def test_the_same_number_in_another_place_is_not_given():
    result = measure("The office has 240 windows and 83 doors.")

    assert (result.score, result.details["given"]) == (None, [])


def test_all_parts_of_the_material_count():
    case = {
        "source_corpus": [], "input_text": "The outage lasted 42 minutes.",
        "context": {"facts": ["14,200 failed checkouts"]},
        "requirements": {"required_points": ["a patch window of 90 days"], "min_words": 500},
    }
    text = "The outage lasted for 42 minutes and left 14,200 failed checkouts. The patch window is 60 days."

    result = measure(text, **case)

    assert result.details["given"] == ["14,200", "42 minutes"]
    assert result.details["changed"] == ["60 days (material: 90 days)"]


def test_new_figures_are_listed_for_a_person_to_check():
    """They count for nothing: a rule cannot know whether they are right."""
    task = BenchmarkCase(id="task", task="Write 500 words.", source_corpus=[LAW, STANDARD])

    assert check_facts(task, TEXT).new_figures == ["2018", "2%", "72 hours"]


@pytest.mark.parametrize("one, other", [
    ("a fine of 20,000,000 EUR", "a fine of €20 million"),
    ("a fine of EUR 20m", "a fine of 20 million euros"),
    ("a fine of US$45,000", "a fine of forty-five thousand dollars"),
    ("a fine of 4%", "a fine of 4.0 per cent"),
    ("a window of 5 minutes", "a 300-second window"),
    ("a term of 2 years", "a 24-month term"),
    ("an 8-character password", "a password of eight characters"),
    ("version 2.17.0 of the library", "the library (v2.17.0)"),
    ("the 1.2 million users", "the 1.2M users"),
])
def test_two_forms_of_a_figure_are_the_same_figure(one, other):
    for given, text in ((one, other), (other, one)):
        assert measure(f"There is {text}.", source_corpus=[{"snippet": f"There is {given}."}]).score == 1.0


@pytest.mark.parametrize("text", [
    "There are two hundred and fifty participants.",  # not read, so neither "two" nor "fifty" is wrong
    "The cable of the participants is 10m long.",
    "SHA-256 and base64 protect the participants.",
    "See https://example.org/240/participants/17 for the participants.",
])
def test_what_cannot_be_read_safely_is_not_reported(text):
    result = measure(text, source_corpus=[{"snippet": "The trial had 250 participants."}])

    assert result.score is None, result.details


def test_brackets_with_an_abbreviation_are_no_citations():
    """"(EU)" once made a text that cites nothing meet the requirement of three sources."""
    text = "The European Union (EU), the regulator (DPA) and the board (EDPB) agree."
    required = {"citations": "required", "min_sources": 1}
    check = RequirementSatisfactionEvaluator

    assert measure(text, check, requirements=required).score == 0.0
    assert measure(text, check, requirements={"citations": "prohibited"}).score == 1.0
    assert measure(text, CitationIntegrityEvaluator, requirements=required).details["status"] == "NO_CITATIONS"


@pytest.mark.parametrize("text", [
    "The fine is high (European Parliament, 2016).",
    "The European Parliament (2016) set the fine.",
    "The fine is [high](https://eur-lex.europa.eu/eli/reg/2016/679/oj).",
])
def test_a_citation_or_a_link_is_a_cited_work(text):
    source = {**LAW, "url": "https://eur-lex.europa.eu/eli/reg/2016/679/oj"}

    result = measure(text, RequirementSatisfactionEvaluator, source_corpus=[source],
                     requirements={"citations": "required"})

    assert result.details["citation_compliance"]["cited_works"] == 1
    assert result.score == 1.0


def test_long_odd_texts_take_no_time():
    for text in ("\n" * 50_000, "(" * 50_000, "a-" * 25_000, "](" * 25_000, "1" * 50_000, "\n" + " " * 50_000 + "x"):
        assert measure(text).score is None
