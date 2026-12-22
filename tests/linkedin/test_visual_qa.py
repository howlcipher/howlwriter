"""Tests for LinkedIn visual QA helpers and graceful Pillow degradation."""

from __future__ import annotations

import json
import struct
import zlib
from pathlib import Path

import pytest

from howlwriter.linkedin import visual_qa


def _png_bytes(width: int, height: int, color: tuple[int, int, int] = (20, 40, 80)) -> bytes:
    row = b"\x00" + bytes(color) * width
    raw = zlib.compress(row * height)

    def chunk(tag: bytes, payload: bytes) -> bytes:
        crc = zlib.crc32(tag + payload) & 0xFFFFFFFF
        return struct.pack(">I", len(payload)) + tag + payload + struct.pack(">I", crc)

    ihdr = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", ihdr) + chunk(b"IDAT", raw) + chunk(b"IEND", b"")


def test_dimension_and_aspect_ratio_checks(tmp_path: Path):
    good = tmp_path / "good_4x5.png"
    good.write_bytes(_png_bytes(800, 1000))
    res = visual_qa.check_image_dimensions(good)
    assert res["passed"] is True
    assert res["width"] == 800 and res["height"] == 1000

    weird_ratio = tmp_path / "skinny.png"
    weird_ratio.write_bytes(_png_bytes(300, 1200))
    bad = visual_qa.check_image_dimensions(weird_ratio, min_edge=200)
    assert bad["passed"] is False
    assert any("aspect ratio" in p for p in bad["problems"])

    small = tmp_path / "small.png"
    small.write_bytes(_png_bytes(100, 100))
    small_res = visual_qa.check_image_dimensions(small)
    assert small_res["passed"] is False
    assert any("shortest edge" in p for p in small_res["problems"])

    corrupt = tmp_path / "corrupt.png"
    corrupt.write_bytes(b"not-a-png")
    corrupt_res = visual_qa.check_image_dimensions(corrupt)
    assert corrupt_res["passed"] is False
    assert "unsupported or corrupted image header" in corrupt_res["problems"]

    missing_res = visual_qa.check_image_dimensions(tmp_path / "missing.png")
    assert missing_res["passed"] is False and missing_res["problems"] == ["file not found"]


def test_mobile_preview_contact_sheet_and_qa_report(tmp_path: Path):
    p1 = tmp_path / "p1.png"
    p2 = tmp_path / "p2.png"
    p1.write_bytes(_png_bytes(800, 1000, (15, 27, 45)))
    p2.write_bytes(_png_bytes(800, 800, (246, 242, 234)))

    preview = tmp_path / "mobile" / "p1_mobile.png"
    prev_res = visual_qa.generate_mobile_preview(p1, preview, width=360)
    if visual_qa.pillow_available():
        assert prev_res["status"] == "ok"
        assert prev_res["width"] == 360 and prev_res["height"] == 450
        assert preview.is_file()
    else:
        assert prev_res["status"] == "skipped"

    report_path = tmp_path / "qa_report.json"
    sheet_path = tmp_path / "contact_sheet.png"
    report = visual_qa.build_qa_report(
        [("EFN_01", p1), ("EFN_02", p2)],
        output_path=report_path,
        mobile_preview_dir=tmp_path / "mobile_all",
        contact_sheet_path=sheet_path,
    )
    assert report["passed"] is True
    assert report["count"] == 2
    assert report_path.is_file()
    parsed = json.loads(report_path.read_text(encoding="utf-8"))
    assert parsed["passed"] is True


def test_graceful_degradation_when_pillow_is_absent(tmp_path: Path, monkeypatch):
    img = tmp_path / "card.png"
    img.write_bytes(_png_bytes(800, 1000))

    monkeypatch.setattr(visual_qa, "Image", None)
    monkeypatch.setattr(visual_qa, "ImageDraw", None)
    assert visual_qa.pillow_available() is False

    # Pure-Python header dimension checks must still pass without Pillow
    dim = visual_qa.check_image_dimensions(img)
    assert dim["passed"] is True and dim["width"] == 800

    prev = visual_qa.generate_mobile_preview(img, tmp_path / "out.png")
    assert prev["status"] == "skipped" and prev["reason"] == "pillow_unavailable"

    sheet = visual_qa.build_contact_sheet([("EFN_01", img)], tmp_path / "sheet.png")
    assert sheet["status"] == "skipped" and sheet["reason"] == "pillow_unavailable"

    report = visual_qa.build_qa_report(
        [("EFN_01", img)],
        mobile_preview_dir=tmp_path / "mob",
        contact_sheet_path=tmp_path / "sheet.png",
    )
    assert report["pillow_available"] is False
    assert report["passed"] is True
    assert report["items"][0]["mobile_preview"]["status"] == "skipped"
    assert report["contact_sheet"]["status"] == "skipped"


