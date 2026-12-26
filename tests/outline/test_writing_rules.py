"""What the writer is told about a good text: by its kind, and by how much of it is still to be written."""

import json

import pytest

from howlwriter.cli.main import main
from howlwriter.domain.modes import WritingMode
from howlwriter.domain.outline import GenerationFreedom, load_outline
from howlwriter.humanize.rewriter import _mode_specific_instructions
from howlwriter.outline.writer import OutlineWriter

MOST_IS_OPEN = {
    GenerationFreedom.HIGH: [],
    GenerationFreedom.MEDIUM: [{"kind": "required_point", "text": f"Point {n}"} for n in range(4)],
}
THE_AUTHOR_WROTE_MOST = {
    GenerationFreedom.LOW: [
        {"kind": "claim", "text": "A plan nobody tried is a guess."},
        {"kind": "claim", "text": "A restore takes longer than people think."},
        {"kind": "preserve", "text": "We tried it on a Friday."},
        {"kind": "experience", "text": "The restore took nine hours."},
    ],
    GenerationFreedom.MINIMAL: [{"kind": "preserve", "text": "We tried the plan on a Friday, and it failed."}],
}
KINDS = {
    WritingMode.TECHNICAL: "TECHNICAL TEXT:", WritingMode.DOCUMENTATION: "DOCUMENTATION:",
    WritingMode.PROFESSIONAL: "PROFESSIONAL TEXT", WritingMode.ARTICLE: "ARTICLE:",
    WritingMode.ACADEMIC: "ACADEMIC TEXT:", WritingMode.CUSTOM: "KIND OF TEXT:", WritingMode.EMAIL: "EMAIL:",
    WritingMode.LINKEDIN: "LINKEDIN POST:", WritingMode.CASUAL: "CASUAL TEXT:",
}
FOR_EVERY_TEXT = "WHAT A GOOD TEXT NEEDS:"


@pytest.fixture
def told(model):
    """The prompt for an outline with these nodes, after a check that it leaves the writer that much freedom."""

    def prompt(mode: WritingMode, freedom: GenerationFreedom, nodes: list[dict]) -> str:
        stand_in = model(writer="Text.")
        outline = load_outline({"topic": "Restores", "mode": mode.value, "nodes": nodes})
        assert OutlineWriter().draft(outline).assessment.freedom is freedom
        [request] = stand_in.requests
        return request.prompt

    return prompt


@pytest.mark.parametrize("freedom", MOST_IS_OPEN)
@pytest.mark.parametrize("mode", WritingMode)
def test_a_new_text_gets_rules_for_writing(told, mode, freedom):
    """The writer once got the rules for editing: remove filler, follow the source. There was no source."""
    prompt = told(mode, freedom, MOST_IS_OPEN[freedom])

    assert FOR_EVERY_TEXT in prompt
    assert [kind for kind, title in KINDS.items() if f"\n{title}" in prompt] == [mode]
    assert _mode_specific_instructions(mode) not in prompt and "follow the source" not in prompt
    # More facts are welcome only where the author can check them, and never about the author.
    assert "list it under `added_claims`" in prompt and "that you would have to guess" in prompt
    assert "did, owns, or measured comes from the outline alone" in prompt
    assert "DO NOT INVENT THE AUTHOR'S LIFE." in prompt


@pytest.mark.parametrize("freedom", THE_AUTHOR_WROTE_MOST)
@pytest.mark.parametrize("mode", WritingMode)
def test_a_text_that_is_mostly_written_keeps_the_rules_for_editing(told, mode, freedom):
    prompt = told(mode, freedom, THE_AUTHOR_WROTE_MOST[freedom])

    assert _mode_specific_instructions(mode) in prompt
    assert FOR_EVERY_TEXT not in prompt and "\nFORM:" not in prompt
    assert not any(f"\n{title}" in prompt for title in KINDS.values())


@pytest.mark.parametrize("mode", WritingMode)
def test_only_texts_with_sections_are_asked_for_headings_and_tables(told, mode):
    prompt = told(mode, GenerationFreedom.HIGH, [])
    short = mode in (WritingMode.EMAIL, WritingMode.LINKEDIN, WritingMode.CASUAL)

    assert ("\nFORM:\n- A title" in prompt) != short
    assert ("no headings" in prompt.lower()) == short


@pytest.mark.parametrize("mode, promise", [
    (WritingMode.LINKEDIN, "An experience that the outline does not\n  give must not appear."),
    (WritingMode.CASUAL, "A detail about the author comes from the outline."),
    (WritingMode.PROFESSIONAL, "propose them, call them a proposal in the text"),
    (WritingMode.EMAIL, "Use a name only if the outline gives it."),
    (WritingMode.ACADEMIC, "Cite only works that the outline names."),
])
def test_a_rule_that_asks_for_details_says_which_must_not_be_invented(told, mode, promise):
    assert promise in told(mode, GenerationFreedom.HIGH, [])


def test_the_kind_on_the_command_line_outranks_the_one_in_the_outline(tmp_path, model):
    """The writer was told both kinds, and the editing step only the one that the author had replaced."""
    stand_in = model(writer="Text.", humanizer="```yaml\nresulting_text: Text.\nchanges_made: []\n```",
                     final_reviewer="verdict: PASS")
    outline = tmp_path / "outline.json"
    outline.write_text(json.dumps({"topic": "Restores", "mode": "technical"}), encoding="utf-8")

    assert main(["howl", "--outline", str(outline), "--mode", "linkedin", "--out", str(tmp_path / "post.md")]) == 0

    writer, editor = stand_in.requests[0].prompt, stand_in.requests[1].prompt
    assert "MEDIUM: linkedin\n" in writer and "LINKEDIN POST:" in writer and "TECHNICAL TEXT:" not in writer
    assert _mode_specific_instructions(WritingMode.LINKEDIN) in editor
