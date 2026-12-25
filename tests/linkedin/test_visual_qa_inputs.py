"""Visual QA must look at every input, notice broken ones, and never destroy a file."""

from __future__ import annotations

import base64
import io
import json
import os
import struct
import zlib
from pathlib import Path

import pytest

from howlwriter.linkedin import visual_qa
from tests.linkedin.test_campaign_cli import (
    _CLEAN_CARD_HTML,
    _png_bytes,
    _run_linkedin,
    _run_linkedin_json,
)
from tests.linkedin.test_visual_qa import _card, _FakeBrowser, require_chromium

_PROBLEM = "image data is incomplete or damaged"
_SVG_NS = 'xmlns="http://www.w3.org/2000/svg"'


def _put(path: Path, data: bytes | str = "") -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data.encode("utf-8") if isinstance(data, str) else data)
    return path


def _png(path: Path, width: int = 800, height: int = 1000) -> Path:
    return _put(path, _png_bytes(width, height))


def _jpeg_skeleton() -> bytes:
    """Markers only: enough for the header reader and the structural check, not decodable."""
    sof = b"\xff\xc0" + struct.pack(">HBHHB", 11, 8, 1000, 800, 1) + b"\x01\x11\x00"
    sos = b"\xff\xda" + struct.pack(">H", 8) + b"\x01\x01\x00\x00\x3f\x00"
    return b"\xff\xd8" + sof + sos + b"\x12\xff\x00\x34\xff\xd9"


def _gif_skeleton() -> bytes:
    return b"GIF89a" + struct.pack("<HH", 800, 1000) + b"\x00\x00\x00\x00;"


def _no_pillow(monkeypatch) -> None:
    monkeypatch.setattr(visual_qa, "Image", None)
    monkeypatch.setattr(visual_qa, "ImageDraw", None)


# 1. No file is skipped.
def test_scan_finds_every_type_at_any_depth_and_in_any_case(tmp_path: Path, capsys, monkeypatch):
    _FakeBrowser().install(monkeypatch)
    pkg = tmp_path / "pkg"
    cards = ["a.html", "b.htm", "C.HTML", "d.svg", "sub/deep/e.Html"]
    for name in cards:
        _put(pkg / "html" / name, f"<svg {_SVG_NS}/>" if name.endswith(".svg") else _card("x"))
    images = ["f.png", "g.JPG", "h.jpeg", "i.gif", "j.webp", "k.bmp", "l.tif", "m.tiff",
              "n.avif", "o.HEIC", "sub/p.PNG"]
    for name in images:
        _put(pkg / "media" / name, b"not an image")
    _put(pkg / "media" / "vector" / "q.SVG", f"<svg {_SVG_NS}/>")

    data = _run_linkedin_json(
        capsys, "visual-qa", "visual-qa", "--package-dir", str(pkg), expect=3
    )
    assert sorted(item["path"] for item in data["items"]) == sorted(f"media/{n}" for n in images)
    assert all(item["passed"] is False for item in data["items"])
    assert sorted(item["path"] for item in data["dom_qa"]["items"]) == sorted(
        [f"html/{n}" for n in cards] + ["media/vector/q.SVG"]
    )
    assert "sub-deep-e" in {item["label"] for item in data["dom_qa"]["items"]}

    _FakeBrowser().install(monkeypatch)  # the first one was closed after its run
    only_dir = _run_linkedin_json(capsys, "visual-qa", "visual-qa", "--html-dir", str(pkg / "html"))
    assert only_dir["dom_qa"]["count"] == len(cards)


def test_colliding_labels_keep_suffixes_and_previews_never_overwrite(
    tmp_path: Path, capsys, monkeypatch
):
    _FakeBrowser().install(monkeypatch)
    pkg = tmp_path / "pkg"
    for name in ("card.png", "card.gif", "a/b.png", "a-b.png"):
        _png(pkg / "media" / name)
    _put(pkg / "html" / "card.html", _card("x"))
    _put(pkg / "html" / "card.svg", f"<svg {_SVG_NS}/>")
    _put(pkg / "media" / "card.svg", f"<svg {_SVG_NS}/>")

    data = _run_linkedin_json(
        capsys, "visual-qa", "visual-qa", "--package-dir", str(pkg),
        "--mobile-preview-dir", str(tmp_path / "previews"),
    )
    labels = [item["label"] for item in data["items"]]
    assert sorted(labels) == ["a-b.png", "a-b.png-2", "card.gif", "card.png"]
    assert sorted(item["label"] for item in data["dom_qa"]["items"]) == [
        "card.html", "card.svg", "card.svg-2",
    ]
    if visual_qa.pillow_available():
        assert len(list((tmp_path / "previews").iterdir())) == 4

    one, two = _png(tmp_path / "one.png"), _png(tmp_path / "two.png")
    report = visual_qa.build_qa_report(
        [("same", one), ("same", two), ("SAME", one)], mobile_preview_dir=tmp_path / "again"
    )
    outputs = [item["mobile_preview"]["output"] for item in report["items"]]
    assert len({name.lower() for name in outputs}) == 3


