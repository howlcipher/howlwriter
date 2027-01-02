"""Every paper that is not ready says why: which check holds it back, and what that check found.

A paper whose consistency review failed, that left out a requirement or cited none of its sources was
once "NEEDS_REVIEW" and nothing else.
"""

from datetime import date
import textwrap

import pytest

from howlwriter.academic.pipeline import run_academic_pipeline
from howlwriter.citations.verification import CanonicalAuthor, CanonicalRecord
from howlwriter.domain.outline import load_outline
from howlwriter.domain.report import Reason, WritingReport
from howlwriter.domain.source import FreshnessStatus, Source, SourceAuthority, SourceFreshness, SourceType
from howlwriter.research.integrity import SourceIntegrityFinding, SourceIntegrityReport

TEXT = "A plan that nobody tried out is a guess (Lee, 2024)."
RESULT = "Of 90 plans that the teams rehearsed last year, 40 failed at the first attempt"
PASSED = "verdict: PASS"
LONG = (
    "Teams that rehearse a restore every month learn which backups are complete, which credentials have "
    "expired, how long the work takes, where the written instructions lead astray and who has to be called "
    "when the first attempt fails (Lee, 2024).")


class Records:
    """An authority that knows the source under the given author."""

    name = "publisher"

    def __init__(self, author="Lee"):
        self.author = author

    def fetch(self, source):
        return CanonicalRecord("publisher", title=source.title, year=2024, authors=[
            CanonicalAuthor(family=self.author, given="Ana")])


class Links:
    """The check of the links, with the given severity for every source."""

    def __init__(self, severity="PASS"):
        self.severity = severity

    def verify_all(self, sources):
        return SourceIntegrityReport([
            SourceIntegrityFinding(source.id, source.title, "", "BROKEN", "UNKNOWN", "DIRECT", self.severity,
                                   diagnostics=["URL returned HTTP status 404."])
            for source in sources], "BLOCKED" if self.severity == "BLOCKING" else "NEEDS_REVIEW")


CHECKED = {"verify_sources": True, "citation_providers": [Records()], "integrity_verifier": Links()}


def paper(model, text=TEXT, edited=None, added="[]", meaning=PASSED, consistency=PASSED, freshness=None,
          read="A plan that nobody tried out is a guess.", about=None, more=(), options=None, without="",
          claims=None, statements=None,
          **spec):
    def block(name, body):
        body = textwrap.indent(body, "  ")
        return f"```yaml\n{name}: |\n{body}\nadded_claims: {added}\nchanges_made: []\n```"

    model(writer=block("body_markdown", text), humanizer=block("resulting_text", edited or text),
          final_reviewer=[meaning, consistency], without=without,
          **({} if claims is None else {"claim_review": claims}),
          **({} if statements is None else {"statement_review": statements}))
    source = Source("S001", "Restores in practice", ["Lee, Ana"], publication_date=date(2024, 5, 1),
                    retrieved_text=read, freshness=freshness or SourceFreshness(),
                    **(about or {"doi": "10.5555/restores"}))
    words = len(text.split())
    return run_academic_pipeline(
        {"topic": "Restores", "target_words": words, "word_tolerance_percent": 50,
         "source_requirements": {"minimum_sources": 1}, **spec},
        existing_sources=[source, *more], max_length_retries=0, **(options or {})).report


FAILED = "```yaml\nverdict: FAIL\n{0}:\n  - kind: {1}\n    severity: blocker\n    description: {2}\n```"

