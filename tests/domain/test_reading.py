"""Files that people write by hand are read as they are meant, and what cannot be followed is said.

It was dropped without a word: with `max_words` in the wrong place a paper above that limit was READY,
and a source with a `published_date` had no date, so that no citation fitted it.
"""

import json
from pathlib import Path
import re

import pytest
import yaml

from howlwriter.academic.spec import AssignmentSpec, load_assignment_spec
from howlwriter.assignment.package import _Package
from howlwriter.cli.main import main
from howlwriter.domain.outline import load_outline
from howlwriter.domain.reading import read_fields
from howlwriter.domain.source import Source, read_sources, source_from_dict

CLAIM = {"kind": "claim", "text": "The water rises twice a day"}
SOURCE = {"id": "S001", "title": "Tides", "authors": ["Quill, Ada"], "publication_date": "2020"}


@pytest.mark.parametrize("load, data, problem", [
    (load_assignment_spec, {"max_words": 500},
     "unknown field max_words (there is length_constraints.max_words), known are title,"),
    (load_assignment_spec, {"length_constraints": {"maximum_words": 500}},
     "unknown field length_constraints.maximum_words, known are max_words, max_pages,"),
    (load_assignment_spec, {"sections": [{"id": "s1", "title": "Ebb", "words": 90}]},
     "unknown field sections.words, known are id, title,"),
    (load_assignment_spec, {"course": "Seas 101"}, "unknown field course, known are title, topic,"),
    (load_outline, {"nodes": [{**CLAIM, "children": [{**CLAIM, "words": 20}]}]},
     "unknown field nodes.children.words, known are kind, text,"),
    (load_outline, {"nodes": [CLAIM], "length": 90}, "unknown field length, known are schema, title,"),
    (load_outline, {"nodes": [{"kind": "heading", "title": "Ebb"}]},
     "unknown field nodes.title (there is title), known are kind, text,"),
    (load_assignment_spec, {"sections": [{"id": "s1"}]}, "sections {'id': 's1'} has no title"),
    (load_assignment_spec, {"target_words": "many"}, "target_words: 'many' is not a whole number"),
    (load_assignment_spec, {"target_words": 99.5}, "target_words: 99.5 is not a whole number"),
    (load_assignment_spec, {"target_words": True}, "target_words: True is not a whole number"),
    (load_assignment_spec, {"title": True}, "title: True is not text"),
    (load_assignment_spec, {"word_tolerance_percent": float("nan")},
     "word_tolerance_percent: nan is not a number"),
    (load_assignment_spec, {"output": {"local": {"overwrite": "perhaps"}}},
     "output.local.overwrite: 'perhaps' is not true or false"),
    (load_assignment_spec, {"title": ["Ebb", "Flow"]}, "title: ['Ebb', 'Flow'] is not text"),
    (load_assignment_spec, {"metadata": "Seas 101"}, "metadata: 'Seas 101' is not a group of fields"),
    (load_assignment_spec, {"source_requirements": 3},
     "source_requirements: 3 is not a group of fields such as minimum_sources"),
    (load_outline, {"nodes": ["Two tides"]}, "nodes: 'Two tides' is not a group of fields such as kind"),
])
def test_an_instruction_that_cannot_be_followed_is_refused(load, data, problem):
    with pytest.raises(ValueError, match=re.escape(problem)):
        load({"topic": "Tides", **data})


@pytest.mark.parametrize("line, field, meant", [
    ("requirements:\n  - Compare two tides: a high one and a low one", "requirements",
     ["Compare two tides: a high one and a low one"]),
    ("requirements: Explain the tides", "requirements", ["Explain the tides"]),
    ("requirements:", "requirements", []),
    ("outline:\n  - 2020", "outline", ["2020"]),
    ("title: 1984", "title", "1984"),
    ("title: No", "title", "No"),
    ("target_words: '500'", "target_words", 500),
    ("metadata:\n  course: Seas 101", "metadata", {"course": "Seas 101"}),
])
def test_a_slip_that_can_only_mean_one_thing_is_read_as_it_is_meant(line, field, meant):
    assert getattr(load_assignment_spec(f"topic: Tides\n{line}\n"), field) == meant


@pytest.mark.parametrize("written, meant", [("yes", True), ("TRUE", True), ("off", False), ("'no'", False)])
def test_yes_and_no_are_read_as_they_are_meant(written, meant):
    spec = load_assignment_spec(f"topic: Tides\noutput: {{local: {{overwrite: {written}}}}}\n")

    assert spec.output.local.overwrite is meant


@pytest.mark.parametrize("text, problem", [
    ("requirements:\n  - Explain the ebb\ntarget_words: 90\nrequirements:\n  - Explain the flow\n",
     "requirements stands in line 1 and again in line 4"),
    ("source_requirements: {minimum_sources: 2, minimum_sources: 1}\n",
     "minimum_sources stands in line 1 and again in line 1"),
    ("sections:\n  - id: s1\n    title: Ebb\n    title: Flow\n",
     "title stands in line 3 and again in line 4"),
])
def test_a_field_that_stands_twice_is_said(text, problem):
    with pytest.raises(ValueError, match=problem):
        load_assignment_spec(text)


