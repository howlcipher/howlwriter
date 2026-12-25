"""A paper that cites its sources the way it was told to keeps every one of them.

The writer gets two labels for each source, one in parentheses and one for the running text. When
the check does not recognise its own label, the work drops out of the References page and the
citation is reported as if it had been invented.
"""

from datetime import date
import time

import pytest

from howlwriter.academic.citations import AcademicCitationManager
from howlwriter.citations.apa7 import APA7Formatter
from howlwriter.citations.revalidation import citation_delta
from howlwriter.domain.document import Document
from howlwriter.domain.source import RELEVANCE_DIRECT, Source


def _source(authors, title="Tidal timing in harbours", id="S001"):
    return Source(
        id=id,
        title=title,
        authors=[authors] if isinstance(authors, str) else authors,
        publication_date=date(2020, 5, 4),
        url="https://www.example.org/tides",
        relevance=RELEVANCE_DIRECT,
    )


OTHER = Source(
    id="S002", title="Ropes and knots", authors=["Lena Gadd"], publication_date=date(2021, 3, 2),
    url="https://www.example.org/ropes", relevance=RELEVANCE_DIRECT,
)
SOURCES = {
    "plain": _source("Ada Quill"),
    "umlaut": _source("Hans Müller"),
    "capital with a ring": _source("Jan Ångström"),
    "two with accents": _source(["José García", "Ana Núñez"]),
    "three": _source(["Zoë Šimić", "Bo Baker", "Cy Cole"]),
    "apostrophe": _source("Flann O'Brien"),
    "typographic apostrophe": _source("Flann O’Brien"),
    "hyphen": _source("Smith-Jones, Ann"),
    "suffix": _source("John Smith Jr."),
    "particle": _source("van der Berg, Jan"),
    "one name": _source("Plato"),
    "other script": _source("李明"),
    "organisation": _source("National Harbour Agency"),
    "organisation with commas": _source("Department of Health, Education, and Welfare"),
    "organisation with and": _source("National Bureau of Tides and Harbours"),
    "placeholder": _source("Unknown", "Why cloud fails"),
    "no author": _source([], "Why cloud fails"),
    "article first": _source([], "A map of old harbours"),
    "starts small": _source([], "iPhone security in harbours"),
    "starts with a number": _source([], "2019 floods in numbers"),
    "year in the title": _source([], "The 2019 flood in numbers"),
    "quotation marks": _source([], 'The "quiet" harbour'),
    "colon and semicolon": _source([], "Harbours: old; new"),
    "parentheses in the title": _source([], "Pilots' guide to (old) harbours"),
    "begins like the other author": _source([], "Gadd pens through history"),
    "long title": _source([], "Everything that a pilot should know about harbour tides"),
}


def _labels(source):
    formatter = APA7Formatter()
    return formatter.in_text_parenthetical(source).text, formatter.narrative(source).text


def _analyze(text, *sources):
    analysis = AcademicCitationManager().analyze_and_build_references(
        Document.parse(text), list(sources)
    )
    return [s.id for s in analysis.used_sources], analysis


FORMS = {
    "in parentheses": lambda inside, running: f"Harbours matter {inside}.",
    "with a page": lambda inside, running: f"Harbours matter {inside[:-1]}, p. 4).",
    "after another": lambda inside, running: f"Harbours matter (Gadd, 2021; {inside[1:]}.",
    "before another": lambda inside, running: f"Harbours matter {inside[:-1]}; Gadd, 2021).",
    "running": lambda inside, running: f"As {running} shows, harbours matter.",
    "running with a page": lambda inside, running: f"{running[:-1]}, p. 4) shows that they matter.",
    "with a table": lambda inside, running: f"Harbours matter {inside[:-1]}, Table 3).",
    "running with a table": lambda inside, running: f"{running[:-1]}, Table 3) shows that they matter.",
    "with a quoted phrase": lambda inside, running: (
        f'Harbours matter {inside[:-1]}, the so-called "tide gap" first seen in 2015).'
    ),
    "comma inside the quotation marks": lambda inside, running: (
        f"Harbours matter {inside.replace(chr(34) + ',', ',' + chr(34))}."
    ),
    "single quotation marks": lambda inside, running: f"Harbours matter {inside.replace(chr(34), chr(39))}.",
    "as cited in": lambda inside, running: f"One pilot disagrees (as cited in {inside[1:]}.",
    "over two lines": lambda inside, running: "As " + running.replace(" ", "\n") + " shows, they matter.",
    "typographic": lambda inside, running: (
        f"As {running} shows.".replace(' "', " “").replace('" ', "” ").replace("'", "’")
    ),
}