CASES = {
    "too short": (
        {"target_words": 60},
        {"The length is outside the limits": "Body word count (11) is below the minimum allowed"}),
    "a topic is missing": (
        {"outline": ["Encryption of tapes"]},
        {"Topics of the outline are missing": "Encryption of tapes"}),
    "a requirement is missing": (
        {"requirements": ["Explain the encryption of backup tapes"]},
        {"Requirements are not covered": "Explain the encryption of backup tapes"}),
    "a point of the author is missing": (
        {"options": {"outline": load_outline({"topic": "Restores", "nodes": [
            {"kind": "claim", "text": "Encrypted tapes need their keys in another building"}]})}},
        {"The text does not follow the outline": "missing: Encrypted tapes need their keys",
         "Topics of the outline are missing": "Encrypted tapes need their keys",
         "Requirements are not covered": "Encrypted tapes need their keys"}),
    "no source is cited": (
        {"text": "A plan that nobody tried out is a guess."},
        {"Too few sources are cited": "Cited: 0. Required: 1. Collected: 1."}),
    "a citation without a source": (
        {"text": "A plan that nobody tried out is a guess (Lee, 2024; Kim, 2021)."},
        {"Citations fit none of the collected sources": "Kim, 2021"}),
    "a citation of another year": (
        {"text": "A plan that nobody tried out is a guess (Lee, 2024; Lee, 2019)."},
        {"Citations fit none of the collected sources":
         "Lee, 2019: S001 fits except for the year, which is 2024"}),
    "the edit lost a citation": (
        {"text": f"{TEXT} {LONG}", "edited": f"{TEXT} {LONG.replace(' (Lee, 2024)', '')}",
         "read": f"{TEXT} {LONG}"},
        {"Citations changed in the edit or do not fit the reference list":
         'its citation was dropped: "Teams that rehearse a restore',
         "The meaning may have changed": 'The citation "(Lee, 2024)" was dropped. In: "Teams that rehearse a restore'}),
    "a reviewer does not find the claim in the source": (
        {"claims": '[{"id": "claim-001",'
                   ' "answer": "not_stated", "quote": "", "reason": "it speaks of tapes"}]'},
        {"Claims without support in the sources": "does not carry this claim: it speaks of tapes"}),
    "a reviewer finds only a part of the claim": (
        {"claims": '[{"id": "claim-001",'
                   ' "answer": "partly", "quote": "", "reason": "only for tapes"}]'},
        {"Claims that the sources carry only in part": "does not carry this claim: only for tapes"}),
    "the review of the claims cannot be read": (
        {"claims": "I looked at everything."},
        {"Claims that no reviewer compared with their source": "1 claims passed the rules only."}),
    "nobody confirms the source": (
        {"options": {**CHECKED, "citation_providers": []}},
        {"Records do not confirm the cited works": "in practice: No authoritative record was retrieved."}),
    "the record names another author": (
        {"options": {**CHECKED, "citation_providers": [Records("Kim")]}},
        {"Records do not confirm the cited works": "in practice: Author list differs from publisher"}),
    "a claim without support": (
        {"text": f"{TEXT} Of 90 plans, 40 failed."},
        {"Claims without support in the sources": "Of 90 plans, 40 failed."}),
    "the writer added a fact": (
        {"added": '[{claim: "Half of all restores fail.", basis: "general knowledge"}]'},
        {"The writer added facts without a source": "Half of all restores fail. (general knowledge)"}),
    "a quotation is in no source": (
        {"text": f'{TEXT} Lee calls it "a hope with a nice cover page" there.'},
        {"Quotations are in none of the sources": '"a hope with a nice cover page'}),
    "an identifier is in no source": (
        {"text": f"{TEXT} See CVE-2024-4725."},
        {"Exact details are in none of the sources": "CVE-2024-4725",
         "Claims without support in the sources": "See CVE-2024-4725."}),
    "an old version supports a claim on the new one": (
        {"text": "MITRE ATT&CK v19.2 sorts the techniques into fourteen tactics (Lee, 2024).",
         "read": "MITRE ATT&CK v15 sorts the techniques into fourteen tactics.",
         "freshness": SourceFreshness(source_version="v15", freshness_status=FreshnessStatus.SUPERSEDED,
                                      superseded_by="v19.2", authority_family="MITRE ATT&CK")},
        {"Sources may be out of date for what they support":
         "for MITRE ATT&CK. \"MITRE ATT&CK v19.2 sorts the techniques",
         "Claims without support in the sources": "Version mismatch with Restores in practice"}),
    "a link is broken": (
        {"options": {**CHECKED, "integrity_verifier": Links("BLOCKING")}},
        {"Sources could not be confirmed": "Restores in practice: URL returned HTTP status 404."}),
    "the edit changed the meaning": (
        {"meaning": FAILED.format("differences", "FACT_CHANGED", "The guess became a fact.")},
        {"The meaning may have changed": "The guess became a fact."}),
    "the edit changed a number": (
        {"text": f"{RESULT} (Lee, 2024).", "edited": f"{RESULT.replace('90', '60')} (Lee, 2024).",
         "read": RESULT},
        {"The meaning may have changed": '"90" appeared 1x in the original vs 0x'}),
    "the reviewer is not sure": (
        {"meaning": FAILED.format("differences", "UNCERTAIN", "The guess sounds firmer.")
         .replace("FAIL", "PASS_WITH_WARNINGS").replace("blocker", "warning")},
        {"The meaning may have changed": "The guess sounds firmer."}),
    "no model checked the edit": (
        {"edited": TEXT.replace("that nobody", "nobody"), "without": "final_reviewer"},
        {"No second model checked what a model changed": "--review-provider"}),
    "the text contradicts itself": (
        {"consistency": FAILED.format("findings", "LABEL_MISMATCH", "Step two comes before step one.")},
        {"The review of the consistency did not pass": "Step two comes before step one."}),
    "a working note": (
        {"text": f"{TEXT} It costs money [citation needed]."},
        {"Working notes are left in the text": "It costs money [citation needed]."}),
    "a post with a headline": (
        {"text": f"## Response\n\n{TEXT}", "genre": "academic_discussion"},
        {"The text does not fit its kind": "heading"}),
    "an answer to a post that is not there": (
        {"genre": "academic_peer_reply"},
        {"The reply does not rest on the post it answers": "post"}),
    "the same again and again": (
        {"text": f"{LONG}\n\nIndeed: {LONG}\n\nIn short: {LONG}", "read": LONG},
        {"The text repeats itself": '"Indeed: Teams that rehearse'}),
    "a banned word": (
        {"text": f"{TEXT[:-1]} that we delve into."},
        {"Banned words are left in the text": "delve"}),
}