def test_a_part_that_yaml_uses_twice_stands_there_once():
    outline = load_outline(
        "nodes:\n  - &first {kind: claim, text: Two tides}\n  - *first\n  - <<: *first\n    text: Two ebbs\n")

    assert [node.text for node in outline.nodes] == ["Two tides", "Two tides", "Two ebbs"]


def test_a_repeated_field_in_such_a_part_is_said_once():
    with pytest.raises(ValueError) as error:
        load_outline("nodes:\n  - &first {kind: claim, text: Two tides, text: Two ebbs}\n  - *first\n")

    assert str(error.value) == "outline: text stands in line 2 and again in line 2"


def test_what_howlwriter_writes_can_be_read_again():
    spec = load_assignment_spec({"topic": "Tides", "sections": [{"id": "s1", "title": "Ebb"}]})
    outline = load_outline({"topic": "Tides", "nodes": [CLAIM], "research": [{"question": "Why twice?"}]})
    source = source_from_dict(SOURCE)

    assert load_assignment_spec(spec.to_dict()) == spec
    assert load_outline(outline.to_dict()) == outline
    assert read_fields(source.to_dict(), Source).unknown == []
    assert read_sources(json.loads(json.dumps([source.to_dict()], default=str))) == [source]


@pytest.mark.parametrize("name, kind", [
    ("academic-paper.md", AssignmentSpec), ("citations.md", Source), ("reliability.md", _Package),
])
def test_the_examples_in_the_documents_can_be_read(name, kind):
    text = (Path(__file__).parents[2] / "docs" / name).read_text(encoding="utf-8")
    blocks = [yaml.safe_load(block) for block in re.findall(r"```(?:yaml|json)\n(.*?)```", text, re.S)]
    entries = [entry for block in blocks for entry in (block if isinstance(block, list) else [block])]
    read = [read_fields(entry, kind) for entry in entries]

    assert read
    assert [problem for example in read for problem in example.unknown + example.unusable] == []


@pytest.mark.parametrize("text, problem", [
    ("topic: Tides\nmaximum_words: 500\n", "unknown field maximum_words, known are "),
    ("topic: Tides\nrequirements:\n  - one\n - two\n", "line 4, column 2"),
    (None, "no such file: "),
])
@pytest.mark.parametrize("command", [
    "paper FILE --out paper.md", "paper --outline FILE", "howl --outline FILE",
])
def test_a_wrong_file_costs_no_model_call(tmp_path, monkeypatch, model, capsys, command, text, problem):
    stand_in = model()
    monkeypatch.chdir(tmp_path)
    if text:
        Path("file.yaml").write_text(text, encoding="utf-8")

    assert main(command.replace("FILE", "file.yaml").split()) == 1
    assert problem in capsys.readouterr().err
    assert stand_in.requests == []


READERS = ["cite apa7 FILE", "references mla FILE", "citations verify FILE --offline", "sources FILE"]


@pytest.mark.parametrize("wrap", [lambda sources: sources, lambda sources: {"sources": sources}])
@pytest.mark.parametrize("command", READERS)
def test_an_unknown_field_in_a_source_file_is_named(tmp_path, caplog, capsys, command, wrap):
    path = tmp_path / "sources.json"
    path.write_text(json.dumps(wrap([
        {**SOURCE, "note": "p. 4"}, {**SOURCE, "id": "S002", "note": "p. 9"}, {**SOURCE, "id": "S003"},
    ])), encoding="utf-8")

    main(command.replace("FILE", str(path)).split())

    [said] = [record.getMessage() for record in caplog.records]
    assert said.startswith("Not read in S001, S002: unknown field note, known are id, title,")
    assert "Tides" in capsys.readouterr().out


@pytest.mark.parametrize("entry, problem", [
    ({"publication_date": "May 2020"}, "Source S001: publication_date: 'May 2020' is not a date such as"),
    ({"access_date": "20"}, "Source S001: access_date: '20' is not a date such as 2024-05-01"),
    ({"source_type": "blog"}, "Source S001: source_type: 'blog' is not website, journal_article,"),
    ({"authors": [{"family": "Quill"}]}, "Source S001: authors: {'family': 'Quill'} is not text"),
    ({"url": ["https://example.org"]}, "Source S001: url: ['https://example.org'] is not text"),
])
@pytest.mark.parametrize("command", READERS)
def test_a_value_that_cannot_be_read_is_named_with_its_source(tmp_path, capsys, command, entry, problem):
    path = tmp_path / "sources.json"
    path.write_text(json.dumps([{**SOURCE, **entry}]), encoding="utf-8")

    assert main(command.replace("FILE", str(path)).split()) == 1
    assert problem in capsys.readouterr().err


@pytest.mark.parametrize("data, problem", [
    (["https://example.org"], "this is none: 'https://example.org'"),
    ({"works": [SOURCE]}, "a source file is a JSON list of sources"),
])
def test_what_is_no_source_file_is_said(data, problem):
    with pytest.raises(ValueError, match=problem):
        read_sources(data)


@pytest.mark.parametrize("authors, read", [
    ("Quill, Ada; Harbour Agency", ["Quill, Ada", "Harbour Agency"]),
    ("Quill, Ada", ["Quill, Ada"]),
    (None, []),
])
def test_authors_can_stand_there_as_one_text(authors, read):
    assert source_from_dict({**SOURCE, "authors": authors}).authors == read
