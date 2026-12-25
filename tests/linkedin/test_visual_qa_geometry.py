"""The DOM check judges the text that is drawn, and fails what it cannot look into."""

from __future__ import annotations

import re
from pathlib import Path

import pytest

from howlwriter.linkedin import visual_qa

from tests.linkedin.test_visual_qa import require_chromium

_CSS = (
    "html, body { margin: 0; padding: 0; width: 600px; height: 600px; overflow: hidden; }"
    "body { font: 20px sans-serif; position: relative; }"
    "h1, h2, p { margin: 0; font-size: 20px; }"
    ".at { position: absolute; left: 20px; }"
)


def _check(tmp_path: Path, body: str, css: str = "") -> dict:
    require_chromium()
    path = tmp_path / "card.html"
    path.write_text(
        f'<!doctype html><html><head><meta charset="utf-8"><style>{_CSS}{css}</style></head>'
        f"<body>{body}</body></html>",
        encoding="utf-8",
    )
    return visual_qa.check_html_dom_qa(path, viewport=(600, 600))


def _svg(content: str) -> str:
    return f'<svg width="500" height="300" font-size="20">{content}</svg>'


_WRAPS = "one two three four five six seven eight"
_NEXT = '<h2 class="at" style="top:50px">Next heading</h2>'


@pytest.mark.parametrize(
    "body",
    [
        f'<h1 class="at" style="top:20px;width:120px;height:24px">{_WRAPS}</h1>{_NEXT}',
        f'<div data-qa-label="a" class="at" style="top:20px;width:120px;height:24px">{_WRAPS}</div>'
        f"{_NEXT}",
        '<h1 class="at" style="top:20px;width:60px;white-space:nowrap">A long headline here</h1>'
        '<h2 style="position:absolute;left:130px;top:20px">Neighbour</h2>',
        _svg('<text y="40"><tspan x="20">First span</tspan><tspan x="20">Second span</tspan></text>'),
        _svg('<path id="p" d="M20 40H400" fill="none"/><text><textPath href="#p">First path'
             '</textPath><textPath href="#p">Second path</textPath></text>'),
        # The padding of an explicit label is part of it.
        '<div data-qa-label="padded" class="at" style="top:20px;padding:30px">a</div>'
        '<h2 class="at" style="top:25px">b</h2>',
    ],
    ids=["wrapped", "wrapped-label", "nowrap", "tspans", "textpaths", "padding"],
)
def test_overlapping_text_is_reported(tmp_path: Path, body: str):
    res = _check(tmp_path, body)
    assert res["checks"]["label_overlaps"], res["problems"]
    assert res["passed"] is False


@pytest.mark.parametrize(
    "body",
    [
        f'<h1 class="at" style="top:20px;width:120px;height:24px">{_WRAPS}</h1>'
        + _svg('<line x1="0" y1="55" x2="400" y2="55" stroke="red" stroke-width="2"/>'),
        f'<div data-qa-label="a" class="at" style="top:20px;width:120px;height:24px">{_WRAPS}</div>'
        '<svg width="500" height="300"><line x1="0" y1="55" x2="400" y2="55" stroke="red"/></svg>',
        # Between two words.
        '<h1 class="at" style="top:20px;word-spacing:80px">left right</h1>'
        '<svg width="500" height="300" style="position:absolute;left:0;top:0">'
        '<line x1="90" y1="0" x2="90" y2="100" stroke="red"/></svg>',
    ],
    ids=["heading", "label", "between-words"],
)
def test_a_line_through_drawn_text_is_reported(tmp_path: Path, body: str):
    res = _check(tmp_path, body)
    assert res["checks"]["line_label_collisions"], res["problems"]


@pytest.mark.parametrize(
    "body",
    [
        '<h1 class="at" style="top:20px;height:200px">Title</h1>'
        '<div data-qa-label="badge" class="at" style="top:120px">Badge</div>',
        '<p class="at" style="top:20px"><span data-qa-label="a">Next to</span>'
        '<span data-qa-label="b">each other</span></p>',
        '<h1 class="at" style="top:20px;letter-spacing:-1px;font-kerning:normal">AV<span>To</span></h1>',
        *(
            f'<div class="at" style="top:20px;width:110px"><h1 style="line-height:{height}">{_WRAPS}'
            f'</h1><h2 style="line-height:{height}">stacked right below</h2></div>'
            for height in ("1", "0.9")
        ),
        _svg('<text y="80" font-size="60"><tspan x="20">Tight gjpqy</tspan>'
             '<tspan x="20" dy="1em">Lines ABCd</tspan></text>'),
        _svg('<text y="80" font-size="60"><tspan x="20">A</tspan><tspan dx="-3">V</tspan></text>'),
        _svg('<text x="20" y="40">one <tspan font-weight="bold">two</tspan> three</text>'),
        _svg('<g transform="rotate(30 100 100)"><text y="60"><tspan x="40">turned line</tspan>'
             '<tspan x="40" dy="24">second line</tspan></text></g>'),
    ],
    ids=["below-badge", "inline", "kerned", "height-1", "height-0.9", "tight-svg", "kerned-svg",
         "inline-svg", "turned-svg"],
)
def test_clean_text_stays_clean(tmp_path: Path, body: str):
    res = _check(tmp_path, body)
    assert res["passed"] is True, res["problems"]


