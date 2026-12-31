"""Figures of a document against the material that it was written from. All texts are made up."""

import json

import pytest

from howlwriter.cli.main import main
from howlwriter.facts.material import (
    NOT_IN_MATERIAL, OTHER_ORDER, SAID_OF_SOMETHING_ELSE, check_material, read_material,
)

MATERIAL = """# Trial of the parser (2026-03-14)

The new parser read 412 of 480 files. The old parser read 371 files.

| Step | Old parser | New parser |
| --- | ---: | ---: |
| Median time for a file | 48 ms | 19 ms |
| Memory | 310 MB | 295 MB |

The trial ran on version 2.4.1 at commit `4ba3e71`. Reviewers rejected 7 patches in the spring.
Gate 4 was missed. Issue #118 covers 30% of the failures, and 1,250 users were asked.
"""


def found(document: str, material: str = MATERIAL) -> list[tuple[str, str]]:
    return [(f.figure, f.problem) for f in check_material(document, {"notes.md": material}).findings]


@pytest.mark.parametrize("document", [
    "The new parser read 412 of 480 files.",
    "The new parser read 412/480 files.",
    "On March 14, 2026 the trial began.",
    "On 14 March the trial began.",
    "| Median time for a file | 48 ms | 19 ms |",
    "The trial used version 2.4.1, commit `4ba3e71`.",
    "Gate 4 stays open.",
    "Issue 118 covers 30 percent of the failures.",
    "They asked 1250 users.",
    "This note draws three lessons.",
    "## 9. What the parser does",
    "```\nretry = 77\n```",
])
def test_a_figure_that_the_material_supports_is_not_reported(document):
    assert found(document) == []


@pytest.mark.parametrize("document, figure, problem", [
    ("The new parser read 421 of 480 files.", "421", NOT_IN_MATERIAL),
    ("The trial used version 2.4.7.", "2.4.7", NOT_IN_MATERIAL),
    ("On March 15 the trial began.", "March 15", NOT_IN_MATERIAL),
    ("Issue #119 covers the failures.", "119", NOT_IN_MATERIAL),
    ("Three of 480 files were lost.", "Three", NOT_IN_MATERIAL),
    ("The new parser read 7 of 480 files.", "7", SAID_OF_SOMETHING_ELSE),
    ("Our bakery sells 310 loaves.", "310", SAID_OF_SOMETHING_ELSE),
    ("| Median time for a file | 19 ms | 48 ms |", "19", OTHER_ORDER),
])
def test_a_wrong_figure_is_reported_with_the_reason(document, figure, problem):
    assert (figure, problem) in found(document)


def test_a_finding_names_the_line_and_what_the_material_says():
    result = check_material("# Report\n\nIntro without a figure.\n\nThe new parser read 421 of 480 files.",
                            {"notes.md": MATERIAL})
    (finding,) = result.findings
    assert finding.line == 5 and finding.sentence == "The new parser read 421 of 480 files."
    assert finding.nearest == "The new parser read 412 of 480 files." and finding.nearest_source == "notes.md"
    assert result.figures == 2 and result.sentences_without_figures == 1


def test_a_figure_that_a_row_repeats_is_reported_once():
    assert found("| Bakeries | 55 | 55 | 55 |") == [("55", NOT_IN_MATERIAL)]


LIMITS = """## Upload limits

| Plan | Largest file | Files per day |
| --- | --- | --- |
| Free | 20 MB | 35 |
| Team | 90 MB | 800 |

The nightly export needs a token. It handles 60 requests per minute.
The archive has 45 shelves.
"""


@pytest.mark.parametrize("document", [
    "The largest file for Free is 20 MB.",  # half of the subject is the name of the column
    "The nightly export handles 60 calls.",  # half of the subject is in the sentence before
])
def test_a_figure_belongs_also_to_its_columns_and_its_neighbours(document):
    assert found(document, LIMITS) == []


PAGE = """Limits of the server

max_open_jobs (integer) #

Sets how many jobs may be open at the same time.

The default is one thousand. It can only be set at the start.

number of shelves

4,711

The import is +3% ~ +12% faster. Rooms have 77 chairs.
"""


@pytest.mark.parametrize("document", [
    # The label stands above, and the value in words.
    "| Setting | Default |\n| --- | --- |\n| `max_open_jobs` | 1000 |",
    "| Limit | Value |\n| --- | --- |\n| Number of shelves | 4,711 |",  # a table that lost its lines
    "The import is 3\u201312% faster.",
])
def test_a_figure_is_found_in_the_text_of_a_page(document):
    assert found(document, PAGE) == []


def test_a_figure_of_another_part_of_the_page_is_still_reported():
    assert found("| Limit | Value |\n| --- | --- |\n| Number of shelves | 77 |", PAGE) == [
        ("77", SAID_OF_SOMETHING_ELSE)]


CHANGES = """26.1 (2026-04-26)
=================

- Let ``--before`` take a duration in days.
- Add scripts with :pep:`723` to the installer.

26.0 (2026-01-30)
=================

- Drop the wheel cache of the resolver.

2026/12/23 : 3.0.35

- Fix the crash of the stream parser.

Old releases have one and a half years of support.

The release limits the threads of a search. The cap is 64 now.
"""


