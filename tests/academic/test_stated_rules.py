"""What a sentence of an assignment says about length, sources, citing and looks.

"Use at least five peer-reviewed sources" once counted as a rule for the length, and a paper with one
source kept it. "Include an APA 7 reference page" held back papers that had one.
"""

from dataclasses import asdict

import pytest

from howlwriter.academic.requirements import classify_requirement, classify_requirements
from howlwriter.academic.spec import AssignmentSpec
from howlwriter.academic.stated_rules import limits_of, stated_limits

#: The sentence, and what it limits: "~" is an aim, and [...] the kind of source.
LIMITS = {
    "length": {
        "The paper must be 3 to 5 pages": "pages 3-5",
        "Your paper should be 3–5 pages in length, not including title page and references.": "pages 3-5",
        "Length: 3-5 pages, double-spaced": "pages 3-5",
        "Papers must be between three and five pages": "pages 3-5",
        "Maximum 10 pages": "pages -10",
        "Do not exceed 10 pages.": "pages -10",
        "No more than 10 pages": "pages -10",
        "10 or fewer pages": "pages -10",
        "10 pages maximum": "pages -10",
        "10 page limit": "pages -10",
        "Not to exceed 10 pages": "pages -10",
        "Do not go over 10 pages": "pages -10",
        "5 pages minimum, 7 pages maximum": "pages 5-, pages -7",
        "At least 3 but no more than 5 pages": "pages 3-5",
        "Page limit: 10": "pages -10",
        "The paper should be no longer than 5 pages": "pages -5",
        "The assignment should be 1,000 to 1,500 words, excluding references.": "words 1000-1500",
        "Word count: 1500-2000": "words 1500-2000",
        "1000 words to 1200 words": "words 1000-1200",
        "Length: 1,500 words (+/- 10%)": "words ~1500",
        "Word limit: 1500": "words -1500",
        "The maximum word count is 2000": "words -2000",
        "Fewer than 2000 words": "words -2000",
        "At least 1500 words": "words 1500-",
        "1500 words or more": "words 1500-",
        "2000+ words": "words 2000-",
        "An essay of 1500 words (minimum)": "words 1500-",
        "Write approximately 1500 words": "words ~1500",
        "Write a 1500-word essay": "words ~1500",
        "5-page paper": "pages ~5",
        "Write 1500 words (about 5 pages)": "words ~1500, pages ~5",
        "3-5 pages, double-spaced, with at least 5 scholarly sources": "pages 3-5, sources 5- [scholarly]",
        "5-7 pages, double-spaced, 12-point Times New Roman font, with one-inch margins": "pages 5-7",
        # the topic follows, and the length is that of the paper all the same
        "Write a 5-7 page paper on remote work": "pages 5-7",
        "Write a well-researched 1,500-word essay about the causes of the war.": "words ~1500",
        "Write a minimum 5-page research paper on tides": "pages 5-",
    },
    "sources": {
        "Cite at least five sources": "sources 5-",
        "Cite a minimum of 5 references": "sources 5-",
        "Minimum number of sources: 5": "sources 5-",
        "Sources: at least 5": "sources 5-",
        "Use 5 or more sources": "sources 5-",
        "Use more than three sources": "sources 4-",
        "Use fewer than ten sources": "sources -9",
        "Use no fewer than three sources": "sources 3-",
        "Do not use more than 10 sources": "sources -10",
        "Use three to five sources": "sources 3-5",
        "Use five (5) credible sources": "sources 5- [scholarly or authoritative]",
        "Use at least five peer-reviewed sources": "sources 5- [peer-reviewed]",
        "Use at least 3 scholarly, peer-reviewed sources": "sources 3- [peer-reviewed]",
        "Use at least 3 scholarly or credible sources": "sources 3- [scholarly or authoritative]",
        "Cite at least five academic papers": "sources 5- [scholarly]",
        "Write an academic paper with at least 5 sources": "sources 5-",
        "Support your paper with at least three scholarly sources in APA 7 format.": "sources 3- [scholarly]",
        "Use at least five sources, all of which must be scholarly.": "sources 5- [scholarly]",
        "Use at least five sources, three of which must be peer-reviewed":
            "sources 5-, sources 3- [peer-reviewed]",
        "Use at least five sources, of which at least three must be scholarly":
            "sources 5-, sources 3- [scholarly]",
        "Use at least five sources, including two peer-reviewed articles":
            "sources 5-, sources 2- [peer-reviewed]",
        "Cite at least five sources. At least three must be peer-reviewed.":
            "sources 5-, sources 3- [peer-reviewed]",
        "Minimum 3 peer-reviewed sources from the last 5 years": "sources 3- [peer-reviewed]",
        "Use at least 5 journal articles published after 2018": "sources 5- [peer-reviewed]",
        "At least two of the sources must be from academic journals.": "sources 2- [peer-reviewed]",
        "Include at least 2 in-text citations.": "citations 2-",
        "Use only scholarly sources": "sources [scholarly]",
        "Sources must be credible": "sources [scholarly or authoritative]",
        "Use peer-reviewed journal articles": "sources [peer-reviewed]",
    },
}

