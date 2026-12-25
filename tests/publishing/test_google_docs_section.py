"""`howlwriter publish --update-doc ID --section NAME`: change one section of a Google document.

Someone else's tables, images, comments and formatting are in that document. So only the paragraphs
that differ are replaced, what the command cannot write is never deleted, and nothing is sent before
a person has seen the difference and agreed to exactly that.
"""

from __future__ import annotations

import random
import re
import sys
from types import SimpleNamespace

import pytest

from howlwriter.cli import main as cli
from howlwriter.cli import owner
from howlwriter.cli.main import main
from howlwriter.publishing import registry
from howlwriter.publishing.base import PublicationArtifact, PublishContext, PublishDestination
from howlwriter.publishing.google import blocks
from howlwriter.publishing.google.publisher import GoogleDocsPublisher
from tests.fakes.google_docs_structured import (
    BEHAVIOURS,
    ApiError,
    Behaviour,
    StructuredDocs,
    bold,
    h,
    inline,
    italic,
    li,
    link,
    num,
    p,
    section_break,
    table,
    text,
)

pytest.importorskip("markdown_it", reason="the extra gdocs is not installed")

DEPTHS = table(["Port", "Depth"], ["North", "12 m"])
DEPTHS_MARKDOWN = "| Port | Depth |\n| --- | --- |\n| North | 12 m |"
SHOWN_DEPTHS = "[Port | Depth | North | 12 m]"
IMAGE = "[inlineObjectElement]"
CODE = {"weightedFontFamily": {"fontFamily": "Courier New", "weight": 400}}


def report(*results, behaviour=Behaviour(), last=False):
    """A document with the section "Results" in the middle, or at the very end."""
    before = [h(1, "Harbour report"), p("An introduction with ", bold("bold"), " words."), li("A point")]
    after = [
        h(2, "Outlook"), p("Closing words."), num("Open question"), DEPTHS, p(inline()), p("The end."),
    ]
    return StructuredDocs(*before, h(2, "Results"), *results, *([] if last else after), behaviour=behaviour)


def shown(docs, heading="Results"):
    """The paragraphs of a section, without empty ones."""
    lines = docs.show()
    named = re.compile(rf"#+ (\*\*)?{re.escape(heading)}(\*\*)?")
    [start] = [i for i, line in enumerate(lines) if named.fullmatch(line)]
    level = lines[start].index(" ")
    end = next(
        (i for i in range(start + 1, len(lines)) if re.match(rf"#{{1,{level}}} .", lines[i])), len(lines)
    )
    return [line for line in lines[start + 1:end] if line.strip("-1.[] ")]


@pytest.fixture(params=BEHAVIOURS, ids=lambda b: "-".join(str(v) for v in vars(b).values()))
def behaviour(request):
    """Every result that Google's reference leaves open."""
    return request.param


@pytest.fixture(scope="module")
def parser():
    """Building the parser takes most of the time of a command; once is enough here."""
    return cli.build_parser()


@pytest.fixture
def run(parser, tmp_path, capsys, monkeypatch):
    """Run the command as an agent or a script does, without a terminal."""
    monkeypatch.setattr(cli, "build_parser", lambda: parser)
    monkeypatch.setattr(owner, "has_terminal", lambda: False)
    monkeypatch.setattr("builtins.input", lambda *_: pytest.fail("nobody can be asked"))

    def command(docs, markdown, *flags, section="Results", expect=(0,)):
        monkeypatch.setitem(
            registry._GLOBAL_REGISTRY._publishers, "google_docs", GoogleDocsPublisher(adapter=docs)
        )
        path = tmp_path / "draft.md"
        path.write_text(markdown, encoding="utf-8")
        code = main([
            "publish", str(path), "--to", "google_docs", "--update-doc", "doc-1", "--section", section,
            "--allow-unverified", *flags,
        ])
        out = capsys.readouterr()
        assert code in (expect if isinstance(expect, tuple) else (expect,)), out.out + out.err
        return out.out + out.err

    return command


def _code(output):
    return re.search(r"--confirm (\w{6,})", output)[1]


@pytest.fixture
def send(run):
    """What the owner does: look at the difference, then agree to exactly that. Then check that
    everything outside the section is as it was, and that the same file has nothing left to change.

    A heading that has to be split may get a new id, and then links to it lead nowhere. The command
    has to say that.
    """

    def command(docs, markdown, section="Results", heading=None):
        around, folder, ids = docs.around(heading or section), docs.folder, docs.heading_ids()
        inside = {line.lstrip("# ") for line in shown(docs, heading or section) if line.startswith("#")}
        code = _code(run(docs, markdown, "--dry-run", section=section))
        assert docs.batches == []
        said = run(docs, markdown, "--confirm", code, section=section, expect=(0, 1))
        now = docs.heading_ids()
        moved = {name for name in ids if now.get(name, ids[name]) != ids[name]}
        named = set(re.findall(r'Links to the heading "(.+?)"', said))
        assert moved - inside <= named <= moved
        problems = re.findall(r"(?m)^  - (?!Links to|Google Docs keeps).+", said.partition("UNCONFIRMED")[2])
        assert ("UNCONFIRMED" in said) == bool(named) and not problems, said
        assert len(docs.batches) == 1
        assert docs.around(heading or section) == around
        assert docs.folder == folder
        run(docs, markdown, section=section)
        assert len(docs.batches) == 1
        return shown(docs, heading or section)

    return command


@pytest.fixture
def refused(run):
    """The command says why it cannot do this, and sends nothing."""

    def command(docs, markdown, *flags, section="Results"):
        before = docs.show()
        said = run(docs, markdown, *flags, section=section, expect=1)
        assert docs.batches == [] and docs.show() == before
        assert "--confirm" not in said
        return said

    return command


# --- one section ---


def test_only_the_text_that_differs_is_replaced(send, behaviour):
    docs = report(p("It opens at six."), p("It is deep."), behaviour=behaviour)
    start, end = docs.find("It is deep.\n")
    kept = docs.units[start:end]

    assert send(docs, "## Results\n\nIt opens at seven.\n\nIt is deep.\n") == [
        "It opens at seven.", "It is deep.",
    ]
    start, end = docs.find("It is deep.\n")
    assert all(new is old for new, old in zip(docs.units[start:end], kept))


def test_a_section_ends_at_the_next_heading_of_its_level_or_above(send, behaviour):
    old = [p("Old."), h(3, "Depth"), p("Old depth."), h(4, "Pier"), p("Old pier.")]
    docs = report(*old, behaviour=behaviour)

    assert send(docs, "## Results\n\nNew.\n\n### Depth\n\nNew depth.\n") == [
        "New.", "### Depth", "New depth.",
    ]


@pytest.mark.parametrize(
    "markdown",
    [
        "It opens at seven.\n",
        "# Harbour report\n\nOther.\n\n## Results\n\nIt opens at seven.\n\n## Outlook\n\nOther.\n",
        "#### results\n\nIt opens at seven.",
        "---\ntitle: Harbour report\n---\n\nIt opens at seven.\n",
        "## Results ##\r\n\r\nIt opens\r\nat seven.\r\n",
    ],
)
def test_the_file_holds_the_section_alone_or_among_others(send, markdown):
    assert send(report(p("It opens at six.")), markdown) == ["It opens at seven."]


def test_the_name_ignores_case_and_spacing(send):
    assert send(report(p("Old.")), "New.", section="  RESULTS ", heading="Results") == ["New."]


def test_headings_below_the_section_keep_their_distance(send):
    docs = StructuredDocs(h(1, "Results"), p("Old."), h(1, "Outlook"))

    assert send(docs, "### Results\n\nNew.\n\n#### Depth\n\nDeep.") == ["New.", "## Depth", "Deep."]


def test_a_heading_without_text_does_not_end_the_section(send, behaviour):
    docs = report(p("Old."), h(2, ""), p("More."), behaviour=behaviour)

    assert send(docs, "New.\n\nMore.") == ["New.", "## ", "More."]


@pytest.mark.parametrize("kind", ["richLink", "person", "dateElement"])
def test_a_heading_that_holds_only_a_chip_ends_the_section(send, kind):
    docs = report(p("Old."), p(inline(kind), named="HEADING_2"), p("Of another section."))

    assert send(docs, "New.") == ["New."]
    assert "Of another section." in docs.show()


