"""End-to-end CLI tests for `howlwriter linkedin visual-qa` and `release-package`."""

from __future__ import annotations

import json
import struct
import zlib
from pathlib import Path

from howlwriter.cli.main import main
from howlwriter.linkedin import visual_qa
from tests.linkedin.helpers import check_envelope
from tests.linkedin.test_visual_qa import require_chromium


def _png_bytes(width: int, height: int, color: tuple[int, int, int] = (20, 40, 80)) -> bytes:
    row = b"\x00" + bytes(color) * width
    raw = zlib.compress(row * height)

    def chunk(tag: bytes, payload: bytes) -> bytes:
        crc = zlib.crc32(tag + payload) & 0xFFFFFFFF
        return struct.pack(">I", len(payload)) + tag + payload + struct.pack(">I", crc)

    ihdr = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", ihdr) + chunk(b"IDAT", raw) + chunk(b"IEND", b"")


_CLEAN_CARD_HTML = """<!doctype html>
<html>
<head><meta charset="utf-8"><style>
  html, body { margin: 0; padding: 0; width: 1080px; height: 1350px; overflow: hidden; }
  h1 { margin: 40px; font-size: 36px; }
</style></head>
<body><h1>Clean Card</h1></body>
</html>
"""

_OVERFLOW_CARD_HTML = """<!doctype html>
<html>
<head><meta charset="utf-8"><style>
  html, body { margin: 0; padding: 0; }
  .wide { width: 1400px; height: 100px; }
</style></head>
<body><div class="wide">Too wide</div></body>
</html>
"""


def _run_linkedin(capsys, *argv: str, expect: int = 0):
    code = main(["linkedin", *argv])
    captured = capsys.readouterr()
    assert code == expect, captured.out + captured.err
    return captured


def _run_linkedin_json(capsys, subcommand: str, *argv: str, expect: int = 0, status: str | None = None):
    if status is None:
        status = "ok" if expect == 0 else "blocked"
    out = _run_linkedin(capsys, *argv, "--json", expect=expect).out
    return check_envelope(json.loads(out), subcommand, status)


def test_visual_qa_cli_pass_fail_html_dir_and_repo_fallback(tmp_path: Path, capsys):
    require_chromium()
    img_ok = tmp_path / "good.png"
    img_ok.write_bytes(_png_bytes(800, 1000))
    img_bad = tmp_path / "tiny.png"
    img_bad.write_bytes(_png_bytes(100, 100))

    html_dir = tmp_path / "cards"
    html_dir.mkdir()
    (html_dir / "01_clean.html").write_text(_CLEAN_CARD_HTML, encoding="utf-8")
    report_file = tmp_path / "qa.json"

    data_ok = _run_linkedin_json(
        capsys,
        "visual-qa",
        "visual-qa",
        "--image",
        f"EFN_01={img_ok}",
        "--html-dir",
        str(html_dir),
        "--report",
        str(report_file),
        "--viewport",
        "1080x1350",
        expect=0,
    )
    assert data_ok["passed"] is True
    assert data_ok["count"] == 1
    assert data_ok["dom_qa"]["count"] == 1
    assert report_file.is_file()

    data_bad = _run_linkedin_json(
        capsys,
        "visual-qa",
        "visual-qa",
        "--image",
        f"TINY={img_bad}",
        expect=3,
    )
    assert data_bad["passed"] is False

    # --package-dir scans media/ and html/ automatically
    pkg_dir = tmp_path / "scan_pkg"
    (pkg_dir / "media").mkdir(parents=True)
    (pkg_dir / "html").mkdir(parents=True)
    (pkg_dir / "media" / "card.png").write_bytes(_png_bytes(800, 1000))
    (pkg_dir / "html" / "card.html").write_text(_CLEAN_CARD_HTML, encoding="utf-8")
    pkg_qa = _run_linkedin_json(
        capsys,
        "visual-qa",
        "visual-qa",
        "--package-dir",
        str(pkg_dir),
        expect=0,
    )
    assert pkg_qa["passed"] is True
    assert pkg_qa["count"] == 1
    assert pkg_qa["dom_qa"]["count"] == 1

    # Defective HTML fails visual-qa with exit 3
    bad_html = tmp_path / "overflow.html"
    bad_html.write_text(_OVERFLOW_CARD_HTML, encoding="utf-8")
    bad = _run_linkedin_json(capsys, "visual-qa", "visual-qa", "--html", f"BAD={bad_html}", expect=3)
    assert bad["passed"] is False and bad["status"] == "failed"

    # Fallback to --repo media when neither --image nor --html/--html-dir is passed
    repo = tmp_path / "repo"
    _run_linkedin(capsys, "--repo", str(repo), "init", expect=0)
    media_img = repo / "media" / "card.png"
    media_img.write_bytes(_png_bytes(800, 1000))
    text_file = tmp_path / "post.txt"
    text_file.write_text("Post with media.", encoding="utf-8")
    _run_linkedin(
        capsys,
        "--repo",
        str(repo),
        "add",
        "--title",
        "With Card",
        "--text-file",
        str(text_file),
        "--image",
        str(media_img),
        "--alt",
        "Card alt text",
        expect=0,
    )
    repo_qa = _run_linkedin_json(capsys, "visual-qa", "--repo", str(repo), "visual-qa", expect=0)
    assert repo_qa["passed"] is True
    assert repo_qa["count"] == 1


