"""What a sentence of an assignment says about length, sources, citing and looks.

"Use at least five peer-reviewed sources" once counted as a rule for the length, and a paper with one
source kept it. "Include an APA 7 reference page" held back papers that had one.
"""

from dataclasses import asdict
from datetime import date

import pytest

from howlwriter.academic.requirements import classify_requirement, classify_requirements
from howlwriter.academic.spec import AssignmentSpec
from howlwriter.academic.stated_rules import (
    limits_of,
    rules_of,
    says_more_than_it_checks,
    stated_limits,
    subject_of,
    unchecked_in_the_topic,
)

#: The sentence, and what it limits: "~" is an aim, and [...] the kind of source.
LIMITS = {
    "length": {
        "The paper must be 3 to 5 pages": "pages 3-5",
        "Your paper should be 3–5 pages in length, not including title page and references.": "pages 3-5",
        "Length: 3-5 pages, double-spaced": "pages 3-5",
        "The paper must be 5 pages, not including an abstract": "pages ~5",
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
        "Exactly 683 words": "words ~683",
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
        "Write a 5- to 7-page literature review on tides": "pages 5-7",
        "Write a five-hundred-word blog post about tides": "words ~500",
        "For this assignment, you will write a 3-5 page paper about tides.": "pages 3-5",
        "In a 3-5 page paper, discuss how tides shape harbours.": "pages 3-5",
        "Write a paper (3-5 pages) on tides.": "pages 3-5",
        "Write an essay that is at least 500 words long on tides.": "words 500-",
        "Write a 3-page paper on tides with at least 4 scholarly sources.":
            "pages ~3, sources 4- [scholarly]",
        # what is not counted, or counted with the rest
        "5-7 pages (not including title page, abstract, and references)": "pages 5-7",
        "5-7 pages plus title and reference pages": "pages 5-7",
        "The paper must be 5 pages, not counting 2 pages of references": "pages ~5",
        "The paper must be 5 pages long, excluding 1 page of citations": "pages ~5",
        "The paper has a limit of 5 pages and 1500 words": "pages -5, words ~1500",
        "Report on three studies in 5 pages": "sources 3-, pages ~5",
        "The 5 pages do not include references.": "pages ~5",
        "5 pages, including one page of references": "pages ~5",
        "The paper must be, at minimum, 5 pages.": "pages 5-",
        "Your paper should not be less than 5 or more than 7 pages.": "pages 5-7",
        "The paper should include 5 pages of text.": "pages ~5",
        "Write a 2-page response to the article": "pages ~2",
        "3-5 pages, scholarly sources only": "pages 3-5, sources [scholarly]",
        "In a 2-page memo to your manager, explain the tides.": "pages ~2",
        "Write a two-thousand-word paper on tides.": "words ~2000",
        "5 pages without references": "pages ~5", "5 pages plus a works cited page": "pages ~5",
        "The paper must be from 2000 to 2500 words": "words 2000-2500",
        "Write the paper in 2000 words": "words ~2000",
        # several rules in one sentence
        "5 pages; 3 sources": "pages ~5, sources 3-", "5 pages and 3 sources": "pages ~5, sources 3-",
        "5 pages but at least 3 sources": "pages ~5, sources 3-",
        "3 sources in 5 pages": "sources 3-, pages ~5",
        "5 pages citing 3 sources": "pages ~5, sources 3-",
        "5 pages using 3 sources": "pages ~5, sources 3-", "5 pages with 3 sources": "pages ~5, sources 3-",
        "3-5 pages (750 words) 3 sources": "pages 3-5, words ~750, sources 3-",
        "3-5 pages, Times New Roman, size 12": "pages 3-5",
        # more ways to name a limit
        "< 1500 words": "words -1500", "Up to 10 pages": "pages -10",
        "The paper must be within 10 pages": "pages -10", "The paper must be under 10 pages": "pages -10",
        "The paper must be below 1500 words": "words -1500",
        "The paper should be less than 10 pages": "pages -10",
        "The paper must be above 1500 words": "words 1500-",
        "The paper must be no shorter than 5 pages": "pages 5-",
        # labels, short forms and signs
        "Maximum length: 5 pages": "pages -5", "Length (maximum): 5 pages": "pages -5",
        "Page count (max): 5": "pages -5", "Min. 1500 words": "words 1500-",
        "Minimum: 5 pages. Maximum: 7 pages.": "pages 5-, pages -7",
        "At a minimum, the paper must be 5 pages.": "pages 5-",
        "approx. 1500 words": "words ~1500", "~1500 words": "words ~1500", "5-7 pp.": "pages 5-7",
        ">= 1500 words": "words 1500-", "\u2264 10 pages": "pages -10",
    },
    "sources": {
        "Cite at least five sources": "sources 5-",
        "Cite a minimum of 5 references": "sources 5-",
        "Minimum number of sources: 5": "sources 5-",
        "Sources: at least 5": "sources 5-",
        "Use 5 or more sources": "sources 5-",
        "Five sources are the minimum, not the maximum.": "sources 5-",
        "Use at least 5 sources including articles": "sources 5-",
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
        "Cite at least five scholarly papers": "sources 5- [scholarly]",
        "Cite at least five peer-reviewed papers": "sources 5- [peer-reviewed]",
        "Cite at least five journal papers": "sources 5- [peer-reviewed]",
        "Use at least 5 sources published after 1999": "sources 5-",
        "Use at least 8 sources, a minimum of 5 of which must be peer-reviewed":
            "sources 8-, sources 5- [peer-reviewed]",
        "Use at least 8 sources, no fewer than 5 of which must be scholarly":
            "sources 8-, sources 5- [scholarly]",
        "Write an academic paper with at least 5 sources": "sources 5-",
        "Support your paper with at least three scholarly sources in APA 7 format.": "sources 3- [scholarly]",
        "Use at least five sources, all of which must be scholarly.": "sources 5-, sources [scholarly]",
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
        "Cite 3 or more works from the reference list": "sources 3-", "Use 3 of the sources": "sources 3-",
        "Use at least one of these sources": "sources 1-",
        "Include at least 1 of these articles": "sources 1-", "Report on 3 articles": "sources 3-",
        "Study at least 3 sources": "sources 3-",
        "Use exactly three sources": "sources 3-3",
        "> 5 sources": "sources 6-", "Use 5 sources no older than 5 years": "sources 5-",
        "Use at least 3 sources from 2020 or later": "sources 3-",
        "Use at least 3 sources in your academic paper": "sources 3-",
        "At least 3 scholarly sources, all of which must be credible":
            "sources 3- [scholarly], sources [scholarly or authoritative]",
        "Use at least one academic journal": "sources 1- [peer-reviewed]",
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
        "Cite each source at least once", "Add a reference section", "Add a works cited list",
        "Your academic paper must cite sources",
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
        "Write a report on a paper of 5 pages", "Submit a 1-page paper outline by Friday",
        "If you write a 5-page paper, add an outline",
        "The final paper is 10 pages; the short paper is 2 pages",
        # one of several, or one question in a list
        "Write a 200-word response to each article", "Write two 500-word essays",
        "In 100 words, describe your job", "Write 200 words on tides", "Use 200 words",
        "Provide at least 100 words", "Write a 5-page paper on tides and another on storms",
        "Write a 1-page memo on tides every week", "Write a 1-page memo on tides per week",
        # every word could be about the paper, but the number belongs to something else
        "Include a one-page bibliography", "Include one page of references", "Use 1 page for references",
        "Include one reference page", "The bibliography must be one page", "The title page is 1 page",
        "Use at least 5 sources including peer-reviewed articles",
        "The references must be no longer than 2 pages", "Sources must be at least 10 pages long",
        "Limit text from articles to 50 words", "Write 2 pages about the article",
        "Submit 2 pages from the paper",
        "Write a paper with 2 pages of figures on tides",
        "The reference list should be no longer than one page",
        "The body must be 5 pages and the references 2",
        "Use fewer than 10 words from any one source", "Limit cited text to 50 words",
        "Text cited from sources must be under 40 words", "Include 200 words of text",
        "Pages must have at least 300 words", "Use pages 10 to 20 of the source",
        "Cite pages 5-7 of the report",
        "Use one citation style", "The paper is not limited to 5 pages", "Use 3 sources on 1 page",
        # another text has this length
        "In a 40-page report, the agency warns of tides.",
        "In a 40-page report, the agency warns of tides. Explain what towns can learn.",
        "Write an essay in the style of a 300-page novel",
        # numbers of what no text can show
        "Cite each source at least two times", "Revise the draft at least twice", "Maximum 3,000 characters",
        "Word count: 683",
        # about looks, handing in and the age of the sources
        "Use 12-point Times New Roman", "Double-spaced, Arial font, with 1-inch margins", "Submit by Friday",
        "Submit the paper as a Word document", "Include a title page", "Include page numbers",
        "Write in the third person",
        "Follow APA guidelines for the title page", "Use your own words",
        "Use scholarly sources, not websites",
        "Submit at least 2 hours before the deadline", "Use a mix of primary and secondary sources",
        "Scholarly sources are not required",
    ],
    "prohibition": [
        "Do not use Wikipedia", "Do not fabricate sources", "Do not exceed 250 words in the abstract",
        "Do not use first person",
        "Do not include a reference page", "Do not use more than 40 words from a source",
        "Do not write a 5-page paper about tides", "Plagiarism will not be tolerated",
    ],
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


@pytest.mark.parametrize("sentence", [
    "Submit one page of sources", "The reference page must be at least one page",
    "The body should be 5 pages and the bibliography 1 page",
    "The body must be 5 pages and the references 2 pages", "The title page is page 1",
    "Include page numbers from page 2", "Use no more than one source per page",
    "Use at least one source on each page", "Use at least two sources for each page",
    "Include at least one citation on each page", "Use 2 sources in each paper",
    "At least 2 citations from each source", "Use each source at least two times",
    "Cite each source at least 2 times", "Use at least 3 pages of each source",
    "Use up to 2 pages of citations", "Cite at least 3 of the 5 sources", "Use one font",
    "Your work must be your own", "The report should be 5 pages with 300 words on each page",
    "Each page should have about 300 words", "Keep each work to 300 words", "Write 2 papers of 5 pages each",
    "Write two essays, each at least 500 words", "Submit 3 papers",
    "The first page must be at least 200 words", "Double space all 5 pages",
    "Use no more than 2 citations from the same source", "Your response to each article should be 300 words",
    "Write a response of 300 words to each article", "Review 5 articles",
    "Reference pages 5 to 7 of the report", "References should not exceed one page",
    "The front page must not exceed 100 words", "Do not submit more than 2 times",
    "Do not include more than one source per citation", "Do not use more than 10 words from a source",
    "Do not use more than 40 words of a source without citation", "Citations must not exceed 10 words",
    "Follow one format", "Use words of no more than 10 letters",
])
def test_a_number_of_something_else_limits_nothing(sentence):
    """Each word of these could be in a rule for the whole paper. A reader that looks only at the words makes
    a paper of one page out of "References should not exceed one page"."""
    assert limits_of(AssignmentSpec(title="T", requirements=[sentence])) == []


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
    ("Tides shape harbours. Write a 5-page paper that explains how.", "pages ~5",
     {"positive": ["Tides shape harbours."], "length": ["Write a 5-page paper that explains how."]}),
    # what the paper is about is no rule
    ("Write a 5-page paper on the current crisis", "pages ~5",
     {"length": ["Write a 5-page paper on the current crisis"]}),
    ("The paper must be scholarly", "", {"unchecked": ["The paper must be scholarly"]}),
    # the second sentence is about what the first one names
    ("Write an abstract. Maximum 250 words.", "",
     {"positive": ["Write an abstract."], "unchecked": ["Maximum 250 words."]}),
    ("Each section must cite sources. It should be at least 300 words.", "",
     {"unchecked": ["Each section must cite sources.", "It should be at least 300 words."]}),
    ("The introduction names the problem. It should be one page of the paper.", "",
     {"unchecked": ["The introduction names the problem.", "It should be one page of the paper."]}),
    ("Your initial post should be at least 300 words. Replies should be at least 150 words.", "",
     {"unchecked": [
         "Your initial post should be at least 300 words.", "Replies should be at least 150 words."]}),
    ("Submit a one-page proposal first. Then write a 10-page paper on tides.", "pages ~10",
     {"length": ["Then write a 10-page paper on tides."],
      "unchecked": ["Submit a one-page proposal first."]}),
    # nothing to take out: the text stays as it is
    ("Discuss tides (e.g. in Fundy).  Compare two bays.", "",
     {"positive": ["Discuss tides (e.g. in Fundy).  Compare two bays."]}),
])
def test_the_rules_are_taken_out_of_a_longer_text(text, limits, expected):
    spec = AssignmentSpec(title="T", requirements=[text])

    assert (", ".join(map(_shown, limits_of(spec))), _sorted(text)) == (limits, expected)


