"""Tests for APA 7 citation analysis and references attachment."""

from datetime import date

import pytest

from howlwriter.academic.citations import AcademicCitationManager
from howlwriter.domain.document import Document
from howlwriter.domain.source import Source, SourceType


def test_in_text_citation_and_references_generation():
    s1 = Source(
        id="S001",
        title="Zero Trust Architecture",
        authors=["Rose, Scott", "Borchert, Oliver"],
        publication_date=date(2020, 8, 1),
        publisher="National Institute of Standards and Technology",
        doi="10.6028/NIST.SP.800-207",
        access_date=date.today(),
        source_type=SourceType.REPORT,
    )
    s2 = Source(
        id="S002",
        title="Autonomous AI Agent Security",
        authors=["Ahmadi, Sina"],
        publication_date=date(2025, 2, 10),
        publisher="IEEE Computer Society",
        access_date=date.today(),
        source_type=SourceType.JOURNAL_ARTICLE,
    )
    s3 = Source(
        id="S003",
        title="Uncited Source In Bibliography",
        authors=["Uncited, Author"],
        publication_date=date(2023, 1, 1),
        access_date=date.today(),
    )

    doc_text = """# Security Architecture

Zero trust assumes no implicit trust based solely on network location (Rose & Borchert, 2020).
Recent studies demonstrate that dynamic delegated authorization reduces stale privileges (Ahmadi, 2025).
"""
    doc = Document.parse(doc_text)
    mgr = AcademicCitationManager()
    analysis = mgr.analyze_and_build_references(doc, [s1, s2, s3])

    assert analysis.in_text_citation_count >= 2
    assert len(analysis.used_sources) == 2
    assert s1 in analysis.used_sources
    assert s2 in analysis.used_sources
    assert s3 not in analysis.used_sources

    # Check References Section
    assert "# References" in analysis.references_section_text
    assert "Rose, S., & Borchert, O. (2020). *Zero trust architecture*." in analysis.references_section_text
    assert "Ahmadi, S. (2025). Autonomous AI agent security." in analysis.references_section_text
    assert "Uncited, A." not in analysis.references_section_text

    # Attach References to document
    final_doc = mgr.attach_references(doc, analysis)
    assert "# References" in final_doc.text
    assert "Rose, S., & Borchert, O." in final_doc.text


def _resolvable_source_set() -> list[Source]:
    return [
        Source(
            id="S001",
            title="Zero Trust Architecture",
            authors=["Rose, Scott", "Borchert, Oliver"],
            publication_date=date(2020, 8, 1),
            publisher="National Institute of Standards and Technology",
            access_date=date.today(),
            source_type=SourceType.REPORT,
        ),
        Source(
            id="S002",
            title="Autonomous AI Agent Security",
            authors=["Ahmadi, Sina"],
            publication_date=date(2025, 2, 10),
            publisher="IEEE Computer Society",
            access_date=date.today(),
            source_type=SourceType.JOURNAL_ARTICLE,
        ),
    ]


def test_fabricated_in_text_citations_are_reported_as_unresolved():
    """A citation that matches no collected source must never pass silently."""
    doc = Document.parse(
        """# Paper

Zero trust assumes no implicit trust (Rose & Borchert, 2020).
A study found mTLS cuts lateral movement by 90% (Fenwick & Alvarez, 2019).
Later work confirms this across clusters (Nakamura et al., 2021).
As Braithwaite (2020) demonstrated, attestation is cheap.
"""
    )
    analysis = AcademicCitationManager().analyze_and_build_references(
        doc, _resolvable_source_set()
    )

    assert analysis.unmatched_in_text_citations == [
        "Fenwick & Alvarez, 2019",
        "Nakamura et al., 2021",
        "Braithwaite (2020)",
    ]
    unresolved = [w for w in analysis.warnings if w.code == "CITATION_UNRESOLVED"]
    assert len(unresolved) == 3
    assert "Fenwick & Alvarez, 2019" in unresolved[0].message
    # The fabricated works must not be smuggled into the References page.
    assert "Fenwick" not in analysis.references_section_text
    assert "Braithwaite" not in analysis.references_section_text


