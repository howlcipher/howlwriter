"""Tests for LinkedIn campaign release manifest and negative-control verification."""

from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path

import pytest

from howlwriter.linkedin.models import content_fingerprint
from howlwriter.linkedin.release_package import (
    CAMPAIGN_MANIFEST_SCHEMA,
    CREATED_RECORD,
    CampaignPostSpec,
    build_campaign_manifest,
    generate_campaign_docs,
    preflight_campaign,
    render_all_posts_markdown,
    render_calendar_markdown,
    resolve_inside,
    resolve_writable_inside,
    run_negative_controls,
    seal_and_verify_campaign,
    verify_campaign_manifest,
    write_campaign_manifest,
    write_package_files,
)


def _create_sample_campaign(root: Path) -> tuple[list[CampaignPostSpec], Path]:
    post_dir = root / "POSTS" / "EFN_01"
    post_dir.mkdir(parents=True)
    (post_dir / "post.txt").write_text("Check the boundary invariant.\n", encoding="utf-8")
    (post_dir / "alt_text.txt").write_text("Code snippet card.\n", encoding="utf-8")
    (post_dir / "image.png").write_bytes(b"\x89PNG\r\n\x1a\nfake-bytes")
    (root / "README.md").write_text("# Campaign\n", encoding="utf-8")

    specs = [
        CampaignPostSpec(
            id="EFN_01",
            post_path="POSTS/EFN_01/post.txt",
            urls=("https://example.com/ref",),
            media_path="POSTS/EFN_01/image.png",
            alt_text_path="POSTS/EFN_01/alt_text.txt",
            scheduled_date="2026-12-22",
        )
    ]
    manifest = build_campaign_manifest(root, specs)
    manifest_path = root / "MANIFEST.json"
    write_campaign_manifest(manifest, manifest_path)
    return specs, manifest_path


def test_build_verify_and_negative_controls_pass(tmp_path: Path):
    pkg = tmp_path / "campaign"
    _, manifest_path = _create_sample_campaign(pkg)

    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    assert manifest["schema"] == CAMPAIGN_MANIFEST_SCHEMA
    assert manifest["post_count"] == 1
    assert manifest["file_count"] == 4

    ok = verify_campaign_manifest(pkg, manifest_path)
    assert ok["ok"] is True and ok["errors"] == []
    assert ok["checked_files"] == 4 and ok["checked_posts"] == 1

    controls = run_negative_controls(pkg, manifest_path)
    assert len(controls) == 5
    assert all(item["passed"] for item in controls)


def test_verify_detects_tampering_missing_and_extra_files(tmp_path: Path):
    pkg = tmp_path / "campaign"
    _, manifest_path = _create_sample_campaign(pkg)

    # 1. Tamper post body -> digest mismatch AND content_fingerprint mismatch
    post_file = pkg / "POSTS" / "EFN_01" / "post.txt"
    original_body = post_file.read_text(encoding="utf-8")
    post_file.write_text(original_body + "Edited.\n", encoding="utf-8")
    res_body = verify_campaign_manifest(pkg, manifest_path)
    assert res_body["ok"] is False
    assert any(err.startswith("DIGEST_MISMATCH:") for err in res_body["errors"])
    assert any(err.startswith("CONTENT_FINGERPRINT_MISMATCH:") for err in res_body["errors"])
    post_file.write_text(original_body, encoding="utf-8")

    # 2. Extra file
    extra = pkg / "EXTRA.txt"
    extra.write_text("rogue", encoding="utf-8")
    res_extra = verify_campaign_manifest(pkg, manifest_path)
    assert res_extra["ok"] is False
    assert "UNEXPECTED_FILE: EXTRA.txt" in res_extra["errors"]
    extra.unlink()

    # 3. Missing file
    readme = pkg / "README.md"
    readme.unlink()
    res_missing = verify_campaign_manifest(pkg, manifest_path)
    assert res_missing["ok"] is False
    assert "MISSING_FILE: README.md" in res_missing["errors"]


def test_rejects_path_traversal_and_escaping_symlinks(tmp_path: Path):
    outside = tmp_path / "secret.txt"
    outside.write_text("sensitive", encoding="utf-8")
    pkg = tmp_path / "campaign"
    pkg.mkdir()

    bad_spec = CampaignPostSpec(id="BAD", post_path="../secret.txt")
    with pytest.raises(ValueError, match="must not contain"):
        build_campaign_manifest(pkg, [bad_spec])

    link = pkg / "leak.txt"
    os.symlink(outside, link)
    with pytest.raises(ValueError, match="UNSAFE_SYMLINK: leak.txt"):
        build_campaign_manifest(pkg, [])


