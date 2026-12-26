"""Persistence: atomic writes, compare and swap, exclusive creation, and the daily ledger."""

import json
import multiprocessing
import os
import stat
import threading
from dataclasses import replace
from datetime import date

import pytest

from howlwriter.linkedin.config import ConfigError
from howlwriter.linkedin.models import Post, PostValidationError
from howlwriter.linkedin.store import (
    MAX_STORE_FILE_BYTES,
    ControlState,
    DayAlreadyClaimedError,
    LedgerCorruptError,
    LedgerEntry,
    LedgerEntryState,
    PostExistsError,
    PostNotFoundError,
    QueueStore,
    StoreError,
)
from howlwriter.publishing.base import RevisionConflictError
from tests.linkedin.helpers import START

DAY = date(2026, 11, 16)
FP = "sha256:" + "b" * 64


def entry(attempt: str = "attempt-001", post: str = "post-001", state=LedgerEntryState.INTENT) -> LedgerEntry:
    return LedgerEntry(post, attempt, FP, state, START, START)


def test_initialize_is_idempotent_and_never_overwrites(store):
    store.config_path.write_text(store.config_path.read_text().replace("dry_run: true", "dry_run: false"))
    assert store.initialize() == []
    assert store.load_config().dry_run is False
    assert ".publisher.lock" in (store.root / ".gitignore").read_text()


def test_missing_config_is_an_error_not_a_default(tmp_path):
    with pytest.raises(ConfigError):
        QueueStore(tmp_path).load_config()


def test_save_requires_the_current_revision(service, store):
    post = service.add_draft(title="Draft", text="Body", actor="tester")
    first = store.save_post(replace(post, title="One"), expected_revision=0)
    assert first.revision == 1
    with pytest.raises(RevisionConflictError):
        store.save_post(replace(post, title="Lost update"), expected_revision=0)
    assert store.load_post(post.id).title == "One"


def test_create_refuses_an_existing_id(service, store):
    post = service.add_draft(title="Draft", text="Body", actor="tester")
    with pytest.raises(PostExistsError):
        store.create_post(post)


def test_save_recomputes_the_stored_fingerprint(service, store):
    post = service.add_draft(title="Draft", text="Body", actor="tester")
    saved = store.save_post(replace(post, text="Changed", content_fingerprint=post.content_fingerprint), 0)
    assert saved.fingerprint_is_current and saved.content_fingerprint != post.content_fingerprint


def test_save_refuses_an_invalid_record(service, store):
    post = service.add_draft(title="Draft", text="Body", actor="tester")
    with pytest.raises(PostValidationError):
        store.save_post(replace(post, title=""), 0)
    assert store.load_post(post.id).title == "Draft"


def test_snapshot_reports_malformed_files_instead_of_skipping_them(service, store):
    good = service.add_draft(title="Good", text="Body", actor="tester")
    (store.posts_dir / "broken-json.json").write_text("{not json")
    (store.posts_dir / "wrong-shape.json").write_text(json.dumps({"id": "wrong-shape"}))
    renamed = good.to_dict() | {"id": "another-id"}
    (store.posts_dir / "mismatch-id.json").write_text(json.dumps(renamed))
    snapshot = store.load_snapshot()
    assert [post.id for post in snapshot.posts] == [good.id]
    assert sorted(item.path for item in snapshot.invalid) == [
        "posts/broken-json.json", "posts/mismatch-id.json", "posts/wrong-shape.json",
    ]


def test_empty_repository_has_an_empty_snapshot(store):
    snapshot = store.load_snapshot()
    assert snapshot.posts == () and snapshot.invalid == ()


def test_unknown_post_and_unsafe_ids(store):
    with pytest.raises(PostNotFoundError):
        store.load_post("missing-post")
    with pytest.raises(StoreError):
        store.load_post("../../etc/passwd")


def test_media_paths_cannot_leave_the_repository(store):
    with pytest.raises(StoreError):
        store.media_file("media/../../outside.png")
    assert store.media_file("media/a.png").parent == (store.root / "media").resolve()


def test_no_temporary_files_are_left_behind(service, store):
    post = service.add_draft(title="Draft", text="Body", actor="tester")
    store.save_post(replace(post, title="Two"), 0)
    assert not list(store.root.rglob("*.tmp"))


# Ledger


def test_a_day_can_be_claimed_once(store):
    store.claim_day(DAY, entry(), 1)
    with pytest.raises(DayAlreadyClaimedError):
        store.claim_day(DAY, entry("attempt-002", "post-002"), 1)
    assert [item.attempt_id for item in store.load_ledger_day(DAY).entries] == ["attempt-001"]