def test_symlinks_and_unlistable_directories_fail_the_run(tmp_path: Path, capsys, monkeypatch):
    _FakeBrowser().install(monkeypatch)
    pkg = tmp_path / "pkg"
    _png(pkg / "media" / "ok.png")
    _put(pkg / "media" / "locked" / "hidden.png", b"x")
    outside = _put(tmp_path / "outside" / "x.html", _card("x"))
    (pkg / "html").mkdir()
    os.symlink(outside, pkg / "html" / "link.html")
    os.symlink(outside.parent, pkg / "html" / "linked_dir")
    real_scandir = os.scandir

    def _scandir(path="."):
        if str(path).endswith("locked"):
            raise PermissionError(13, "Permission denied", str(path))
        return real_scandir(path)

    monkeypatch.setattr(os, "scandir", _scandir)
    data = _run_linkedin_json(
        capsys, "visual-qa", "visual-qa", "--package-dir", str(pkg), expect=3
    )
    assert data["status"] == "failed" and data["passed"] is False
    assert {entry["path"] for entry in data["unchecked"]} == {
        "html/link.html", "html/linked_dir", "media/locked",
    }
    assert all(entry["reason"] for entry in data["unchecked"])
    assert str(tmp_path) not in json.dumps(data)
    text = _run_linkedin(capsys, "visual-qa", "--package-dir", str(pkg), expect=3).out
    assert sum("unchecked" in line for line in text.splitlines()) == 3


@pytest.mark.parametrize("name", ["media", "html"])
def test_a_scanned_directory_that_is_a_symlink_fails(tmp_path: Path, capsys, name: str):
    pkg = tmp_path / "pkg"
    pkg.mkdir()
    (tmp_path / "elsewhere").mkdir()
    os.symlink(tmp_path / "elsewhere", pkg / name)
    data = _run_linkedin_json(
        capsys, "visual-qa", "visual-qa", "--package-dir", str(pkg), expect=3
    )
    assert data["status"] == "failed"
    assert [entry["path"] for entry in data["unchecked"]] == [name]
    if name == "html":
        other = _run_linkedin_json(
            capsys, "visual-qa", "visual-qa", "--html-dir", str(pkg / name), expect=3
        )
        assert other["status"] == "failed" and len(other["unchecked"]) == 1


def test_release_package_does_not_seal_with_a_skipped_card(tmp_path: Path, capsys, monkeypatch):
    browser = _FakeBrowser().install(monkeypatch)
    pkg = tmp_path / "pkg"
    _put(pkg / "POSTS" / "P1" / "post.txt", "Card post.\n")
    _put(pkg / "html" / "sub" / "CARD.HTM", _CLEAN_CARD_HTML)
    _put(pkg / "media" / "sub" / "broken.gif", b"GIF89a")
    spec = _put(tmp_path / "spec.json", json.dumps([{"id": "P1", "post_path": "POSTS/P1/post.txt"}]))
    blocked = _run_linkedin_json(
        capsys, "release-package", "release-package", "--package-dir", str(pkg),
        "--spec", str(spec), "--visual-qa", expect=3,
    )
    assert blocked["sealed"] is False
    assert [item["path"] for item in blocked["visual_qa"]["items"]] == ["media/sub/broken.gif"]
    assert blocked["visual_qa"]["dom_qa"]["items"][0]["path"] == "html/sub/CARD.HTM"
    assert browser.launches == 1


@pytest.mark.parametrize(
    "root_attributes, size",
    [
        ('width="500" height="300"', (500, 300)),
        ('width="500px" height="3in"', (500, 288)),
        ('width="210mm" height="297mm" viewBox="0 0 210 297"', (794, 1123)),
        ('width="100%" height="300"', (1080, 1350)),
        ('viewBox="0 0 10 10"', (1080, 1350)),
    ],
)
def test_svg_card_is_checked_at_its_own_size(
    tmp_path: Path, monkeypatch, root_attributes: str, size: tuple[int, int]
):
    browser = _FakeBrowser().install(monkeypatch)
    card = _put(tmp_path / "card.SVG", f"<?xml version='1.0'?><svg {_SVG_NS} {root_attributes}/>")
    result = visual_qa.check_html_dom_qa(card)
    assert result["viewport"] == {"width": size[0], "height": size[1]}
    assert browser.contexts[0]["viewport"] == result["viewport"]


