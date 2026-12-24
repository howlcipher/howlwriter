"""Tests for the pinned HowlProof CI contract job and fail-closed executable guard."""

from __future__ import annotations

import os
import re
import subprocess
import sys
from pathlib import Path

import pytest
import yaml

from tests.linkedin.test_howlproof_contract import (
    REQUIRE_HOWLPROOF_ENV,
    require_howlproof_executable,
)

REPO_ROOT = Path(__file__).resolve().parents[2]
CI_WORKFLOW = REPO_ROOT / ".github" / "workflows" / "ci.yml"
EXPECTED_CHECKOUT_ACTION = "actions/checkout@3d3c42e5aac5ba805825da76410c181273ba90b1"
EXPECTED_SETUP_PYTHON_ACTION = "actions/setup-python@6d4fd22b20465ccc0f7354476588e8df7c9ca0e0"
SHA40_RE = re.compile(r"^[0-9a-f]{40}$")


def _load_howlproof_job() -> dict:
    workflow = yaml.safe_load(CI_WORKFLOW.read_text(encoding="utf-8"))
    assert isinstance(workflow, dict)
    jobs = workflow.get("jobs")
    assert isinstance(jobs, dict)
    assert "howlproof-contract" in jobs, "missing howlproof-contract job in .github/workflows/ci.yml"
    return jobs["howlproof-contract"]


def test_howlproof_contract_job_metadata_and_action_pins():
    job = _load_howlproof_job()
    assert job["name"] == "HowlProof Integration Contract (Pinned)"
    assert job["runs-on"] == "ubuntu-latest"

    steps = job["steps"]
    assert isinstance(steps, list) and steps

    repo_checkout_steps = [
        step for step in steps
        if step.get("uses") == EXPECTED_CHECKOUT_ACTION
        and "repository" not in (step.get("with") or {})
    ]
    assert len(repo_checkout_steps) == 1

    setup_python_steps = [
        step for step in steps if step.get("uses") == EXPECTED_SETUP_PYTHON_ACTION
    ]
    assert len(setup_python_steps) == 1
    setup_with = setup_python_steps[0].get("with") or {}
    assert str(setup_with.get("python-version")) == "3.12"
    assert setup_with.get("cache") == "pip"


def test_howlproof_contract_job_checks_out_pinned_sha_into_deps():
    job = _load_howlproof_job()
    howlproof_checkouts = [
        step for step in job["steps"]
        if (step.get("with") or {}).get("repository") == "howlcipher/howlproof"
    ]
    assert len(howlproof_checkouts) == 1

    step = howlproof_checkouts[0]
    assert step.get("uses") == EXPECTED_CHECKOUT_ACTION
    params = step["with"]
    assert params["path"] == "deps/howlproof"
    ref = params.get("ref")
    assert isinstance(ref, str) and SHA40_RE.fullmatch(ref), (
        f"howlproof ref must be a 40-character hexadecimal commit SHA, got {ref!r}"
    )


def test_howlproof_contract_job_installs_verifies_and_requires_howlproof():
    steps = _load_howlproof_job()["steps"]

    repo_checkout_idx = next(
        idx for idx, step in enumerate(steps)
        if step.get("uses") == EXPECTED_CHECKOUT_ACTION
        and "repository" not in (step.get("with") or {})
    )
    setup_python_idx = next(
        idx for idx, step in enumerate(steps)
        if step.get("uses") == EXPECTED_SETUP_PYTHON_ACTION
    )
    howlproof_checkout_idx = next(
        idx for idx, step in enumerate(steps)
        if (step.get("with") or {}).get("repository") == "howlcipher/howlproof"
    )

    install_indices = [
        idx for idx, step in enumerate(steps)
        if isinstance(step.get("run"), str)
        and re.search(r'pip install\s+(?:-e\s+)?"?deps/howlproof"?', step["run"])
        and re.search(r'pip install\s+(?:-e\s+)?"?\.\[dev\]"?', step["run"])
    ]
    assert len(install_indices) == 1
    install_idx = install_indices[0]

    version_indices = [
        idx for idx, step in enumerate(steps)
        if isinstance(step.get("run"), str)
        and any(line.strip() == "howlproof --version" for line in step["run"].splitlines())
    ]
    assert len(version_indices) == 1
    version_idx = version_indices[0]

    test_indices = [
        idx for idx, step in enumerate(steps)
        if isinstance(step.get("run"), str)
        and "pytest tests/linkedin/test_howlproof_contract.py -v" in step["run"]
    ]
    assert len(test_indices) == 1
    test_idx = test_indices[0]

    test_env = steps[test_idx].get("env") or {}
    require_value = test_env.get(REQUIRE_HOWLPROOF_ENV)
    assert isinstance(require_value, str) and require_value == "1"

    assert (
        repo_checkout_idx
        < setup_python_idx
        < howlproof_checkout_idx
        < install_idx
        < version_idx
        < test_idx
    )


def test_require_howlproof_executable_fails_closed_when_required_and_missing(monkeypatch):
    monkeypatch.setenv(REQUIRE_HOWLPROOF_ENV, "1")
    with pytest.raises(pytest.fail.Exception) as exc_info:
        require_howlproof_executable(None)
    message = str(exc_info.value)
    assert f"{REQUIRE_HOWLPROOF_ENV}=1" in message
    assert "howlproof" in message.lower()


def test_require_howlproof_executable_allows_missing_when_optional(monkeypatch):
    monkeypatch.delenv(REQUIRE_HOWLPROOF_ENV, raising=False)
    assert require_howlproof_executable(None) is None

    monkeypatch.setenv(REQUIRE_HOWLPROOF_ENV, "0")
    assert require_howlproof_executable(None) is None


def test_require_howlproof_executable_returns_path_when_required_and_present(monkeypatch):
    monkeypatch.setenv(REQUIRE_HOWLPROOF_ENV, "1")
    assert require_howlproof_executable("/usr/local/bin/howlproof") == "/usr/local/bin/howlproof"


def test_contract_module_skips_when_optional_and_fails_when_required_and_absent(tmp_path):
    missing_bin = str(tmp_path / "missing-howlproof")

    optional_env = os.environ.copy()
    optional_env["HOWLWRITER_HOWLPROOF"] = missing_bin
    optional_env.pop(REQUIRE_HOWLPROOF_ENV, None)
    optional = subprocess.run(
        [
            sys.executable,
            "-m",
            "pytest",
            "--basetemp",
            str(tmp_path / "optional"),
            "tests/linkedin/test_howlproof_contract.py",
            "-q",
        ],
        cwd=REPO_ROOT,
        env=optional_env,
        capture_output=True,
        text=True,
        timeout=60,
        check=False,
    )
    assert optional.returncode == 0, optional.stdout + optional.stderr
    assert "skipped" in optional.stdout
    assert "failed" not in optional.stdout

    required_env = os.environ.copy()
    required_env["HOWLWRITER_HOWLPROOF"] = missing_bin
    required_env[REQUIRE_HOWLPROOF_ENV] = "1"
    required = subprocess.run(
        [
            sys.executable,
            "-m",
            "pytest",
            "--basetemp",
            str(tmp_path / "required"),
            "tests/linkedin/test_howlproof_contract.py",
            "-q",
        ],
        cwd=REPO_ROOT,
        env=required_env,
        capture_output=True,
        text=True,
        timeout=60,
        check=False,
    )
    combined = required.stdout + required.stderr
    assert required.returncode != 0, combined
    assert f"{REQUIRE_HOWLPROOF_ENV}=1" in combined
    assert "skipped" not in required.stdout
