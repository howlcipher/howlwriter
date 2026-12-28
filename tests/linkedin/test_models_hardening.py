"""Hardening regression tests for howlwriter.linkedin.models."""

from __future__ import annotations

import copy
import dataclasses
import hashlib
import json

import pytest

from howlwriter.linkedin.models import (
    CONTENT_SCHEMA,
    MediaRef,
    Post,
    PostValidationError,
    content_fingerprint,
    parse_local_date,
    parse_utc,
)
from tests.linkedin.helpers import SHA, approved_post

FP = "sha256:" + SHA
CLOSED_AT = "2026-11-16T12:05:00Z"


def _base_document(service) -> dict:
    existing = service.store.load_snapshot().posts
    post = existing[0] if existing else approved_post(service, "Hardening subject", "2026-11-20", "09:00")
    doc = copy.deepcopy(post.to_dict())
    doc["urls"] = ["https://example.com/post"]
    doc["media"] = [{"path": "media/sub/chart.png", "sha256": SHA, "alt_text": "Summary chart"}]
    fp = content_fingerprint(
        doc["text"],
        doc["urls"],
        [MediaRef(path="media/sub/chart.png", sha256=SHA, alt_text="Summary chart")],
    )
    doc["content_fingerprint"] = fp
    doc["verification_ref"]["content_fingerprint"] = fp
    doc["approval_ref"]["content_fingerprint"] = fp
    doc["attempts"] = [
        {
            "attempt_id": "attempt-001",
            "started_at": doc["created_at"],
            "content_fingerprint": fp,
            "outcome": "FAILED",
            "finished_at": CLOSED_AT,
            "detail": "HTTP 502",
        }
    ]
    return doc


def _assert_single_problem(doc: dict, expected_prefix: str, expected_fragment: str | None = None) -> None:
    with pytest.raises(PostValidationError) as caught:
        Post.from_dict(doc)
    problems = caught.value.problems
    assert len(problems) == 1, problems
    assert problems[0].startswith(expected_prefix), problems
    if expected_fragment is not None:
        assert expected_fragment in problems[0], problems


# Trailing newline bypasses


def _trailing_newline_cases():
    return [
        ("id", "id", lambda d: d.update(id="my-post\n")),
        ("scheduled_time", "scheduled_time", lambda d: d.update(scheduled_time="09:30\n")),
        ("scheduled_date", "scheduled_date", lambda d: d.update(scheduled_date="2026-12-26\n")),
        ("created_at", "created_at", lambda d: d.update(created_at="2026-11-16T12:00:00Z\n")),
        ("updated_at", "updated_at", lambda d: d.update(updated_at="2026-11-16T12:00:00Z\n")),
        ("content_fingerprint", "content_fingerprint", lambda d: d.update(content_fingerprint=FP + "\n")),
        ("urls", "urls entry", lambda d: d.update(urls=["https://example.com\n"])),
        ("media.path", "media[0].path", lambda d: d["media"][0].update(path="media/foo.png\n")),
        ("media.sha256", "media[0].sha256", lambda d: d["media"][0].update(sha256=SHA + "\n")),
        (
            "verification_ref.path",
            "verification_ref.path",
            lambda d: d["verification_ref"].update(path="verification/post/r.json\n"),
        ),
        (
            "verification_ref.sha256",
            "verification_ref.sha256",
            lambda d: d["verification_ref"].update(sha256=SHA + "\n"),
        ),
        (
            "verification_ref.content_fingerprint",
            "verification_ref.content_fingerprint",
            lambda d: d["verification_ref"].update(content_fingerprint=FP + "\n"),
        ),
        (
            "approval_ref.path",
            "approval_ref.path",
            lambda d: d["approval_ref"].update(path="approvals/post/a.json\n"),
        ),
        (
            "approval_ref.sha256",
            "approval_ref.sha256",
            lambda d: d["approval_ref"].update(sha256=SHA + "\n"),
        ),
        (
            "approval_ref.content_fingerprint",
            "approval_ref.content_fingerprint",
            lambda d: d["approval_ref"].update(content_fingerprint=FP + "\n"),
        ),
        (
            "attempts.attempt_id",
            "attempts[0].attempt_id",
            lambda d: d["attempts"][0].update(attempt_id="attempt-001\n"),
        ),
        (
            "attempts.started_at",
            "attempts[0].started_at",
            lambda d: d["attempts"][0].update(started_at="2026-11-16T12:00:00Z\n"),
        ),
        (
            "attempts.finished_at",
            "attempts[0].finished_at",
            lambda d: d["attempts"][0].update(finished_at=CLOSED_AT + "\n"),
        ),
        (
            "attempts.content_fingerprint",
            "attempts[0].content_fingerprint",
            lambda d: d["attempts"][0].update(content_fingerprint=FP + "\n"),
        ),
        ("history.at", "history[0].at", lambda d: d["history"][0].update(at="2026-11-16T12:00:00Z\n")),
    ]