@pytest.mark.parametrize("state", [LedgerEntryState.PUBLISHED, LedgerEntryState.UNCERTAIN])
def test_published_and_uncertain_days_stay_claimed(store, state):
    store.claim_day(DAY, entry(), 1)
    store.update_ledger_entry(DAY, "attempt-001", state, START)
    with pytest.raises(DayAlreadyClaimedError):
        store.claim_day(DAY, entry("attempt-002"), 1)


def test_only_a_definite_failure_releases_the_day(store):
    store.claim_day(DAY, entry(), 1)
    store.update_ledger_entry(DAY, "attempt-001", LedgerEntryState.RELEASED, START)
    ledger = store.claim_day(DAY, entry("attempt-002"), 1)
    assert [item.state for item in ledger.entries] == [LedgerEntryState.RELEASED, LedgerEntryState.INTENT]
    assert ledger.revision == 3


def test_ledger_days_are_independent_across_month_and_year_boundaries(store):
    for day in (date(2026, 12, 31), date(2027, 1, 1), date(2028, 2, 29), date(2028, 3, 1)):
        store.claim_day(day, entry(f"attempt-{day.strftime('%Y%m%d')}"), 1)
    assert store.ledger_path(date(2027, 1, 1)).parent.name == "2027"
    assert store.find_ledger_entry("attempt-20280229")[0] == date(2028, 2, 29)


@pytest.mark.parametrize("payload", ["{broken", "{}", json.dumps({"schema": "x", "date": "2026-11-16", "revision": 0, "entries": []})])
def test_corrupt_ledger_blocks_instead_of_allowing(store, payload):
    path = store.ledger_path(DAY)
    path.parent.mkdir(parents=True)
    path.write_text(payload)
    with pytest.raises(LedgerCorruptError):
        store.claim_day(DAY, entry(), 1)


def test_ledger_file_for_the_wrong_date_is_rejected(store):
    store.claim_day(DAY, entry(), 1)
    other = store.ledger_path(date(2026, 11, 17))
    other.write_text(store.ledger_path(DAY).read_text())
    with pytest.raises(LedgerCorruptError):
        store.load_ledger_day(date(2026, 11, 17))


def test_corrupt_control_file_blocks(store):
    store.control_path.write_text('{"paused": "no"}')
    with pytest.raises(LedgerCorruptError):
        store.load_control()


def _claim(root: str, number: int, queue) -> None:
    try:
        QueueStore(root).claim_day(DAY, entry(f"attempt-{number:03d}", f"post-{number:03d}"), 1)
        queue.put(("won", number))
    except DayAlreadyClaimedError:
        queue.put(("lost", number))


def test_concurrent_processes_cannot_both_claim_a_day(store):
    """Four real processes race for one day. Exactly one may win; bounded to four workers."""
    context = multiprocessing.get_context("spawn")
    queue = context.Queue()
    workers = [context.Process(target=_claim, args=(str(store.root), n, queue)) for n in range(1, 5)]
    for worker in workers:
        worker.start()
    results = [queue.get(timeout=60) for _ in workers]
    for worker in workers:
        worker.join(timeout=60)
        assert worker.exitcode == 0
    assert sorted(kind for kind, _ in results) == ["lost", "lost", "lost", "won"]
    assert len(store.load_ledger_day(DAY).occupying) == 1


def _edit(root: str, post_id: str, number: int, queue) -> None:
    store = QueueStore(root)
    try:
        store.save_post(replace(store.load_post(post_id), title=f"Writer {number}"), expected_revision=0)
        queue.put("saved")
    except RevisionConflictError:
        queue.put("conflict")


def test_concurrent_writers_cannot_lose_an_update(service, store):
    post = service.add_draft(title="Draft", text="Body", actor="tester")
    context = multiprocessing.get_context("spawn")
    queue = context.Queue()
    workers = [context.Process(target=_edit, args=(str(store.root), post.id, n, queue)) for n in range(3)]
    for worker in workers:
        worker.start()
    results = sorted(queue.get(timeout=60) for _ in workers)
    for worker in workers:
        worker.join(timeout=60)
    assert results == ["conflict", "conflict", "saved"]
    assert store.load_post(post.id).revision == 1


def test_write_artifact_collision_suffix_handles_names_without_a_dot(store):
    assert store.write_artifact("reports/plain", b"1") == "reports/plain"
    assert store.write_artifact("reports/plain", b"2") == "reports/plain-2"
    assert store.write_artifact("reports/r.json", b"1") == "reports/r.json"
    assert store.write_artifact("reports/r.json", b"2") == "reports/r-2.json"


