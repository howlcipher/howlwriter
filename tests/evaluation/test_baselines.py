"""Unit tests for baseline fairness, prompt engineering, and execution paths."""

from __future__ import annotations

import re
from types import SimpleNamespace

import pytest

from howlwriter.academic import research
from howlwriter.domain.modes import WritingMode
from howlwriter.evaluation.baselines import (
    TEXT_ONLY,
    BaselineRunner,
    build_raw_prompt,
    build_strong_prompt,
)
from howlwriter.evaluation.fixtures import load_all_cases
from howlwriter.evaluation.models import BenchmarkCase
from howlwriter.outline.writing_rules import _KINDS


def test_build_raw_prompt():
    case = BenchmarkCase(
        id="raw_test_1",
        task="Explain Raft consensus.",
        input_text="Draft outline.",
        source_corpus=[{"title": "Raft Paper", "authors": ["Ongaro, D."], "year": 2014,
                        "snippet": "In search of an understandable consensus algorithm."}],
    )
    raw = build_raw_prompt(case)
    assert "(Ongaro, D., 2014)" in raw  # or the model has nothing to cite
    assert "Explain Raft consensus." in raw
    assert "Original text:" in raw
    assert "Raft Paper" in raw


def test_build_strong_prompt_fairness():
    case = BenchmarkCase(
        id="strong_test_1",
        task="Compare privacy laws.",
        requirements={
            "min_words": 200,
            "max_words": 400,
            "required_sections": ["Background", "Analysis"],
            "required_points": ["Article 83 fines", "Territorial scope"],
            "citations": "required",
            "forbidden_words": ["delve", "tapestry"],
        },
        source_corpus=[
            {
                "title": "GDPR Official Text",
                "authors": ["EU Council"],
                "year": 2016,
                "url": "https://eur-lex.europa.eu",
                "doi": "10.1000/182",
                "snippet": "Article 83 outlines administrative fines up to 20M EUR.",
            }
        ],
    )
    strong = build_strong_prompt(case)
    # Check that strong prompt does not handicap the baseline: receives all requirements and sources
    assert "Between 200 and 400 words" in strong or "between 200 and 400" in strong
    assert "Background" in strong and "Analysis" in strong
    assert "Article 83 fines" in strong
    assert "Citations: Required" in strong
    assert "delve" in strong and "tapestry" in strong
    assert "GDPR Official Text" in strong
    assert "10.1000/182" in strong


def test_baseline_runner_mock_execution():
    case = BenchmarkCase(
        id="runner_test_1",
        task="Write technical documentation.",
        requirements={"min_words": 50, "max_words": 150},
    )

    runner = BaselineRunner(mock_generator=lambda sys, p: f"Mock output from {sys} with 60 words for the test.")
    raw_out = runner.run_raw_model(case)
    assert raw_out.system_id == "raw_model"
    assert raw_out.success is True
    assert "Mock output from raw_model" in raw_out.text

    strong_out = runner.run_strong_prompt(case)
    assert strong_out.system_id == "strong_prompt"
    assert strong_out.success is True
    assert "Mock output from strong_prompt" in strong_out.text

    min_out = runner.run_howlwriter_minimal(case)
    assert min_out.system_id == "howlwriter_minimal"
    assert min_out.success is True

    full_out = runner.run_howlwriter_full(case)
    assert full_out.system_id == "howlwriter_full"
    assert full_out.success is True


SYSTEMS = ["raw_model", "strong_prompt", "howlwriter_minimal", "howlwriter_full"]
TASK = "Explain why the tide rises twice a day."
TEXT = "The tide rises twice a day because the Moon pulls on the sea."
CASES = {
    "paper": BenchmarkCase(id="paper", task=TASK, mode="academic", category="academic/research"),
    "task": BenchmarkCase(id="task", task=TASK, mode="technical", category="technical explanation"),
    "edit": BenchmarkCase(id="edit", task="Tighten this.", mode="technical", input_text=TEXT),
    "edit a paper": BenchmarkCase(id="edit-paper", task="Tighten this.", mode="academic", input_text=TEXT),
}
every_case = pytest.mark.parametrize("case", CASES.values(), ids=CASES)
every_system = pytest.mark.parametrize("system", SYSTEMS)


def run(system: str, case: BenchmarkCase):
    return BaselineRunner().systems[system](case)


