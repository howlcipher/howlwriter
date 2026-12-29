"""A prompt gets the passages of long sources that fit the assignment, and the report says so."""

from datetime import date

import pytest
from howlplane.control_plane.agent_execution import FakeAgentBackend

from howlwriter.academic.passages import ROOM, fit_sources
from howlwriter.academic.spec import AssignmentSpec
from howlwriter.academic.writer import ModelAcademicWriter
from howlwriter.domain.source import Source

_FILL = "\n\n".join(f"Paragraph {n} describes the registration of ordinary parameters by the authors. " * 6
                    for n in range(600))
_WANTED = "Refresh tokens for public clients are bound to the sender or rotated at every use. " * 5


def _source(sid, text):
    return Source(id=sid, title=f"Standard {sid}", authors=["Harbour, Ann"], publication_date=date(2024, 1, 1),
                  retrieved_text=text)


def test_short_sources_are_given_as_they_are():
    sources = [_source("S001", "One short text."), _source("S002", None)]
    assert fit_sources(sources, "anything") == (sources, [])


def test_the_passage_about_the_assignment_is_kept_and_what_is_missing_is_marked():
    long = f"This abstract says what the standard is. {'It is general. ' * 30}\n\n{_FILL}\n\n{_WANTED}\n\n{_FILL}"
    short = _source("S002", "A short text stays whole.")
    (first, second), shortened = fit_sources([_source("S001", long), short], "How are refresh tokens rotated?")
    assert shortened == ["S001"] and second is short
    assert first.retrieved_text.startswith("This abstract") and _WANTED.strip() in first.retrieved_text
    assert "[...]" in first.retrieved_text
    assert len(first.retrieved_text.encode()) <= ROOM


@pytest.mark.parametrize("text", ["word " * 60_000, "x" * 300_000, "é. " * 100_000, "line\n" * 60_000])
def test_a_text_without_paragraphs_is_shortened_too(text):
    (source,), shortened = fit_sources([_source("S001", text)], "word")
    assert shortened == ["S001"]
    assert ROOM / 2 < len(source.retrieved_text.encode()) <= ROOM


def test_a_paper_from_long_sources_fits_into_one_argument_and_says_what_was_left_out():
    backend = FakeAgentBackend(agent_id="fake", default_stdout=(
        "```yaml\nbody_markdown: |\n  # Tokens\n\n  Text (Harbour, 2024).\nclaims_made: []\nwarnings: []\n```"))
    sources = [_source(f"S00{n}", _FILL) for n in (1, 2, 3)]
    result = ModelAcademicWriter().draft_paper(
        AssignmentSpec(title="Tokens", topic="Refresh tokens", target_words=100), sources, custom_backend=backend)
    assert len(backend.executed_calls[-1]["prompt"].encode()) < 128 * 1024
    assert any("S001, S002, S003" in warning for warning in result.warnings)
    assert all(source.retrieved_text == _FILL for source in sources)
