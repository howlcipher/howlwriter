"""MLA, Chicago, IEEE and Harvard as the command line prints them.

The expected entries follow these guides, with invented works:

- MLA 9: https://owl.purdue.edu/owl/research_and_citation/mla_style/mla_formatting_and_style_guide/
- Chicago 18, author-date: https://guides.douglascollege.ca/Chicago18/Author-Date and
  https://www.apsu.edu/writingcenter/writing-resources/Chicago-Style-18th-Citing-Articles.pdf
- IEEE Reference Guide, V 3.28.2025 (IEEE Publication Operations)
- Harvard, Cite Them Right: the 2025 style sheet of Newcastle University

A citation never states what the source does not record. What is missing is left out, or written
the way the style writes it, and named in a warning.
"""

import io
import json
import time

import pytest

from howlwriter.academic import research
from howlwriter.cli.main import main

STYLES = ["mla", "chicago", "ieee", "harvard"]
MISSING = "CITATION_METADATA_MISSING"

BOOK = {
    "id": "book",
    "title": "Harbour lights: a field guide to small ports",
    "authors": ["Ada Quill"],
    "publisher": "Northway Press",
    "publication_date": "2014-01-01",
    "source_type": "book",
}
ARTICLE = {
    "id": "article",
    "title": "Tidal timing in shallow harbours",
    "authors": ["Mowl, Grete", "Ben T. Barke"],
    "publisher": "Elsevier BV",
    "container_title": "Journal of Coastal Studies",
    "volume": "12",
    "issue": "3",
    "pages": "187-212",
    "publication_date": "2016-03-01",
    "doi": "10.1000/jcs.2016.3",
    "source_type": "journal_article",
}
NEWS = {
    "id": "news",
    "title": "Long ferry delays end, study finds",
    "authors": ["Lena Gadd"],
    "publisher": "The Harbour Times",
    "publication_date": "2021-07-16",
    "url": "https://www.example.org/news/ferry",
    "access_date": "2021-08-03",
    "source_type": "news_article",
}
WEB = {
    "id": "web",
    "title": "How to read a tide table",
    "authors": ["Susan Lund"],
    "publisher": "Port Guide",
    "url": "https://www.example.org/tides",
    "access_date": "2025-07-06",
    "source_type": "website",
}
REPORT = {
    "id": "report",
    "title": "Small ports: state of the coast 2022",
    "authors": ["National Harbour Agency"],
    "publisher": "National Harbour Agency",
    "publication_date": "2022-05-09",
    "url": "https://www.example.org/coast.pdf",
    "access_date": "2023-02-01",
    "source_type": "report",
}
DATASET = {
    "id": "data",
    "title": "Tide gauge readings 2010 to 2015",
    "authors": ["Jonas Treat"],
    "publisher": "Open Coast Repository",
    "publication_date": "2016-08-03",
    "doi": "10.1000/gauge.1",
    "source_type": "dataset",
}
ANONYMOUS = {
    "id": "anonymous",
    "title": "Fog signals explained",
    "authors": [],
    "publisher": "Port Guide",
    "publication_date": "2014-09-25",
    "url": "https://www.example.org/fog",
    "access_date": "2025-07-06",
    "source_type": "website",
}
SOURCES = [BOOK, ARTICLE, NEWS, WEB, REPORT, DATASET, ANONYMOUS]