def test_derived_markdown_docs_match_canonical_post_txt(tmp_path: Path):
    pkg = tmp_path / "campaign"
    p1_dir = pkg / "POSTS" / "EFN_01"
    p2_dir = pkg / "POSTS" / "EFN_02"
    p1_dir.mkdir(parents=True)
    p2_dir.mkdir(parents=True)
    body1 = "One two three four five.\nSecond line has four words."
    body2 = "Short post with six total words."
    (p1_dir / "post.txt").write_text(body1 + "\n", encoding="utf-8")
    (p2_dir / "post.txt").write_text(body2 + "\n", encoding="utf-8")
    (pkg / "media").mkdir()
    (pkg / "media" / "card1.png").write_bytes(b"\x89PNG\r\n\x1a\nfake")

    specs = [
        CampaignPostSpec(
            id="EFN_02",
            post_path="POSTS/EFN_02/post.txt",
            urls=(),
            media_path=None,
            scheduled_date="2026-12-24",
        ),
        CampaignPostSpec(
            id="EFN_01",
            post_path="POSTS/EFN_01/post.txt",
            urls=("https://example.com/a", "https://example.com/b"),
            media_path="media/card1.png",
            scheduled_date="2026-12-22",
        ),
    ]

    all_posts_md = render_all_posts_markdown(pkg, specs)
    assert "## EFN_01" in all_posts_md
    assert "## EFN_02" in all_posts_md
    assert "**Word count:** 10" in all_posts_md
    assert "**Word count:** 6" in all_posts_md
    assert "https://example.com/a" in all_posts_md
    assert body1 in all_posts_md
    assert body2 in all_posts_md

    cal_md = render_calendar_markdown(pkg, specs)
    assert "| 2026-12-22 | `EFN_01` | 10 | `media/card1.png` | 2 |" in cal_md
    assert "| 2026-12-24 | `EFN_02` | 6 | none | 0 |" in cal_md
    assert cal_md.index("EFN_01") < cal_md.index("EFN_02")

    written = generate_campaign_docs(pkg, specs)
    assert written["word_counts"] == {"EFN_02": 6, "EFN_01": 10}
    assert (pkg / "ALL_POSTS.md").read_text(encoding="utf-8") == all_posts_md
    assert (pkg / "CALENDAR.md").read_text(encoding="utf-8") == cal_md

    # Reject traversal and symlink doc output paths
    with pytest.raises(ValueError, match="must not contain"):
        generate_campaign_docs(pkg, specs, all_posts_relpath="../escape.md")
    outside = tmp_path / "outside.md"
    outside.write_text("orig", encoding="utf-8")
    os.symlink(outside, pkg / "LINK_DOC.md")
    with pytest.raises(ValueError, match="escapes|symlink"):
        generate_campaign_docs(pkg, specs, all_posts_relpath="LINK_DOC.md")


def test_seal_and_verify_refuses_when_required_report_missing_or_symlink(tmp_path: Path):
    pkg = tmp_path / "campaign"
    post_dir = pkg / "POSTS" / "EFN_01"
    post_dir.mkdir(parents=True)
    (post_dir / "post.txt").write_text("Canonical body text here.\n", encoding="utf-8")
    specs = [
        CampaignPostSpec(
            id="EFN_01",
            post_path="POSTS/EFN_01/post.txt",
            scheduled_date="2026-12-22",
        )
    ]

    # Missing required report -> fail closed without creating MANIFEST.json
    res_missing = seal_and_verify_campaign(
        pkg,
        specs,
        required_reports=("VERIFICATION/visual_qa_report.json",),
        generate_docs=True,
    )
    assert res_missing["ok"] is False
    assert res_missing["sealed"] is False
    assert res_missing["missing_reports"] == ["VERIFICATION/visual_qa_report.json"]
    assert not (pkg / "MANIFEST.json").exists()

    # Symlinked required report -> also refused without creating MANIFEST.json
    real_report = pkg / "real.json"
    real_report.write_text("{}\n", encoding="utf-8")
    (pkg / "VERIFICATION").mkdir(exist_ok=True)
    os.symlink(real_report, pkg / "VERIFICATION" / "visual_qa_report.json")
    res_symlink = seal_and_verify_campaign(
        pkg,
        specs,
        required_reports=("VERIFICATION/visual_qa_report.json",),
    )
    assert res_symlink["ok"] is False
    assert res_symlink["sealed"] is False
    assert res_symlink["missing_reports"] == ["VERIFICATION/visual_qa_report.json"]
    assert not (pkg / "MANIFEST.json").exists()


def test_seal_and_verify_full_workflow_and_verify_only(tmp_path: Path):
    pkg = tmp_path / "campaign"
    post_dir = pkg / "POSTS" / "EFN_01"
    post_dir.mkdir(parents=True)
    (post_dir / "post.txt").write_text("Five words in this post.\n", encoding="utf-8")
    ver_dir = pkg / "VERIFICATION"
    ver_dir.mkdir()
    (ver_dir / "visual_qa_report.json").write_text('{"passed": true}\n', encoding="utf-8")

    specs = [
        CampaignPostSpec(
            id="EFN_01",
            post_path="POSTS/EFN_01/post.txt",
            urls=("https://example.com/post",),
            scheduled_date="2026-12-22",
        )
    ]

    res = seal_and_verify_campaign(
        pkg,
        specs,
        required_reports=("VERIFICATION/visual_qa_report.json",),
        generate_docs=True,
    )
    assert res["ok"] is True
    assert res["sealed"] is True
    assert res["missing_reports"] == []
    assert res["generated_docs"]["word_counts"] == {"EFN_01": 5}
    assert res["verification"]["ok"] is True
    assert len(res["negative_controls"]) == 5
    assert all(ctrl["passed"] for ctrl in res["negative_controls"])

    manifest_data = json.loads((pkg / "MANIFEST.json").read_text(encoding="utf-8"))
    assert "ALL_POSTS.md" in manifest_data["files"]
    assert "CALENDAR.md" in manifest_data["files"]
    assert "VERIFICATION/visual_qa_report.json" in manifest_data["files"]
    assert "MANIFEST.json" not in manifest_data["files"]

    # verify_only succeeds on untouched tree
    vo_ok = seal_and_verify_campaign(pkg, (), verify_only=True)
    assert vo_ok["ok"] is True
    assert vo_ok["sealed"] is False

    # Tamper a sealed file -> verify_only fails cleanly
    (post_dir / "post.txt").write_text("Tampered body.\n", encoding="utf-8")
    vo_bad = seal_and_verify_campaign(pkg, (), verify_only=True)
    assert vo_bad["ok"] is False
    assert vo_bad["verification"]["ok"] is False

    # Missing manifest under verify_only fails cleanly without crashing
    empty_pkg = tmp_path / "empty"
    empty_pkg.mkdir()
    vo_missing = seal_and_verify_campaign(empty_pkg, (), verify_only=True)
    assert vo_missing["ok"] is False
    assert "missing manifest" in vo_missing["errors"]


