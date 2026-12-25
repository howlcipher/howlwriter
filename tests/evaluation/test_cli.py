"""Unit tests for the benchmark CLI commands."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from howlwriter.cli.main import main


def test_cli_benchmark_list(capsys):
    exit_code = main(["benchmark", "list"])
    assert exit_code == 0
    captured = capsys.readouterr()
    assert "Available Benchmark Cases" in captured.out
    assert "academic_privacy_001" in captured.out


def test_cli_benchmark_run_deterministic(tmp_path: Path, capsys):
    out_dir = str(tmp_path / "eval_out")
    exit_code = main([
        "benchmark",
        "run",
        "--case",
        "academic_privacy_001",
        "--deterministic-only",
        "--mock-models",
        "--output",
        out_dir,
    ])
    assert exit_code == 0
    captured = capsys.readouterr()
    assert "HowlWriter Benchmark Report" in captured.out
    assert (tmp_path / "eval_out" / "benchmark-results.json").is_file()


def test_cli_benchmark_report(tmp_path: Path, capsys):
    # First run a case to generate a results file
    out_dir = str(tmp_path / "eval_out")
    main([
        "benchmark",
        "run",
        "--case",
        "academic_privacy_001",
        "--deterministic-only",
        "--mock-models",
        "--output",
        out_dir,
    ])

    results_json = str(tmp_path / "eval_out" / "benchmark-results.json")
    exit_code = main(["benchmark", "report", "--results-path", results_json])
    assert exit_code == 0
    captured = capsys.readouterr()
    assert "Executive Summary & Verdicts" in captured.out


def test_cli_benchmark_validate(capsys):
    exit_code = main(["benchmark", "validate"])
    assert exit_code == 0
    captured = capsys.readouterr()
    assert "Evaluator Calibration & Sensitivity Audit" in captured.out
    assert "ALL EVALUATORS AND JUDGES CALIBRATED & HEALTHY" in captured.out


def test_cli_benchmark_validate_json(capsys):
    exit_code = main(["benchmark", "validate", "--json"])
    assert exit_code == 0
    captured = capsys.readouterr()
    data = json.loads(captured.out)
    assert "evaluator_health" in data
    assert "judge_calibration" in data
    assert data["judge_calibration"]["status"] == "HEALTHY"
    assert data["evaluator_health"]["factuality"]["health"] == "CALIBRATED"


def test_a_run_without_a_model_is_an_error(tmp_path: Path, capsys):
    """It once printed a full report about prepared texts and exited 0."""
    command = ["benchmark", "run", "--case", "academic_privacy_001", "--deterministic-only"]

    assert main([*command, "--output", str(tmp_path)]) == 1

    said = capsys.readouterr()
    assert "error: no system produced a text" in said.err and "needs a model" in said.err
    assert "| `howlwriter_full` | unknown | unknown | unknown | 1 | 0.0% |" in said.out
    results = json.loads((tmp_path / "benchmark-results.json").read_text())
    assert results["prepared_texts"] is False
    outputs = results["case_results"][0]["candidate_outputs"].values()
    assert [(output["success"], output["text"]) for output in outputs] == [(False, "")] * 3


def test_prepared_texts_are_named_as_such(tmp_path: Path, capsys):
    command = ["benchmark", "run", "--case", "academic_privacy_001", "--mock-models"]
    assert main([*command, "--output", str(tmp_path)]) == 0
    assert "No model wrote these texts" in capsys.readouterr().out


@pytest.mark.parametrize("option", [["--baseline", "howlwriter-full"], ["--ablation", "no_red_pen"]])
def test_what_the_benchmark_cannot_run_is_refused(tmp_path: Path, capsys, option):
    try:
        code = main(["benchmark", "run", "--mock-models", "--output", str(tmp_path), *option])
    except SystemExit as stop:
        code = stop.code
    assert code == 1
    assert option[-1] in capsys.readouterr().err
    assert not list(tmp_path.iterdir())