def test_a_heading_is_split_only_where_nothing_else_is_next_to_the_new_text(send, behaviour):
    docs = report(p("Old."), h(3, "Depth"), p("Deep."), h(3, "Pier"), p("Old pier."), behaviour=behaviour)
    ids = docs.heading_ids()

    send(docs, "New.\n\nOld.\n\nMore.\n\n### Depth\n\nNew.\n\nDeep.\n\nMore.\n\n### Pier\n\n"
               "New.\n\nOld pier.\n\nMore.")

    assert docs.heading_ids() == ids


def test_links_that_may_lead_nowhere_are_named(run):
    docs = report(behaviour=Behaviour(split_heading="first"))
    code = _code(run(docs, "New.", "--dry-run"))

    said = run(docs, "New.", "--confirm", code, expect=1)

    assert 'Links to the heading "Outlook"' in said and shown(docs) == ["New."]


@pytest.mark.parametrize(
    ("old", "markdown", "headings"),
    [
        ([], "New.", 1),
        ([p("Old.")], "New.", 0),
        ([h(3, "Depth")], "### Width", 1),
        ([h(3, "Depth")], "New.\n\n### Depth", 1),
        ([], "### Depth\n\nNew.", 1),
        ([], "New.\n\n### Depth", 1),
        ([p("Old.")], "Old.\n\n### Depth\n\nNew.", 0),
    ],
)
def test_what_may_happen_to_links_is_said_before_anything_is_sent(run, old, markdown, headings):
    said = run(report(*old), markdown, "--dry-run")

    assert said.count("links to it") == headings


@pytest.mark.parametrize("last", [False, True])
@pytest.mark.parametrize(
    ("old", "new"),
    [
        (["One.", "Two.", "Three."], ["One."]),
        (["One.", "Two.", "Three."], ["Three."]),
        (["One.", "Two.", "Three."], ["New."]),
        (["One."], ["One.", "Two.", "Three."]),
        (["One."], ["Zero.", "One."]),
        (["One.", "Two."], ["Two.", "One."]),
        ([], ["One.", "Two."]),
    ],
)
def test_paragraphs_come_and_go(send, behaviour, old, new, last):
    docs = report(*map(p, old), behaviour=behaviour, last=last)

    assert send(docs, "\n\n".join(new)) == new
    assert [docs.paragraph(line).paragraph["namedStyleType"] for line in new] == ["NORMAL_TEXT"] * len(new)


def test_empty_paragraphs_between_paragraphs_stay(send, behaviour):
    docs = report(p("One."), p(""), p("Two."), p(""), li("a"), li("b"), p(""), p("End."), behaviour=behaviour)

    send(docs, "One.\n\nNew.\n\nTwo!\n\n- a\n- b\n- c\n\nEnd.")

    lines = docs.show()
    assert lines[lines.index("## Results") + 1:lines.index("## Outlook")] == [
        "One.", "", "New.", "", "Two!", "", "- a", "- b", "- c", "", "End.",
    ]


# --- formatting ---


def test_markdown_becomes_formatting(send, behaviour):
    docs = report(p("Old ", bold("text"), "."), li("Old item"), behaviour=behaviour)
    markdown = """## Results

It opens at **seven**, *closes* at `ten`, see [the plan](https://example.org/plan).

### Depth

- North
  - Pier **one**
- South

1. Sound
2. Write down
   1. The time

Done.
"""

    assert send(docs, markdown) == [
        "It opens at **seven**, *closes* at `ten`, see [the plan](https://example.org/plan).",
        "### Depth", "- North", "  - Pier **one**", "- South", "1. Sound", "1. Write down",
        "  1. The time", "Done.",
    ]
    for item in ("Sound", "The time"):
        assert docs.paragraph(item).bullet["listId"] == docs.paragraph("Write down").bullet["listId"]


@pytest.mark.parametrize(
    ("markdown", "expected"),
    [
        ("2 * 3 * 4 = 24", ["2 * 3 * 4 = 24"]),
        ("snake_case_name and a_b", ["snake_case_name and a_b"]),
        (r"\*not italic\* and \[no link\]", ["*not italic* and [no link]"]),
        ("_one_ and __two__", ["*one* and **two**"]),
        ("***both***", ["***both***"]),
        ("**bold with *italic* inside**", ["**bold with *****italic***** inside**"]),
        ("AT&amp;T, x < y & z", ["AT&T, x < y & z"]),
        ("**snake_case_name** and *2 \\* 3*", ["**snake_case_name** and *2 * 3*"]),
        ("<https://example.org/a_b_c>", ["[https://example.org/a_b_c](https://example.org/a_b_c)"]),
        ("[a](https://example.org/?a&section=2&copy=3)", ["[a](https://example.org/?a&section=2&copy=3)"]),
        ("[a](https://example.org/?q=%C3%85rhus)", ["[a](https://example.org/?q=%C3%85rhus)"]),
        ("[the plan][1]\n\n[1]: https://example.org/plan", ["[the plan](https://example.org/plan)"]),
        ("[a (b)](https://example.org/x_(y))", ["[a (b)](https://example.org/x_(y))"]),
        ("`a * b` and `**`", ["`a * b` and `**`"]),
        ("It ended in\n1984. Then it opened.", ["It ended in 1984. Then it opened."]),
        ("First line  \nsecond line\\\nthird line", ["First line\vsecond line\vthird line"]),
        ("```\nx = 1\n\ny = *x\n```", ["`x = 1\v\vy = *x`"]),
        ("* a\n* b\n\n  \n+ c", ["- a", "- b", "- c"]),
        ("1) a\n2) b", ["1. a", "1. b"]),
        ("- a\n  goes on\n- b", ["- a goes on", "- b"]),
        ("- a\n\n- b", ["- a", "- b"]),
        ("- \\[x\\] is a mark", ["- [x] is a mark"]),
        ("We will ~~not **ever**~~ ship.", ["We will ~~not ~~~~**ever**~~ ship."]),
        ("The pattern \\[^0-9] fits.", ["The pattern [^0-9] fits."]),
        ("a **bold:**&#x62;", ["a **bold:**b"]),
        ("Port\tDepth  in&nbsp;m", ["Port\tDepth in\u00a0m"]),
        ("---\ntitle: A\n---\n\n    x = 1", ["`x = 1`"]),
        ("```\n\tx = 1  \n```", ["`\tx = 1`"]),
        ("Ships 🚢 and ports: **Århus** 🏝️.", ["Ships 🚢 and ports: **Århus** 🏝️."]),
    ],
)
def test_details_of_markdown(send, markdown, expected):
    docs = report(p("Old text with 🚢."), p("More."))

    assert send(docs, markdown) == expected


LOOK = {
    "weightedFontFamily": {"fontFamily": "Georgia", "weight": 400},
    "fontSize": {"magnitude": 12, "unit": "PT"},
    "foregroundColor": {"color": {"rgbColor": {"red": 0.2}}},
}
LAYOUT = {"alignment": "JUSTIFIED", "lineSpacing": 150}


def test_new_text_looks_like_the_text_around_it(send, behaviour):
    """Many documents set their font by hand and not in the styles."""
    heading = p(text("Results", bold=True, fontSize={"magnitude": 20, "unit": "PT"}), named="HEADING_2")
    docs = StructuredDocs(
        heading, p(text("It opens at six.", **LOOK), **LAYOUT), p(text("It is deep.", **LOOK), **LAYOUT),
        h(2, "Outlook"), behaviour=behaviour,
    )

    send(docs, "It opens at **seven**.\n\nIt is deep.\n\nA new paragraph.")

    assert docs.styles("It opens at ") == [LOOK]
    assert docs.styles("seven") == [{**LOOK, "bold": True}]
    assert docs.styles("A new paragraph.") == [LOOK]
    for value in ("seven", "A new paragraph."):
        assert {k: docs.paragraph(value).paragraph.get(k) for k in LAYOUT} == LAYOUT


def test_a_page_break_and_tab_stops_stay_at_their_paragraph(send, behaviour):
    """The API can only read tab stops. It refuses a style that has them."""
    own = {"pageBreakBefore": True, "tabStops": [{"alignment": "START"}]}
    docs = report(p("It opens at six.", **own), behaviour=behaviour)

    send(docs, "It opens at seven.\n\nIt is deep.")

    assert own.items() <= docs.paragraph("seven").paragraph.items()
    assert "pageBreakBefore" not in docs.paragraph("deep").paragraph