#: The reference page of each style, in its order.
PAGES = {
    "mla": [
        '"Fog Signals Explained." *Port Guide*, 25 Sept. 2014, www.example.org/fog.',
        'Gadd, Lena. "Long Ferry Delays End, Study Finds." *The Harbour Times*, 16 July 2021, '
        "www.example.org/news/ferry.",
        'Lund, Susan. "How to Read a Tide Table." *Port Guide*, www.example.org/tides. '
        "Accessed 6 July 2025.",
        'Mowl, Grete, and Ben T. Barke. "Tidal Timing in Shallow Harbours." '
        "*Journal of Coastal Studies*, vol. 12, no. 3, Mar. 2016, pp. 187-212, "
        "https://doi.org/10.1000/jcs.2016.3.",
        "Quill, Ada. *Harbour Lights: A Field Guide to Small Ports*. Northway Press, 2014.",
        "*Small Ports: State of the Coast 2022*. National Harbour Agency, 9 May 2022, "
        "www.example.org/coast.pdf.",
        "Treat, Jonas. *Tide Gauge Readings 2010 to 2015*. Open Coast Repository, 3 Aug. 2016, "
        "https://doi.org/10.1000/gauge.1.",
    ],
    "chicago": [
        '"Fog Signals Explained." 2014. Port Guide, September 25. https://www.example.org/fog.',
        'Gadd, Lena. 2021. "Long Ferry Delays End, Study Finds." *Harbour Times*, July 16. '
        "https://www.example.org/news/ferry.",
        'Lund, Susan. n.d. "How to Read a Tide Table." Port Guide. Accessed July 6, 2025. '
        "https://www.example.org/tides.",
        'Mowl, Grete, and Ben T. Barke. 2016. "Tidal Timing in Shallow Harbours." '
        "*Journal of Coastal Studies* 12 (3): 187–212. https://doi.org/10.1000/jcs.2016.3.",
        "National Harbour Agency. 2022. *Small Ports: State of the Coast 2022*. "
        "https://www.example.org/coast.pdf.",
        "Quill, Ada. 2014. *Harbour Lights: A Field Guide to Small Ports*. Northway Press.",
        "Treat, Jonas. 2016. *Tide Gauge Readings 2010 to 2015*. Open Coast Repository. "
        "https://doi.org/10.1000/gauge.1.",
    ],
    "ieee": [
        "[1] A. Quill, *Harbour Lights: A Field Guide to Small Ports*. Northway Press, 2014.",
        '[2] G. Mowl and B. T. Barke, "Tidal timing in shallow harbours," '
        "*Journal of Coastal Studies*, vol. 12, no. 3, pp. 187–212, Mar. 2016, "
        "doi: 10.1000/jcs.2016.3.",
        '[3] L. Gadd, "Long ferry delays end, study finds," *The Harbour Times*, Jul. 16, 2021. '
        "[Online]. Available: https://www.example.org/news/ferry",
        '[4] S. Lund. "How to read a tide table." Port Guide. Accessed: Jul. 6, 2025. '
        "[Online]. Available: https://www.example.org/tides",
        '[5] National Harbour Agency, "Small ports: state of the coast 2022," May 9, 2022. '
        "Accessed: Feb. 1, 2023. [Online]. Available: https://www.example.org/coast.pdf",
        '[6] J. Treat, Aug. 3, 2016, "Tide gauge readings 2010 to 2015," '
        "Open Coast Repository, doi: 10.1000/gauge.1.",
        '[7] "Fog signals explained." Port Guide. Accessed: Jul. 6, 2025. '
        "[Online]. Available: https://www.example.org/fog",
    ],
    "harvard": [
        "*Fog signals explained* (2014) Available at: https://www.example.org/fog "
        "(Accessed: 6 July 2025).",
        "Gadd, L. (2021) 'Long ferry delays end, study finds', *The Harbour Times*, 16 July. "
        "Available at: https://www.example.org/news/ferry (Accessed: 3 August 2021).",
        "Lund, S. (no date) *How to read a tide table*. Available at: "
        "https://www.example.org/tides (Accessed: 6 July 2025).",
        "Mowl, G. and Barke, B.T. (2016) 'Tidal timing in shallow harbours', "
        "*Journal of Coastal Studies*, 12(3), pp. 187–212. Available at: "
        "https://doi.org/10.1000/jcs.2016.3",
        "National Harbour Agency (2022) *Small ports: state of the coast 2022*. Available at: "
        "https://www.example.org/coast.pdf (Accessed: 1 February 2023).",
        "Quill, A. (2014) *Harbour lights: a field guide to small ports*. Northway Press.",
        "Treat, J. (2016) *Tide gauge readings 2010 to 2015*. Available at: "
        "https://doi.org/10.1000/gauge.1",
    ],
}

#: Book, article, news, web, report, dataset, anonymous.
IN_TEXT = {
    "mla": [
        "(Quill)",
        "(Mowl and Barke)",
        "(Gadd)",
        "(Lund)",
        "(*Small Ports*)",
        "(Treat)",
        '("Fog Signals Explained")',
    ],
    "chicago": [
        "(Quill 2014)",
        "(Mowl and Barke 2016)",
        "(Gadd 2021)",
        "(Lund n.d.)",
        "(National Harbour Agency 2022)",
        "(Treat 2016)",
        '("Fog Signals Explained" 2014)',
    ],
    "ieee": ["[1]", "[2]", "[3]", "[4]", "[5]", "[6]", "[7]"],
    "harvard": [
        "(Quill, 2014)",
        "(Mowl and Barke, 2016)",
        "(Gadd, 2021)",
        "(Lund, no date)",
        "(National Harbour Agency, 2022)",
        "(Treat, 2016)",
        "(*Fog signals explained*, 2014)",
    ],
}
NARRATIVE = {
    "mla": [
        "Quill",
        "Mowl and Barke",
        "Gadd",
        "Lund",
        "*Small Ports*",
        "Treat",
        '"Fog Signals Explained"',
    ],
    "chicago": [
        "Quill (2014)",
        "Mowl and Barke (2016)",
        "Gadd (2021)",
        "Lund (n.d.)",
        "National Harbour Agency (2022)",
        "Treat (2016)",
        '"Fog Signals Explained" (2014)',
    ],
    "ieee": [
        "Quill [1]",
        "Mowl and Barke [2]",
        "Gadd [3]",
        "Lund [4]",
        "National Harbour Agency [5]",
        "Treat [6]",
        "[7]",
    ],
    "harvard": [
        "Quill (2014)",
        "Mowl and Barke (2016)",
        "Gadd (2021)",
        "Lund (no date)",
        "National Harbour Agency (2022)",
        "Treat (2016)",
        "*Fog signals explained* (2014)",
    ],
}