@pytest.mark.parametrize("case_name, prefix, mutate", _trailing_newline_cases(), ids=lambda x: str(x))
def test_parser_rejects_trailing_newline(service, case_name, prefix, mutate):
    doc = _base_document(service)
    mutate(doc)
    _assert_single_problem(doc, prefix)


def test_parse_utc_and_parse_local_date_reject_trailing_newline():
    with pytest.raises(ValueError):
        parse_utc("2026-11-16T12:00:00Z\n")
    with pytest.raises(ValueError):
        parse_local_date("2026-12-26\n")


# Embedded NUL bytes and unpaired surrogates


def _bad_character_mutators():
    return [
        ("title", "title", lambda d, c: d.update(title=f"Title{c}here")),
        ("text", "text", lambda d, c: d.update(text=f"Body{c}text")),
        (
            "linkedin_post_id",
            "linkedin_post_id",
            lambda d, c: d.update(state="ARCHIVED", linkedin_post_id=f"urn:li:share:{c}1"),
        ),
        ("alt_text", "media[0].alt_text", lambda d, c: d["media"][0].update(alt_text=f"Chart{c}alt")),
        ("url", "urls entry", lambda d, c: d.update(urls=[f"https://example.com/{c}path"])),
        (
            "attempt.detail",
            "attempts[0].detail",
            lambda d, c: d["attempts"][0].update(detail=f"HTTP{c}502"),
        ),
        ("history.actor", "history[0].actor", lambda d, c: d["history"][0].update(actor=f"tester{c}")),
        ("history.action", "history[0].action", lambda d, c: d["history"][0].update(action=f"approved{c}")),
        ("history.detail", "history[0].detail", lambda d, c: d["history"][0].update(detail=f"note{c}")),
    ]


@pytest.mark.parametrize(
    "char_label, bad_char, fragment",
    [
        ("nul", "\x00", "contains a NUL character"),
        ("surrogate", "\ud800", "contains broken Unicode (an unpaired surrogate)"),
    ],
)
@pytest.mark.parametrize("field_name, prefix, mutate", _bad_character_mutators(), ids=lambda x: str(x))
def test_parser_rejects_nul_and_unpaired_surrogate(
    service, field_name, prefix, mutate, char_label, bad_char, fragment
):
    doc = _base_document(service)
    mutate(doc, bad_char)
    _assert_single_problem(doc, prefix, fragment)


# History single-line checks


@pytest.mark.parametrize("key", ["actor", "action"])
@pytest.mark.parametrize(
    "bad_value",
    ["line1\nline2", "line1\rline2", "trailing\n", "trailing\r"],
    ids=["inner-lf", "inner-cr", "trailing-lf", "trailing-cr"],
)
def test_history_actor_and_action_reject_line_breaks(service, key, bad_value):
    doc = _base_document(service)
    doc["history"][0][key] = bad_value
    _assert_single_problem(doc, f"history[0].{key}", "must be a single line")


# Path segment hardening


@pytest.mark.parametrize(
    "bad_path",
    [
        "media/",
        "media//a.png",
        "media/a/",
        "media/.",
        "media/./a.png",
        "media/../a.png",
    ],
)
def test_media_path_rejects_empty_dot_and_parent_segments(service, bad_path):
    doc = _base_document(service)
    doc["media"][0]["path"] = bad_path
    _assert_single_problem(doc, "media[0].path")


