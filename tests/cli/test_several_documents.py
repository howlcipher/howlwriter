"""`lint` and `evaluate` over several documents or a folder.

Both only read, so checking many documents at once takes no decision away from anyone. One
document behaves as it always did.
"""

from __future__ import annotations

import json
import os
import shutil
import zipfile

import pytest

from howlwriter.cli.main import main

PLAIN = "The harbour opens at six.\n"
FLAGGED = "We delve into the tapestry of ports.\n"


@pytest.fixture
def folder(tmp_path, monkeypatch):
    """Documents at two levels, and files that are none. Paths are relative, as typed."""
    monkeypatch.chdir(tmp_path)
    drafts = tmp_path / "drafts"
    (drafts / "older").mkdir(parents=True)
    (drafts / ".cache").mkdir()
    (drafts / "b.md").write_text(PLAIN, encoding="utf-8")
    (drafts / "a.md").write_text(FLAGGED, encoding="utf-8")
    (drafts / "older" / "c.txt").write_text(FLAGGED, encoding="utf-8")
    (drafts / "photo.png").write_bytes(b"\x89PNG")
    (drafts / ".notes.md").write_text(FLAGGED, encoding="utf-8")
    (drafts / ".cache" / "d.md").write_text(FLAGGED, encoding="utf-8")
    return drafts


@pytest.fixture
def run(capsys):
    def command(*args, expect=0):
        assert main([str(arg) for arg in args]) == expect
        return capsys.readouterr()

    return command


def _paths(output):
    return [entry["path"] for entry in json.loads(output)["files"]]


ALL = ["drafts/a.md", "drafts/b.md", "drafts/older/c.txt"]


# --- lint ---


def test_one_document_is_reported_as_before(folder, run):
    findings = json.loads(run("lint", "drafts/a.md", "--json").out)

    assert [finding["rule_code"] for finding in findings] == ["AI_STYLE_BANNED_WORD"] * 2
    assert run("lint", "drafts/b.md").out == "No findings.\n"
    assert run("lint", "drafts/a.md").out == (
        'AI_STYLE_BANNED_WORD (paragraph 0, sentence 0): Banned word "delve"\n'
        'AI_STYLE_BANNED_WORD (paragraph 0, sentence 0): Banned word "tapestry"\n'
    )


def test_a_folder_is_read_with_its_subfolders_in_a_fixed_order(folder, run):
    """Hidden files and folders stay out, and so does what is no text."""
    assert _paths(run("lint", "drafts", "--json").out) == ALL


def test_each_document_gets_the_findings_it_gets_alone(folder, run):
    single = {path: json.loads(run("lint", path, "--json").out) for path in ALL}

    files = json.loads(run("lint", *ALL, "--json").out)["files"]

    assert {entry["path"]: entry["findings"] for entry in files} == single


def test_the_text_names_each_document_before_its_findings(folder, run):
    single = {path: run("lint", path).out.strip() for path in ALL}

    out = run("lint", "drafts").out

    position = 0
    for path in ALL:
        position = out.index(path, position)
        position = out.index(single[path], position)
    assert out.strip().splitlines()[-1] == "3 documents, 4 findings in 2 of them."


def test_the_options_apply_to_every_document(folder, run):
    for name in ("a.md", "b.md"):
        with (folder / name).open("a", encoding="utf-8") as document:
            document.write("\nThis is my recommendation, not a cited result.\n")

    files = json.loads(run("lint", "drafts", "--json", "--workflow-leakage").out)["files"]

    leaks = [
        any(finding["rule_code"].startswith("LEAK_") for finding in entry["findings"])
        for entry in files
    ]
    assert leaks == [True, True, False]


def test_an_unknown_genre_is_an_error_once(folder, run):
    assert run("lint", "drafts", "--genre", "poem", expect=1).err.count("unknown genre") == 1


@pytest.mark.parametrize("command", ["lint", "evaluate"])
def test_a_folder_with_one_document_still_answers_for_a_folder(folder, run, command):
    """The shape of the output follows from the call, not from what the folder holds."""
    assert _paths(run(command, "drafts/older", "--json").out) == ["drafts/older/c.txt"]


@pytest.mark.parametrize("command", ["lint", "evaluate"])
def test_a_document_named_twice_is_read_once(folder, run, command):
    out = run(command, "drafts/b.md", "drafts", "./drafts/b.md", "--json").out

    assert _paths(out) == ["drafts/b.md", "drafts/a.md", "drafts/older/c.txt"]


@pytest.mark.parametrize("command", ["lint", "evaluate"])
def test_a_folder_without_documents_is_an_error(folder, run, command):
    shutil.rmtree(folder)
    (folder / "deep").mkdir(parents=True)
    (folder / "photo.png").write_bytes(b"\x89PNG")

    result = run(command, "drafts", expect=1)

    assert "drafts" in result.err and result.out == ""


@pytest.mark.parametrize("command", ["lint", "evaluate"])
def test_an_empty_folder_does_not_hide_the_others(folder, run, command):
    (folder.parent / "empty").mkdir()

    result = run(command, "empty", "drafts", "--json", expect=1)

    files = json.loads(result.out)["files"]
    assert [entry["path"] for entry in files] == ["empty", *ALL]
    assert [entry["path"] for entry in files if "error" in entry] == ["empty"]
    assert "empty" in result.err
    assert "drafts/a.md" in run(command, "empty", "drafts", expect=1).out
    assert _paths(run(command, "empty", "--json", expect=1).out) == ["empty"]


