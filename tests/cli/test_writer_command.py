"""`howlwriter writer`: what the model is told for each kind of text, and what is checked afterwards."""

import json

import pytest

from howlwriter.cli.main import main
from howlwriter.domain.modes import WritingMode
from howlwriter.domain.outline import GenerationFreedom
from howlwriter.outline.prompt import LENGTH_BY_KIND
from howlwriter.outline.writing_rules import rules_for

PAPER_RULES = "rigorous, high-quality academic research paper"
NO_INVENTED_LIFE = "DO NOT INVENT THE AUTHOR'S LIFE."
LONG_TOPIC = "Explain to new colleagues why every deployment needs a rollback plan that was tried out"
OTHER_KINDS = [mode.value for mode in WritingMode if mode not in (WritingMode.ACADEMIC, WritingMode.CUSTOM)]


@pytest.fixture
def drafted(model):
    """Run `writer` with a stand-in for the model that returns the given text."""

    def use(text: str):
        return model(writer=f"```yaml\nbody_markdown: |\n  {text}\n```")

    return use


@pytest.fixture
def sources(tmp_path):
    path = tmp_path / "sources.json"
    path.write_text(json.dumps([{
        "id": "S001", "title": "Rollback Plans in Practice", "authors": ["Lee, Ana"],
        "publication_date": "2024-05-01", "retrieved_text": "Teams with a rehearsed rollback recover sooner.",
    }]), encoding="utf-8")
    return str(path)


def told(stand_in) -> str:
    """The one prompt that was sent."""
    [request] = stand_in.requests
    return request.prompt


@pytest.mark.parametrize("mode", OTHER_KINDS)
def test_each_kind_of_text_gets_its_own_rules(drafted, mode):
    """Every draft once followed the contract for a research paper, a LinkedIn post too."""
    stand_in = drafted("A plan that nobody tried out is a guess.")

    assert main(["writer", "--mode", mode, "--target-words", "120", "--", LONG_TOPIC]) == 0

    prompt = told(stand_in)
    assert PAPER_RULES not in prompt and "CITATION STYLE" not in prompt
    assert rules_for(WritingMode(mode), GenerationFreedom.HIGH) in prompt
    assert f"MEDIUM: {mode}" in prompt and "about 120 words" in prompt
    assert f"TOPIC: {LONG_TOPIC}\n" in prompt and NO_INVENTED_LIFE in prompt


@pytest.mark.parametrize("prompt, options, words", [
    ("Write a 300-word post about plans that fail", [], 300),
    ("Explain why plans fail. The report must be at most 200 words.", [], 180),
    ("In 200 words or less, explain why plans fail", [], 180),
    ("Write a 300-word post about plans that fail", ["--target-words", "120"], 120),
])
def test_the_length_in_the_prompt_counts_unless_an_option_names_another(drafted, prompt, options, words):
    """The default of 500 words was in the prompt for the model, next to "Write a 300-word post"."""
    stand_in = drafted("A plan that nobody tried out is a guess.")
    assert main(["writer", "--mode", OTHER_KINDS[0], *options, "--", prompt]) == 0
    assert f"about {words} words" in told(stand_in)

    stand_in = drafted("A plan that nobody tried out is a guess.")
    assert main(["writer", "--mode", "academic", *options, "--", prompt]) == 0
    assert f"(Allowed range: {words * 9 // 10} to " in told(stand_in)


@pytest.mark.parametrize("options", [[], ["--mode", OTHER_KINDS[0]]])
def test_without_a_length_the_kind_of_text_decides(drafted, options):
    """Every request without a length once got 500 words: too many for a post, too few for a runbook."""
    stand_in = drafted("A plan that nobody tried out is a guess.")
    assert main(["writer", *options, "--", "Why plans fail"]) == 0
    assert LENGTH_BY_KIND in told(stand_in) and "TARGET LENGTH" not in told(stand_in)

    stand_in = drafted("A plan that nobody tried out is a guess.")
    assert main(["writer", *options, "--", "Write a 300-word post about plans"]) == 0
    assert LENGTH_BY_KIND not in told(stand_in)


def test_an_academic_text_without_a_length_still_gets_500_words(drafted):
    stand_in = drafted("A plan that nobody tried out is a guess.")
    assert main(["writer", "--mode", "academic", "--", "Why plans fail"]) == 0
    assert "(Allowed range: 450 to " in told(stand_in)


