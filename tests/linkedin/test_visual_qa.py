"""Tests for LinkedIn visual QA helpers and graceful Pillow degradation."""

from __future__ import annotations

import functools
import hashlib
import json
import os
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


@functools.lru_cache(maxsize=None)
def chromium_available() -> bool:
    """Launch Chromium once, on first use by a test (never at import or collection)."""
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


def require_chromium() -> None:
    if not chromium_available():
        pytest.skip("Playwright Chromium is unavailable")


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


def test_dom_qa_clean_and_all_four_defect_classes(tmp_path: Path):
    require_chromium()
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
    assert report["passed"] is False
    assert report["status"] == "not_executed"
    assert report["reason"] == "playwright_unavailable"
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
    require_chromium()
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


def _card(body: str, css: str = "") -> str:
    return (
        '<!doctype html><html><head><meta charset="utf-8"><style>'
        "html, body { margin: 0; padding: 0; width: 400px; height: 400px; overflow: hidden; }"
        "body { font-family: sans-serif; position: relative; }"
        f"{css}</style></head><body>{body}</body></html>"
    )


def _check(tmp_path: Path, body: str, css: str = "", name: str = "card.html") -> dict:
    path = tmp_path / name
    path.write_text(_card(body, css), encoding="utf-8")
    return visual_qa.check_html_dom_qa(path, viewport=(400, 400))


# 1. A check that did not run is not a pass.
def test_report_status_separates_passed_failed_and_not_executed(tmp_path: Path, monkeypatch):
    good = tmp_path / "good.png"
    good.write_bytes(_png_bytes(800, 1000))
    tiny = tmp_path / "tiny.png"
    tiny.write_bytes(_png_bytes(100, 100))
    card = tmp_path / "card.html"
    card.write_text(_card("x"), encoding="utf-8")

    clean = visual_qa.build_qa_report([("img", good)])
    assert clean["status"] == "passed" and clean["passed"] is True and "reason" not in clean

    empty = visual_qa.build_qa_report([], html_entries=[])
    assert empty["status"] == "not_executed" and empty["passed"] is False and empty["reason"]

    monkeypatch.setattr(visual_qa, "playwright_available", lambda: False)
    skipped = visual_qa.build_qa_report([("img", good)], html_entries=[("card", card)])
    assert skipped["status"] == "not_executed" and skipped["passed"] is False

    failed = visual_qa.build_qa_report([("img", tiny)], html_entries=[("card", card)])
    assert failed["status"] == "failed" and failed["passed"] is False

    outcomes = iter(["ok", "skipped"])

    def _partial(path, **_kwargs):
        status = next(outcomes)
        return {"path": str(path), "status": status, "problems": []}

    monkeypatch.setattr(visual_qa, "check_html_dom_qa", _partial)
    partial = visual_qa.build_qa_report([], html_entries=[("a", card), ("b", card)])
    assert partial["status"] == "not_executed" and partial["reason"] == "1 of 2 html file(s) skipped"


