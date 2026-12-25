"""DOIs that DataCite registers: data sets, software, arXiv papers.

Crossref answers 404 for them, which used to read as "likely fabricated". The answers below have
the shape of https://api.datacite.org/dois/<doi>, with invented works. A few more agencies
register DOIs, for example JaLC in Japan. https://doi.org/doiRA/<doi> names the agency of a DOI
or says that the DOI does not exist, and nothing else settles that a DOI was made up.
"""

from __future__ import annotations

import json
import socket
from pathlib import Path

import httpx
import pytest

from howlwriter.cli.main import main
from howlwriter.research.integrity import SourceIntegrityVerifier

CROSSREF = "https://api.crossref.org/works/"
DATACITE = "https://api.datacite.org/dois/"
AGENCY = "https://doi.org/doiRA/"
DOI = "10.5281/harbour.77"
PERSON = {"name": "Treat, Jonas", "nameType": "Personal", "givenName": "Jonas", "familyName": "Treat"}
WORK = {
    "doi": DOI,
    "titles": [{"title": "Tide gauge readings 2010 to 2015"}],
    "creators": [PERSON],
    "publisher": "Open Coast Repository",
    "publicationYear": 2016,
    "dates": [{"date": "2016-08-03", "dateType": "Issued"}],
    "url": "https://www.example.org/records/77",
}
SOURCE = {
    "id": "S1",
    "title": "Tide gauge readings 2010 to 2015",
    "authors": ["Treat, Jonas"],
    "publication_date": "2016-08-03",
    "doi": DOI,
    "source_type": "dataset",
}


class Registries:
    """Answers for both registries and for doi.org, and the requests that reached them."""

    def __init__(self) -> None:
        self.crossref: dict = {}
        self.datacite: dict = {DOI.lower(): WORK}
        self.agencies: dict[str, str] = {}
        self.down: dict[str, int] = {}
        self.asked: list[str] = []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        self.asked.append(url)
        for name, base in (("crossref", CROSSREF), ("datacite", DATACITE)):
            if url.startswith(base):
                if name in self.down:
                    return httpx.Response(self.down[name], text="busy")
                work = getattr(self, name).get(httpx.URL(url).path.split("/", 2)[2].lower())
                if work is None:
                    return httpx.Response(404, json={"errors": [{"status": "404"}]})
                found = {"message": work} if name == "crossref" else {"data": {"id": DOI, "attributes": work}}
                return httpx.Response(200, json=found)
        if url.startswith(AGENCY):
            if "doi.org" in self.down:
                return httpx.Response(self.down["doi.org"], text="busy")
            doi = httpx.URL(url).path.split("/", 2)[2]
            agency = self.agencies.get(doi.lower())
            answer = {"RA": agency} if agency else {"status": "DOI does not exist"}
            return httpx.Response(200, json=[{"DOI": doi, **answer}])
        return httpx.Response(200, text="ok")

    @property
    def names(self) -> list[str]:
        return [url.split("/")[2].removeprefix("api.") for url in self.asked]


@pytest.fixture
def registries(monkeypatch):
    answers = Registries()
    monkeypatch.setattr(
        SourceIntegrityVerifier,
        "_build_client",
        lambda self: httpx.Client(transport=httpx.MockTransport(answers), follow_redirects=False),
    )
    # The address check before a request looks the name up, which needs a network.
    public = [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("93.184.215.14", 443))]
    monkeypatch.setattr(socket, "getaddrinfo", lambda *_, **__: public)
    return answers


@pytest.fixture
def verify(registries, tmp_path, capsys):
    """Run `howlwriter citations verify` on one source and return the exit code and its result."""

    def run(*flags, **changes):
        path = tmp_path / "sources.json"
        path.write_text(json.dumps([{**SOURCE, **changes}]), encoding="utf-8")
        code = main(["citations", "verify", str(path), "--json", *flags])
        [result] = json.loads(capsys.readouterr().out)["citations"]
        return code, result

    return run


