"""release-package after a killed run, and the refusals that protect its input and output."""

from __future__ import annotations

import builtins
import errno
import hashlib
import io
import json
import os
import signal
import subprocess
import sys
from pathlib import Path

import pytest

import howlwriter
from howlwriter.linkedin.release_package import CREATED_RECORD
from tests.linkedin.helpers import check_envelope
from tests.linkedin.test_release_package_cli import Campaign, _cli, _errors, _snapshot

_UNFINISHED_NAME = ".howlwriter-" + "0" * 32 + ".tmp"
_KILLED_RUN = """
import os, signal, sys
when, name = sys.argv[1], sys.argv[2]
real = os.replace

def replace(source, target):
    hit = os.path.basename(target) == name
    if hit and when == "before":
        os.kill(os.getpid(), signal.SIGKILL)
    real(source, target)
    if hit and when == "after":
        os.kill(os.getpid(), signal.SIGKILL)

os.replace = replace
from howlwriter.cli.main import main
sys.exit(main(sys.argv[3:]))
"""
# Each is (before or after, the file whose first rename it is).
_KILL_POINTS = {
    "before_first_rename": ("before", CREATED_RECORD),
    "after_record": ("after", CREATED_RECORD),
    "before_first_file": ("before", "post.txt"),
    "after_first_file": ("after", "post.txt"),
    "after_last_file": ("after", "CALENDAR.md"),
    "before_manifest": ("before", "MANIFEST.json"),
}


@pytest.fixture
def campaign(tmp_path: Path, capsys) -> Campaign:
    return Campaign(tmp_path, capsys)


def _kill(point: str, *argv: str) -> None:
    env = {**os.environ, "PYTHONPATH": str(Path(howlwriter.__file__).parents[1])}
    done = subprocess.run(
        [sys.executable, "-c", _KILLED_RUN, *_KILL_POINTS[point], "linkedin", *argv],
        env=env,
        capture_output=True,
        timeout=120,
    )
    assert done.returncode == -signal.SIGKILL, done.stdout + done.stderr


def _edit_queue(campaign: Campaign, ids: list[str], version: str) -> None:
    for word, post_id in zip(("Alpha note", "Bravo report"), ids):
        campaign.change(post_id, text=f"{word}, version {version}.")


def _assert_clean(campaign: Campaign) -> None:
    assert not list(campaign.pkg.rglob("*.tmp"))
    record = json.loads((campaign.pkg / CREATED_RECORD).read_text(encoding="utf-8"))
    assert "pending" not in record
    assert campaign.release("--verify-only")["ok"]


@pytest.mark.parametrize("rerun", ["same_queue", "edited_queue"])
@pytest.mark.parametrize("start", ["empty", "sealed"])
@pytest.mark.parametrize("point", list(_KILL_POINTS))
def test_a_killed_run_can_be_run_again(campaign: Campaign, point: str, start: str, rerun: str):
    ids = [campaign.add("Alpha note, first."), campaign.add("Bravo report, first.")]
    argv = ("--from-repo", "--generate-docs")
    if start == "sealed":
        campaign.release(*argv)
        _edit_queue(campaign, ids, "two")
    _kill(point, "--repo", str(campaign.repo), "release-package", "--package-dir", str(campaign.pkg), *argv)
    if rerun == "edited_queue":
        _edit_queue(campaign, ids, "three")
    assert campaign.release(*argv)["sealed"]
    _assert_clean(campaign)
    for post_id in ids:
        packaged = campaign.pkg / "POSTS" / post_id / "post.txt"
        assert packaged.read_text(encoding="utf-8") == campaign.store.load_post(post_id).text


def test_two_killed_runs_in_a_row_keep_ownership(campaign: Campaign):
    ids = [campaign.add("Alpha note, first."), campaign.add("Bravo report, first.")]
    argv = ("--repo", str(campaign.repo), "release-package", "--package-dir", str(campaign.pkg))
    argv += ("--from-repo", "--generate-docs")
    _kill("after_first_file", *argv)
    _edit_queue(campaign, ids, "two")
    _kill("after_record", *argv)
    _edit_queue(campaign, ids, "three")
    assert campaign.release("--from-repo", "--generate-docs")["sealed"]
    _assert_clean(campaign)


def _spec_package(campaign: Campaign, *posts: dict) -> Path:
    """A package of hand-written posts, and the spec that lists them."""
    entries = list(posts) or [{"id": "P1", "post_path": "a.txt"}]
    campaign.pkg.mkdir(exist_ok=True)
    for entry in entries:
        (campaign.pkg / entry["post_path"]).write_text(f"Body of {entry['id']}.", encoding="utf-8")
    spec = campaign.tmp / "spec.json"
    spec.write_text(json.dumps(entries), encoding="utf-8")
    return spec


