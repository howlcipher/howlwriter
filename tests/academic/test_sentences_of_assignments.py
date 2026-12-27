"""Rules about the writing are not looked for as content, and a length belongs to what it is said of.

"Avoid jargon", "Proofread your paper" and "Strong introduction and conclusion" held a paper back, because its
text does not have these words. And "Write an abstract. At most 250 words." in a pasted assignment gave the
whole paper 250 words.
"""

import itertools
from dataclasses import asdict

import pytest

from howlwriter.academic.assignment_words import FORM_WORDS, PAPER_WORDS
from howlwriter.academic.requirements import classify_requirements
from howlwriter.academic.spec import AssignmentSpec
from howlwriter.academic.stated_rules import content_of, limits_of, rules_of, unchecked_in_the_topic


def kinds_of(text):
    return {kind: found for kind, found in asdict(classify_requirements([text])).items() if found}


RULES = {
    "prohibition": [
        "Don't use Wikipedia", "Don\u2019t use bullet points.", "Do NOT use first person.", "Avoid jargon",
        "Avoid the use of first person", "Please avoid slang.", "Never use contractions", "No contractions",
        "No contractions, slang, or jargon.", "No AI-generated text", "Contractions are not allowed",
        "Contractions should be avoided", "First person is not acceptable.",
        "Wikipedia is not a credible source and may not be used.", "Wikipedia cannot be used as a source",
        "Blogs and Wikipedia are prohibited", "The use of ChatGPT is strictly forbidden",
        "You may not use AI tools", "You must never copy text from another paper",
        "Students may not work in groups", "Students are not permitted to use AI",
        "The paper must not contain spelling errors", "Your paper should not simply list facts",
        "It should not contain an abstract", "Late submissions will not be accepted",
        "Refrain from using slang", "Try not to use the passive voice", "Make sure that you do not use slang",
        "Under no circumstances may you copy text", "Style: avoid jargon and slang",
        "Do not just summarize the sources", "Plagiarism will result in a zero", "Do not name vendors",
        "Tables longer than a page are discouraged", "Do not include an abstract",
        "Do not use Wikipedia. Use your library instead.", "Students are not allowed to use slides",
        "You are not permitted to use slides", "Students are not to use slides",
        "Quotes should not be longer than two lines",
    ],
    "unchecked": [
        # tone, language, form
        "Use a formal academic tone", "Maintain an objective tone throughout.", "Be specific",
        "Write in active voice", "Use correct grammar and spelling", "Proofread your paper",
        "The paper must be free of spelling and grammar errors", "Use headings and subheadings",
        "Number all pages", "Put your name on the title page", "Left-align the text", "Single-spaced",
        "Use transitions between paragraphs", "Paraphrase instead of quoting", "Write for a general audience",
        "Write in English", "Define all acronyms on first use", "Use a 12 pt font such as Garamond",
        # handing in and grading
        "Submit as a PDF", "Papers must be uploaded to Canvas by noon on Friday.", "Work individually",
        "Graded on clarity and originality", "This assignment is worth 200 points.",
        "You may visit the writing center for help with your draft.", "Points: 50 points",
        # lines of a rubric
        "Strong introduction and conclusion", "The thesis is clear and defensible",
        "Main points are well supported with convincing evidence", "Ideas flow logically from start to finish",
        "Each paragraph has a topic sentence", "Very few errors in grammar and punctuation",
        "Sources are recent, relevant and well chosen", "Does the conclusion restate the thesis?",
        "Organization and structure", "Shows original thought and careful research",
        # what an instruction names is the paper
        "Explain your thesis in the first paragraph", "Support your argument with evidence",
        "The paper should discuss the topic in depth.", "Your essay should explain each quotation.",
        "The paper should present ideas in a logical order.", "Address every part of the assignment prompt.",
        "Answer all parts of the prompt.", "Respond to the question fully.",
        "Provide clear and direct answers to the prompt questions.",
        # one word that no list has, among twice as many of a paper
        "The abstract, the headings and the references follow the Vancouver format of the thesis",
        "The article you summarize and the paper you write must be on Blackboard",
        "The references follow the Vancouver format", "Title (5 points)",
    ],
    "style": ["Be concise", "Write clearly and concisely", "Do not repeat your arguments", "Avoid redundancy"],
    "citation": ["Each source must be cited", "Use in-text citations and a reference page"],
}

