"""Every work of a list gets a citation in the text that points to it alone.

- Authors who share a surname get initials, or the given name when the initials are the same:
  https://owl.purdue.edu/owl/research_and_citation/mla_style/mla_formatting_and_style_guide/mla_in_text_citations_the_basics.html
- "et al." is spelled out until two lists of authors differ ("Scheele, Baker, et al. 2018"):
  https://www.massey.ac.nz/study/study-and-assignment-support-and-guides/academic-writing/referencing/chicago-manual-of-style-referencing-style/chicago-manual-of-style-in-text-citations/
- Letters after the year follow the title: the 2025 Cite Them Right sheet of Newcastle University
- Letters do not count "The": https://auckland.libguides.com/apa7th/author-variations
- MLA adds the first fact that differs, in square brackets, when two titles are the same:
  https://style.mla.org/works-with-the-same-title/
- MLA orders entries with one first author and "et al." by title:
  https://style.mla.org/same-author-different-coauthors/
"""

import itertools
import re

import pytest

from howlwriter.citations.styles import CitationStyle, get_formatter
from howlwriter.domain.source import source_from_dict

AUTHOR_YEAR = ["chicago", "harvard"]


def works(*entries):
    """Books by (authors, title) or (authors, title, year)."""
    return [
        source_from_dict({
            "id": f"S{number:03d}",
            "authors": [authors] if isinstance(authors, str) else authors,
            "title": title,
            "publication_date": f"{(year or [2014])[0]}-01-01",
            "publisher": "Northway Press",
            "source_type": "book",
        })
        for number, (authors, title, *year) in enumerate(entries, 1)
    ]


def in_text(style, sources):
    formatter = get_formatter(CitationStyle(style))
    return [result.text for result in formatter.in_text_citations(sources)]


def page(style, sources):
    return get_formatter(CitationStyle(style)).reference_page(sources).text.splitlines()


ABLE_1 = ["Ann Able", "Bo Baker", "Cy Cole", "Di Dorn"]
ABLE_2 = ["Ann Able", "Cy Cole", "Bo Baker", "Di Dorn"]
ABLE_3 = ["Ann Able", "Bo Baker", "Ed Eder", "Di Dorn"]


@pytest.mark.parametrize(
    ("style", "sources", "expected"),
    [
        # Different people, one surname: the initial, also when the years differ.
        ("mla", [("Hans Mott", "Alpha"), ("Ada Mott", "Beta", 2016)], ["(H. Mott)", "(A. Mott)"]),
        (
            "chicago",
            [("Hans Mott", "Alpha"), ("Ada Mott", "Beta", 2016)],
            ["(H. Mott 2014)", "(A. Mott 2016)"],
        ),
        (
            "harvard",
            [("Mott, Hans", "Alpha"), (["Ada Mott", "Bo Baker"], "Beta")],
            ["(H. Mott, 2014)", "(A. Mott and Baker, 2014)"],
        ),
        # The same initial: the given name.
        (
            "chicago",
            [("Hans Mott", "Alpha"), ("Hilda Mott", "Beta")],
            ["(Hans Mott 2014)", "(Hilda Mott 2014)"],
        ),
        # "G. Mowl" may well be Grete Mowl, so nothing is claimed about two people.
        (
            "chicago",
            [("G. Mowl", "Alpha"), ("Grete Mowl", "Beta", 2016)],
            ["(Mowl 2014)", "(Mowl 2016)"],
        ),
        ("mla", [("G. Mowl", "Alpha"), ("Grete Mowl", "Beta")], ["(Mowl, Alpha)", "(Mowl, Beta)"]),
        # Lists of authors that "et al." would make equal.
        (
            "chicago",
            [(ABLE_1, "Alpha"), (ABLE_2, "Beta")],
            ["(Able, Baker, et al. 2014)", "(Able, Cole, et al. 2014)"],
        ),
        (
            "harvard",
            [(ABLE_1, "Alpha"), (ABLE_3, "Beta")],
            ["(Able, Baker, Cole et al., 2014)", "(Able, Baker, Eder et al., 2014)"],
        ),
        (
            "chicago",
            [(ABLE_1[:3], "Alpha"), ([*ABLE_1[:2], "Di Dorn"], "Beta")],
            ["(Able, Baker, and Cole 2014)", "(Able, Baker, and Dorn 2014)"],
        ),
        ("mla", [(ABLE_1, "Alpha"), (ABLE_2, "Beta")], ["(Able et al., Alpha)", "(Able et al., Beta)"]),
        # The year already tells them apart.
        (
            "chicago",
            [(ABLE_1, "Alpha"), (ABLE_2, "Beta", 2016)],
            ["(Able et al. 2014)", "(Able et al. 2016)"],
        ),
        # Titles that are the same up to the colon.
        (
            "mla",
            [([], "Fog Signals: East"), ([], "Fog Signals: West"), ([], "Ropes: Knots")],
            ["(Fog Signals: East)", "(Fog Signals: West)", "(Ropes)"],
        ),
        (
            "chicago",
            [([], "Fog Signals: East"), ([], "Fog Signals: West", 2016), ([], "Fog Signals: North")],
            ["(Fog Signals: East 2014)", "(Fog Signals: West 2016)", "(Fog Signals: North 2014)"],
        ),
        (
            "mla",
            [("Ada Quill", "Water: One"), ("Ada Quill", "Water: Two"), ("Ada Quill", "Air: One")],
            ["(Quill, Water: One)", "(Quill, Water: Two)", "(Quill, Air)"],
        ),
    ],
)
def test_labels(style, sources, expected):
    assert in_text(style, works(*sources)) == expected