@pytest.fixture
def cite(tmp_path, capsys):
    """Run `howlwriter cite` and return the printed entries and the warnings."""

    def run(style, sources, form="page", *flags):
        path = tmp_path / "sources.json"
        path.write_text(json.dumps(sources), encoding="utf-8")
        assert main(["cite", style, str(path), "--form", form, *flags]) == 0
        captured = capsys.readouterr()
        return [line for line in captured.out.splitlines() if line], captured.err

    return run


def _entry(cite, style, source, **changes):
    [entry], warnings = cite(style, [{**source, **changes}], "page", "--markdown")
    return entry, warnings


@pytest.mark.parametrize("style", STYLES)
def test_reference_page(cite, style):
    entries, _ = cite(style, SOURCES, "page", "--markdown")

    assert entries == PAGES[style]


@pytest.mark.parametrize("style", STYLES)
def test_plain_text_is_the_same_without_the_italics(cite, style):
    entries, _ = cite(style, SOURCES)

    assert entries == [entry.replace("*", "") for entry in PAGES[style]]


@pytest.mark.parametrize("style", STYLES)
def test_single_references_come_in_the_order_of_the_file(cite, style):
    entries, _ = cite(style, SOURCES, "reference", "--markdown")

    assert sorted(entries) == sorted(PAGES[style])
    assert "Quill" in entries[0] and "Fog" in entries[-1]


@pytest.mark.parametrize("style", STYLES)
def test_in_text_citations(cite, style):
    assert cite(style, SOURCES, "in-text", "--markdown")[0] == IN_TEXT[style]


@pytest.mark.parametrize("style", STYLES)
def test_narrative_citations(cite, style):
    assert cite(style, SOURCES, "narrative", "--markdown")[0] == NARRATIVE[style]


@pytest.mark.parametrize("flags", [(), ("--markdown",)])
@pytest.mark.parametrize("style", STYLES)
def test_the_references_command_prints_the_same_page(cite, tmp_path, capsys, style, flags):
    entries, _ = cite(style, SOURCES, "page", *flags)

    assert main(["references", style, str(tmp_path / "sources.json"), *flags]) == 0

    assert [line for line in capsys.readouterr().out.splitlines() if line] == entries


PEOPLE = [
    *("Ann Able", "Bo Baker", "Cy Cole", "Di Dorn", "Ed Eder", "Flo Fine"),
    *("Gil Grey", "Hal Hood", "Ida Ives", "Jo Judd", "Kim Kerr"),
]


@pytest.mark.parametrize(
    ("style", "count", "start"),
    [
        ("mla", 2, "Able, Ann, and Bo Baker. "),
        ("mla", 3, "Able, Ann, et al. "),
        ("chicago", 3, "Able, Ann, Bo Baker, and Cy Cole. 2014. "),
        ("chicago", 6, "Able, Ann, Bo Baker, Cy Cole, Di Dorn, Ed Eder, and Flo Fine. 2014. "),
        ("chicago", 7, "Able, Ann, Bo Baker, Cy Cole, et al. 2014. "),
        ("ieee", 3, "[1] A. Able, B. Baker, and C. Cole, "),
        ("ieee", 6, "[1] A. Able, B. Baker, C. Cole, D. Dorn, E. Eder, and F. Fine, "),
        ("ieee", 7, "[1] A. Able et al., "),
        ("harvard", 3, "Able, A., Baker, B. and Cole, C. (2014) "),
        (
            "harvard",
            10,
            "Able, A., Baker, B., Cole, C., Dorn, D., Eder, E., Fine, F., Grey, G., Hood, H., "
            "Ives, I. and Judd, J. (2014) ",
        ),
        ("harvard", 11, "Able, A. *et al.* (2014) "),
    ],
)
def test_how_many_authors_a_reference_names(cite, style, count, start):
    entry, _ = _entry(cite, style, BOOK, authors=PEOPLE[:count])

    assert entry.startswith(start + "*Harbour")