BLOCKED = {
    "the record names another author", "an old version supports a claim on the new one", "a link is broken"}


@pytest.mark.parametrize("problem", CASES)
def test_a_paper_that_is_held_back_says_why(model, problem):
    given, expected = CASES[problem]
    report = paper(model, **given)

    assert report.status == ("BLOCKED" if problem in BLOCKED else "NEEDS_REVIEW")
    found = {reason.title: " | ".join(reason.findings) for reason in report.reasons}
    assert found.keys() == expected.keys()
    assert [title for title, finding in expected.items() if finding not in found[title]] == [], found
    shown = report.render_text().partition("STATUS: ")[2]
    assert [title for title in expected if title not in shown] == []


def test_a_paper_without_a_problem_is_ready(model):
    report = paper(model, options=CHECKED)

    assert (report.status, report.reasons) == ("READY", [])
    assert report.render_text().endswith("STATUS: READY")


def test_an_edit_that_changed_nothing_needs_no_reviewer(model):
    assert paper(model, options=CHECKED, without="final_reviewer").reasons == []


@pytest.mark.parametrize("without, is_said", [("", False), ("final_reviewer", True)])
def test_the_report_says_when_only_rules_compared_the_claims(model, without, is_said):
    said = [w for w in paper(model, without=without).warnings if w.startswith("Only fixed rules compared")]
    assert bool(said) is is_said


def test_a_remark_that_holds_nothing_back_is_shown_too(model):
    """The remarks of a consistency review that passed were a count, and nobody saw them."""
    remark = "Step two comes before step one."
    report = paper(model, consistency=FAILED.format("findings", "LABEL_MISMATCH", remark)
                   .replace("FAIL", "PASS_WITH_WARNINGS").replace("blocker", "warning"))

    assert (report.status, report.reasons) == ("READY", [])
    assert remark in report.render_text()


def test_no_reason_is_cut_off():
    findings = [f"Claim {number} has no source." for number in range(30)]
    shown = WritingReport(reasons=[Reason("OTHER", "Claims", findings)]).render_text()

    assert [finding for finding in findings if finding not in shown] == []