@pytest.mark.parametrize("command", ["lint", "evaluate"])
def test_a_folder_that_cannot_be_listed_says_why(folder, run, command):
    closed = folder / "older"
    closed.chmod(0)
    try:
        if os.access(closed, os.R_OK):
            pytest.skip("this user may read everything")
        result = run(command, "drafts", "--json", expect=1)
    finally:
        closed.chmod(0o755)

    files = json.loads(result.out)["files"]
    assert [entry["path"] for entry in files] == ["drafts/a.md", "drafts/b.md", "drafts/older"]
    assert "permission denied" in files[-1]["error"].lower()


@pytest.mark.parametrize("command", ["lint", "evaluate"])
def test_a_name_that_is_no_valid_text_hides_nothing(folder, run, command):
    try:
        (folder / os.fsdecode(b"b\xff.md")).write_text(PLAIN, encoding="utf-8")
    except OSError:
        pytest.skip("this file system takes only valid names")

    text = run(command, "drafts").out

    assert all(path in text for path in ALL)
    assert "drafts/b\\xff.md" in text
    assert len(_paths(run(command, "drafts", "--json").out)) == 4


@pytest.mark.parametrize(
    ("name", "member"), [("damaged.docx", "word/document.xml"), ("damaged.odt", "content.xml")]
)
def test_a_damaged_document_does_not_hide_the_others(folder, run, name, member):
    path = folder / name
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr(member, "<w>The harbour opens at six.</w>" * 20)
    data = path.read_bytes()
    start = data.index(member.encode()) + len(member)
    path.write_bytes(data[:start] + b"\xff" * 8 + data[start + 8:])

    files = json.loads(run("evaluate", "drafts", "--json", expect=1).out)["files"]

    assert [entry["path"] for entry in files if "error" in entry] == [f"drafts/{name}"]
    assert len(files) == 4
    assert name in run("evaluate", f"drafts/{name}", expect=1).err


@pytest.mark.parametrize("command", ["lint", "evaluate"])
def test_a_document_that_cannot_be_read_does_not_hide_the_others(folder, run, command):
    (folder / "b.md").write_bytes(b"\xff\xfe\x00broken\xff")

    result = run(command, "drafts", "missing.md", "--json", expect=1)

    files = {entry["path"]: entry for entry in json.loads(result.out)["files"]}
    assert list(files) == [*ALL, "missing.md"]
    assert [path for path, entry in files.items() if "error" in entry] == ["drafts/b.md", "missing.md"]
    assert "drafts/b.md" in result.err and "missing.md" in result.err
    assert "drafts/older/c.txt" not in result.err
    assert "missing.md" in run(command, "drafts", "missing.md", expect=1).err


@pytest.mark.parametrize("command", ["lint", "evaluate"])
def test_a_link_back_to_the_folder_is_not_followed(folder, run, command):
    (folder / "older" / "loop").symlink_to(folder, target_is_directory=True)

    assert _paths(run(command, "drafts", "--json").out) == ALL


@pytest.mark.parametrize("command", ["lint", "evaluate"])
def test_nothing_is_written(folder, run, command):
    before = {path: path.read_bytes() for path in folder.rglob("*") if path.is_file()}

    run(command, "drafts")

    assert {path: path.read_bytes() for path in folder.rglob("*") if path.is_file()} == before


# --- evaluate ---


def test_each_document_gets_the_report_it_gets_alone(folder, run):
    single = {path: json.loads(run("evaluate", path, "--json").out) for path in ALL}

    files = json.loads(run("evaluate", "drafts", "--json").out)["files"]

    assert {entry["path"]: entry["report"] for entry in files} == single


def test_the_text_of_several_evaluations_is_one_line_each(folder, run):
    """A score that is unavailable stays so, never a number."""
    out = run("evaluate", "drafts").out
    rows = [line for line in out.splitlines() if line.lstrip().startswith("drafts/")]

    assert [row.split()[0] for row in rows] == ALL
    assert all("n/a" in row for row in rows)
    assert "Naturalness" in out and "Voice Match" in out
    assert "not the probability" in out


def test_strict_asks_for_every_score(folder, run):
    run("evaluate", "drafts", "--strict", expect=4)
    run("evaluate", "drafts", "missing.md", "--strict", expect=1)


@pytest.mark.parametrize("paths", [["drafts"], ["drafts/a.md", "drafts/b.md"]])
def test_a_revision_is_compared_with_one_document_only(folder, run, paths):
    result = run("evaluate", *paths, "--compare", "drafts/b.md", expect=1)

    assert "--compare" in result.err and result.out == ""


def test_evaluate_reads_the_formats_in_a_folder_that_it_reads_alone(folder, run):
    page = "<html><body><p>The harbour opens at six.</p></body></html>"
    (folder / "page.html").write_text(page, encoding="utf-8")

    assert "drafts/page.html" in _paths(run("evaluate", "drafts", "--json").out)
    assert "drafts/page.html" not in _paths(run("lint", "drafts", "--json").out)
