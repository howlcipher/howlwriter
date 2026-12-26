"""The Editor capability.

PassthroughEditor is the MVP default: deterministic whitespace and heading
normalization only (trailing spaces, tabs, collapsed blank lines, spaced
heading markers). It never touches prose -- sentence-level rewriting is the
model-backed Editor Protocol, unconfigured by default. Splitting the two
lets `howl` run a real, non-trivial EDIT stage without risking meaning.

Code stays as it is: there a tab, an empty line or "#!" has a meaning. So do
the two spaces that break a line, and the "#" of a hashtag.
"""

from __future__ import annotations

import re
from typing import Protocol

from howlwriter.domain.document import Document
from howlwriter.domain.markdown import iter_code_blocks
from howlwriter.domain.modes import WritingMode
from howlwriter.integration.model_role import NotConfiguredRole, WritingRole

# Two or more spaces before the next line of a paragraph break the line. All other ones go.
_TRAILING_WHITESPACE = re.compile(r"(?<=\S)(  ) *(?=\n[ \t]*\S)|[ \t]+$", re.MULTILINE)
_MULTIPLE_BLANK_LINES = re.compile(r"\n{3,}")
_HEADING_MARKER = re.compile(r"^(#{1,6})[ \t]+(?=\S)|^(#{2,6})(?=[^\s#])", re.MULTILINE)
# "#Heading" lacks its space, "#AI" is a hashtag. It is a heading if it stands alone at the start of
# a paragraph, something follows it, and it is neither a sentence nor one of several hashtags.
_UNSPACED_TITLE = re.compile(r"(?:\A|(?<=\n\n))#(?=[^\W\d_][^\n#]*[^\n#.]\n)")
_TABS = re.compile(r"\t")


class Editor(Protocol):
    role: WritingRole

    def edit(self, document: Document) -> Document: ...


class PassthroughEditor:
    role = WritingRole.EDITOR

    def edit(self, document: Document) -> Document:
        text = document.text
        pieces: list[str] = []
        offset = 0
        for start, end in iter_code_blocks(text):
            pieces += [self._normalize(text[offset:start], document.mode), text[start:end]]
            offset = end
        pieces.append(self._normalize(text[offset:], document.mode))
        return Document.parse("".join(pieces), title=document.title, mode=document.mode)

    @staticmethod
    def _normalize(text: str, mode: WritingMode) -> str:
        text = _TRAILING_WHITESPACE.sub(r"\1", text)
        text = _TABS.sub("    ", text)
        text = _MULTIPLE_BLANK_LINES.sub("\n\n", text)
        text = _HEADING_MARKER.sub(lambda m: f"{m.group(1) or m.group(2)} ", text)
        if mode is not WritingMode.LINKEDIN:
            text = _UNSPACED_TITLE.sub("# ", text)
        return text


class NotConfiguredEditor(NotConfiguredRole):
    """The model-backed editing mode (sentence-level rewriting), unconfigured."""

    def __init__(self) -> None:
        super().__init__(WritingRole.EDITOR)

    def edit(self, document: Document) -> Document:
        return self.run(document)