def _chromium_available() -> bool:
    if not visual_qa.playwright_available():
        return False
    try:
        sync_playwright = visual_qa._load_sync_playwright()
        with sync_playwright() as pw:
            browser = pw.chromium.launch(headless=True)
            browser.close()
        return True
    except Exception:
        return False


_CLEAN_HTML = """<!doctype html>
<html>
<head>
<meta charset="utf-8">
<style>
  * { box-sizing: border-box; }
  html, body { margin: 0; padding: 0; width: 1080px; height: 1350px; overflow: hidden; background: #fff; }
  .card { position: relative; width: 1080px; height: 1350px; padding: 48px; font-family: sans-serif; }
  h1 { margin: 0 0 24px 0; font-size: 40px; line-height: 1.2; }
  .sub { position: absolute; left: 48px; top: 130px; font-size: 22px; }
  .pill {
    position: absolute;
    left: 340px;
    top: 380px;
    width: 240px;
    height: 48px;
    line-height: 48px;
    text-align: center;
    border-radius: 24px;
    background: #e8eef7;
    font-size: 18px;
  }
  .gap-pill {
    position: absolute;
    left: 410px;
    top: 760px;
    width: 180px;
    height: 44px;
    line-height: 44px;
    text-align: center;
    background: #e8f7ee;
    font-size: 16px;
  }
</style>
</head>
<body>
  <div class="card">
    <h1>Clean Campaign Card</h1>
    <div class="sub" data-qa-label="subtitle">Deterministic layout verification</div>
    <svg viewBox="0 0 540 500" width="900" height="833" style="position:absolute; left:90px; top:240px;">
      <g transform="translate(10, 10)">
        <!-- Concave U-shaped polyline: pill sits inside the bend without touching any segment -->
        <polyline id="u-curve" points="40,40 40,240 480,240 480,40"
                  fill="none" stroke="#1d4ed8" stroke-width="4" />
        <!-- Disconnected multi-subpath: gap-pill sits in the gap between M subpaths -->
        <path id="split-path" d="M 40 330 L 140 330 M 360 330 L 480 330"
              fill="none" stroke="#0f766e" stroke-width="4" />
        <line id="baseline" x1="40" y1="420" x2="480" y2="420" stroke="#64748b" stroke-width="2" />
        <text x="40" y="460" font-size="16" fill="#0f172a">Footer Axis Label</text>
      </g>
    </svg>
    <div class="pill" data-qa-pill="concave-bend">Inside Concave Bend</div>
    <div class="gap-pill" data-qa-pill="subpath-gap">Subpath Gap</div>
  </div>
</body>
</html>
"""

_OVERFLOW_HTML = """<!doctype html>
<html>
<head><meta charset="utf-8"><style>
  html, body { margin: 0; padding: 0; }
  .wide { width: 1300px; height: 200px; background: #fee; }
</style></head>
<body><div class="wide">Too wide for 1080px viewport</div></body>
</html>
"""

_LABEL_OVERLAP_HTML = """<!doctype html>
<html>
<head><meta charset="utf-8"><style>
  html, body { margin: 0; padding: 0; width: 1080px; height: 1350px; }
  h1 { position: absolute; left: 80px; top: 80px; margin: 0; font-size: 36px; }
  .dup { position: absolute; left: 90px; top: 85px; font-size: 28px; }
</style></head>
<body>
  <h1>Primary Headline</h1>
  <div class="dup" data-qa-label="colliding">Overlapping Label</div>
</body>
</html>
"""

_LINE_LABEL_COLLISION_HTML = """<!doctype html>
<html>
<head><meta charset="utf-8"><style>
  html, body { margin: 0; padding: 0; width: 1080px; height: 1350px; }
</style></head>
<body>
  <svg width="900" height="500" style="position:absolute; left:60px; top:100px;">
    <line id="diag" x1="50" y1="150" x2="600" y2="150" stroke="#dc2626" stroke-width="4" />
    <text x="150" y="156" font-size="28" fill="#111">Text Struck By Line</text>
  </svg>
</body>
</html>
"""