def test_spec_run_recovers_from_a_killed_document_run(campaign: Campaign):
    spec = _spec_package(campaign)
    argv = ("--spec", str(spec), "--generate-docs")
    campaign.release(*argv)
    (campaign.pkg / "a.txt").write_text("Second body.", encoding="utf-8")
    _kill("after_record", "release-package", "--package-dir", str(campaign.pkg), *argv)
    assert campaign.release(*argv)["sealed"]
    _assert_clean(campaign)


def test_unfinished_writes_are_kept_by_refusals_and_removed_by_a_run(campaign: Campaign):
    spec = _spec_package(campaign)
    campaign.release("--spec", str(spec))
    unfinished = campaign.pkg / _UNFINISHED_NAME
    unfinished.write_bytes(b"half")

    result = campaign.release("--verify-only", expect=3)
    assert f"UNEXPECTED_FILE: {_UNFINISHED_NAME}" in _errors(result) and unfinished.is_file()
    result = campaign.release("--spec", str(spec), "--require-report", "none.json", expect=3)
    assert "missing required report" in _errors(result) and unfinished.is_file()

    assert campaign.release("--spec", str(spec))["sealed"]
    assert not unfinished.exists()
    assert _UNFINISHED_NAME not in campaign.manifest.read_text(encoding="utf-8")


@pytest.mark.parametrize(
    ("change", "named"),
    [
        ({"id": "Q"}, "missing from the manifest: Q; extra in the manifest: P1"),
        ({"post_path": "other.txt"}, "different: P1"),
        ({"media_path": "m.png"}, "different: P1"),
        ({"alt_text_path": "alt.txt"}, "different: P1"),
        ({"urls": ["https://example.com"]}, "different: P1"),
        ({"scheduled_date": "2026-12-30"}, "different: P1"),
    ],
)
def test_verify_only_compares_the_spec(campaign: Campaign, change: dict, named: str):
    spec = _spec_package(campaign)
    campaign.release("--spec", str(spec))
    spec.write_text(json.dumps([{"id": "P1", "post_path": "./a.txt"}]), encoding="utf-8")
    assert campaign.release("--verify-only", "--spec", str(spec))["ok"]

    spec.write_text(json.dumps([{"id": "P1", "post_path": "a.txt", **change}]), encoding="utf-8")
    before = _snapshot(campaign.pkg)
    result = campaign.release("--verify-only", "--spec", str(spec), expect=3)
    assert f"SPEC_MISMATCH: {named}" in _errors(result) and _snapshot(campaign.pkg) == before


@pytest.mark.parametrize("source", ["option", "environment"])
@pytest.mark.parametrize("where", ["", "inside", ".."])
def test_a_spec_run_never_writes_into_the_repository(
    campaign: Campaign, monkeypatch, capsys, source: str, where: str
):
    spec = _spec_package(campaign)
    package = Path(os.path.normpath(campaign.repo / where))
    package.mkdir(exist_ok=True)
    before = _snapshot(package)
    argv = ["release-package", "--package-dir", str(package), "--spec", str(spec)]
    if source == "option":
        argv = ["--repo", str(campaign.repo), *argv]
    else:
        monkeypatch.setenv("HOWLWRITER_LINKEDIN_REPO", str(campaign.repo))
    captured = _cli(capsys, *argv, expect=1)
    assert "strictly separate" in captured.err and _snapshot(package) == before


@pytest.mark.parametrize("text", ["", " \r\n\t ", "\u200b\n\ufeff\u2060"])
def test_an_empty_post_is_refused_before_anything_is_written(campaign: Campaign, text: str):
    spec = _spec_package(campaign)
    (campaign.pkg / "a.txt").write_bytes(text.encode("utf-8"))
    before = _snapshot(campaign.pkg)
    result = campaign.release("--spec", str(spec), "--generate-docs", expect=3)
    assert "EMPTY_POST: a.txt" in _errors(result) and _snapshot(campaign.pkg) == before


@pytest.mark.parametrize("key", ["id", "post_path", "media_path", "alt_text_path", "scheduled_date"])
@pytest.mark.parametrize("char", ["\n", "\x00", "\u2028"])
def test_control_characters_make_a_spec_unusable(campaign: Campaign, key: str, char: str):
    spec = _spec_package(campaign)
    entry = {"id": "P1", "post_path": "a.txt", key: f"a{char}## forged"}
    spec.write_text(json.dumps([entry]), encoding="utf-8")
    before = _snapshot(campaign.pkg)
    captured = campaign.text("--spec", str(spec), "--generate-docs", expect=1)
    assert f"spec[0].{key} must not contain control characters" in captured.err
    assert _snapshot(campaign.pkg) == before