@pytest.mark.parametrize("sentence", [
    "The paper must be 3 to 5 pages, double-spaced",
    "Use APA 7 format, double-spaced", "Write a 3-page paper with at least 4 sources on tides",
    "Write a 3-page, double-spaced paper on tides",
])
def test_a_rule_that_is_checked_only_in_part_is_named_too(sentence):
    found = _sorted(sentence)

    assert found.pop("unchecked") == [sentence] and list(found.values()) == [[sentence]]


THIS_YEAR = date.today().year


@pytest.mark.parametrize("sentence, low, since, until", [
    ("Use sources from the last five years", None, THIS_YEAR - 5, None),
    ("Do not use sources older than five years", None, THIS_YEAR - 5, None),
    ("Use at least 3 sources from the last 5 years", 3, THIS_YEAR - 5, None),
    ("Sources must be published between 2015 and 2020", None, 2015, 2020),
    ("Use at least 4 peer-reviewed sources published after 2018", 4, 2019, None),
    ("Use sources from 2020 or later", None, 2020, None),
])
def test_the_years_of_the_sources_are_read(sentence, low, since, until):
    limit, = stated_limits(sentence)

    assert (classify_requirement(sentence), limit.low, limit.since, limit.until) == ("sources", low, since, until)
    assert not says_more_than_it_checks(sentence)