# 2. Cut-off text never passes.
@pytest.mark.parametrize(
    "body, side",
    [
        ('<div style="width:200px;height:20px;overflow:hidden;font:16px/20px sans-serif">'
         "one<br>two</div>", "bottom"),
        ('<div style="width:60px;overflow:hidden;white-space:nowrap">a long unbroken headline</div>',
         "right"),
        ('<div style="width:60px;overflow:hidden;white-space:nowrap;text-overflow:ellipsis">'
         "a long unbroken headline</div>", "right"),
        ('<div style="height:40px;overflow:clip"><p style="margin:0;padding-top:30px">lost half</p></div>',
         "bottom"),
        ('<div style="position:absolute;left:370px;top:10px;white-space:nowrap">past the edge</div>',
         "right"),
        ('<svg width="100" height="40"><text x="60" y="20" font-size="16">Cut by the svg</text></svg>',
         "right"),
        ('<div style="position:relative;width:80px;overflow:hidden">'
         '<span style="position:absolute;white-space:nowrap">absolute but contained</span>&nbsp;</div>',
         "right"),
        ('<div style="width:200px;height:30px;overflow:hidden;font:48px/30px sans-serif">'
         "<div style=\"margin-top:-24px\">half gone</div></div>", "top"),
        ('<div style="display:-webkit-box;-webkit-box-orient:vertical;-webkit-line-clamp:1;'
         'overflow:hidden;line-height:20px">first<br>second</div>', "bottom"),
        ('<svg width="300" height="100"><svg x="10" y="10" width="50" height="40">'
         '<text x="0" y="20" font-size="16">Cut by the inner svg</text></svg></svg>', "right"),
        ('<svg width="300" height="100"><foreignObject x="10" y="10" width="200" height="12">'
         '<div style="font:16px/20px sans-serif">one<br>two</div></foreignObject></svg>', "bottom"),
        # Nested SVG spans are measured where they are, by their own visibility.
        ('<svg width="100" height="40"><text x="0" y="20" font-size="16">ok'
         '<tspan x="80">Cut span</tspan></text></svg>', "right"),
        ('<svg width="100" height="40"><text x="60" y="20" font-size="16" visibility="hidden">'
         '<tspan visibility="visible">Shown in hidden text</tspan></text></svg>', "right"),
        ('<svg width="100" height="40"><text x="60" y="20" font-size="16"><a href="#x">'
         "Cut link text</a></text></svg>", "right"),
        ('<svg width="40" height="100"><path id="p" d="M10 50 H290" fill="none"/>'
         '<text font-size="16"><textPath href="#p">along the path</textPath></text></svg>', "right"),
    ],
)
def test_dom_qa_reports_cut_off_text(tmp_path: Path, body: str, side: str):
    require_chromium()
    res = _check(tmp_path, body)
    assert res["passed"] is False
    assert side in {item["side"] for item in res["checks"]["clipped_text"]}
    assert any(p.startswith("clipped_text: ") and p.endswith(f"on the {side}") for p in res["problems"])


@pytest.mark.parametrize(
    "body",
    [
        '<div style="height:48px;line-height:48px;overflow:hidden;font-size:48px">Tight gjpqy</div>',
        '<div style="height:20px;line-height:1;overflow:hidden;font-size:20px">Tight gjpqy</div>',
        '<div style="line-height:1;font-size:40px">At the very top edge</div>',
        '<div style="height:60px;line-height:30px;overflow:hidden;width:90px">two full lines</div>',
        '<div style="width:300px;overflow:hidden;white-space:pre-wrap">trailing spaces        </div>',
        # An absolute box escapes a static overflow:hidden ancestor, so nothing is cut.
        '<div style="width:40px;height:10px;overflow:hidden">'
        '<span style="position:absolute;top:100px;white-space:nowrap">escapes the clip</span></div>',
        # A hidden span past the edge of the SVG is not cut-off text.
        '<svg width="200" height="40"><text x="10" y="20" font-size="16">shown'
        '<tspan x="300" visibility="hidden">hidden</tspan></text></svg>',
        '<svg width="300" height="100"><text x="20" y="30" font-size="16">one '
        '<tspan font-weight="bold">two</tspan><tspan x="20" dy="24">three</tspan></text></svg>',
        '<svg width="300" height="100"><path id="p" d="M10 50 H290" fill="none"/>'
        '<text font-size="16"><textPath href="#p">along the path</textPath></text></svg>',
    ],
)
def test_dom_qa_leaves_fully_visible_text_alone(tmp_path: Path, body: str):
    require_chromium()
    res = _check(tmp_path, body)
    assert res["checks"]["clipped_text"] == []
    assert res["passed"] is True, res["problems"]


@pytest.mark.parametrize(
    ("body", "problem"),
    [
        ('<text x="50" y="100" font-size="30">LABEL</text>', None),
        ('<circle cx="480" cy="20" r="80"/><text x="50" y="300" font-size="30">OK</text>', None),
        ('<text x="420" y="100" font-size="30">LABEL THAT IS CUT</text>', "on the right"),
        ('<g transform="translate(0 495)"><text x="50" y="10">LOW</text></g>', "on the bottom"),
    ],
    ids=["clean", "bleeding-decoration", "cut-right", "cut-bottom"],
)
def test_dom_qa_checks_text_in_a_standalone_svg_card(tmp_path: Path, body: str, problem: str | None):
    require_chromium()
    card = tmp_path / "card.svg"
    card.write_text(
        f'<svg xmlns="http://www.w3.org/2000/svg" width="500" height="500">{body}</svg>',
        encoding="utf-8",
    )
    result = visual_qa.check_html_dom_qa(card, viewport=(500, 500))
    if problem is None:
        assert (result["status"], result["problems"]) == ("ok", [])
    else:
        assert result["status"] == "failed"
        assert [item for item in result["problems"] if "clipped_text" in item and problem in item]