@pytest.mark.parametrize("system", ["raw_model", "strong_prompt"])
def test_a_plain_call_gives_the_answer_of_the_model(model, system):
    stand_in = model(writer=TEXT)

    output = run(system, CASES["task"])

    assert (output.success, output.text) == (True, TEXT)
    assert (output.provider, output.model, output.model_calls) == ("claude", "m-1", 1)
    assert TASK in stand_in.requests[0].prompt


@pytest.mark.parametrize("system", ["raw_model", "strong_prompt"])
def test_a_plain_call_asks_for_the_text_alone(model, system):
    """The judge compares texts. HowlWriter removes "Here is your post:", these systems cannot."""
    stand_in = model(writer=TEXT)

    run(system, CASES["task"])

    assert TEXT_ONLY in stand_in.requests[0].system_instruction


ALL_CASES = load_all_cases()
NEW_TEXTS = [case for case in ALL_CASES if not case.input_text]
every_new_text = pytest.mark.parametrize("case", NEW_TEXTS, ids=[case.id for case in NEW_TEXTS])


@pytest.mark.parametrize("case", ALL_CASES, ids=[case.id for case in ALL_CASES])
def test_howlwriter_gets_every_requirement_that_the_strong_prompt_gets(model, case):
    """HowlWriter was once told neither the phrases to keep nor the banned words, and a shorter length.

    Of a text to edit it knew nothing but the text.
    """
    stand_in = model(writer=TEXT, humanizer=TEXT)
    needs = case.requirements

    for system in ("strong_prompt", "howlwriter_minimal"):
        run(system, case)
        prompt = stand_in.requests[-1].prompt
        assert case.task in prompt and (case.input_text or "") in prompt
        for text in [*needs.get("required_sections", []), *needs.get("required_points", []),
                     *needs.get("forbidden_words", []), *needs.get("verbatim_phrases", []),
                     *(source["title"] for source in case.source_corpus)]:
            assert text in prompt, (system, text)
        assert str(needs["max_words"]) in prompt, system


@pytest.mark.parametrize("case", [case for case in NEW_TEXTS if case.source_corpus], ids=lambda case: case.id)
def test_howlwriter_knows_no_other_sources_than_the_rest(model, monkeypatch, case):
    """Its pipeline once added works from an online search, which looked invented to the judge."""
    searched = []
    for name in ("fetch_crossref_sources", "fetch_arxiv_sources"):
        monkeypatch.setattr(research, name, lambda *args, **kwargs: searched.append(args) or [])
    stand_in = model(writer=TEXT, humanizer=TEXT, final_reviewer='{"meaning_preserved": true}')

    assert run("howlwriter_full", case).success

    assert searched == []
    given = [source["title"] for source in case.source_corpus]
    assert re.findall(r"^\[S\d+\] Title: (.+)$", stand_in.requests[0].prompt, re.M) == given


@every_new_text
def test_the_kind_of_text_decides_what_the_writer_is_told(model, case):
    """A LinkedIn post was once written, and then judged, by the rules of a research paper."""
    stand_in = model(writer=TEXT)

    run("howlwriter_minimal", case)

    prompt, mode = stand_in.requests[0].prompt, case.resolved_mode()
    paper = mode is WritingMode.ACADEMIC or bool(case.source_corpus)
    assert ("academic research paper" in prompt) == paper
    low, high = case.requirements["min_words"], case.requirements["max_words"]
    if paper:
        assert f"(Allowed range: {low} to {high} words)" in prompt
    else:
        assert _KINDS[mode] in prompt
        # As the strong prompt puts it. An aim in the middle of the range gave shorter texts.
        assert f"Length: between {low} and {high} words." in prompt and "TARGET LENGTH" not in prompt
        assert f"HARD MAXIMUM: {high} words" in prompt


@every_case
@every_system
def test_a_system_whose_model_fails_has_failed(model, system, case):
    """Such a system once counted as a success, with a text that no model wrote."""
    model()

    output = run(system, case)

    assert (output.success, output.text) == (False, "")
    assert output.failure_classification == "PROVIDER_TIMEOUT"
    assert "timed out after 300s" in output.failure_reason


