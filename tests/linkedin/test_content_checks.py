"""Deterministic content checks: each rule fires on its defect and stays quiet on clean input."""

from __future__ import annotations

import struct
from dataclasses import replace

import pytest

from howlwriter.linkedin import content_checks as cc
from howlwriter.linkedin.models import LifecycleState, MediaRef, Post

CLEAN = "Shipping small changes every day keeps reviews short.\n\nWhat has worked for your team?"


def post(text: str = CLEAN, **changes) -> Post:
    base = Post(
        id="post-001",
        title="t",
        text=text,
        created_at="2026-11-16T12:00:00Z",
        updated_at="2026-11-16T12:00:00Z",
        timezone="America/Detroit",
    )
    return replace(base, **changes)


def codes(record: cc.CheckRecord) -> set[str]:
    return {finding.code for finding in record.findings}


def png(width: int, height: int) -> bytes:
    header = struct.pack(">II", width, height) + b"\x08\x02\x00\x00\x00"
    return b"\x89PNG\r\n\x1a\n" + struct.pack(">I", 13) + b"IHDR" + header


def jpeg(width: int, height: int) -> bytes:
    app0 = b"\xff\xe0" + struct.pack(">H", 16) + b"JFIF\x00" + b"\x00" * 9
    sof = b"\xff\xc0" + struct.pack(">HBHH", 17, 8, height, width) + b"\x03" + b"\x00" * 9
    return b"\xff\xd8" + app0 + sof + b"\xff\xd9"


def gif(width: int, height: int) -> bytes:
    return b"GIF89a" + struct.pack("<HH", width, height) + b"\x00" * 3


# Unicode


def test_clean_text_passes_every_text_check():
    for record in (cc.check_unicode(post()), cc.check_privacy(post()), cc.check_claim_coverage(post(), None)):
        assert record.status == cc.PASSED and not record.findings
        assert record.limitation and record.method == cc.DETERMINISTIC
    assert cc.check_links(post()).status == cc.NOT_APPLICABLE


@pytest.mark.parametrize(
    ("text", "code"),
    [
        ("Broken \ufffd character", "UNICODE_REPLACEMENT"),
        ("It\u00e2\u20ac\u2122s wrongly decoded", "UNICODE_MOJIBAKE"),
        ("caf\u00c3\u00a9 culture", "UNICODE_MOJIBAKE"),
        ("safe \u202egnp.exe", "UNICODE_BIDI_CONTROL"),
    ],
)
def test_broken_or_deceptive_unicode_blocks(text, code):
    record = cc.check_unicode(post(text))
    assert record.status == cc.FAILED and code in codes(record)


def test_invisible_and_decomposed_characters_are_warnings_only():
    record = cc.check_unicode(post("zero\u200bwidth and cafe\u0301"))
    assert record.status == cc.PASSED
    assert codes(record) == {"UNICODE_INVISIBLE", "UNICODE_NOT_NFC"}


def test_emoji_and_accents_are_not_flagged():
    assert not cc.check_unicode(post("Café launch 🎉 naïve résumé — done")).findings


# Links


def test_link_in_text_must_be_declared_and_https():
    text = "See https://example.com/a and http://example.org/b."
    record = cc.check_links(post(text, urls=("https://example.com/other",)))
    assert record.status == cc.FAILED
    assert codes(record) == {"LINK_UNDECLARED", "LINK_NOT_HTTPS"}


def test_declared_link_with_trailing_punctuation_in_text_is_consistent():
    record = cc.check_links(post("Read https://example.com/a.", urls=("https://example.com/a",)))
    assert record.status == cc.PASSED and not record.findings


@pytest.mark.parametrize(
    ("url", "code", "status"),
    [
        ("https://bit.ly/abc", "LINK_SHORTENER", cc.PASSED),
        ("https://xn--pple-43d.com/", "LINK_PUNYCODE", cc.PASSED),
        ("https://192.168.1.10/admin", "LINK_HOST_NOT_PUBLIC_NAME", cc.FAILED),
        ("https://localhost/x", "LINK_HOST_NOT_PUBLIC_NAME", cc.FAILED),
    ],
)
def test_link_destination_rules(url, code, status):
    record = cc.check_links(post(f"Link {url}", urls=(url,)))
    assert record.status == status and code in codes(record)