CONTENT = [
    # a "not" that is no rule for the author
    "Explain why backups do not replace archives", "Discuss how to avoid data loss",
    "Describe what happens when a restore does not finish", "Discuss a world without borders",
    "Explain why passwords are not allowed in log files", "Compare plans that work with plans that do not",
    "Discuss why students should not work at night", "What should a company never do after a breach?",
    "The paper should explain why backups do not replace archives", "Should unpaid internships be prohibited?",
    "Each attack chain must be consistent: a stage may not use a capability before another stage grants it",
    "The use of force is prohibited: assess the exceptions", "No country is safe from climate change",
    "Students should not use phones in class. Discuss.", "Ransoms should not be paid. Do you agree?",
    "The report must name the systems that may not be switched off",
    # words of a paper in a sentence about something else
    "Explain why active voice is easier to read", "Discuss the tone of the novel",
    "Describe how spelling errors affect trust", "Explain the page tables of an operating system",
    "Discuss the claim that work without breaks is healthy", "Discuss open source licenses",
    "Internet of Things", "Access points", "Use the STRIDE model", "Two sources of error in surveys",
    "The introduction must name the exploit", "Explain section 230", "Describe the requirements",
    "Is online learning as effective as in-person learning?", "Are printed books better than e-readers?",
    "Prompt injection", "Explain how prompt injection works", "Discuss the question of consent",
    # only general words, and still a request
    "The paper should discuss the problem and its importance.", "Your essay must explain the main problem.",
    "In your paper, describe the causes.", "Explain what plain language is",
    "Provide a brief overview of phishing", "What would a world without rules look like?",
    "Should students be allowed to choose their own teachers?", "Discuss.", "Do you agree?",
    "Analyze the paper trail", "Analyse the paper trail", "Summarise the paper trail",
    "You are to describe the paper trail", "You will describe the paper trail",
    "The paper needs to explain the leak", "The conclusion has to summarize the leak",
    "The conclusion must analyze the leak", "The introduction must be about the leak",
    "The paper must quote the treaty", "The paper is about the leak",
    "Phones are not allowed in class: summarize both views", "Drones are banned near airports: analyze why",
    "Phones are not allowed in class: you should discuss both views",
    "Explain Title IX", "Assess the claim that sources lie", "Compare open-source formats",
    "Include examples of failed restores", "Include a section on phishing", "A brief summary of the breach",
    # a part that a paper names if it has it, and what HowlWriter does not write
    "Include an abstract", "Include an introduction and a conclusion", "Follow the APA 6 format",
    # more unknown words than words of a paper
    "The paper must cover tides", "The paper industry", "The abstract and the introduction must name the exploit",
    "The title and the abstract must be about tides", "The title and the abstract are about tides",
    "The title and the abstract have to name the exploit", "The title and the abstract must quote Homer",
    "The title and the abstract must summarize tides",
    "Discuss the claim that work without breaks is not acceptable",
    "Include an introduction and a conclusion about ransomware", "Can software grade essays and papers fairly?",
]


@pytest.mark.parametrize("kind, sentence", [
    (kind, sentence) for kind, sentences in RULES.items() for sentence in sentences])
def test_a_rule_about_the_writing_is_no_content(kind, sentence):
    assert kinds_of(sentence) == {kind: [sentence]}


@pytest.mark.parametrize("sentence", CONTENT)
def test_content_is_looked_for(sentence):
    assert kinds_of(sentence) == {"positive": [sentence]}


@pytest.mark.parametrize("text, expected", [
    ("Discuss the risks, but do not name vendors.",
     {"positive": ["Discuss the risks"], "prohibition": ["do not name vendors."]}),
    ("Explain phishing; avoid jargon.", {"positive": ["Explain phishing"], "prohibition": ["avoid jargon."]}),
    ("Describe the attack and do not name the victim",
     {"positive": ["Describe the attack"], "prohibition": ["do not name the victim"]}),
    ("Explain tides, but don't use slang", {"positive": ["Explain tides"], "prohibition": ["don't use slang"]}),
    ("Explain tides, but don\u2019t use slang",
     {"positive": ["Explain tides"], "prohibition": ["don\u2019t use slang"]}),
    ("Explain why tides vary, and don't use bullet points",
     {"positive": ["Explain why tides vary"], "prohibition": ["don't use bullet points"]}),
    ("Do not name vendors. Explain phishing. Never use slang.",
     {"positive": ["Explain phishing."], "prohibition": ["Do not name vendors.", "Never use slang."]}),
    # here the second half belongs to the content
    ("Explain why teams test backups and do not test restores",
     {"positive": ["Explain why teams test backups and do not test restores"]}),
    ("Explain phishing. Proofread your paper. Compare two filters.",
     {"positive": ["Explain phishing. Compare two filters."], "unchecked": ["Proofread your paper."]}),
    # the content is looked for, and what nothing checks is named
    *((text, {"positive": [text], "unchecked": [text]}) for text in (
        "Explain phishing in your own words", "Describe two attacks with at least two examples",
        "Describe three causes in two pages", "Discuss phishing using a formal tone",
        "Describe each tool in a brief paragraph")),
])
def test_only_the_content_of_a_text_is_looked_for(text, expected):
    assert kinds_of(text) == expected