def test_an_option_that_the_prompt_excludes_is_refused(drafted, capsys):
    stand_in = drafted("A plan that nobody tried out is a guess.")

    assert main(["writer", "--target-words", "100", "--", "The report must be at least 300 words"]) == 1

    assert stand_in.requests == []
    assert "at least 300 words\", but its length is set to 100 words" in capsys.readouterr().err


def test_a_prompt_with_two_lengths_needs_the_option(drafted, capsys):
    stand_in = drafted("A plan that nobody tried out is a guess.")
    prompt = "Write a 300-word memo about tides. Write a 1500-word essay about storms."

    assert main(["writer", "--", prompt]) == 1
    assert stand_in.requests == [] and "Set --target-words to the one that counts" in capsys.readouterr().err

    assert main(["writer", "--target-words", "300", "--", prompt]) == 0


def test_without_a_mode_the_writer_goes_by_the_prompt(drafted):
    stand_in = drafted("A plan that nobody tried out is a guess.")

    assert main(["writer", "--", LONG_TOPIC]) == 0

    prompt = told(stand_in)
    assert PAPER_RULES not in prompt and "MEDIUM:" not in prompt and "OUTLINE:" not in prompt
    assert f"TOPIC: {LONG_TOPIC}\n" in prompt and NO_INVENTED_LIFE in prompt


@pytest.mark.parametrize("options", [
    ["--mode", "academic"], ["--mode", "academic", "--sources"], ["--sources"],
])
def test_an_academic_text_gets_the_rules_of_a_paper(drafted, sources, options):
    stand_in = drafted("Practice shortens an outage (Lee, 2024).")
    with_sources = "--sources" in options

    assert main(["writer", *options, *([sources] if with_sources else []), "--", LONG_TOPIC]) == 0

    prompt = told(stand_in)
    assert PAPER_RULES in prompt
    assert ("Rollback Plans in Practice" in prompt) == with_sources
    # The start of the topic is not a title.
    assert "# <a short title that fits the paper>" in prompt and "ASSIGNMENT TITLE: none given" in prompt
    assert f"TOPIC: {LONG_TOPIC}\n" in prompt


@pytest.mark.parametrize("mode", OTHER_KINDS)
def test_sources_are_refused_where_the_writer_would_not_use_them(drafted, sources, capsys, mode):
    stand_in = drafted("Text.")

    assert main(["writer", "--mode", mode, "--sources", sources, "--", LONG_TOPIC]) == 1

    assert f"cannot be used with --mode {mode}" in capsys.readouterr().err
    assert stand_in.requests == []


def test_what_only_the_author_knows_is_named_instead_of_invented(model, capsys):
    model(writer="```yaml\nbody_markdown: |\n  Text.\ngaps:\n  - \"the outage that you mean\"\n```")

    assert main(["writer", "--mode", "linkedin", "--", "What an outage taught me"]) == 0

    assert "only you can fill this gap: the outage that you mean" in capsys.readouterr().err


def test_invented_citation_is_reported_and_fails_only_when_asked(drafted, capsys, tmp_path):
    drafted("Updates close known holes (Smith, 2024).")
    out = tmp_path / "draft.md"

    assert main(["writer", "--out", str(out), "--", "Why update software"]) == 0
    assert "cites 1 work(s) that are not in the sources: Smith, 2024" in capsys.readouterr().err
    assert out.read_text(encoding="utf-8").startswith("Updates close known holes")

    assert main(["writer", "--fail-if-blocked", "--out", str(out), "--", "Why update software"]) == 3


def test_draft_without_citations_passes_the_check(drafted, capsys, tmp_path):
    drafted("Updates close known holes.")
    assert main(["writer", "--fail-if-blocked", "--out", str(tmp_path / "d.md"), "--", "Why update"]) == 0
    assert "warning" not in capsys.readouterr().err


def test_invented_identifier_is_reported_unless_the_prompt_names_it(drafted, capsys, tmp_path):
    drafted("A patch fixed CVE-2099-12345 last spring.")
    out = str(tmp_path / "d.md")
    assert main(["writer", "--fail-if-blocked", "--out", out, "--", "Why update software"]) == 3
    assert "exact identifier(s) found in no source or the prompt: CVE-2099-12345" in capsys.readouterr().err

    assert main(["writer", "--fail-if-blocked", "--out", out, "--", "Explain CVE-2099-12345"]) == 0