_POST = "POSTS/P1/post.txt"


def _package(tmp_path: Path, text: str = "A small post.\n") -> tuple[Path, list[CampaignPostSpec]]:
    pkg = tmp_path / "pkg"
    (pkg / "POSTS" / "P1").mkdir(parents=True)
    (pkg / _POST).write_bytes(text.encode("utf-8"))
    return pkg, [CampaignPostSpec(id="P1", post_path=_POST, scheduled_date="2026-12-22")]


def _sealed(tmp_path: Path, **kwargs) -> tuple[Path, list[CampaignPostSpec]]:
    pkg, specs = _package(tmp_path)
    result = seal_and_verify_campaign(pkg, specs, **kwargs)
    assert result["ok"], result["errors"]
    return pkg, specs


def _edit_manifest(pkg: Path, change) -> list[str]:
    path = pkg / "MANIFEST.json"
    data = json.loads(path.read_text(encoding="utf-8"))
    change(data)
    path.write_text(json.dumps(data), encoding="utf-8")
    result = verify_campaign_manifest(pkg, path)
    assert result["ok"] is False
    return result["errors"]


def _refusal(pkg: Path, specs, **kwargs) -> str:
    result = seal_and_verify_campaign(pkg, specs, **kwargs)
    assert result["ok"] is False and result["sealed"] is False
    return "\n".join(result["errors"])


def _sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


# 1. Derived documents cannot drift


def test_hand_edited_derived_doc_is_refused_and_fresh_one_verifies(tmp_path: Path):
    pkg, specs = _sealed(tmp_path, generate_docs=True)
    manifest = json.loads((pkg / "MANIFEST.json").read_text(encoding="utf-8"))
    assert manifest["derived_documents"] == {"all_posts": "ALL_POSTS.md", "calendar": "CALENDAR.md"}
    assert seal_and_verify_campaign(pkg, specs)["ok"]

    doc = pkg / "ALL_POSTS.md"
    doc.write_text(doc.read_text(encoding="utf-8").replace("3 words", "999 words"), encoding="utf-8")
    assert "DERIVED_DOC_DRIFT: ALL_POSTS.md" in _refusal(pkg, specs)

    # A manifest rewritten to match the edited file still fails: the document is rendered again.
    def rehash(data):
        content = doc.read_bytes()
        data["files"]["ALL_POSTS.md"] = {"bytes": len(content), "sha256": _sha(content)}

    assert seal_and_verify_campaign(pkg, specs, generate_docs=True)["ok"]
    doc.write_text("999 words\n", encoding="utf-8")
    assert "DERIVED_DOC_DRIFT: ALL_POSTS.md" in _edit_manifest(pkg, rehash)


def test_generate_docs_does_not_overwrite_a_foreign_file(tmp_path: Path):
    pkg, specs = _package(tmp_path)
    (pkg / "CALENDAR.md").write_text("My own notes\n", encoding="utf-8")
    assert "WOULD_OVERWRITE: CALENDAR.md" in _refusal(pkg, specs, generate_docs=True)
    assert (pkg / "CALENDAR.md").read_text(encoding="utf-8") == "My own notes\n"
    assert not (pkg / "ALL_POSTS.md").exists()


@pytest.mark.parametrize("name", ["ALL_POSTS.md", "CALENDAR.md"])
def test_leaving_a_document_out_of_the_list_is_detected(tmp_path: Path, name: str):
    pkg, _ = _sealed(tmp_path, generate_docs=True)
    doc = pkg / name
    doc.write_text("999 words\n", encoding="utf-8")

    def hide(data):
        content = doc.read_bytes()
        data["files"][name] = {"bytes": len(content), "sha256": _sha(content)}
        data["derived_documents"] = {
            kind: rel for kind, rel in data["derived_documents"].items() if rel != name
        }

    errors = _edit_manifest(pkg, hide)
    assert f"DERIVED_DOC_DRIFT: {name}" in errors
    assert any(e.startswith("DERIVED_DOC_LIST_MISMATCH") for e in errors)