# Duplicates


def test_exact_duplicate_of_a_queued_or_published_post_blocks():
    queued = post(id="post-002", state=LifecycleState.SCHEDULED)
    record = cc.check_duplicates(post(CLEAN.upper() + "  "), [queued])
    assert record.status == cc.FAILED and codes(record) == {"DUPLICATE_EXACT"}

    sent_then_archived = post(id="post-003", state=LifecycleState.ARCHIVED, linkedin_post_id="urn:li:share:1")
    assert cc.check_duplicates(post(), [sent_then_archived]).status == cc.FAILED


def test_archived_unsent_posts_and_the_post_itself_are_not_duplicates():
    abandoned = post(id="post-002", state=LifecycleState.ARCHIVED)
    record = cc.check_duplicates(post(), [post(), abandoned])
    assert record.status == cc.PASSED and not record.findings


def test_near_duplicate_is_a_warning():
    other = post(CLEAN + " Tell me below.", id="post-002")
    record = cc.check_duplicates(post(), [other])
    assert record.status == cc.PASSED and codes(record) == {"DUPLICATE_NEAR"}
    assert cc.similarity(CLEAN, "An unrelated note about gardening in spring and autumn") < 0.2


# Privacy


@pytest.mark.parametrize(
    ("text", "code", "status"),
    [
        ("Our box at 10.20.30.40 fell over", "PRIVACY_PRIVATE_ADDRESS", cc.FAILED),
        ("Router is 192.168.0.1", "PRIVACY_PRIVATE_ADDRESS", cc.FAILED),
        ("It ran on 10.1.2.3.", "PRIVACY_PRIVATE_ADDRESS", cc.FAILED),
        ("Deployed to build01.corp yesterday", "PRIVACY_INTERNAL_HOSTNAME", cc.FAILED),
        ("Try it on localhost first", "PRIVACY_INTERNAL_HOSTNAME", cc.FAILED),
        ("Logs are in /home/someone/project/logs", "PRIVACY_PRIVATE_PATH", cc.FAILED),
        ("Saved under C:\\Users\\someone\\Desktop", "PRIVACY_PRIVATE_PATH", cc.FAILED),
        ("From the CONFIDENTIAL roadmap deck", "PRIVACY_CONFIDENTIAL_MARKER", cc.FAILED),
        ("This is internal only for now", "PRIVACY_CONFIDENTIAL_MARKER", cc.FAILED),
        ("Write to person@example.com", "PRIVACY_EMAIL_ADDRESS", cc.PASSED),
        ("Call +1 555-010-9999 today", "PRIVACY_PHONE_NUMBER", cc.PASSED),
    ],
)
def test_privacy_patterns(text, code, status):
    record = cc.check_privacy(post(text))
    assert record.status == status and code in codes(record)


def test_privacy_scan_covers_alt_text_and_ignores_public_details():
    media = MediaRef("media/a.png", "a" * 64, "Screenshot of /Users/someone/secret.txt")
    assert "PRIVACY_PRIVATE_PATH" in codes(cc.check_privacy(post(media=(media,))))
    public = "Python 3.10.12 on example.com, version 10.15.7, see https://docs.example.org/home/page"
    assert not cc.check_privacy(post(public)).findings


# Images


@pytest.mark.parametrize(
    ("name", "data", "expected"),
    [("a.png", png(1200, 627), ("png", 1200, 627)), ("a.jpg", jpeg(800, 600), ("jpeg", 800, 600)),
     ("a.gif", gif(640, 480), ("gif", 640, 480))],
)
def test_image_header_is_read_for_each_supported_format(store, name, data, expected):
    assert cc.image_info(data) == expected
    (store.root / "media" / name).write_bytes(data)
    media = MediaRef(f"media/{name}", "a" * 64, "A bar chart of weekly build time")
    record, facts = cc.check_images(post(media=(media,)), store)
    assert record.status == cc.PASSED
    assert codes(record) == {"IMAGE_CONTENT_UNVERIFIED"}, "image content is never reported as verified"
    assert facts[0]["width"] == expected[1] and facts[0]["format"] == expected[0]
    assert "No visual verification" in record.limitation


