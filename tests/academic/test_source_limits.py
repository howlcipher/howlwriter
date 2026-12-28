"""How many sources an assignment asks for, in its settings and in its sentences."""

from datetime import date
import io
import urllib.parse
import urllib.request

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


OLD = Source("S6", "An old study", [], authority=SourceAuthority.SCHOLARLY, doi="10.5555/6",
             publication_date=date(2009, 5, 1))
NEW = Source("S7", "A new study", [], authority=SourceAuthority.SCHOLARLY, doi="10.5555/7",
             publication_date=date(2019, 5, 1))


@pytest.mark.parametrize("sentence, cited, lines", [
    ("Use sources published after 2015", [NEW, OLD, HANDOUT], ["An old study: it is from 2009."]),
    ("Use sources published after 2015", [NEW, STUDY],
     ["A study: HowlWriter does not know from when it is."]),
    ("Use sources published after 2015", [NEW], None),
    ("Use at least two sources published between 2015 and 2020", [NEW, OLD],
     ["An old study: it is from 2009."]),
    ("Use at least one source published between 2015 and 2020", [NEW, OLD], None),
])
def test_sources_from_other_years_are_named(sentence, cited, lines):
    said = broken_source_rule(sentence, cited, citations=4)

    assert said[1:-1] == (lines or []) and bool(said) == bool(lines)


def _queries(monkeypatch, topic, *requirements, given=(), answer=b"{}", **settings):
    """What the databases are asked, as (host, words, results, filter)."""
    asked = []

    def urlopen(request, timeout):
        url = urllib.parse.urlparse(request.full_url)
        fields = {name: value for name, (value,) in urllib.parse.parse_qs(url.query).items()}
        asked.append((url.hostname.split(".")[1], fields.get("query") or fields["search_query"],
                      int(fields.get("rows") or fields["max_results"]), fields.get("filter", "")))
        return io.BytesIO(answer)

    monkeypatch.setattr(urllib.request, "urlopen", urlopen)
    AcademicResearcher(list(given)).execute_research(
        AssignmentSpec(title="Sea", topic=topic, requirements=list(requirements), **settings))
    return asked


def test_an_assignment_without_rules_is_searched_as_before(monkeypatch):
    assert _queries(monkeypatch, "Tidal power", outline=["Introduction", "Costs"]) == [
        ("crossref", "Tidal power", 3, ""), ("arxiv", "all:Tidal power", 3, ""),
        ("crossref", "Tidal power Costs", 3, ""), ("arxiv", "all:Tidal power Costs", 3, "")]


def test_the_databases_are_asked_for_the_subject_and_not_for_the_rules(monkeypatch):
    assert _queries(monkeypatch, "Write a 5-page paper on tidal power. Use APA 7, double-spaced.") == [
        ("crossref", "tidal power", 3, ""), ("arxiv", "all:tidal power", 3, "")]
    assert _queries(monkeypatch, "Use APA 7. Double-spaced.")[0][1] == "Sea"


ARTICLES = "type:journal-article,type:proceedings-article"


@pytest.mark.parametrize("sentence, expected", [
    # arXiv has preprints only
    ("Use only peer-reviewed sources", [("crossref", "Tides", 8, ARTICLES)]),
    ("Use at least 3 peer-reviewed sources published between 2015 and 2020",
     [("crossref", "Tides", 6, ARTICLES + ",from-pub-date:2015,until-pub-date:2020")]),
    ("Use sources published after 2015",
     [("crossref", "Tides", 4, "from-pub-date:2016"),
      ("arxiv", "(all:Tides) AND submittedDate:[201601010000 TO 299912312359]", 4, "")]),
    ("Use sources published before 2015",
     [("crossref", "Tides", 4, "until-pub-date:2014"),
      ("arxiv", "(all:Tides) AND submittedDate:[190001010000 TO 201412312359]", 4, "")]),
    # as many as are needed, but within bounds
    ("Cite at least six sources", [("crossref", "Tides", 3, ""), ("arxiv", "all:Tides", 3, "")]),
    ("Cite at least ten sources", [("crossref", "Tides", 10, ""), ("arxiv", "all:Tides", 10, "")]),
    ("Cite at least 90 sources", [("crossref", "Tides", 20, ""), ("arxiv", "all:Tides", 20, "")]),
])
def test_the_databases_are_asked_for_what_a_sentence_wants(monkeypatch, sentence, expected):
    assert _queries(monkeypatch, "Tides", sentence) == expected


@pytest.mark.parametrize("sentence, is_searched", [
    ("Use at least one source", False), ("Use at least one source published after 2015", True),
    ("Use at least one source published before 2015", False)])
def test_given_sources_from_other_years_do_not_end_the_search(monkeypatch, sentence, is_searched):
    assert bool(_queries(monkeypatch, "Tides", sentence, given=[OLD])) == is_searched


def test_given_sources_that_do_not_count_leave_room_for_others(monkeypatch):
    given = [Source(f"S{number}", f"Old {number}", [], doi=f"10.5555/{number}",
                    publication_date=date(2009, 1, 1)) for number in range(12)]

    assert _queries(monkeypatch, "Tides", "Use sources published after 2015", given=given)


def test_every_source_has_to_be_of_the_kind_and_not_only_one():
    assert broken_source_rule("Every source must be peer-reviewed", [STUDY, PREPRINT], 3)[1] == (
        "A preprint: HowlWriter takes it for a preprint.")


def test_a_wish_is_searched_for_but_holds_nothing_back(monkeypatch):
    wish = "Preferably use peer-reviewed sources"

    assert broken_source_rule(wish, [PREPRINT], 3) == []
    assert _queries(monkeypatch, "Tides", wish) == [("crossref", "Tides", 8, ARTICLES)]