def test_the_report_names_a_finding_once(model):
    finding = "The guess became a fact."
    shown = paper(model, meaning=FAILED.format("differences", "FACT_CHANGED", finding)).render_text()

    assert shown.count(finding) == 1


SCHOLARLY_ONLY = {"source_requirements": {"minimum_sources": 1, "scholarly_or_authoritative": True}}
BLOG = {"url": "https://blog.example/restores", "source_type": SourceType.WEBSITE}


@pytest.mark.parametrize("about, finding", [
    (BLOG, "HowlWriter cannot tell what kind of source it is."),
    ({"source_type": SourceType.NEWS_ARTICLE}, "a news article"),
    ({"source_type": SourceType.REPORT}, "a report of a company"),
    ({"source_type": SourceType.BOOK}, "a book or a commentary"),
    ({**BLOG, "authority": SourceAuthority.COMMUNITY}, "a private blog"),
])
def test_an_assignment_can_ask_for_scholarly_or_authoritative_sources(model, about, finding):
    """A paper that cited a private blog was READY all the same."""
    report = paper(model, about=about, **SCHOLARLY_ONLY)

    reason, = report.reasons
    assert (report.status, reason.title) == (
        "NEEDS_REVIEW", "Cited sources may not be scholarly or authoritative")
    named, how_to_settle = reason.findings
    assert named.startswith("Restores in practice: ") and finding in named
    assert "`authority` in the sources file" in how_to_settle


@pytest.mark.parametrize("given", [
    {"about": BLOG},
    {**SCHOLARLY_ONLY},
    {**SCHOLARLY_ONLY, "about": {"url": "https://csrc.nist.gov/pubs/1"}},
    {**SCHOLARLY_ONLY, "about": {**BLOG, "authority": SourceAuthority.STANDARD}},
    {**SCHOLARLY_ONLY, "about": {"origin": "assignment_materials"}},
    {**SCHOLARLY_ONLY, "more": [Source("S002", "Tapes", ["Kim, Bo"], url="https://blog.example/tapes")]},
], ids=["nobody asked", "a study", "a standard", "the author says so", "it came with the assignment",
        "a blog that is not cited"])
def test_what_an_assignment_allows_is_ready(model, given):
    report = paper(model, **given)

    assert (report.status, report.reasons) == ("READY", [])


def rule(sentence, **more):
    return {"requirements": [sentence], **more}


ARXIV = {"url": "https://arxiv.org/abs/2401.1", "source_type": SourceType.WEBSITE}
TWO = {"text": "A plan that nobody tried out is a guess (Kim, 2024; Lee, 2024).",
       "more": [Source("S002", "Tapes", ["Kim, Bo"], publication_date=date(2024, 1, 1), doi="10.5555/tapes")]}


@pytest.mark.parametrize("given, title, findings", [
    (rule("Cite at least five sources"), "Too few sources are cited",
     ["Cited: 1. Required: 5. Collected: 1.",
      'The assignment says: "Cite at least five sources" (cited: 1)']),
    (rule("Use at least one peer-reviewed source", about=ARXIV),
     "The sources may not be what the assignment asks for",
     ["(cited and peer-reviewed: 0)", "Restores in practice: HowlWriter takes it for a preprint."]),
    (rule("Use only scholarly sources", about={"source_type": SourceType.NEWS_ARTICLE}),
     "The sources may not be what the assignment asks for",
     ['"Use only scholarly sources"', "Restores in practice: HowlWriter takes it for a news article."]),
    (rule("Use sources published before 2015"), "The sources may not be what the assignment asks for",
     ['"Use sources published before 2015"', "Restores in practice: it is from 2024."]),
    (rule("Include at least 3 in-text citations"), "The sources may not be what the assignment asks for",
     ["(citations in the text: 1)"]),
    (rule("Use no more than one source", **TWO), "The sources may not be what the assignment asks for",
     ["(cited: 2)"]),
    (rule("Write 5 to 20 words with at least 2 sources"), "Too few sources are cited", ["(cited: 1)"]),
    (rule("At least 14 words", target_words=16), "The length is outside the limits",
     ["below the minimum allowed (14 words", 'About the length the assignment says: "At least 14 words"']),
    (rule("Write at most 8 words", target_words=8), "The length is outside the limits",
     ["exceeds the hard maximum (8 words", '"Write at most 8 words"']),
    (rule("Include an APA 7 reference page", text="A plan that nobody tried out is a guess.",
          source_requirements={"minimum_sources": 0}),
     "Requirements are not covered", ["Include an APA 7 reference page"]),
])
def test_a_rule_in_a_sentence_holds_a_paper_back_that_breaks_it(model, given, title, findings):
    """All of these papers were READY, or held back by a rule that they kept."""
    report = paper(model, **given)

    [reason] = report.reasons
    assert (report.status, reason.title) == ("NEEDS_REVIEW", title)
    said = " | ".join(reason.findings)
    assert [finding for finding in findings if finding not in said] == [], said