# 3. Clipped decoration is not viewport overflow.
def test_dom_qa_ignores_decoration_clipped_inside_the_viewport(tmp_path: Path):
    require_chromium()
    # Painted, because a card on which nothing is drawn fails.
    circle = (
        '<div id="c" style="position:absolute;left:300px;top:300px;width:200px;height:200px;'
        'background:#123"></div>'
    )
    for body, css in [
        (f'<div style="position:relative;width:400px;height:400px;overflow:hidden">{circle}</div>', ""),
        (circle, ""),  # clipped by the card's own html/body overflow:hidden
        (
            '<svg width="200" height="200"><g><rect x="150" y="0" width="900" height="50"/></g></svg>',
            "",
        ),
    ]:
        res = _check(tmp_path, body, css)
        assert res["passed"] is True, res["problems"]

    unclipped = _check(tmp_path, circle, "html, body { overflow: visible; }")
    assert any(item["element"] == "div#c" for item in unclipped["checks"]["overflow"])
    # Long enough to be cut: an element that keeps all of its text is decoration.
    with_text = _check(tmp_path, circle.replace("></div>", ">a label that is cut off</div>"))
    assert any(item["element"].startswith("div#c") for item in with_text["checks"]["overflow"])
    wide_clip = _check(
        tmp_path,
        f'<div style="width:600px;height:600px;overflow:hidden">{circle}</div>',
        "html, body { overflow: visible; }",
    )
    assert any(item["element"] == "div#c" for item in wide_clip["checks"]["overflow"])


# 4. Transparent strokes and CSS non-scaling strokes.
def test_dom_qa_reads_slash_alpha_and_css_vector_effect(tmp_path: Path):
    require_chromium()

    def _svg(stroke: str) -> str:
        return (
            '<svg width="400" height="200"><line x1="0" y1="50" x2="300" y2="50" '
            f'style="stroke:{stroke};stroke-width:4"/>'
            '<text x="20" y="55" font-size="16">struck</text></svg>'
        )

    for stroke in ("oklch(0.5 0.1 200 / 0)", "color(srgb 0 0 0 / 0%)", "lab(50 0 0 / 0)"):
        assert _check(tmp_path, _svg(stroke))["checks"]["line_label_collisions"] == [], stroke
    for stroke in ("oklch(0.5 0.1 200 / 0.5)", "color(srgb 0 0 0)"):
        assert _check(tmp_path, _svg(stroke))["checks"]["line_label_collisions"], stroke

    def _scaled(css: str) -> str:
        return (
            '<svg width="400" height="400" viewBox="0 0 40 40">'
            f'<line x1="0" y1="20" x2="40" y2="20" style="stroke:#000;stroke-width:4;{css}"/></svg>'
            '<div data-qa-label="near" style="position:absolute;left:10px;top:208px;'
            'width:50px;height:20px"></div>'
        )

    assert _check(tmp_path, _scaled(""))["checks"]["line_label_collisions"]
    fixed = _check(tmp_path, _scaled("vector-effect:non-scaling-stroke"))
    assert fixed["checks"]["line_label_collisions"] == []


# 5. Adjacent SVG text lines.
def test_dom_qa_allows_adjacent_svg_lines_but_not_overlapping_ones(tmp_path: Path):
    require_chromium()

    def _lines(second_y: int) -> str:
        return (
            '<svg width="400" height="200" font-size="16"><text x="20" y="50">a</text>'
            f'<text x="20" y="{second_y}">b</text></svg>'
        )

    assert _check(tmp_path, _lines(66))["checks"]["label_overlaps"] == []
    assert _check(tmp_path, _lines(58))["checks"]["label_overlaps"]
    # The allowance is for line boxes, so labelled shapes may not share a pixel row.
    boxes = "".join(
        f'<rect data-qa-label="{name}" x="20" y="{y}" width="60" height="40"/>'
        for name, y in (("one", 20), ("two", 59))
    )
    shapes = f'<svg width="400" height="200">{boxes}</svg>'
    assert _check(tmp_path, shapes)["checks"]["label_overlaps"]


# 6. Scripts do not run, and a stuck load is a failure.
def test_dom_qa_does_not_run_card_scripts_and_notes_them(tmp_path: Path):
    require_chromium()
    looping = _check(
        tmp_path,
        "<p>still</p><script>setTimeout(function () { for (;;) {} }, 0); "
        'document.body.innerHTML = "<div style=width:900px>ran</div>";</script>',
    )
    assert looping["passed"] is True, looping["problems"]
    assert looping["notes"] == ["card contains a script element; scripts were not run"]
    assert "notes" not in _check(tmp_path, "<p>still</p>")


