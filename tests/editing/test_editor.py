import pytest

from howlwriter.domain.document import Document
from howlwriter.domain.modes import WritingMode
from howlwriter.editing.editor import NotConfiguredEditor, PassthroughEditor
from howlwriter.integration.model_role import ModelRoleNotConfiguredError

editor = PassthroughEditor()


def _word_tokens(text: str) -> set[str]:
    return set(text.split())


def test_passthrough_editor_normalizes_without_altering_word_content():
    raw = "Title.  \n\n\n\nBody\t\ttext here.\n\nSecond   paragraph.   "
    document = Document.parse(raw, title="t")
    edited = editor.edit(document)

    assert _word_tokens(edited.text) == _word_tokens(raw)


def test_passthrough_editor_collapses_multiple_blank_lines():
    raw = "First.\n\n\n\n\nSecond."
    edited = editor.edit(Document.parse(raw, title="t"))
    assert "\n\n\n" not in edited.text


def test_passthrough_editor_spaces_heading_markers():
    raw = "#Heading\n\nBody text."
    edited = editor.edit(Document.parse(raw, title="t"))
    assert edited.paragraphs[0].raw_text.startswith("# Heading")


def test_passthrough_editor_strips_trailing_whitespace():
    raw = "Line with trailing space.   \n\nSecond paragraph."
    edited = editor.edit(Document.parse(raw, title="t"))
    assert not any(line.endswith(" ") for line in edited.text.splitlines())


@pytest.mark.parametrize("raw, edited", [
    ("Jane Doe  \n1 Main Street    \nSpringfield   ", "Jane Doe  \n1 Main Street  \nSpringfield"),  # line breaks
    ("One.  \n\nTwo. \nThree.\t\nFour.", "One.\n\nTwo.\nThree.\nFour."),
    ("#Title\n\n##  Part\n\n###Detail\n\nText.", "# Title\n\n## Part\n\n### Detail\n\nText."),
    ("Text.\n\n#Testing", "Text.\n\n#Testing"),
    ("#Testing #Quality\n\nText.", "#Testing #Quality\n\nText."),
    ("#AI starts a sentence.\n\n#1 of our\naims.", "#AI starts a sentence.\n\n#1 of our\naims."),
])
def test_only_whitespace_without_a_meaning_is_changed(raw, edited):
    assert editor.edit(Document.parse(raw)).text == edited


def test_a_post_has_hashtags_and_no_headings():
    post = "#Testing\n\nWe wrote it down."
    assert editor.edit(Document.parse(post, mode=WritingMode.LINKEDIN)).text == post
    assert editor.edit(Document.parse(post)).text == "# Testing\n\nWe wrote it down."


@pytest.mark.parametrize("code", [
    "```make\nall:\n\tgcc main.c  \n\n\n\n#comment\n```",
    "~~~\n#!/bin/bash\n\n\n\texit\n~~~",
    "    #!/bin/bash\n\n\n    \texit",
])
def test_code_stays_as_it_is(code):
    assert editor.edit(Document.parse(f"Text. \n\n\n\n{code}\n\n\n\nText.")).text == f"Text.\n\n{code}\n\nText."


def test_not_configured_editor_raises():
    document = Document.parse("Text.", title="t")
    with pytest.raises(ModelRoleNotConfiguredError):
        NotConfiguredEditor().edit(document)