@pytest.fixture
def check(registries, tmp_path, capsys):
    """The same for `howlwriter sources verify`, which checks that the source exists."""

    def run(**changes):
        path = tmp_path / "sources.json"
        path.write_text(json.dumps([{**SOURCE, **changes}]), encoding="utf-8")
        main(["sources", "verify", str(path), "--json"])
        [finding] = json.loads(capsys.readouterr().out)["findings"]
        return finding

    return run


def test_a_datacite_doi_is_compared_with_its_record(verify, registries):
    code, result = verify()

    assert (code, result["state"]) == (0, "VERIFIED")
    assert registries.names == ["crossref.org", "datacite.org"]
    assert result["resolved"]["authors"]["provider"] == "datacite"


def test_datacite_is_not_asked_about_a_doi_that_crossref_knows(verify, registries):
    registries.crossref[DOI] = {
        "title": ["Tide gauge readings 2010 to 2015"],
        "author": [{"family": "Treat", "given": "Jonas"}],
        "issued": {"date-parts": [[2016]]},
        "DOI": DOI,
    }

    assert verify()[0] == 0
    assert registries.names == ["crossref.org"]


def test_offline_asks_nobody(verify, registries):
    code, result = verify("--offline")

    assert (code, result["state"]) == (3, "UNVERIFIABLE")
    assert registries.asked == []


@pytest.mark.parametrize(
    ("changes", "finding"),
    [
        ({"publication_date": "2014-01-01"}, "CITATION_YEAR_MISMATCH"),
        ({"authors": ["Gadd, Lena"]}, "CITATION_AUTHOR_MISMATCH"),
        ({"title": "Fog signals explained"}, "CITATION_TITLE_MISMATCH"),
    ],
)
def test_a_citation_that_datacite_contradicts_is_a_mismatch(verify, changes, finding):
    code, result = verify(**changes)

    assert (code, result["state"]) == (3, "MISMATCH")
    assert finding in [item["code"] for item in result["findings"]]


def test_a_doi_in_neither_registry_stays_unverifiable(verify, registries):
    code, result = verify(doi="10.5281/nothing.1")

    assert (code, result["state"]) == (3, "UNVERIFIABLE")
    assert registries.names == ["crossref.org", "datacite.org"]


@pytest.mark.parametrize("status", [429, 503])
def test_an_outage_of_datacite_is_reported_as_one(verify, registries, status):
    registries.down["datacite"] = status

    code, result = verify()

    assert (code, result["state"]) == (3, "UNVERIFIABLE")
    assert "datacite" in json.dumps(result["findings"]).lower()


def test_datacite_can_answer_while_crossref_is_down(verify, registries):
    registries.down["crossref"] = 503

    assert verify()[0] == 0


def test_an_outage_of_crossref_is_not_hidden_by_a_404_from_datacite(verify, registries):
    registries.down["crossref"] = 503

    code, result = verify(doi="10.1000/known.to.crossref")

    assert (code, result["state"]) == (3, "UNVERIFIABLE")
    assert "crossref" in json.dumps(result["findings"]).lower()


@pytest.mark.parametrize(
    ("creators", "authors"),
    [
        ([{"name": "National Harbour Agency", "nameType": "Organizational"}], ["National Harbour Agency"]),
        ([{"name": "Treat, Jonas", "givenName": "Jonas", "familyName": "Treat"}], ["Jonas Treat"]),
        ([{"name": "Treat, Jonas"}], ["Treat, Jonas"]),
        ([PERSON, {"name": "Harbour Data Group"}], ["Jonas Treat", "Harbour Data Group"]),
    ],
    ids=["organisation", "without-a-type", "name-only", "person-and-group"],
)
def test_creators_are_read_as_people_or_organisations(verify, registries, creators, authors):
    registries.datacite[DOI] = {**WORK, "creators": creators}

    assert verify(authors=authors)[1]["state"] == "VERIFIED"


def test_the_main_title_counts(verify, registries):
    registries.datacite[DOI] = {
        **WORK,
        "titles": [{"title": "Lecturas de mareas", "titleType": "TranslatedTitle"}, *WORK["titles"]],
    }

    assert verify()[1]["state"] == "VERIFIED"