def _failed(campaign: Campaign, *argv: str) -> str:
    """One `error:` line and exit 1, plain and with --json; returns the plain message."""
    base = ("release-package", "--package-dir", str(campaign.pkg), *argv)
    plain = _cli(campaign.capsys, *base, expect=1).err
    assert plain.startswith("error: ") and plain.count("\n") == 1, plain
    envelope = json.loads(_cli(campaign.capsys, *base, "--json", expect=1).out)
    check_envelope(envelope, "release-package", "failed")
    assert envelope["error"]["code"] in ("io_error", "file_not_found")
    return plain


def _denied(path: object) -> PermissionError:
    return PermissionError(errno.EACCES, "Permission denied", os.fspath(path))


def _deny(monkeypatch, module: object, name: str, blocked) -> None:
    """Make `module.name` fail for the calls that `blocked` picks. Works as root too."""
    real = getattr(module, name)

    def call(path, *args, **kwargs):
        if isinstance(path, (str, os.PathLike)) and blocked(Path(path), *args):
            raise _denied(path)
        return real(path, *args, **kwargs)

    monkeypatch.setattr(module, name, call)


def _unreadable(monkeypatch, target: Path) -> None:
    """Opening the file, or listing the directory, is refused."""
    for module, name in ((builtins, "open"), (io, "open"), (os, "scandir")):
        _deny(monkeypatch, module, name, lambda path, *_: path == target)


_QA = "qa.json"
_POST_FILE = "POSTS/P1/post.txt"


def _read_package(campaign: Campaign) -> tuple[Path, tuple[str, ...]]:
    """A sealed package with derived documents, a report that lists a file, and a subdirectory."""
    (campaign.pkg / "POSTS" / "P1").mkdir(parents=True)
    (campaign.pkg / "extra").mkdir()
    spec = _spec_package(campaign, {"id": "P1", "post_path": _POST_FILE})
    notes = campaign.pkg / "notes.bin"
    notes.write_bytes(b"notes")
    items = [{"path": "notes.bin", "sha256": hashlib.sha256(b"notes").hexdigest()}]
    report = {"passed": True, "dom_qa": {"items": items}}
    (campaign.pkg / _QA).write_text(json.dumps(report), encoding="utf-8")
    argv = ("--spec", str(spec), "--require-report", _QA)
    campaign.release(*argv, "--generate-docs")
    return spec, argv


@pytest.mark.parametrize("mode", ["seal", "verify", "verify_spec"])
@pytest.mark.parametrize(
    "locked",
    ["POSTS/P1", "extra", _POST_FILE, "notes.bin", _QA, "ALL_POSTS.md", "MANIFEST.json"],
)
def test_unreadable_input_is_one_error_line(campaign: Campaign, monkeypatch, locked: str, mode: str):
    spec, argv = _read_package(campaign)
    if mode == "verify":
        argv = ("--verify-only",)
    elif mode == "verify_spec":
        argv += ("--verify-only",)
    before = _snapshot(campaign.pkg)
    with monkeypatch.context() as patch:
        _unreadable(patch, campaign.pkg.resolve() / locked)
        message = _failed(campaign, *argv)
    assert "Permission denied" in message and locked in message
    if mode != "seal":
        assert _snapshot(campaign.pkg) == before
    elif locked != "MANIFEST.json":
        assert not campaign.manifest.exists()


@pytest.mark.parametrize("extra", [(), ("--verify-only",)])
def test_a_file_that_cannot_be_examined_is_not_called_missing(
    campaign: Campaign, monkeypatch, extra: tuple
):
    spec, _argv = _read_package(campaign)
    target = campaign.pkg.resolve() / _POST_FILE
    with monkeypatch.context() as patch:
        _deny(patch, os, "stat", lambda path, *_: path == target)
        message = _failed(campaign, "--spec", str(spec), *extra)
    assert "Permission denied" in message and _POST_FILE in message


def _unexaminable(monkeypatch, blocked) -> None:
    """Neither stat nor lstat answers, as below a directory without search permission."""
    for name in ("stat", "lstat"):
        _deny(monkeypatch, os, name, lambda path, *_: blocked(path))


@pytest.mark.parametrize("manifest", ["sealed/M.json", "MANIFEST.json"])
def test_a_manifest_that_cannot_be_examined_is_reported(campaign: Campaign, monkeypatch, manifest: str):
    spec = _spec_package(campaign)
    (campaign.pkg / "sealed").mkdir()
    argv = ("--spec", str(spec), "--manifest", manifest)
    campaign.release(*argv)
    (campaign.pkg / "a.txt").write_text("Changed.", encoding="utf-8")
    parent = (campaign.pkg / manifest).resolve().parent
    base = ("release-package", "--package-dir", str(campaign.pkg), *argv)
    with monkeypatch.context() as patch:
        _unexaminable(patch, lambda path: parent in path.parents)
        message = _cli(campaign.capsys, *base, expect=1).err
    assert message.startswith("error: ") and message.count("\n") == 1, message
    # The first failure, and what became of the manifest.
    assert message.count("Permission denied") >= 2
    assert f"could not check manifest {manifest}" in message
    assert (campaign.pkg / manifest).is_file()


