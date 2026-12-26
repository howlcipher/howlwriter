"""HowlWriter's writer fences code with "~~~", because its answer stands between "```" itself."""

import io

import docx
import pytest
from pypdf import PdfReader

from howlwriter.domain.document import Document
from howlwriter.rendering.base import RenderContext
from howlwriter.rendering.docx import DocxRenderer
from howlwriter.rendering.pdf import _markdown_to_html
from howlwriter.rendering.reportlab_pdf import render_reportlab

CODE = "def f():\n    a = 1\n\n    # no heading\n    ```\n    return a"
fences = pytest.mark.parametrize("fence", ["~~~", "~~~~~", "````"])


def text(fence: str) -> str:
    return f"Before.\n\n{fence}python\n{CODE}\n{fence}\n\nAfter."


@fences
def test_word_shows_the_code_as_one_block(fence):
    data = DocxRenderer().render(Document.parse(text(fence)), RenderContext()).raw_bytes
    shown = [p.text for p in docx.Document(io.BytesIO(data)).paragraphs]
    assert CODE in shown and "After." in shown
    assert not any(fence in line for line in shown)


@fences
def test_pdf_shows_the_code_as_one_block(fence):
    page = _markdown_to_html(text(fence), "Title", RenderContext())
    assert f">{CODE}</pre>" in page
    assert fence not in page


@fences
def test_the_fallback_shows_every_line(fence):
    data = render_reportlab(text(fence), "Title", RenderContext())
    shown = "\n".join(page.extract_text() for page in PdfReader(io.BytesIO(data)).pages)
    assert all(line.strip() in shown for line in CODE.splitlines()) and "After." in shown
    assert fence not in shown


def test_the_fallback_keeps_the_last_line_of_a_block_that_is_never_closed():
    data = render_reportlab("```\nfirst\nlast", "Title", RenderContext())
    assert "last" in PdfReader(io.BytesIO(data)).pages[0].extract_text()