@pytest.mark.parametrize(
    ("body", "side"),
    [
        ('<input style="width:60px" value="a value far too long to fit">', "right"),
        ('<input style="width:60px" placeholder="a placeholder far too long to fit">', "right"),
        ('<input type="number" style="width:60px" placeholder="a number of some long kind">',
         "right"),
        ('<textarea style="width:200px;height:24px">one\ntwo\nthree</textarea>', "bottom"),
        ('<textarea style="width:100px;height:24px" placeholder="one two three four five six">'
         "</textarea>", "bottom"),
    ],
    ids=["value", "placeholder", "number", "textarea", "textarea-placeholder"],
)
def test_form_text_that_does_not_fit_is_clipped(tmp_path: Path, body: str, side: str):
    res = _check(tmp_path, body)
    assert side in {item["side"] for item in res["checks"]["clipped_text"]}, res["problems"]
    assert res["passed"] is False


def test_fitting_and_hidden_form_fields_are_clean(tmp_path: Path):
    res = _check(
        tmp_path,
        '<input value="fits"><input placeholder="fits"><textarea>fits</textarea>'
        '<input style="width:20px;display:none" value="hidden and much too long">'
        '<input style="width:20px;visibility:hidden" value="hidden and much too long">'
        '<input type="checkbox"><input style="width:20px">',
    )
    assert res["passed"] is True, res["problems"]


_SHADOW = '<{tag}><template shadowrootmode="{mode}"><p>unseen</p></template></{tag}>'


@pytest.mark.parametrize(
    ("body", "element"),
    [
        ("<iframe srcdoc='<p>inside</p>'></iframe>", "iframe"),
        ("<object></object>", "object"),
        ('<embed type="text/plain">', "embed"),
        ("<canvas></canvas>", "canvas"),
        ("<video></video>", "video"),
        (_SHADOW.format(tag="div", mode="open"), "div"),
        (_SHADOW.format(tag="section", mode="closed"), "section"),
        (_SHADOW.format(tag="my-card", mode="closed"), "my-card"),
    ],
)
def test_content_that_cannot_be_looked_into_fails(tmp_path: Path, body: str, element: str):
    res = _check(tmp_path, body)
    assert res["passed"] is False
    assert [p for p in res["problems"] if p.startswith(f"unchecked_content: {element}")]
    assert len(res["checks"]["unchecked_content"]) == 1
    # With a line of text, because a card on which nothing is drawn fails.
    hidden = _check(tmp_path, f'<div style="display:none">{body}</div><p>shown</p>')
    assert hidden["passed"] is True, hidden["problems"]


def test_a_frameset_fails_and_a_missing_frame_stays_missing(tmp_path: Path):
    require_chromium()
    card = tmp_path / "set.html"
    card.write_text(
        '<!doctype html><html><frameset><frame src="gone.html"></frameset></html>', encoding="utf-8"
    )
    res = visual_qa.check_html_dom_qa(card)
    assert "missing_asset: gone.html" in res["problems"]
    assert [p for p in res["problems"] if p.startswith("unchecked_content: frame")]


def test_text_that_cannot_be_measured_gets_a_note_and_still_passes(tmp_path: Path):
    res = _check(
        tmp_path,
        '<p class="b">x</p><p class="a" data-n="42">x</p>'
        '<p style="clip-path:inset(0)">path</p>'
        '<p style="position:absolute;top:200px;clip:rect(0,90px,90px,0)">clip</p>'
        '<div style="mask-image:linear-gradient(black,black)"><p>mask</p></div>'
        '<p style="clip-path:inset(0)">fourth</p>',
        '.b::before { content: "before" } .a::after { content: attr(data-n) }',
    )
    assert res["status"] == "ok", res["problems"]
    generated, masked = res["notes"]
    assert "::before" in generated and 'p "x", p "x"' in generated
    assert all(f'"{word}"' in masked for word in ("path", "clip", "mask"))
    assert "fourth" not in masked
    assert "unmeasured" not in res["checks"]


@pytest.mark.parametrize(
    "field",
    [
        '<input value="typed">',
        '<input placeholder="hint">',
        '<input type="submit" value="Send">',
        "<textarea>typed</textarea>",
        '<textarea placeholder="hint"></textarea>',
        "<select><option>choice</option></select>",
    ],
    ids=["value", "placeholder", "button", "textarea", "textarea-placeholder", "select"],
)
def test_masked_form_text_gets_a_note(tmp_path: Path, field: str):
    res = _check(tmp_path, f'<div style="clip-path:inset(0)">{field}</div>')
    assert res["status"] == "ok", res["problems"]
    assert any("clip-path" in note for note in res.get("notes", [])), res


def test_masked_form_controls_without_text_get_no_note(tmp_path: Path):
    res = _check(
        tmp_path,
        '<div style="clip-path:inset(0)"><input><input type="checkbox"><textarea></textarea>'
        '<input type="submit" style="display:none" value="Send"><select></select></div>',
    )
    assert res["status"] == "ok" and "notes" not in res, res