@pytest.mark.parametrize(
    ("style", "name"),
    [
        ({"baselineOffset": "SUPERSCRIPT"}, "superscript"),
        ({"baselineOffset": "SUBSCRIPT"}, "subscript"),
        ({"underline": True}, "underline"),
        ({"smallCaps": True}, "small capitals"),
        ({"backgroundColor": LOOK["foregroundColor"]}, "highlighting"),
        ({"foregroundColor": LOOK["foregroundColor"]}, "colours"),
        ({"bold": True, "strikethrough": True}, ""),
        (CODE, ""),
        ({"link": {"url": "https://example.org"}, "underline": True}, ""),
    ],
)
def test_formatting_that_would_be_lost_is_named(run, style, name):
    docs = report(p("It is 10 m", text("2", **style), " deep."), p("Old."))

    lost = re.findall("Formatting .* is lost: (.*)", run(docs, "It is wide.\n\nOld.", "--dry-run"))

    assert name in lost[0] if name else not lost


def test_formatting_that_stays_is_not_named(run):
    docs = report(p("It is 10 m", text("2", baselineOffset="SUPERSCRIPT"), " deep."), p("Old."))

    assert "is lost" not in run(docs, "It is 10 m2 deep.\n\nNew.", "--dry-run")


def test_formatting_that_nobody_can_see_is_not_named(run):
    docs = report(p("It is", text(" ", baselineOffset="SUPERSCRIPT"), "deep."))

    assert "is lost" not in run(docs, "It is wide.", "--dry-run")


def test_an_indent_made_of_tabs_or_spaces_stays(send, behaviour):
    """Markdown cannot say it, so the text around the new text does."""
    docs = report(p("\tOne."), p("\t", bold("Two.")), li("a"), behaviour=behaviour)

    assert send(docs, "One!\n\n**Two**!\n\nThree.\n\n- b") == ["\tOne!", "\t**Two**!", "\tThree.", "- b"]


def test_the_space_after_a_chip_is_no_indent(send, behaviour):
    docs = report(p(inline("person"), " decides."), behaviour=behaviour)

    assert send(docs, "decides.\n\nMore.") == ["[person] decides.", "More."]


def test_text_beside_code_is_no_code(send):
    docs = report(p(text("harbour --open", **CODE), " opens it."))

    send(docs, "The command opens it.")

    assert docs.styles("The command opens it.") == [{}]


def test_no_formatting_leaks_into_new_text(send, behaviour):
    colour = LOOK["foregroundColor"]
    old = text("the old plan", link={"url": "https://example.org/old"}, foregroundColor=colour)
    docs = report(
        p("See ", old), li(bold("Bold item")), p(italic("All of this is italic.")), behaviour=behaviour)

    send(docs, "No link.\n\n- Plain item\n\nPlain.\n\nAnother one.")

    for value in ("No link.", "Plain item", "Plain.", "Another one."):
        assert docs.styles(value) == [{}]
    for value in ("No link.", "Plain.", "Another one."):
        paragraph = docs.paragraph(value)
        assert paragraph.bullet is None and paragraph.paragraph == {"namedStyleType": "NORMAL_TEXT"}


@pytest.mark.parametrize(
    "items",
    [
        ["One", "Changed", "Three"],
        ["One", "Two", "New", "Three"],
        ["One", "Two", "Three", "Four"],
        ["Zero", "One", "Two", "Three"],
        ["Two", "Three"],
        ["One", "Two", "\tNested", "Three"],
    ],
)
def test_a_numbered_list_stays_one_list(send, behaviour, items):
    docs = report(p("Steps:"), num("One"), num("Two"), num("Three"), p("Done."), behaviour=behaviour)
    markdown = "\n".join(f"{'   ' * item.count(chr(9))}1. {item.strip()}" for item in items)

    found = send(docs, f"Steps:\n\n{markdown}\n\nDone.")

    assert found == ["Steps:", *(f"{'  ' * i.count(chr(9))}1. {i.strip()}" for i in items), "Done."]
    assert len({docs.paragraph(item.strip() + "\n").bullet["listId"] for item in items}) == 1


def test_a_list_that_is_made_again_keeps_its_levels(send, behaviour):
    """An item on a level that the list did not have yet cannot simply join it."""
    indent = {"magnitude": 10, "unit": "PT"}
    docs = report(
        li("a"), li("b", level=1), p("", indentStart=indent), li("c"), p("End."), behaviour=behaviour)

    assert send(docs, "- a\n  - b\n    - new\n- c\n\nEnd.") == [
        "- a", "  - b", "    - new", "- c", "End.",
    ]
    assert len({docs.paragraph(item).bullet["listId"] for item in ("a\n", "b\n", "new\n", "c\n")}) == 1
    empty = [u for before, u in zip(docs.units, docs.units[1:]) if before.newline and u.newline]
    assert [(u.bullet, u.paragraph.get("indentStart")) for u in empty] == [(None, indent)]


def test_a_numbered_list_that_goes_on_elsewhere_is_said(run):
    def said(name):
        return run(report(num("One", name=name)), "1. One\n   1. New", "--dry-run")

    assert "elsewhere" in said("") and "elsewhere" not in said("-2")


def test_an_item_that_begins_with_a_tab_would_change_its_level(refused):
    docs = report(li("\ta"), li("b"))

    assert "tab" in refused(docs, "- a\n  - new\n- b", "--dry-run")


def test_lists_of_two_kinds_stay_two_lists(send, behaviour):
    docs = report(li("a"), num("b"), behaviour=behaviour)

    assert send(docs, "- a\n- new\n\n1. b\n2. more") == ["- a", "- new", "1. b", "1. more"]


# --- what the command cannot write ---


def test_tables_and_images_stay_in_their_place(send, behaviour):
    docs = report(
        p("It opens at six."), DEPTHS, p(inline()), p("It is deep."), section_break(), p("Old."),
        behaviour=behaviour,
    )

    assert send(docs, "It opens at seven.\n\nIt is deep.\n\nNew.") == [
        "It opens at seven.", SHOWN_DEPTHS, IMAGE, "It is deep.", "[sectionBreak]", "New.",
    ]


@pytest.mark.parametrize("new", ["It opens at seven.", "One.\n\nTwo.\n\nThree.\n\nFour."])
def test_a_table_stays_whatever_becomes_of_the_text_around_it(send, behaviour, new):
    docs = report(p("Before."), DEPTHS, p("Between."), DEPTHS, behaviour=behaviour)

    found = send(docs, new)

    assert found.count(SHOWN_DEPTHS) == 2
    assert [line for line in found if line != SHOWN_DEPTHS] == new.split("\n\n")


def test_text_that_is_removed_before_a_table_leaves_no_gap(send, behaviour):
    """The API cannot remove the paragraph right before a table."""
    docs = report(p("One."), p("Two."), p("Three."), DEPTHS, p("End."), behaviour=behaviour)

    send(docs, "New.\n\nEnd.")

    lines = docs.show()
    assert lines[lines.index("## Results") + 1:lines.index("## Outlook")] == ["New.", SHOWN_DEPTHS, "End."]


def test_a_table_right_below_the_heading_stays(send, behaviour):
    docs = report(DEPTHS, p("Below."), behaviour=behaviour)

    assert send(docs, f"{DEPTHS_MARKDOWN}\n\nNew.") == [SHOWN_DEPTHS, "New."]


def test_the_difference_names_what_stays(run):
    said = run(report(p("Old."), DEPTHS, p(inline())), "New.", "--dry-run")

    assert "table" in said and "image" in said


@pytest.mark.parametrize(
    ("old", "markdown", "expected"),
    [
        (  # one more at the start
            [p("It opens at six."), p(inline()), p("The water is deep."), DEPTHS, p("Ships wait.")],
            "Three parts follow.\n\nIt opens at seven.\n\nThe water is not deep.\n\nShips never wait.",
            ["Three parts follow.", "It opens at seven.", IMAGE, "The water is not deep.", SHOWN_DEPTHS,
             "Ships never wait."]),
        (  # one less at the start
            [p("Three parts follow."), p("It opens at six."), p(inline()), p("The water is deep.")],
            "It opens at seven.\n\nThe water is not deep.",
            ["It opens at seven.", IMAGE, "The water is not deep."]),
        (  # one more in a list, and nothing that the last paragraphs share
            [li("Port 22"), li("Port 80"), p(inline()), p("Old.")], "- Port 22\n- Port 80\n- Other\n\nNew.",
            ["- Port 22", "- Port 80", "- Other", IMAGE, "New."]),
        (  # its words count more than what it was before
            [li("Old"), p(inline()), p("WATER!")], "- Water", [IMAGE, "- Water"]),
        (  # nothing alike: the first replaces the first
            [p("Alpha"), p(inline()), p("Beta")], "Gamma\n\nDelta\n\nEta", ["Gamma", IMAGE, "Delta", "Eta"]),
    ],
)
def test_revised_text_stays_on_its_side_of_what_the_file_leaves_out(send, behaviour, old, markdown, expected):
    assert send(report(*old, behaviour=behaviour), markdown) == expected