@pytest.mark.parametrize("style", AUTHOR_YEAR)
def test_the_narrative_form_uses_the_same_names(style):
    formatter = get_formatter(CitationStyle(style))
    results = formatter.narratives(works(("Hans Mott", "Alpha"), ("Ada Mott", "Beta")))

    assert [result.text for result in results] == ["H. Mott (2014)", "A. Mott (2014)"]


TRICKY = works(
    ("Hans Müller", "Alpha"),
    ("Hans Muller", "Beta"),
    ("John Smith Sr.", "Gamma"),
    ("John Smith Jr.", "Delta"),
    ("ハラ", "Epsilon"),
    ("バラ", "Zeta"),
    ("G. Mowl", "Eta"),
    ("Grete Mowl", "Theta"),
    ("Ada Quill", "Iota"),
    ("Ada Quill", "Kappa"),
    (ABLE_1, "Lambda"),
    (ABLE_2, "Mu"),
    (ABLE_1, "Nu"),
    (["Ann Able", "Bo Baker", "Cy Cole"], "Xi"),
    ([], "Fog Signals: East"),
    ([], "Fog Signals: West"),
    ("National Harbour Agency", "Omicron"),
    ("National Harbour Office", "Pi"),
)


@pytest.mark.parametrize("style", ["mla", *AUTHOR_YEAR])
def test_no_two_works_share_a_label(style):
    labels = in_text(style, TRICKY)

    assert len(set(labels)) == len(TRICKY), labels


def entry_of(source, entries):
    title = re.compile(rf"(?<!\w){re.escape(source.title)}(?!\w)", re.IGNORECASE)
    [entry] = [entry for entry in entries if title.search(entry)]
    return entry


@pytest.mark.parametrize("style", AUTHOR_YEAR)
def test_the_letter_in_the_text_is_the_letter_on_the_page(style):
    entries = page(style, TRICKY)

    for source, label in zip(TRICKY, in_text(style, TRICKY)):
        year = label.rstrip(")").split()[-1]
        entry = entry_of(source, entries)
        assert f"({year}) " in entry or f" {year}. " in entry


def test_only_the_same_name_is_the_same_author_in_mla():
    """`---.` states that the entry above it has exactly the same authors."""
    entries = page("mla", TRICKY)
    source_of = {entry_of(source, entries): source for source in TRICKY}

    assert "---. Kappa. Northway Press, 2014." in entries
    for above, entry in itertools.pairwise(entries):
        if entry.startswith("---."):
            assert source_of[above].authors == source_of[entry].authors