@pytest.mark.parametrize(
    "body",
    [
        # Side by side on one line, further into each other than kerning goes.
        _svg('<text y="80" font-size="60"><tspan x="20">A</tspan><tspan dx="-10">V</tspan></text>'),
        # Two lines closer than 0.9em.
        _svg('<text y="80" font-size="60"><tspan x="20">First</tspan>'
             '<tspan x="20" dy="0.6em">Second</tspan></text>'),
        _svg('<text y="80" font-size="60"><tspan data-qa-label="a" x="20">A</tspan>'
             '<tspan data-qa-label="b" dx="-10">V</tspan></text>'),
        # The first line stands in the <text> itself.
        _svg('<text x="20" y="80" font-size="60">First<tspan x="20" dy="0.6em">Second</tspan></text>'),
        _svg('<text x="20" y="80" font-size="60">First<tspan x="40" y="80">Second</tspan></text>'),
        _svg('<g transform="rotate(8)"><text x="20" y="80" font-size="60">First'
             '<tspan x="20" dy="0.6em">Second</tspan></text></g>'),
        _svg('<text x="20" y="80" font-size="60"><tspan>Outer<tspan x="40" y="85">Inner</tspan>'
             "</tspan></text>"),
    ],
    ids=["deep-kerning", "half-line", "explicit-spans", "text-and-span", "text-and-span-on-one-spot",
         "turned-text-and-span", "nested-spans"],
)
def test_spans_of_one_text_keep_the_minimum_overlap(tmp_path: Path, body: str):
    res = _check(tmp_path, body)
    assert res["checks"]["label_overlaps"], res["problems"]


_SAME_SPOT = '<tspan x="60" y="60">First span</tspan><tspan x="60" y="60">Second span</tspan>'


@pytest.mark.parametrize(
    "content",
    [
        f'<g transform="rotate(30 100 100)"><text>{_SAME_SPOT}</text></g>',
        f'<text transform="rotate(30 100 100)">{_SAME_SPOT}</text>',
        f'<text style="transform:rotate(12deg)">{_SAME_SPOT}</text>',
        f'<g transform="skewX(20)"><text>{_SAME_SPOT}</text></g>',
        f'<g transform="translate(400 0) scale(-1 1)"><text>{_SAME_SPOT}</text></g>',
        '<g transform="rotate(30 100 100)"><text><tspan data-qa-label="a" x="60" y="60">First'
        '</tspan><tspan x="60" y="60">Second</tspan></text></g>',
    ],
    ids=["group", "attribute", "css", "skew", "flip", "explicit"],
)
def test_spans_drawn_on_one_spot_in_turned_text_are_reported(tmp_path: Path, content: str):
    res = _check(tmp_path, _svg(content))
    pairs = res["checks"]["label_overlaps"]
    assert len(pairs) == 1 and pairs[0]["a"].startswith("tspan"), res["problems"]


def test_explicit_spans_on_separate_lines_of_turned_text_are_clean(tmp_path: Path):
    res = _check(
        tmp_path,
        _svg('<g transform="rotate(30 100 100)"><text><tspan data-qa-label="a" x="60" y="60">'
             'A turned line of text</tspan><tspan data-qa-label="b" x="60" y="100">and another'
             "</tspan></text></g>"),
    )
    assert res["passed"] is True, res["problems"]


# Fonts large enough that 0.1em is far more than the 2px minimum.
@pytest.mark.parametrize(
    "spans",
    [
        # Far enough for the ink to meet, past the side bearings of both letters.
        '<tspan x="20">H</tspan><tspan dx="-48">H</tspan>',
        '<tspan x="20">nn</tspan><tspan dx="-48">nn</tspan>',
        '<tspan x="20" style="font-kerning:none">A</tspan><tspan dx="-16">V</tspan>',
    ],
    ids=["capitals", "lowercase", "no-kerning"],
)
@pytest.mark.parametrize("turn", ["", "rotate(8)"], ids=["level", "turned"])
def test_large_spans_pushed_together_are_reported(tmp_path: Path, spans: str, turn: str):
    res = _check(tmp_path, _svg(f'<text transform="{turn}" y="180" font-size="200">{spans}</text>'))
    assert res["checks"]["label_overlaps"], res["problems"]


@pytest.mark.parametrize(
    "spans",
    [
        '<tspan x="20">H</tspan><tspan>H</tspan>',
        '<tspan x="20">A</tspan><tspan dx="-8">V</tspan>',
        '<tspan x="20" letter-spacing="-12">nn</tspan><tspan>nn</tspan>',
    ],
    ids=["natural", "kerned", "letter-spacing"],
)
def test_large_spans_as_typeset_are_clean(tmp_path: Path, spans: str):
    res = _check(tmp_path, _svg(f'<text y="180" font-size="200">{spans}</text>'))
    assert res["passed"] is True, res["problems"]