@pytest.mark.parametrize(
    ("style", "count", "in_text", "narrative"),
    [
        ("mla", 3, "(Able et al.)", "Able and others"),
        ("chicago", 3, "(Able et al. 2014)", "Able et al. (2014)"),
        ("ieee", 3, "[1]", "Able et al. [1]"),
        ("harvard", 3, "(Able, Baker and Cole, 2014)", "Able, Baker and Cole (2014)"),
        ("harvard", 4, "(Able *et al.*, 2014)", "Able *et al.* (2014)"),
    ],
)
def test_how_many_authors_the_text_names(cite, style, count, in_text, narrative):
    source = {**BOOK, "authors": PEOPLE[:count]}

    assert cite(style, [source], "in-text", "--markdown")[0] == [in_text]
    assert cite(style, [source], "narrative", "--markdown")[0] == [narrative]


@pytest.mark.parametrize(
    ("name", "ieee", "harvard", "mla"),
    [
        ("Jean-Paul Marr", "J.-P. Marr", "Marr, J.-P.", "Marr, Jean-Paul"),
        ("J. K. Rowe", "J. K. Rowe", "Rowe, J.K.", "Rowe, J. K."),
        ("van der Berg, Jan", "J. van der Berg", "van der Berg, J.", "van der Berg, Jan"),
        ("Plato", "Plato", "Plato", "Plato"),
        ("BBC News", "BBC News", "BBC News", "BBC News"),
        ("Ahrens, Johann von", "J. von Ahrens", "Ahrens, J. von", "Ahrens, Johann von"),
    ],
)
def test_names(cite, name, ieee, harvard, mla):
    assert _entry(cite, "ieee", BOOK, authors=[name])[0].startswith(f"[1] {ieee}, *")
    assert _entry(cite, "harvard", BOOK, authors=[name])[0].startswith(f"{harvard} (2014) ")
    # An initial already ends with the period that ends the name.
    assert _entry(cite, "mla", BOOK, authors=[name])[0].startswith(f"{mla.rstrip('.')}. *")


@pytest.mark.parametrize(
    ("style", "january_first", "first_of_june"),
    [
        ("mla", "*The Harbour Times*, 2020, www.", "*The Harbour Times*, June 2020, www."),
        ("chicago", "*Harbour Times*. https:", "*Harbour Times*, June. https:"),
        ("ieee", "*The Harbour Times*, 2020. [", "*The Harbour Times*, Jun. 2020. ["),
        ("harvard", "*The Harbour Times*. Available", "*The Harbour Times*, June. Available"),
    ],
)
def test_a_first_of_the_month_may_stand_for_an_unknown_day(
    cite, style, january_first, first_of_june
):
    """Research stores a date known only as 2020 as 2020-01-01, and June 2020 as 2020-06-01."""
    assert january_first in _entry(cite, style, NEWS, publication_date="2020-01-01")[0]
    assert first_of_june in _entry(cite, style, NEWS, publication_date="2020-06-01")[0]


@pytest.mark.parametrize("style", STYLES)
def test_complete_sources_raise_no_warning_about_missing_metadata(cite, style):
    complete = [BOOK, ARTICLE, NEWS, REPORT, DATASET]

    assert MISSING not in cite(style, complete)[1]


@pytest.mark.parametrize("style", STYLES)
@pytest.mark.parametrize(
    ("source", "field", "named"),
    [
        (NEWS, "authors", "author"),
        (NEWS, "publication_date", "date"),
        (ARTICLE, "container_title", "journal"),
        (NEWS, "url", "url"),
    ],
)
def test_what_is_missing_is_named(cite, style, source, field, named):
    source = {key: value for key, value in source.items() if key != field}

    _, warnings = _entry(cite, style, {"authors": [], **source})

    assert MISSING in warnings
    assert named in warnings.lower()


@pytest.mark.parametrize("style", ["ieee", "harvard"])
def test_a_style_that_wants_the_day_of_access_says_when_it_is_missing(cite, style):
    entry, warnings = _entry(cite, style, WEB, access_date=None)

    assert "ccessed" not in entry
    assert "access" in warnings.lower()


def test_an_undated_ieee_page_without_a_day_of_access_says_so_in_the_entry(cite):
    assert "(n.d.)" in _entry(cite, "ieee", WEB, access_date=None)[0]