@pytest.mark.parametrize("chromium", [True, False])
def test_oversized_svg_canvas_fails(tmp_path: Path, monkeypatch, chromium: bool):
    _FakeBrowser().install(monkeypatch)
    monkeypatch.setattr(visual_qa, "playwright_available", lambda: chromium)
    card = _put(tmp_path / "card.svg", f'<svg {_SVG_NS} width="8193" height="10"/>')
    result = visual_qa.check_html_dom_qa(card)
    assert result["status"] == "failed" and "8192" in result["problems"][0]


@pytest.mark.parametrize("chromium", [True, False])
@pytest.mark.parametrize(
    ("name", "text", "problem"),
    [
        ("card.svg", "<svg <<< broken", "not a usable SVG"),
        ("card.svg", f"<svg {_SVG_NS}><text>cut off", "not a usable SVG"),
        ("card.svg", '<svg width="10" height="10"/>', "not a usable SVG"),
        ("card.svg", f'<svg {_SVG_NS}><image xlink:href="a.png"/></svg>', "not a usable SVG"),
        ("card.svg", "<!DOCTYPE html><p>x</p>", "not a usable SVG"),
        ("card.svg", "", "file is empty"),
        ("card.html", " \n", "file is empty"),
    ],
)
def test_a_card_the_browser_cannot_draw_fails(
    tmp_path: Path, monkeypatch, name: str, text: str, problem: str, chromium: bool
):
    """A browser answers with an error page or the source text, which passes every layout check."""
    if chromium:
        _FakeBrowser().install(monkeypatch)
    else:
        monkeypatch.setattr(visual_qa, "playwright_available", lambda: False)
    result = visual_qa.check_html_dom_qa(_put(tmp_path / name, text))
    assert result["status"] == "failed" and problem in result["problems"][0]


def test_svg_canvas_larger_than_the_viewport_is_measured_whole(tmp_path: Path):
    require_chromium()
    card = _put(
        tmp_path / "card.svg",
        f'<svg {_SVG_NS} width="1600" height="900"><text x="1400" y="800">far corner</text></svg>',
    )
    result = visual_qa.check_html_dom_qa(card)
    assert result["status"] == "ok", result["problems"]


@pytest.mark.parametrize("explicit", ["--image", "--html", "--html-dir"])
def test_explicit_inputs_do_not_stop_the_package_from_being_searched(
    tmp_path: Path, capsys, monkeypatch, explicit: str
):
    _FakeBrowser().install(monkeypatch)
    pkg = tmp_path / "pkg"
    _put(pkg / "media" / "bad.png", _png_bytes(800, 1000)[:40])
    _put(pkg / "html" / "own.html", _card("x"))
    os.symlink(tmp_path / "nowhere", pkg / "html" / "link.html")
    value = {
        "--image": f"own={_png(tmp_path / 'own.png')}",
        "--html": f"own={_put(pkg / 'extra.html', _card('x'))}",
        "--html-dir": str(_put(pkg / "more" / "own.html", _card("x")).parent),
    }[explicit]

    data = _run_linkedin_json(
        capsys, "visual-qa", "visual-qa", "--package-dir", str(pkg), explicit, value, expect=3
    )
    assert "media/bad.png" in [item["path"] for item in data["items"]]
    assert "html/own.html" in [item["path"] for item in data["dom_qa"]["items"]]
    assert [entry["path"] for entry in data["unchecked"]] == ["html/link.html"]
    labels = [item["label"] for item in data["dom_qa"]["items"]]
    assert len(set(labels)) == len(labels)


def test_a_file_named_twice_is_checked_once(tmp_path: Path, capsys, monkeypatch):
    _FakeBrowser().install(monkeypatch)
    pkg = tmp_path / "pkg"
    image = _png(pkg / "media" / "a.png")
    card = _put(pkg / "html" / "c.html", _card("x"))
    _put(pkg / "html" / "other.html", _card("x"))
    os.symlink(tmp_path / "nowhere", pkg / "html" / "link.html")
    data = _run_linkedin_json(
        capsys, "visual-qa", "visual-qa", "--package-dir", str(pkg), "--image", f"mine={image}",
        "--html", f"card={card}", "--html-dir", str(pkg / "html"), expect=3,
    )
    assert [item["label"] for item in data["items"]] == ["mine"]
    assert [item["label"] for item in data["dom_qa"]["items"]] == ["card", "other"]
    assert [entry["path"] for entry in data["unchecked"]] == ["html/link.html"]