@pytest.mark.parametrize(
    ("body", "css"),
    [
        ('<div style="clip-path:inset(0)"><p class="g"></p></div>', '.g::before { content: "made" }'),
        ('<div style="mask-image:linear-gradient(black,black)"><p class="g"></p></div>',
         '.g::after { content: "made" }'),
        ('<p class="g"></p>', '.g::before { content: "made"; clip-path: inset(0) }'),
        ('<p class="g"></p>',
         '.g::after { content: "made"; mask-image: linear-gradient(black,black) }'),
        ('<p class="g"></p>',
         '.g::before { content: "made"; position: absolute; clip: rect(0,90px,90px,0) }'),
        ('<p class="g" style="visibility:hidden;clip-path:inset(0)"></p>',
         '.g::before { content: "made"; visibility: visible }'),
    ],
    ids=["ancestor-clip", "ancestor-mask", "own-clip-path", "own-mask", "own-clip", "hidden-host"],
)
def test_masked_generated_text_gets_both_notes(tmp_path: Path, body: str, css: str):
    res = _check(tmp_path, body, css)
    assert res["status"] == "ok", res["problems"]
    generated, masked = res["notes"]
    assert "::before" in generated and "clip-path" in masked


def test_a_smaller_word_does_not_take_the_height_of_a_larger_one(tmp_path: Path):
    res = _check(
        tmp_path,
        '<h1 class="at" style="top:20px;line-height:80px"><span style="font-size:60px">Big</span> '
        'small words here</h1>'
        # Above the small words, level with the top of the large one.
        '<div data-qa-label="badge" class="at" style="top:35px;left:170px;font-size:10px;'
        'line-height:10px">badge</div>',
    )
    assert res["passed"] is True, res["problems"]


def test_a_span_shifted_sideways_is_not_joined_to_its_line(tmp_path: Path):
    res = _check(
        tmp_path,
        '<h1 class="at" style="top:20px">left <span style="position:relative;left:300px">right'
        '</span></h1><div data-qa-label="badge" class="at" style="top:20px;left:150px">badge</div>',
    )
    assert res["passed"] is True, res["problems"]


@pytest.mark.parametrize(
    "body",
    [
        "<div>plain text<p>a paragraph</p></div><span>a span</span>",
        '<div style="display:flex;gap:9px"><span slot="named">slotted</span><p>next</p></div>',
        '<my-card>custom <b slot="x">element</b></my-card><font-face>reserved name</font-face>',
    ],
    ids=["plain", "slot-attribute", "custom"],
)
def test_the_shadow_root_probe_leaves_the_card_as_drawn(tmp_path: Path, body: str):
    require_chromium()
    path = tmp_path / "card.html"
    path.write_text(
        f"<!doctype html><html><head><style>{_CSS}</style></head><body>{body}</body></html>",
        encoding="utf-8",
    )
    from playwright.sync_api import sync_playwright

    with sync_playwright() as pw:
        browser = pw.chromium.launch()
        try:
            page = browser.new_page(
                viewport={"width": 600, "height": 600}, java_script_enabled=False
            )
            page.goto(path.as_uri())
            before = page.screenshot()
            checks = page.evaluate(
                visual_qa._DOM_QA_JS, {"width": 600, "height": 600, "tolerance": 1.0}
            )
            assert checks["unchecked_content"] == []
            assert page.screenshot() == before
        finally:
            browser.close()


def test_decorative_and_hidden_generated_content_gets_no_note(tmp_path: Path):
    res = _check(
        tmp_path,
        '<p class="one">x</p><p class="hid">x</p><p class="img">x</p>'
        '<div style="clip-path:inset(0);width:9px;height:9px"></div>',
        '.one::before { content: "•" } .hid::after { content: "secret"; visibility: hidden }'
        ".img::before { content: linear-gradient(red, blue) }",
    )
    assert res["status"] == "ok" and "notes" not in res, res


def test_empty_results_carry_the_new_check():
    assert visual_qa._empty_dom_checks()["unchecked_content"] == []


@pytest.mark.parametrize(
    "content",
    [
        '<text x="20" y="40">First<tspan x="20" dy="1em">Second</tspan></text>',
        '<text x="20" y="40">One <tspan>two <tspan font-weight="700">three</tspan> four</tspan> five</text>',
        '<text x="20" y="40">E = mc<tspan dy="-0.4em" font-size="0.6em">2</tspan></text>',
        # The box of a text of two lines is empty beside the short one.
        '<text><tspan x="20" y="40">A long first line of text</tspan><tspan x="20" y="70">Short</tspan>'
        '</text><text x="150" y="70">Badge</text>'
        '<line x1="150" y1="66" x2="300" y2="66" stroke="red" transform="translate(80 0)"/>',
    ],
    ids=["next-line", "nested-in-one-line", "superscript", "beside-the-short-line"],
)
def test_a_text_and_its_own_spans_are_clean(tmp_path: Path, content: str):
    res = _check(tmp_path, _svg(content))
    assert res["passed"] is True, res["problems"]


_CONNECTOR = '<line x1="20" y1="100" x2="480" y2="100" stroke="gray" stroke-width="6"/>'
_ON_TOP = '<text x="250" y="107" text-anchor="middle">Build</text>'
_FILLED = '<rect x="180" y="60" width="140" height="80" {}/>'
_FADING = (
    '<linearGradient id="g"><stop offset="0" stop-color="navy"/>'
    '<stop offset="1" stop-color="navy" stop-opacity="{}"/></linearGradient>'
)
_BEHIND = '<div style="position:absolute;left:0;top:0">' + _svg(_CONNECTOR) + "</div>"
_HTML_BOX = (
    _BEHIND + '<div class="at" style="top:70px;left:180px;padding:15px;background:{}">'
    "<span data-qa-label>Build</span></div>"
)
_CHIP = '<div data-qa-label class="at" style="top:70px;left:180px;padding:15px;background:white">Build</div>'