@every_case
@every_system
def test_a_system_without_a_model_has_failed(system, case):
    output = run(system, case)

    assert (output.success, output.text) == (False, "")
    assert output.failure_classification == "CONFIGURATION_FAILURE"
    assert "needs a model" in output.failure_reason


@pytest.mark.parametrize("system", ["raw_model", "strong_prompt"])
def test_an_empty_answer_is_a_failure(model, system):
    model(writer=" \n")

    output = run(system, CASES["task"])

    assert (output.success, output.failure_classification) == (False, "PROVIDER_EMPTY_RESPONSE")


@pytest.mark.parametrize("system, case, first", [
    ("howlwriter_minimal", "paper", "writer"),
    ("howlwriter_minimal", "task", "writer"),
    ("howlwriter_minimal", "edit", "humanizer"),
    ("howlwriter_full", "paper", "writer"),
    ("howlwriter_full", "task", "writer"),
    ("howlwriter_full", "edit", "humanizer"),
    ("howlwriter_full", "edit a paper", "humanizer"),
])
def test_howlwriter_runs_its_own_steps(model, system, case, first):
    """The minimal system is the first step alone. The full one goes on with the pipeline."""
    stand_in = model(writer=TEXT, humanizer=TEXT, final_reviewer='{"meaning_preserved": true}')

    output = run(system, CASES[case])

    assert output.success, output.failure_reason
    assert "Moon" in output.text
    assert stand_in.roles[0] == first
    assert output.model_calls == len(stand_in.requests)
    assert (len(stand_in.requests) == 1) == (system == "howlwriter_minimal")
    assert build_strong_prompt(CASES[case]) not in stand_in.requests[0].prompt


@pytest.mark.parametrize("system", ["raw_model", "howlwriter_full"])
def test_tokens_are_known_only_if_the_provider_reports_them(model, system):
    answers = {"writer": TEXT, "humanizer": TEXT, "final_reviewer": '{"meaning_preserved": true}'}

    stand_in = model(**answers)
    assert run(system, CASES["task"]).token_usage == {}

    stand_in = model(tokens=120, **answers)
    assert run(system, CASES["task"]).token_usage == {"total_tokens": 120 * len(stand_in.requests)}


def test_the_writer_gets_the_sources_as_they_are(model):
    """A source without an author once got the author "Author", and no source had its year."""
    stand_in = model(writer=TEXT)
    case = BenchmarkCase(id="sources", task=TASK, mode="academic", source_corpus=[
        {"title": "Tides", "authors": ["Lee, Ana"], "year": 2020, "snippet": "The Moon pulls on the sea."},
        {"title": "Tide tables", "year": 2021, "snippet": "High water comes twice a day."},
    ])

    run("howlwriter_minimal", case)

    prompt = stand_in.requests[0].prompt
    assert "(Lee, 2020)" in prompt and "Tide tables" in prompt and "2021" in prompt
    assert "Authors: No listed author" in prompt


@pytest.mark.parametrize("case", ["paper", "edit"])
def test_only_stages_that_were_timed_have_a_time(model, monkeypatch, case):
    """The report prints these seconds. They were once fixed shares of the total."""
    import howlwriter.academic.pipeline
    import howlwriter.pipeline.howl

    model()
    measured = SimpleNamespace(
        researcher_duration_seconds=1.5, writer_duration_seconds=12.25, humanizer_duration_seconds=None,
        meaning_reviewer_duration_seconds=0.0, to_dict=dict,
    )
    result = SimpleNamespace(
        final_document=SimpleNamespace(text=TEXT), report=measured, provenance=SimpleNamespace(calls=[]))
    monkeypatch.setattr(howlwriter.academic.pipeline, "run_academic_pipeline", lambda *a, **k: result)
    monkeypatch.setattr(howlwriter.pipeline.howl, "run_howl_pipeline", lambda *a, **k: result)

    output = run("howlwriter_full", CASES[case])

    assert output.stage_timings == {"research": 1.5, "draft": 12.25, "meaning_review": 0.0}


@every_system
def test_nothing_but_its_text_is_known_of_a_prepared_text(system):
    output = BaselineRunner(lambda name, prompt: f"Text for {name}.").systems[system](CASES["task"])

    assert (output.success, output.text) == (True, f"Text for {system}.")
    assert (output.model_calls, output.token_usage, output.stage_timings) == (None, {}, {})
