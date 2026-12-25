"""Visual QA must judge a card as a reader sees it, and name what it did not look at."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from howlwriter.linkedin import visual_qa
from tests.linkedin.test_campaign_cli import (
    _CLEAN_CARD_HTML,
    _run_linkedin,
    _run_linkedin_json,
)
from tests.linkedin.test_visual_qa import _card, _FakeBrowser, require_chromium
from tests.linkedin.test_visual_qa_inputs import _png, _put

_SVG_NS = 'xmlns="http://www.w3.org/2000/svg"'


def _svg(body: str) -> str:
    return f'<svg {_SVG_NS} width="400" height="400" font-size="30">{body}</svg>'


def _run(tmp_path: Path, text: str, name: str = "card.html", size=(400, 400)) -> dict:
    require_chromium()
    return visual_qa.check_html_dom_qa(_put(tmp_path / name, text), viewport=size)


def _kinds(result: dict) -> set[str]:
    return {problem.split(":")[0] for problem in result["problems"]}


# 1. Entry animations.
_STACKED = '<div class="c"><h2 style="margin:100px 20px 0">Alpha</h2>' \
    '<h2 style="margin:{gap}px 20px">Beta</h2></div>'
_FADE = "h2{margin:0}@keyframes f{to{opacity:1}}"


@pytest.mark.parametrize("css", [
    ".c{opacity:0;animation:f .6s .2s forwards}",
    ".c{opacity:0;animation:f 9s 9s forwards}",
])
def test_text_is_measured_after_its_entry_animation(tmp_path: Path, css: str):
    stacked = _run(tmp_path, _card(_STACKED.format(gap=-20), _FADE + css))
    assert _kinds(stacked) == {"label_overlap"}
    apart = _run(tmp_path, _card(_STACKED.format(gap=60), _FADE + css))
    assert apart["passed"] is True, apart["problems"]


def test_endless_animation_is_measured_at_its_base_state(tmp_path: Path):
    css = "@keyframes g{from,to{transform:translateX(900px)}}h2{animation:g 2s infinite}"
    result = _run(tmp_path, _card("<h2>Steady</h2>", css))
    assert result["passed"] is True, result["problems"]
    base = "@keyframes g{from,to{transform:none}}h2{animation:g 2s infinite;margin-left:900px}"
    assert "clipped_text" in _kinds(_run(tmp_path, _card("<h2>Steady</h2>", base)))


# 2. A clipped ribbon whose text is all there.
_RIBBON = '<div style="position:relative;width:400px;height:400px;overflow:hidden">' \
    '<div style="position:absolute;right:{right}px;top:40px;width:240px;transform:rotate(45deg);' \
    'background:#c03;color:#fff;text-align:center">NEW</div><h2>Notes</h2></div>'


def test_clipped_ribbon_passes_only_while_its_text_is_whole(tmp_path: Path):
    whole = _run(tmp_path, _card(_RIBBON.format(right=-60)))
    assert whole["passed"] is True, whole["problems"]
    cut = _run(tmp_path, _card(_RIBBON.format(right=-125)))
    assert {"clipped_text", "overflow"} <= _kinds(cut)


def test_a_filled_field_outside_the_card_is_not_decoration(tmp_path: Path):
    field = '<div style="width:400px;height:400px;overflow:hidden">' \
        '<input value="kept" style="margin-left:{}px;width:200px"></div>'
    assert "overflow" in _kinds(_run(tmp_path, _card(field.format(300))))
    assert _run(tmp_path, _card(field.format(20)))["passed"] is True


# 3. Text on a path that is too short.
def _on_path(end: int, attrs: str = "", path: str = "", text: str = "Every word counts") -> str:
    return _svg(f'<path id="p" d="M20 200 H{end}" {path} fill="none"/>'
                f'<text><textPath href="#p" {attrs}>{text}</textPath></text>')


@pytest.mark.parametrize(("short", "fits"), [
    (_on_path(150), _on_path(380)),
    (_on_path(380, 'startOffset="60%"'), _on_path(380, 'startOffset="50%" text-anchor="middle"')),
    (_on_path(380, 'text-anchor="end"'), _on_path(380, 'startOffset="100%" text-anchor="end"')),
    (_on_path(380, 'startOffset="60"', 'pathLength="100"'),
     _on_path(380, 'startOffset="10"', 'pathLength="100"')),
    (_on_path(150, 'textLength="300" lengthAdjust="spacingAndGlyphs"'),
     _on_path(150, 'textLength="120" lengthAdjust="spacingAndGlyphs"')),
    (_on_path(380).replace('href="#p"', 'href="#gone"'),
     _on_path(380, text="\n   Every   word counts\n  ")),
])
def test_text_that_does_not_fit_its_path_is_clipped(tmp_path: Path, short: str, fits: str):
    cut = _run(tmp_path, short, "card.svg")
    assert _kinds(cut) == {"clipped_text"}, cut["problems"]
    assert "path" in cut["problems"][0]
    whole = _run(tmp_path, fits, "card.svg")
    assert whole["passed"] is True, whole["problems"]


# 4. <use>.
@pytest.mark.parametrize("target", [
    '<defs><g id="t"><text y="30">Hidden words</text></g></defs>',
    '<symbol id="t"><text y="30">Hidden words</text></symbol>',
    '<defs><text id="t" y="30">Hidden words</text></defs>',
    '<defs><text id="w" y="30">Hidden words</text><g id="t"><use href="#w"/></g></defs>',
])
def test_text_drawn_through_use_is_unchecked(tmp_path: Path, target: str):
    result = _run(tmp_path, _svg(f'{target}<use href="#t" x="20" y="20"/>'), "card.svg")
    assert _kinds(result) == {"unchecked_content"}, result["problems"]


def test_use_of_a_shape_is_fine(tmp_path: Path):
    body = '<symbol id="t"><rect width="40" height="40"/></symbol><use href="#t" x="20" y="20"/>'
    result = _run(tmp_path, _svg(body), "card.svg")
    assert result["passed"] is True, result["problems"]


@pytest.mark.parametrize("href", ["#gone", "icons.svg#a", "absent.svg#a"])
def test_use_that_draws_nothing_is_a_missing_asset(tmp_path: Path, href: str):
    _put(tmp_path / "icons.svg", f'<svg {_SVG_NS}><rect id="a" width="40" height="40"/></svg>')
    body = f'<rect width="9" height="9"/><use href="{href}" x="20" y="20"/>'
    result = _run(tmp_path, _svg(body), "card.svg")
    assert _kinds(result) == {"missing_asset"}, result["problems"]


# 5. Nothing drawn.
@pytest.mark.parametrize(("body", "css"), [
    ("", ""),
    ('<div style="display:none"><h1>All hidden</h1></div>', ""),
    ('<div id="app"></div><script>app.textContent = "filled"</script>', "body{background:#0a0a12}"),
    ('<h1 style="color:#fff">White on white</h1>', ""),
    ('<div style="position:absolute;inset:0;background:#123"></div>', ""),
])
def test_a_card_that_draws_nothing_fails(tmp_path: Path, body: str, css: str):
    result = _run(tmp_path, _card(body, css))
    assert _kinds(result) == {"unchecked_content"}, result["problems"]
    assert "nothing visible was drawn" in result["problems"][0]


@pytest.mark.parametrize(("body", "css"), [
    ('<div style="width:50px;height:50px;background:#000"></div>', ""),
    ("", "body{background:linear-gradient(#123,#456)}"),
    ('<svg width="100" height="100"><circle cx="50" cy="50" r="40"/></svg>', ""),
    ('<h1 style="opacity:0;animation:f 1s forwards">Late</h1>', "@keyframes f{to{opacity:1}}"),
])
def test_a_card_with_only_shapes_or_a_background_is_not_empty(tmp_path: Path, body, css):
    result = _run(tmp_path, _card(body, css))
    assert result["passed"] is True, result["problems"]


# 6. A card's own size.
def _sized(content: str) -> str:
    return f'<!doctype html><meta charset="utf-8"><meta name="viewport" content="{content}">' \
        '<body style="margin:0;overflow:hidden"><h1 style="margin:0 0 0 450px">Wide</h1>'


def test_html_card_is_checked_at_the_size_it_states(tmp_path: Path):
    result = _run(tmp_path, _sized("width=627, height=300"))
    assert result["passed"] is True, result["problems"]
    assert result["viewport"] == {"width": 627, "height": 300}
    assert any("627x300" in note for note in result["notes"])


@pytest.mark.parametrize("content", [
    "width=device-width, initial-scale=1", "width=627", "width=627, height=100",
    "width=5000, height=300", "width=627px, height=300",
])
def test_other_viewport_values_keep_the_size_of_the_run(tmp_path: Path, content: str):
    result = _run(tmp_path, _sized(content))
    assert result["viewport"] == {"width": 400, "height": 400}
    assert result["passed"] is False and "notes" not in result


def test_commented_out_viewport_is_ignored(tmp_path: Path):
    card = '<!-- <meta name="viewport" content="width=900, height=900"> -->' + _card("<p>x</p>")
    assert _run(tmp_path, card)["viewport"] == {"width": 400, "height": 400}


# 7. Outputs inside the scanned folders.
@pytest.mark.parametrize(("flag", "where"), [
    ("--contact-sheet", "media/sheet.png"),
    ("--mobile-preview-dir", "media"),
    ("--mobile-preview-dir", "html/previews"),
    ("--report", "html/qa/report.json"),
])
def test_output_inside_a_scanned_folder_is_refused_first(
    tmp_path: Path, capsys, monkeypatch, flag: str, where: str
):
    _FakeBrowser().install(monkeypatch)
    pkg = tmp_path / "pkg"
    _png(pkg / "media" / "a.png")
    _put(pkg / "html" / "c.html", _CLEAN_CARD_HTML)
    before = sorted(pkg.rglob("*"))
    captured = _run_linkedin(
        capsys, "visual-qa", "--package-dir", str(pkg), "--report", str(tmp_path / "r.json"),
        flag, str(pkg / where), expect=1,
    )
    said = captured.out + captured.err
    assert "outside" in said and len(said.strip().splitlines()) == 1
    assert sorted(pkg.rglob("*")) == before and not (tmp_path / "r.json").exists()


def test_output_elsewhere_in_the_package_survives_a_second_run(tmp_path: Path, capsys, monkeypatch):
    pkg = tmp_path / "pkg"
    _png(pkg / "media" / "a.png")
    args = ("visual-qa", "--package-dir", str(pkg), "--contact-sheet", str(pkg / "out" / "sheet.png"),
            "--mobile-preview-dir", str(pkg / "media-previews"), "--report", str(pkg / "qa.json"))
    for _ in range(2):
        data = _run_linkedin_json(capsys, "visual-qa", *args)
        assert "notes" not in data, data["notes"]


# 8. Files nobody looked at.
def test_files_outside_the_scanned_folders_are_named(tmp_path: Path, capsys, monkeypatch):
    _FakeBrowser().install(monkeypatch)
    pkg = tmp_path / "pkg"
    _png(pkg / "media" / "a.png")
    _put(pkg / "VERIFICATION" / "proof.png", "x")
    _put(pkg / "notes.txt", "x")
    _put(pkg / "html" / "bg.png", "x")
    clean = _run_linkedin_json(capsys, "visual-qa", "visual-qa", "--package-dir", str(pkg))
    assert "notes" not in clean

    _put(pkg / "card.html", _CLEAN_CARD_HTML)
    _png(pkg / "cards" / "x.PNG")
    _put(pkg / "media" / "stray.html", _CLEAN_CARD_HTML)
    data = _run_linkedin_json(capsys, "visual-qa", "visual-qa", "--package-dir", str(pkg))
    assert data["status"] == "passed"
    (note,) = data["notes"]
    assert "card.html" in note and "cards/x.PNG" in note and str(tmp_path) not in note
    assert "media/stray.html" in note and "media/a.png" not in note
    out = _run_linkedin(capsys, "visual-qa", "--package-dir", str(pkg)).out
    assert f"note: {note}" in out

    for index in range(9):
        _png(pkg / "cards" / f"n{index}.png")
    long = _run_linkedin_json(capsys, "visual-qa", "visual-qa", "--package-dir", str(pkg))
    assert "and 7 more" in long["notes"][0]


def test_release_package_shows_the_note_as_well(tmp_path: Path, capsys, monkeypatch):
    _FakeBrowser().install(monkeypatch)
    pkg = tmp_path / "pkg"
    _put(pkg / "p1" / "post.txt", "One idea.")
    _png(pkg / "p1" / "card.png")
    _png(pkg / "cards" / "old.png")
    spec = _put(tmp_path / "spec.json", json.dumps(
        [{"id": "p1", "post_path": "p1/post.txt", "media_path": "p1/card.png"}]))
    out = _run_linkedin(capsys, "release-package", "--package-dir", str(pkg), "--spec", str(spec),
                        "--generate-docs", "--visual-qa").out
    assert "visual QA note: not looked at: cards/old.png" in out
    assert "p1/card.png" not in out.split("not looked at")[1]


def test_a_named_or_loaded_file_is_not_listed(tmp_path: Path, capsys):
    require_chromium()
    pkg = tmp_path / "pkg"
    _png(pkg / "assets" / "logo.png")
    _png(pkg / "extra.png")
    _put(pkg / "html" / "c.html", _card('<img src="../assets/logo.png" width="100">'))
    data = _run_linkedin_json(
        capsys, "visual-qa", "visual-qa", "--package-dir", str(pkg),
        "--image", f"extra={pkg / 'extra.png'}",
    )
    assert "notes" not in data, data