@pytest.mark.parametrize(
    ("body", "crossed"),
    [
        (_svg(_CONNECTOR + _FILLED.format('fill="white"') + _ON_TOP), False),
        (_svg(_CONNECTOR + '<circle cx="250" cy="100" r="60" fill="white"/>' + _ON_TOP), False),
        (_svg(_FADING.format(1) + _CONNECTOR + _FILLED.format('fill="url(#g)"') + _ON_TOP), False),
        (_HTML_BOX.format("white"), False),
        (_BEHIND + _CHIP, False),
        (_BEHIND.replace('x2="480"', 'x2="180"') + _CHIP.replace(";background:white", ""), False),
        (_svg(_CONNECTOR + _ON_TOP), True),
        (_svg(_FILLED.format('fill="white"') + _CONNECTOR + _ON_TOP), True),
        (_svg(_CONNECTOR + _FILLED.format('fill="none" stroke="black"') + _ON_TOP), True),
        (_svg(_CONNECTOR + _FILLED.format('fill="white" fill-opacity="0.5"') + _ON_TOP), True),
        (_svg(_CONNECTOR + f'<g opacity="0.7">{_FILLED.format("")}{_ON_TOP}</g>'), True),
        (_svg(_FADING.format(0) + _CONNECTOR + _FILLED.format('fill="url(#g)"') + _ON_TOP), True),
        # The box ends in the middle of the word, so the line shows behind the rest of it.
        (_svg(_CONNECTOR + '<rect x="250" y="60" width="140" height="80" fill="white"/>' + _ON_TOP), True),
        (_HTML_BOX.format("rgb(255 255 255 / 50%)"), True),
        (_HTML_BOX.format("none"), True),
        (_CHIP + _BEHIND, True),
        (_svg(_CONNECTOR.replace("/>", ' stroke-dasharray="10 14"/>') + _FILLED.format('fill="white"')
              + _ON_TOP), False),
        (_svg(_CONNECTOR.replace("/>", ' stroke-dasharray="10 14"/>') + _ON_TOP), True),
        # A line whose edge reaches into the letters.
        (_svg(_CONNECTOR.replace('width="6"', 'width="9"') + _ON_TOP.replace('"107"', '"116"')), True),
    ],
    ids=[
        "box", "circle", "gradient", "html-box", "own-background", "ends-at-the-edge",
        "nothing-between", "line-above-box", "outline-only", "half-transparent", "faded-group",
        "fading-gradient", "half-covered", "html-half-transparent", "html-no-background",
        "line-above-own-background", "dashed-behind-box", "dashed", "touching-from-above",
    ],
)
def test_a_line_crosses_text_only_where_it_is_seen(tmp_path: Path, body: str, crossed: bool):
    """Flow charts draw their connectors first and the boxes with the text on top."""
    res = _check(tmp_path, body)
    assert bool(res["checks"]["line_label_collisions"]) is crossed, res["problems"]
    assert res["passed"] is not crossed


# Label and line rules: each case stands beside a control in the other direction.
_LL, _LO = "line_label_collisions", "label_overlaps"
_WORD = '<text x="80" y="100" font-size="60">{}</text>'
_RULE = '<line x1="60" y1="{y}" x2="460" y2="{y}" stroke="black" stroke-width="{w}"/>'


def _line(y: float, width: float = 4) -> str:
    return _RULE.format(y=y, w=width)


def _pair(first: str, second: str) -> str:
    return _svg(first + second)


_TEXT = _WORD.format("Measure")
_RECT = '<rect x="60" y="{}" width="400" height="{}"/>'
_OVER = '<rect x="0" y="0" width="500" height="300" fill="white" opacity="{}"/>'
_VERTICAL = '<line x1="160" y1="0" x2="160" y2="200" stroke="black" stroke-width="4"{}/>'
_CSS_GRADIENT = (
    '<svg width="500" height="300" style="position:absolute;left:0;top:0">' + _line(80) + "</svg>"
    '<div style="position:absolute;left:40px;top:40px;width:400px;height:90px;{}">'
    '<h2 style="margin:20px 40px;font-size:40px">Measure</h2></div>'
)
_AT = '<h2 style="position:absolute;left:{}px;top:{}px;font-size:40px;line-height:{}">{}</h2>'
_OUTLINE = '<{} fill="none" stroke="black"/>'
_UNTOUCHABLE = '<g pointer-events="none">{}</g>'
_CLIPPED_TO_TEXT = "background:linear-gradient(red,red);-webkit-background-clip:text"
_HIGH = '<line x1="0" y1="27" x2="200" y2="27" stroke="black"/>'
_GOLD = '<line x1="60" y1="{0}" x2="460" y2="{0}" stroke="gold" stroke-width="{1}"/>'
_WAVE = '<path d="M60 {} q10 -8 20 0' + " t20 0" * 19 + '" fill="none" stroke="black" stroke-width="3"/>'
_PALE = '<path d="M60 80H460" stroke="#eef1f6"/><path d="M200 0V200" stroke="#eef1f6"/>'
_WHITE = _TEXT.replace("<text", '<text fill="#fff"')
_NUMBER = '<text x="60" y="180" font-size="200" fill="{}">01</text>'
_USED = '<defs><rect id="bg" width="500" height="300" fill="#14213d"/></defs><use href="#bg"/>'
_HEADS = "".join(
    f'<h2 style="position:absolute;left:80px;top:{y}px;font-size:60px;margin:0">{word}</h2>'
    for y, word in ((40, "Latency"), (62, "Errors"))
)
_ON_PSEUDO = (
    '<style>.dark::before{{content:"";position:absolute;inset:0;background:{}}}</style><div class="dark">'
    '<h2 style="position:absolute;left:80px;top:40px;font-size:60px;margin:0;color:#fff">Measure</h2></div>'
)
_BROKEN = _AT.format(20, 20, 1, "state-of-the-art").replace("position", "width:200px;position")
_TIGHT = _AT.format(20, 20, 1, "M" * 10).replace("position", "letter-spacing:-10px;position")
_LEANING = '<text x="80" y="100" font-size="60" font-family="serif"><tspan font-style="italic">f</tspan>' \
    '<tspan {}>(x)</tspan></text>'