def test_store_lock_is_reentrant_and_excludes_a_second_thread(store):
    import threading

    got = threading.Event()
    with store.lock():
        with store.lock():
            thread = threading.Thread(target=lambda: (store.lock().__enter__(), got.set()))
            thread.daemon = True
            thread.start()
            assert not got.wait(0.3)


# Hardening regressions


def _run_with_timeout(fn, timeout: float = 10.0):
    outcome: dict[str, object] = {}

    def target() -> None:
        try:
            outcome["value"] = fn()
        except BaseException as exc:  # pragma: no cover - surfaced to caller
            outcome["error"] = exc

    worker = threading.Thread(target=target, daemon=True)
    worker.start()
    worker.join(timeout=timeout)
    assert not worker.is_alive(), "operation blocked past timeout"
    if "error" in outcome:
        raise outcome["error"]  # type: ignore[misc]
    return outcome.get("value")


def _target_for_kind(store: QueueStore, service, kind: str):
    if kind == "control":
        valid_bytes = json.dumps(ControlState().to_dict(), indent=2).encode("utf-8")
        return store.control_path, store.load_control, LedgerCorruptError, valid_bytes
    if kind == "post":
        draft = service.add_draft(title="Draft", text="Body", actor="tester")
        valid_bytes = store.post_path(draft.id).read_bytes()
        path = store.post_path("target-post")
        payload = json.loads(valid_bytes.decode("utf-8")) | {"id": "target-post"}
        return (
            path,
            lambda: store.load_post("target-post"),
            PostValidationError,
            json.dumps(payload, indent=2).encode("utf-8"),
        )
    if kind == "ledger":
        day = date(2026, 11, 20)
        created = store.claim_day(day, entry("attempt-valid", "post-001"), 1)
        valid_bytes = store.ledger_path(day).read_bytes()
        assert created.day == day.isoformat()
        target_day = date(2026, 11, 21)
        payload = json.loads(valid_bytes.decode("utf-8")) | {"date": target_day.isoformat()}
        return (
            store.ledger_path(target_day),
            lambda: store.load_ledger_day(target_day),
            LedgerCorruptError,
            json.dumps(payload, indent=2).encode("utf-8"),
        )
    raise AssertionError(f"unknown kind: {kind}")


@pytest.mark.skipif(not hasattr(os, "fchmod"), reason="POSIX permissions only")
@pytest.mark.parametrize("mask", [0o000, 0o777])
def test_create_exclusive_and_replace_enforce_0600_under_umask(store, mask):
    target = store.posts_dir / f"umask-{mask:03o}.json"
    previous = os.umask(mask)
    try:
        store._create_exclusive(target, b'{"step": 1}\n')
        assert stat.S_IMODE(target.stat().st_mode) == 0o600
        store._replace(target, b'{"step": 2}\n')
        assert stat.S_IMODE(target.stat().st_mode) == 0o600
    finally:
        os.umask(previous)


@pytest.mark.skipif(not hasattr(os, "fchmod"), reason="POSIX permissions only")
def test_save_post_tightens_loose_0644_file_to_0600(service, store):
    post = service.add_draft(title="Draft", text="Body", actor="tester")
    path = store.post_path(post.id)
    os.chmod(path, 0o644)
    assert stat.S_IMODE(path.stat().st_mode) == 0o644
    store.save_post(replace(post, title="Tightened"), expected_revision=0)
    assert stat.S_IMODE(path.stat().st_mode) == 0o600


def test_replace_refuses_live_and_dangling_symlinks(store, tmp_path):
    real = tmp_path / "outside.json"
    real.write_bytes(b"original")
    live_link = store.posts_dir / "live-link.json"
    live_link.symlink_to(real)
    with pytest.raises(StoreError):
        store._replace(live_link, b"overwritten")
    assert live_link.is_symlink()
    assert real.read_bytes() == b"original"
    assert not list(store.root.rglob("*.tmp"))

    missing = tmp_path / "missing-target.json"
    dangling_link = store.posts_dir / "dangling-link.json"
    dangling_link.symlink_to(missing)
    with pytest.raises(StoreError):
        store._replace(dangling_link, b"overwritten")
    assert dangling_link.is_symlink()
    assert not missing.exists()
    assert not list(store.root.rglob("*.tmp"))


