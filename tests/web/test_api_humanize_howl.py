"""Tests for web API humanize and howl endpoints."""

from fastapi.testclient import TestClient
import pytest

from howlwriter.web.app import create_app

client = TestClient(create_app(), base_url="http://127.0.0.1:8765")


def test_humanize_deterministic_endpoint():
    text = "We must delve into the tapestry of the problem."
    res = client.post(
        "/api/humanize",
        json={"text": text, "deterministic_only": True, "apply_safe_rewrites": True},
    )
    assert res.status_code == 200
    data = res.json()
    assert "transformed_text" in data
    assert "run_id" in data
    assert data["run_id"].startswith("hw-")
    assert data["meaning_preservation_status"] == "PASS"


def test_howl_deterministic_endpoint():
    text = (
        "# Section One\n\nContent for section one with some detailed words.\n\n"
        "## Section Two\n\nMore details."
    )
    res = client.post(
        "/api/howl",
        json={"text": text, "deterministic_only": True},
    )
    assert res.status_code == 200
    data = res.json()
    assert "final_text" in data
    assert "status" in data
    assert data["run_id"].startswith("hw-")


DRAFT = "The pilot runs for 90 days. It has a fixed price."
EDITED = """```yaml
resulting_text: |
  The pilot runs for 60 days. Its price is fixed.
changes_made:
  - Shortened the second sentence.
warnings:
  - The start date is missing.
```"""
REVIEWED = """verdict: FAIL
differences:
  - kind: FACT_CHANGED
    severity: error
    description: The length of the pilot changed from 90 to 60 days.
"""


@pytest.mark.parametrize("path", ["humanize", "howl"])
def test_what_the_models_found_reaches_the_page(model, path):
    model(humanizer=EDITED, final_reviewer=REVIEWED)

    data = client.post(f"/api/{path}", json={"text": DRAFT}).json()

    report = data if path == "humanize" else data["report"]
    assert data["status"] == "NEEDS_REVIEW"
    assert "The length of the pilot changed from 90 to 60 days." in report["meaning_findings"]
    assert report["warnings"] == ["The start date is missing."]
    assert report["meaning_reviewer_provider"] == "claude"


@pytest.mark.parametrize("path", ["humanize", "howl"])
def test_a_verdict_comes_with_the_summary_of_the_reviewer(model, path):
    model(humanizer=EDITED.replace("60", "90"),
          final_reviewer="verdict: PASS_WITH_WARNINGS\ndifferences: []\nrationale: It sounds firmer.")

    data = client.post(f"/api/{path}", json={"text": DRAFT}).json()

    report = data if path == "humanize" else data["report"]
    assert (data["status"], report["meaning_findings"]) == ("NEEDS_REVIEW", ["It sounds firmer."])


@pytest.mark.parametrize("path", ["humanize", "howl"])
def test_a_text_that_nobody_compared_is_not_ready(model, path):
    model(humanizer=EDITED.replace("60", "90"), without="final_reviewer")

    data = client.post(f"/api/{path}", json={"text": DRAFT}).json()

    report = data if path == "humanize" else data["report"]
    assert (data["status"], report["meaning_reviewer_provider"]) == ("NEEDS_REVIEW", None)


@pytest.mark.parametrize("path", ["humanize", "howl"])
def test_an_instruction_reaches_the_editor_and_the_reviewer(model, path):
    stand_in = model(humanizer=EDITED, final_reviewer="verdict: PASS")

    response = client.post(f"/api/{path}", json={"text": DRAFT, "instruction": " Shorten it to 9 words. "})

    assert response.status_code == 200
    assert stand_in.roles == ["humanizer", "final_reviewer"]
    assert all("Shorten it to 9 words." in str(vars(request)) for request in stand_in.requests)


@pytest.mark.parametrize("path", ["humanize", "howl"])
def test_an_instruction_needs_a_model(path):
    response = client.post(
        f"/api/{path}", json={"text": DRAFT, "instruction": "Shorten it.", "deterministic_only": True})

    assert response.status_code == 400
    assert "needs a model" in response.json()["detail"]


@pytest.mark.parametrize("path", ["humanize", "howl"])
def test_a_step_that_fails_says_why(model, path):
    """The page once showed only "Request failed with status 500"."""
    model()
    failed = client.post(f"/api/{path}", json={"text": DRAFT})
    too_long = client.post(f"/api/{path}", json={"text": "word " * 60_000})

    assert (failed.status_code, too_long.status_code) == (502, 400)
    assert "Provider timed out after 300s" in failed.json()["detail"]
    assert "exceeds safe single-pass limit" in too_long.json()["detail"]