_CUT = '<svg width="500" height="60" style="overflow:{}">' + _VERTICAL.format("") + "</svg>" \
    + _AT.format(80, 80, 1, "Below the chart")


@pytest.mark.parametrize(
    ("check", "body", "hit"),
    [
        # Ink: the font boxes meet, the letters do not.
        (_LO, _AT.format(20, 20, 1, "nose") + _AT.format(20, 52, 1, "ears"), False),
        (_LO, _AT.format(20, 20, 1, "nose") + _AT.format(20, 32, 1, "ears"), True),
        (_LL, _svg(_TEXT + _line(44)), False),
        (_LL, _svg(_TEXT + _line(70)), True),
        # A label's own lines.
        (_LO, '<h1 style="font-size:96px;line-height:40px;width:300px">one more time</h1>', True),
        (_LO, '<h1 style="font-size:96px;line-height:0.8;width:500px">BIG TYPE HERE</h1>', False),
        # Turned labels are turned boxes.
        (_LO, _svg("".join(f'<text transform="rotate(-45 {x} 200)" x="{x}" y="200" text-anchor="end">'
                           "September</text>" for x in (200, 235))), False),
        (_LO, _svg("".join(f'<text transform="rotate(-45 {x} 200)" x="{x}" y="200" text-anchor="end">'
                           "September</text>" for x in (200, 215))), True),
        (_LL, _AT.format(100, 100, 1, "Tilted").replace('">', ';transform:rotate(45deg)">')
         + _svg('<line x1="90" y1="160" x2="130" y2="200" stroke="black" stroke-width="2"/>'), False),
        (_LL, _AT.format(100, 100, 1, "Tilted").replace('">', ';transform:rotate(45deg)">')
         + _svg('<line x1="90" y1="160" x2="210" y2="80" stroke="black" stroke-width="2"/>'), True),
        # Borders of shapes and thin filled rects are lines.
        (_LL, _svg(_OUTLINE.format('rect x="60" y="40" width="150" height="90"') + _TEXT), True),
        (_LL, _svg(_OUTLINE.format('rect x="60" y="40" width="400" height="90"') + _TEXT), False),
        (_LL, _svg(_OUTLINE.format('circle cx="140" cy="80" r="70"') + _TEXT), True),
        (_LL, _svg(_OUTLINE.format('polygon points="200,30 300,80 200,130 60,80"') + _TEXT), True),
        (_LL, _svg(_OUTLINE.format('ellipse cx="200" cy="80" rx="190" ry="70"') + _TEXT), False),
        (_LL, _svg(_TEXT + _RECT.format(78, 8)), True),
        (_LL, _svg(_RECT.format(70, 24) + _TEXT), False),
        # Underlines, markers.
        (_LL, _svg(_WORD.format("gypsy") + _line(108)), False),
        (_LL, _svg(_WORD.format("gypsy") + _line(94)), True),
        (_LL, _svg(_GOLD.format(85, 36) + _TEXT), False),
        (_LL, _svg(_TEXT + _GOLD.format(85, 36)), True),
        (_LL, _svg(_line(85, 36) + _TEXT), True),  # black on black
        (_LL, _svg(_GOLD.format(80, 80) + _TEXT), False),  # a ribbon
        (_LL, _svg(_GOLD.format(62, 32) + _TEXT), True),  # over the upper half only
        (_LL, _svg(_GOLD.format(80, 32).replace("<line", '<line transform="rotate(-20 260 80)"') + _TEXT), True),
        (_LL, _svg(_RECT.format(94, 14).replace("/>", ' fill="gold"/>') + _TEXT), False),
        (_LL, _svg(_RECT.format(74, 14).replace("/>", ' fill="gold"/>') + _TEXT), True),
        (_LL, _svg(_WAVE.format(112) + _WORD.format("gypsy")), False),
        (_LL, _svg(_WAVE.format(80) + _WORD.format("gypsy")), True),
        # Only what is seen.
        (_LL, _svg(_TEXT + _line(80).replace("/>", ' stroke-opacity=".15"/>')), False),
        (_LL, _svg(_TEXT + _line(80).replace("/>", ' stroke-opacity=".4"/>')), True),
        (_LL, _svg(_VERTICAL.format("") + _OVER.format(".85") + _TEXT), False),
        (_LL, _svg(_VERTICAL.format("") + _OVER.format(".5") + _TEXT), True),
        (_LL, _svg(_VERTICAL.format("") + _UNTOUCHABLE.format(_OVER.format("1")) + _TEXT), False),
        (_LL, _svg(_VERTICAL.format("") + _UNTOUCHABLE.format(_OVER.format(".5")) + _TEXT), True),
        (_LL, _CSS_GRADIENT.format("background:linear-gradient(white,white)"), False),
        (_LL, _CSS_GRADIENT.format("background:linear-gradient(red,red) left/10px 100% no-repeat"), True),
        (_LL, _CSS_GRADIENT.format(_CLIPPED_TO_TEXT), True),
        # Halos, shadows and faint decoration.
        (_LO, _pair(_TEXT, _WORD.format("Measure").replace('x="80"', 'x="86"')), False),
        (_LO, _pair(_TEXT, _WORD.format("Measure").replace('x="80"', 'x="100"')), True),
        (_LO, _pair(_TEXT, '<text x="90" y="110" font-size="60" opacity=".15">42</text>'), False),
        (_LO, _pair('<text x="90" y="110" font-size="60" fill="#eee">42</text>', _TEXT), False),
        (_LO, _pair('<text x="90" y="110" font-size="60" fill="#999">42</text>', _TEXT), True),
        (_LO, _pair(_TEXT, '<text x="90" y="110" font-size="60" fill="#eee">42</text>'), True),  # cuts letters
        # Colours against what lies below them.
        (_LL, _svg(_PALE + _TEXT), False),
        (_LL, _svg(_TEXT + _PALE), True),
        (_LL, _svg('<rect width="500" height="300" fill="#0d1117"/>' + _PALE + _WHITE), True),
        (_LL, _svg('<rect width="500" height="300" fill="#0d1117"/>'
                   + _PALE.replace("#eef1f6", "#1b2430") + _WHITE), False),
        (_LL, _ON_PSEUDO.format("#0d1117") + _svg(_line(80)), True),
        (_LL, '<div style="background:linear-gradient(#0d1117,#161b22);height:300px">'
         + _svg(_PALE.replace("#eef1f6", "#1b2430") + _WHITE) + "</div>", False),
        (_LL, _svg(f'<g style="mix-blend-mode:difference">{_WHITE}</g>{_line(80)}'), True),
        # Low and tilted highlighters, and lines that letters do not stand out from.
        (_LL, _svg(_GOLD.format(92, 22) + _TEXT), False),
        (_LL, _svg(_GOLD.format(88, 24) + _TEXT), False),
        (_LL, _svg('<path d="M60 100L330 80" stroke="gold" stroke-width="35"/>' + _TEXT), False),
        (_LL, _svg(_GOLD.format(82, 16).replace("gold", "#3b82f6") + _TEXT), True),
        (_LL, _svg(_GOLD.format(92, 34).replace("gold", "#1a237e") + _TEXT), True),
        # Backgrounds that are strokes or <use>, a dark scheme, or nothing the check knows.
        (_LO, _svg('<line x1="0" y1="90" x2="500" y2="90" stroke="#14213d" stroke-width="160"/>'
                   + _WHITE + _WHITE.replace('y="100"', 'y="125"')), True),
        (_LO, _svg(_USED + _WHITE + _WHITE.replace('y="100"', 'y="125"')), True),
        (_LL, _svg(_USED + _line(80).replace("black", "#fff") + _WHITE), True),
        (_LO, "<style>:root{color-scheme:dark}</style>" + _HEADS, True),
        (_LO, '<div style="position:absolute;inset:0;box-shadow:inset 0 0 0 600px #14213d"></div>'
         f'<div style="color:#fff">{_HEADS}</div>', True),
        (_LL, _svg(_USED.replace("#14213d", "#fff") + _line(94, 14) + _TEXT), True),
        (_LL, _svg(_USED.replace("#14213d", "#fff")
                   + _GOLD.format(90, 32).replace("/>", ' opacity="0.28"/>') + _TEXT), False),
        # A thin bar is not the background of a large pale number, wherever it lies.
        (_LO, _svg(_line(140, 24) + _NUMBER.format("#eee") + _TEXT), False),
        (_LO, _svg(_line(110, 24) + _NUMBER.format("#eee") + _TEXT), False),
        # A band as dark as the letters hides them, and is not the background of the label.
        (_LL, _svg(_line(82, 44) + _TEXT + _TEXT.replace('y="100"', 'y="250"')), True),
        # Outlines count as well as fills.
        (_LO, _svg(f'<g fill="#fff" stroke="#000">{_TEXT}{_TEXT.replace("100", "125")}</g>'), True),
        (_LO, _pair(_NUMBER.format('none" stroke="#d1d5db'), _TEXT), False),
        (_LO, _pair(_NUMBER.format("#cbd5e1"), _TEXT), False),
        # Words on one line of one label.
        (_LO, '<h1 style="font-size:60px">Deploy <span style="margin-left:-90px">safely</span></h1>', True),
        (_LO, '<h1 style="font-size:60px">Deploy <span style="margin-left:-4px">safely</span></h1>', False),
        # Capitals made by CSS have capital ink.
        (_LL, _AT.format(20, 20, 1, "ace").replace('">', ';text-transform:uppercase">')
         + _svg(_HIGH), True),
        (_LL, _AT.format(20, 20, 1, "ace") + _svg(_HIGH), False),
        # A word is as wide as it is drawn: broken over two lines, or with tight letter spacing.
        (_LL, _BROKEN + _svg(_VERTICAL.format("").replace("160", "260")), False),
        (_LL, _BROKEN + _svg(_VERTICAL.format("").replace("160", "60")), True),
        (_LL, _TIGHT + _svg(_VERTICAL.format("").replace("160", "320")), False),
        (_LL, _TIGHT + _svg(_VERTICAL.format("").replace("160", "200")), True),
        # A letter that leans over the next word, in one <text> and in one heading.
        (_LO, _svg(_LEANING.format("")), False),
        (_LO, _svg(_LEANING.format('dx="-40"')), True),
        (_LO, '<h1 style="font:90px serif"><i>f</i><sup>2</sup></h1>', False),
        # A group fades a line and the box over it alike.
        (_LL, _svg(f'<g opacity=".5">{_VERTICAL.format("")}{_OVER.format(1)}{_TEXT}</g>'), False),
        (_LL, _svg(f'<g opacity=".5">{_OVER.format(1)}{_VERTICAL.format("")}{_TEXT}</g>'), True),
        # A line that is cut off before it reaches the label.
        (_LL, _CUT.format("hidden"), False),
        (_LL, _CUT.format("visible"), True),
    ],
)
def test_label_and_line_rules(tmp_path: Path, check: str, body: str, hit: bool):
    res = _check(tmp_path, body, "svg { position: absolute; left: 0; top: 0; }")
    assert bool(res["checks"][check]) is hit, res["problems"]