#: Sentences without a limit that anything could check.
OTHERS = {
    "citation": [
        "Support factual claims with citations", "Include an APA 7 reference page", "Cite all sources",
        "Use in-text citations in APA format", "Follow APA style guidelines", "Include a bibliography",
        "Include in-text citations and a reference list in APA 7th edition format",
        "Every claim must be cited", "APA 7 formatting throughout.", "Use sources to support your claims",
        "Cite each source at least once",
    ],
    "unchecked": [
        # about a part of the paper, or about something that nothing counts
        "The introduction must be at least 200 words", "Each section should be 1 to 2 pages",
        "Include an abstract of 150 to 250 words", "Use at least three scholarly sources in each section",
        "Use no more than two direct quotations", "The paper must be 5 pages, 2 of which must be references",
        "5 pages and one reference page",
        "Use at least five sources, including peer-reviewed articles", "There is no page limit",
        "5 pages single-spaced", "Include at least one direct quote", "Include two figures",
        "Give at least two examples of failed restores", "Respond to at least two classmates",
        "On the first page, write at least 100 words", "Include a one-page summary",
        "Use the two sources provided", "Include at least two in-text citations per page",
        "Use at least four sources other than the textbook",
        # about another text, or about two
        "Summarize the 20-page report", "Write a summary of the 20-page report",
        "Write a 2-page introduction",
        "Read a 5-page paper on tides", "Write a 1-page memo about tides and a 3-page report about storms",
        # about looks, handing in and the age of the sources
        "Use 12-point Times New Roman", "Double-spaced, Arial font, with 1-inch margins", "Submit by Friday",
        "Submit the paper as a Word document", "Include a title page", "Include page numbers",
        "Write in the third person", "Do not use first person", "Use sources from the last five years",
        "Do not use sources older than five years", "Follow APA guidelines for the title page",
        "Submit at least 2 hours before the deadline", "Use a mix of primary and secondary sources",
        "Scholarly sources are not required", "Do not include a reference page",
    ],
    "prohibition": [
        "Do not use Wikipedia", "Do not fabricate sources", "Do not exceed 250 words in the abstract"],
    "style": ["Keep the paper concise"],
    # about the topic, or about something that this paper cannot be
    "positive": [
        "Compare at least two hash functions", "Discuss two sources of error",
        "Explain the source of the outage",
        "Explain the three sections of the law", "Discuss at least three ethical issues",
        "Explain margins of error in surveys", "Explain how patients submit claims", "Cite NIST SP 800-207",
        "Discuss how citations shape networks", "Discuss the last five years of research on sleep",
        "Explain the present value of money", "Discuss the maximum likelihood estimator",
        "Include an abstract", "Use MLA style", "Use APA 6 format",
    ],
}