def _image_codes(store, name: str, data: bytes, alt: str = "A bar chart of weekly build time"):
    (store.root / "media" / name).write_bytes(data)
    record, _ = cc.check_images(post(media=(MediaRef(f"media/{name}", "a" * 64, alt),)), store)
    return record.status, codes(record)


def test_image_defects_block(store):
    assert _image_codes(store, "a.png", b"not an image at all")[1] == {"MEDIA_FORMAT_UNSUPPORTED"}
    assert "MEDIA_EXTENSION_MISMATCH" in _image_codes(store, "b.png", jpeg(800, 600))[1]
    assert "MEDIA_DIMENSIONS_INVALID" in _image_codes(store, "c.png", png(0, 10))[1]
    assert "MEDIA_DIMENSIONS_INVALID" in _image_codes(store, "d.png", png(60000, 60000))[1]
    assert "ALT_TEXT_MISSING" in _image_codes(store, "e.png", png(800, 600), alt="  ")[1]
    record, _ = cc.check_images(post(media=(MediaRef("media/missing.png", "a" * 64, "x"),)), store)
    assert record.status == cc.FAILED and "MEDIA_UNREADABLE" in codes(record)


def test_small_image_and_empty_alt_text_description_are_warnings(store):
    status, found = _image_codes(store, "a.png", png(120, 90), alt="screenshot")
    assert status == cc.PASSED and {"MEDIA_SMALL", "ALT_TEXT_UNINFORMATIVE"} <= found


def test_truncated_and_hostile_image_headers_do_not_crash():
    for data in (
        b"",
        b"\xff\xd8",
        b"\xff\xd8\xff\xe0\x00\x00",
        b"\x89PNG\r\n\x1a\n",
        b"GIF89a",
        jpeg(1, 1)[:12],
    ):
        assert cc.image_info(data) is None
    assert cc.check_images(post(), None)[0].status == cc.NOT_APPLICABLE


# Quantitative statements


def test_measured_figure_without_a_declared_claim_blocks():
    record = cc.check_claim_coverage(post("We cut build time by 40% and saved $1,200 a month."), None)
    assert record.status == cc.FAILED
    assert [f.code for f in record.findings] == ["CLAIM_UNDECLARED_METRIC", "CLAIM_UNDECLARED_METRIC"]


def test_declared_claims_cover_their_numbers_only():
    text = "We cut build time by 40% and saved $1,200 a month."
    covered = cc.check_claim_coverage(post(text), ["Build time fell 40%", "Monthly saving was $1200"])
    assert covered.status == cc.PASSED and not covered.findings
    assert "not that the claim is supported" in covered.limitation
    partial = cc.check_claim_coverage(post(text), ["Build time fell 40%"])
    assert partial.status == cc.FAILED and "$1,200" in partial.findings[0].message


def test_bare_numbers_warn_and_list_markers_urls_and_identifiers_are_ignored():
    text = "1. First point\n2. Second point\nSee https://example.com/2026/11 and #100DaysOfCode with v2 API."
    assert not cc.check_claim_coverage(post(text), None).findings
    record = cc.check_claim_coverage(post("I interviewed 14 engineers."), None)
    assert record.status == cc.PASSED and codes(record) == {"CLAIM_UNDECLARED_NUMBER"}


# Faults


def test_a_check_that_raises_is_an_error_never_a_pass():
    def boom() -> cc.CheckRecord:
        raise RuntimeError("secret detail that must not be recorded")

    record = cc.run_guarded("content.format", boom)
    assert record.status == cc.CHECK_ERROR and record.reason == "RuntimeError"
    assert "secret detail" not in str(record.to_dict())