@pytest.mark.parametrize(
    ("css", "crossed"),
    [
        ("body { background: #fff; }", True),  # the page takes this colour, below the line
        ("html { background: #fff; } body { background: #fff; }", False),  # the body hides it
    ],
)
def test_a_line_behind_the_body_is_seen_when_the_page_takes_its_colour(
    tmp_path: Path, css: str, crossed: bool
):
    css += " svg { position: absolute; left: 0; top: 0; z-index: -1; }"
    res = _check(tmp_path, _svg(_line(62)) + _AT.format(80, 40, 1, "Measure"), css)
    assert bool(res["checks"]["line_label_collisions"]) is crossed, res["problems"]


def test_elements_marked_as_decoration_are_left_out_and_named(tmp_path: Path):
    body = _svg(_TEXT + _line(80) + _WORD.format("Again"))
    assert _check(tmp_path, body)["passed"] is False
    marked = body.replace("<line", "<line data-qa-decoration").replace(
        '<text x="80" y="100" font-size="60">Again</text>',
        '<g data-qa-decoration><text x="80" y="100" font-size="60">Again</text></g>')
    res = _check(tmp_path, marked)
    assert res["passed"] is True, res["problems"]
    [note] = res["notes"]
    assert "data-qa-decoration" in note and "line" in note and 'g "Again"' in note