_PILL_POLYLINE_OVERLAP_HTML = """<!doctype html>
<html>
<head><meta charset="utf-8"><style>
  html, body { margin: 0; padding: 0; width: 1080px; height: 1350px; }
  .pill {
    position: absolute;
    left: 220px;
    top: 230px;
    width: 220px;
    height: 48px;
    background: #fde68a;
  }
</style></head>
<body>
  <svg width="900" height="500" style="position:absolute; left:60px; top:100px;">
    <polyline id="series" points="40,150 500,150 500,320" fill="none" stroke="#1d4ed8" stroke-width="4" />
  </svg>
  <div class="pill" data-qa-pill="hit">Crossed Pill</div>
</body>
</html>
"""


@pytest.mark.skipif(not _chromium_available(), reason="Playwright Chromium binary unavailable")
def test_dom_qa_clean_and_all_four_defect_classes(tmp_path: Path):
    clean = tmp_path / "clean.html"
    clean.write_text(_CLEAN_HTML, encoding="utf-8")
    res_clean = visual_qa.check_html_dom_qa(clean)
    assert res_clean["status"] == "ok"
    assert res_clean["passed"] is True
    assert res_clean["problems"] == []
    assert res_clean["checks"]["overflow"] == []
    assert res_clean["checks"]["label_overlaps"] == []
    assert res_clean["checks"]["line_label_collisions"] == []
    assert res_clean["checks"]["pill_polyline_overlaps"] == []

    overflow = tmp_path / "overflow.html"
    overflow.write_text(_OVERFLOW_HTML, encoding="utf-8")
    res_ov = visual_qa.check_html_dom_qa(overflow)
    assert res_ov["status"] == "failed" and res_ov["passed"] is False
    assert res_ov["checks"]["overflow"]

    label_ov = tmp_path / "label_overlap.html"
    label_ov.write_text(_LABEL_OVERLAP_HTML, encoding="utf-8")
    res_lbl = visual_qa.check_html_dom_qa(label_ov)
    assert res_lbl["status"] == "failed" and res_lbl["passed"] is False
    assert res_lbl["checks"]["label_overlaps"]

    line_lbl = tmp_path / "line_label.html"
    line_lbl.write_text(_LINE_LABEL_COLLISION_HTML, encoding="utf-8")
    res_line = visual_qa.check_html_dom_qa(line_lbl)
    assert res_line["status"] == "failed" and res_line["passed"] is False
    assert res_line["checks"]["line_label_collisions"]

    pill_ov = tmp_path / "pill_overlap.html"
    pill_ov.write_text(_PILL_POLYLINE_OVERLAP_HTML, encoding="utf-8")
    res_pill = visual_qa.check_html_dom_qa(pill_ov)
    assert res_pill["status"] == "failed" and res_pill["passed"] is False
    assert res_pill["checks"]["pill_polyline_overlaps"]

    # build_qa_report combines image checks and DOM QA; a DOM failure flips report["passed"] to False
    good_img = tmp_path / "good.png"
    good_img.write_bytes(_png_bytes(800, 1000))
    ok_report = visual_qa.build_qa_report([("img", good_img)], html_entries=[("clean", clean)])
    assert ok_report["passed"] is True
    assert ok_report["dom_qa"]["status"] == "ok"

    bad_report = visual_qa.build_qa_report([("img", good_img)], html_entries=[("pill", pill_ov)])
    assert bad_report["passed"] is False
    assert bad_report["dom_qa"]["status"] == "failed"


def test_dom_qa_degrades_cleanly_when_playwright_spec_is_absent(tmp_path: Path, monkeypatch):
    html = tmp_path / "card.html"
    html.write_text(_CLEAN_HTML, encoding="utf-8")
    img = tmp_path / "card.png"
    img.write_bytes(_png_bytes(800, 1000))

    monkeypatch.setattr(visual_qa.importlib.util, "find_spec", lambda name: None)
    assert visual_qa.playwright_available() is False

    single = visual_qa.check_html_dom_qa(html)
    assert single["status"] == "skipped"
    assert single["passed"] is None
    assert single["reason"] == "playwright_unavailable"

    batch = visual_qa.run_dom_qa([("card", html)], output_path=tmp_path / "dom.json")
    assert batch["status"] == "skipped"
    assert batch["passed"] is None
    assert batch["reason"] == "playwright_unavailable"
    assert (tmp_path / "dom.json").is_file()

    report = visual_qa.build_qa_report([("img", img)], html_entries=[("card", html)])
    assert report["passed"] is True
    assert report["dom_qa"]["status"] == "skipped"
    assert report["dom_qa"]["passed"] is None
    assert report["dom_qa"]["reason"] == "playwright_unavailable"


