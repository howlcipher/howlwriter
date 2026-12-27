"""How many sources an assignment asks for, in its settings and in its sentences."""

import pytest

from howlwriter.academic import research
from howlwriter.academic.research import AcademicResearcher
from howlwriter.academic.source_limits import broken_source_rule, resolve_source_limits
from howlwriter.academic.spec import AssignmentSpec, SourceRequirements
from howlwriter.domain.source import Source, SourceAuthority


def _limits(*sentences, **settings):
    return resolve_source_limits(AssignmentSpec(
        title="T", requirements=list(sentences), source_requirements=SourceRequirements(**settings)))


@pytest.mark.parametrize("settings, sentences, expected", [
    ({}, [], (4, None)),
    ({"minimum_sources": 0}, [], (0, None)),
    ({"maximum_sources": 3}, [], (3, 3)),
    ({}, ["Cite at least five sources"], (5, None)),
    ({}, ["Use at least two sources"], (2, None)),
    ({}, ["Use no more than three sources"], (3, 3)),
    ({}, ["Use three to five sources"], (3, 5)),
    ({}, ["Use at least five sources, two of which must be scholarly"], (5, None)),
    ({}, ["Use only scholarly sources", "Include at least 9 citations"], (4, None)),
    ({"minimum_sources": 6, "maximum_sources": 9}, ["Use at least two sources", "Use 3 to 7 sources"],
     (6, 7)),
])
def test_the_strictest_number_counts_and_the_default_only_without_one(settings, sentences, expected):
    limits = _limits(*sentences, **settings)

    assert (limits.minimum, limits.maximum, limits.contradiction) == (*expected, "")


@pytest.mark.parametrize("settings, sentence", [
    ({"maximum_sources": 3}, "Cite at least five sources"),
    ({"minimum_sources": 5}, "Use at most three sources"),
])
def test_numbers_that_exclude_each_other_are_named(settings, sentence):
    said = _limits(sentence, **settings).contradiction

    assert "at least 5 sources and allows at most 3" in said and f'"{sentence}"' in said


STUDY = Source("S1", "A study", [], authority=SourceAuthority.SCHOLARLY, doi="10.5555/1")
PREPRINT = Source("S2", "A preprint", [], authority=SourceAuthority.SCHOLARLY, url="https://arxiv.org/abs/1")
STANDARD = Source("S3", "A standard", [], authority=SourceAuthority.STANDARD)
NEWS = Source("S4", "A report", [], authority=SourceAuthority.NEWS)
HANDOUT = Source("S5", "A handout", [], origin="assignment_materials")


@pytest.mark.parametrize("sentence, cited, counted, others", [
    ("Cite at least three sources", [STUDY, NEWS], "cited: 2", []),
    ("Use no more than one source", [STUDY, NEWS], "cited: 2", []),
    ("Include at least 5 citations", [STUDY], "citations in the text: 4", []),
    ("Use at least two peer-reviewed sources", [STUDY, PREPRINT, STANDARD, HANDOUT],
     "cited and peer-reviewed: 1", ["A preprint: HowlWriter takes it for a preprint.",
                                    "A standard: HowlWriter takes it for a standard."]),
    ("Use at least three scholarly sources", [STUDY, PREPRINT, NEWS], "cited and scholarly: 2",
     ["A report: HowlWriter takes it for a news article."]),
    ("Use at least 4 credible sources", [STUDY, PREPRINT, STANDARD, NEWS],
     "cited and scholarly or authoritative: 3", ["A report: HowlWriter takes it for a news article."]),
])
def test_a_sentence_that_the_sources_break_is_named_with_the_count(sentence, cited, counted, others):
    first, *rest = broken_source_rule(sentence, cited, citations=4)

    assert first == f'The assignment says: "{sentence}" ({counted})'
    assert rest[:len(others)] == others and len(rest) == len(others) + bool(others)


def test_sources_that_all_have_to_be_of_a_kind_are_named_if_they_are_not():
    rule = "Use only peer-reviewed sources"
    first, named, how_to_settle = broken_source_rule(rule, [STUDY, PREPRINT, HANDOUT], 3)

    assert (first, named) == (f'The assignment says: "{rule}"',
                              "A preprint: HowlWriter takes it for a preprint.")
    assert how_to_settle.endswith("to SCHOLARLY. Of a preprint, name the published version.")


@pytest.mark.parametrize("sentence", [
    "Cite at least two sources", "Use at most two sources", "Use at least one peer-reviewed source",
    "Use at least two scholarly sources", "Use scholarly sources", "Include at least 4 citations",
    "At least 1500 words", "Compare at least nine sources of error",
])
def test_a_sentence_that_the_sources_keep_gives_nothing(sentence):
    assert broken_source_rule(sentence, [STUDY, PREPRINT], citations=4) == []


@pytest.mark.parametrize("sentence, is_searched", [
    ("Explain the tides", False), ("Cite at least five sources", True), ("Use at least two sources", False)])
def test_as_many_sources_are_looked_for_as_a_sentence_asks_for(monkeypatch, sentence, is_searched):
    searches = []
    for name in ("fetch_crossref_sources", "fetch_arxiv_sources"):
        monkeypatch.setattr(research, name, lambda query, **_: searches.append(query) or [])
    given = [Source(f"S{number}", f"Study {number}", [], doi=f"10.5555/{number}") for number in range(4)]

    AcademicResearcher(given).execute_research(AssignmentSpec(topic="Tides", requirements=[sentence]))

    assert bool(searches) == is_searched
