"""Citations are re-checked after editing: nothing silently disappears or drifts."""

from __future__ import annotations

import pytest

from howlwriter.citations.revalidation import (
    CITATION_ADDED,
    CITATION_REMOVED,
    CITATION_STRIPPED_FROM_CLAIM,
    CITATION_YEAR_CHANGED,
    CLAIM_REMOVED,
    REFERENCE_CHANGED,
    REFERENCE_INCONSISTENT_WITH_CITATION,
    REFERENCE_MISSING,
    REFERENCE_ORPHANED,
    citation_delta,
    citation_key,
    parse_references,
)

REFS = (
    "\n\n**References**\n\n"
    "Boyens, J., Smith, A., & Fallon, M. (2022). *Cybersecurity supply chain risk management practices*. "
    "NIST. https://doi.org/10.6028/NIST.SP.800-161r1-upd1\n\n"
    "OWASP Gen AI Security Project. (2025). *OWASP top 10 for LLM applications 2025*. https://genai.owasp.org/llm-top-10/\n"
)
BODY = (
    "Supply chain risk stems from reduced visibility into how acquired technology is built (Boyens et al., 2022). "
    "Prompt injection can arrive through external content such as a file (OWASP Gen AI Security Project, 2025). "
    "I would require vendors to disclose model and subprocessor changes before they take effect."
)
DOC = BODY + REFS


def _codes(delta):
    return [c.code for c in delta.changes]


def test_an_untouched_document_has_no_citation_changes():
    delta = citation_delta(DOC, DOC)
    assert delta.clean and not delta.blocking


def test_a_revision_that_only_rewords_is_clean():
    revised = DOC.replace("I would require vendors", "I would have vendors").replace("before they take effect", "ahead of time")
    assert citation_delta(DOC, revised).clean


def test_humanizer_dropping_a_citation_is_an_error():
    revised = DOC.replace(" (Boyens et al., 2022)", "")
    delta = citation_delta(DOC, revised)
    assert CITATION_REMOVED in _codes(delta) and delta.blocking
    assert CITATION_STRIPPED_FROM_CLAIM in _codes(delta)
    assert REFERENCE_ORPHANED in _codes(delta)


def test_year_edited_in_text_but_not_in_the_reference_is_inconsistent():
    revised = DOC.replace("(Boyens et al., 2022)", "(Boyens et al., 2024)")
    codes = _codes(citation_delta(DOC, revised))
    assert CITATION_YEAR_CHANGED in codes and REFERENCE_INCONSISTENT_WITH_CITATION in codes


def test_a_correction_made_in_both_places_is_reported_but_not_blocking():
    revised = DOC.replace("(Boyens et al., 2022)", "(Boyens et al., 2024)").replace("Fallon, M. (2022)", "Fallon, M. (2024)")
    delta = citation_delta(DOC, revised)
    assert CITATION_YEAR_CHANGED in _codes(delta) and REFERENCE_CHANGED in _codes(delta)
    assert not delta.blocking  # a correction is allowed; it is visible, not silent


def test_a_reintroduced_error_is_caught_by_comparing_to_the_corrected_version():
    corrected = DOC.replace("2022", "2024")
    reverted = DOC  # a later pass puts the old year back
    assert CITATION_YEAR_CHANGED in _codes(citation_delta(corrected, reverted))


def test_reference_removed_while_citation_remains_is_an_error():
    revised = DOC.split("**References**")[0] + "**References**\n\n" + REFS.split("\n\n")[3] + "\n"
    delta = citation_delta(DOC, revised)
    assert REFERENCE_MISSING in _codes(delta) and delta.blocking


def test_new_citation_is_reported_for_review():
    revised = BODY + " Vendors rarely agree on this (Nguyen, 2023)." + REFS
    assert CITATION_ADDED in _codes(citation_delta(DOC, revised.replace(BODY, BODY)))


def test_deleting_a_cited_claim_is_reported_as_information():
    revised = BODY.replace(
        "Prompt injection can arrive through external content such as a file (OWASP Gen AI Security Project, 2025). ",
        "") + REFS
    delta = citation_delta(DOC, revised)
    assert CLAIM_REMOVED in _codes(delta)


def test_citation_key_ignores_et_al_and_coauthor_lists():
    assert citation_key("Autio et al.", "2024") == citation_key("Autio, Schwartz & Hall", "2024")


def test_parse_references_reads_year_doi_and_url():
    entries = parse_references(DOC)
    assert [e.lead for e in entries] == ["boyens", "owasp"]
    assert entries[0].doi == "10.6028/nist.sp.800-161r1-upd1" and entries[1].url.startswith("https://genai.owasp.org")


