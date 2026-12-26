"""HowlProof adapter against a scripted program: verdicts are preserved, everything else is an error."""

from __future__ import annotations

import errno
import json
import os

import pytest

from howlwriter.linkedin import howlproof as howlproof_mod
from howlwriter.linkedin.howlproof import (
    VERDICT_EXIT_CODES,
    HowlProofAdapter,
    ProcessResult,
    _error_text,
    _start_error_detail,
    find_executable,
    subprocess_runner,
)
from tests.linkedin.proof_fakes import FAKE_VERSION, FakeHowlProof, check


def evaluate(fake: FakeHowlProof, tmp_path):
    package = tmp_path / "package"
    package.mkdir(exist_ok=True)
    (package / "post.txt").write_text("hello", encoding="utf-8")
    return fake.adapter().evaluate(package, cwd=tmp_path, config="contract.yaml", evidence_root="out")


@pytest.mark.parametrize("verdict", list(VERDICT_EXIT_CODES))
def test_each_howlproof_verdict_is_reported_unchanged(tmp_path, verdict):
    run = evaluate(FakeHowlProof(verdict), tmp_path)
    assert run.ok and run.verdict == verdict and run.exit_code == VERDICT_EXIT_CODES[verdict]
    assert run.result["verdict"] == verdict


def test_only_real_howlproof_subcommands_and_flags_are_used(tmp_path):
    fake = FakeHowlProof()
    evaluate(fake, tmp_path)
    fake.adapter().acquire("https://example.com/a", cwd=tmp_path, store="store")
    fake.adapter().version()
    argv = fake.commands("evaluate")[0]
    assert argv[3:] == ["--config", "contract.yaml", "--evidence-root", "out", "--json"]
    assert fake.commands("acquire")[0][2:] == ["--store", "store", "--url", "https://example.com/a"]
    assert {call[1] for call in fake.calls} == {"evaluate", "acquire", "--version"}


@pytest.mark.parametrize(("code", "word"), [(2, "usage"), (3, "internal")])
def test_usage_and_internal_errors_yield_no_verdict(tmp_path, code, word):
    fake = FakeHowlProof("PROVEN")
    fake.exit_code = code
    fake.stderr = json.dumps({"error": "invalid configuration"})
    run = evaluate(fake, tmp_path)
    assert not run.ok and run.verdict is None and run.executed
    assert word in run.error and "invalid configuration" in run.error


def test_artifact_changed_during_evaluation_is_an_error(tmp_path):
    fake = FakeHowlProof("INSUFFICIENT_EVIDENCE")
    fake.exit_code = 4
    run = evaluate(fake, tmp_path)
    assert not run.ok and "exit 4" in run.error


def test_exit_code_that_disagrees_with_the_printed_verdict_is_rejected(tmp_path):
    fake = FakeHowlProof("PROVEN")
    fake.exit_code = 30
    run = evaluate(fake, tmp_path)
    assert run.verdict is None and "does not match" in run.error

    fake = FakeHowlProof("REJECT")
    fake.exit_code = 0
    assert evaluate(fake, tmp_path).verdict is None, "a REJECT printed with exit 0 must not pass"


@pytest.mark.parametrize(
    "stdout",
    [
        "",
        "not json",
        "[]",
        json.dumps({"schema": "howlproof.result/v2", "verdict": "PROVEN"}),
        json.dumps({"schema": "howlproof.result/v1", "authority": "BINDING", "verdict": "PROVEN"}),
        json.dumps({"schema": "howlproof.result/v1", "authority": "ADVISORY", "verdict": "APPROVED"}),
        json.dumps({"schema": "howlproof.result/v1", "authority": "ADVISORY", "verdict": "PROVEN"}),
    ],
)
def test_unreadable_or_incomplete_output_is_never_a_verdict(tmp_path, stdout):
    fake = FakeHowlProof("PROVEN")
    fake.stdout = stdout
    run = evaluate(fake, tmp_path)
    assert run.verdict is None and run.error


def test_unknown_check_status_is_rejected(tmp_path):
    fake = FakeHowlProof("PROVEN")
    fake.checks = [check("secrets.scan", "PASSED")]
    assert evaluate(fake, tmp_path).verdict is None


@pytest.mark.parametrize(
    "failure",
    [TimeoutError("no result after 300 seconds"), OSError("exec format error")],
)
def test_timeout_and_start_failure_are_errors(tmp_path, failure):
    fake = FakeHowlProof("PROVEN")
    fake.raises = failure
    run = evaluate(fake, tmp_path)
    assert run.verdict is None and run.error
    acquisition = fake.adapter().acquire("https://example.com/a", cwd=tmp_path, store="store")
    assert not acquisition.ok and acquisition.error