def test_resolvable_citations_produce_no_unresolved_warnings():
    """Every citation resolving to a source must yield zero false positives."""
    doc = Document.parse(
        """# Paper

Zero trust assumes no implicit trust (Rose & Borchert, 2020).
Delegated authorization reduces stale privileges (Ahmadi, 2025).
Ahmadi (2025) also measured the revocation latency.
"""
    )
    analysis = AcademicCitationManager().analyze_and_build_references(
        doc, _resolvable_source_set()
    )

    assert analysis.unmatched_in_text_citations == []
    assert [w for w in analysis.warnings if w.code == "CITATION_UNRESOLVED"] == []


def test_repeated_fabricated_citation_is_reported_once():
    doc = Document.parse(
        """# Paper

First mention (Fenwick & Alvarez, 2019).
Second mention of the same work (Fenwick & Alvarez, 2019).
"""
    )
    analysis = AcademicCitationManager().analyze_and_build_references(
        doc, _resolvable_source_set()
    )

    assert analysis.unmatched_in_text_citations == ["Fenwick & Alvarez, 2019"]


def test_unresolved_citation_wrong_year_does_not_resolve_to_right_author():
    """A real author with a year no collected source carries is still unresolved."""
    doc = Document.parse("# Paper\n\nA claim attributed to (Ahmadi, 2019).\n")
    analysis = AcademicCitationManager().analyze_and_build_references(
        doc, _resolvable_source_set()
    )

    assert analysis.unmatched_in_text_citations == ["Ahmadi, 2019"]


def test_uncited_sources_never_appear_in_the_references_page():
    """APA 7 admits only cited works; a paper citing nothing gets no list."""
    doc = Document.parse("# Paper\n\nProse that cites nothing at all.\n")
    analysis = AcademicCitationManager().analyze_and_build_references(
        doc, _resolvable_source_set()
    )

    assert analysis.used_sources == []
    assert "Rose" not in analysis.references_section_text
    assert "Ahmadi" not in analysis.references_section_text
    # The emptiness is explained rather than left to look like a glitch.
    codes = {w.code for w in analysis.warnings}
    assert "CITATION_NO_IN_TEXT_CITATIONS" in codes


def test_similar_surname_does_not_resolve_a_fabricated_citation():
    """"Rosen" must not resolve to "Rose"; substring matching invented support."""
    doc = Document.parse("According to (Rosen, 2020), zero trust is unworkable.")
    analysis = AcademicCitationManager().analyze_and_build_references(
        doc, [_resolvable_source_set()[0]]
    )

    assert analysis.unmatched_in_text_citations == ["Rosen, 2020"]
    assert analysis.used_sources == []


def test_pinpoint_locator_does_not_break_resolution():
    """"(Rose, 2020, p. 15)" is a valid citation, not an unresolvable one."""
    doc = Document.parse("Per the spec (Rose & Borchert, 2020, p. 15), perimeters fail.")
    analysis = AcademicCitationManager().analyze_and_build_references(
        doc, [_resolvable_source_set()[0]]
    )

    assert analysis.unmatched_in_text_citations == []
    assert [s.id for s in analysis.used_sources] == ["S001"]


def test_second_author_citation_still_reaches_the_references_page():
    """A work cited by its second author must not be dropped from references."""
    s1, s2 = _resolvable_source_set()
    s2.authors = ["Smith, Alice", "Jones, Bob"]
    doc = Document.parse("Prior (Rose, 2020) and later (Jones, 2025) work agree.")
    analysis = AcademicCitationManager().analyze_and_build_references(doc, [s1, s2])

    assert analysis.unmatched_in_text_citations == []
    assert {s.id for s in analysis.used_sources} == {"S001", "S002"}
    assert "Smith" in analysis.references_section_text


def test_multi_citation_and_year_suffix_forms_are_extracted():
    """Semicolon groups, year suffixes and narrative pinpoints are citations."""
    doc = Document.parse(
        'Findings (Fabricated, 2021; Fake, 2023) confirm it, as does '
        '(OtherAuthor, 2024a) and Narrative (2024, p. 12).'
    )
    analysis = AcademicCitationManager().analyze_and_build_references(doc, [])

    assert analysis.unmatched_in_text_citations == [
        "Fabricated, 2021",
        "Fake, 2023",
        "OtherAuthor, 2024a",
        "Narrative (2024)",
    ]