def test_a_very_long_section_is_replaced_in_order(send):
    old = [p(f"Old {n}") for n in range(1001)]
    new = [f"New {n}" for n in range(1002)]

    assert send(report(*old[:9], p(inline()), *old[9:]), "\n\n".join(new)) == [*new[:9], IMAGE, *new[9:]]


def test_a_table_and_an_image_may_be_in_the_file_too(send):
    docs = report(p("Old."), DEPTHS, p(inline()), p("Deep."))

    assert send(docs, f"New.\n\n{DEPTHS_MARKDOWN}\n\n![Map](map.png)\n\nDeep.") == [
        "New.", SHOWN_DEPTHS, IMAGE, "Deep.",
    ]


@pytest.mark.parametrize("old", [[], [p(inline("horizontalRule"))]])
def test_a_line_at_the_end_of_the_text_only_separates_it(run, send, old):
    """Many files have one between their sections."""
    docs = report(p("Old."), *old)
    markdown = "# Report\n\n---\n\n## Results\n\nNew.\n\n---\n\n---\n\n## Outlook\n\n---"

    said = run(docs, markdown, "--dry-run")

    assert "at the end of the text only separates" in said and "outside" not in said
    assert send(docs, markdown) == ["New.", *["[horizontalRule]" for _ in old]]


def test_a_line_that_the_section_has_may_be_in_the_file(send, refused):
    old = [p("Old."), p(inline("horizontalRule")), p("Deep.")]

    assert send(report(*old), "New.\n\n---\n\nDeep.") == ["New.", "[horizontalRule]", "Deep."]
    assert send(report(*old), "New.\n\nDeep.\n\nMore.\n\n---") == [
        "New.", "Deep.", "More.", "[horizontalRule]"]
    assert "horizontal line" in refused(report(*old), "Old.\n\n---\n\nDeep.\n\n---\n\nMore.", "--dry-run")


@pytest.mark.parametrize(
    ("markdown", "named"),
    [
        (f"New.\n\n{DEPTHS_MARKDOWN.replace('12', '14')}", "table"),
        (f"New.\n\n{DEPTHS_MARKDOWN}\n\n{DEPTHS_MARKDOWN}", "table"),
        ("New.\n\n![Map](map.png)", "image"),
        ("New words ![Map](map.png) here.", "image"),
        ("New.[^1]\n\n[^1]: A note.", "footnote"),
        ("New.\n\n<div>a block</div>", "HTML"),
        ("New.\n\n<!-- pagebreak -->\n\nMore.", "page break"),
        ("New.\n\n---\n\nMore.", "line"),
        ("---\n\nNew.\n\n---\n\nMore.", "line"),
        ("New.[^1]\n\n[^1]: Note", "footnote"),
        ("New [words](#results).", "#results"),
        ("New [words](plan.md).", "plan.md"),
        ("New.[^1]", "\\[^1]"),
        ("# Results\n\n---\n\n---", "no text"),
        ("New<br>words.", "<br>"),
        ("- - New.", "list item"),
        ("- New.\n\n  More.", "list item"),
        ("- New.\n-", "list item"),
        ("\n".join("  " * level + "- New." for level in range(10)), "level"),
        ("New.\n\n###\n\nMore.", "heading"),
        ("New.\n\n> A quotation.", "quot"),
        ("New.\n\n3. A list from three", "3"),
        ("New.\n\n[Decision]: postponed\n\nMore.", "[Decision]: postponed"),
        ("[a]\n\n[a]: https://example.org\n[a]: https://example.com", "https://example.com"),
        ("- New.\n\n  [Decision]: postponed", "[Decision]: postponed"),
        ("New.\n\n[^2]: Source", "footnote"),
        ('New [words](https://example.org "must be cited").', "must be cited"),
        ("New [](https://example.org) words.", "no text"),
        ("[words](javascript:alert)", "javascript:alert"),
        ("New \uf8ff words.", "U+F8FF"),
        ("&nbsp;", "white space"),
        ("&emsp;New.", "white space"),
        ("New.\n\n` `", "words"),
        ("# Results\n\nNew\\\nwords\n---\n\nMore.", "line break"),
        ("# Results\n\n###### Too deep", "deeper than heading 6"),
        ("```\nPress \ue000\n```", "U+E000"),
        ("- [ ]", "check box"),
        (f"New.\n\n{DEPTHS_MARKDOWN.replace('North', '<b>North</b>')}", "HTML"),
        (f"Old.\n\n{DEPTHS_MARKDOWN} 1 m |", "more cells"),
        ("Old.\n\nPort | Depth\n--- | ---\nNorth | 12 m | 1 m", "more cells"),
        ("---\nWarning: it is not final.\n\nSales fell.\n\n---\n\nNew.", "line"),
    ],
)
def test_a_file_with_something_that_cannot_be_written_is_refused(refused, markdown, named):
    assert named in refused(report(p("Old."), DEPTHS), markdown, "--dry-run")


@pytest.mark.parametrize(
    ("results", "markdown", "note"),
    [
        ([], "# Harbour report\n\nWords.\n\n## Results\n\nOld.", "outside"),
        ([], "## Results\n\nOld.\n\n## Outlook\n\n> Words.", "outside"),
        ([p(inline())], "Old.\n\n![Another map](other.png)", "picture"),
        ([DEPTHS], f"Old.\n\n{DEPTHS_MARKDOWN.replace('North', '**North**')}", "only the words"),
        ([DEPTHS], f"Old.\n\n{DEPTHS_MARKDOWN.replace('12 m', '12&nbsp;m')}", "only the words"),
        ([num("One")], "Old.\n\n5. One", "number"),
        ([], "---\ntitle: Harbour report\nWarning: not final\n---\n\nOld.", "title, Warning"),
    ],
)
def test_what_is_not_compared_is_said(run, results, markdown, note):
    said = run(report(p("Old."), *results), markdown)

    assert "Nothing to change" in said and note in said.split("Old.")[1].split("Nothing to change")[0]


def test_headings_alone_outside_the_section_need_no_note(run):
    assert "outside" not in run(report(p("Old.")), "# Harbour report\n\n## Results\n\nOld.\n\n## Outlook")


def test_the_command_says_which_package_is_missing(refused, monkeypatch):
    monkeypatch.setitem(sys.modules, "markdown_it", None)
    blocks._parser.cache_clear()

    assert "howlwriter[gdocs]" in refused(report(p("Old.")), "New.", "--dry-run")


def _numbered_heading(value):
    return p(value, named="HEADING_3", bullet={"listId": "kix.numbers", "nestingLevel": 0})


@pytest.mark.parametrize(
    ("old", "same"),
    [
        ([p("Port\tDepth in\u00a0m.  Soundings ")], "Port Depth in m. Soundings"),
        ([p("\tIndented by hand")], "Indented by hand"),
        ([p("A\u030arhus")], "\u00c5rhus"),
        ([p("Press \uf8ff to go on")], "Press to go on"),
        ([p("Press \uf8ff to go on")], "Press \uf8ff to go on"),
        ([p("\ue907")], ""),
        ([p("Run ", text("a\u00a0\tb", **CODE))], "Run `a  b`"),
        ([p(text("\va", **CODE))], "`a`"),
        ([p(link("Port", "https://example.org/\u00f8|b"))], "[Port](https://example.org/\u00f8|b)"),
        ([li("a"), DEPTHS, li("b", level=1)], "- a\n  - b"),
        ([li("a"), p("Text."), li("b", level=1)], "- a\n\nText.\n\n- b"),
        ([table(["Port"], ["North | South"])], "| Port |\n| --- |\n| North \\| South |"),
        ([p("Call ", link("us", "tel:+4512345678"))], "Call [us](tel:+4512345678)"),
        ([p("See ", text("below", link={"headingId": "h.outlook"}), ".")], "See below."),
        ([h(3, "Costs\vin 2025")], "### Costs in 2025"),
        ([_numbered_heading("Depth")], "### Depth"),
        ([li("top"), li("deep", level=2), li("deeper", level=5)], "- top\n  - deep\n    - deeper"),
        ([li("first", level=1), p(""), li("second", level=1)], "- first\n- second"),
    ],
)
def test_what_markdown_cannot_say_stays_if_the_words_do(send, old, same):
    docs = report(p("Old."), *old)
    before = docs.show()

    send(docs, f"New.\n\n{same}")

    assert docs.show() == ["New." if line == "Old." else line for line in before]


