"""What a model says about its text reaches the author, with every command that asks one.

A writer once noticed that a source says the opposite of the standard it quotes. Nobody saw the warning.
"""

import json

import pytest

from howlwriter.cli.main import main

TEXT = "A plan that nobody tried out is a guess (Lee, 2024)."
DOUBT = "S001 quotes the standard the wrong way round."
GAP = "The date of the outage."
FACT = "Half of all restores fail."
LEFT_OUT = "The request needs the name of the customer."

WRITTEN = f"""```yaml
body_markdown: |
  {TEXT}
added_claims:
  - claim: "{FACT}"
    basis: "general knowledge"
gaps:
  - "{GAP}"
warnings:
  - "{DOUBT}"
```"""
EDITED = f"```yaml\nresulting_text: |\n  {TEXT}\nchanges_made: []\nwarnings:\n  - \"{LEFT_OUT}\"\n```"

FROM_WRITER = [DOUBT, GAP, f"{FACT} (general knowledge)"]
FROM_ACADEMIC_WRITER = [DOUBT, f"{FACT} (general knowledge)"]


@pytest.fixture
def files(tmp_path):
    texts = {
        "TEXT": TEXT,
        "OUTLINE": json.dumps({"topic": "Restores", "nodes": [{"kind": "claim", "text": "A plan nobody tried is a guess"}]}),
        "SPEC": json.dumps({"topic": "Restores", "target_words": 10, "source_requirements": {"minimum_sources": 1}}),
        "SOURCES": json.dumps([{
            "id": "S001", "title": "Restores in Practice", "authors": ["Lee, Ana"],
            "publication_date": "2024-05-01", "retrieved_text": "A plan that nobody tried out is a guess.",
        }]),
    }
    for name, text in texts.items():
        (tmp_path / name).write_text(text, encoding="utf-8")
    return tmp_path


@pytest.mark.parametrize("command, remarks", [
    ("writer Restores --mode documentation", FROM_WRITER),
    ("writer Restores --mode academic", FROM_ACADEMIC_WRITER),
    ("writer Restores --sources SOURCES", FROM_ACADEMIC_WRITER),
    ("howl --outline OUTLINE", [*FROM_WRITER, LEFT_OUT]),
    ("howl TEXT", [LEFT_OUT]),
    ("howl TEXT --instruction Shorter", [LEFT_OUT]),
    ("humanize TEXT --instruction Shorter", [LEFT_OUT]),
    ("paper SPEC --sources SOURCES", [*FROM_ACADEMIC_WRITER, LEFT_OUT]),
])
def test_what_a_model_says_is_shown(files, model, capsys, monkeypatch, command, remarks):
    model(writer=WRITTEN, humanizer=EDITED, final_reviewer="verdict: PASS\ndifferences: []\n")
    monkeypatch.chdir(files)

    main([*command.split(), "--out", "out.md"])

    shown = "".join(capsys.readouterr())
    assert [remark for remark in remarks if remark not in shown] == []
    assert not any(remark in (files / "out.md").read_text(encoding="utf-8") for remark in remarks)


@pytest.mark.parametrize("command, independence", [
    ("howl TEXT", "NO_REVIEWER"),
    ("humanize TEXT", "NOT_REVIEWED"),
    ("paper SPEC --sources SOURCES", "NO_REVIEWER"),
])
def test_a_failed_review_names_no_reviewer(files, model, capsys, monkeypatch, command, independence):
    """After a timeout the report still named the model as the reviewer."""
    model(writer=WRITTEN, humanizer=EDITED)
    monkeypatch.chdir(files)

    main([*command.split(), "--out", "out.md"])

    report = capsys.readouterr().out
    assert "The review of the meaning by claude failed: Provider timed out after 300s" in report
    assert "Meaning Reviewer:" not in report
    assert f"Reviewer Independence: {independence}" in report


@pytest.mark.parametrize("mode", ["documentation", "academic"])
def test_a_fact_without_further_details_is_shown(model, capsys, mode):
    model(writer=f"```yaml\nbody_markdown: |\n  {TEXT}\nadded_claims:\n  - {FACT}\n```")

    main(["writer", "Restores", "--mode", mode])

    assert f"  - {FACT}\n" in capsys.readouterr().err


def test_an_edit_that_was_not_used_is_reported(files, model, capsys, monkeypatch):
    """The report once looked as if the editing step had found nothing to do."""
    sentence = "Nobody gets to change this sentence."
    outline = {"topic": "Restores", "nodes": [{"kind": "preserve", "text": sentence}]}
    (files / "OUTLINE").write_text(json.dumps(outline), encoding="utf-8")
    model(writer=f"```yaml\nbody_markdown: |\n  {sentence}\n```", humanizer=EDITED, final_reviewer="verdict: PASS")
    monkeypatch.chdir(files)

    main(["howl", "--outline", "OUTLINE", "--out", "out.md"])

    assert "Humanizer output was rejected because it altered or removed preserved passage(s)" in capsys.readouterr().out
    assert (files / "out.md").read_text(encoding="utf-8").strip() == sentence


@pytest.mark.parametrize("options, status", [
    (["--max-words", "5"], "NEEDS_REVIEW"),
    (["--max-words", "50"], "READY"),
    (["--max-words", "5", "--target-words", "11"], "NEEDS_REVIEW"),
    (["--target-words", "11"], "READY"),
])
def test_a_hard_maximum_counts_without_a_target(files, capsys, monkeypatch, options, status):
    """A text of any length was READY if only its maximum was given."""
    monkeypatch.chdir(files)

    main(["howl", "TEXT", "--deterministic", "--out", "out.md", *options])

    report = capsys.readouterr().out
    assert f"STATUS: {status}\n" in report
    assert ("  The length is outside the limits\n    - Body word count (" in report) is (status != "READY")
