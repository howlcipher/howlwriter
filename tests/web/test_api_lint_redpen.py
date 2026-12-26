"""Tests for web API lint and redpen endpoints."""

from fastapi.testclient import TestClient
import pytest

from howlwriter.cli.main import main
from howlwriter.web.app import create_app

client = TestClient(create_app(), base_url="http://127.0.0.1:8765")


def test_lint_endpoint():
    text = "In conclusion, it is important to delve into the tapestry of the ecosystem."
    res = client.post("/api/lint", json={"text": text, "title": "Draft"})
    assert res.status_code == 200
    data = res.json()
    assert data["total_count"] > 0
    rule_codes = [m["rule_code"] for m in data["matches"]]
    assert any(
        "BANNED" in code or "CLICHE" in code or "RHETORICAL" in code
        for code in rule_codes
    )


@pytest.mark.parametrize("text, reason", [
    ("The rollout went well. The new cache cut the costs by 40 percent.", "without a hedge or a source"),
    ("In conclusion, the rollout went well.", "Generic filler phrase"),
])
def test_red_pen_finds_what_the_command_line_finds(tmp_path, capsys, text, reason):
    """A finding once crashed the page, and claims without a source were never looked for."""
    data = client.post("/api/redpen", json={"text": text}).json()
    piped = client.post("/api/howl", json={"text": text, "deterministic_only": True}).json()
    draft = tmp_path / "draft.md"
    draft.write_text(text, encoding="utf-8")
    main(["red-pen", str(draft)])
    printed = capsys.readouterr().out

    assert reason in data["findings"][0]["reason"]
    assert data["total_count"] == len(data["findings"]) == printed.count("Reason:")
    assert all(finding["quoted_text"] in printed for finding in data["findings"])
    assert piped["red_pen_findings"] == data["findings"]