@pytest.mark.parametrize("text, content", [
    ("Explain how tides work", "how tides work"), ("Describe phishing.", "phishing."),
    ("You should discuss the moon", "the moon"), ("Include a section on phishing", "phishing"),
    ("A brief summary of the breach", "the breach"), ("2) Explain TLS (10 points)", "TLS"),
    ("Explain tides in your own words", "tides"), ("Explain tides by using two examples", "tides"),
    ("Explain tides in northern harbours", "tides in northern harbours"),
    ("Tides and harbours", "Tides and harbours"), ("Discuss", "Discuss"),
    ("You must analyze tides", "tides"), ("You are to summarize the breach", "the breach"),
    ("The paper needs to explain tides", "tides"), ("Include an overview of the breach", "the breach"),
    ("Explain tides without quoting", "tides"),
])
def test_neither_the_instruction_nor_the_manner_is_content(text, content):
    """Every paper that lacks the word "describe" missed "Describe phishing"."""
    assert content_of(text) == content


@pytest.mark.parametrize("mark, worth", [
    ("2) ", ""), ("(b) ", ""), ("iv. ", ""), ("- ", ""), ("\u2022 ", ""), ("3.1 ", ""), ("[ ] ", ""),
    ("Part 1: ", ""), ("Question 2 - ", ""), ("Step 3. ", ""), ("", " (10 points)"), ("", " [5%]"),
    ("**", "**"),
])
@pytest.mark.parametrize("kind, sentence", [
    ("positive", "Explain tides"), ("prohibition", "Avoid jargon"), ("unchecked", "Proofread your paper"),
    ("citation", "Cite all sources"), ("length", "At least 1500 words"),
])
def test_the_number_in_a_list_changes_nothing(mark, worth, kind, sentence):
    text = f"{mark}{sentence}{worth}"

    assert kinds_of(text) == {kind: [text]}


def test_the_lines_of_a_list_are_told_apart():
    text = "1. Explain tides (e.g. in Fundy). Compare two bays.\n2. Avoid jargon\n- Proofread your paper"

    assert kinds_of(text) == {
        "positive": ["1. Explain tides (e.g. in Fundy). Compare two bays."],
        "prohibition": ["2. Avoid jargon"], "unchecked": ["- Proofread your paper"]}


@pytest.mark.parametrize("text, expected", [
    # one rule, although a full stop is in it
    ("Min. 1500 words", {"length": ["Min. 1500 words"]}),
    ("Include an abstract (max. 250 words).", {"unchecked": ["Include an abstract (max. 250 words)."]}),
    # "instead" belongs to what is forbidden, but not every sentence with it does
    ("Number all pages. Submit a PDF instead.",
     {"unchecked": ["Number all pages.", "Submit a PDF instead."]}),
    ("Do not write about storms. Discuss tides instead.",
     {"positive": ["Discuss tides instead."], "prohibition": ["Do not write about storms."]}),
    ("Do not write 5 pages. Write at least 1500 words instead.",
     {"length": ["Write at least 1500 words instead."], "prohibition": ["Do not write 5 pages."]}),
    ("Explain tides. Use APA 7.", {"positive": ["Explain tides."], "citation": ["Use APA 7."]}),
    # a number without a sentence is not lost
    ("Explain tides. 2.", {"positive": ["Explain tides. 2."]}),
    ("Avoid jargon. 2.", {"positive": ["2."], "prohibition": ["Avoid jargon."]}),
])
def test_a_text_is_split_between_its_rules(text, expected):
    assert kinds_of(text) == expected


def test_the_words_of_the_author_are_never_rules():
    claim = "Assert and support the author's claim: Plans fail. The paper must be 5 pages. Avoid jargon."

    assert kinds_of(claim) == {"positive": [claim]}
    assert limits_of(AssignmentSpec(topic="Harbours", requirements=[claim])) == []


def test_the_word_lists_have_the_forms_of_a_word():
    forms = "studies revised revising planned skipping clearly possibly fully basically classes theses".split()

    assert [form for form in forms if form not in FORM_WORDS] == []
    assert {"essays", "bibliographies", "proofreading"} <= PAPER_WORDS <= FORM_WORDS
    assert not {"risk", "recommendation", "phishing", "system"} & FORM_WORDS