def test_invisible_and_bidi_sets_hold_exactly_the_expected_code_points():
    from howlwriter.linkedin import content_checks

    assert {ord(c) for c in content_checks._BIDI_CONTROLS} == {
        0x202A, 0x202B, 0x202C, 0x202D, 0x202E, 0x2066, 0x2067, 0x2068, 0x2069,
    }
    assert {ord(c) for c in content_checks._INVISIBLE} == {0x200B, 0x2060, 0xFEFF, 0x00AD}


def test_engineering_units_are_treated_as_measured_claims():
    record = cc.check_claim_coverage(post("Throughput hit 250rps with 128kb payloads and 50us latency."), None)
    assert record.status == cc.FAILED
    assert [f.code for f in record.findings] == [
        "CLAIM_UNDECLARED_METRIC",
        "CLAIM_UNDECLARED_METRIC",
        "CLAIM_UNDECLARED_METRIC",
    ]


def test_series_diversity_catches_collisions_and_repeated_openings_or_closings():
    p1 = post(
        "Twelve lines of authorization code can carry more risk than a refactor.\n\nWhat do you check?\n#Engineering",
        id="post-001",
        scheduled_date="2026-12-22",
    )
    p2 = post(
        "Twelve lines of authorization code often hide subtle assumptions.\n\nWhat do you check?\n#DevOps",
        id="post-002",
        scheduled_date="2026-12-22",
    )
    p3 = post(
        "A passing pipeline can still verify the wrong artifact.\n\nPin digests in CI.",
        id="post-003",
        scheduled_date="2026-12-23",
    )
    record = cc.check_series_diversity([p1, p2, p3])
    assert record.status == cc.FAILED
    assert codes(record) == {
        "SERIES_SCHEDULE_COLLISION",
        "SERIES_DUPLICATE_OPENING",
        "SERIES_DUPLICATE_CLOSING",
    }

    clean = cc.check_series_diversity([
        post("First unique topic about code review.\n\nCheck risk first.", id="post-001", scheduled_date="2026-12-22"),
        post("Second unique topic about trace context.\n\nPropagate spans cleanly.", id="post-002", scheduled_date="2026-12-23"),
    ])
    assert clean.status == cc.PASSED and not clean.findings
    assert cc.check_series_diversity([p1]).status == cc.NOT_APPLICABLE


def test_series_diversity_warns_on_collapsed_word_counts_and_repeated_closings():
    def varied_text(topic: str, tail: str, extra: str = "") -> str:
        return f"Observation about {topic} in production services.\n\n{extra}\n\n{tail}".strip()

    # 5 posts within an 8-word span -> length collapse; 4/5 ending in '?' -> cadence warning
    collapsed = [
        post(varied_text("alpha caching", "What breaks first?"), id="p-001", scheduled_date="2026-12-22"),
        post(
            varied_text("beta retries", "Which metric changes?"),
            id="p-002",
            scheduled_date="2026-12-23",
        ),
        post(
            varied_text("gamma timeouts", "Where do limits live?"),
            id="p-003",
            scheduled_date="2026-12-24",
        ),
        post(
            varied_text("delta schemas", "How do rollbacks work?"),
            id="p-004",
            scheduled_date="2026-12-25",
        ),
        post(
            varied_text("epsilon configs", "Verify precedence early."),
            id="p-005",
            scheduled_date="2026-12-26",
        ),
    ]
    rec = cc.check_series_diversity(collapsed)
    assert rec.status == cc.PASSED
    assert {"SERIES_WORD_COUNT_COLLAPSED", "SERIES_REPEATED_CLOSING_CADENCE"} <= codes(rec)

    # Fewer than 5 posts does not trigger length collapse; repeated closing template triggers cadence
    repeated_template = [
        post(varied_text("alpha caching", "Check the boundary."), id="p-001", scheduled_date="2026-12-22"),
        post(
            varied_text("beta retries", "Check the logs.", "Extra detail " * 15),
            id="p-002",
            scheduled_date="2026-12-23",
        ),
        post(
            varied_text("gamma timeouts", "Check the queue.", "More context " * 25),
            id="p-003",
            scheduled_date="2026-12-24",
        ),
        post(
            varied_text("delta schemas", "Check the contract.", "Full example " * 35),
            id="p-004",
            scheduled_date="2026-12-25",
        ),
    ]
    tmpl_rec = cc.check_series_diversity(repeated_template)
    assert "SERIES_WORD_COUNT_COLLAPSED" not in codes(tmpl_rec)
    assert "SERIES_REPEATED_CLOSING_CADENCE" in codes(tmpl_rec)

    # 5 posts with varied lengths and varied closings pass cleanly
    diverse = [
        post(varied_text("alpha caching", "Pin the boundary."), id="p-001", scheduled_date="2026-12-22"),
        post(
            varied_text("beta retries", "Use idempotency keys.", "Details " * 12),
            id="p-002",
            scheduled_date="2026-12-23",
        ),
        post(
            varied_text("gamma timeouts", "What changed in traces?", "Context " * 24),
            id="p-003",
            scheduled_date="2026-12-24",
        ),
        post(
            varied_text("delta schemas", "Run restore drills.", "Walkthrough " * 36),
            id="p-004",
            scheduled_date="2026-12-25",
        ),
        post(
            varied_text("epsilon configs", "Reject unknown keys at startup.", "Spec " * 48),
            id="p-005",
            scheduled_date="2026-12-26",
        ),
    ]
    assert not cc.check_series_diversity(diverse).findings