def test_a_dangling_html_dir_symlink_is_unchecked(tmp_path: Path, capsys):
    os.symlink(tmp_path / "gone", tmp_path / "html")
    data = _run_linkedin_json(
        capsys, "visual-qa", "visual-qa", "--html-dir", str(tmp_path / "html"), expect=3
    )
    assert data["status"] == "failed"
    assert [entry["path"] for entry in data["unchecked"]] == ["html"]


@pytest.mark.parametrize("name", ["x.avif", "x.heic", "x.bin"])
def test_a_raster_pillow_cannot_decode_is_broken(tmp_path: Path, name: str):
    pytest.importorskip("PIL")
    data = b"\x00\x00\x00\x1cftypavif" + b"junk" * 8
    assert visual_qa._broken_image(tmp_path / name, data) is True


@pytest.mark.parametrize("limit", ["bytes", "pixels"])
def test_an_image_over_a_size_limit_is_never_decoded(tmp_path: Path, monkeypatch, limit: str):
    image_module = pytest.importorskip("PIL.Image")
    big = _png(tmp_path / "big.png")
    kwargs = {"max_bytes": 10}
    if limit == "pixels":
        data = big.read_bytes()
        ihdr = data[12:16] + struct.pack(">II", 100_000, 100_000) + data[24:29]
        big.write_bytes(data[:12] + ihdr + struct.pack(">I", zlib.crc32(ihdr)) + data[33:])
        kwargs = {}
    opened: list[object] = []
    monkeypatch.setattr(image_module, "open", lambda *args, **_kwargs: opened.append(args))

    report = visual_qa.build_qa_report(
        [("big", big)],
        mobile_preview_dir=tmp_path / "previews",
        contact_sheet_path=tmp_path / "sheet.png",
        **kwargs,
    )
    assert opened == [] and report["status"] == "failed"
    preview = report["items"][0]["mobile_preview"]
    assert preview["status"] == "error" and preview["reason"]
    assert report["contact_sheet"]["skipped"] == ["big"]


# 2. Assets that do not load.
def _asset_package(tmp_path: Path) -> Path:
    pkg = tmp_path / "pkg"
    _png(pkg / "media" / "good.png", 40, 40)
    _put(pkg / "media" / "cut.png", _png_bytes(40, 40)[:40])
    _put(pkg / "media" / "text.png", "not an image")
    _put(pkg / "media" / "bad.avif", b"\x00\x00\x00\x1cftypavif" + b"junk" * 8)
    _put(pkg / "media" / "bad.woff2", "not a font")
    _put(pkg / "media" / "sizeless.svg", f'<svg {_SVG_NS} viewBox="0 0 4 4"><rect/></svg>')
    _put(pkg / "media" / "broken.svg", "<svg")
    (pkg / "media" / "folder.png").mkdir()
    (pkg / "html").mkdir()
    return pkg


def _asset_result(pkg: Path, body: str, css: str = "") -> dict:
    card = _put(pkg / "html" / "card.html", _card(body, css))
    return visual_qa.check_html_dom_qa(card, viewport=(400, 400), asset_root=pkg)


# Long enough for the browser to start drawing, and cut off inside the image data.
_CUT_URL = "data:image/png;base64," + base64.b64encode(_png_bytes(40, 40)[:60]).decode("ascii")
_BOX = '<div style="width:40px;height:40px;background:url({})"></div>'
_FONT = "@font-face {{ font-family: qa; src: url({}); }} p {{ font-family: qa; }}"