# Files this module did not write are never replaced


def test_a_sealed_file_the_command_did_not_write_is_not_replaced(tmp_path: Path):
    # The user's own post.txt, sealed from a spec, then a materializing run wants that path.
    pkg, specs = _sealed(tmp_path)
    original = (pkg / _POST).read_bytes()
    planned = {_POST: b"From the queue."}
    errors = preflight_campaign(pkg, specs, planned=planned)[0]
    assert any(e.startswith(f"WOULD_OVERWRITE: {_POST}") for e in errors)
    assert (pkg / _POST).read_bytes() == original

    # An identical file is not rewritten, so it does not become the command's either.
    write_package_files(pkg, {_POST: original})
    assert not (pkg / CREATED_RECORD).exists()


def test_written_files_may_be_written_again_until_hand_edited(tmp_path: Path):
    pkg, specs = _package(tmp_path)
    new = {"media/a.png": b"one"}
    write_package_files(pkg, new)
    newer = {"media/a.png": b"two"}
    assert preflight_campaign(pkg, specs, planned=newer)[0] == []
    (pkg / "media" / "a.png").write_bytes(b"mine")
    assert "WOULD_OVERWRITE: media/a.png" in preflight_campaign(pkg, specs, planned=newer)[0][0]


@pytest.mark.parametrize("kind", ["ALL_POSTS.md", "CALENDAR.md"])
def test_a_foreign_document_with_our_header_is_not_replaced(tmp_path: Path, kind: str):
    pkg, specs = _sealed(tmp_path, generate_docs=True)
    text = (pkg / kind).read_text(encoding="utf-8") + "My own notes\n"
    other, other_specs = _package(tmp_path / "other")
    (other / kind).write_text(text, encoding="utf-8")
    assert f"WOULD_OVERWRITE: {kind}" in _refusal(other, other_specs, generate_docs=True)
    with pytest.raises(ValueError, match="WOULD_OVERWRITE"):
        generate_campaign_docs(other, other_specs)
    assert (other / kind).read_text(encoding="utf-8") == text

    # The same edit to a document this module wrote is what --generate-docs repairs.
    (pkg / kind).write_text(text, encoding="utf-8")
    assert seal_and_verify_campaign(pkg, specs, generate_docs=True)["ok"]


@pytest.mark.parametrize("content", ["mine", "[]", '{"schema": "other"}'])
def test_a_foreign_record_file_refuses_writing(tmp_path: Path, content: str):
    pkg, specs = _package(tmp_path)
    (pkg / CREATED_RECORD).write_text(content, encoding="utf-8")
    assert CREATED_RECORD in _refusal(pkg, specs, generate_docs=True)
    with pytest.raises(ValueError, match="WOULD_OVERWRITE"):
        write_package_files(pkg, {"media/a.png": b"one"})
    assert (pkg / CREATED_RECORD).read_text(encoding="utf-8") == content
    assert not (pkg / "media").exists()
    # A run that writes nothing seals the file like any other.
    assert seal_and_verify_campaign(pkg, specs)["ok"]


# 2. No leftovers


def test_unclaimed_files_refuse_the_seal(tmp_path: Path):
    pkg, specs = _package(tmp_path)
    (pkg / "media").mkdir()
    (pkg / "media" / "old.png").write_bytes(b"old")
    assert seal_and_verify_campaign(pkg, specs)["ok"]
    assert "media/old.png" in _refusal(pkg, specs, exact_tree=True)

    (pkg / "POSTS" / "OLD").mkdir()
    (pkg / "POSTS" / "OLD" / "post.txt").write_text("Archived.\n", encoding="utf-8")
    assert "LEFTOVER_FILES: no listed post claims POSTS/OLD/post.txt" in _refusal(pkg, specs)
    assert (pkg / "POSTS" / "OLD" / "post.txt").exists()


def test_leftover_listing_stops_at_ten(tmp_path: Path):
    pkg, specs = _package(tmp_path)
    for number in range(13):
        (pkg / "POSTS" / f"x{number:02d}.txt").write_text("x", encoding="utf-8")
    text = _refusal(pkg, specs, exact_tree=True)
    assert "x09.txt, and 3 more" in text and "x10.txt" not in text


# 3. Reports must say pass


@pytest.mark.parametrize(
    "content",
    [
        "",
        "{}",
        "[]",
        "not json",
        '{"passed": false}',
        '{"ok": "true"}',
        '{"passed": 1}',
        '{"status": "NOT_EXECUTED"}',
        '{"passed": true, "status": "failed"}',
        '{"ok": true, "items": 3}',
    ],
)
def test_report_without_a_pass_signal_is_refused(tmp_path: Path, content: str):
    pkg, specs = _package(tmp_path)
    (pkg / "report.json").write_text(content, encoding="utf-8")
    text = _refusal(pkg, specs, required_reports=("report.json",))
    assert "report.json" in text and "REPORT_" in text
    assert not (pkg / "MANIFEST.json").exists()


