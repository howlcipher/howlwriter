"""What counts as code and what a replacement of words must leave alone."""

import time

import pytest

from howlwriter.domain.markdown import code_blocks, iter_code_blocks, iter_verbatim


def spans(find, text: str) -> list[str]:
    return [text[start:end] for start, end in find(text) if start < end]


@pytest.mark.parametrize("text, code", [
    ("Text.\n\n```py\na\n\n  b\n```\n\nText.", ["```py\na\n\n  b\n```"]),
    ("~~~\na\n```\nb\n~~~~\nText.", ["~~~\na\n```\nb\n~~~~"]),
    ("```\r\na\r\n```\r\nText.", ["```\r\na\r\n```\r"]),
    ("```\nnever closed\n\nText.", ["```\nnever closed\n\nText."]),
    ("Text.\n\n    a\n\n\tb\n\nText.", ["    a\n\n\tb"]),
    ("    a\n\n# Title\n\n    b", ["    a", "    b"]),
    ("Text\n    goes on.", []),  # no empty line before it
    ("- item\n\n    goes on\n\n1. item\n\n        goes on", []),  # belongs to the list
    ("- item\n\nText.\n\n    a", ["    a"]),  # the list is over
    ("- item\ngoes on\n\n    goes on", []),
    ("Text with `a`.", []),
])
def test_code_blocks(text, code):
    assert spans(iter_code_blocks, text) == code


def test_the_code_alone():
    text = "```py\ndef f():\n    a  \n\n    b\n```\n\n1. x\n\n   ~~~\n   c\n   ~~~\n\nText.\n\n    d\n      e\n\n```\nopen"
    assert code_blocks(text) == ["def f():\n    a\n\n    b", "c", "d\n  e", "open"]


@pytest.mark.parametrize("text, kept", [
    ("Use `a` and ``b ` c``.", ["`a`", "``b ` c``"]),
    ("Use `a\nb`, not `c\n\nd`.", ["`a\nb`"]),
    ("[a](b/c_(d).html \"e\") ![f](g.png)", ["b/c_(d).html", "g.png"]),
    ("See https://a.org/b?c=d. Or www.a.org, or ftp://x.", ["https://a.org/b?c=d.", "www.a.org,", "ftp://x."]),
    ("<img alt='a'> 1 < 2 > 1 <https://a.org>", ["<img alt='a'>", "<https://a.org>"]),
    ("Text `a`\n\n```\n`b`\n```\n\n`c`", ["`a`", "```\n`b`\n```", "`c`"]),
    ("Plain text (with brackets) [and more].", []),
])
def test_what_a_replacement_leaves_alone(text, kept):
    assert spans(iter_verbatim, text) == kept


@pytest.mark.parametrize("text", [
    "`" * 9 + " x" * 50000, "a-" * 50000, "](" * 50000, "<a " * 30000, "    x\n\n" * 20000])
def test_long_texts_are_read_quickly(text):
    start = time.perf_counter()
    list(iter_verbatim(text))
    assert time.perf_counter() - start < 5
