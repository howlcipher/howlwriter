"""contrast_phrases: what counts as an X-not-Y contrast, and that lint output is unaffected."""

import time

import pytest

from howlwriter.config.schema import HowlWriterConfig
from howlwriter.domain.document import Document
from howlwriter.linting import rules
from howlwriter.linting.builtin_rules.banned_patterns import (
    _FORMULAIC_CONTRAST,
    _NOT_X_BUT_Y,
    contrast_phrases,
)
from howlwriter.linting.engine import LintEngine


@pytest.mark.parametrize(
    "text",
    [
        "Measure the outcome, not the activity.",
        "Review attention belongs on the trust boundary, not on the line count.",
        "It's not a rename, it's a trust boundary.",
        "This isn't a rename. It's a trust boundary.",
        "The gate is not a suggestion. It is a contract.",
        "It is not only faster but also safer.",
        "It's not a rename. It's a trust boundary.",
        "This isn't a rename.\n\nIt's a trust boundary.",
        "Ship Python 3.11 support, not 3.10 support.",
    ],
)
def test_contrast_constructions_match_once(text):
    assert len(contrast_phrases(text)) == 1


@pytest.mark.parametrize(
    "text",
    [
        "The build failed twice, not surprisingly.",
        "It was late, not to mention raining.",
        "If the check did not run, say so.",
        "We shipped it, not yet knowing the cost.",
        "Whether or not it passes, record it.",
        "The test did not pass. It was skipped.",
        "It works, not just on Linux.",
        "It works, not only on Linux.",
        "The gate is not ready. It is not tested either.",
        "",
    ],
)
def test_incidental_negation_does_not_match(text):
    assert contrast_phrases(text) == []


@pytest.mark.parametrize(
    "straight",
    ["It's not a rename, it's a trust boundary.", "This isn't a rename. It's a trust boundary."],
)
def test_curly_apostrophes_behave_like_straight_ones(straight):
    curly = straight.replace("'", "\u2019")
    assert contrast_phrases(curly) == [phrase.replace("'", "\u2019") for phrase in contrast_phrases(straight)]
    assert contrast_phrases(curly)


def test_phrases_come_back_in_order_without_overlaps():
    text = (
        "Measure the outcome, not the activity. It is not only faster but also safer.\n"
        "This isn't a rename. It's a boundary, not a label."
    )
    assert contrast_phrases(text) == [
        "Measure the outcome, not the activity",
        "not only faster but also",
        "This isn't a rename. It's a boundary, not a label",
    ]


@pytest.mark.parametrize(
    "text",
    [
        "word " * 20000,
        "a, " * 20000,
        "the gate is not " * 4000,
        "a.a!a?" * 10000,
        "x, not " + " " * 50000,
        ". " * 20000,
        # Each of these took seconds while the two lint expressions had \s* beside [^,.;!?].
        "not only " + " " * 20000,
        "not only x" + " " * 20000 + "y",
        "it is not x" + " " * 20000 + "y",
        "it's not x" + "\n" * 20000 + "y",
    ],
)
def test_long_input_stays_fast(text):
    started = time.perf_counter()
    contrast_phrases(text)
    assert time.perf_counter() - started < 2.0


def test_repeated_trigger_phrases_stay_linear_in_the_lint_expressions():
    phrases = ("not only ", "it isn't ", "it is not ", "this is not ", "this isn't ", "it's not ")
    texts = [(phrase * (100_000 // len(phrase) + 1))[:100_000] for phrase in (*phrases, "its not ")]
    started = time.perf_counter()
    for text in texts:
        for pattern in (_NOT_X_BUT_Y, _FORMULAIC_CONTRAST):
            list(pattern.finditer(text))
    assert time.perf_counter() - started < 1.0


def test_new_forms_add_no_lint_findings():
    config = HowlWriterConfig(banned_patterns=["not_x_but_y", "formulaic_contrast"])
    text = "Measure the outcome, not the activity. This isn't a rename. It's a trust boundary."
    codes = {match.rule_code for match in LintEngine().run(Document.parse(text, title="t"), config)}
    assert rules.AI_STYLE_NOT_X_BUT_Y not in codes
    assert rules.AI_STYLE_FORMULAIC_CONTRAST not in codes


@pytest.mark.parametrize(
    ("text", "phrase"),
    [
        ("it's not a rename, it's a boundary", "it's not a rename, it's"),
        ("It is not merely fast it is safe", "It is not merely fast it is"),
        ("It is not only  faster , but also safer", "not only  faster , but also"),
        ("This isn't just a rename : it's about trust", "This isn't just a rename : it's about"),
    ],
)
def test_lint_expressions_keep_their_matches(text, phrase):
    found = _NOT_X_BUT_Y.search(text) or _FORMULAIC_CONTRAST.search(text)
    assert found is not None and found.group(0) == phrase


@pytest.mark.parametrize(
    "word",
    "all much many every everyone everybody everything everywhere everyday everytime "
    "enough always often long until before yet".split(),
)
def test_quantifiers_and_time_words_after_not_are_not_a_contrast(word):
    assert contrast_phrases(f"Unfortunately, not {word} tests pass.") == []


def test_ordinary_sentences_pass_and_a_real_contrast_still_matches():
    assert contrast_phrases("Unfortunately, not all tests pass.") == []
    assert contrast_phrases("Today, not much happened.") == []
    assert contrast_phrases("It is a tool, not a toy") == ["It is a tool, not a toy"]
    assert contrast_phrases("It is a tool, not allspice.")


def test_a_long_not_only_but_also_is_found():
    text = f"It is not only {'x' * 380} but also safer."
    assert contrast_phrases(text) == [f"not only {'x' * 380} but also"]


@pytest.mark.parametrize("text", [("not only a " * 50_000)[:500_000], "not only" + " " * 500_000])
def test_the_wider_gap_stays_linear(text):
    started = time.perf_counter()
    list(_FORMULAIC_CONTRAST.finditer(text))
    assert time.perf_counter() - started < 2.0