@pytest.mark.parametrize("mode", ["seal", "verify"])
@pytest.mark.parametrize("target", ["pkg", "spec", _POST_FILE, _QA, CREATED_RECORD, "MANIFEST.json"])
def test_nothing_unexaminable_is_taken_for_missing(
    campaign: Campaign, monkeypatch, target: str, mode: str
):
    spec, argv = _read_package(campaign)
    if mode == "verify":
        argv += ("--verify-only",)
    named = {"pkg": campaign.pkg, "spec": spec}.get(target, campaign.pkg / target).resolve()
    before = _snapshot(campaign.pkg)
    with monkeypatch.context() as patch:
        _unexaminable(patch, lambda path: path == named)
        message = _failed(campaign, *argv)
    assert "Permission denied" in message and "not found" not in message
    # A seal that fails may remove the manifest it can still examine; nothing else changes.
    after = _snapshot(campaign.pkg)
    if mode == "seal":
        before.pop("MANIFEST.json"), after.pop("MANIFEST.json", None)
    assert after == before


def test_a_manifest_that_cannot_be_read_back_does_not_stay(campaign: Campaign, monkeypatch):
    spec = _spec_package(campaign)
    post = campaign.pkg.resolve() / "a.txt"
    real = os.replace
    sealed: list[bool] = []

    def replace(source, target):
        real(source, target)
        if Path(target).name == "MANIFEST.json":
            sealed.append(True)

    monkeypatch.setattr(os, "replace", replace)
    for module in (builtins, io):
        _deny(monkeypatch, module, "open", lambda path, *_: bool(sealed) and path == post)
    base = ("release-package", "--package-dir", str(campaign.pkg), "--spec", str(spec))
    message = _cli(campaign.capsys, *base, expect=1).err
    assert "Permission denied" in message and "removed stale manifest MANIFEST.json" in message
    assert not campaign.manifest.exists()


def test_a_negative_control_that_cannot_write_is_an_error(campaign: Campaign, monkeypatch):
    spec = _spec_package(campaign)
    campaign.release("--spec", str(spec))
    for module in (builtins, io):
        _deny(
            monkeypatch,
            module,
            "open",
            lambda path, mode="r", *_: "w" in mode and path.name == "MANIFEST.json",
        )
    assert "Permission denied" in _failed(campaign, "--verify-only")


def test_read_only_package_says_that_the_stale_manifest_stayed(campaign: Campaign, monkeypatch):
    spec = _spec_package(campaign)
    campaign.release("--spec", str(spec))
    (campaign.pkg / "a.txt").write_text("Changed.", encoding="utf-8")
    inside = campaign.pkg.resolve()
    for module in (builtins, io):
        _deny(monkeypatch, module, "open", lambda path, mode="r", *_: "x" in mode and inside in path.parents)
    _deny(monkeypatch, os, "unlink", lambda path, *_: path == inside / "MANIFEST.json")
    base = ("release-package", "--package-dir", str(campaign.pkg), "--spec", str(spec))
    message = _cli(campaign.capsys, *base, expect=1).err
    assert message.count("\n") == 1 and "Permission denied" in message
    assert message.count("could not remove stale manifest MANIFEST.json") == 1
    assert campaign.manifest.is_file()


def test_spec_mismatch_names_every_id(campaign: Campaign):
    def posts(prefix: str) -> list[dict]:
        return [{"id": f"{prefix}{n:02}", "post_path": f"{prefix}{n:02}.txt"} for n in range(12)]

    sealed = posts("old") + posts("both")
    spec = _spec_package(campaign, *sealed)
    campaign.release("--spec", str(spec))
    changed = [{**entry, "urls": ["https://example.com"]} for entry in posts("both")]
    spec.write_text(json.dumps(posts("new") + changed), encoding="utf-8")
    result = campaign.release("--verify-only", "--spec", str(spec), expect=3)
    line = next(item for item in result["errors"] if item.startswith("SPEC_MISMATCH"))
    for entry in posts("old") + posts("new") + changed:
        assert entry["id"] in line


@pytest.mark.parametrize("extra", [(), ("--verify-only",)])
def test_a_manifest_name_that_is_too_long(campaign: Campaign, extra: tuple):
    spec = _spec_package(campaign)
    campaign.release("--spec", str(spec))
    before = _snapshot(campaign.pkg)
    message = _failed(campaign, "--spec", str(spec), "--manifest", "m" * 300 + ".json", *extra)
    assert "too long" in message and _snapshot(campaign.pkg) == before