@pytest.mark.parametrize(
    "attributes",
    [
        {"doi": DOI},
        {"titles": None, "creators": None, "publicationYear": None},
        {"titles": [{}], "creators": [{}, {"name": ""}], "publicationYear": "2016"},
    ],
)
def test_a_thin_record_confirms_nothing_and_breaks_nothing(verify, registries, attributes):
    registries.datacite[DOI] = attributes

    code, result = verify()

    assert code == 3
    assert result["state"] in ("NEEDS_REVIEW", "UNVERIFIABLE")


@pytest.mark.parametrize("body", ["not json", "[]", '{"data": null}', '{"data": {"attributes": []}}'])
def test_an_answer_that_is_no_record_counts_as_an_outage(verify, registries, monkeypatch, body):
    answer = registries.__class__.__call__

    def broken(self, request):
        found = answer(self, request)
        return httpx.Response(200, text=body) if str(request.url).startswith(DATACITE) else found

    monkeypatch.setattr(Registries, "__call__", broken)

    code, result = verify()

    assert (code, result["state"]) == (3, "UNVERIFIABLE")
    assert "datacite" in json.dumps(result["findings"]).lower()


@pytest.mark.parametrize("doi", [DOI, f"https://doi.org/{DOI}", f"doi:{DOI}"])
def test_every_way_to_write_the_doi_asks_for_the_same_record(verify, registries, doi):
    assert verify(doi=doi)[0] == 0
    assert registries.asked == [CROSSREF + DOI, DATACITE + DOI]


def test_a_string_that_is_no_doi_reaches_neither_registry(verify, registries):
    verify(doi="10.5281/a/../b?x=1")

    assert registries.asked == []


FRENCH = {"title": "Relevés des marégraphes", "lang": "fr"}
ENGLISH = {"title": "Tide gauge readings 2010 to 2015", "lang": "en"}
SUBTITLE = "A survey of tide gauge records from 1900 to 2015"


@pytest.mark.parametrize(
    ("titles", "cited"),
    [
        ([FRENCH, ENGLISH], "Tide gauge readings 2010 to 2015"),
        ([FRENCH, {**ENGLISH, "titleType": "TranslatedTitle"}], "Tide gauge readings 2010 to 2015"),
        ([FRENCH, {**ENGLISH, "titleType": "TranslatedTitle"}], "Relevés des marégraphes"),
        ([ENGLISH, {"title": "TG-15", "titleType": "AlternativeTitle"}], "TG-15"),
        ([{"title": "Coastal change"}, {"title": SUBTITLE, "titleType": "Subtitle"}], "Coastal change"),
        (
            [{"title": "Coastal change"}, {"title": SUBTITLE, "titleType": "Subtitle"}],
            f"Coastal change: {SUBTITLE}",
        ),
    ],
)
def test_every_title_of_the_record_counts(verify, check, registries, titles, cited):
    registries.datacite[DOI] = {**WORK, "titles": titles}

    assert verify(title=cited)[1]["state"] == "VERIFIED"
    assert (check(title=cited)["metadata_status"], check(title=cited)["severity"]) == ("MATCH", "PASS")


@pytest.mark.parametrize("titles", [[FRENCH, ENGLISH], [ENGLISH, {**FRENCH, "titleType": "Other"}]])
def test_a_title_that_matches_none_of_them_is_a_mismatch(verify, check, registries, titles):
    registries.datacite[DOI] = {**WORK, "titles": titles}
    other = "Modern farming in the highlands"

    assert verify(title=other)[1]["state"] == "MISMATCH"
    assert check(title=other)["severity"] == "BLOCKING"