class _FakePage:
    def __init__(self, browser):
        self.browser = browser

    def set_default_timeout(self, value):
        self.browser.timeouts.append(("default", value))

    def set_default_navigation_timeout(self, value):
        self.browser.timeouts.append(("navigation", value))

    def goto(self, url, **_kwargs):
        if url.endswith("/stuck.html"):
            raise TimeoutError(f"Page.goto: Timeout 15000ms exceeded.\nnavigating to {url}")

    def evaluate(self, script, *_args):
        return False if "querySelector('script')" in script else visual_qa._empty_dom_checks()


class _FakeContext:
    def __init__(self, browser):
        self.browser = browser

    def route(self, _pattern, _handler):
        pass

    def new_page(self):
        return _FakePage(self.browser)

    def close(self):
        if self.browser.dies:
            self.browser.alive = False


class _FakeBrowser:
    def __init__(self, dies: bool = False):
        self.dies = dies
        self.alive = True
        self.launches = 0
        self.contexts: list[dict] = []
        self.timeouts: list[tuple[str, int]] = []

    def install(self, monkeypatch):
        browser = self

        class _PW:
            chromium = browser

            def __enter__(self):
                return self

            def __exit__(self, *_args):
                return False

        monkeypatch.setattr(visual_qa, "playwright_available", lambda: True)
        monkeypatch.setattr(visual_qa, "_load_sync_playwright", lambda: _PW)
        return self

    def launch(self, **_kwargs):
        self.launches += 1
        return self

    def is_connected(self):
        return self.alive

    def close(self):
        self.alive = False

    def new_context(self, **kwargs):
        self.contexts.append(kwargs)
        return _FakeContext(self)


def _cards(tmp_path: Path, *names: str) -> list[tuple[str, Path]]:
    entries = []
    for name in names:
        path = tmp_path / f"{name}.html"
        path.write_text(_card(name), encoding="utf-8")
        entries.append((name, path))
    return entries


def test_dom_qa_stuck_load_is_a_failure_without_paths(tmp_path: Path, monkeypatch):
    browser = _FakeBrowser().install(monkeypatch)
    batch = visual_qa.run_dom_qa(_cards(tmp_path, "stuck", "fine"))
    assert [item["status"] for item in batch["items"]] == ["failed", "ok"]
    problem = batch["items"][0]["problems"][0]
    assert "Timeout 15000ms exceeded" in problem and str(tmp_path) not in problem
    assert browser.timeouts[:2] == [("default", 15_000), ("navigation", 15_000)]


def test_dom_qa_error_messages_keep_no_absolute_paths():
    error = RuntimeError("cannot open file:///home/a%20b/x/card.html or /opt/y/browser here")
    scrubbed = visual_qa._scrub_error(error, [])
    assert scrubbed == "cannot open card.html or browser here"
    # Quotes delimit a path with spaces, including one the run does not know about.
    denied = PermissionError(13, "Permission denied", "/srv/my private dir/secret file.png")
    assert visual_qa._scrub_error(denied, []) == "[Errno 13] Permission denied: 'secret file.png'"
    root_level = OSError("cannot read /secret.txt or '/my key.pem'")
    assert visual_qa._scrub_error(root_level, []) == "cannot read secret.txt or 'my key.pem'"
    # In card text a single leading slash is usually wording, not a file.
    quoted = 'open "/srv/it\'s here/x y/" failed; kept \'and/or\' and "/about"'
    assert visual_qa._scrub_value(quoted, []) == 'open "x y" failed; kept \'and/or\' and "/about"'