@pytest.mark.parametrize("topic, subject", [
    ("Write a 5-page paper on the effects of tidal energy on fish. Use five peer-reviewed sources. Use APA 7.",
     "the effects of tidal energy on fish."),
    ("Use APA 7. Double-spaced.", ""),
    ("Tides\nand storms", "Tides\nand storms"),
    ("The history of tidal power", "The history of tidal power"),
])
def test_the_subject_is_what_remains_without_the_rules(topic, subject):
    assert subject_of(topic) == subject


def test_the_topic_can_hold_the_whole_assignment():
    """People paste it there. "Write a 1,500-word essay" gave a paper of 2,000 words."""
    spec = AssignmentSpec(topic="Write a 1,500-word essay about tides. Use at least five sources.",
                          requirements=["At least two sources must be peer-reviewed"])

    assert ", ".join(map(_shown, limits_of(spec))) == "words ~1500, sources 5-, sources 2- [peer-reviewed]"


@pytest.mark.parametrize("topic, rules, limits", [
    # at the top of an assignment this is the length of the whole text; the rule is quoted without the topic
    ("In 500-750 words, explain why restores fail.", ["500-750 words"], "words 500-750"),
    ("For this unit, write at least 500 words about tides. Name three bays.", ["at least 500 words"],
     "words 500-"),
    ("In 300 words or less, explain the tides.", ["300 words or less"], "words -300"),
    ("In no fewer than 500 and no more than 750 words, explain why restores fail.",
     ["no fewer than 500 and no more than 750 words"], "words 500-750"),
    ("Tides shape harbours. In 500 words, explain how.", ["500 words"], "words ~500"),
    ("Tides shape harbours. Write a 5-page paper that explains how.",
     ["Write a 5-page paper that explains how."], "pages ~5"),
    ("Explain the causes of the war in three to five pages.", ["three to five pages"], "pages 3-5"),
    # another sentence has the length, or none does
    ("Write a 5-page paper on tides. In 100 words, describe your job.",
     ["Write a 5-page paper on tides.", "In 100 words, describe your job."], "pages ~5"),
    ("In 100 words, describe tides. In 200 words, describe storms.",
     ["In 100 words, describe tides.", "In 200 words, describe storms."], ""),
    ("Write a paper on tides. In 100 words, describe your job.", ["In 100 words, describe your job."], ""),
    ("Write 200 words about each of the bays.", ["Write 200 words about each of the bays."], ""),
    ("Write 5 pages of notes on tides.", ["Write 5 pages of notes on tides."], ""),
    ("In 500 words, the author explains the tides.", ["In 500 words, the author explains the tides."], ""),
    ("The introduction must be at least 200 words.", ["The introduction must be at least 200 words."], ""),
    # no rule at all
    ("How I cut a 40-page policy to 2 pages", [], ""), ("Two sources of error in surveys", [], ""),
    ("The agency sent a 5-page report on tides.", [], ""),
])
def test_a_length_in_the_topic_is_followed_or_named(topic, rules, limits):
    spec = AssignmentSpec(topic=topic)

    followed, named = rules_of(spec), unchecked_in_the_topic(spec)
    assert ([*followed, *named], ", ".join(map(_shown, limits_of(spec)))) == (rules, limits)
    assert classify_requirements(rules).positive == []