def test_failed_os_replace_preserves_original_and_cleans_temp(store, monkeypatch):
    target = store.posts_dir / "keep.json"
    store._create_exclusive(target, b"original")

    def boom(_src, _dst):
        raise OSError("simulated replace failure")

    monkeypatch.setattr(os, "replace", boom)
    with pytest.raises(OSError, match="simulated replace failure"):
        store._replace(target, b"replacement")
    assert target.read_bytes() == b"original"
    assert not list(store.root.rglob("*.tmp"))


def test_concurrent_replace_threads_never_collide_or_leave_temp_files(store):
    target = store.posts_dir / "concurrent.json"
    pad = "x" * 2048
    payloads = [f'{{"worker": {i}, "pad": "{pad}"}}\n'.encode("utf-8") for i in range(6)]
    barrier = threading.Barrier(len(payloads))
    errors: list[BaseException] = []

    def worker(payload: bytes) -> None:
        try:
            barrier.wait(timeout=10)
            for _ in range(10):
                store._replace(target, payload)
        except BaseException as exc:
            errors.append(exc)

    threads = [threading.Thread(target=worker, args=(payload,)) for payload in payloads]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=30)
        assert not thread.is_alive()

    assert errors == []
    assert target.read_bytes() in payloads
    assert not list(store.root.rglob("*.tmp"))
    if hasattr(os, "fchmod"):
        assert stat.S_IMODE(target.stat().st_mode) == 0o600


@pytest.mark.parametrize("kind", ["control", "post", "ledger"])
@pytest.mark.parametrize(
    "case",
    [
        "live_symlink",
        "dangling_symlink",
        "fifo",
        "directory",
        "oversize",
        "invalid_utf8",
        "malformed_json",
        "deep_nesting",
        "nan",
        "infinity",
        "neg_infinity",
    ],
)
def test_bad_store_reads_are_rejected_without_blocking(store, service, tmp_path, kind, case):
    path, loader, expected_error, valid_bytes = _target_for_kind(store, service, kind)
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists() or path.is_symlink():
        path.unlink()

    if case == "live_symlink":
        backing = tmp_path / f"{kind}-valid.json"
        backing.write_bytes(valid_bytes)
        path.symlink_to(backing)
    elif case == "dangling_symlink":
        path.symlink_to(tmp_path / f"{kind}-missing.json")
    elif case == "fifo":
        if not hasattr(os, "mkfifo"):
            pytest.skip("FIFO requires POSIX")
        os.mkfifo(path)
    elif case == "directory":
        path.mkdir()
    elif case == "oversize":
        path.write_bytes(b" " * (MAX_STORE_FILE_BYTES + 1))
    elif case == "invalid_utf8":
        path.write_bytes(b"\xff\xfe\xfd")
    elif case == "malformed_json":
        path.write_bytes(b"{not valid json")
    elif case == "deep_nesting":
        path.write_bytes(b"[" * 200_000)
    elif case == "nan":
        path.write_bytes(b'{"value": NaN}')
    elif case == "infinity":
        path.write_bytes(b'{"value": Infinity}')
    elif case == "neg_infinity":
        path.write_bytes(b'{"value": -Infinity}')

    if case == "fifo":
        with pytest.raises(expected_error):
            _run_with_timeout(loader, timeout=10.0)
    else:
        with pytest.raises(expected_error) as exc_info:
            loader()
        if case in ("nan", "infinity", "neg_infinity"):
            assert "unsupported JSON constant" in str(exc_info.value)


def test_load_post_maps_from_dict_recursion_error_to_validation_error(service, store, monkeypatch):
    post = service.add_draft(title="Draft", text="Body", actor="tester")

    def explode(_raw):
        raise RecursionError("maximum recursion depth exceeded")

    monkeypatch.setattr(Post, "from_dict", classmethod(lambda cls, raw: explode(raw)))
    with pytest.raises(PostValidationError, match="nested too deeply"):
        store.load_post(post.id)


@pytest.mark.parametrize("kind", ["control", "post", "ledger"])
def test_store_file_size_boundary_and_oversize_replace(store, service, kind):
    path, loader, expected_error, valid_bytes = _target_for_kind(store, service, kind)
    path.parent.mkdir(parents=True, exist_ok=True)
    padded = valid_bytes + b" " * (MAX_STORE_FILE_BYTES - len(valid_bytes))
    assert len(padded) == MAX_STORE_FILE_BYTES
    path.write_bytes(padded)
    assert loader() is not None

    path.write_bytes(padded + b" ")
    with pytest.raises(expected_error):
        loader()