@pytest.mark.parametrize(
    "body, css, problem",
    [
        ('<img src="../media/none.png">', "", "missing_asset: media/none.png"),
        ('<img src="../media/folder.png">', "", "missing_asset: media/folder.png"),
        ('<link rel="stylesheet" href="none.css">', "", "missing_asset: html/none.css"),
        (_BOX.format("../media/none.png"), "", "missing_asset: media/none.png"),
        ("<p>x</p>", _FONT.format("../media/none.woff2"), "missing_asset: media/none.woff2"),
        ('<img src="../media/cut.png">', "", "broken_asset: media/cut.png"),
        ('<img src="../media/broken.svg">', "", "broken_asset: media/broken.svg"),
        (_BOX.format("../media/cut.png"), "", "broken_asset: media/cut.png"),
        (_BOX.format("../media/text.png"), "", "broken_asset: media/text.png"),
        ('<svg width="40" height="40"><image href="../media/cut.png" width="40" height="40"/></svg>',
         "", "broken_asset: media/cut.png"),
        (_BOX.format("../media/bad.avif"), "", "broken_asset: media/bad.avif"),
        ('<svg width="40" height="40"><image href="../media/bad.avif" width="40" height="40"/></svg>',
         "", "broken_asset: media/bad.avif"),
        ('<img src="data:image/png;base64,AAAA">', "", "broken_asset: data: URL"),
        (f'<img src="{_CUT_URL}">', "", "broken_asset: data: URL"),
        (_BOX.format(_CUT_URL), "", "broken_asset: data: URL"),
        ("<p>x</p>", f"p::before {{ content: url({_CUT_URL}) }}", "broken_asset: data: URL"),
        (f'<svg width="40" height="40"><image href="{_CUT_URL}" width="40" height="40"/></svg>',
         "", "broken_asset: data: URL"),
        (_BOX.format("data:image/svg+xml;base64,PHN2Zz4="), "", "broken_asset: data: URL"),
        (_BOX.format("../media/broken.svg"), "", "broken_asset: media/broken.svg"),
        ('<img src="">', "", "broken_asset: empty src"),
        ("<p>x</p>", _FONT.format("../media/bad.woff2"), "broken_asset: media/bad.woff2"),
        ("<p>x</p>", _FONT.format("data:font/woff2;base64,AAAA"), "broken_asset: font qa"),
    ],
)
def test_dom_qa_reports_missing_and_broken_assets(tmp_path: Path, body: str, css: str, problem: str):
    require_chromium()
    result = _asset_result(_asset_package(tmp_path), body, css)
    assert result["status"] == "failed" and result["passed"] is False
    assert problem in result["problems"], result["problems"]
    assert str(tmp_path) not in json.dumps(result["problems"])


def test_dom_qa_accepts_assets_that_work(tmp_path: Path):
    require_chromium()
    pkg = _asset_package(tmp_path)
    data = base64.b64encode(_png_bytes(8, 8)).decode("ascii")
    body = (
        '<img src="../media/good.png"><img src="../media/sizeless.svg"><img>'
        f'<img src="data:image/png;base64,{data}">{_BOX.format("../media/good.png")}'
    )
    result = _asset_result(pkg, body, _FONT.format("../media/unused.woff2").split(" p {")[0])
    assert result["status"] == "ok", result["problems"]


# 3. Incomplete images.
@pytest.mark.parametrize("pillow", [True, False])
def test_truncated_and_damaged_images_fail(tmp_path: Path, monkeypatch, pillow: bool):
    if not pillow:
        _no_pillow(monkeypatch)
    png = _png_bytes(800, 1000)
    idat = png.index(b"IDAT")
    no_idat = png[: idat - 4] + png[-12:]
    cases = {
        "header_only.png": png[:40],
        "no_iend.png": png[:-12],
        "bad_crc.png": png[: idat + 6] + bytes([png[idat + 6] ^ 1]) + png[idat + 7:],
        "no_idat.png": no_idat,
        "no_eoi.jpg": _jpeg_skeleton()[:-2],
        "no_trailer.gif": _gif_skeleton()[:-1],
    }
    for name, data in cases.items():
        result = visual_qa.check_image_dimensions(_put(tmp_path / name, data))
        assert result["passed"] is False and _PROBLEM in result["problems"], name


def test_trailing_bytes_are_allowed_without_pillow(tmp_path: Path, monkeypatch):
    _no_pillow(monkeypatch)
    for name, data in (
        ("tail.jpg", _jpeg_skeleton() + b"trailer"),
        ("zeros.gif", _gif_skeleton() + b"\x00\x00"),
        ("tail.png", _png_bytes(800, 1000) + b"trailer"),
    ):
        result = visual_qa.check_image_dimensions(_put(tmp_path / name, data))
        assert result["passed"] is True, (name, result["problems"])