@pytest.mark.parametrize(
    ("old", "markdown", "named"),
    [
        ([p("Press \uf8ff to go on")], "Press \uf8ff to stop", "special character"),
        ([p("See ", text("below", link={"headingId": "h.outlook"}), ".")], "See above.", "link to a place"),
        ([h(3, "Costs\vin 2025")], "### Costs in 2026", "line break"),
        ([p("Ask\v\u202e ", inline("person"))], "Ask nobody", '"Ask <U+202E>" holds a person chip'),
        ([_numbered_heading("Depth")], "### Width", "a number"),
        ([p("Call ", link("us", "tel:+4512345678"))], "Ring [us](tel:+4512345678)", "tel:+4512345678"),
        ([li("top"), li("deep", level=2)], "- top", "level"),
        ([li("top"), li("deep", level=2)], "- top\n  - deep\n  - new", "level"),
        ([li("top"), li("deep", level=2)], "- top\n  - deep\n    - new", "level"),
        ([li("first", level=1)], "- first\n- new", "level"),
        ([li(inline("person")), li("child", level=1)], "- child, edited", "level"),
        ([li(""), li("child", level=1)], "- child\n- new", "level"),
        ([li("box", level=1, kind="checkboxes")], "- new\n- [ ] box", "level"),
        ([li("deep", level=1)], "- new\n- deep", "level"),
        ([li("deep", level=1), p("then")], "- deep\n- then", "level"),
        ([p("Press here")], "Press \uf8ff here", "U+F8FF"),
        ([p("Press here")], "&#x9;Press here", "white space"),
    ],
)
def test_what_markdown_cannot_say_is_not_changed(refused, old, markdown, named):
    assert named in refused(report(p("Old."), *old), f"Old.\n\n{markdown}", "--dry-run")


def test_an_item_below_one_without_words_stays(send, behaviour):
    """Markdown has no item with only a chip, so the one below it is at the top there."""
    chip = li(inline("person"))
    docs = report(p("Old."), p("Gone."), chip, li("child", level=1), li("next"), behaviour=behaviour)

    assert send(docs, "1. New\n\n- child\n- next") == ["1. New", "- [person]", "  - child", "- next"]


def test_what_a_paragraph_to_keep_has_to_look_like_can_be_copied(refused):
    docs = report(p("Old."), p("It is\vdeep.", inline("person")))

    lines = refused(docs, "Old.", "--dry-run").splitlines()

    assert lines[lines.index("It is\\") + 1] == "deep."


def test_a_list_that_skips_a_level_takes_new_items_above_it(send, behaviour):
    docs = report(li("top"), li("deep", level=2), behaviour=behaviour)

    assert send(docs, "- top!\n  - deep\n- new") == ["- top!", "    - deep", "- new"]


def test_in_a_list_that_skips_a_level_the_rest_can_be_changed(send, behaviour):
    docs = report(li("top"), li("deep", level=2), li("less", level=1), li("next"), behaviour=behaviour)

    assert send(docs, "- top\n  - deep\n  - less!\n- next\n  - new") == [
        "- top", "    - deep", "  - less!", "- next", "  - new"]


@pytest.mark.parametrize("there", [
    "- top\n  - below",  # without the table the list goes on
    f"- top\n\n{DEPTHS_MARKDOWN}\n\n- below",  # Markdown has no item above "below" after the table
])
def test_a_table_ends_a_list_only_if_the_file_has_it_too(send, refused, there):
    old = [p("Old."), li("top"), DEPTHS, li("below", level=1)]

    assert send(report(*old), f"New.\n\n{there}") == ["New.", "- top", SHOWN_DEPTHS, "  - below"]
    assert "\n- below" in refused(report(*old), f"Old.\n\n- top\n\n{DEPTHS_MARKDOWN}", "--dry-run")


INSIDE = ["footnoteReference", "inlineObjectElement", "person", "richLink", "equation", "somethingNew"]


@pytest.mark.parametrize("kind", INSIDE)
def test_a_paragraph_that_holds_something_else_stays_if_its_text_does(send, kind):
    docs = report(p("Old."), p("It is deep.", inline(kind), " And wide."))

    assert send(docs, "New.\n\nIt is deep. And wide.") == ["New.", f"It is deep.[{kind}] And wide."]


@pytest.mark.parametrize("kind", INSIDE)
@pytest.mark.parametrize("markdown", ["Old.\n\nIt is very deep. And wide.", "Old."])
def test_nothing_that_cannot_be_written_again_is_deleted(refused, kind, markdown):
    docs = report(p("Old."), p("It is deep.", inline(kind), " And wide."))

    assert "It is deep." in refused(docs, markdown, "--dry-run")


def test_a_ticked_box_is_not_lost(send, refused):
    def docs():
        return report(p("Old."), li("Sound the depth", kind="checkboxes"))

    assert send(docs(), "New.\n\n- [x] Sound the depth") == ["New.", "[] Sound the depth"]
    ticked = report(p("Old."), li(text("Sound\tit", strikethrough=True), kind="checkboxes"))
    assert send(ticked, "New.\n\n- [ ] Sound&#x9;it") == ["New.", "[] ~~Sound\tit~~"]
    half = report(p("Old."), li("Sound ", text("it", strikethrough=True), kind="checkboxes"))
    assert "- [ ] Sound ~~it~~" in refused(half, "Old.\n\n- [ ] Sound it", "--dry-run")
    assert "Sound the depth" in refused(docs(), "Old.\n\n- [ ] Sound it twice", "--dry-run")


@pytest.mark.parametrize("ids", ["suggestedInsertionIds", "suggestedDeletionIds"])
def test_open_suggestions_in_the_section_are_decided_first(refused, ids):
    docs = report(p("It opens ", text("maybe ", suggested={ids: ["s.1"]}), "at six."))

    assert "suggest" in refused(docs, "It opens at seven.", "--dry-run").lower()


def test_open_suggestions_in_the_heading_of_the_section_are_decided_first(refused):
    heading = p("Results", text(" at sea", suggested={"suggestedInsertionIds": ["s.1"]}), named="HEADING_2")

    refused(StructuredDocs(heading, p("Old.")), "New.", "--dry-run", section="Results at sea")


def test_suggestions_elsewhere_do_not_matter(send):
    docs = StructuredDocs(
        p("An ", text("open ", suggested={"suggestedInsertionIds": ["s.1"]}), "question."),
        h(2, "Results"), p("Old."),
    )

    assert send(docs, "New.") == ["New."]


# --- which section ---


def test_an_unknown_section_names_the_ones_there_are(refused):
    said = refused(report(p("Old.")), "New.", "--dry-run", section="Result")

    assert "Results" in said and "Outlook" in said


@pytest.mark.parametrize("section", ["", " "])
def test_an_empty_name_is_no_section(refused, section):
    """A script may pass a variable that is empty."""
    docs = report(p("Old."), p(inline("person"), named="HEADING_2"), p("Below."))

    assert "There is no section" in refused(docs, "New.", "--dry-run", section=section)


def test_a_name_in_a_table_is_no_section(refused):
    docs = StructuredDocs(h(1, "Report"), table(["Results"]), p("End."))

    refused(docs, "New.", "--dry-run")


def test_two_sections_with_the_same_name_are_not_guessed_between(refused):
    docs = StructuredDocs(h(1, "A"), h(2, "Results"), p("One."), h(1, "B"), h(2, "Results"), p("Two."))

    assert "2" in refused(docs, "New.", "--dry-run")