def test_replace_refuses_oversize_payload_and_preserves_existing_file(store):
    target = store.posts_dir / "bounded.json"
    store._create_exclusive(target, b"original")
    with pytest.raises(StoreError):
        store._replace(target, b"x" * (MAX_STORE_FILE_BYTES + 1))
    assert target.read_bytes() == b"original"
    assert not list(store.root.rglob("*.tmp"))


def test_missing_files_preserve_not_found_semantics(store):
    assert store.load_control() == ControlState()
    with pytest.raises(PostNotFoundError):
        store.load_post("missing-post")
    assert store.load_ledger_day(DAY) is None


def test_snapshot_reports_symlink_and_fifo_posts_as_invalid(service, store, tmp_path):
    good = service.add_draft(title="Good", text="Body", actor="tester")
    backing = tmp_path / "external-post.json"
    backing.write_bytes(store.post_path(good.id).read_bytes())
    (store.posts_dir / "linked-post.json").symlink_to(backing)
    expected_invalid = ["posts/linked-post.json"]
    if hasattr(os, "mkfifo"):
        os.mkfifo(store.posts_dir / "fifo-post.json")
        expected_invalid.append("posts/fifo-post.json")

    snapshot = _run_with_timeout(store.load_snapshot, timeout=10.0)
    assert [post.id for post in snapshot.posts] == [good.id]
    assert sorted(item.path for item in snapshot.invalid) == sorted(expected_invalid)


def test_claim_day_refuses_dangling_ledger_symlink(store, tmp_path):
    path = store.ledger_path(DAY)
    path.parent.mkdir(parents=True, exist_ok=True)
    missing = tmp_path / "dangling-ledger.json"
    path.symlink_to(missing)
    with pytest.raises(LedgerCorruptError):
        store.claim_day(DAY, entry(), 1)
    assert path.is_symlink()
    assert not missing.exists()


@pytest.mark.parametrize("bad_path", ["", "media/a\x00.png", "/etc/passwd"])
def test_media_file_rejects_empty_nul_and_absolute_paths(store, bad_path):
    with pytest.raises(StoreError):
        store.media_file(bad_path)


def test_media_file_rejects_absolute_path_even_inside_root(store):
    inside_abs = str((store.root / "media" / "a.png").resolve())
    with pytest.raises(StoreError):
        store.media_file(inside_abs)


@pytest.mark.parametrize(
    "bad_name",
    ["", ".", "..", "a..b", "sub/file.txt", "sub\\file.txt", "/etc/passwd", "bad\x00.txt"],
)
def test_initialize_rejects_unsafe_extra_files_before_creating_root(tmp_path, bad_name):
    fresh = tmp_path / "fresh-repo"
    with pytest.raises(StoreError):
        QueueStore(fresh).initialize({"good.txt": "ok", bad_name: "nope"})
    assert not fresh.exists()


def test_initialize_accepts_normal_extra_file_name(tmp_path):
    fresh = tmp_path / "good-repo"
    created = QueueStore(fresh).initialize({"README.md": "hello\n"})
    assert "README.md" in created
    assert (fresh / "README.md").read_text(encoding="utf-8") == "hello\n"


def test_find_ledger_entry_rejects_wrong_year_directory_and_noncanonical_stem(store):
    store.claim_day(DAY, entry("attempt-real"), 1)
    wrong_year = store.root / "ledger" / "2025" / f"{DAY.isoformat()}.json"
    wrong_year.parent.mkdir(parents=True, exist_ok=True)
    wrong_year.write_text(store.ledger_path(DAY).read_text(encoding="utf-8"), encoding="utf-8")
    with pytest.raises(LedgerCorruptError, match=f"2025/{DAY.isoformat()}.json"):
        store.find_ledger_entry("attempt-real")

    # Also fails when the matching year's file does not exist
    store.ledger_path(DAY).unlink()
    with pytest.raises(LedgerCorruptError, match=f"2025/{DAY.isoformat()}.json"):
        store.find_ledger_entry("attempt-real")
    wrong_year.unlink()

    compact = store.root / "ledger" / "2026" / "20261116.json"
    compact.write_text("{}", encoding="utf-8")
    with pytest.raises(LedgerCorruptError, match="2026/20261116.json"):
        store.find_ledger_entry("attempt-real")


@pytest.mark.parametrize("bad_limit", [True, False, 0, -1, 1.5])
def test_claim_day_rejects_invalid_max_per_day(store, bad_limit):
    with pytest.raises(StoreError):
        store.claim_day(DAY, entry(), bad_limit)  # type: ignore[arg-type]
    assert not store.ledger_path(DAY).exists()