@pytest.mark.parametrize("document", [
    "Version 26.1 lets `--before` take a duration.",  # the version stands in the heading of the section
    "The installer adds scripts of PEP 723.",
    "On December 23, 2026 the stream parser was fixed.",
    "On Dec 23, 2026 the stream parser was fixed.",
    "The 3.0 series fixes a crash of the stream parser.",
    "Old releases have 18 months of support.",
    "The release limits the threads of a search to 64.",  # the next sentence says it
])
def test_a_figure_is_found_in_a_change_log(document):
    assert found(document, CHANGES) == []


@pytest.mark.parametrize("document, wrong", [
    ("Version 26.4 lets `--before` take a duration.", "26.4"),
    ("On December 24, 2026 the stream parser was fixed.", "December 24, 2026"),
    ("Old releases have 41 months of support.", "41 months"),
    ("The 3.1 series fixes a crash of the stream parser.", "3.1"),
])
def test_a_wrong_figure_about_a_change_log_is_reported(document, wrong):
    assert found(document, CHANGES) == [(wrong, NOT_IN_MATERIAL)]


SERVICE = """# Widget.js 22 manual

The mail gateway needs tool 4.1.2 on its host.

The upload limit is 50MB for each file.

A signed-in user may send 5,000 requests per hour.

Upgrade openssl-3.5.9 for the proxy.

The index of the archive is rebuilt at night by the worker.
"""


@pytest.mark.parametrize("document", [
    "Widget.js 22 has many parts.",
    "The upload limit is 50 MB.",
    "| Signed-in user | 5,000/hour |",
    "The proxy needs OpenSSL 3.5.9.",
    "The mail gateway needs 4.1.2.",
])
def test_names_sizes_and_rates_are_read(document):
    assert found(document, SERVICE) == []


@pytest.mark.parametrize("document, wrong", [
    ("| Signed-in user | 7,310/hour |", ("7,310", NOT_IN_MATERIAL)),  # a rate used to be no figure at all
    ("The worker rebuilds the index of the archive with 4.1.2.", ("4.1.2", SAID_OF_SOMETHING_ELSE)),
])
def test_a_wrong_rate_and_the_version_of_another_part_are_reported(document, wrong):
    assert found(document, SERVICE) == [wrong]


def test_a_figure_that_shares_only_common_words_is_said_of_something_else():
    material = "\n\n".join([
        *(f"The room of team {name} has a table." for name in ("Ash", "Birch", "Cedar", "Elm", "Fir")),
        "The room of the library has a table and 40 chairs.", "The room of the cellar is empty.",
        "The greenhouse grows 12 white orchids beside a table."])
    said = "The greenhouse room grows 40 white orchids beside a table."
    assert found(said, material) == [("40", SAID_OF_SOMETHING_ELSE)]
    assert found("The library room has 40 chairs.", material) == []


def test_the_neighbours_do_not_lend_a_figure_to_everything():
    assert found("The nightly export needs 800 tokens.", LIMITS) == [("800", SAID_OF_SOMETHING_ELSE)]


def test_the_name_of_a_file_or_branch_is_no_figure():
    assert found("The parser is on docs/issue-34-33 and in tool_v9.9.9_<os>.tar.gz.") == []


def test_the_command_prints_what_to_check_and_exits_3(tmp_path, capsys):
    notes, good, bad = tmp_path / "notes.md", tmp_path / "good.md", tmp_path / "bad.md"
    notes.write_text(MATERIAL, encoding="utf-8")
    good.write_text("The new parser read 412 of 480 files.", encoding="utf-8")
    bad.write_text("The new parser read 421 of 480 files.", encoding="utf-8")

    assert main(["fact-check", str(good), "--material", str(notes)]) == 0
    assert "2 figures compared, 0 to check" in capsys.readouterr().out
    assert main(["fact-check", str(bad), "--material", str(notes)]) == 3
    out = capsys.readouterr().out
    assert "bad.md:1: 421 is not in the material" in out and "412 of 480 files.  (notes.md)" in out
    assert main(["fact-check", str(bad), "--material", str(notes), "--json"]) == 3
    result = json.loads(capsys.readouterr().out)
    assert result["findings"][0]["figure"] == "421" and "Only figures are compared" in result["limitation"]


@pytest.mark.parametrize("options, message", [
    (["--json"], "--json needs --material"),
    (["--verify", "--material", "notes.md"], "cannot be used with --verify"),
    (["--material", "empty.md"], "contains no text"),
    (["--material", "missing.md"], "missing.md"),
])
def test_an_option_or_a_file_that_cannot_be_used_is_an_error(tmp_path, monkeypatch, capsys, options, message):
    monkeypatch.chdir(tmp_path)
    for name, text in {"draft.md": "One text.", "notes.md": MATERIAL, "empty.md": " \n"}.items():
        (tmp_path / name).write_text(text, encoding="utf-8")
    assert main(["fact-check", "draft.md", *options]) == 1
    captured = capsys.readouterr()
    assert message in captured.err and "figures compared" not in captured.out


def test_every_file_is_read(tmp_path):
    for name in ("a.md", "b.txt"):
        (tmp_path / name).write_text(name, encoding="utf-8")
    paths = [str(tmp_path / "a.md"), str(tmp_path / "b.txt")]
    assert read_material(paths) == {paths[0]: "a.md", paths[1]: "b.txt"}