def test_letters_do_not_join_different_authors():
    assert in_text("chicago", TRICKY)[:2] == ["(Müller 2014)", "(Muller 2014)"]
    assert in_text("chicago", TRICKY)[4:6] == ["(ハラ 2014)", "(バラ 2014)"]


def article(number, **facts):
    return source_from_dict({
        "id": f"S{number:03d}", "title": "Annual report", "source_type": "journal_article",
        "container_title": "Tide Review", "volume": "3", "issue": "1", "publication_date": "2020-01-01", **facts,
    })


@pytest.mark.parametrize("authors", ["National Harbour Agency", "Ada Quill", []])
def test_mla_tells_works_with_one_title_apart_by_the_first_fact_that_differs(authors):
    who = "" if not authors else "National Harbour Agency, " if "Agency" in authors else "Quill, "

    assert in_text("mla", works((authors, "Annual report", 2020), (authors, "Annual report", 2021))) == [
        f"({who}Annual Report [2020])", f"({who}Annual Report [2021])",
    ]
    lists = [
        ([{"container_title": "Harbour News"}, {"volume": "5"}], ["Harbour News", "Tide Review"]),
        ([{}, {"volume": "5"}], ["vol. 3", "vol. 5"]),
        ([{}, {"issue": "2", "pages": "1-9"}], ["no. 1", "no. 2"]),
        ([{}, {"publication_date": "2020-05-04"}], ["", "4 May 2020"]),
    ]
    for facts, details in lists:
        sources = [article(i, authors=[authors] if authors else [], **f) for i, f in enumerate(facts, 1)]
        expected = [f'({who}"Annual Report"{f" [{detail}]" if detail else ""})' for detail in details]
        assert in_text("mla", sources) == expected


def test_mla_keeps_works_apart_whose_titles_differ_in_an_article_only():
    assert in_text("mla", works(("Ada Quill", "Ropes", 2020), ("Ada Quill", "The Ropes", 2021))) == [
        "(Quill, Ropes [2020])", "(Quill, Ropes [2021])",
    ]
    assert in_text("mla", works(("Ada Quill", '"Ropes"', 2020), ("Ada Quill", "Ropes", 2021))) == [
        '(Quill, "Ropes" [2020])', "(Quill, Ropes [2021])",
    ]


def test_mla_says_when_nothing_tells_two_works_apart():
    results = get_formatter(CitationStyle.MLA).in_text_citations(works(*[("Ada Quill", "Annual report")] * 2))

    assert [r.text for r in results] == ["(Quill, Annual Report)"] * 2
    assert all(any("same label" in w.message for w in r.warnings) for r in results)


def test_mla_orders_works_with_et_al_by_title():
    lee = "Ann Lee"
    lines = page("mla", works(
        ([lee, "Ray Fox", "Cy Cole"], "Tides"), ([lee, "Bo Elk", "Cy Cole"], "Anchors"),
        ([lee, "Ray Fox", "Cy Cole", "Bo Elk"], "Moorings"), ([lee, "Zoe Zed"], "Walls"), (lee, "Zones"),
    ))

    assert [re.search(r"Tides|Anchors|Moorings|Walls|Zones", line)[0] for line in lines] == [
        "Zones", "Walls", "Anchors", "Moorings", "Tides",
    ]


@pytest.mark.parametrize("style", ["apa7", *AUTHOR_YEAR])
def test_the_letters_ignore_an_article_at_the_start_of_a_title(style):
    sources = works(("Ada Quill", "Buoys"), ("Ada Quill", "The anchor"), ("Ada Quill", "A crane"))

    assert [re.search(r"2014(\w)", label)[1] for label in in_text(style, sources)] == ["b", "a", "c"]


def test_apa_gives_letters_to_works_without_an_author_that_share_a_title():
    sources = works(([], "Annual report"), ([], "Annual report"), ([], "Buoys"))

    assert in_text("apa7", sources) == ['("Annual report", 2014a)', '("Annual report", 2014b)', '("Buoys", 2014)']
    assert [line.split(").")[0] for line in page("apa7", sources)] == [
        "Annual report (2014a", "Annual report (2014b", "Buoys (2014",
    ]