def test_pillow_decodes_the_whole_image_unless_a_size_limit_failed(tmp_path: Path, monkeypatch):
    image_module = pytest.importorskip("PIL.Image")

    def _chunk(tag: bytes, payload: bytes) -> bytes:
        crc = struct.pack(">I", zlib.crc32(tag + payload))
        return struct.pack(">I", len(payload)) + tag + payload + crc

    ihdr = struct.pack(">IIBBBBB", 800, 1000, 8, 2, 0, 0, 0)
    garbage = _put(
        tmp_path / "garbage.png",
        b"\x89PNG\r\n\x1a\n" + _chunk(b"IHDR", ihdr) + _chunk(b"IDAT", b"junk") + _chunk(b"IEND", b""),
    )
    assert _PROBLEM in visual_qa.check_image_dimensions(garbage)["problems"]
    for suffix, kind in (("jpg", "JPEG"), ("gif", "GIF")):
        buffer = io.BytesIO()
        image_module.new("RGB", (800, 1000), (1, 2, 3)).save(buffer, format=kind)
        good = visual_qa.check_image_dimensions(_put(tmp_path / f"a.{suffix}", buffer.getvalue()))
        assert good["passed"] is True, good["problems"]

    def _bomb(*_args, **_kwargs):
        raise image_module.DecompressionBombError("too large")

    good_png = _png(tmp_path / "good.png")
    monkeypatch.setattr(image_module, "open", _bomb)
    assert visual_qa.check_image_dimensions(good_png)["problems"] == [_PROBLEM]
    limited = visual_qa.check_image_dimensions(good_png, max_bytes=10)["problems"]
    assert len(limited) == 1 and "exceeds max" in limited[0]


# Without Pillow, what cannot be checked is not accepted.
@pytest.mark.parametrize(
    "name, data",
    [
        ("a.webp", b"RIFF\x04\x00\x00\x00WEBP"),
        ("a.bmp", b"BM\x10\x00\x00\x00\x00\x00\x00\x00"),
        ("a.tif", b"II*\x00junk"),
        ("a.tiff", b"MM\x00*junk"),
        ("a.avif", b"\x00\x00\x00\x1cftypavif"),
        ("a.heic", b"\x00\x00\x00\x1cftypheic"),
        ("a.ico", b"\x00\x00\x01\x00junk"),
        ("bmp.dat", b"BM\x10\x00\x00\x00\x00\x00\x00\x00"),
        ("webp.dat", b"RIFF\x04\x00\x00\x00WEBP"),
        ("unrecognised.bmp", b"junk"),
    ],
)
def test_a_raster_that_cannot_be_checked_is_broken_without_pillow(
    tmp_path: Path, monkeypatch, name: str, data: bytes
):
    _no_pillow(monkeypatch)
    assert visual_qa._broken_image(tmp_path / name, data) is True


def test_text_assets_are_not_taken_for_pictures(tmp_path: Path, monkeypatch):
    _no_pillow(monkeypatch)
    assert visual_qa._broken_image(tmp_path / "a.css", b"BMI { color: red }") is False
    assert visual_qa._broken_image(tmp_path / "a.png", _png_bytes(8, 8)) is False


def _chunk(tag: bytes, payload: bytes) -> bytes:
    crc = struct.pack(">I", zlib.crc32(tag + payload))
    return struct.pack(">I", len(payload)) + tag + payload + crc


@pytest.mark.parametrize("pillow", [True, False])
def test_malformed_structure_fails_listed_and_loaded_images(tmp_path: Path, monkeypatch, pillow):
    if not pillow:
        _no_pillow(monkeypatch)
    png = _png_bytes(800, 1000)
    ihdr = png[16:29]
    rest = png[33:]
    no_sof = _jpeg_skeleton()[:2] + _jpeg_skeleton()[15:]
    cases = {
        "full_iend.png": png[:-12] + _chunk(b"IEND", b"x"),
        "long_ihdr.png": png[:8] + _chunk(b"IHDR", ihdr + b"\x00") + rest,
        "late_ihdr.png": png[:8] + _chunk(b"teXt", b"a") + png[8:],
        "no_sof.jpg": no_sof,
    }
    for name, data in cases.items():
        assert visual_qa._broken_image(tmp_path / name, data) is True, name
        result = visual_qa.check_image_dimensions(_put(tmp_path / name, data))
        assert result["passed"] is False, name


class _LoadingBrowser(_FakeBrowser):
    """A fake browser whose every card asks the route guard for `url`."""

    def __init__(self, url: str, fails: bool = False):
        super().__init__()
        self.url, self.fails = url, fails

    def new_context(self, **kwargs):
        context = super().new_context(**kwargs)
        browser = self

        class _Route:
            class request:
                url = browser.url
                resource_type = "image"

            def abort(self):
                pass

            def continue_(self):
                pass

        real_new_page = context.new_page

        def _route(_pattern, guard):
            browser.guard = guard

        def _new_page():
            page = real_new_page()
            real_goto = page.goto

            def _goto(*args, **kw):
                browser.guard(_Route())
                if browser.fails:
                    raise RuntimeError("load failed")
                return real_goto(*args, **kw)

            page.goto = _goto
            return page

        context.route = _route
        context.new_page = _new_page
        return context