#: A topic, the length that limits the paper, and what the report names because nothing uses it.
WHOSE_LENGTH = [
    # of a part of the paper
    ("Explain tides. Write an abstract. At most 250 words.", "", ["At most 250 words."]),
    ("Explain tides. Include a summary. It must not exceed 200 words.", "",
     ["It must not exceed 200 words.", "Include a summary."]),
    ("Explain tides. Each section must cite sources. It should be at least 300 words.", "",
     ["It should be at least 300 words.", "Each section must cite sources."]),
    ("Explain tides. Include a section on the moon. At most 300 words.", "", ["At most 300 words."]),
    ("Explain tides. In the introduction, name the problem. At most 200 words.", "", ["At most 200 words."]),
    ("Explain tides. Keep paragraphs short. At most 150 words.", "",
     ["At most 150 words.", "Keep paragraphs short."]),
    ("Explain tides. For the abstract, use plain language. At most 250 words.", "",
     ["At most 250 words.", "For the abstract, use plain language."]),
    ("Explain tides. Include a discussion of the second chapter of the book. At most 300 words.", "",
     ["At most 300 words."]),
    # another rule stands between the part and its length
    ("Explain tides. Write an abstract. Use a formal tone. At most 250 words.", "",
     ["At most 250 words.", "Use a formal tone."]),
    ("Explain tides. Write an abstract. It must cite 2 sources. At most 250 words.", "",
     ["It must cite 2 sources.", "At most 250 words."]),
    # no part is that long, or only one of two
    ("Explain tides. Write an abstract. At least 1500 words.", "words 1500-", []),
    ("Explain tides. Write an abstract. At most 3 pages.", "pages -3", []),
    ("Explain tides. Write an abstract. At most 500 words.", "", ["At most 500 words."]),
    ("Explain tides. The title needs to be short.", "", ["The title needs to be short."]),
    ("Analyze the tides (500 words).", "", ["Analyze the tides (500 words)."]),
    ("You must summarize the tides (500 words).", "", ["You must summarize the tides (500 words)."]),
    ("Write about tides (500 words).", "", ["Write about tides (500 words)."]),
    ("Explain tides. In 500 words, describe storms.", "", ["In 500 words, describe storms."]),
    ("Explain tides. Write an abstract. At most 510 words.", "words -510", []),
    ("Explain tides. Use headings. At least 300 words.", "words 300-", ["Use headings."]),
    ("Explain tides. Include an introduction and a conclusion. At least 800 words.", "words 800-", []),
    # the length of the part is known now, or the sentence names the paper
    ("Explain tides. Write an abstract. At most 250 words. At least 900 words.", "words 900-",
     ["At most 250 words."]),
    ("Explain tides. Write an abstract. At most 250 words. At most 400 words.", "words -400",
     ["At most 250 words."]),
    ("Explain tides. Write an abstract. The paper must be 900 words.", "words ~900", []),
    ("Explain tides. The paper must be 900 words. It must cite 3 articles.", "words ~900, sources 3-", []),
    ("Explain tides. Write an abstract. At most 900 words in total.", "words -900", []),
    # what is explained is no part of the paper
    ("Summarize chapter 3. At most 500 words.", "words -500", []),
    ("Write a summary of chapter 3. At most 500 words.", "words -500", ["Write a summary of chapter 3."]),
    ("Explain the introduction of the euro. At most 800 words.", "words -800", []),
    # one of several questions
    ("Describe each attack. At most 200 words.", "", ["At most 200 words."]),
    ("Explain tides. At most 200 words. Explain storms. At most 300 words.", "",
     ["At most 200 words.", "At most 300 words."]),
    ("In 500 words, explain tides. Explain storms. At most 300 words.", "",
     ["At most 300 words.", "In 500 words, explain tides."]),
    ("Explain tides (500 words).", "", ["Explain tides (500 words)."]),
    ("Write a 5-page paper on tides. Explain storms. At most 200 words.", "pages ~5", ["At most 200 words."]),
    # of the paper
    ("Explain tides. It must be at least 1500 words.", "words 1500-", []),
    ("Explain tides. This paper must be 5 pages.", "pages ~5", []),
    ("Explain tides. At least 1500 words. At most 6 pages.", "words 1500-, pages -6", []),
    ("Explain tides. At least 1500 words. Discuss the costs.", "words 1500-", []),
    ("Explain tides. Length: 8-10 double-spaced pages.", "pages 8-10", []),
    ("Explain tides. Do not use slang. At most 900 words.", "words -900", []),
]