def test_visual_qa_cli_degrades_without_playwright_and_pillow(tmp_path: Path, capsys, monkeypatch):
    img = tmp_path / "good.png"
    img.write_bytes(_png_bytes(800, 1000))
    html = tmp_path / "card.html"
    html.write_text(_OVERFLOW_CARD_HTML, encoding="utf-8")

    monkeypatch.setattr(visual_qa, "Image", None)
    monkeypatch.setattr(visual_qa, "ImageDraw", None)
    monkeypatch.setattr(visual_qa.importlib.util, "find_spec", lambda name: None)

    data = _run_linkedin_json(
        capsys,
        "visual-qa",
        "visual-qa",
        "--image",
        f"P1={img}",
        "--html",
        f"H1={html}",
        "--mobile-preview-dir",
        str(tmp_path / "mob"),
        "--contact-sheet",
        str(tmp_path / "sheet.png"),
        expect=3,
    )
    assert data["passed"] is False
    assert data["status"] == "not_executed" and data["reason"] == "playwright_unavailable"
    assert data["pillow_available"] is False
    assert data["dom_qa"]["status"] == "skipped"
    assert data["dom_qa"]["passed"] is None

    text = _run_linkedin(capsys, "visual-qa", "--html", f"H1={html}", expect=3).out
    assert "visual-qa: NOT EXECUTED: playwright_unavailable" in text

    # Without HTML cards, a missing Pillow changes nothing.
    text = _run_linkedin(capsys, "visual-qa", "--image", f"P1={img}", expect=0).out
    assert "visual-qa: PASSED" in text


def test_visual_qa_cli_empty_source_is_not_executed(tmp_path: Path, capsys, monkeypatch):
    monkeypatch.delenv("HOWLWRITER_LINKEDIN_REPO", raising=False)
    empty = tmp_path / "empty"
    empty.mkdir()
    repo = tmp_path / "repo"
    _run_linkedin(capsys, "--repo", str(repo), "init")
    report_file = tmp_path / "qa.json"

    for argv in (
        ["visual-qa", "--package-dir", str(empty)],
        ["visual-qa", "--html-dir", str(empty)],
        ["--repo", str(repo), "visual-qa"],
    ):
        data = _run_linkedin_json(capsys, "visual-qa", *argv, "--report", str(report_file), expect=3)
        assert data["status"] == "not_executed" and data["passed"] is False, argv
        assert json.loads(report_file.read_text(encoding="utf-8"))["status"] == "not_executed"
        report_file.unlink()
        text = _run_linkedin(capsys, *argv, expect=3).out
        assert "visual-qa: NOT EXECUTED: no image or html card was checked" in text

    # Naming no source at all is a usage error, not a QA run.
    captured = _run_linkedin(capsys, "visual-qa", expect=1)
    assert "no images or HTML files given" in captured.out + captured.err


