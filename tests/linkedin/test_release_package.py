"""Tests for LinkedIn campaign release manifest and negative-control verification."""

from __future__ import annotations

import json
import os
from pathlib import Path

import pytest

from howlwriter.linkedin.release_package import (
    CAMPAIGN_MANIFEST_SCHEMA,
    CampaignPostSpec,
    build_campaign_manifest,
    generate_campaign_docs,
    render_all_posts_markdown,
    render_calendar_markdown,
    run_negative_controls,
    seal_and_verify_campaign,
    verify_campaign_manifest,
    write_campaign_manifest,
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
    with pytest.raises(ValueError, match="symlink escapes"):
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


def test_negative_controls_do_not_mutate_original_through_absolute_symlink(tmp_path: Path):
    pkg = tmp_path / "symlink_pkg"
    real_dir = pkg / "REAL"
    post_dir = pkg / "POSTS" / "P1"
    real_dir.mkdir(parents=True)
    post_dir.mkdir(parents=True)
    real_post = real_dir / "post.txt"
    original_text = "Canonical untouched post text.\n"
    real_post.write_text(original_text, encoding="utf-8")
    link_post = post_dir / "post.txt"
    os.symlink(real_post.resolve(), link_post)

    specs = [CampaignPostSpec(id="P1", post_path="POSTS/P1/post.txt")]
    manifest = build_campaign_manifest(pkg, specs)
    manifest_path = pkg / "MANIFEST.json"
    write_campaign_manifest(manifest, manifest_path)

    controls = run_negative_controls(pkg, manifest_path)
    assert len(controls) == 5
    # The original sealed file must remain byte-for-byte identical.
    assert real_post.read_text(encoding="utf-8") == original_text
    by_name = {item["name"]: item for item in controls}
    assert by_name["altered_post_body"]["passed"] is True

    # Parent-directory symlink + nested leaf symlink must not unlink or write the original tree.
    nested_pkg = tmp_path / "nested_symlink_pkg"
    real_sub = nested_pkg / "REAL_DIR"
    real_sub.mkdir(parents=True)
    actual = nested_pkg / "actual.txt"
    actual.write_text(original_text, encoding="utf-8")
    os.symlink(actual.resolve(), real_sub / "post.txt")
    (nested_pkg / "POSTS").mkdir()
    os.symlink(real_sub.resolve(), nested_pkg / "POSTS" / "P1")
    nested_manifest = nested_pkg / "MANIFEST.json"
    write_campaign_manifest(build_campaign_manifest(nested_pkg, specs), nested_manifest)
    nested_controls = run_negative_controls(nested_pkg, nested_manifest)
    nested_by_name = {item["name"]: item for item in nested_controls}
    assert nested_by_name["altered_post_body"]["passed"] is False
    assert "symlink directory" in nested_by_name["altered_post_body"]["errors"][0]
    assert actual.read_text(encoding="utf-8") == original_text
    assert (real_sub / "post.txt").is_symlink()