@pytest.mark.parametrize("content", ['{"passed": true}', '{"ok": true}', '{"status": "OK"}'])
def test_passing_and_opaque_reports_are_recorded(tmp_path: Path, content: str):
    pkg, specs = _package(tmp_path)
    (pkg / "report.json").write_text(content, encoding="utf-8")
    (pkg / "notes.md").write_text("failed\n", encoding="utf-8")
    result = seal_and_verify_campaign(pkg, specs, required_reports=("report.json", "notes.md"))
    assert result["ok"], result["errors"]
    assert [(r["path"], r["outcome"]) for r in result["reports"]] == [
        ("report.json", "passed"),
        ("notes.md", "not_machine_readable"),
    ]
    assert result["reports"][0]["sha256"] == _sha(content.encode("utf-8"))


def test_report_digests_and_media_coverage(tmp_path: Path):
    pkg, specs = _package(tmp_path)
    (pkg / "media").mkdir()
    (pkg / "media" / "card.png").write_bytes(b"card")
    specs = [CampaignPostSpec(id="P1", post_path=_POST, media_path="media/card.png")]
    report = pkg / "qa.json"

    def write(items):
        report.write_text(json.dumps({"status": "passed", "items": items}), encoding="utf-8")

    write([{"path": "media/card.png", "sha256": _sha(b"older")}])
    assert "REPORT_OUTDATED: qa.json" in _refusal(pkg, specs, required_reports=("qa.json",))
    write([])
    assert "REPORT_INCOMPLETE" in _refusal(pkg, specs, required_reports=("qa.json",))
    write([{"path": "media/card.png", "sha256": _sha(b"card")}])
    assert seal_and_verify_campaign(pkg, specs, required_reports=("qa.json",))["ok"]


@pytest.mark.parametrize("name", ["ALL_POSTS.md", "CALENDAR.md"])
def test_a_run_cannot_supply_its_own_required_report(tmp_path: Path, name: str):
    pkg, specs = _package(tmp_path)
    result = seal_and_verify_campaign(pkg, specs, generate_docs=True, required_reports=[name])
    assert result["missing_reports"] == [name] and not result["sealed"]
    assert not (pkg / name).exists()
    assert seal_and_verify_campaign(pkg, specs, generate_docs=True)["ok"]
    assert seal_and_verify_campaign(pkg, specs, generate_docs=True, required_reports=[name])["ok"]

    # Nor may it replace the report it was given.
    (pkg / _POST).write_text("A longer text with more words.\n", encoding="utf-8")
    before = (pkg / name).read_bytes()
    assert f"REPORT_REWRITTEN: this run would replace {name}" in _refusal(
        pkg, specs, generate_docs=True, required_reports=[name]
    )
    assert (pkg / name).read_bytes() == before


@pytest.mark.parametrize(
    ("content", "error"),
    [
        ({"passed": False}, "REPORT_NOT_PASSED"),
        ({"passed": True, "items": [{"path": _POST, "sha256": "0" * 64}]}, "REPORT_OUTDATED"),
    ],
)
def test_verification_judges_the_reports_again(tmp_path: Path, content: dict, error: str):
    pkg, specs = _package(tmp_path)
    report = pkg / "check.json"
    report.write_text('{"passed": true}', encoding="utf-8")
    assert seal_and_verify_campaign(pkg, specs, required_reports=["check.json"])["ok"]

    # A failing report whose digest is entered everywhere still says that it failed.
    data = json.dumps(content).encode("utf-8")
    report.write_bytes(data)

    def enter(manifest):
        manifest["files"]["check.json"] = {"bytes": len(data), "sha256": _sha(data)}
        manifest["reports"][0]["sha256"] = _sha(data)

    errors = _edit_manifest(pkg, enter)
    assert any(e.startswith(error) for e in errors) and "REPORT_MISMATCH: check.json" in errors


def test_verification_checks_the_recorded_outcome(tmp_path: Path):
    pkg, specs = _package(tmp_path)
    (pkg / "notes.txt").write_text("Looks fine.", encoding="utf-8")
    assert seal_and_verify_campaign(pkg, specs, required_reports=["notes.txt"])["ok"]

    def promote(manifest):
        manifest["reports"][0]["outcome"] = "passed"

    assert _edit_manifest(pkg, promote) == ["REPORT_MISMATCH: notes.txt"]


# 4. Post state


def test_post_state_is_stored_in_the_manifest(tmp_path: Path):
    pkg, _ = _package(tmp_path)
    specs = [CampaignPostSpec(id="P1", post_path=_POST, state="DRAFT", approval_current=False)]
    assert seal_and_verify_campaign(pkg, specs)["ok"]
    entry = json.loads((pkg / "MANIFEST.json").read_text(encoding="utf-8"))["posts"][0]
    assert (entry["state"], entry["approval_current"]) == ("DRAFT", False)
    assert "approval_current" in "\n".join(
        _edit_manifest(pkg, lambda data: data["posts"][0].update(approval_current="yes"))
    )


# 5. The package carries the queue text