class TestAuditRegressions:
    def test_adding_a_pinpoint_page_is_not_a_dropped_citation(self):
        revised = DOC.replace("(Boyens et al., 2022)", "(Boyens et al., 2022, p. 5)")
        assert citation_delta(DOC, revised).clean

    def test_deleting_the_whole_reference_list_is_an_error(self):
        for revised in (DOC.split("**References**")[0],
                        DOC.replace("**References**", "Works consulted")):
            delta = citation_delta(DOC, revised)
            assert delta.blocking and "REFERENCE_SECTION_REMOVED" in _codes(delta)

    def test_a_changed_author_list_in_the_text_is_reported(self):
        original = DOC.replace("Boyens et al., 2022", "Boyens & Paulsen, 2022")
        revised = DOC.replace("Boyens et al., 2022", "Boyens, 2022")
        assert "CITATION_NAMES_CHANGED" in _codes(citation_delta(original, revised))

    def test_a_reference_author_initial_changed(self):
        revised = DOC.replace("Boyens, J., Smith", "Boyens, Z., Smith")
        assert REFERENCE_CHANGED in _codes(citation_delta(DOC, revised))

    def test_a_reference_title_or_edition_changed(self):
        revised = DOC.replace("*Cybersecurity supply chain risk management practices*",
                              "*Cybersecurity supply chain risk management practices Rev. 2 with new material*")
        assert REFERENCE_CHANGED in _codes(citation_delta(DOC, revised))

    def test_a_reference_doi_dropped(self):
        revised = DOC.replace(" https://doi.org/10.6028/NIST.SP.800-161r1-upd1", "")
        assert REFERENCE_CHANGED in _codes(citation_delta(DOC, revised))

    def test_two_works_by_one_author_are_compared_with_their_own_prior_entry(self):
        two = DOC + "\nBoyens, J. (2020). *An earlier unrelated report about something else*. NIST. https://doi.org/10.1/old\n"
        revised = two.replace("(2020)", "(2021)")
        changed = [c for c in citation_delta(two, revised).changes if c.code == REFERENCE_CHANGED]
        assert len(changed) == 1 and "2020 -> 2021" in changed[0].message


def _warned(before, after):
    return [c.code for c in citation_delta(before, after).changes if c.severity != "info"]


TWO_YEARS = "Tides rise near the old harbour in winter (Quill, 2019). Ropes weaken in cold water near the pier (Quill, 2020)."


def test_works_of_one_author_are_told_apart():
    assert CITATION_REMOVED in _warned(TWO_YEARS, TWO_YEARS.replace(" (Quill, 2020)", ""))
    assert _warned(TWO_YEARS, TWO_YEARS + " Crates float near the quay (Quill, 2021).") == [CITATION_ADDED]
    assert _warned(TWO_YEARS, TWO_YEARS.replace("2020", "2021")) == [CITATION_YEAR_CHANGED]


@pytest.mark.parametrize(("first", "second"), [("van Dijk", "van der Berg"), ("de la Cruz", "de la Vega")])
def test_names_that_share_a_particle_are_told_apart(first, second):
    running = f"{first} (2020) reported that walls cracked in winter.\n\n{second} (2020) reported that ropes weakened in spring."
    grouped = f"Walls cracked often over the winter ({first}, 2020).\n\nRopes weakened quickly in the spring ({second}, 2020)."
    entries = [f"{name}, J. (2020). Notes. https://example.org/{i}" for i, name in enumerate((first, second))]
    page = "\n\n# References\n\n"

    assert CITATION_REMOVED in _warned(running, running.replace(f"{first} (2020)", "They"))
    assert CITATION_REMOVED in _warned(grouped, grouped.replace(f" ({first}, 2020)", ""))
    for text in (running, grouped):
        assert _warned(text, text + page + "\n\n".join(entries)) == []
        assert _warned(text, text + page + entries[1]) == [REFERENCE_MISSING]


@pytest.mark.parametrize(
    "group",
    ["National Harbour Agency", "The World Bank", "Department of Health, Education, and Welfare", "Kettle & Sons Inc."],
)
def test_a_group_is_the_same_author_in_running_text_and_in_parentheses(group):
    in_text = group.replace("The ", "the ")
    running = f"As {in_text} (2020) shows, the walls of the old harbour cracked in winter."
    grouped = f"The walls of the old harbour cracked in winter ({group}, 2020)."
    references = f"\n\n# References\n\n{group} (2020). Notes. https://example.org/notes"

    assert _warned(running, running + references) == []
    assert _warned(running + references, grouped + references) == []


def test_a_group_without_an_entry_is_reported():
    text = "The National Harbour Agency (2020) found cracks in the walls of the old harbour."

    assert REFERENCE_MISSING in _warned(text, f"{text}\n\n# References\n\nRopes Union (2020). Notes. https://example.org/2")


def test_an_unchanged_sentence_is_not_compared_with_a_similar_one():
    text = "The quay number 1 cracked in winter near the harbour (Quill, 2019). The quay number 2 cracked in winter near the harbour (Baker, 2020)."

    assert _warned(text, text) == []