def _shown(limit) -> str:
    low, high = ("" if number is None else f"{number:g}" for number in (limit.low, limit.high))
    amount = f" ~{low}" if limit.is_aim else f" {low}-{high}" if low or high else ""
    return limit.unit + amount + (f" [{limit.kind}]" if limit.kind else "")


@pytest.mark.parametrize("kind, sentence, limits", [
    (kind, sentence, limits) for kind, sentences in LIMITS.items() for sentence, limits in sentences.items()])
def test_the_limits_in_a_sentence_are_read(kind, sentence, limits):
    assert (classify_requirement(sentence), ", ".join(map(_shown, stated_limits(sentence)))) == (kind, limits)


@pytest.mark.parametrize("kind, sentence", [
    (kind, sentence) for kind, sentences in OTHERS.items() for sentence in sentences])
def test_a_sentence_without_a_limit_for_the_whole_paper_is_sorted_by_what_can_check_it(kind, sentence):
    assert (classify_requirement(sentence), stated_limits(sentence)) == (kind, [])


def _sorted(text):
    return {kind: found for kind, found in asdict(classify_requirements([text])).items() if found}


@pytest.mark.parametrize("text, limits, expected", [
    ("Write a 5-7 page paper on remote work. Use at least 5 scholarly sources. Follow APA format.",
     "pages 5-7, sources 5- [scholarly]",
     {"length": ["Write a 5-7 page paper on remote work."], "sources": ["Use at least 5 scholarly sources."],
      "citation": ["Follow APA format."]}),
    ("Length: 3-5 pages\nSources: at least 5\n- Explain the tides", "pages 3-5, sources 5-",
     {"length": ["Length: 3-5 pages"], "sources": ["Sources: at least 5"],
      "positive": ["- Explain the tides"]}),
    ("Explain the tides. The paper must be\n3 to 5 pages long. Submit by Friday.", "pages 3-5",
     {"length": ["The paper must be 3 to 5 pages long."], "unchecked": ["Submit by Friday."],
      "positive": ["Explain the tides."]}),
    # the second sentence is about what the first one names
    ("Write an abstract. Maximum 250 words.", "", {"unchecked": ["Write an abstract. Maximum 250 words."]}),
    ("Each section must cite sources. It should be at least 300 words.", "",
     {"unchecked": ["Each section must cite sources. It should be at least 300 words."]}),
    ("The introduction names the problem. It should be one page of the paper.", "",
     {"unchecked": ["The introduction names the problem. It should be one page of the paper."]}),
    ("Your initial post should be at least 300 words. Replies should be at least 150 words.", "",
     {"unchecked": [
         "Your initial post should be at least 300 words. Replies should be at least 150 words."]}),
    # nothing to take out: the text stays as it is
    ("Discuss tides (e.g. in Fundy).  Compare two bays.", "",
     {"positive": ["Discuss tides (e.g. in Fundy).  Compare two bays."]}),
])
def test_the_rules_are_taken_out_of_a_longer_text(text, limits, expected):
    spec = AssignmentSpec(title="T", requirements=[text])

    assert (", ".join(map(_shown, limits_of(spec))), _sorted(text)) == (limits, expected)


@pytest.mark.parametrize("sentence", [
    "The paper must be 3 to 5 pages, double-spaced", "Use at least 3 sources from the last 5 years",
    "Use APA 7 format, double-spaced", "Write a 3-page paper with at least 4 sources on tides",
])
def test_a_rule_that_is_checked_only_in_part_is_named_too(sentence):
    found = _sorted(sentence)

    assert found.pop("unchecked") == [sentence] and list(found.values()) == [[sentence]]


def test_the_topic_can_hold_the_whole_assignment():
    """People paste it there. "Write a 1,500-word essay" gave a paper of 2,000 words."""
    spec = AssignmentSpec(topic="Write a 1,500-word essay about tides. Use at least five sources.",
                          requirements=["At least two sources must be peer-reviewed"])

    assert ", ".join(map(_shown, limits_of(spec))) == "words ~1500, sources 5-, sources 2- [peer-reviewed]"