def test_queue_fingerprint_is_recomputed_from_exact_bytes(tmp_path: Path):
    text = "  Exact text\r\nwith edges.  \n\n"
    pkg, _ = _package(tmp_path, text)
    queued = content_fingerprint(text, (), ())
    specs = [CampaignPostSpec(id="P1", post_path=_POST, queue_fingerprint=queued)]
    result = seal_and_verify_campaign(pkg, specs)
    assert result["ok"], result["errors"]
    entry = json.loads((pkg / "MANIFEST.json").read_text(encoding="utf-8"))["posts"][0]
    assert entry["content_fingerprint"] == queued

    errors = _edit_manifest(pkg, lambda d: d["posts"][0].update(queue_fingerprint="sha256:" + "0" * 64))
    assert "QUEUE_FINGERPRINT_MISMATCH: P1" in errors
    stripped = [CampaignPostSpec(id="P1", post_path=_POST, queue_fingerprint="sha256:" + "0" * 64)]
    assert "QUEUE_FINGERPRINT_MISMATCH" in _refusal(pkg, stripped)


# 6. Tampering


@pytest.mark.parametrize("name", ["__pycache__/x.py", "sneaky.pyc", "extra.txt"])
def test_no_file_is_ignored(tmp_path: Path, name: str):
    pkg, _ = _sealed(tmp_path)
    assert verify_campaign_manifest(pkg, pkg / "MANIFEST.json")["ok"]
    (pkg / name).parent.mkdir(exist_ok=True)
    (pkg / name).write_text("x", encoding="utf-8")
    errors = _edit_manifest(pkg, lambda data: data.update(exclude_relpaths=[name]))
    assert f"UNEXPECTED_FILE: {name}" in errors


def test_directory_symlink_is_refused_and_reported(tmp_path: Path):
    pkg, specs = _sealed(tmp_path)
    os.symlink(pkg / "POSTS", pkg / "alias", target_is_directory=True)
    assert "UNSAFE_SYMLINK: alias" in verify_campaign_manifest(pkg, pkg / "MANIFEST.json")["errors"]
    assert "UNSAFE_SYMLINK: alias" in _refusal(pkg, specs)


def test_emptied_posts_counts_and_unlisted_files_are_detected(tmp_path: Path):
    pkg, _ = _sealed(tmp_path)
    errors = _edit_manifest(pkg, lambda data: data.update(posts=[]))
    assert "POST_COUNT_MISMATCH" in errors and any(e.startswith("NO_POSTS") for e in errors)

    (pkg / _POST).unlink()
    errors = _edit_manifest(pkg, lambda data: data.update(posts=[], post_count=0, files={}))
    assert any(e.startswith("NO_POSTS") for e in errors) and "FILE_COUNT_MISMATCH" in errors


def test_file_named_by_a_post_must_be_listed(tmp_path: Path):
    pkg, _ = _sealed(tmp_path)

    def drop(data):
        del data["files"][_POST]
        data["file_count"] = 0

    assert f"UNLISTED_POST_FILE: P1: {_POST}" in _edit_manifest(pkg, drop)


# 7. Malformed manifests


@pytest.mark.parametrize(
    "change",
    [
        lambda d: d.update(files=[]),
        lambda d: d.update(files={"a": 1}),
        lambda d: d.update(posts={}),
        lambda d: d.update(posts=[1]),
        lambda d: d["posts"][0].pop("post_path"),
        lambda d: d["posts"][0].update(urls=5),
        lambda d: d["posts"][0].update(id=["x"]),
        lambda d: d["posts"][0].update(media_path=7),
        lambda d: d["posts"][0].update(post_path="a\x00b"),
        lambda d: d["posts"][0].update(post_path="x" * 5000),
        lambda d: d["posts"][0].update(urls=["\ud800"]),
        lambda d: d.update(post_count="1"),
        lambda d: d.update(derived_documents=[]),
        lambda d: d.update(derived_documents={"calendar": 3}),
        lambda d: d.update(reports=[{}]),
        lambda d: d["posts"][0].update(approval_current=1),
        lambda d: d.update(generated_at_utc={}),
        lambda d: d.update(generated_at_utc=[]),
        lambda d: d.update(generated_at_utc=5),
        lambda d: d.pop("generated_at_utc"),
    ],
)
def test_malformed_manifest_gives_errors_not_a_traceback(tmp_path: Path, change):
    pkg, _ = _sealed(tmp_path)
    assert _edit_manifest(pkg, change)
    result = seal_and_verify_campaign(pkg, (), verify_only=True)
    assert result["ok"] is False and result["errors"]


@pytest.mark.parametrize("content", [b"\xff\xfe", b"[" * 100000, b"3"])
def test_unreadable_manifest_gives_errors(tmp_path: Path, content: bytes):
    pkg, _ = _sealed(tmp_path)
    (pkg / "MANIFEST.json").write_bytes(content)
    assert verify_campaign_manifest(pkg, pkg / "MANIFEST.json")["errors"]


# 8. Negative controls never touch the original


def test_negative_controls_leave_the_original_alone(tmp_path: Path):
    pkg, specs = _package(tmp_path)
    (pkg / "UNEXPECTED_EXTRA.txt").write_text("mine\n", encoding="utf-8")
    assert seal_and_verify_campaign(pkg, specs)["ok"]
    controls = run_negative_controls(pkg, pkg / "MANIFEST.json")
    assert len(controls) == 5 and all(item["passed"] for item in controls)
    assert (pkg / "UNEXPECTED_EXTRA.txt").read_text(encoding="utf-8") == "mine\n"