def test_dom_qa_degrades_cleanly_when_chromium_launch_fails(tmp_path: Path, monkeypatch):
    html = tmp_path / "card.html"
    html.write_text(_CLEAN_HTML, encoding="utf-8")

    class _FakeChromium:
        def launch(self, **_kwargs):
            raise RuntimeError("Executable doesn't exist")

    class _FakePW:
        chromium = _FakeChromium()

        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return False

    monkeypatch.setattr(visual_qa, "playwright_available", lambda: True)
    monkeypatch.setattr(visual_qa, "_load_sync_playwright", lambda: (lambda: _FakePW()))

    res = visual_qa.check_html_dom_qa(html)
    assert res["status"] == "skipped"
    assert res["passed"] is None
    assert res["reason"] == "playwright_unavailable"

    batch = visual_qa.run_dom_qa([("card", html)])
    assert batch["status"] == "skipped"
    assert batch["passed"] is None
    assert batch["reason"] == "playwright_unavailable"


def test_dom_qa_missing_file_fails_and_flips_report(tmp_path: Path):
    img = tmp_path / "card.png"
    img.write_bytes(_png_bytes(800, 1000))
    missing = tmp_path / "does_not_exist.html"

    res = visual_qa.check_html_dom_qa(missing)
    assert res["status"] == "failed"
    assert res["passed"] is False
    assert res["problems"] == ["file not found"]

    report = visual_qa.build_qa_report([("img", img)], html_entries=[("missing", missing)])
    assert report["passed"] is False
    assert report["dom_qa"]["status"] == "failed"


def test_dom_qa_compact_svg_arc_flags_and_zero_alpha_stroke(tmp_path: Path):
    if not _chromium_available():
        pytest.skip("Playwright Chromium is unavailable")
    # Valid SVG compact arc flags ("01100" == large-arc=0, sweep=1, x=100) followed by L 100 260
    # which crosses the pill at (80..120, 180..220).
    arc_html = """<!doctype html>
<html>
<head><meta charset="utf-8"><style>
  html, body { margin: 0; padding: 0; width: 400px; height: 400px; overflow: hidden; }
  svg { width: 400px; height: 400px; display: block; }
</style></head>
<body>
  <svg viewBox="0 0 400 400">
    <path d="M 0 0 A 50 50 0 01100 0 L 100 260" fill="none" stroke="#132238" stroke-width="4" />
    <rect data-qa-pill x="80" y="180" width="40" height="40" rx="8" fill="#ffffff" stroke="#132238" />
    <path d="M 200 10 L 350 10" fill="none" stroke="rgba(0, 0, 0, 0)" stroke-width="8" />
    <rect data-qa-pill x="240" y="0" width="40" height="30" rx="6" fill="#eef" />
  </svg>
</body>
</html>
"""
    html_path = tmp_path / "arc.html"
    html_path.write_text(arc_html, encoding="utf-8")
    res = visual_qa.check_html_dom_qa(html_path, viewport=(400, 400))
    assert res["status"] == "failed"
    assert len(res["checks"]["pill_polyline_overlaps"]) == 1


def test_run_dom_qa_marks_mixed_ok_and_skipped_as_partial(tmp_path: Path, monkeypatch):
    p1 = tmp_path / "a.html"
    p2 = tmp_path / "b.html"
    p1.write_text(_CLEAN_HTML, encoding="utf-8")
    p2.write_text(_CLEAN_HTML, encoding="utf-8")

    responses = iter(
        [
            {"path": str(p1), "status": "ok", "passed": True, "viewport": {}, "checks": {}, "problems": []},
            {
                "path": str(p2),
                "status": "skipped",
                "passed": None,
                "reason": "playwright_unavailable",
                "viewport": {},
                "checks": {},
                "problems": [],
            },
        ]
    )
    monkeypatch.setattr(visual_qa, "playwright_available", lambda: True)
    monkeypatch.setattr(visual_qa, "check_html_dom_qa", lambda *_a, **_k: next(responses))
    batch = visual_qa.run_dom_qa([("a", p1), ("b", p2)])
    assert batch["status"] == "partial"
    assert batch["passed"] is None
    assert batch["skipped_count"] == 1