@pytest.mark.parametrize(
    "markdown",
    [
        "## Outlook\n\nNew.",
        "## Results\n\nOne.\n\n## Results\n\nTwo.",
        "## Results\n\n## Outlook\n\nNew.",
        "",
        "\n \n",
    ],
)
def test_a_file_without_text_for_the_section_is_refused(refused, markdown):
    assert "Results" in refused(report(p("Old.")), markdown, "--dry-run")


# --- nothing is sent before a person agrees ---


def test_a_dry_run_shows_the_difference_and_sends_nothing(run):
    docs = report(p("It opens at six."), p("It is deep."), li("Gone"))

    said = run(docs, "It opens at **seven**.\n\nIt is deep.\n\n### More", "--dry-run")

    lines = [line.strip() for line in said.splitlines()]
    assert "- It opens at six." in lines and "+ It opens at **seven**." in lines
    assert any(re.fullmatch(r"- +- Gone", line) for line in lines) and "+ ### More" in lines
    assert "It is deep." in lines  # what stays is shown as context, without a sign
    assert "Harbour report" in said and "Closing words." not in said
    assert docs.batches == []


def test_a_line_that_stays_can_be_copied_into_the_file(run):
    """In code a tab has only a name, and the file cannot say it. A space means the same there."""
    docs = report(p("Old."), p("Run\u00a0", text("a\tb", **CODE)))

    lines = run(docs, "New.\n\nRun `a b`", "--dry-run").splitlines()

    assert "  Run&#xA0;`a b`" in lines


@pytest.mark.parametrize(
    ("old", "markdown", "lines"),
    [
        (li("One"), r"\- One", ["- - One", r"+ \- One"]),
        (p("- One"), "- One", [r"- \- One", "+ - One"]),
        (p("1. One"), "1. One", [r"- 1\. One", "+ 1. One"]),
        (p("### One"), "### One", [r"- \### One", "+ ### One"]),
        (p("*One*"), "*One*", [r"- \*One\*", "+ *One*"]),
        (li("[ ] One"), "One", [r"- - \[ \] One", "+ One"]),
        (p("One two"), "One\\\ntwo", ["- One two", "+ One\\", "+ two"]),
        (p("O\u202ene"), "One", ["- O&#x202E;ne", "+ One"]),
        (p("O\u200dne"), "One", ["- O&#x200D;ne", "+ One"]),
        (p("One"), "One\u3164", ["- One", "+ One&#x3164;"]),
        (p("One 1"), "One 1\ufe0f", ["- One 1", "+ One 1&#xFE0F;"]),
        (p("5 km"), "5&nbsp;km", ["- 5 km", "+ 5&#xA0;km"]),
        (p("5\u00a0km"), "6 km", ["- 5&#xA0;km", "+ 6 km"]),
        (p("10\u00a0km from A"), "10 km from&nbsp;A", ["- 10&#xA0;km from A", "+ 10 km from&#xA0;A"]),
        (p("We will ", text("not", strikethrough=True), " ship"), "We will not ship", [
            "- We will ~~not~~ ship", "+ We will not ship"]),
        (p("un", text("believ", strikethrough=True), "able"), "One", ["- un~~believ~~able", "+ One"]),
        (p("un", text("(believ)", strikethrough=True), "able"), "One", [
            "- u&#x6E;~~(believ)~~&#x61;ble", "+ One"]),
        (p("[image]"), "One", [r"- \[image\]", "+ One"]),
        (p(text("a b", **CODE)), "```\na\tb\n```", ["- `a b`", "+ `a<U+0009>b`"]),
        (p("\u10d0\u200c\u10d1"), "One", ["- \u10d0&#x200C;\u10d1", "+ One"]),
        (p("\u0661\u200c\u0662"), "One", ["- \u0661&#x200C;\u0662", "+ One"]),
        (p("Port\tDepth"), "Port Width", ["- Port&#x9;Depth", "+ Port Width"]),
        (p("&#x9;"), "`&#x9;`", [r"- \&#x9;", "+ `&#x9;`"]),
        (p(text("a\u00a0b", **CODE)), "`a<U+00A0>b`", ["- `a<U+00A0>b`", "+ `a<U+003C>U+00A0>b`"]),
        (p("\u2764\ufe0f \U0001f469\u200d\U0001f4bb"), "1\ufe0f\u20e3", [
            "- \u2764\ufe0f \U0001f469\u200d\U0001f4bb", "+ 1\ufe0f\u20e3"]),
        (p("\u0645\u06cc\u200c\u062e\u0648\u0627\u0647\u0645"), "One", [
            "- \u0645\u06cc\u200c\u062e\u0648\u0627\u0647\u0645", "+ One"]),
        (p(bold("Note:"), "ships"), "**Note:**ships", ["- **Note:**&#x73;hips", r"+ \*\*Note:\*\*ships"]),
        (p("rose", bold("(12%)")), "_rose:_so", ["- ros&#x65;**(12%)**", r"+ \_rose:\_so"]),
        (p("un", italic("believ"), "able"), "~~a:~~b", ["- un*believ*able", r"+ \~\~a:\~\~b"]),
        (p(text("a", bold=True), text("b", bold=True, italic=True), text("c", italic=True)), "One", [
            "- **&#x61;_b_**_c_", "+ One"]),
        (p("One"), "[a](https://example.org/b c)", ["- One", r"+ \[a\](https://example.org/b c)"]),
        (p("snake_case_name, 2 * 3 * 4, a* and b*"), "One", [
            "- snake_case_name, 2 * 3 * 4, a* and b*", "+ One"]),
        (p(text("a`b", **CODE)), "`ab`", ["- ``a`b``", "+ `ab`"]),
        (p(text("a\vb", **CODE)), "```\na\nc\n```", [
            "- ```", "- a", "- b", "- ```", "+ ```", "+ a", "+ c", "+ ```",
        ]),
        (p(text("a\vb", **CODE, bold=True)), "a b", ["- **`a`\\", "- `b`**", "+ a b"]),
        (li(text("  a", **CODE)), "- `a`", ["- - `  a`", "+ - `a`"]),
        (p("Costs\v  #"), "One", ["- Costs\\", r"-   \#", "+ One"]),
        (p("Costs\v ="), "One", ["- Costs\\", r"-  \=", "+ One"]),
        (p("See!", link("here", "https://example.org")), "One", [
            r"- See\![here](<https://example.org>)", "+ One"]),
        (p(bold("*"), "\u200db"), "One", [r"- **\***&#x200D;b", "+ One"]),
        (p(text("a\v  b", **CODE), "c"), "One", ["- `a`\\", "- `  b`c", "+ One"]),
    ],
)
def test_what_differs_looks_different(run, old, markdown, lines):
    said = run(report(p("Before."), old), f"Before.\n\n{markdown}", "--dry-run")

    assert [line for line in said.splitlines() if line[:2] in ("- ", "+ ")] == lines


def test_without_a_terminal_the_owner_has_to_be_asked(run):
    docs = report(p("It opens at six."))

    said = run(docs, "It opens at seven.", expect=owner.EXIT_OWNER_REQUIRED)

    assert "- It opens at six." in said and "owner" in said and _code(said)
    assert docs.batches == []


def test_the_code_stands_for_exactly_this_difference(run):
    docs = report(p("It opens at six."), p("It is deep."))
    code = _code(run(docs, "It opens at seven.\n\nIt is deep.", "--dry-run"))

    # The file changed.
    said = run(docs, "It opens at eight.\n\nIt is deep.", "--confirm", code, expect=1)
    assert "+ It opens at eight." in said and docs.batches == []
    # Only the formatting changed.
    run(docs, "It opens at *seven*.\n\nIt is deep.", "--confirm", code, expect=1)
    # Only what is said under the difference changed.
    said = run(docs, "---\nstate: draft\n---\nIt opens at seven.\n\nIt is deep.", "--confirm", code, expect=1)
    assert "not used: state." in said and docs.batches == []
    # Someone changed the section.
    start, _ = docs.find("deep")
    docs.batch_update("doc-1", [{"insertText": {"location": {"index": start}, "text": "very "}}])
    run(docs, "It opens at seven.\n\nIt is deep.", "--confirm", code, expect=1)
    assert len(docs.batches) == 1 and "It is very deep." in docs.show()