@pytest.mark.parametrize(
    ("changes", "end"),
    [
        ({"doi": "10.1000/tides.1"}, "Mar. 5, 2020. doi: 10.1000/tides.1."),
        ({"url": None}, "Mar. 5, 2020."),
    ],
)
def test_an_ieee_page_keeps_its_date_when_no_day_of_access_is_printed(cite, changes, end):
    entry, _ = _entry(cite, "ieee", WEB, publication_date="2020-03-05", **changes)

    assert entry == f'[1] S. Lund. "How to read a tide table." Port Guide. {end}'


@pytest.mark.parametrize(
    ("source", "entry"),
    [
        (
            BOOK,
            "[1] A. Quill, *Harbour Lights: A Field Guide to Small Ports*. Northway Press. (n.d.).",
        ),
        (
            ARTICLE,
            '[1] G. Mowl and B. T. Barke, "Tidal timing in shallow harbours," *Journal of Coastal '
            "Studies*, vol. 12, no. 3, pp. 187–212. (n.d.). doi: 10.1000/jcs.2016.3.",
        ),
        (
            NEWS,
            '[1] L. Gadd, "Long ferry delays end, study finds," *The Harbour Times*. (n.d.). '
            "[Online]. Available: https://www.example.org/news/ferry",
        ),
        (
            DATASET,
            '[1] J. Treat. (n.d.). "Tide gauge readings 2010 to 2015," Open Coast Repository, '
            "doi: 10.1000/gauge.1.",
        ),
        (
            {**REPORT, "publisher": "Quay Office", "access_date": None},
            '[1] National Harbour Agency, "Small ports: state of the coast 2022," Quay Office. '
            "(n.d.). [Online]. Available: https://www.example.org/coast.pdf",
        ),
        (
            {**REPORT, "publisher": "Quay Office"},
            '[1] National Harbour Agency, "Small ports: state of the coast 2022," Quay Office. '
            "Accessed: Feb. 1, 2023. [Online]. Available: https://www.example.org/coast.pdf",
        ),
    ],
)
def test_an_undated_ieee_entry_says_so_unless_it_prints_a_day_of_access(cite, source, entry):
    """Section II: every reference has at least a year, that of the access included, or (n.d.)."""
    assert _entry(cite, "ieee", source, publication_date=None)[0] == entry


@pytest.mark.parametrize("style", STYLES)
def test_a_publishing_house_is_not_printed_as_the_journal(cite, style):
    entry, _ = _entry(cite, style, ARTICLE, container_title=None)

    assert "Elsevier" not in entry


@pytest.mark.parametrize("style", STYLES)
def test_a_publisher_that_is_named_as_a_journal_is_one(cite, style):
    """Files written by hand often give the journal as the publisher."""
    entry, warnings = _entry(
        cite, style, ARTICLE, container_title=None, publisher="Journal of Workplace Studies"
    )

    assert "*Journal of Workplace Studies*" in entry
    assert "journal" not in warnings.lower()


@pytest.mark.parametrize(
    ("style", "text"),
    [
        ("apa7", "Long ferry delays end, study finds. *Quay Daily*, A1. https://www.example.org"),
        ("mla", '"Long Ferry Delays End, Study Finds." *Quay Daily*, 16 July 2021, p. A1, www.'),
        ("chicago", '"Long Ferry Delays End, Study Finds." *Quay Daily*, July 16. https://www.'),
        ("ieee", '"Long ferry delays end, study finds," *Quay Daily*, Jul. 16, 2021. [Online]'),
        ("harvard", "'Long ferry delays end, study finds', *Quay Daily*, 16 July, p. A1. Avail"),
    ],
)
def test_a_newspaper_and_its_page(cite, style, text):
    entry, warnings = _entry(cite, style, NEWS, container_title="Quay Daily", pages="A1")

    assert text in entry
    # Chicago and IEEE have no page in a newspaper entry, and say that it was left out.
    assert ("CITATION_METADATA_UNUSED" in warnings) == (style in ("chicago", "ieee"))


@pytest.mark.parametrize("style", ["apa7", *STYLES])
def test_a_recorded_fact_that_the_entry_leaves_out_is_named(cite, style):
    entry, warnings = _entry(cite, style, BOOK, volume="77", pages="20-31")

    assert "77" not in entry and "31" not in entry
    unused = [line for line in warnings.splitlines() if "CITATION_METADATA_UNUSED" in line]
    assert len(unused) == 2
    assert "volume" in unused[0] and "pages" in unused[1]


@pytest.mark.parametrize("style", ["apa7", *STYLES])
def test_a_source_of_another_kind_with_a_journal_and_a_volume_is_an_article(cite, style):
    assert _entry(cite, style, ARTICLE, source_type="other") == _entry(cite, style, ARTICLE)


