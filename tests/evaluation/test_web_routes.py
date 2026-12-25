"""Unit tests for the evaluation Web API routes."""

from __future__ import annotations

import json

from fastapi.testclient import TestClient
import pytest

from howlwriter.web.app import create_app


def test_web_evaluation_cases_endpoint():
    app = create_app()
    client = TestClient(app, base_url="http://127.0.0.1:8765")

    res = client.get("/api/evaluation/cases")
    assert res.status_code == 200
    data = res.json()
    assert isinstance(data, list)
    assert len(data) >= 30
    assert any(c["id"] == "academic_privacy_001" for c in data)


def test_web_evaluation_runs_endpoint():
    app = create_app()
    client = TestClient(app, base_url="http://127.0.0.1:8765")

    res = client.get("/api/evaluation/runs")
    assert res.status_code == 200
    data = res.json()
    assert isinstance(data, list)


@pytest.mark.parametrize("stored, says", [
    ({"prepared_texts": True}, True), ({"prepared_texts": False}, False), ({}, None),
])
def test_a_stored_run_says_whether_a_model_wrote_its_texts(tmp_path, monkeypatch, stored, says):
    folder = tmp_path / "output" / "evaluation"
    folder.mkdir(parents=True)
    (folder / "benchmark-results.json").write_text(json.dumps({"run_id": "r", "summary": {}, **stored}))
    monkeypatch.chdir(tmp_path)

    [run] = TestClient(create_app(), base_url="http://127.0.0.1:8765").get("/api/evaluation/runs").json()

    assert run["prepared_texts"] is says
