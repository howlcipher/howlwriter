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
          read="A plan that nobody tried out is a guess.", about=None, more=(), options=None, **spec):
    def block(name, body):
        body = textwrap.indent(body, "  ")
        return f"```yaml\n{name}: |\n{body}\nadded_claims: {added}\nchanges_made: []\n```"

    model(writer=block("body_markdown", text), humanizer=block("resulting_text", edited or text),
          final_reviewer=[meaning, consistency])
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
         "The review of the meaning did not pass": '"2024" appeared 2x in the original vs 1x'}),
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
        {"The review of the meaning did not pass": "The guess became a fact."}),
    "the edit changed a number": (
        {"text": f"{RESULT} (Lee, 2024).", "edited": f"{RESULT.replace('90', '60')} (Lee, 2024).",
         "read": RESULT},
        {"The review of the meaning did not pass": '"90" appeared 1x in the original vs 0x'}),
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