@pytest.mark.parametrize("ref_name", ["verification_ref", "approval_ref"])
@pytest.mark.parametrize(
    "bad_path",
    [
        ".",
        "./foo",
        "a/",
        "a/./b",
        "a/.",
        "verification//r.json",
        "/a",
        "a/../b",
    ],
)
def test_artifact_ref_path_rejects_empty_dot_root_and_parent_segments(service, ref_name, bad_path):
    doc = _base_document(service)
    doc[ref_name]["path"] = bad_path
    _assert_single_problem(doc, f"{ref_name}.path")


# Strict JSON serialization (reject non-finite numbers)


@pytest.mark.parametrize("bad_number", [float("nan"), float("inf"), float("-inf")], ids=["nan", "inf", "-inf"])
def test_content_fingerprint_rejects_non_finite_numbers(bad_number):
    with pytest.raises(ValueError):
        content_fingerprint(bad_number, (), ())  # type: ignore[arg-type]


@pytest.mark.parametrize("bad_number", [float("nan"), float("inf"), float("-inf")], ids=["nan", "inf", "-inf"])
def test_to_json_rejects_non_finite_numbers(service, bad_number):
    post = Post.from_dict(_base_document(service))
    broken = dataclasses.replace(post, revision=bad_number)  # type: ignore[arg-type]
    with pytest.raises(ValueError):
        broken.to_json()


# Positive controls


def test_positive_control_full_document_round_trip(service):
    doc = _base_document(service)
    doc["state"] = "PUBLISHED"
    doc["linkedin_post_id"] = "urn:li:share:123456"
    doc["attempts"][0]["outcome"] = "SUCCESS"
    post = Post.from_dict(doc)
    raw = post.to_json()
    assert Post.from_dict(json.loads(raw)) == post


def test_positive_control_multiline_fields_and_emoji(service):
    doc = _base_document(service)
    doc["title"] = "Release notes 🚀"
    doc["text"] = "Line one 🚀\n\nLine two with details."
    doc["media"][0]["alt_text"] = "First line\nSecond line 📊"
    doc["attempts"][0]["detail"] = "first line\nsecond line"
    doc["history"][0]["detail"] = "detail line 1\ndetail line 2 ✅"
    post = Post.from_dict(doc)
    assert post.text == doc["text"]
    assert post.media[0].alt_text == doc["media"][0]["alt_text"]
    assert post.attempts[0].detail == doc["attempts"][0]["detail"]
    assert post.history[0].detail == doc["history"][0]["detail"]


@pytest.mark.parametrize(
    "media_path, verification_path, approval_path",
    [
        ("media/.hidden.png", "verification/post/r.json", "approvals/post/a.json"),
        ("media/a.b.png", "verification/.hidden.json", "approvals/a.b.json"),
    ],
)
def test_positive_control_dotted_filenames_accepted(service, media_path, verification_path, approval_path):
    doc = _base_document(service)
    doc["media"][0]["path"] = media_path
    doc["verification_ref"]["path"] = verification_path
    doc["approval_ref"]["path"] = approval_path
    post = Post.from_dict(doc)
    assert post.media[0].path == media_path
    assert post.verification_ref is not None and post.verification_ref.path == verification_path
    assert post.approval_ref is not None and post.approval_ref.path == approval_path


def test_positive_control_canonical_fingerprint_unchanged():
    media = (MediaRef(path="media/chart.png", sha256=SHA, alt_text="A chart"),)
    expected_canonical = (
        '{"media":[{"alt_text":"A chart","path":"media/chart.png","sha256":"'
        + SHA
        + '"}],"schema":"'
        + CONTENT_SCHEMA
        + '","text":"Hello, world!","urls":["https://example.com/a"]}'
    )
    expected = "sha256:" + hashlib.sha256(expected_canonical.encode("utf-8")).hexdigest()
    assert content_fingerprint("Hello, world!", ("https://example.com/a",), media) == expected
