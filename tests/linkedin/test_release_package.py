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
    run_negative_controls,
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