@pytest.mark.parametrize(
    ("style", "text"),
    [
        ("apa7", "*How to read a tide table*. Coast Portal. https"),
        ("mla", '"How to Read a Tide Table." *Coast Portal*, Port Guide, www.example.org/tides.'),
        ("chicago", '"How to Read a Tide Table." Coast Portal. Accessed'),
        ("ieee", '"How to read a tide table." Coast Portal. Accessed'),
    ],
)
def test_the_name_of_a_site(cite, style, text):
    """MLA also names the publisher when it is not the site itself."""
    assert text in _entry(cite, style, WEB, container_title="Coast Portal")[0]


def test_mla_never_loses_an_organisation_that_is_author_and_publisher(cite):
    both = {"authors": ["National Harbour Agency"], "publisher": "National Harbour Agency"}

    article, _ = _entry(cite, "mla", ARTICLE, **both)
    assert article.startswith('National Harbour Agency. "Tidal Timing in Shallow Harbours." *Journal')
    assert cite("mla", [{**ARTICLE, **both}], "in-text")[0] == ["(National Harbour Agency)"]
    page, _ = _entry(cite, "mla", ANONYMOUS, container_title="Coast Portal", **both)
    assert page.startswith('"Fog Signals Explained." *Coast Portal*, National Harbour Agency, 25')


@pytest.mark.parametrize(
    ("recorded", "printed"),
    [
        ("300-314", "300-14"),
        ("103-104", "103-04"),
        ("1253-1266", "1253-66"),
        ("1198-1204", "1198-204"),
        ("492-506", "492-506"),
        ("44-49", "44-49"),
        ("8-9", "8-9"),
        ("300-314, 320", "300-14, 320"),
        ("S12-S19", "S12-S19"),
        ("314-300", "314-300"),
    ],
)
def test_mla_shortens_the_second_number_of_a_page_range(cite, recorded, printed):
    assert f", pp. {printed}, https" in _entry(cite, "mla", ARTICLE, pages=recorded)[0]


@pytest.mark.parametrize("style", ["apa7", *STYLES])
@pytest.mark.parametrize("doi", ["https://doi.org/10.1000/jcs.2016.3", "doi:10.1000/jcs.2016.3"])
def test_a_doi_written_as_a_link_is_not_doubled(cite, style, doi):
    assert _entry(cite, style, ARTICLE, doi=doi)[0] == _entry(cite, style, ARTICLE)[0]


@pytest.mark.parametrize(
    ("style", "text"),
    [
        ("apa7", "*Can boats fly?* Port Guide. "),
        ("mla", '"Can Boats Fly?" *Port Guide*, '),
        ("chicago", '"Can Boats Fly?" Port Guide. '),
        ("ieee", '"Can boats fly?" Port Guide. '),
        ("harvard", "*Can boats fly?* Available at: "),
    ],
)
def test_a_question_mark_ends_the_title(cite, style, text):
    assert text in _entry(cite, style, WEB, title="Can boats fly?")[0]


@pytest.mark.parametrize("style", ["mla", "chicago", "ieee"])
def test_quotation_marks_inside_a_quoted_title_become_single(cite, style):
    entry, _ = _entry(cite, style, WEB, title='The "quiet" harbour')

    assert "'quiet'" in entry.lower()
    assert entry.count('"') == 2


@pytest.mark.parametrize(
    ("title", "printed"),
    [
        ("The 'quiet' harbour", 'The "quiet" harbour'),
        ("The ‘quiet’ harbour’s edge", 'The "quiet" harbour’s edge'),
        ("'Old ports' and new", '"Old ports" and new'),
        ("The pilots' 'long watch' at sea", "The pilots' \"long watch\" at sea"),
        ("Life on 'the pilots' boat'", 'Life on "the pilots\' boat"'),
        ("'Ropes' and 'knots' at sea", '"Ropes" and "knots" at sea'),
        ("Rock 'n' roll and the '90s in the kids' rooms", None),
        ("Rock ’n’ roll in the ’90s", None),
        ("The pilots' boat", None),
        ("'Twas a harbour and the kids' port", None),
    ],
)
def test_harvard_tells_quotation_marks_from_apostrophes(cite, title, printed):
    entry, _ = _entry(cite, "harvard", ARTICLE, title=title)

    assert f"(2016) '{printed or title}', *Journal of Coastal Studies*" in entry