def test_release_package_cli_says_when_visual_qa_did_not_run(tmp_path: Path, capsys, monkeypatch):
    pkg = tmp_path / "pkg"
    (pkg / "POSTS" / "P1").mkdir(parents=True)
    (pkg / "POSTS" / "P1" / "post.txt").write_text("Card post.\n", encoding="utf-8")
    (pkg / "html").mkdir()
    (pkg / "html" / "card.html").write_text(_CLEAN_CARD_HTML, encoding="utf-8")
    spec_file = tmp_path / "spec.json"
    spec_file.write_text(json.dumps([{"id": "P1", "post_path": "POSTS/P1/post.txt"}]), encoding="utf-8")
    monkeypatch.setattr(visual_qa.importlib.util, "find_spec", lambda name: None)
    argv = ["release-package", "--package-dir", str(pkg), "--spec", str(spec_file), "--visual-qa"]

    blocked = _run_linkedin_json(capsys, "release-package", *argv, expect=3)
    assert blocked["sealed"] is False
    assert blocked["errors"] == [
        "visual QA did not run (playwright_unavailable); manifest was not sealed"
    ]
    text = _run_linkedin(capsys, *argv, expect=3).out
    assert "visual QA did not run (playwright_unavailable)" in text
    assert not (pkg / "MANIFEST.json").exists()


def test_visual_qa_cli_reports_package_relative_paths_and_script_notes(tmp_path: Path, capsys):
    require_chromium()
    pkg = tmp_path / "pkg"
    (pkg / "media").mkdir(parents=True)
    (pkg / "html").mkdir()
    (pkg / "media" / "card.png").write_bytes(_png_bytes(800, 1000))
    extra = '<img src="../media/card.png" width="80"><script></script></body>'
    (pkg / "html" / "card.html").write_text(
        _CLEAN_CARD_HTML.replace("</body>", extra), encoding="utf-8"
    )

    data = _run_linkedin_json(capsys, "visual-qa", "visual-qa", "--package-dir", str(pkg))
    assert data["items"][0]["path"] == "media/card.png"
    assert data["dom_qa"]["items"][0]["path"] == "html/card.html"
    assert str(tmp_path) not in json.dumps(data)
    text = _run_linkedin(capsys, "visual-qa", "--package-dir", str(pkg)).out
    assert "note: card contains a script element; scripts were not run" in text


def test_release_package_cli_with_spec_docs_visual_qa_and_verify_only(tmp_path: Path, capsys):
    require_chromium()
    pkg = tmp_path / "pkg"
    post_dir = pkg / "POSTS" / "EFN_01"
    post_dir.mkdir(parents=True)
    (post_dir / "post.txt").write_text("Deterministic campaign release check works.\n", encoding="utf-8")
    (post_dir / "alt_text.txt").write_text("Diagram card.\n", encoding="utf-8")
    (pkg / "media").mkdir()
    (pkg / "media" / "card.png").write_bytes(_png_bytes(800, 1000))
    (pkg / "html").mkdir()
    (pkg / "html" / "card.html").write_text(_CLEAN_CARD_HTML, encoding="utf-8")

    spec_file = tmp_path / "spec.json"
    spec_file.write_text(
        json.dumps(
            [
                {
                    "id": "EFN_01",
                    "post_path": "POSTS/EFN_01/post.txt",
                    "urls": ["https://example.com/ref"],
                    "media_path": "media/card.png",
                    "alt_text_path": "POSTS/EFN_01/alt_text.txt",
                    "scheduled_date": "2026-12-22",
                }
            ]
        ),
        encoding="utf-8",
    )

    # Missing required report -> exit 3, MANIFEST.json not written
    blocked = _run_linkedin_json(
        capsys,
        "release-package",
        "release-package",
        "--package-dir",
        str(pkg),
        "--spec",
        str(spec_file),
        "--require-report",
        "VERIFICATION/missing.md",
        expect=3,
    )
    assert blocked["ok"] is False
    assert blocked["sealed"] is False
    assert blocked["missing_reports"] == ["VERIFICATION/missing.md"]
    assert not (pkg / "MANIFEST.json").exists()

    # Full run with --generate-docs and --visual-qa -> exit 0, MANIFEST sealed last
    sealed = _run_linkedin_json(
        capsys,
        "release-package",
        "release-package",
        "--package-dir",
        str(pkg),
        "--spec",
        str(spec_file),
        "--generate-docs",
        "--visual-qa",
        expect=0,
    )
    assert sealed["ok"] is True
    assert sealed["sealed"] is True
    assert sealed["generated_docs"]["word_counts"] == {"EFN_01": 5}
    assert sealed["visual_qa"]["passed"] is True
    assert len(sealed["negative_controls"]) == 5
    assert all(ctrl["passed"] for ctrl in sealed["negative_controls"])

    manifest = json.loads((pkg / "MANIFEST.json").read_text(encoding="utf-8"))
    assert "VERIFICATION/visual_qa_report.json" in manifest["files"]
    assert "ALL_POSTS.md" in manifest["files"]
    assert "CALENDAR.md" in manifest["files"]

    # --verify-only passes on untouched sealed package
    vo_ok = _run_linkedin_json(
        capsys,
        "release-package",
        "release-package",
        "--package-dir",
        str(pkg),
        "--verify-only",
        expect=0,
    )
    assert vo_ok["ok"] is True
    assert vo_ok["sealed"] is False

    # Tampering a sealed post causes --verify-only to exit 3
    (post_dir / "post.txt").write_text("Tampered post body.\n", encoding="utf-8")
    vo_bad = _run_linkedin_json(
        capsys,
        "release-package",
        "release-package",
        "--package-dir",
        str(pkg),
        "--verify-only",
        expect=3,
    )
    assert vo_bad["ok"] is False
    assert vo_bad["verification"]["ok"] is False