def test_a_masked_line_is_noted_and_not_compared(tmp_path: Path):
    res = _check(tmp_path, _svg(f'<g style="clip-path:inset(0)">{_line(80)}</g>' + _TEXT))
    assert res["passed"] is True, res["problems"]
    assert "lines under clip-path" in res["notes"][0]


def test_messages_say_where(tmp_path: Path):
    res = _check(tmp_path, _svg(_TEXT + _line(80) + _WORD.format("Again")))
    overlap, crossed = res["problems"][0], res["problems"][1]
    assert re.match(r'label_overlap: text "Measure" at \d+,\d+ overlaps text "Again" at \d+,\d+ ', overlap)
    assert re.match(r'line_label_collision: text "Measure" at \d+,\d+ intersects line at \d+,\d+$', crossed)


def test_the_card_is_left_as_drawn_after_looking_under_pointer_events(tmp_path: Path):
    require_chromium()
    path = tmp_path / "card.svg"
    path.write_text(
        '<svg xmlns="http://www.w3.org/2000/svg" width="500" height="300">'
        f'<g style="pointer-events:none">{_VERTICAL.format("")}{_TEXT}</g></svg>', encoding="utf-8")
    from playwright.sync_api import sync_playwright

    with sync_playwright() as pw:
        browser = pw.chromium.launch()
        try:
            page = browser.new_page(java_script_enabled=False)
            page.goto(path.as_uri())
            before = page.content()
            checks = page.evaluate(
                visual_qa._DOM_QA_JS, {"width": 500, "height": 300, "tolerance": 1.0})
            assert checks["line_label_collisions"]
            assert page.content() == before
        finally:
            browser.close()