@pytest.mark.parametrize(
    ("style", "text"),
    [
        ("apa7", "Ropes, knots, etc. *Journal"),
        ("mla", '"Ropes, Knots, Etc." *Journal'),
        ("chicago", '"Ropes, Knots, Etc." *Journal'),
        ("ieee", '"Ropes, knots, etc.," *Journal'),
        ("harvard", "'Ropes, knots, etc.', *Journal"),
    ],
)
def test_a_period_that_belongs_to_an_abbreviation_stays(cite, style, text):
    assert text in _entry(cite, style, ARTICLE, title="Ropes, knots, etc.")[0]
    whole = _entry(cite, style, ARTICLE)[0]
    assert _entry(cite, style, ARTICLE, title=ARTICLE["title"] + ".")[0] == whole


@pytest.mark.parametrize("style", ["apa7", *STYLES])
def test_titles_in_other_scripts_stay_as_they_are(cite, style):
    entry, warnings = _entry(cite, style, BOOK, title="История Москвы и Петербурга")

    assert "*История Москвы и Петербурга*" in entry
    assert "CITATION_TITLE_CASE" not in warnings


@pytest.mark.parametrize(
    ("style", "title"),
    [
        ("mla", "What Happens between the Tides and without Warning"),
        ("chicago", "What Happens Between the Tides and Without Warning"),
    ],
)
def test_headline_capitals(cite, style, title):
    """MLA writes every preposition small, Chicago 18 those of up to four letters."""
    entry, warnings = _entry(cite, style, BOOK, title="What happens between the tides and without warning")

    assert f"*{title}*" in entry
    assert "CITATION_TITLE_CASE" in warnings


@pytest.mark.parametrize("style", ["mla", "chicago"])
@pytest.mark.parametrize(
    ("title", "expected"),
    [
        ("A long-term view of NASA and iPhone use", "A Long-Term View of NASA and iPhone Use"),
        ("The state-of-the-art port", "The State-of-the-Art Port"),
        ("What ports are for", "What Ports Are For"),
        ("The Art of Small Ports", "The Art of Small Ports"),
        ("Rock 'n' roll: a history", "Rock 'n' Roll: A History"),
        ("The case of Roe v. Wade", "The Case of Roe v. Wade"),
        ("Finding n in small samples", "Finding n in Small Samples"),
    ],
)
def test_headline_capitals_keep_names_and_small_words(cite, style, title, expected):
    assert f"*{expected}*" in _entry(cite, style, BOOK, title=title)[0]


@pytest.mark.parametrize("style", ["ieee", "harvard"])
def test_sentence_case_for_the_title_of_an_article(cite, style):
    entry, warnings = _entry(cite, style, ARTICLE, title="Tidal Timing in Shallow NASA Harbours")

    assert "Tidal timing in shallow NASA harbours" in entry
    assert "CITATION_TITLE_CASE" in warnings


SECOND_BOOK = {**BOOK, "id": "second", "title": "Quiet water"}


def test_two_works_of_one_author_and_year_get_letters_by_title(cite):
    for style, first, second in [
        ("chicago", "(Quill 2014a)", "(Quill 2014b)"),
        ("harvard", "(Quill, 2014a)", "(Quill, 2014b)"),
    ]:
        entries, _ = cite(style, [SECOND_BOOK, BOOK])

        assert "2014a" in entries[0] and "Lights" in entries[0].title()
        assert "2014b" in entries[1] and "Quiet" in entries[1]
        assert cite(style, [SECOND_BOOK, BOOK], "in-text")[0] == [second, first]


def test_two_works_of_one_author_in_mla(cite):
    entries, _ = cite("mla", [SECOND_BOOK, BOOK], "page", "--markdown")

    assert entries[0].startswith("Quill, Ada. *Harbour Lights")
    assert entries[1].startswith("---. *Quiet Water*.")
    assert cite("mla", [SECOND_BOOK, BOOK], "in-text", "--markdown")[0] == [
        "(Quill, *Quiet Water*)",
        "(Quill, *Harbour Lights*)",
    ]


def test_the_letters_of_apa_agree_between_text_and_page(cite):
    entries, _ = cite("apa7", [SECOND_BOOK, BOOK])

    assert "(2014a)" in entries[0] and "(2014b)" in entries[1]
    assert cite("apa7", [SECOND_BOOK, BOOK], "in-text")[0] == ["(Quill, 2014b)", "(Quill, 2014a)"]
    assert cite("apa7", [SECOND_BOOK, BOOK], "narrative")[0] == ["Quill (2014b)", "Quill (2014a)"]


@pytest.mark.parametrize("style", ["apa7", "mla", "chicago", "harvard"])
def test_an_article_at_the_start_of_a_title_does_not_count_for_the_order(cite, style):
    entries, _ = cite(style, [{**ANONYMOUS, "title": "The zebra pier"}, ANONYMOUS, NEWS])

    assert [entry.split()[0].strip('"') for entry in entries] == ["Fog", "Gadd,", "The"]