def shown(limits):
    return ", ".join(f"{limit.unit} " + (f"~{limit.low:g}" if limit.is_aim else "-".join(
        "" if number is None else f"{number:g}" for number in (limit.low, limit.high))) for limit in limits)


@pytest.mark.parametrize("topic, limits, named", WHOSE_LENGTH)
def test_a_length_belongs_to_what_it_is_said_of(topic, limits, named):
    """The abstract's 250 words were those of the paper, and an assignment with its own length was refused."""
    spec = AssignmentSpec(topic=topic)

    assert (shown(limits_of(spec)), unchecked_in_the_topic(spec)) == (limits, named)


@pytest.mark.parametrize("text, limits, expected", [
    # each sentence is sorted for itself, and a length after content can be that of one question of several
    ("Explain tides. At least 1500 words.", "",
     {"positive": ["Explain tides."], "unchecked": ["At least 1500 words."]}),
    ("Explain tides. It must cite 3 articles.", "",
     {"positive": ["Explain tides."], "unchecked": ["It must cite 3 articles."]}),
    ("Explain tides. The paper must cite 3 articles.", "sources 3-",
     {"positive": ["Explain tides."], "sources": ["The paper must cite 3 articles."]}),
    ("Do not name vendors. At least 1500 words.", "words 1500-",
     {"length": ["At least 1500 words."], "prohibition": ["Do not name vendors."]}),
    ("Use headings. Use at least 5 sources.", "sources 5-",
     {"sources": ["Use at least 5 sources."], "unchecked": ["Use headings."]}),
    ("Proofread your paper. It must cite 3 articles.", "sources 3-",
     {"sources": ["It must cite 3 articles."], "unchecked": ["Proofread your paper."]}),
    ("The introduction must be strong. It must cite 3 articles.", "",
     {"unchecked": ["The introduction must be strong.", "It must cite 3 articles."]}),
])
def test_a_length_among_requirements_belongs_to_what_it_is_said_of(text, limits, expected):
    spec = AssignmentSpec(topic="Harbours", requirements=[text])

    assert (shown(limits_of(spec)), kinds_of(text)) == (limits, expected)


def test_the_report_counts_the_limits_that_are_used_and_names_every_other_sentence():
    """It counted "At least 1500 words" as kept without looking at the length."""
    first = ["Explain tides.", "Write an abstract.", "Each section must be clear.", "Use a formal tone.",
             "Do not name vendors.", "Cite your sources.", "Provide a summary.", "Proofread your paper."]
    second = ["At least 1500 words.", "It should be at least 300 words.", "The paper must be 5 pages.",
              "Use at least 5 sources.", "It must cite 3 articles.", "In 500 words, explain how."]
    wrong = []
    for text in map(" ".join, itertools.product(first, first, second)):
        kinds = classify_requirements([text])
        used = {limit.text for limit in limits_of(AssignmentSpec(topic="Harbours", requirements=[text]))}
        said = " ".join(itertools.chain(*asdict(kinds).values()))
        if used != {*kinds.length, *kinds.sources} or any(one not in said for one in first + second if one in text):
            wrong.append(text)

    assert wrong == []


def test_the_report_names_what_a_topic_tells_the_author():
    told = ["Use a formal tone.", "Proofread your paper.", "Papers are due on Friday.", "Number all pages.",
            "The thesis must be clear."]
    topic = " ".join(["Paper assignment", "Explain tides.", *told, "Does it have a title?", "Good grammar."])

    assert unchecked_in_the_topic(AssignmentSpec(topic=topic)) == told
    assert unchecked_in_the_topic(AssignmentSpec(topic=f"{topic} Write in English.")) == [
        '6 sentences of the topic about form, language or grading, such as "Use a formal tone."']


@pytest.mark.parametrize("topic, rules", [
    # these are topics, although a rule could have the same words
    ("Plagiarism", []), ("How to write an essay", []), ("Should essays be graded?", []),
    ("Students should not use phones in class. Discuss.", []),
    ("Explain tides. Do not name vendors. Do not invent CVE numbers.",
     ["Do not name vendors.", "Do not invent CVE numbers."]),
    ("Explain tides. Use APA 7. Include page numbers.", ["Use APA 7."]), ("Study 3", []),
    ("Explain tides. It must cite 3 articles. Follow APA format.",
     ["It must cite 3 articles.", "Follow APA format."]),
])
def test_the_rules_in_a_topic(topic, rules):
    assert rules_of(AssignmentSpec(topic=topic, requirements=["Explain storms"])) == [*rules, "Explain storms"]