@pytest.mark.parametrize("form", FORMS)
@pytest.mark.parametrize("name", SOURCES)
def test_a_label_the_writer_was_given_is_recognised(name, form):
    source = SOURCES[name]
    text = FORMS[form](*_labels(source))

    used, analysis = _analyze(text, source, OTHER)

    assert analysis.unmatched_in_text_citations == []
    assert used == (["S001", "S002"] if "Gadd, 2021" in text else ["S001"])
    assert analysis.in_text_citation_count == len(used)
    assert "https://www.example.org/tides" in analysis.references_section_text


@pytest.mark.parametrize("name", [n for n in SOURCES if SOURCES[n].authors not in ([], ["Unknown"])])
def test_a_label_may_carry_a_possessive(name):
    source = SOURCES[name]
    who = _labels(source)[1].removesuffix(" (2020)").removesuffix(" et al.")

    for mark in ("'s", "’s"):
        used, analysis = _analyze(f"{who}{mark} (2020) survey shows that harbours matter.", source, OTHER)

        assert (used, analysis.unmatched_in_text_citations) == (["S001"], []), mark


@pytest.mark.parametrize(
    ("author", "text"),
    [
        ("The World Bank", "The survey (World Bank, 2020) found it."),
        ("The World Bank", "As the World Bank (2020) found, it rose."),
        ("Department of Health and Human Services", "It rose (Department of Health & Human Services, 2020)."),
        ("U.S. Environmental Protection Agency", "It rose (US Environmental Protection Agency, 2020)."),
        ("U.S. Environmental Protection Agency", "The Environmental Protection Agency (2020) says so."),
        ("U.S. Environmental Protection Agency", "As the Environmental Protection Agency (2020, p. 4) says, it rose."),
        ("National Harbour Agency", "The Agency (2020) says so."),
        ("National Harbour Agency", "As Harbour Agency (2020) found, it rose."),
        ("National Harbour Agency", "It rose (Harbour Agency [NHA], 2020)."),
        ("National Harbour Agency", "The World Bank and National Harbour Agency (2020) agree."),
        ("Jan van der Berg", "It rose (Berg, 2020)."),
        ("Van Gogh, Vincent", "Gogh (2020) says so."),
        ("Hans Müller", "It rose (Muller, 2020)."),
        ("St. John, Ann", "St. John's (2020) survey found it."),
        ("Gabriel García Márquez", "García Márquez (2020) says so."),
        ("García Márquez, Gabriel", "As Márquez (2020) says, it rose."),
        ("St. John, Ann", "It rose (see John, 2020)."),
        ([], 'It rose ("Tidal timing", 2020).'),
        ([], 'As "Tidal Timing in Harbours" (2020) says, it rose.'),
    ],
)
def test_a_shortened_name_counts_when_only_one_work_fits(author, text):
    source = _source(author)
    twin = _source(author, "Another title" if author else "Tidal timing of ropes", id="S003")
    twin.publication_date = date(2019, 5, 4)

    assert _analyze(text, source, OTHER)[0] == ["S001"]
    assert _analyze(text, twin, source, OTHER)[0] == ["S001"]


@pytest.mark.parametrize(
    ("text", "authors"),
    [
        ("It rose (Berg, 2020).", ["Jan van der Berg", "Eva van den Berg"]),
        ("The Agency (2020) says so.", ["National Harbour Agency", "Maritime Safety Agency"]),
        ("It rose (Muller, 2020).", ["Hans Müller", "Eva Mùller"]),
    ],
)
def test_a_shortened_name_that_fits_two_works_is_reported(text, authors):
    first, second = _source(authors[0]), _source(authors[1], "Ropes and knots", id="S003")

    used, analysis = _analyze(text, first, second)

    assert used == []
    assert len(analysis.unmatched_in_text_citations) == 1


def test_the_number_of_a_standard_is_not_its_year():
    used, analysis = _analyze("Tides turn (ISO 9001, 2020).", _source("ISO"), OTHER)

    assert used == ["S001"]
    assert analysis.unmatched_in_text_citations == []


@pytest.mark.parametrize(
    "text",
    [
        "Tides turn (Quill, 2020a, 2020b).",
        "Tides turn (Quill, 2020a; 2020b).",
        "Quill (2020a, 2020b) says so.",
        "Tides turn (Gadd, 2021; Quill, 2020a, 2020b, p. 4).",
        "Quill (2020a and 2020b) says so.",
        "Tides turn (Quill, 2020a & 2020b).",
    ],
)
def test_every_year_of_a_citation_counts(text):
    first, second = _source("Ada Quill"), _source("Ada Quill", "Ropes in harbours", id="S003")

    used, analysis = _analyze(text, first, second, OTHER)
    assert set(used) >= {"S001", "S003"}
    assert analysis.unmatched_in_text_citations == []

    used, analysis = _analyze(text.replace("2020b", "2018"), first, OTHER)
    assert [raw for raw in analysis.unmatched_in_text_citations if "2018" in raw]