@pytest.mark.parametrize(
    "change",
    [
        pytest.param(lambda d: d.units[d.find("six")[0]].style.update(underline=True), id="an underline"),
        pytest.param(lambda d: d.paragraph("It is deep").paragraph.update(alignment="END"), id="a layout"),
        pytest.param(lambda d: d.units.insert(d.find("It is deep")[0], p("")[0]), id="an empty line"),
        pytest.param(
            lambda d: [u.style.update(fontSize=20) for u in d.units[slice(*d.find("Berth"))]],
            id="a look that is copied",
        ),
        pytest.param(lambda d: d.paragraph("Results").paragraph.update(alignment="END"), id="the heading"),
    ],
)
def test_the_code_covers_what_the_difference_does_not_show(run, change):
    docs = StructuredDocs(
        h(1, "Harbour report"), h(3, "Berth"), h(2, "Results"), p("It opens at six."), p("It is deep."))
    markdown = "It opens at seven.\n\nIt is deep.\n\n### More"
    code = _code(run(docs, markdown, "--dry-run"))
    assert _code(run(docs, markdown, "--dry-run")) == code

    change(docs)

    run(docs, markdown, "--confirm", code, expect=1)
    assert docs.batches == []


def test_a_change_elsewhere_leaves_the_code_valid(run):
    docs = report(p("It opens at six."))
    code = _code(run(docs, "It opens at seven.", "--dry-run"))
    docs.batch_update("doc-1", [{"insertText": {"location": {"index": 1}, "text": "The new "}}])

    run(docs, "It opens at seven.", "--confirm", code)

    assert docs.show()[0] == "# The new Harbour report" and shown(docs) == ["It opens at seven."]


@pytest.mark.parametrize(("answer", "sent"), [("y", 1), ("yes", 1), ("n", 0), ("", 0), (EOFError, 0)])
def test_at_a_terminal_the_command_asks(run, monkeypatch, capsys, answer, sent):
    docs = report(p("It opens at six."))
    seen = []

    def ask(*_):
        seen.append(capsys.readouterr().out)
        if answer is EOFError:
            raise EOFError
        return answer

    monkeypatch.setattr(owner, "has_terminal", lambda: True)
    monkeypatch.setattr("builtins.input", ask)

    run(docs, "It opens at seven.", expect=0 if sent else 1)

    assert "+ It opens at seven." in seen[0] and len(seen) == 1
    assert len(docs.batches) == sent


def test_a_change_while_the_person_reads_is_not_overwritten(run, monkeypatch):
    docs = report(p("It opens at six."))

    def ask(*_):
        start, _ = docs.find("six")
        docs.batch_update("doc-1", [{"insertText": {"location": {"index": start}, "text": "half past "}}])
        return "y"

    monkeypatch.setattr(owner, "has_terminal", lambda: True)
    monkeypatch.setattr("builtins.input", ask)

    run(docs, "It opens at seven.", expect=1)

    assert shown(docs) == ["It opens at half past six."]


def test_a_change_between_reading_and_writing_is_not_overwritten(run):
    docs = report(p("It opens at six."))
    code = _code(run(docs, "It opens at seven.", "--dry-run"))
    docs.before_write = lambda d: setattr(d, "revision", d.revision + 1)

    said = run(docs, "It opens at seven.", "--confirm", code, expect=1)

    assert docs.batches == [] and "CONFLICT" in said


def test_nothing_to_change_is_said_and_nothing_is_sent(run):
    docs = report(p("It opens at ", bold("six"), "."), num("One"), DEPTHS)

    said = run(docs, "It opens\nat **six**.\n\n1. One")

    assert docs.batches == [] and "--confirm" not in said


@pytest.mark.parametrize(
    "flags",
    [
        ["--dry-run", "--update-doc", "doc-1"],
        ["--confirm", "abcdef12", "--update-doc", "doc-1"],
        ["--section", "Results"],
        ["--section", "Results", "--update-doc", "doc-1", "--update-mode", "append"],
        ["--section", "Results", "--update-doc", "doc-1", "--folder", "Elsewhere"],
        ["--section", "Results", "--update-doc", "doc-1", "--dry-run", "--confirm", "abcdef12"],
    ],
)
def test_options_that_do_not_fit_together_send_nothing(monkeypatch, tmp_path, capsys, flags):
    docs = report(p("Old."))
    monkeypatch.setitem(
        registry._GLOBAL_REGISTRY._publishers, "google_docs", GoogleDocsPublisher(adapter=docs)
    )
    (tmp_path / "draft.md").write_text("New.", encoding="utf-8")

    command = ["publish", str(tmp_path / "draft.md"), "--to", "google_docs", "--allow-unverified", *flags]
    try:
        code = main(command)
    except SystemExit as stop:  # argparse
        code = stop.code

    assert code in (1, 2) and docs.batches == [] and capsys.readouterr().err


def test_a_section_of_a_local_file_is_refused(tmp_path, capsys):
    path = tmp_path / "draft.md"
    path.write_text("New.", encoding="utf-8")

    code = main(["publish", str(path), "--to", "local", "--out", str(tmp_path / "out.txt"), "--section", "X"])

    assert code == 1 and "--section" in capsys.readouterr().err and not (tmp_path / "out.txt").exists()


def test_a_word_file_is_refused(tmp_path, capsys, monkeypatch):
    docs = report(p("Old."))
    monkeypatch.setitem(
        registry._GLOBAL_REGISTRY._publishers, "google_docs", GoogleDocsPublisher(adapter=docs)
    )
    path = tmp_path / "draft.docx"
    path.write_bytes(b"PK\x03\x04\xff\xfe\x00")

    code = main(["publish", str(path), "--to", "google_docs", "--update-doc", "doc-1", "--section", "Results",
                 "--allow-unverified", "--dry-run"])

    assert code == 1 and "Markdown" in capsys.readouterr().err and docs.batches == []


def _publish(docs, *, section="Results", **context):
    artifact = PublicationArtifact(
        title="Draft", content="New.", format="md", source_run_id="r", authorized_sha256="",
        metadata={"status": "READY"},
    )
    place = PublishDestination(
        destination_type="google_docs", target="Draft", update_doc_id="doc-1", update_mode="replace",
        section=section,
    )
    return GoogleDocsPublisher(adapter=docs).publish(
        artifact, place, PublishContext(run_id="r", allow_unverified=True, **context)
    )


def test_the_publisher_itself_sends_nothing_that_was_not_confirmed():
    docs = report(p("Old."))

    asked = _publish(docs)
    tried = _publish(docs, dry_run=True)
    assert (asked.status, tried.status) == ("NOT_CONFIRMED", "DRY_RUN")
    assert not asked.is_success and docs.batches == []
    code = tried.revision_metadata["confirm"]
    assert _publish(docs, dry_run=True, confirmed=code).status == "DRY_RUN" and docs.batches == []

    done = _publish(docs, confirmed=code)
    assert (done.status, done.artifact_id, shown(docs)) == ("SUCCESS", "doc-1", ["New."])


def test_a_dry_run_of_a_whole_document_does_not_write_it():
    docs = report(p("Old."))

    result = _publish(docs, section=None, dry_run=True)

    assert not result.is_success and docs.batches == []


# --- after writing ---


def _rewrite(old, new):
    def change(docs):
        start, _ = docs.find(old)
        docs.units[start].char = new

    return change


@pytest.mark.parametrize(
    "fault",
    [
        pytest.param(_rewrite("seven", "S"), id="the new text differs"),
        pytest.param(lambda d: d.units[d.find("seven")[0]].style.update(bold=True), id="a format differs"),
        pytest.param(_rewrite("Closing", "K"), id="another section differs"),
        pytest.param(lambda d: d.paragraph("Closing").paragraph.update(alignment="END"), id="a layout"),
        pytest.param(lambda d: d.units.__delitem__(slice(*d.find("An introduction"))), id="text is gone"),
        pytest.param(lambda d: d.paragraph("deep").paragraph.update(alignment="END"), id="a layout nearby"),
        pytest.param(lambda d: d.units[d.find("deep")[0]].style.update(underline=True), id="an underline"),
        pytest.param(lambda d: d.units.insert(d.find("It is deep")[0], p("")[0]), id="an empty line"),
        pytest.param(lambda d: d.paragraph("Outlook").paragraph.update(headingId="h.x"), id="a heading's id"),
        pytest.param(lambda d: d.paragraph("Results").paragraph.update(alignment="END"), id="its heading"),
        pytest.param(
            lambda d: d.units.__setitem__(slice(*[d.find("Outlook")[0]] * 2), p("Extra.")), id="more text"),
        pytest.param(lambda d: d.units.__delitem__(slice(*d.find("It is deep.\n"))), id="less text"),
    ],
)
def test_success_is_claimed_only_after_reading_it_back(run, fault):
    docs = report(p("It opens at six."), p("It is deep."))
    markdown = "It opens at seven.\n\nIt is deep."
    code = _code(run(docs, markdown, "--dry-run"))
    docs.after_write = fault

    said = run(docs, markdown, "--confirm", code, expect=1)

    assert "UNCONFIRMED" in said and "doc-1" in said