@pytest.mark.parametrize("style", ["apa7", *STYLES])
def test_the_placeholder_unknown_is_not_an_author(cite, style):
    """`howlwriter sources` wrote it for links and DOIs that it found in a text."""
    entry, warnings = _entry(cite, style, WEB, authors=["Unknown"])

    assert (entry, warnings) == _entry(cite, style, WEB, authors=[])
    assert "Unknown" not in entry
    assert MISSING in warnings


def test_apa_names_the_journal_when_it_is_recorded(cite):
    assert _entry(cite, "apa7", ARTICLE)[0] == (
        "Mowl, G., & Barke, B. T. (2016). Tidal timing in shallow harbours. "
        "*Journal of Coastal Studies*, *12*(3), 187–212. https://doi.org/10.1000/jcs.2016.3"
    )
    without = {"container_title": None, "volume": None, "issue": None, "pages": None}
    assert "harbours. Elsevier BV. https" in _entry(cite, "apa7", ARTICLE, **without)[0]


@pytest.mark.parametrize("field", ["container_title", "volume", "issue", "pages"])
def test_apa_says_what_a_journal_article_lacks(cite, field):
    _, warnings = _entry(cite, "apa7", ARTICLE, **{field: None})

    assert MISSING in warnings
    assert ("journal" if field == "container_title" else field) in warnings.lower()


def test_a_missing_volume_leaves_no_gap(cite):
    bare = {"volume": None, "issue": None, "pages": None}

    assert "*Journal of Coastal Studies*, Mar. 2016, https" in _entry(cite, "mla", ARTICLE, **bare)[0]
    assert "*Journal of Coastal Studies*. https" in _entry(cite, "chicago", ARTICLE, **bare)[0]
    assert "*Journal of Coastal Studies*, Mar. 2016, doi" in _entry(cite, "ieee", ARTICLE, **bare)[0]
    assert "*Journal of Coastal Studies*. Avail" in _entry(cite, "harvard", ARTICLE, **bare)[0]


@pytest.mark.parametrize(
    ("style", "text"),
    [("mla", "p. 5,"), ("chicago", ": 5."), ("ieee", "p. 5,"), ("harvard", "p. 5.")],
)
def test_a_single_page(cite, style, text):
    entry, _ = _entry(cite, style, ARTICLE, pages="5")

    assert text in entry and "pp." not in entry


def test_research_keeps_what_an_article_citation_needs(monkeypatch):
    item = {
        "title": ["Tidal timing in shallow harbours"],
        "author": [{"family": "Mowl", "given": "Grete"}],
        "publisher": "Elsevier BV",
        "container-title": ["Journal of Coastal Studies"],
        "volume": "12",
        "issue": "3",
        "page": "187-212",
        "issued": {"date-parts": [[2016, 3]]},
        "DOI": "10.1000/jcs.2016.3",
        "type": "journal-article",
    }
    body = json.dumps({"message": {"items": [item, {"title": ["Bare"], "type": "book"}]}})
    monkeypatch.setattr(
        research.urllib.request, "urlopen", lambda *_, **__: io.BytesIO(body.encode())
    )

    full, bare = research.fetch_crossref_sources("tides")

    assert (full.container_title, full.volume, full.issue, full.pages) == (
        "Journal of Coastal Studies",
        "12",
        "3",
        "187-212",
    )
    assert (bare.container_title, bare.volume, bare.issue, bare.pages) == (None, None, None, None)


@pytest.mark.parametrize("style", ["apa7", "mla", "chicago", "harvard"])
def test_a_letter_with_a_mark_sorts_like_its_plain_letter(cite, style):
    """Some of them, such as "ø" and "ł", are letters of their own for Unicode."""
    names = [
        "Æbelø", "Ångström", "Đorđević", "Łukasiewicz", "Müller", "Nelson", "Ørsted", "Østby", "Smith", "Zed",
    ]
    book = {"title": "Tides", "publication_date": "2020-05-04", "publisher": "Northway", "source_type": "book"}
    shuffled = names[5:] + names[:5]

    entries, _ = cite(style, [{**book, "id": name, "authors": [f"{name}, Ada"]} for name in shuffled])

    assert [entry.split(",")[0] for entry in entries] == names


@pytest.mark.parametrize("style", ["apa7", *STYLES])
@pytest.mark.parametrize("part", ["'a' ", "Word of ", "“a” ", "U.S. ", "a: ", "a-"])
def test_long_titles_are_read_quickly(cite, style, part):
    start = time.perf_counter()
    cite(style, [{"id": "S001", "title": part * 8000, "source_type": "journal_article", "container_title": "Tides"}])

    assert time.perf_counter() - start < 2
