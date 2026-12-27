"""Tests for web API academic pipeline and background jobs."""

import time
import pytest
from fastapi.testclient import TestClient
from howlwriter.academic.spec import SourceRequirements
from howlwriter.web.app import create_app
from howlwriter.web.models import SourceRequirementsDto
from howlwriter.web.routes import academic

client = TestClient(create_app(), base_url="http://127.0.0.1:8765")


def test_validate_spec_endpoint():
    spec_data = {
        "title": "Quantum Error Correction",
        "topic": "Overview of surface codes and syndrome measurement",
        "target_words": 1500,
        "word_tolerance_percent": 10.0,
        "citation_style": "apa7",
        "source_requirements": {
            "minimum_sources": 3,
            "prefer_primary_sources": True,
            "scholarly_or_authoritative": True,
            "allowed_types": [],
        },
        "requirements": ["Explain syndrome measurement", "Discuss physical vs logical qubits"],
        "outline": ["Introduction", "Surface Codes", "Syndrome Extraction", "Conclusion"],
    }

    res = client.post("/api/academic/validate", json={"spec": spec_data})
    assert res.status_code == 200
    data = res.json()
    assert data["valid"] is True
    assert len(data["errors"]) == 0
    assert "yaml_preview" in data
    assert "Quantum Error Correction" in data["yaml_preview"]


@pytest.mark.parametrize("more", [
    {"length_constraints": {"max_words": 500}}, {"source_requirements": {"minimum": 2}},
])
@pytest.mark.parametrize("action", ["validate", "generate"])
def test_a_part_of_an_assignment_that_would_not_be_followed_is_refused(action, more):
    res = client.post(f"/api/academic/{action}", json={"spec": {"topic": "Tides", **more}})

    [problem] = res.json()["detail"]
    assert (res.status_code, problem["type"]) == (422, "extra_forbidden")
    assert problem["loc"][2] in more


@pytest.mark.parametrize("rule, problem", [
    ("At least 3000 words", "its length is set to 500 words"),
    ("Use no more than two sources", "at least 3 sources and allows at most 2"),
])
def test_an_assignment_that_excludes_every_paper_is_refused_before_a_job_starts(rule, problem):
    spec = {"topic": "Tides", "target_words": 500, "requirements": [rule],
            "source_requirements": {"minimum_sources": 3}}

    checked = client.post("/api/academic/validate", json={"spec": spec}).json()
    refused = client.post("/api/academic/generate", json={"spec": spec})

    assert not checked["valid"] and problem in checked["errors"][0] and rule in checked["errors"][0]
    assert refused.status_code == 400 and problem in refused.json()["detail"]


def generated_paper() -> dict:
    """The result of a job in deterministic mode, for test speed & isolation."""
    spec_data = {
        "title": "Test Paper Spec",
        "topic": "Test academic workflow through background job",
        "target_words": 500,
        "word_tolerance_percent": 10.0,
        "citation_style": "apa7",
        "source_requirements": {
            "minimum_sources": 1,
            "prefer_primary_sources": True,
            "scholarly_or_authoritative": True,
            "allowed_types": [],
        },
        "requirements": ["Discuss academic workflow", "Do not use Wikipedia"],
        "outline": ["Section 1", "Section 2"],
    }
    res = client.post(
        "/api/academic/generate",
        json={"spec": spec_data, "deterministic_only": True},
    )
    assert res.status_code == 200
    job_info = res.json()
    job_id = job_info["job_id"]
    assert job_id.startswith("job-")

    # Poll status until complete
    max_wait = 25
    start = time.time()
    while time.time() - start < max_wait:
        res_poll = client.get(f"/api/jobs/{job_id}")
        assert res_poll.status_code == 200
        poll_data = res_poll.json()
        if poll_data["status"] == "COMPLETED":
            assert poll_data["result"] is not None
            return poll_data["result"]
        elif poll_data["status"] == "FAILED":
            pytest.fail(f"Job failed: {poll_data.get('error_message')}")
        time.sleep(0.2)
    pytest.fail(f"Job not finished after {max_wait} seconds")


def test_a_request_asks_for_the_same_sources_as_an_assignment_that_says_nothing():
    assert SourceRequirementsDto().model_dump().items() <= SourceRequirements().to_dict().items()


def test_generate_paper_job_lifecycle():
    result = generated_paper()

    assert len(result["paper_text"]) > 0
    assert result["run_id"].startswith("hw-")
    assert len(result["sources"]) > 0


def test_the_page_gets_the_reasons_of_the_report_and_what_else_is_worth_knowing(monkeypatch):
    """The page made its own list, which missed most of what can hold a paper back."""
    run = academic.run_academic_pipeline
    warning = "S001 quotes the standard the wrong way round."
    reports = []

    def with_warnings(**options):
        result = run(**options)
        result.report.warnings = [warning]
        reports.append(result.report)
        return result

    monkeypatch.setattr(academic, "run_academic_pipeline", with_warnings)

    result = generated_paper()

    listed = result["review_reasons"]
    assert result["status"] == "NEEDS_REVIEW"
    assert [vars(reason) for reason in reports[0].reasons] == [
        reason for reason in listed if reason["severity"] != "info"] != []
    notes = {note["title"]: note["findings"] for note in listed if note["severity"] == "info"}
    assert notes["Warnings from the run"] == [warning]
    assert notes["HowlWriter does not check these rules of the assignment, or only in part"] == [
        "Do not use Wikipedia"]