def test_missing_program_never_runs_anything(tmp_path, monkeypatch):
    def refuse(*_):  # pragma: no cover - must not be reached
        raise AssertionError("nothing may be executed without a program")

    adapter = HowlProofAdapter(None, refuse)
    run = adapter.evaluate(tmp_path, cwd=tmp_path, config="c", evidence_root="o")
    assert not run.executed and run.verdict is None and "not installed" in run.error
    assert adapter.version() is None
    assert not adapter.acquire("https://example.com", cwd=tmp_path, store="s").executed

    monkeypatch.setenv("HOWLWRITER_HOWLPROOF", str(tmp_path / "absent"))
    assert find_executable() is None, "a configured but missing program must not fall back to PATH"
    assert find_executable(str(tmp_path / "also-absent")) is None


def test_acquire_reports_the_record_or_the_refusal(tmp_path):
    fake = FakeHowlProof()
    fake.acquisitions = {
        "https://example.com/ok": {
            "observed_url": "https://example.com/final",
            "redirects": ["https://example.com/final"],
        },
        "https://example.com/gone": "https://example.com/gone returned status 404",
    }
    ok = fake.adapter().acquire("https://example.com/ok", cwd=tmp_path, store="store")
    assert ok.ok and ok.record["observed_url"] == "https://example.com/final"
    gone = fake.adapter().acquire("https://example.com/gone", cwd=tmp_path, store="store")
    assert not gone.ok and "404" in gone.error


def test_version_is_what_the_program_says_or_nothing():
    assert FakeHowlProof().adapter().version() == FAKE_VERSION
    noisy = HowlProofAdapter("x", lambda argv, cwd, timeout: ProcessResult(0, "line one\nline two\n", ""))
    assert noisy.version() is None
    failing = HowlProofAdapter("x", lambda argv, cwd, timeout: ProcessResult(1, "0.2.0", ""))
    assert failing.version() is None


def _raise_file_not_found(*_):
    raise FileNotFoundError("no such file")


def test_broken_shebang_file_not_found_reports_interpreter_hint(tmp_path):
    script = tmp_path / "howlproof"
    script.write_text("#!/nonexistent/python\n", encoding="utf-8")
    script.chmod(0o755)
    adapter = HowlProofAdapter(str(script), _raise_file_not_found)
    run = adapter.evaluate(tmp_path, cwd=tmp_path, config="c", evidence_root="o")
    assert not run.executed and run.verdict is None
    assert "FileNotFoundError" in run.error
    assert "interpreter or dynamic dependency was not found" in run.error


def test_broken_shebang_file_not_found_reports_interpreter_hint_on_acquire(tmp_path):
    script = tmp_path / "howlproof"
    script.write_text("#!/nonexistent/python\n", encoding="utf-8")
    script.chmod(0o755)
    adapter = HowlProofAdapter(str(script), _raise_file_not_found)
    run = adapter.acquire("https://example.com/a", cwd=tmp_path, store="store")
    assert not run.executed and not run.ok
    assert "FileNotFoundError" in run.error
    assert "interpreter or dynamic dependency was not found" in run.error


def _start_errors(script, cwd):
    adapter = HowlProofAdapter(str(script))
    run = adapter.evaluate(cwd, cwd=cwd, config="c", evidence_root="o")
    acquisition = adapter.acquire("https://example.com/a", cwd=cwd, store="store")
    assert not run.executed and run.verdict is None
    assert not acquisition.executed and not acquisition.ok
    return run.error, acquisition.error


@pytest.mark.skipif(os.name != "posix", reason="shebang scripts need POSIX")
@pytest.mark.parametrize(
    ("shebang", "cwd_name", "detail"),
    [
        (
            "#!/nonexistent/python",
            ".",
            "FileNotFoundError: executable exists but its interpreter or dynamic dependency was not found",
        ),
        ("#!/bin/sh", "absent", "FileNotFoundError: the working directory was not found"),
    ],
)
def test_real_runner_names_the_right_start_failure(tmp_path, shebang, cwd_name, detail):
    script = tmp_path / "howlproof"
    script.write_text(f"{shebang}\n", encoding="utf-8")
    script.chmod(0o755)
    evaluated, acquired = _start_errors(script, tmp_path / cwd_name)
    assert evaluated == f"HowlProof could not be started ({detail})"
    assert acquired == f"could not be started ({detail})"
    assert str(tmp_path) not in evaluated + acquired


def test_missing_executable_file_not_found_reports_plain_error(tmp_path):
    missing = tmp_path / "missing-howlproof"
    adapter = HowlProofAdapter(str(missing), _raise_file_not_found)
    run = adapter.evaluate(tmp_path, cwd=tmp_path, config="c", evidence_root="o")
    assert not run.executed and run.verdict is None
    assert run.error == "HowlProof could not be started (FileNotFoundError)"
    acquisition = adapter.acquire("https://example.com/a", cwd=tmp_path, store="store")
    assert not acquisition.executed and not acquisition.ok
    assert acquisition.error == "could not be started (FileNotFoundError)"


