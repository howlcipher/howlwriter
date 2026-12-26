"""Tests for web API academic pipeline and background jobs."""

import time
import pytest
from fastapi.testclient import TestClient
from howlwriter.web.app import create_app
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
        "requirements": ["Requirement 1"],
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


def test_generate_paper_job_lifecycle():
    result = generated_paper()

    assert len(result["paper_text"]) > 0
    assert result["run_id"].startswith("hw-")
    assert len(result["sources"]) > 0


def test_warnings_of_the_run_are_among_the_review_reasons(monkeypatch):
    """What the writer warned of was lost, and a source with a warning was never listed."""
    run = academic.run_academic_pipeline

    def with_warnings(**options):
        result = run(**options)
        result.report.warnings = ["S001 quotes the standard the wrong way round."]
        result.report.source_integrity_status, result.report.source_integrity_warnings = "NEEDS_REVIEW", 2
        return result

    monkeypatch.setattr(academic, "run_academic_pipeline", with_warnings)

    reasons = {reason["title"]: reason["explanation"] for reason in generated_paper()["review_reasons"]}

    assert reasons["Warning from the run"] == "S001 quotes the standard the wrong way round."
    assert "Source Integrity Warnings (2 notices)" in reasons