KEPT = {
    "Citation Rules": ["Include an APA 7 reference page", "Support factual claims with citations"],
    "Source Requirements": ["Cite at least one source", "Use only peer-reviewed sources"],
    "Length Requirements": ["The paper must be 10 to 20 words", "At least 5 words and 1 source"],
    "Prohibitions": ["Do not fabricate sources"],
}


@pytest.mark.parametrize("label", KEPT)
def test_a_paper_that_keeps_the_rules_is_ready_and_the_report_counts_them(model, label):
    """No paper could keep "Include an APA 7 reference page", because its text does not use these words."""
    report = paper(model, requirements=KEPT[label])

    assert (report.status, report.reasons, report.unchecked_requirements) == ("READY", [], [])
    count = len(KEPT[label])
    assert f"  {label + ':':<21}{count}/{count} passed" in report.render_text()


def test_the_report_counts_a_broken_rule_as_broken(model):
    shown = paper(model, requirements=[
        "Cite at least five sources", "Use only peer-reviewed sources", "Include at least 5 citations",
        "Write 5 to 20 words", "Write 5 to 20 words with at least 2 sources"]).render_text()

    assert "Source Requirements: 1/3 passed" in shown and "Length Requirements: 1/2 passed" in shown
    assert "Minimum Required:    5" in shown


def test_rules_that_nothing_checks_are_named_and_hold_nothing_back(model):
    rules = ["Do not use Wikipedia", "The introduction must be at least 200 words",
             "Use 12-point Times New Roman", "Write in the third person"]
    report = paper(model, requirements=rules)

    assert (report.status, report.reasons, report.unchecked_requirements) == ("READY", [], rules)
    assert [f"\n  - {text}\n" in report.render_text() for text in rules] == [True] * 4


RUBRIC = [
    "Avoid jargon", "Contractions are not allowed", "Use a formal academic tone", "Proofread your paper",
    "Strong introduction and conclusion", "The thesis is clear and defensible", "Submit as a PDF"]


def test_ordinary_rules_of_a_rubric_do_not_hold_a_paper_back(model):
    """No text of a paper says "jargon", so "Avoid jargon" was missing in every one."""
    report = paper(model, requirements=[*RUBRIC, "Explain why plans that nobody tried are guesses"])

    assert (report.status, report.reasons, report.unchecked_requirements) == ("READY", [], RUBRIC)


def test_missing_content_next_to_such_rules_still_holds_a_paper_back(model):
    report = paper(model, requirements=["Avoid jargon. Explain the encryption of backup tapes."])

    [reason] = report.reasons
    assert (report.status, reason.title) == ("NEEDS_REVIEW", "Requirements are not covered")
    assert "Explain the encryption of backup tapes." in " ".join(reason.findings)
    assert "jargon" not in " ".join(reason.findings)
    assert report.unchecked_requirements == ["Avoid jargon."]


@pytest.mark.parametrize("more, target", [
    ("Write an abstract. At most 8 words.", 11),  # refused: "its length is set to 11 words"
    ("Each paragraph must be clear. It must not exceed 5 words.", 11),
    ("Write an abstract. At most 8 words. At most 20 words in total.", None),
])
def test_the_length_of_a_part_in_a_pasted_assignment_does_not_limit_the_paper(model, more, target):
    settings = {"target_words": target} if target else {}
    report = paper(model, topic=f"Explain why restores fail. {more}", **settings)

    assert (report.status, report.reasons) == ("READY", [])
    part = "At most 8 words." if "abstract" in more else "It must not exceed 5 words."
    assert part in report.unchecked_requirements