def _contains_nul(path: object) -> bool:
    if isinstance(path, os.PathLike):
        path = os.fspath(path)
    if isinstance(path, str):
        return "\x00" in path
    if isinstance(path, bytes):
        return b"\x00" in path
    return False


def _forbid_nul_probes(monkeypatch, *, wrap_access: bool = False) -> None:
    real_isfile = howlproof_mod.os.path.isfile

    def guarded_isfile(path):
        if _contains_nul(path):
            raise AssertionError(f"os.path.isfile called with embedded NUL path: {path!r}")
        return real_isfile(path)

    monkeypatch.setattr(howlproof_mod.os.path, "isfile", guarded_isfile)

    if wrap_access:
        real_access = howlproof_mod.os.access

        def guarded_access(path, mode, *args, **kwargs):
            if _contains_nul(path):
                raise AssertionError(f"os.access called with embedded NUL path: {path!r}")
            return real_access(path, mode, *args, **kwargs)

        monkeypatch.setattr(howlproof_mod.os, "access", guarded_access)


def test_start_error_detail_distinguishes_missing_cwd_and_normalized_executable(tmp_path, monkeypatch):
    script = tmp_path / "howlproof"
    script.write_text("#!/nonexistent/python\n", encoding="utf-8")
    script.chmod(0o755)
    missing_cwd = tmp_path / "absent-cwd"
    _forbid_nul_probes(monkeypatch)

    cwd_error = FileNotFoundError(errno.ENOENT, "No such file or directory", str(missing_cwd))
    detail = _start_error_detail(str(script), cwd_error)
    assert detail == "FileNotFoundError: the working directory was not found"
    assert "interpreter" not in detail and "dynamic" not in detail

    for filename in (None, str(script), script, os.fsencode(script)):
        exe_error = FileNotFoundError(errno.ENOENT, "No such file or directory", filename)
        assert (
            _start_error_detail(str(script), exe_error)
            == "FileNotFoundError: executable exists but its interpreter or dynamic dependency was not found"
        )

    nul_detail = _start_error_detail(f"{script}\x00extra", FileNotFoundError("no such file"))
    assert nul_detail == "FileNotFoundError"


def test_find_executable_rejects_embedded_nul_bytes_without_path_fallback(tmp_path, monkeypatch):
    existing_exe = tmp_path / "howlproof"
    existing_exe.write_text("#!/bin/sh\n", encoding="utf-8")
    existing_exe.chmod(0o755)
    monkeypatch.setenv("PATH", str(tmp_path))
    _forbid_nul_probes(monkeypatch, wrap_access=True)

    assert find_executable(f"{existing_exe}\x00extra") is None
    assert find_executable("\x00") is None

    monkeypatch.setattr(
        howlproof_mod.os,
        "environ",
        {"HOWLWRITER_HOWLPROOF": f"{existing_exe}\x00extra", "PATH": str(tmp_path)},
    )
    assert find_executable() is None


@pytest.mark.parametrize(
    "bad_timeout",
    [
        True,
        False,
        0,
        0.0,
        -0.0,
        -1,
        -0.5,
        float("nan"),
        float("inf"),
        float("-inf"),
        None,
        "5",
        10**400,
    ],
)
def test_subprocess_runner_rejects_invalid_timeouts_before_spawning(tmp_path, monkeypatch, bad_timeout):
    def refuse_run(*_args, **_kwargs):  # pragma: no cover - must not be reached
        raise AssertionError("subprocess.run must not be called")

    monkeypatch.setattr(howlproof_mod.subprocess, "run", refuse_run)
    with pytest.raises(ValueError, match="positive finite number"):
        subprocess_runner(["howlproof", "--version"], tmp_path, bad_timeout)


@pytest.mark.parametrize("token", ["NaN", "Infinity", "-Infinity", "1e999", "-1e999"])
def test_evaluate_rejects_non_finite_json_numbers(tmp_path, token):
    valid_result = evaluate(FakeHowlProof("PROVEN"), tmp_path).result
    valid_result["target"] = {**valid_result["target"], "score": "__TOKEN__"}
    hostile_stdout = json.dumps(valid_result).replace('"__TOKEN__"', token)

    fake = FakeHowlProof("PROVEN")
    fake.stdout = hostile_stdout
    run = evaluate(fake, tmp_path)
    assert not run.ok and run.executed is True and run.verdict is None and run.result == {}
    assert "without a readable result" in run.error