@pytest.mark.parametrize("fails", [False, True])
@pytest.mark.parametrize("output", ["preview", "sheet", "report", "link"])
def test_an_output_that_a_card_loads_is_refused(
    tmp_path: Path, monkeypatch, output: str, fails: bool
):
    image = _png(tmp_path / "in.png")
    card = _put(tmp_path / "card.html", _card("x"))
    first = {
        "output_path": tmp_path / "report.json",
        "contact_sheet_path": tmp_path / "sheet.png",
        "mobile_preview_dir": tmp_path / "previews",
    }
    visual_qa.build_qa_report([("in", image)], **first)
    asset = {
        "preview": tmp_path / "previews" / "in_mobile.png",
        "sheet": tmp_path / "sheet.png",
        "report": tmp_path / "report.json",
        "link": tmp_path / "alias.png",
    }[output]
    if output == "link":  # the card names a hard link to the sheet
        if not (tmp_path / "sheet.png").exists():
            pytest.skip("Pillow is unavailable")
        os.link(tmp_path / "sheet.png", asset)
    if not asset.exists():
        pytest.skip("Pillow is unavailable")
    _LoadingBrowser(asset.as_uri(), fails).install(monkeypatch)
    before = _tree(tmp_path)

    with pytest.raises(ValueError, match="a card loads it"):
        visual_qa.build_qa_report([("in", image)], html_entries=[("c", card)], **first)
    assert _tree(tmp_path) == before


@pytest.mark.parametrize("why", ["no_playwright", "load_error", "oversized_svg"])
def test_pictures_are_brought_up_to_date_when_a_card_was_not_inspected(
    tmp_path: Path, monkeypatch, why: str
):
    """An old preview or sheet left in place would show images that have since changed."""
    pytest.importorskip("PIL")
    image = _png(tmp_path / "in.png")
    outputs = {
        "output_path": tmp_path / "report.json",
        "contact_sheet_path": tmp_path / "sheet.png",
        "mobile_preview_dir": tmp_path / "previews",
    }
    visual_qa.build_qa_report([("in", image)], **outputs)
    old_preview = (tmp_path / "previews" / "in_mobile.png").read_bytes()
    old_sheet = (tmp_path / "sheet.png").read_bytes()
    _png(image, 800, 800)
    card = _put(tmp_path / "card.html", _card("x"))
    if why == "no_playwright":
        monkeypatch.setattr(visual_qa, "playwright_available", lambda: False)
    elif why == "load_error":
        _LoadingBrowser((tmp_path / "x.png").as_uri(), fails=True).install(monkeypatch)
    else:
        _FakeBrowser().install(monkeypatch)
        card = _put(tmp_path / "card.svg", f'<svg {_SVG_NS} width="9000" height="10"/>')

    report = visual_qa.build_qa_report([("in", image)], html_entries=[("c", card)], **outputs)

    assert report["status"] != "passed"
    assert (tmp_path / "previews" / "in_mobile.png").read_bytes() != old_preview
    assert (tmp_path / "sheet.png").read_bytes() != old_sheet
    assert report["items"][0]["mobile_preview"]["status"] == "ok"
    assert report["contact_sheet"]["status"] == "ok"
    assert json.loads(outputs["output_path"].read_text(encoding="utf-8")) == report


# 4. Outputs never destroy files.
def _tree(root: Path) -> dict[str, bytes]:
    return {str(p.relative_to(root)): p.read_bytes() for p in root.rglob("*") if p.is_file()}