def test_release_package_cli_visual_qa_failure_refuses_to_seal(tmp_path: Path, capsys):
    pkg = tmp_path / "bad_pkg"
    post_dir = pkg / "POSTS" / "P1"
    post_dir.mkdir(parents=True)
    (post_dir / "post.txt").write_text("Post with tiny image.\n", encoding="utf-8")
    (pkg / "media").mkdir()
    (pkg / "media" / "tiny.png").write_bytes(_png_bytes(100, 100))

    spec_file = tmp_path / "spec.json"
    spec_file.write_text(
        json.dumps([{"id": "P1", "post_path": "POSTS/P1/post.txt", "media_path": "media/tiny.png"}]),
        encoding="utf-8",
    )

    blocked = _run_linkedin_json(
        capsys,
        "release-package",
        "release-package",
        "--package-dir",
        str(pkg),
        "--spec",
        str(spec_file),
        "--visual-qa",
        expect=3,
    )
    assert blocked["ok"] is False
    assert blocked["sealed"] is False
    assert blocked["visual_qa"]["passed"] is False
    assert not (pkg / "MANIFEST.json").exists()


def test_release_package_cli_from_repo_materializes_and_seals(tmp_path: Path, capsys):
    repo = tmp_path / "repo"
    _run_linkedin(capsys, "--repo", str(repo), "init", expect=0)

    (repo / "media" / "sub_a").mkdir(parents=True)
    (repo / "media" / "sub_b").mkdir(parents=True)
    img_a = repo / "media" / "sub_a" / "card.png"
    img_b = repo / "media" / "sub_b" / "card.png"
    img_a.write_bytes(_png_bytes(800, 1000, (10, 20, 30)))
    img_b.write_bytes(_png_bytes(800, 1000, (40, 50, 60)))

    t1 = tmp_path / "t1.txt"
    t2 = tmp_path / "t2.txt"
    t3 = tmp_path / "t3.txt"
    t1.write_text("First active campaign post body.", encoding="utf-8")
    t2.write_text("Second active campaign post body here.", encoding="utf-8")
    t3.write_text("Archived post should be excluded.", encoding="utf-8")

    _run_linkedin(
        capsys,
        "--repo",
        str(repo),
        "add",
        "--title",
        "Post One",
        "--text-file",
        str(t1),
        "--date",
        "2099-01-05",
        "--url",
        "https://example.com/1",
        "--image",
        str(img_a),
        "--alt",
        "Alt one",
        expect=0,
    )
    _run_linkedin(
        capsys,
        "--repo",
        str(repo),
        "add",
        "--title",
        "Post Two",
        "--text-file",
        str(t2),
        "--date",
        "2099-01-06",
        "--image",
        str(img_b),
        "--alt",
        "Alt two",
        expect=0,
    )
    archived = _run_linkedin_json(
        capsys,
        "add",
        "--repo",
        str(repo),
        "add",
        "--title",
        "Post Archived",
        "--text-file",
        str(t3),
        expect=0,
    )
    _run_linkedin(capsys, "--repo", str(repo), "archive", archived["id"], expect=0)

    out_pkg = tmp_path / "exported_pkg"
    res = _run_linkedin_json(
        capsys,
        "release-package",
        "--repo",
        str(repo),
        "release-package",
        "--package-dir",
        str(out_pkg),
        "--from-repo",
        "--generate-docs",
        "--visual-qa",
        expect=0,
    )
    assert res["ok"] is True
    assert res["sealed"] is True
    assert res["verification"]["checked_posts"] == 2
    assert (out_pkg / "ALL_POSTS.md").is_file()
    assert (out_pkg / "CALENDAR.md").is_file()
    assert (out_pkg / "MANIFEST.json").is_file()
    assert (out_pkg / "VERIFICATION" / "visual_qa_report.json").is_file()
    # Both colliding filenames (card.png) were copied safely without overwriting
    media_files = sorted(p.name for p in (out_pkg / "media").glob("*.png"))
    assert len(media_files) == 2
    assert archived["id"] not in (out_pkg / "ALL_POSTS.md").read_text(encoding="utf-8")