# 7. A card loads only the package's files.
def test_dom_qa_blocks_files_outside_the_asset_root(tmp_path: Path):
    require_chromium()
    package = tmp_path / "pkg"
    (package / "html").mkdir(parents=True)
    (package / "media").mkdir()
    (package / "media" / "in.png").write_bytes(_png_bytes(10, 10))
    outside = tmp_path / "outside.png"
    outside.write_bytes(_png_bytes(10, 10))
    (tmp_path / "outside.css").write_text("p { color: red }", encoding="utf-8")
    os.symlink(outside, package / "html" / "link.png")
    card = package / "html" / "card.html"

    card.write_text(_card('<img src="../media/in.png">'), encoding="utf-8")
    assert visual_qa.check_html_dom_qa(card, viewport=(400, 400), asset_root=package)["passed"] is True
    default_root = visual_qa.check_html_dom_qa(card, viewport=(400, 400))
    assert default_root["problems"] == ["blocked_asset: in.png (outside the card's asset root)"]

    for body in (
        '<img src="../../outside.png">',
        f'<img src="{outside.as_uri()}">',
        '<img src="link.png">',
        '<link rel="stylesheet" href="../../outside.css"><p>x</p>',
        '<div style="width:9px;height:9px;background:url(../../outside.png)"></div>',
        '<iframe src="../../outside.png"></iframe>',
        '<svg width="20" height="20"><image href="../../outside.png" width="10" height="10"/></svg>',
    ):
        card.write_text(_card(body), encoding="utf-8")
        res = visual_qa.check_html_dom_qa(card, viewport=(400, 400), asset_root=package)
        assert res["passed"] is False, body
        assert any(p.startswith("blocked_asset: ") for p in res["problems"]), body
        assert str(tmp_path) not in json.dumps(res["problems"])

    card.write_text(_card('<img src="https://example.invalid/a.png">'), encoding="utf-8")
    remote = visual_qa.check_html_dom_qa(card, viewport=(400, 400), asset_root=package)
    assert remote["problems"] == ["blocked_asset: https://example.invalid/a.png (remote URL)"]


@pytest.mark.parametrize("chromium", [True, False])
def test_dom_qa_rejects_a_card_outside_the_asset_root(tmp_path: Path, monkeypatch, chromium: bool):
    browser = _FakeBrowser().install(monkeypatch)
    monkeypatch.setattr(visual_qa, "playwright_available", lambda: chromium)
    package = tmp_path / "pkg"
    package.mkdir()
    [(_label, outside)] = _cards(tmp_path, "outside")
    link = package / "link.html"
    os.symlink(outside, link)

    for card, root in [(outside, package), (link, package), (link, None), (outside, outside)]:
        res = visual_qa.check_html_dom_qa(card, asset_root=root)
        assert res["status"] == "failed" and res["passed"] is False, (card, root)
        assert res["problems"] == [f"blocked_asset: {card.name} (outside the card's asset root)"]
    report = visual_qa.build_qa_report([], html_entries=[("o", outside)], asset_root=package)
    assert report["status"] == "failed" and browser.launches == 0

    inside = visual_qa.check_html_dom_qa(outside, asset_root=tmp_path)
    assert inside["status"] == ("ok" if chromium else "skipped")


# 8. A shareable report.
def test_report_quotes_no_absolute_paths_in_messages_or_checks(tmp_path: Path, monkeypatch):
    package = tmp_path / "my package"
    package.mkdir()
    [entry] = _cards(package, "card")
    inside = f"{package}/media/a b.png"
    elsewhere = "/srv/private/clients/secret.txt"
    text = f'p "{inside}" {elsewhere} {Path.home()}/notes.txt {Path(elsewhere).as_uri()}'

    def _leaky(path, **_kwargs):
        checks = visual_qa._empty_dom_checks()
        checks["overflow"] = [{"element": text, "detail": text}]
        checks["label_overlaps"] = [{"a": text, "b": str(entry[1]), "overlap": {"width": 3}}]
        return {
            "path": str(path), "status": "failed", "passed": False, "checks": checks,
            "problems": [f"overflow: {text}"], "notes": [text], "reason": text,
        }

    monkeypatch.setattr(visual_qa, "playwright_available", lambda: True)
    monkeypatch.setattr(visual_qa, "check_html_dom_qa", _leaky)
    report = visual_qa.build_qa_report(
        [], html_entries=[entry], base_dir=package, output_path=tmp_path / "report.json"
    )
    written = (tmp_path / "report.json").read_text(encoding="utf-8")
    for leak in (str(tmp_path), "/srv/", "private", str(Path.home()), "file://"):
        assert leak not in written, leak
    item = report["dom_qa"]["items"][0]
    assert item["problems"] == ['overflow: p "media/a b.png" secret.txt notes.txt secret.txt']
    assert item["checks"]["label_overlaps"][0]["b"] == "card.html"
    assert json.loads(written) == report

    harmless = "and/or https://example.invalid/a/b 1/2/3"
    assert visual_qa._scrub_value(harmless, []) == harmless


