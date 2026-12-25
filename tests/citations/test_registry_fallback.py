"""The Crossref then DataCite order, where test_datacite.py does not reach."""

from __future__ import annotations

from datetime import date
import socket

import httpx
import pytest

from howlwriter.citations.verification import (
    CanonicalAuthor,
    CanonicalRecord,
    datacite_attributes_to_record,
    registry_providers,
    verify_citation,
    verify_sources,
)
from howlwriter.domain.source import Source
from howlwriter.research.integrity import SourceIntegrityVerifier

SOURCE = Source(id="S1", title="Tide tables", authors=["Treat, Jonas"], doi="10.5281/tides.1")


@pytest.fixture(autouse=True)
def public_dns(monkeypatch):
    public = [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("93.184.215.14", 443))]
    monkeypatch.setattr(socket, "getaddrinfo", lambda *_, **__: public)


def _verifier(crossref: int, datacite: int, attributes=None) -> SourceIntegrityVerifier:
    def answer(request: httpx.Request) -> httpx.Response:
        if request.url.host == "api.crossref.org":
            return httpx.Response(crossref, text="no")
        return httpx.Response(datacite, json={"data": {"attributes": attributes}})

    return SourceIntegrityVerifier(mock_transport=httpx.MockTransport(answer))


@pytest.mark.parametrize(("status", "access"), [(503, "UNKNOWN"), (400, "BROKEN")])
def test_a_crossref_failure_keeps_its_status_when_datacite_has_nothing(status, access):
    finding = _verifier(status, 404).verify_source(SOURCE)

    assert (finding.access_status, finding.severity, finding.http_status) == (access, "WARNING", status)
    assert "DataCite" in " ".join(finding.diagnostics)


@pytest.mark.parametrize("attributes", [{"titles": "Tide tables"}, {"titles": [{"title": 7}]}])
def test_a_datacite_record_without_a_usable_title_is_a_warning(attributes):
    finding = _verifier(404, 200, attributes).verify_source(SOURCE)

    assert (finding.access_status, finding.severity) == ("VALID", "WARNING")
    assert finding.retrieved_title == ""


def test_a_recorded_answer_from_elsewhere_does_not_silence_datacite():
    """Only Crossref having a record makes DataCite unnecessary."""
    class Recorded:
        name = "records.json"

        def fetch(self, source):
            return CanonicalRecord(provider=self.name, title=source.title)

    providers = [Recorded(), *registry_providers(_verifier(404, 200, {"publicationYear": 2016}))]
    [result] = verify_sources([SOURCE], providers)

    assert [record.provider for record in result.records] == ["records.json", "datacite"]


def test_a_withdrawn_date_marks_the_record():
    record = datacite_attributes_to_record({"dates": [{"date": "2020-01-02", "dateType": "Withdrawn"}]})

    assert (record.status, record.dates) == ("withdrawn", {"withdrawn": "2020-01-02"})


def test_names_in_another_script_cannot_vouch_over_a_record_that_disagrees():
    """A higher-authority record that cannot be compared must not read as agreeing."""
    source = Source(id="S1", title="Tide tables", authors=["Ivanov, Pyotr"], doi="10.5281/tides.1",
                    publication_date=date(2016, 1, 1))
    publisher = CanonicalRecord(provider="publisher", authority="publisher", title="Tide tables", year=2016,
                                authors=[CanonicalAuthor(family="Иванов", given="Пётр")])
    registry = CanonicalRecord(provider="crossref", title="Tide tables", year=2016,
                               authors=[CanonicalAuthor(family="Gadd", given="Lena")])

    result = verify_citation(source, [publisher, registry])

    assert result.state.value == "MISMATCH"
    assert {"CITATION_AUTHOR_MISMATCH", "CITATION_AUTHOR_SCRIPT"} <= {f.code for f in result.findings}