def test_parenthetical_asides_are_not_mistaken_for_citations():
    """Years inside asides must not be reported as unresolvable citations."""
    doc = Document.parse(
        "Throughput rose (see Figure 2, 2024) and is detailed in "
        "(Table 3, 2021), (Appendix B, 2019), and (up 12% since 2019)."
    )
    analysis = AcademicCitationManager().analyze_and_build_references(
        doc, [_resolvable_source_set()[0]]
    )

    assert analysis.unmatched_in_text_citations == []


@pytest.mark.parametrize("aside", [
    "December 2021", "December 2021, Java 8", "March 9, 2023", "Friday, March 5th, 2021", "Sept. 2021",
    "March–June 2021", "April and May 2020", "Q3 2024", "Late 2019", "As of May 2024", "Summer 2020 release",
    "In 2021, the agency revised it.", "From 2019 to 2021, by a third", "The 2021 report was wrong.",
])
def test_a_date_in_parentheses_is_no_citation(aside):
    """A paper with "(December 2021)" was told to remove a citation, and an assignment package was blocked."""
    analysis = AcademicCitationManager().analyze_and_build_references(
        Document.parse(f"The flaw was found ({aside}) by a team."), [])

    assert analysis.unmatched_in_text_citations == []


@pytest.mark.parametrize("citation", [
    "May, 2020", "May & Lee, 2020", "June et al., 2021", "March of Dimes, 2019", "Winters, 2020", "The Guardian, 2021",
    "In Defense of Harbours, 2020", "Mayer 2020", "May, 2020, p. 12",
])
def test_an_author_whose_name_looks_like_a_date_is_still_a_citation(citation):
    analysis = AcademicCitationManager().analyze_and_build_references(
        Document.parse(f"The flaw was found ({citation})."), [])

    assert analysis.unmatched_in_text_citations == [citation]


def test_academic_citations_resolve_same_year_suffix_and_undated_source():
    sources = [
        Source("S002", "Zebra report", ["Lee, Ada"], publication_date=date(2024, 1, 1)),
        Source("S001", "Atlas report", ["Lee, Ada"], publication_date=date(2024, 1, 1)),
        Source("S003", "Undated report", ["Lee, Ada"]),
    ]
    analysis = AcademicCitationManager().analyze_and_build_references(
        Document.parse("See (Lee, 2024b) and (Lee, n.d.)."), sources,
    )
    assert [source.id for source in analysis.used_sources] == ["S002", "S003"]
    assert not analysis.unmatched_in_text_citations
    assert "(2024b). Zebra report." in analysis.references_section_text
    assert "Atlas report" not in analysis.references_section_text


@pytest.mark.parametrize("citation, years, near", [
    ("Lee, 2024", [None], "S001 fits, but has no date"),
    ("Lee, 2024", [2023], "S001 fits except for the year, which is 2023"),
    ("Lee, 2024", [2023, None], "S001 fits except for the year, which is 2023; S002 fits, but has no date"),
    ("Kim, 2024", [2023], None),
    ("S009", [2023], None),
])
def test_a_citation_that_misses_only_the_year_says_so(citation, years, near):
    sources = [Source(f"S00{number}", "Restores", ["Lee, Ana"], publication_date=year and date(year, 1, 1))
               for number, year in enumerate(years, 1)]
    analysis = AcademicCitationManager().analyze_and_build_references(
        Document.parse(f"A plan that nobody tried out is a guess ({citation})."), sources)

    assert analysis.unmatched_in_text_citations == [citation]
    assert analysis.near_misses == ({citation: near} if near else {})


def test_a_paper_that_cites_nothing_gets_no_empty_references():
    """A text of the second comparison ended with the heading and nothing below it."""
    manager = AcademicCitationManager()
    paper = Document.parse("# Fines\n\nThe law sets fines.\n\n# References\n\nInvented, A. (2020). Tides.")
    analysis = manager.analyze_and_build_references(paper, [])

    assert manager.attach_references(paper, analysis).text.strip() == "# Fines\n\nThe law sets fines."
