from pathlib import Path

import yaml


WORKFLOW_PATH = Path(__file__).resolve().parents[2] / ".github" / "workflows" / "ci.yml"


def test_ci_workflow_runs_on_all_pull_requests():
    workflow = yaml.safe_load(WORKFLOW_PATH.read_text(encoding="utf-8"))
    assert isinstance(workflow, dict)
    assert "on" in workflow

    triggers = workflow["on"]
    assert isinstance(triggers, dict)

    assert "pull_request" in triggers
    pr_trigger = triggers["pull_request"]
    assert pr_trigger is None or (isinstance(pr_trigger, dict) and "branches" not in pr_trigger)

    assert "push" in triggers
    assert isinstance(triggers["push"], dict)
    assert triggers["push"].get("branches") == ["main"]

    assert "workflow_dispatch" in triggers
    assert "workflow_call" in triggers