@pytest.mark.parametrize(
    "style, body, side",
    [
        # Vertical scale above horizontal: a width-derived border inset hid the cut.
        ("width:200px;height:14px;border-bottom:20px solid;transform:scale(1,3)", "cut", "bottom"),
        ("width:200px;height:20px;transform:rotate(45deg)", "one<br>two", "bottom"),
        ("width:200px;height:20px;rotate:45deg", "one<br>two", "bottom"),
        ("width:200px;height:20px;transform:skewX(50deg)", "one<br>two", "bottom"),
        ("width:200px;height:20px;transform:scaleY(-1)", "one<br>two", "bottom"),
    ],
)
def test_dom_qa_reports_text_cut_off_in_a_transformed_box(
    tmp_path: Path, style: str, body: str, side: str
):
    require_chromium()
    css = (
        ".box { position:absolute; left:100px; top:150px; overflow:hidden; line-height:20px;"
        f" transform-origin:center; {style} }}"
    )
    res = _check(tmp_path, f'<div class="box">{body}</div>', css)
    assert side in {item["side"] for item in res["checks"]["clipped_text"]}, res["problems"]


@pytest.mark.parametrize(
    "style",
    [
        "width:100px;height:20px;border-bottom:20px solid;transform:scale(3,1)",
        "width:200px;height:40px;line-height:40px;font-size:40px;transform:rotate(10deg)",
        "width:200px;height:20px;rotate:30deg;transition:all 9s",
        "width:200px;height:20px;transform:scaleY(-1)",
    ],
)
def test_dom_qa_leaves_visible_text_in_a_transformed_box_alone(tmp_path: Path, style: str):
    require_chromium()
    css = (
        ".box { position:absolute; left:50px; top:150px; overflow:hidden; line-height:20px;"
        f" transform-origin:left center; {style} }}"
    )
    res = _check(tmp_path, '<div class="box">Tight gjpqy</div>', css)
    assert res["checks"]["clipped_text"] == []


# 8. A shareable report, continued.
def test_report_records_relative_paths_and_digests(tmp_path: Path, monkeypatch):
    _FakeBrowser().install(monkeypatch)
    package = tmp_path / "pkg"
    (package / "media").mkdir(parents=True)
    image = package / "media" / "card.png"
    image.write_bytes(_png_bytes(800, 1000))
    outside = tmp_path / "other.png"
    outside.write_bytes(_png_bytes(800, 1000, (1, 2, 3)))
    entries = _cards(package, "card")

    report = visual_qa.build_qa_report(
        [("in", image), ("out", outside)],
        html_entries=entries,
        output_path=package / "report.json",
        mobile_preview_dir=package / "previews",
        contact_sheet_path=tmp_path / "sheet.png",
        base_dir=package,
    )
    assert [item["path"] for item in report["items"]] == ["media/card.png", "other.png"]
    assert report["items"][0]["mobile_preview"]["source"] == "media/card.png"
    assert report["items"][0]["mobile_preview"]["output"] == "previews/in_mobile.png"
    assert report["contact_sheet"]["output"] == "sheet.png"
    assert report["dom_qa"]["items"][0]["path"] == "card.html"
    assert report["items"][0]["sha256"] == hashlib.sha256(image.read_bytes()).hexdigest()
    digest = hashlib.sha256(entries[0][1].read_bytes()).hexdigest()
    assert report["dom_qa"]["items"][0]["sha256"] == digest
    written = (package / "report.json").read_text(encoding="utf-8")
    assert str(tmp_path) not in written and json.loads(written) == report

    bare = visual_qa.build_qa_report([("in", image)])
    assert bare["items"][0]["path"] == "card.png"


# 9. One browser for the batch.
def test_dom_qa_uses_one_browser_and_a_context_per_card(tmp_path: Path, monkeypatch):
    browser = _FakeBrowser().install(monkeypatch)
    batch = visual_qa.run_dom_qa(_cards(tmp_path, "a", "b", "c"))
    assert batch["status"] == "ok"
    assert browser.launches == 1 and len(browser.contexts) == 3
    assert all(context["java_script_enabled"] is False for context in browser.contexts)


def test_dom_qa_dead_browser_fails_the_remaining_cards(tmp_path: Path, monkeypatch):
    browser = _FakeBrowser(dies=True).install(monkeypatch)
    batch = visual_qa.run_dom_qa(_cards(tmp_path, "a", "b", "c"))
    assert [item["status"] for item in batch["items"]] == ["ok", "failed", "failed"]
    assert batch["status"] == "failed" and browser.launches == 1