CONTRAST_CODE = "SERIES_REPEATED_CONTRAST_PHRASING"
_PLAIN_BODIES = (
    "Pin digests before a release.",
    "Run a restore drill each quarter.",
    "Reject unknown keys at startup.",
    "Propagate trace context through queues.",
    "Write the rollback step first.",
)
_CONTRAST_BODIES = (
    "Measure the outcome, not the activity.",
    "This isn\u2019t a rename. It\u2019s a trust boundary.",
    "It is not only quicker but also calmer.",
    "Reviewers belong on the boundary, not on the line count.",
)


def _series(contrasting: int, total: int) -> list[Post]:
    bodies = list(_CONTRAST_BODIES[:contrasting]) + list(_PLAIN_BODIES[: total - contrasting])
    return [post(body, id=f"post-{index:03d}") for index, body in enumerate(bodies, start=1)]


def _contrast_findings(posts: list[Post]) -> list:
    return [f for f in cc.check_series_diversity(posts).findings if f.code == CONTRAST_CODE]


@pytest.mark.parametrize(("contrasting", "total"), [(3, 3), (1, 4), (2, 5)])
def test_series_contrast_phrasing_quiet_below_minimum_or_ratio(contrasting, total):
    assert not _contrast_findings(_series(contrasting, total))


def test_series_contrast_phrasing_warns_once_at_the_ratio():
    record = cc.check_series_diversity(_series(2, 4))
    found = [f for f in record.findings if f.code == CONTRAST_CODE]
    assert record.status == cc.PASSED and len(found) == 1
    assert found[0].severity == cc.WARNING
    assert "2 of 4 posts" in found[0].message
    assert "post-001, post-002" in found[0].message
    assert "Measure the outcome, not the activity" in found[0].message
    assert "contrast phrasing" in record.limitation


def test_series_contrast_phrasing_ignores_archived_posts_and_hashtag_lines():
    archived = [
        post(body, id=f"old-{index}", state=LifecycleState.ARCHIVED)
        for index, body in enumerate(_CONTRAST_BODIES)
    ]
    assert not _contrast_findings(_series(1, 4) + archived)
    tagged = [
        post(f"{body}\n#It #is, #not", id=f"post-{index}") for index, body in enumerate(_PLAIN_BODIES[:4])
    ]
    assert not _contrast_findings(tagged)


def test_series_contrast_phrasing_cuts_examples_and_shows_at_most_two():
    bodies = [
        f"Spend the {word} review hour on the boundary that grants access to production, not on style."
        for word in ("first", "second", "third", "fourth")
    ]
    message = _contrast_findings([post(b, id=f"post-{i}") for i, b in enumerate(bodies)])[0].message
    assert repr(bodies[0][:60]) in message and repr(bodies[1][:60]) in message
    assert bodies[0][:61] not in message and "third" not in message