@pytest.mark.parametrize(
    "case",
    [
        "report_is_input", "sheet_is_input", "preview_is_input", "report_is_card",
        "symlink_to_input", "hardlink_to_input", "report_is_sheet", "sheet_is_preview",
        "report_is_preview_dir", "foreign_report", "foreign_json", "foreign_sheet",
        "foreign_preview", "report_is_directory", "parent_is_file",
    ],
)
def test_outputs_that_would_destroy_a_file_are_refused(tmp_path: Path, capsys, monkeypatch, case: str):
    browser = _FakeBrowser().install(monkeypatch)
    image = _png(tmp_path / "in.png")
    card = _put(tmp_path / "card.html", _card("x"))
    out = tmp_path / "out"
    out.mkdir()
    os.symlink(image, out / "soft.png")
    os.link(image, out / "hard.png")
    _png(out / "other.png", 30, 30)
    _put(out / "notes.json", '{"schema": "something/else"}')
    _put(out / "notes.txt", "keep me")
    _png(out / "taken" / "in_mobile.png", 30, 30)
    _png(out / "mine" / "in_mobile.png", 30, 30)
    args = {
        "report_is_input": ["--report", image],
        "sheet_is_input": ["--contact-sheet", image],
        "preview_is_input": ["--image", f"x_mobile={out / 'x_mobile.png'}", "--image", f"x={image}",
                             "--mobile-preview-dir", out],
        "report_is_card": ["--report", card],
        "symlink_to_input": ["--contact-sheet", out / "soft.png"],
        "hardlink_to_input": ["--report", out / "hard.png"],
        "report_is_sheet": ["--report", out / "new", "--contact-sheet", out / "new"],
        "sheet_is_preview": ["--contact-sheet", out / "p" / "in_mobile.png",
                             "--mobile-preview-dir", out / "p"],
        "report_is_preview_dir": ["--report", out / "p", "--mobile-preview-dir", out / "p"],
        "foreign_report": ["--report", out / "notes.txt"],
        "foreign_json": ["--report", out / "notes.json"],
        "foreign_sheet": ["--contact-sheet", out / "other.png"],
        "foreign_preview": ["--mobile-preview-dir", out / "taken"],
        "report_is_directory": ["--report", out / "mine"],
        "parent_is_file": ["--report", out / "notes.txt" / "r.json"],
    }[case]
    if case == "preview_is_input":
        _png(out / "x_mobile.png")
    before = _tree(tmp_path)

    argv = ["visual-qa", "--image", f"in={image}", "--html", f"c={card}", *map(str, args)]
    captured = _run_linkedin(capsys, *argv, expect=1)
    assert "error" in (captured.out + captured.err).lower()
    assert _tree(tmp_path) == before and browser.launches == 0


def test_outputs_of_an_earlier_run_are_replaced(tmp_path: Path):
    image = _png(tmp_path / "in.png")
    kwargs = {
        "output_path": tmp_path / "report.json",
        "contact_sheet_path": tmp_path / "sheet.png",
        "mobile_preview_dir": tmp_path / "previews",
    }
    for _run in range(2):
        report = visual_qa.build_qa_report([("in", image)], **kwargs)
        assert report["status"] == "passed"
    assert report["schema"] == "howlwriter.linkedin_visual_qa/v1"
    assert not list(tmp_path.rglob("*.tmp"))
    if visual_qa.pillow_available():
        from PIL import Image

        for name in ("sheet.png", "previews/in_mobile.png"):
            with Image.open(tmp_path / name) as written:
                assert written.text["Software"] == "howlwriter visual-qa"


# 5. No tracebacks.
def test_damaged_and_unreadable_images_are_failed_items(tmp_path: Path, capsys, monkeypatch):
    good = _png(tmp_path / "good.png")
    damaged = _put(tmp_path / "damaged.png", _png_bytes(800, 1000)[:40])
    locked = _png(tmp_path / "locked.png")
    real_read = Path.read_bytes

    def _read(self):
        if self.name == "locked.png":
            raise PermissionError(13, "Permission denied", str(self))
        return real_read(self)

    monkeypatch.setattr(Path, "read_bytes", _read)
    data = _run_linkedin_json(
        capsys, "visual-qa", "visual-qa",
        "--image", f"good={good}", "--image", f"damaged={damaged}", "--image", f"locked={locked}",
        "--mobile-preview-dir", str(tmp_path / "previews"),
        "--contact-sheet", str(tmp_path / "sheet.png"), expect=3,
    )
    assert [item["passed"] for item in data["items"]] == [True, False, False]
    if visual_qa.pillow_available():
        previews = [item["mobile_preview"] for item in data["items"]]
        assert [p["status"] for p in previews] == ["ok", "error", "error"]
        assert previews[1]["reason"] and previews[2]["reason"]
        assert data["contact_sheet"]["skipped"] == ["damaged", "locked"]
        assert data["contact_sheet"]["count"] == 1
    text = _run_linkedin(
        capsys, "visual-qa", "--image", f"damaged={damaged}",
        "--contact-sheet", str(tmp_path / "none.png"), expect=3,
    ).out
    assert "visual-qa: FAILED" in text and not (tmp_path / "none.png").exists()


def test_preview_helpers_report_errors_instead_of_raising(tmp_path: Path):
    pytest.importorskip("PIL")
    bad = _put(tmp_path / "bad.png", _png_bytes(800, 1000)[:40])
    preview = visual_qa.generate_mobile_preview(bad, tmp_path / "p.png")
    assert preview["status"] == "error" and preview["reason"]
    sheet = visual_qa.build_contact_sheet([("bad", bad)], tmp_path / "sheet.png")
    assert sheet["status"] == "skipped" and sheet["skipped"] == ["bad"]
