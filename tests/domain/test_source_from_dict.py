"""Sources that people write by hand: gaps and slips must not end a command with a traceback."""

from datetime import date

import pytest

from howlwriter.citations.styles import CitationStyle, get_formatter
from howlwriter.domain.source import source_from_dict


@pytest.mark.parametrize(
    ("entry", "field", "expected"),
    [
        ({"title": None}, "title", ""),
        ({"title": 1984}, "title", "1984"),
        ({"authors": "Ada Quill"}, "authors", ["Ada Quill"]),
        ({"authors": ["Ada Quill", None, ""]}, "authors", ["Ada Quill"]),
        ({"authors": None}, "authors", []),
        ({"container_title": 5}, "container_title", "5"),
        ({"publication_date": ""}, "publication_date", None),
        ({"publication_date": None}, "publication_date", None),
        ({"publication_date": 2020}, "publication_date", date(2020, 1, 1)),
        ({"publication_date": "2020"}, "publication_date", date(2020, 1, 1)),
        ({"publication_date": "2020-05"}, "publication_date", date(2020, 5, 1)),
        ({"access_date": "2020-05-04"}, "access_date", date(2020, 5, 4)),
        ({"id": 7}, "id", "7"),
    ],
)
def test_gaps_and_slips_are_read_as_they_are_meant(entry, field, expected):
    source = source_from_dict({"id": "S001", "title": "Tides", "authors": ["Bo Baker"], **entry})

    assert getattr(source, field) == expected
    for style in CitationStyle:
        assert get_formatter(style).reference_page([source]).text


def test_a_source_without_an_id_is_named():
    with pytest.raises(ValueError, match="no id: Tides"):
        source_from_dict({"title": "Tides"})


@pytest.mark.parametrize("day", ["2020-13", "May 2020", "20"])
def test_a_date_that_cannot_be_read_is_refused(day):
    with pytest.raises(ValueError):
        source_from_dict({"id": "S001", "title": "Tides", "publication_date": day})