@pytest.mark.parametrize("cited", ["Coastal change", f"Coastal change: {SUBTITLE}"])
def test_a_subtitle_in_crossref_belongs_to_the_title(verify, check, registries, cited):
    registries.crossref[DOI] = {
        "title": ["Coastal change"],
        "subtitle": [SUBTITLE],
        "author": [{"family": "Treat", "given": "Jonas"}],
        "issued": {"date-parts": [[2016]]},
        "DOI": DOI,
    }

    assert verify(title=cited)[1]["state"] == "VERIFIED"
    assert check(title=cited)["severity"] == "PASS"


@pytest.mark.parametrize("titles", [[], None, [{**FRENCH, "titleType": "TranslatedTitle"}]])
def test_a_title_that_the_record_does_not_state_was_not_verified(verify, registries, titles):
    registries.datacite[DOI] = {**WORK, "titles": titles}

    code, result = verify(title="Modern farming in the highlands")

    assert (code, result["state"]) == (3, "NEEDS_REVIEW")
    assert "title" in " ".join(finding["message"] for finding in result["findings"])


def test_a_crossref_record_without_a_title_does_not_verify_one_either(verify, registries):
    registries.crossref[DOI] = {
        "title": [],
        "author": [{"family": "Treat", "given": "Jonas"}],
        "issued": {"date-parts": [[2016]]},
        "DOI": DOI,
    }

    assert verify(title="Modern farming in the highlands")[1]["state"] == "NEEDS_REVIEW"


IVANOV = {"name": "Иванов, Пётр", "familyName": "Иванов", "givenName": "Пётр"}
WANG = {"name": "王, 伟", "familyName": "王", "givenName": "伟"}


@pytest.mark.parametrize(
    ("creator", "cited", "state"),
    [
        (IVANOV, "Иванов, Пётр", "VERIFIED"),
        (IVANOV, "Иванов, П.", "VERIFIED"),
        (IVANOV, "Смирнова, Анна", "MISMATCH"),
        (IVANOV, "Иванов, Анна", "MISMATCH"),
        (WANG, "王, 伟", "VERIFIED"),
        (WANG, "李, 娜", "MISMATCH"),
        (WANG, "王伟", "VERIFIED"),  # written in one piece, as is usual
        (WANG, "李娜", "MISMATCH"),
        # A name and its transliteration cannot be compared, so a person has to.
        (IVANOV, "Ivanov, Pyotr", "NEEDS_REVIEW"),
        (PERSON, "Трит, Йонас", "NEEDS_REVIEW"),
        ({"name": "Müller, Jörg", "familyName": "Müller", "givenName": "Jörg"}, "Muller, Jorg", "VERIFIED"),
        ({"name": "Sørås, Øystein", "familyName": "Sørås", "givenName": "Øystein"}, "Soras, Oystein", "VERIFIED"),
        ({"name": "Weiß, Łucja", "familyName": "Weiß", "givenName": "Łucja"}, "Weiss, L.", "VERIFIED"),
        ({"name": "Sørås, Øystein", "familyName": "Sørås", "givenName": "Øystein"}, "Saras, Oystein", "MISMATCH"),
    ],
)
def test_authors_in_every_script_are_compared(verify, registries, creator, cited, state):
    registries.datacite[DOI] = {**WORK, "creators": [creator]}

    assert verify(authors=[cited])[1]["state"] == state


@pytest.mark.parametrize(
    ("cited", "recorded", "state"),
    [
        ("9.9", "1.2", "MISMATCH"),
        ("1.2", "1.2", "VERIFIED"),
        ("v1.2", "1.2", "VERIFIED"),
        ("1.2", "Version 1.2", "VERIFIED"),
        ("1.2", None, "VERIFIED"),
        (None, "1.2", "VERIFIED"),
    ],
)
def test_a_version_is_compared_when_both_sides_state_one(verify, registries, cited, recorded, state):
    registries.datacite[DOI] = {**WORK, "version": recorded}

    code, result = verify(**({"freshness": {"source_version": cited}} if cited else {}))

    assert result["state"] == state
    codes = [finding["code"] for finding in result["findings"]]
    assert ("CITATION_EDITION_MISMATCH" in codes) == (state == "MISMATCH")