def test_evaluate_handles_recursion_error_and_type_error_cleanly(tmp_path, monkeypatch):
    def raise_recursion(*_args, **_kwargs):
        raise RecursionError("maximum recursion depth exceeded")

    fake = FakeHowlProof("PROVEN")
    fake.stdout = "{}"
    monkeypatch.setattr(howlproof_mod.json, "loads", raise_recursion)
    rec_run = evaluate(fake, tmp_path)
    assert not rec_run.ok and rec_run.executed is True and rec_run.verdict is None and rec_run.result == {}
    assert "without a readable result" in rec_run.error

    monkeypatch.undo()
    none_adapter = HowlProofAdapter("howlproof-fake", lambda *_args: ProcessResult(0, None, ""))
    type_run = none_adapter.evaluate(tmp_path, cwd=tmp_path, config="contract.yaml", evidence_root="out")
    assert not type_run.ok and type_run.executed is True
    assert type_run.verdict is None and type_run.result == {}
    assert "without a readable result" in type_run.error


@pytest.mark.parametrize("token", ["NaN", "Infinity", "-Infinity", "1e999", "-1e999"])
def test_acquire_rejects_non_finite_json_numbers(tmp_path, token):
    hostile_stdout = f'{{"id": "acq-1", "latency": {token}}}'
    adapter = HowlProofAdapter("howlproof-fake", lambda *_args: ProcessResult(0, hostile_stdout, ""))
    run = adapter.acquire("https://example.com/a", cwd=tmp_path, store="store")
    assert run.executed is True and not run.ok and run.record == {}
    assert "not readable JSON" in run.error


def test_acquire_handles_recursion_error_and_type_error_cleanly(tmp_path, monkeypatch):
    def raise_recursion(*_args, **_kwargs):
        raise RecursionError("maximum recursion depth exceeded")

    adapter = HowlProofAdapter("howlproof-fake", lambda *_args: ProcessResult(0, '{"id": "acq-1"}', ""))
    monkeypatch.setattr(howlproof_mod.json, "loads", raise_recursion)
    rec_run = adapter.acquire("https://example.com/a", cwd=tmp_path, store="store")
    assert rec_run.executed is True and not rec_run.ok and rec_run.record == {}
    assert "not readable JSON" in rec_run.error

    monkeypatch.undo()
    none_adapter = HowlProofAdapter("howlproof-fake", lambda *_args: ProcessResult(0, None, ""))
    type_run = none_adapter.acquire("https://example.com/a", cwd=tmp_path, store="store")
    assert type_run.executed is True and not type_run.ok and type_run.record == {}
    assert "not readable JSON" in type_run.error


@pytest.mark.parametrize("token", ["NaN", "Infinity", "-Infinity", "1e999", "-1e999"])
def test_error_text_falls_back_on_non_finite_json_and_recursion_error(monkeypatch, token):
    assert _error_text('{"error": "invalid configuration"}\n') == "invalid configuration"

    hostile_stderr = f'{{"error": "masked", "value": {token}}}'
    assert _error_text(hostile_stderr) == hostile_stderr

    def raise_recursion(*_args, **_kwargs):
        raise RecursionError("maximum recursion depth exceeded")

    long_stderr = "x" * 600
    monkeypatch.setattr(howlproof_mod.json, "loads", raise_recursion)
    result = _error_text(long_stderr)
    assert len(result) == 500 and result == "x" * 500


@pytest.mark.parametrize("stderr", [None, b'{"error": "bytes"}', 123])
def test_error_text_handles_non_string_stderr_cleanly(stderr):
    assert _error_text(stderr) == ""


def test_error_text_falls_back_when_loads_strict_raises_type_error(monkeypatch):
    def raise_type_error(*_args, **_kwargs):
        raise TypeError("unexpected type")

    monkeypatch.setattr(howlproof_mod, "_loads_strict", raise_type_error)
    assert _error_text("raw error detail\n") == "raw error detail"
    assert _error_text("y" * 600) == "y" * 500


@pytest.mark.parametrize(
    ("code", "kind"),
    [(2, "usage or configuration error"), (3, "internal error")],
)
def test_evaluate_handles_none_stderr_cleanly(tmp_path, code, kind):
    adapter = HowlProofAdapter("howlproof-fake", lambda *_args: ProcessResult(code, "", None))
    run = adapter.evaluate(tmp_path, cwd=tmp_path, config="contract.yaml", evidence_root="out")
    assert run.executed is True and not run.ok
    assert run.exit_code == code and run.verdict is None and run.result == {}
    assert run.error.startswith(f"HowlProof exited {code} ({kind}):")


def test_acquire_handles_none_stderr_cleanly(tmp_path):
    adapter = HowlProofAdapter("howlproof-fake", lambda *_args: ProcessResult(2, "", None))
    run = adapter.acquire("https://example.com/a", cwd=tmp_path, store="store")
    assert run.executed is True and not run.ok and run.record == {}
    assert run.error == "exit 2"