@pytest.mark.parametrize(
    "text",
    [
        "One pilot disagrees (Baker, 2015, as cited in Quill, 2020).",
        "Baker (2015, as cited in Quill, 2020) disagrees.",
        "Baker's diary says so (as cited in Quill, 2020, p. 4).",
        "One pilot disagrees (quoted in Quill, 2020).",
    ],
)
def test_the_work_that_was_read_is_kept_when_it_cites_another(text):
    assert _analyze(text, _source("Ada Quill"), OTHER)[0] == ["S001"]


@pytest.mark.parametrize("name", ["umlaut", "two with accents", "apostrophe", "hyphen", "particle"])
def test_names_are_recognised_when_the_writer_varies_the_label(name):
    source = SOURCES[name]
    surname = _labels(source)[0][1:].split(",")[0].split(" & ")[0]

    for text in (
        f"Harbours matter (see {surname} et al., 2020).",
        f"{surname}'s (2020) study shows that harbours matter.",
        f"{surname} et al. (2020) show that harbours matter.",
    ):
        used, analysis = _analyze(text, source, OTHER)

        assert (used, analysis.unmatched_in_text_citations) == (["S001"], []), text


@pytest.mark.parametrize(
    "text",
    [
        "Harbours matter (Müllerin, 2020).",
        "Harbours matter (Brien, 2020).",
        "Harbours matter (Müller, 2019).",
        "Müllerin (2020) says so.",
        "Safety and Welfare (2020) says so.",
        "The Maritime Safety Welfare (2020) says so.",
        "Harbours matter (van den Berg, 2020).",
        "Harbours matter (Jones, 2020).",
        "Harbours matter (Müller, 2020, 2021).",
        'Harbours matter ("Why fish fail", 2020).',
    ],
)
def test_a_similar_label_is_still_reported(text):
    names = ["umlaut", "apostrophe", "organisation with commas", "no author", "particle", "hyphen"]
    sources = [SOURCES[name] for name in names]
    for number, source in enumerate(sources):
        source = sources[number] = Source(**{**source.__dict__, "id": f"S10{number}"})

    used, analysis = _analyze(text, *sources)

    assert used == (["S100"] if "2020, 2021" in text else [])
    assert len(analysis.unmatched_in_text_citations) == 1


def test_a_label_that_two_works_share_keeps_both():
    first, second = _source("Hans Müller"), _source("Eva Müller", "Ropes and knots", id="S003")

    used, analysis = _analyze("Harbours matter (Müller, 2020).", first, second)

    assert used == ["S001", "S003"]
    assert analysis.unmatched_in_text_citations == []


def test_the_placeholder_unknown_gets_the_label_of_a_work_without_an_author():
    placeholder, none = SOURCES["placeholder"], SOURCES["no author"]

    assert _labels(placeholder) == _labels(none) == ('("Why cloud fails", 2020)', '"Why cloud fails" (2020)')


@pytest.mark.parametrize("name", [n for n in SOURCES if n not in ("starts small", "other script")])
def test_a_finished_paper_passes_the_check_after_editing(name):
    """An unchanged text has no citation without a reference and no reference without a citation."""
    source = SOURCES[name]
    inside, running = _labels(source)
    for text in (f"Harbours matter {inside}.", f"As {running} shows, harbours matter."):
        _, analysis = _analyze(text, source)
        paper = f"{text}\n\n{analysis.references_section_text}"

        assert citation_delta(text, paper).changes == [], text


def test_undated_works_of_one_author_pass_the_check_after_editing():
    sources = [_source("Ada Quill"), _source("Ada Quill", "Ropes and knots", id="S003")]
    for source in sources:
        source.publication_date = None
    text = "Harbours matter (Quill, n.d.-a). Ropes do too (Quill, n.d.-b)."
    used, analysis = _analyze(text, *sources)

    assert used == ["S001", "S003"]
    assert citation_delta(text, f"{text}\n\n{analysis.references_section_text}").changes == []


@pytest.mark.parametrize("text", ["(Quill, 2020" + ", 2020" * 9000, '(Quill "' * 9000, "National Harbour " * 9000, "de " * 4000, "A-" * 20000, "Aa and " * 4000, '("' * 8000])
def test_long_runs_of_name_parts_are_read_quickly(text):
    start = time.perf_counter()
    _analyze(text, SOURCES["particle"], SOURCES["organisation"], _source("Ada Quill"), OTHER)

    assert time.perf_counter() - start < 1