def test_interop_includes_visual_qa_and_release_package(capsys):
    assert main(["interop", "--json"]) == 0
    descriptor = json.loads(capsys.readouterr().out)
    commands = {tuple(c["path"]): c for c in descriptor["commands"]}
    for sub in ("visual-qa", "release-package"):
        entry = commands[("linkedin", sub)]
        assert entry["json"] is True
        assert entry["emits"] == ["howl.result/v1"]
    assert "visual-qa" in descriptor["exit_codes"]["3"]
    assert "release-package" in descriptor["exit_codes"]["3"]


def test_release_package_from_repo_security_guards(tmp_path: Path, capsys):
    import os

    repo = tmp_path / "repo"
    _run_linkedin(capsys, "--repo", str(repo), "init", expect=0)
    text_file = tmp_path / "post.txt"
    text_file.write_text("Security guard check post.", encoding="utf-8")
    img = repo / "media" / "card.png"
    img.write_bytes(_png_bytes(800, 1000))
    post = _run_linkedin_json(
        capsys,
        "add",
        "--repo",
        str(repo),
        "add",
        "--title",
        "Guard",
        "--text-file",
        str(text_file),
        "--image",
        str(img),
        "--alt",
        "Card",
        expect=0,
    )

    # 1. --package-dir overlapping --repo is refused
    err_overlap = _run_linkedin(
        capsys,
        "--repo",
        str(repo),
        "release-package",
        "--package-dir",
        str(repo / "out"),
        "--from-repo",
        expect=1,
    ).err
    assert "separate from --repo" in err_overlap

    # 2. Symlinked POSTS/ directory in --package-dir is refused before overwriting outside
    outside = tmp_path / "outside"
    outside.mkdir()
    evil_pkg = tmp_path / "evil_pkg"
    evil_pkg.mkdir()
    os.symlink(outside, evil_pkg / "POSTS")
    err_symlink = _run_linkedin(
        capsys,
        "--repo",
        str(repo),
        "release-package",
        "--package-dir",
        str(evil_pkg),
        "--from-repo",
        expect=1,
    ).err
    assert "symlink" in err_symlink.lower() or "escapes" in err_symlink.lower()
    assert list(outside.iterdir()) == []

    # 3. Symlinked VERIFICATION/ directory with --visual-qa is refused before writing report
    evil_ver_pkg = tmp_path / "evil_ver_pkg"
    evil_ver_pkg.mkdir()
    os.symlink(outside, evil_ver_pkg / "VERIFICATION")
    err_ver = _run_linkedin(
        capsys,
        "--repo",
        str(repo),
        "release-package",
        "--package-dir",
        str(evil_ver_pkg),
        "--from-repo",
        "--visual-qa",
        expect=1,
    ).err
    assert "symlink" in err_ver.lower() or "escapes" in err_ver.lower()
    assert list(outside.iterdir()) == []

    # 4. Repo media sha256 mismatch is refused
    img.write_bytes(_png_bytes(800, 1000, (99, 10, 10)))
    err_sha = _run_linkedin(
        capsys,
        "--repo",
        str(repo),
        "release-package",
        "--package-dir",
        str(tmp_path / "sha_pkg"),
        "--from-repo",
        expect=1,
    ).err
    assert "sha256" in err_sha.lower()

    # 5. Symlinked repo media file escaping media/ is refused
    secret_file = repo / "publisher.yaml"
    assert secret_file.is_file()
    img.unlink()
    os.symlink(secret_file, img)
    err_escape = _run_linkedin(
        capsys,
        "--repo",
        str(repo),
        "release-package",
        "--package-dir",
        str(tmp_path / "esc_pkg"),
        "--from-repo",
        expect=1,
    ).err
    assert post["id"] in err_escape and "symlink" in err_escape.lower()