def test_a_rule_that_says_it_in_a_pasted_assignment_counts(model):
    """"It must cite at least five sources" was neither used nor named."""
    report = paper(model, topic="Explain why restores fail. It must cite at least five sources.")

    [reason] = report.reasons
    assert reason.title == "Too few sources are cited" and "Required: 5" in " ".join(reason.findings)


def test_a_limit_that_only_the_outline_names_is_kept_or_refused(model):
    def outline(note):
        nodes = [{"kind": "style_note", "text": note}]
        return {"outline": load_outline({"topic": "Restores", "nodes": nodes})}

    [reason] = paper(model, options=outline("Cite at least two sources")).reasons
    assert reason.title == "Too few sources are cited"
    with pytest.raises(ValueError, match='invalid assignment spec: the assignment says "At most 5 words"'):
        paper(model, options=outline("At most 5 words"))


def test_the_report_warns_if_the_paper_aims_at_another_length_than_the_assignment_names(model):
    report = paper(model, requirements=["Write a 1500-word essay on restores", "At most 20 words"])

    assert (report.status, report.reasons) == ("READY", [])
    assert report.warnings == [
        'The assignment says "Write a 1500-word essay on restores", but its settings or another sentence set '
        "the length to 11 words."]
    assert "Length Requirements: 1/2 passed" in report.render_text()


def test_rules_in_the_topic_hold_a_paper_back_too(model):
    report = paper(model, topic="Explain why restores fail. Cite at least five sources.")

    [reason] = report.reasons
    assert reason.findings == ["Cited: 1. Required: 5. Collected: 1.",
                               'The assignment says: "Cite at least five sources." (cited: 1)']


@pytest.mark.parametrize("kind", ["claim", "required_point", "example", "preserve"])
@pytest.mark.parametrize("text, title", [
    ("A plan that nobody tried out is a guess", None), ("Tapes tear", "Requirements are not covered")])
def test_the_paper_covers_a_text_of_the_outline_that_it_contains(model, kind, text, title):
    """The words in front of it, such as "Assert and support the author's claim", were looked for as well."""
    outline = load_outline({"topic": "Restores", "nodes": [{"kind": kind, "text": text}]})

    if kind == "preserve" and title:
        with pytest.raises(RuntimeError, match="verbatim-preserve"):
            paper(model, options={"outline": outline})
        return
    reasons = paper(model, options={"outline": outline}).reasons
    assert [reason.title for reason in reasons if reason.title == "Requirements are not covered"] == (
        [title] if title else [])


UNCITED = "Untested plans always work at the first attempt."


@pytest.mark.parametrize("answer, listed, held", [
    ("contradicted", False, True), ("not_stated", True, False), ("no_fact", False, False)])
def test_a_sentence_without_a_citation_is_compared_too(model, answer, listed, held):
    read = "A plan that nobody tried out is a guess. Untested plans fail at the first attempt."
    quote = "Untested plans fail at the first attempt." if answer == "contradicted" else ""
    report = paper(model, text=f"{TEXT} {UNCITED}", read=read, statements=(
        f'[{{"id": "T001", "answer": "{answer}", "quote": "{quote}", "reason": "It fails"}}]'))
    title = "Sentences without a citation that a source contradicts"
    assert (title in {reason.title for reason in report.reasons}) is held
    assert bool(report.sentences_without_source) is listed
    assert report.sentences_compared == 1 and report.sentences_not_compared == []
    assert ("No source says these sentences" in report.render_text()) is listed


def test_without_a_reviewer_the_report_counts_what_nothing_compared(model):
    report = paper(model, text=f"{TEXT} {UNCITED}", without="final_reviewer")
    assert report.sentences_compared == 0 and report.sentences_not_compared == [UNCITED]
    assert "0 compared, 1 not compared with any source" in report.render_text()