def test_a_new_item_on_another_level_is_no_success(run):
    docs = report(li("Sound"), li("Read"))
    markdown = "- Sound\n- Write\n- Read"
    code = _code(run(docs, markdown, "--dry-run"))
    docs.after_write = lambda d: d.paragraph("Write").bullet.update(nestingLevel=1)

    assert "UNCONFIRMED" in run(docs, markdown, "--confirm", code, expect=1)


def _fail(error):
    def fail(docs):
        raise error

    return fail


class BusyError(Exception):
    resp = SimpleNamespace(status=503)


LOST = [TimeoutError("timed out"), BusyError("try again later")]


@pytest.mark.parametrize("lost", LOST, ids=["no answer", "an error of the server"])
def test_when_the_answer_is_lost_the_document_itself_is_looked_at(run, lost):
    docs = report(p("It opens at six."))
    code = _code(run(docs, "It opens at seven.", "--dry-run"))

    docs.before_write = _fail(lost)
    said = run(docs, "It opens at seven.", "--confirm", code, expect=1)
    assert "UNCONFIRMED" in said and "may or may not" in said and shown(docs) == ["It opens at six."]
    assert "document was written" not in said

    docs.before_write, docs.after_write = None, _fail(lost)
    run(docs, "It opens at seven.", "--confirm", code)
    assert shown(docs) == ["It opens at seven."]


def test_a_change_that_google_refuses_is_not_called_written(run):
    docs = report(p("It opens at six."))
    code = _code(run(docs, "It opens at seven.", "--dry-run"))
    docs.before_write = _fail(ApiError("HTTP 400: Invalid requests[0]"))

    said = run(docs, "It opens at seven.", "--confirm", code, expect=1)

    assert "FAILED" in said and "Invalid requests" in said and "may or may not" not in said


# --- many random documents ---

WORDS = ["harbour", "🚢 ship", "Århus", "tide", "pier 4", "a", "north wind", "sounding"]


def _sentence(rng):
    """The same words for the document, for the file and as the double shows them."""
    units, markdown = [], []
    for _ in range(rng.randint(1, 3)):
        word = rng.choice(WORDS)
        style, mark = rng.choice([({}, ""), ({}, ""), ({"bold": True}, "**"), ({"italic": True}, "*")])
        units += [*text(word, **style), *text(" ")]
        markdown.append(f"{mark}{word}{mark}")
    units[-1:] = text(f" no. {rng.randint(1, 5)}")
    return units, " ".join(markdown) + units_text(units[-6:])


def units_text(units):
    """A unit is half of an emoji, as Google counts; put the halves together again."""
    return "".join(unit.char for unit in units).encode("utf-16-le", "surrogatepass").decode("utf-16-le")


def _block(rng):
    """One paragraph as (units, markdown, the line that the double shows, its kind)."""
    units, words = _sentence(rng)
    kind = rng.choice(["text"] * 4 + ["bullet"] * 3 + ["number"] * 3 + ["heading"])
    if kind == "text":
        return p(units), words, words, kind
    if kind == "heading":
        title = " ".join(units_text([unit for unit in units if not unit.style]).split())
        return h(3, title), f"### {title}", f"### {title}", kind
    level = rng.choice([0, 0, 1])
    make, mark = (li, "-") if kind == "bullet" else (num, "1.")
    return make(units, level=level), f"{'    ' * level}{mark} {words}", f"{'  ' * level}{mark} {words}", kind


def _paragraph(rng):
    units, words = _sentence(rng)
    return p(units), words, words, "text"


def _well_formed(blocks):
    """An item cannot be nested in nothing."""
    found = []
    for block in blocks:
        deep, above = (len(b[2]) - len(b[2].lstrip()) for b in (block, found[-1] if found else block))
        if not deep or (found and found[-1][3] == block[3] and deep <= above + 2):
            found.append(block)
    return found


def _markdown(blocks):
    lines = []
    for previous, block in zip([None, *blocks], blocks):
        if previous and not previous[3] == block[3] != "text":
            lines.append("")
        lines.append(block[1])
    return "\n".join(lines)


@pytest.mark.parametrize("part", range(8))
def test_random_edits_do_what_the_file_says(send, run, part):
    for seed in range(part * 1000, part * 1000 + 60):
        rng = random.Random(seed)
        old = _well_formed(_block(rng) for _ in range(rng.randint(0, 7)))
        new = [_block(rng) for _ in range(rng.randint(0, 6))]
        if rng.random() < 0.7:  # usually most of the section stays
            new = [block for block in old if rng.random() < 0.7]
        new.insert(rng.randint(0, len(new)), _paragraph(rng))
        new = _well_formed(new)
        results = []
        for units, *_ in old:
            results += [units, *([p("")] if rng.random() < 0.2 else [])]
            results += [DEPTHS, p(inline())] if rng.random() < 0.1 else []
        docs = report(*results, behaviour=BEHAVIOURS[seed % len(BEHAVIOURS)], last=rng.random() < 0.3)
        objects = [line for line in shown(docs) if line in (SHOWN_DEPTHS, IMAGE)]
        if [line for line in shown(docs) if line not in objects] == [b[2] for b in new]:
            continue

        found = send(docs, _markdown(new))

        assert [line for line in found if line in objects] == objects, seed
        assert [line for line in found if line not in objects] == [b[2] for b in new], seed


# Words that mean something in Markdown.
ODD = [
    "a", "b c", "1.", "2)", "-", "+", "#", "###", ">", "*", "**", "_", "__", "`", "``", "[", "]", "(x)",
    "<b>", "&amp;", "&", "\\", "~~", "~~~", "|", "---", "===", "!", "[x]", "[^1]", "[a]: b", "a_b",
    "snake_case_", "https://example.org", "<https://example.org>",
]
ODD_LINK = {"link": {"url": "https://example.org/a_(b)?c&copy;"}}
STYLES = [{}, {}, {}, {"bold": True}, {"italic": True}, {"bold": True, "italic": True}, CODE, ODD_LINK]
GAPS = ["", "", " ", " ", "  ", "\v", "\t", "\u00a0"]


def _odd_block(rng):
    """A paragraph in the form of `_block`, without the Markdown for it."""
    kind = rng.choice(["text", "text", "bullet", "number", "heading"])
    level = rng.choice([0, 1, 2]) if kind in ("bullet", "number") else 0
    units = []
    for _ in range(rng.randint(1, 5)):
        style = {**rng.choice(STYLES), **rng.choice(STYLES)}
        gap = rng.choice([gap for gap in GAPS if gap != "\v" or kind != "heading"])
        around = rng.choice([{}, style]) if gap in " \v" else {}
        units += [*text(rng.choice(ODD), **style), *text(gap, **around)]
    make = {"text": p, "bullet": li, "number": num, "heading": lambda u: p(u, named="HEADING_3")}[kind]
    return make(units, **({"level": level} if level else {})), None, "  " * level + "x", kind


@pytest.mark.parametrize("part", range(4))
def test_a_line_that_is_shown_means_the_same_in_the_file(run, part):
    for seed in range(part * 1000, part * 1000 + 100):
        rng = random.Random(seed)
        old = _well_formed(_odd_block(rng) for _ in range(rng.randint(1, 5)))
        docs = report(p("Before."), *(units for units, *_ in old))
        said = run(docs, "Nothing like it.", "--dry-run")
        lines = said.split("Section: Results\n\n")[1].split("\n\n")[0].split("\n")
        markdown, fence = "", ""
        for line in (line[2:] for line in lines if line[0] != "+"):
            if fence or re.fullmatch("`{3,}", line):
                fence = "" if line == fence else fence or line
            goes_on = fence or (len(line) - len(line.rstrip("\\"))) % 2
            markdown += line + ("\n" if goes_on else "\n\n")

        assert "Nothing to change" in run(docs, markdown), (seed, markdown)
