"""Tests for LinkedIn visual QA helpers and graceful Pillow degradation."""

from __future__ import annotations

import json
import struct
import zlib
from pathlib import Path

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