def test_offline_makes_no_request_even_for_a_link_check(registries, tmp_path, capsys):
    path = tmp_path / "sources.json"
    path.write_text(json.dumps([SOURCE]), encoding="utf-8")

    with pytest.raises(SystemExit) as stopped:
        main(["citations", "verify", str(path), "--offline", "--check-links"])

    assert stopped.value.code == 1 and "--check-links" in capsys.readouterr().err
    assert registries.asked == []


def test_an_existing_datacite_doi_passes_the_source_check(check, registries):
    finding = check()

    assert (finding["access_status"], finding["severity"]) == ("VALID", "PASS")
    assert finding["metadata_status"] == "MATCH"
    assert "DataCite" in " ".join(finding["diagnostics"])
    assert registries.names == ["crossref.org", "datacite.org"]


def test_a_datacite_doi_of_another_work_blocks(check):
    finding = check(title="Modern farming in the highlands")

    assert (finding["metadata_status"], finding["severity"]) == ("MISMATCH", "BLOCKING")


def test_a_doi_in_neither_registry_blocks_and_names_both(check):
    finding = check(doi="10.5281/nothing.1")
    said = " ".join(finding["diagnostics"])

    assert (finding["access_status"], finding["severity"]) == ("BROKEN", "BLOCKING")
    assert finding["http_status"] == 404
    assert "Crossref" in said and "DataCite" in said


def test_a_doi_that_does_not_exist_is_called_fabricated(check, registries):
    finding = check(doi="10.5281/nothing.1")

    assert "fabricated" in " ".join(finding["diagnostics"])
    assert registries.names == ["crossref.org", "datacite.org", "doi.org"]


def test_a_doi_of_another_agency_is_not_called_fabricated(check, registries):
    registries.agencies["10.11484/harbour.5"] = "JaLC"

    finding = check(doi="10.11484/harbour.5")
    said = " ".join(finding["diagnostics"])

    assert (finding["access_status"], finding["metadata_status"]) == ("VALID", "UNKNOWN")
    assert finding["severity"] == "WARNING"
    assert "JaLC" in said and "fabricated" not in said


@pytest.mark.parametrize("answer", [429, 503, "not json", "[]", "{}", '[{"DOI": "10.1/x"}]'])
def test_nothing_is_called_fabricated_while_doi_org_gives_no_answer(
    check, registries, monkeypatch, answer
):
    usual = Registries.__call__

    def broken(self, request):
        if not str(request.url).startswith(AGENCY):
            return usual(self, request)
        return httpx.Response(200, text=answer) if isinstance(answer, str) else httpx.Response(answer)

    monkeypatch.setattr(Registries, "__call__", broken)

    finding = check(doi="10.5281/nothing.1")

    assert (finding["access_status"], finding["severity"]) == ("UNKNOWN", "WARNING")
    said = " ".join(finding["diagnostics"])
    assert "doi.org" in said and "fabricated" not in said


@pytest.mark.parametrize("status", [429, 503])
def test_a_source_is_not_called_fabricated_while_datacite_is_down(check, registries, status):
    registries.down["datacite"] = status

    finding = check()

    assert (finding["access_status"], finding["severity"]) == ("UNKNOWN", "WARNING")
    assert "DataCite" in " ".join(finding["diagnostics"])
    assert "fabricated" not in " ".join(finding["diagnostics"])


@pytest.mark.parametrize("command", ["citations verify", "assignment check"])
def test_the_help_names_both_registries_for_offline(capsys, command):
    with pytest.raises(SystemExit):
        main([*command.split(), "--help"])

    said = " ".join(capsys.readouterr().out.split())
    assert "Crossref" in said and "DataCite" in said


def test_the_paper_pipeline_and_the_assignment_check_ask_the_same_registries():
    """One place decides which registries are asked."""
    root = Path(main.__code__.co_filename).parents[1]
    users = [
        path.relative_to(root).as_posix()
        for path in sorted(root.rglob("*.py"))
        if "CrossrefProvider(" in path.read_text(encoding="utf-8")
    ]

    assert users == ["citations/verification.py"]
