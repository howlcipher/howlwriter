"""`--instruction`: what the author asks for reaches the editing step and the check of the meaning."""

import pytest

from howlwriter.cli.main import main
from howlwriter.config.defaults import default_config
from howlwriter.domain.document import Document
from howlwriter.humanize.rewriter import ModelHumanizerRewriter
from howlwriter.review.meaning import RealModelMeaningReviewer

TEXT = "The proposal that we make costs $45,000 in total and it takes eight weeks from the start."
SHORT = "The proposal costs $45,000 and takes eight weeks."
WISH = "Shorten this to ten words. Keep the price."
UNTOUCHED = "ZERO-CHANGE RULE:"
both_commands = pytest.mark.parametrize("command", ["howl", "humanize"])


@pytest.fixture
def text(tmp_path):
    path = tmp_path / "proposal.md"
    path.write_text(TEXT, encoding="utf-8")
    return path


@pytest.fixture
def editor(model):
    return model(
        humanizer=f"```yaml\nresulting_text: |\n  {SHORT}\nchanges_made:\n  - Shortened it.\n```",
        final_reviewer="verdict: PASS\ndifferences: []\n")


def prompts(stand_in) -> dict[str, str]:
    return {request.role: request.prompt for request in stand_in.requests}


@both_commands
def test_the_instruction_reaches_the_editor_and_the_check_of_the_meaning(editor, text, tmp_path, command):
    """In the benchmark of 2026-12-25 a text came back word for word, because nothing said what to change."""
    out = tmp_path / "out.md"

    assert main([command, str(text), "--instruction", f" {WISH}\n", "--out", str(out)]) == 0

    sent = prompts(editor)
    assert f"WHAT THE AUTHOR ASKS FOR:\n{WISH}\n" in sent["humanizer"]
    assert UNTOUCHED not in sent["humanizer"] and "PRESERVE FACTS" in sent["humanizer"]
    assert f"THE AUTHOR ASKED FOR THIS EDIT:\n{WISH}\n" in sent["final_reviewer"]
    assert out.read_text(encoding="utf-8").strip() == SHORT


@both_commands
def test_without_an_instruction_a_clean_text_is_left_alone(editor, text, tmp_path, command):
    assert main([command, str(text), "--out", str(tmp_path / "out.md")]) == 0

    sent = prompts(editor)
    assert UNTOUCHED in sent["humanizer"]
    assert not any("THE AUTHOR ASK" in prompt or "AUTHOR_REQUEST" in prompt for prompt in sent.values())


@both_commands
def test_fixed_rules_cannot_follow_an_instruction(editor, text, tmp_path, capsys, command):
    out = tmp_path / "out.md"

    assert main([command, str(text), "--instruction", WISH, "--deterministic", "--out", str(out)]) == 1

    assert "--instruction needs a model" in capsys.readouterr().err
    assert editor.requests == [] and not out.exists()


@both_commands
def test_an_empty_instruction_is_a_mistake(editor, text, capsys, command):
    with pytest.raises(SystemExit) as stop:
        main([command, str(text), "--instruction", " "])

    assert stop.value.code == 1
    assert "the instruction is empty" in capsys.readouterr().err
    assert editor.requests == []


@both_commands
def test_an_instruction_without_a_model_is_not_ignored(text, tmp_path, command):
    out = tmp_path / "out.md"

    assert main([command, str(text), "--instruction", WISH, "--out", str(out)]) != 0

    assert not out.exists()


def test_an_outline_takes_style_notes_instead(editor, tmp_path, capsys):
    outline = tmp_path / "post.yaml"
    outline.write_text("topic: Tides\nnodes:\n  - kind: claim\n    text: The Moon pulls on the sea.\n", encoding="utf-8")

    assert main(["howl", "--outline", str(outline), "--instruction", WISH]) == 1

    assert "style_note" in capsys.readouterr().err
    assert editor.requests == []


def test_the_prompts_differ_only_by_the_request(editor):
    """Everything else that the editor and the reviewer are told stays the same."""
    before, after = Document.parse(TEXT), Document.parse(SHORT)
    for wish in (None, WISH):
        ModelHumanizerRewriter().rewrite(before, default_config(), instruction=wish)
        RealModelMeaningReviewer().compare(before, after, instruction=wish)

    plain, plain_check, asked, asked_check = [request.prompt.splitlines() for request in editor.requests]
    assert not [line for line in plain_check if line not in asked_check]
    assert [line for line in plain if line not in asked] == [
        UNTOUCHED, next(line for line in plain if line.startswith("If the input is an existing draft and is already"))]