def test_negative_controls_refuse_a_package_with_symlinks(tmp_path: Path):
    pkg, _ = _sealed(tmp_path)
    os.symlink((pkg / _POST).resolve(), pkg / "UNEXPECTED_EXTRA.txt")
    original = (pkg / _POST).read_bytes()
    with pytest.raises(ValueError, match="plain files"):
        run_negative_controls(pkg, pkg / "MANIFEST.json")
    assert (pkg / _POST).read_bytes() == original


# 9. Seal order


def test_refusal_removes_only_a_manifest_that_no_longer_verifies(tmp_path: Path):
    pkg, specs = _sealed(tmp_path)
    before = (pkg / "MANIFEST.json").read_bytes()
    assert "missing required report" in _refusal(pkg, specs, required_reports=("no.json",))
    assert (pkg / "MANIFEST.json").read_bytes() == before

    (pkg / _POST).write_text("Changed.\n", encoding="utf-8")
    text = _refusal(pkg, specs, required_reports=("no.json",), generate_docs=True)
    assert "removed stale manifest MANIFEST.json" in text
    assert not (pkg / "MANIFEST.json").exists()
    assert not (pkg / "ALL_POSTS.md").exists()


def test_raised_refusal_also_removes_a_stale_manifest(tmp_path: Path):
    pkg, specs = _sealed(tmp_path)
    (pkg / _POST).unlink()
    with pytest.raises(FileNotFoundError, match="removed stale manifest"):
        seal_and_verify_campaign(pkg, specs)
    assert not (pkg / "MANIFEST.json").exists()


@pytest.mark.parametrize(
    "manifest", [_POST, "ALL_POSTS.md", "report.json", "other.json", "MANIFEST.txt"]
)
def test_manifest_may_not_replace_another_file(tmp_path: Path, manifest: str):
    pkg, specs = _package(tmp_path)
    (pkg / "report.json").write_text('{"passed": true}', encoding="utf-8")
    (pkg / "other.json").write_text('{"keep": 1}', encoding="utf-8")
    kept = {p: p.read_bytes() for p in pkg.rglob("*") if p.is_file()}
    text = _refusal(pkg, specs, manifest_relpath=manifest, required_reports=("report.json",))
    assert "MANIFEST_PATH" in text
    assert {p: p.read_bytes() for p in pkg.rglob("*") if p.is_file()} == kept


def test_custom_manifest_name_seals_and_leaves_no_temporary_file(tmp_path: Path):
    pkg, specs = _package(tmp_path)
    assert seal_and_verify_campaign(pkg, specs, manifest_relpath="sealed/M.json")["ok"]
    assert seal_and_verify_campaign(pkg, specs, manifest_relpath="sealed/M.json")["ok"]
    assert not list(pkg.rglob("*.tmp"))


def _snapshot(pkg: Path) -> dict[str, bytes]:
    return {p.relative_to(pkg).as_posix(): p.read_bytes() for p in pkg.rglob("*") if p.is_file()}


def _stale_manifest_bytes(tmp_path: Path) -> bytes:
    """A real manifest, of a package with another text."""
    other, specs = _package(tmp_path / "earlier", "An earlier post.\n")
    assert seal_and_verify_campaign(other, specs)["ok"]
    return (other / "MANIFEST.json").read_bytes()


@pytest.mark.parametrize("named", ["post", "image", "alt text", "report"])
def test_a_refusal_never_removes_an_input_that_looks_like_a_manifest(tmp_path: Path, named: str):
    rel = {
        "post": "POSTS/P1/post.json",
        "image": "media/card.json",
        "alt text": "POSTS/P1/alt.json",
        "report": "reports/check.json",
    }[named]
    pkg, _ = _package(tmp_path)
    (pkg / "media").mkdir()
    (pkg / "media" / "a.png").write_bytes(b"image")
    (pkg / "POSTS" / "P1" / "alt.txt").write_text("Alt text.", encoding="utf-8")
    (pkg / rel).parent.mkdir(exist_ok=True)
    (pkg / rel).write_bytes(_stale_manifest_bytes(tmp_path))
    spec = CampaignPostSpec(
        id="P1",
        post_path=rel if named == "post" else _POST,
        media_path=rel if named == "image" else "media/a.png",
        alt_text_path=rel if named == "alt text" else "POSTS/P1/alt.txt",
    )
    if named == "post":
        (pkg / _POST).unlink()
    reports = [rel] if named == "report" else []
    before = _snapshot(pkg)

    text = _refusal(pkg, [spec], manifest_relpath=rel, required_reports=reports)
    assert f"MANIFEST_PATH: {rel}" in text and "removed" not in text
    assert _snapshot(pkg) == before


def test_a_refusal_keeps_a_required_report_with_the_default_manifest_name(tmp_path: Path):
    pkg, specs = _package(tmp_path)
    (pkg / "MANIFEST.json").write_bytes(_stale_manifest_bytes(tmp_path))
    before = _snapshot(pkg)
    _refusal(pkg, specs, manifest_relpath="SEAL.json", required_reports=["MANIFEST.json"])
    assert _snapshot(pkg) == before

    # When nothing else claims it, the same file is a stale manifest and goes.
    (pkg / "stray" / "post.txt").parent.mkdir()
    (pkg / "stray" / "post.txt").write_text("x", encoding="utf-8")
    assert "removed stale manifest MANIFEST.json" in _refusal(pkg, specs)
    assert not (pkg / "MANIFEST.json").exists()


def _report_on(pkg: Path, *names: str) -> str:
    rel = "reports/inventory.json"
    items = [{"path": name, "sha256": _sha((pkg / name).read_bytes())} for name in names]
    (pkg / rel).parent.mkdir(exist_ok=True)
    (pkg / rel).write_text(json.dumps({"passed": True, "items": items}), encoding="utf-8")
    return rel


def test_a_report_on_the_record_is_refused_before_anything_is_written(tmp_path: Path):
    pkg, specs = _package(tmp_path)
    write_package_files(pkg, {"notes/a.txt": b"one"})
    report = _report_on(pkg, CREATED_RECORD)

    # Writing the documents changes the record, so the report cannot hold afterwards.
    before = _snapshot(pkg)
    text = _refusal(pkg, specs, required_reports=[report], generate_docs=True)
    assert f"REPORT_OUTDATED: {report}" in text and CREATED_RECORD in text
    assert _snapshot(pkg) == before

    # A run that writes nothing keeps the record as the report saw it.
    assert seal_and_verify_campaign(pkg, specs, required_reports=[report])["ok"]


def test_a_report_on_the_manifest_is_refused(tmp_path: Path):
    pkg, specs = _sealed(tmp_path)
    report = _report_on(pkg, "MANIFEST.json")
    before = _snapshot(pkg)
    text = _refusal(pkg, specs, required_reports=[report])
    assert f"REPORT_OUTDATED: {report}" in text and "MANIFEST.json" in text
    before.pop("MANIFEST.json")  # it no longer verified: the report itself was added
    assert _snapshot(pkg) == before


# 10. Calendar cells


def test_calendar_cells_keep_the_table_shape(tmp_path: Path):
    pkg, _ = _package(tmp_path)
    specs = [CampaignPostSpec(id="a|b`c", post_path=_POST, scheduled_date="x|\ny")]
    row = render_calendar_markdown(pkg, specs).split("\n")[4]
    assert row == "| x\\| y | a\\|b\\`c | 3 | none | 0 |"
    clean = [CampaignPostSpec(id="P|1", post_path=_POST)]
    assert "| `P\\|1` |" in render_calendar_markdown(pkg, clean)


# 12. Public path helpers


def test_public_path_helpers(tmp_path: Path):
    assert resolve_inside(tmp_path, "a/b") == tmp_path.resolve() / "a" / "b"
    assert resolve_writable_inside(tmp_path, "a/b") == tmp_path.resolve() / "a" / "b"
    with pytest.raises(ValueError):
        resolve_inside(tmp_path, "../a")
    (tmp_path / "f").write_text("x", encoding="utf-8")
    with pytest.raises(ValueError, match="through a file"):
        resolve_writable_inside(tmp_path, "f/b")


def _one_post_doc(tmp_path: Path, text: str) -> str:
    (tmp_path / "a.txt").write_text(text, encoding="utf-8")
    (tmp_path / "b.txt").write_text("Second post.", encoding="utf-8")
    specs = [CampaignPostSpec(id="p1", post_path="a.txt"), CampaignPostSpec(id="p2", post_path="b.txt")]
    return render_all_posts_markdown(tmp_path, specs)


@pytest.mark.parametrize(
    "line",
    [
        "```",
        "   ~~~~ python",
        "<!-- note",
        "<script>",
        "<PRE>",
        "<style",
        "<textarea>",
        "<?php",
        "<!DOCTYPE",
        "## p9",
        "#",
        "###### deep",
    ],
)
def test_a_post_that_opens_a_block_is_fenced(tmp_path: Path, line: str):
    text = f"Look:\n{line}\nEnd with ````` inside."
    assert f"\n\n``````text\n{text}\n``````\n\n---\n" in _one_post_doc(tmp_path, text)


@pytest.mark.parametrize(
    "text",
    ["#tea and #code", "Use `x` and ``y``.", "    ok\n    ```", "a ``` b", "####### seven", "a < b <3"],
)
def test_an_ordinary_post_keeps_its_look(tmp_path: Path, text: str):
    # The body is stripped, so only the first line loses its indent.
    assert f"\n\n{text.strip()}\n\n---\n" in _one_post_doc(tmp_path, text)


def test_drift_of_a_fenced_document_is_still_noticed(tmp_path: Path):
    (tmp_path / "a.txt").write_text("```\nunclosed", encoding="utf-8")
    specs = [CampaignPostSpec(id="p1", post_path="a.txt")]
    assert seal_and_verify_campaign(tmp_path, specs, generate_docs=True)["ok"]
    doc = tmp_path / "ALL_POSTS.md"
    assert "````text\n```\nunclosed\n````\n" in doc.read_text(encoding="utf-8")
    assert seal_and_verify_campaign(tmp_path, specs, verify_only=True)["ok"]
    doc.write_text(doc.read_text(encoding="utf-8").replace("unclosed", "changed"), encoding="utf-8")
    result = seal_and_verify_campaign(tmp_path, specs, verify_only=True)
    assert "DERIVED_DOC_DRIFT: ALL_POSTS.md" in result["errors"]
