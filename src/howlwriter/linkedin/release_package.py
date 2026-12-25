"""Campaign release manifest builder, derived Markdown docs, verifier, and negative controls.

The manifest is not signed. It shows that a package is unchanged since sealing, not who sealed it.
"""

from __future__ import annotations

import errno
import hashlib
import json
import os
import re
import shutil
import stat
import tempfile
import unicodedata
import uuid
from contextlib import contextmanager, suppress
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Collection, Iterator, Mapping, Sequence

from howlwriter.linkedin.models import MediaRef, content_fingerprint

CAMPAIGN_MANIFEST_SCHEMA = "howlwriter.linkedin_campaign_manifest/v1"
DEFAULT_MANIFEST = "MANIFEST.json"
# What this module has written into a package. It alone decides what may be written again.
CREATED_RECORD = "CREATED_BY_HOWLWRITER.json"
_CREATED_SCHEMA = "howlwriter.linkedin_package_created/v1"
_DERIVED_DOCS = {"all_posts": "ALL_POSTS.md", "calendar": "CALENDAR.md"}
_HASH_CHUNK = 1024 * 1024
_MAX_LISTED = 10
_ALL_POSTS_MARKER = "Derived from canonical `post.txt` files ("
_CALENDAR_HEADER = "| Scheduled Date | Post ID | Word Count | Media Path | URL Count |"
_REPORT_OUTCOMES = ("passed", "not_machine_readable")
# The name of a file `_write_atomic` has not renamed yet. A run that was killed leaves it behind.
_UNFINISHED = re.compile(r"\.howlwriter-[0-9a-f]{32}\.tmp")
# A line of a post that can open a Markdown block which runs into the next post, or look like one.
_OPENS_BLOCK = re.compile(
    r" {0,3}(?:```|~~~|<(?:script|pre|style|textarea|!|\?)|#{1,6}(?:\s|$))", re.IGNORECASE
)


@dataclass(frozen=True)
class CampaignPostSpec:
    """One post entry inside a packaged LinkedIn campaign directory.

    The last four fields describe the queue post a package was materialized from. Only
    ``release-package --from-repo`` fills them.
    """

    id: str
    post_path: str
    urls: tuple[str, ...] = ()
    media_path: str | None = None
    alt_text_path: str | None = None
    scheduled_date: str | None = None
    state: str | None = None
    approval_current: bool | None = None
    queue_fingerprint: str | None = None
    queue_media_path: str | None = None


def _sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        while chunk := handle.read(_HASH_CHUNK):
            digest.update(chunk)
    return digest.hexdigest()


def _is_absent(error: OSError) -> bool:
    """True when the error says there is no such file, not that the file system failed."""
    # A name too long to exist can only come from a manifest or report that lists it.
    return isinstance(error, (FileNotFoundError, NotADirectoryError)) or error.errno == errno.ENAMETOOLONG


def _mode(path: Path, *, follow_symlinks: bool = True) -> int | None:
    """The mode of `path`, or None when there is nothing there.

    Raises OSError when that cannot be told. The `pathlib` and `os.path` tests answer False
    then (all of them from Python 3.14), which reads as "no such file".
    """
    try:
        return os.stat(path, follow_symlinks=follow_symlinks).st_mode
    except (FileNotFoundError, NotADirectoryError, ValueError):  # ValueError: a NUL in the name
        return None


def _is_regular_file(path: Path) -> bool:
    mode = _mode(path)
    return mode is not None and stat.S_ISREG(mode)


def _is_directory(path: Path) -> bool:
    mode = _mode(path)
    return mode is not None and stat.S_ISDIR(mode)


def _is_link(path: Path) -> bool:
    mode = _mode(path, follow_symlinks=False)
    return mode is not None and stat.S_ISLNK(mode)


def _norm(relpath: str) -> str:
    return Path(relpath).as_posix()


def resolve_inside(root: Path, relpath: str) -> Path:
    """Resolve a relative path, refusing anything that leaves `root`."""
    if not isinstance(relpath, str) or not relpath or relpath.startswith("/"):
        raise ValueError(f"path must be relative inside package: {relpath!r}")
    candidate = Path(relpath)
    if candidate.is_absolute() or ".." in candidate.parts:
        raise ValueError(f"path must not contain '..': {relpath!r}")
    root_resolved = root.resolve()
    resolved = (root_resolved / candidate).resolve()
    if resolved != root_resolved and root_resolved not in resolved.parents:
        raise ValueError(f"path escapes package root: {relpath!r}")
    return resolved


def _has_symlink_component(root_resolved: Path, relpath: str) -> bool:
    current = root_resolved
    for part in Path(relpath).parts:
        current = current / part
        if _is_link(current):
            return True
    return False


def resolve_writable_inside(root: Path, relpath: str) -> Path:
    """Like `resolve_inside`, for a file about to be written: no symlinks, a real parent."""
    root_resolved = root.resolve()
    resolved = resolve_inside(root_resolved, relpath)
    if _has_symlink_component(root_resolved, relpath):
        raise ValueError(f"path must not traverse or target a symlink: {relpath!r}")
    # Raises for a name the file system cannot take; pathlib may just answer "not there".
    with suppress(FileNotFoundError, NotADirectoryError):
        os.lstat(resolved)
    if resolved == root_resolved or _is_directory(resolved):
        raise ValueError(f"path must target a file, not a directory: {relpath!r}")
    for parent in resolved.parents:
        if parent == root_resolved:
            break
        if _mode(parent) is not None and not _is_directory(parent):
            raise ValueError(f"path runs through a file, not a directory: {relpath!r}")
    return resolved


def _write_atomic(target: Path, data: bytes) -> None:
    """Replace `target` in one step, so a symlink or hard link is never written through."""
    target.parent.mkdir(parents=True, exist_ok=True)
    temporary = target.parent / f".howlwriter-{uuid.uuid4().hex}.tmp"
    try:
        with open(temporary, "xb") as handle:
            handle.write(data)
        os.replace(temporary, target)
    except OSError as error:
        # Name the file that was wanted, not the temporary one.
        raise OSError(error.errno, error.strerror, str(target)) from error
    finally:
        # A failure here must not hide the first one; the next run removes what is left.
        with suppress(OSError):
            temporary.unlink(missing_ok=True)


def _is_unfinished(relpath: str) -> bool:
    return _UNFINISHED.fullmatch(Path(relpath).name) is not None


def _raise_walk_error(error: OSError) -> None:
    raise error


def _scan_tree(root: Path) -> tuple[list[str], list[str], list[str]]:
    """Relative (files, symlinks, other entries) below `root`. Symlinks are never followed."""
    files: list[str] = []
    links: list[str] = []
    others: list[str] = []
    if not _is_directory(root):
        return files, links, others
    for current, dirnames, filenames in os.walk(root, onerror=_raise_walk_error, followlinks=False):
        for name in [*dirnames, *filenames]:
            path = Path(current) / name
            rel = path.relative_to(root).as_posix()
            if _is_link(path):
                links.append(rel)
            elif name in filenames:
                (files if _is_regular_file(path) else others).append(rel)
    return sorted(files), sorted(links), sorted(others)


def _read_bytes(
    root: Path, relpath: str, planned: Mapping[str, bytes] | None = None, what: str = "file"
) -> bytes:
    """The bytes of a package file, or the bytes about to be written there."""
    path = resolve_inside(root, relpath)
    if planned is not None and _norm(relpath) in planned:
        return planned[_norm(relpath)]
    if not _is_regular_file(path):
        raise FileNotFoundError(f"{what} not found: {relpath}")
    return path.read_bytes()


def _read_text_exact(
    root: Path, relpath: str, planned: Mapping[str, bytes] | None = None, what: str = "file"
) -> str:
    try:
        return _read_bytes(root, relpath, planned, what).decode("utf-8")
    except UnicodeDecodeError:
        # The codec's own message names no file.
        raise ValueError(f"{what} is not UTF-8 text: {relpath}") from None


def _count_words(text: str) -> int:
    return len(text.split())


def _read_post_body(
    root: Path, spec: CampaignPostSpec, planned: Mapping[str, bytes] | None = None
) -> str:
    """The post text stripped, for display and word counts only."""
    return _read_text_exact(root, spec.post_path, planned, "post file").strip()


def _fenced_if_needed(body: str) -> str:
    """`body`, as a `text` block when it could otherwise swallow or imitate the posts after it."""
    if not any(_OPENS_BLOCK.match(line) for line in body.splitlines()):
        return body
    fence = "`" * max([3, *(len(run) + 1 for run in re.findall("`+", body))])
    return f"{fence}text\n{body}\n{fence}"


def _shows_nothing(text: str) -> bool:
    """Whether a text holds nothing but white space and invisible (format, control) characters."""
    return all(char.isspace() or unicodedata.category(char) in ("Cf", "Cc") for char in text)


def _named_paths(spec: CampaignPostSpec) -> list[str]:
    return [
        _norm(path) for path in (spec.post_path, spec.media_path, spec.alt_text_path) if path is not None
    ]


def _compute_post_fingerprints(
    root: Path, spec: CampaignPostSpec, planned: Mapping[str, bytes] | None = None
) -> tuple[str, str | None, str | None]:
    """(package content fingerprint, media SHA-256, fingerprint as the queue computes it)."""
    text = _read_text_exact(root, spec.post_path, planned, "post file")
    alt_text = ""
    if spec.alt_text_path is not None:
        alt_text = _read_text_exact(root, spec.alt_text_path, planned, "alt text file")
    media_sha: str | None = None
    if spec.media_path is not None:
        media_sha = _sha256_bytes(_read_bytes(root, spec.media_path, planned, "media file"))

    def fingerprint(media_path: str | None) -> str:
        media: list[MediaRef] = []
        if media_path is not None and media_sha is not None:
            media.append(MediaRef(path=media_path, sha256=media_sha, alt_text=alt_text))
        return content_fingerprint(text, spec.urls, media)

    package_media: str | None = None
    if spec.media_path is not None:
        slug = spec.id.lower().replace("_", "-")
        package_media = f"media/{slug}/{Path(spec.media_path).name}"
    queued = fingerprint(spec.queue_media_path) if spec.queue_fingerprint is not None else None
    return fingerprint(package_media), media_sha, queued


def render_all_posts_markdown(
    package_dir: Path,
    posts: Sequence[CampaignPostSpec],
    *,
    title: str = "Campaign Posts",
    planned: Mapping[str, bytes] | None = None,
) -> str:
    """Render derived ALL_POSTS.md directly from canonical post.txt files."""
    root = package_dir.resolve()
    sections: list[str] = []
    total_words = 0

    for spec in posts:
        body = _read_post_body(root, spec, planned)
        words = _count_words(body)
        total_words += words
        scheduled = spec.scheduled_date or "unscheduled"
        media_display = f"`{_norm(spec.media_path)}`" if spec.media_path else "none"
        lines = [
            f"## {spec.id}",
            "",
            f"- **Scheduled date:** {scheduled}",
            f"- **Word count:** {words}",
            f"- **Source:** `{_norm(spec.post_path)}`",
            f"- **Media:** {media_display}",
        ]
        if spec.urls:
            lines.append(f"- **URLs ({len(spec.urls)}):**")
            for url in spec.urls:
                lines.append(f"  - {url}")
        else:
            lines.append("- **URLs (0):** none")
        lines.extend(["", _fenced_if_needed(body)])
        sections.append("\n".join(lines))

    header = [
        f"# {title}",
        "",
        f"{_ALL_POSTS_MARKER}{len(posts)} post(s), {total_words} words total).",
    ]
    if sections:
        return "\n".join(header) + "\n\n" + "\n\n---\n\n".join(sections) + "\n"
    return "\n".join(header) + "\n"


def _cell(value: str, *, code: bool = False) -> str:
    """`value` as one Markdown table cell, in a code span when that can hold it unchanged."""
    flat = " ".join(value.splitlines())
    if code and "`" not in flat and "\\" not in flat:
        return "`" + flat.replace("|", "\\|") + "`"
    return flat.replace("\\", "\\\\").replace("`", "\\`").replace("|", "\\|")


def render_calendar_markdown(
    package_dir: Path,
    posts: Sequence[CampaignPostSpec],
    *,
    title: str = "Campaign Calendar",
    planned: Mapping[str, bytes] | None = None,
) -> str:
    """Render derived CALENDAR.md with exact word counts computed from canonical post.txt files."""
    root = package_dir.resolve()
    ordered = sorted(
        posts,
        key=lambda spec: (spec.scheduled_date is None, spec.scheduled_date or "", spec.id),
    )

    lines = [
        f"# {title}",
        "",
        _CALENDAR_HEADER,
        "| --- | --- | ---: | --- | ---: |",
    ]
    total_words = 0
    for spec in ordered:
        words = _count_words(_read_post_body(root, spec, planned))
        total_words += words
        scheduled = _cell(spec.scheduled_date or "unscheduled")
        media_cell = _cell(_norm(spec.media_path), code=True) if spec.media_path else "none"
        lines.append(
            f"| {scheduled} | {_cell(spec.id, code=True)} | {words} | {media_cell} | {len(spec.urls)} |"
        )

    lines.extend(["", f"Total posts: {len(ordered)} | Total words: {total_words}"])
    return "\n".join(lines) + "\n"


_RENDERERS = {"all_posts": render_all_posts_markdown, "calendar": render_calendar_markdown}


def _doc_is_ours(kind: str, data: bytes) -> bool:
    """True when the file has the layout this module writes, even if later hand edited."""
    lines = [line.rstrip("\r") for line in data.decode("utf-8", errors="replace").split("\n")]
    if len(lines) < 3:
        return False
    if kind == "all_posts":
        return lines[2].startswith(_ALL_POSTS_MARKER)
    return lines[2] == _CALENDAR_HEADER


def _is_digest_map(value: Any) -> bool:
    return isinstance(value, dict) and all(isinstance(item, str) for item in value.values())


def _read_record(root: Path) -> tuple[dict[str, str], dict[str, str] | None] | None:
    """(files, pending) as recorded; ({}, None) without a record, None if the file is foreign.

    `pending` is there only while a run is writing, or after one was interrupted.
    """
    path = root / CREATED_RECORD
    mode = _mode(path, follow_symlinks=False)
    if mode is None:
        return {}, None
    if not stat.S_ISREG(mode):
        return None
    try:
        data = json.loads(path.read_bytes().decode("utf-8"))
    except (ValueError, RecursionError):
        return None
    if not isinstance(data, dict) or data.get("schema") != _CREATED_SCHEMA:
        return None
    files, pending = data.get("files"), data.get("pending")
    if not _is_digest_map(files) or not (pending is None or _is_digest_map(pending)):
        return None
    return files, pending


def _load_created(root: Path) -> dict[str, str] | None:
    """{path: SHA-256 last written}; {} without a record, None if the file is foreign.

    A file that an interrupted run finished has the digest the record holds as pending.
    """
    record = _read_record(root)
    if record is None:
        return None
    files, pending = record
    for rel, digest in (pending or {}).items():
        try:
            target = resolve_writable_inside(root, rel)
        except ValueError:
            continue
        if _is_regular_file(target) and _sha256_file(target) == digest:
            files[rel] = digest
    return files


def _record_bytes(created: Mapping[str, str], pending: Mapping[str, str] | None = None) -> bytes:
    record: dict[str, Any] = {"schema": _CREATED_SCHEMA, "files": dict(sorted(created.items()))}
    if pending is not None:
        record["pending"] = dict(sorted(pending.items()))
    return (json.dumps(record, indent=2) + "\n").encode("utf-8")


def _settle(root: Path) -> None:
    """Once the checks have passed: clear away what an interrupted run left."""
    for rel in _scan_tree(root)[0]:
        if _is_unfinished(rel):
            (root / rel).unlink(missing_ok=True)
    record = _read_record(root)
    if record is not None and record[1] is not None:
        _write_atomic(root / CREATED_RECORD, _record_bytes(_load_created(root) or {}))


def _pending_writes(root: Path, writes: Mapping[str, bytes]) -> dict[str, bytes]:
    """The files of `writes` whose content is not in the package yet."""
    pending: dict[str, bytes] = {}
    for rel, data in writes.items():
        target = resolve_writable_inside(root, rel)
        if not (_is_regular_file(target) and target.read_bytes() == data):
            pending[_norm(rel)] = data
    return pending


def _write_and_record(root: Path, writes: Mapping[str, bytes]) -> None:
    """Write the files that differ, and record exactly those as written by this module.

    The record names the coming digests before the first file changes, so a run that is
    killed part way can still tell its own files from anyone else's.
    """
    pending = _pending_writes(root, writes)
    if pending and _read_record(root) is None:
        raise ValueError(f"WOULD_OVERWRITE: {CREATED_RECORD} was not written by this command")
    _settle(root)
    if not pending:
        return
    record_path = root / CREATED_RECORD
    had_record = _mode(record_path, follow_symlinks=False) is not None
    created = _load_created(root) or {}
    digests = {rel: _sha256_bytes(data) for rel, data in pending.items()}
    _write_atomic(record_path, _record_bytes(created, digests))
    try:
        for rel, data in pending.items():
            _write_atomic(resolve_writable_inside(root, rel), data)
            created[rel] = digests[rel]
    except OSError:
        # Leave the record as true as possible. If that fails too, `pending` still covers it.
        with suppress(OSError):
            if had_record or created:
                _write_atomic(record_path, _record_bytes(created))
            else:
                record_path.unlink()
        raise
    _write_atomic(record_path, _record_bytes(created))


def _foreign_doc_errors(root: Path, docs: Mapping[str, tuple[str, bytes]]) -> list[str]:
    """`docs` maps kind to (path, fresh render). A generated doc may be edited and renewed."""
    created = _load_created(root) or {}
    errors: list[str] = []
    for kind, (rel, fresh) in docs.items():
        target = resolve_writable_inside(root, rel)
        if not _is_regular_file(target):
            continue
        current = target.read_bytes()
        if current != fresh and not (_norm(rel) in created and _doc_is_ours(kind, current)):
            errors.append(
                f"WOULD_OVERWRITE: {rel} was not written by this command; move it aside, "
                "then use --generate-docs"
            )
    return errors


def generate_campaign_docs(
    package_dir: Path,
    posts: Sequence[CampaignPostSpec],
    *,
    all_posts_relpath: str = "ALL_POSTS.md",
    calendar_relpath: str = "CALENDAR.md",
) -> dict[str, Any]:
    """Generate ALL_POSTS.md and CALENDAR.md inside package_dir from canonical post.txt files."""
    root = package_dir.resolve()
    all_posts_target = resolve_writable_inside(root, all_posts_relpath)
    calendar_target = resolve_writable_inside(root, calendar_relpath)
    if all_posts_target == calendar_target:
        raise ValueError("all_posts_relpath and calendar_relpath must be distinct files")
    all_posts_md = render_all_posts_markdown(root, posts).encode("utf-8")
    calendar_md = render_calendar_markdown(root, posts).encode("utf-8")
    foreign = _foreign_doc_errors(
        root,
        {
            "all_posts": (all_posts_relpath, all_posts_md),
            "calendar": (calendar_relpath, calendar_md),
        },
    )
    if foreign:
        raise ValueError("; ".join(foreign))
    word_counts = {spec.id: _count_words(_read_post_body(root, spec)) for spec in posts}

    _write_and_record(root, {all_posts_relpath: all_posts_md, calendar_relpath: calendar_md})

    return {
        "all_posts_path": _norm(all_posts_relpath),
        "calendar_path": _norm(calendar_relpath),
        "post_count": len(posts),
        "word_counts": word_counts,
    }


def _load_our_manifest(path: Path) -> dict[str, Any] | None:
    """The manifest at `path` when it is one of this schema, else None."""
    if not _is_regular_file(path):
        return None
    try:
        data = json.loads(path.read_bytes().decode("utf-8"))
    except (ValueError, RecursionError):
        return None
    if isinstance(data, dict) and data.get("schema") == CAMPAIGN_MANIFEST_SCHEMA:
        return data
    return None


def write_package_files(package_dir: Path, planned: Mapping[str, bytes]) -> None:
    """Write materialized files. `preflight_campaign` decides first whether that is allowed."""
    package_dir.mkdir(parents=True, exist_ok=True)
    _write_and_record(package_dir.resolve(), planned)


def _report_content(root: Path, rel: str, planned: Mapping[str, bytes]) -> bytes | None:
    """The bytes a report lists a digest for, or None when there is no such package file."""
    try:
        return _read_bytes(root, rel, planned)
    except ValueError:
        return None
    except OSError as error:
        if not _is_absent(error):
            raise
        return None


def _judge_report(
    root: Path,
    rel: str,
    data: bytes,
    media_paths: Sequence[str],
    planned: Mapping[str, bytes],
    unsettled: Collection[str],
) -> tuple[str | None, list[str]]:
    """(outcome, errors) for a non-empty required report."""
    if not rel.lower().endswith(".json"):
        return "not_machine_readable", []
    try:
        report = json.loads(data.decode("utf-8-sig"))  # Windows editors add a byte order mark
    except (ValueError, RecursionError):
        return None, [f"REPORT_NOT_PASSED: {rel} is not valid JSON"]
    if not isinstance(report, dict):
        return None, [f"REPORT_NOT_PASSED: {rel} is not a JSON object"]

    signals = [key for key in ("passed", "ok", "status") if key in report]
    if not signals:
        return None, [f"REPORT_NOT_PASSED: {rel} has no passed, ok or status signal"]
    for key in signals:
        value = report[key]
        if key == "status":
            positive = isinstance(value, str) and value.lower() in ("ok", "passed")
        else:
            positive = value is True
        if not positive:
            return None, [f"REPORT_NOT_PASSED: {rel} says {key}={json.dumps(value)[:80]}"]

    items = report.get("items", [])
    dom_qa = report.get("dom_qa")
    dom_items = dom_qa.get("items", []) if isinstance(dom_qa, dict) else []
    if not isinstance(items, list) or not isinstance(dom_items, list):
        return None, [f"REPORT_NOT_PASSED: {rel} has items that are not a list"]

    errors: list[str] = []
    covered: set[str] = set()
    for position, entry in enumerate([*items, *dom_items]):
        if not isinstance(entry, dict) or "path" not in entry or "sha256" not in entry:
            continue
        path, digest = entry["path"], entry["sha256"]
        if isinstance(path, str) and _is_unfinished(path):
            errors.append(f"REPORT_OUTDATED: {rel} lists {path}, an unfinished write that a run removes")
            continue
        if isinstance(path, str) and _norm(path) in unsettled:
            errors.append(f"REPORT_OUTDATED: {rel} lists a digest of {path}, which this run writes")
            continue
        content = _report_content(root, path, planned) if isinstance(path, str) else None
        if content is None or _sha256_bytes(content) != digest:
            errors.append(f"REPORT_OUTDATED: {rel} does not match the current {str(path)!r}")
        elif position < len(items):
            covered.add(_norm(path))
    if "items" in report:
        for media in media_paths:
            if media not in covered:
                errors.append(f"REPORT_INCOMPLETE: {rel} does not cover {media}")
    return (None if errors else "passed"), errors


def _check_required_reports(
    root: Path,
    required_reports: Sequence[str],
    media_paths: Sequence[str] = (),
    planned: Mapping[str, bytes] | None = None,
    unsettled: Collection[str] = (),
) -> tuple[list[str], list[str], list[dict[str, str]]]:
    """(missing report paths, refusal messages, records for the manifest).

    `planned` holds content this run is about to write. `unsettled` names files it writes
    with content that is not known yet, so no report can vouch for them.
    """
    planned = planned or {}
    missing: list[str] = []
    errors: list[str] = []
    records: list[dict[str, str]] = []
    seen: set[str] = set()
    for rel in required_reports:
        if _norm(rel) in seen:
            continue
        seen.add(_norm(rel))
        try:
            resolved = resolve_inside(root, rel)
        except ValueError as err:
            missing.append(rel)
            errors.append(f"invalid required report path {rel!r}: {err}")
            continue
        if _has_symlink_component(root, rel):
            missing.append(rel)
            errors.append(f"required report must not be a symlink: {rel}")
            continue
        # Judged as this run leaves it, but it must exist: a run cannot supply its own report.
        if not _is_regular_file(resolved):
            missing.append(rel)
            errors.append(f"missing required report: {rel}")
            continue
        data = _read_bytes(root, rel, planned)
        if not data:
            errors.append(f"REPORT_EMPTY: {rel}")
            continue
        outcome, problems = _judge_report(root, _norm(rel), data, media_paths, planned, unsettled)
        errors.extend(problems)
        if outcome is not None:
            records.append({"path": _norm(rel), "sha256": _sha256_bytes(data), "outcome": outcome})
    return missing, errors, records


def _listing(items: Sequence[str]) -> str:
    shown = ", ".join(items[:_MAX_LISTED])
    if len(items) > _MAX_LISTED:
        shown += f", and {len(items) - _MAX_LISTED} more"
    return shown


def _same_file(first: Path, second: Path) -> bool:
    if first == second:
        return True
    try:
        return first.samefile(second)
    except OSError as error:
        if not _is_absent(error):
            raise  # "cannot tell" must not let a reserved file pass as another one
        return False


def reserved_paths(
    posts: Sequence[CampaignPostSpec],
    required_reports: Sequence[str] = (),
    *,
    visual_qa_relpath: str | None = None,
    exact_tree: bool = False,
) -> list[str]:
    """Files and directories of a package that the manifest may not take.

    With `exact_tree` that is all of POSTS/ and media/, so `posts` need not be known yet.
    """
    paths = [rel for spec in posts for rel in _named_paths(spec)]
    paths += [*_DERIVED_DOCS.values(), *required_reports, CREATED_RECORD]
    if visual_qa_relpath is not None:
        paths.append(visual_qa_relpath)
    if exact_tree:
        paths += ["POSTS", "media"]
    return paths


def _manifest_path_errors(root: Path, manifest_relpath: str, reserved: Sequence[str]) -> list[str]:
    target = resolve_writable_inside(root, manifest_relpath)
    if not manifest_relpath.lower().endswith(".json"):
        return [f"MANIFEST_PATH: {manifest_relpath} must end in .json"]
    for rel in reserved:
        try:
            other = resolve_inside(root, rel)
        except (OSError, ValueError):
            continue
        if _same_file(target, other) or other in target.parents:
            return [f"MANIFEST_PATH: {manifest_relpath} is reserved for the package ({rel})"]
    if _mode(target) is not None and _load_our_manifest(target) is None:
        return [f"MANIFEST_PATH: {manifest_relpath} exists and is not a campaign manifest"]
    return []


def preflight_campaign(
    package_dir: Path,
    posts: Sequence[CampaignPostSpec],
    *,
    manifest_relpath: str = DEFAULT_MANIFEST,
    required_reports: Sequence[str] = (),
    generate_docs: bool = False,
    planned: Mapping[str, bytes] | None = None,
    exact_tree: bool = False,
    visual_qa_relpath: str | None = None,
) -> tuple[list[str], list[str], list[dict[str, str]]]:
    """Every reason to refuse a seal, found without writing anything.

    `planned` holds files about to be materialized. `exact_tree` also refuses any
    unclaimed file below POSTS/ or media/. Returns (errors, missing reports, report
    records). Unsafe or missing post files raise.
    """
    root = package_dir.resolve()
    planned = dict(planned or {})
    if _mode(root) is not None and not _is_directory(root):
        raise ValueError(f"package path is not a directory: {package_dir}")
    files, links, others = _scan_tree(root)
    errors = [f"UNSAFE_SYMLINK: {rel}" for rel in links]
    errors += [f"UNSUPPORTED_FILE: {rel}" for rel in others]
    if not posts:
        errors.append("NO_POSTS: a package needs at least one post")
    ids = [spec.id for spec in posts]
    if len(set(ids)) != len(ids):
        errors.append("DUPLICATE_POST_ID: post ids must be unique")

    media_paths = [_norm(spec.media_path) for spec in posts if spec.media_path is not None]
    if links or others:
        missing, report_errors, records = _check_required_reports(
            root, required_reports, media_paths, planned
        )
        return errors + report_errors, missing, records

    claimed: set[str] = set()
    for spec in posts:
        # Reads every file the post names, so a missing or unreadable one raises here.
        _fingerprint, _media_sha, queued = _compute_post_fingerprints(root, spec, planned)
        if queued != spec.queue_fingerprint:
            errors.append(
                f"QUEUE_FINGERPRINT_MISMATCH: {spec.id} (the packaged files differ from the queue post)"
            )
        claimed.update(_named_paths(spec))
        if _shows_nothing(_read_post_body(root, spec, planned)):
            errors.append(f"EMPTY_POST: {_norm(spec.post_path)}")

    errors += [
        f"RESERVED_NAME: {rel} is named like an unfinished write of this command"
        for rel in sorted({*claimed, *map(_norm, required_reports), _norm(manifest_relpath)})
        if _is_unfinished(rel)
    ]
    docs = _DERIVED_DOCS
    created = _load_created(root)
    # A report is judged against what the package will hold once this run has written it, so
    # that an outdated one is refused now and not after the files have changed.
    upcoming = dict(planned)
    if generate_docs:
        for kind, rel in docs.items():
            upcoming[rel] = _RENDERERS[kind](root, posts, planned=planned).encode("utf-8")
    pending = _pending_writes(root, upcoming)
    record = _read_record(root)
    interrupted = record is not None and record[1] is not None
    if (pending or interrupted) and created is not None:
        digests = {rel: _sha256_bytes(data) for rel, data in pending.items()}
        upcoming[CREATED_RECORD] = _record_bytes({**created, **digests})
    unsettled = {_norm(manifest_relpath)}
    if visual_qa_relpath is not None:
        unsettled |= {_norm(visual_qa_relpath), CREATED_RECORD}
    missing, report_errors, records = _check_required_reports(
        root, required_reports, media_paths, upcoming, unsettled
    )
    reserved = reserved_paths(
        posts, required_reports, visual_qa_relpath=visual_qa_relpath, exact_tree=exact_tree
    )
    errors += _manifest_path_errors(root, manifest_relpath, reserved)
    errors += report_errors
    errors += [
        f"REPORT_REWRITTEN: this run would replace {rel}, so it cannot be a required report"
        for rel in dict.fromkeys(required_reports)
        if _norm(rel) in pending
    ]

    leftovers = [
        rel
        for rel in files
        if rel not in claimed
        and not _is_unfinished(rel)
        and (Path(rel).name == "post.txt" or (exact_tree and rel.startswith(("POSTS/", "media/"))))
    ]
    if leftovers:
        errors.append(
            f"LEFTOVER_FILES: no listed post claims {_listing(leftovers)}; "
            "remove them or use an empty directory"
        )

    if planned or generate_docs or visual_qa_relpath is not None:
        if created is None:
            errors.append(f"WOULD_OVERWRITE: {CREATED_RECORD} was not written by this command")
        elif CREATED_RECORD in claimed:
            errors.append(f"WOULD_OVERWRITE: {CREATED_RECORD} is a file of a post")
    created = created or {}

    def changed_since_written(rel: str) -> bool:
        target = resolve_writable_inside(root, rel)
        return _is_regular_file(target) and created.get(_norm(rel)) != _sha256_file(target)

    for rel, data in planned.items():
        target = resolve_writable_inside(root, rel)
        if changed_since_written(rel) and target.read_bytes() != data:
            errors.append(
                f"WOULD_OVERWRITE: {rel} differs and this command did not write it as it is now; "
                "remove it or use an empty directory"
            )

    if visual_qa_relpath is not None:
        if visual_qa_relpath in claimed:
            errors.append(f"WOULD_OVERWRITE: {visual_qa_relpath} is a file of a post")
        elif changed_since_written(visual_qa_relpath):
            errors.append(
                f"WOULD_OVERWRITE: {visual_qa_relpath} was not written by this command; move it aside"
            )

    if generate_docs:
        clashes = sorted(claimed & set(docs.values()))
        errors += [f"WOULD_OVERWRITE: {rel} is a file of a post" for rel in clashes]
        errors += _foreign_doc_errors(root, {kind: (rel, upcoming[rel]) for kind, rel in docs.items()})
    else:
        for kind, rel in docs.items():
            target = resolve_inside(root, rel)
            if not _is_regular_file(target):
                continue
            fresh = _RENDERERS[kind](root, posts, planned=planned).encode("utf-8")
            current = target.read_bytes()
            if current != fresh:
                hint = "regenerate it with --generate-docs"
                if rel not in created or not _doc_is_ours(kind, current):
                    hint = "move it aside, then use --generate-docs"
                errors.append(f"DERIVED_DOC_DRIFT: {rel} (differs from the listed posts; {hint})")
    return errors, missing, records


def build_campaign_manifest(
    package_dir: Path,
    posts: Sequence[CampaignPostSpec],
    *,
    manifest_relpath: str = DEFAULT_MANIFEST,
    required_reports: Sequence[str] = (),
) -> dict[str, Any]:
    """Build a SHA-256 campaign manifest tied to each post's canonical content_fingerprint.

    Raises ValueError when `preflight_campaign` finds a reason to refuse.
    """
    root = package_dir.resolve()
    errors, _missing, reports = preflight_campaign(
        root,
        posts,
        manifest_relpath=manifest_relpath,
        required_reports=required_reports,
    )
    if errors:
        raise ValueError("; ".join(errors))
    _settle(root)

    post_entries: list[dict[str, Any]] = []
    for spec in posts:
        fingerprint, media_sha, _queued = _compute_post_fingerprints(root, spec)
        post_entries.append(
            {
                "id": spec.id,
                "post_path": _norm(spec.post_path),
                "urls": list(spec.urls),
                "media_path": _norm(spec.media_path) if spec.media_path else None,
                "alt_text_path": _norm(spec.alt_text_path) if spec.alt_text_path else None,
                "scheduled_date": spec.scheduled_date,
                "state": spec.state,
                "approval_current": spec.approval_current,
                "queue_fingerprint": spec.queue_fingerprint,
                "queue_media_path": spec.queue_media_path,
                "media_sha256": media_sha,
                "content_fingerprint": fingerprint,
            }
        )

    manifest_rel = _norm(manifest_relpath)
    files: dict[str, dict[str, Any]] = {}
    for rel in _scan_tree(root)[0]:
        if rel != manifest_rel:
            path = root / rel
            files[rel] = {"bytes": path.stat().st_size, "sha256": _sha256_file(path)}

    return {
        "schema": CAMPAIGN_MANIFEST_SCHEMA,
        "generated_at_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "post_count": len(post_entries),
        "file_count": len(files),
        "derived_documents": {kind: rel for kind, rel in _DERIVED_DOCS.items() if rel in files},
        "reports": reports,
        "posts": post_entries,
        "files": files,
    }


def write_campaign_manifest(manifest: dict[str, Any], path: Path) -> None:
    """Atomically write a campaign manifest, never over a file that is not one."""
    if _is_link(path) or (_mode(path) is not None and _load_our_manifest(path) is None):
        raise ValueError(f"refusing to replace a file that is not a campaign manifest: {path}")
    _write_atomic(path, (json.dumps(manifest, indent=2) + "\n").encode("utf-8"))


def _is_count(value: Any) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def _shape_errors(manifest: dict[str, Any]) -> list[str]:
    """Type errors that make the rest of the manifest unsafe to read."""
    errors: list[str] = []
    for key in ("post_count", "file_count"):
        if not _is_count(manifest.get(key)):
            errors.append(f"MALFORMED_MANIFEST: {key} must be an integer")
    generated = manifest.get("generated_at_utc")
    if not isinstance(generated, str) or not generated:
        errors.append("MALFORMED_MANIFEST: generated_at_utc must be a non-empty string")

    files = manifest.get("files")
    if not isinstance(files, dict):
        errors.append("MALFORMED_MANIFEST: files must be an object")
    else:
        for rel, meta in files.items():
            if not (
                isinstance(meta, dict)
                and isinstance(meta.get("sha256"), str)
                and _is_count(meta.get("bytes"))
            ):
                errors.append(f"MALFORMED_MANIFEST: files entry {rel!r} needs sha256 and bytes")

    posts = manifest.get("posts")
    if not isinstance(posts, list):
        errors.append("MALFORMED_MANIFEST: posts must be a list")
        posts = []
    for index, entry in enumerate(posts):
        label = f"MALFORMED_MANIFEST: posts[{index}]"
        if not isinstance(entry, dict):
            errors.append(f"{label} must be an object")
            continue
        for key in ("id", "post_path", "content_fingerprint"):
            if not isinstance(entry.get(key), str) or not entry[key]:
                errors.append(f"{label}.{key} must be a non-empty string")
        urls = entry.get("urls")
        if not isinstance(urls, list) or not all(isinstance(url, str) for url in urls):
            errors.append(f"{label}.urls must be a list of strings")
        for key in (
            "media_path",
            "alt_text_path",
            "scheduled_date",
            "media_sha256",
            "state",
            "queue_fingerprint",
            "queue_media_path",
        ):
            if entry.get(key) is not None and not isinstance(entry[key], str):
                errors.append(f"{label}.{key} must be a string or null")
        if entry.get("approval_current") is not None and not isinstance(entry["approval_current"], bool):
            errors.append(f"{label}.approval_current must be true, false or null")

    docs = manifest.get("derived_documents")
    if not isinstance(docs, dict) or not all(
        kind in _RENDERERS and isinstance(rel, str) for kind, rel in docs.items()
    ):
        errors.append("MALFORMED_MANIFEST: derived_documents must name all_posts and calendar files")

    reports = manifest.get("reports")
    if not isinstance(reports, list) or not all(
        isinstance(item, dict)
        and isinstance(item.get("path"), str)
        and isinstance(item.get("sha256"), str)
        and item.get("outcome") in _REPORT_OUTCOMES
        for item in reports
    ):
        errors.append("MALFORMED_MANIFEST: reports must list path, sha256 and outcome")
    return errors


def _result(errors: list[str], checked_files: int = 0, checked_posts: int = 0) -> dict[str, Any]:
    return {
        "ok": not errors,
        # Backslash-escape unpaired surrogates so every message can be printed.
        "errors": [item.encode("utf-8", "backslashreplace").decode("utf-8") for item in errors],
        "checked_files": checked_files,
        "checked_posts": checked_posts,
    }


def verify_campaign_manifest(package_dir: Path, manifest_path: Path) -> dict[str, Any]:
    """Verify inventory, digests, post fingerprints, derived documents and report records.

    Raises OSError when the file system fails: that is not a finding about the package.
    """
    try:
        return _verify_manifest(package_dir.resolve(), manifest_path)
    except (ValueError, RuntimeError) as error:  # RuntimeError: symlink loop, deep JSON
        return _result([f"VERIFY_ERROR: {type(error).__name__}: {error}"])
    except OSError as error:
        if not _is_absent(error):
            raise
        return _result([f"VERIFY_ERROR: {type(error).__name__}: {error}"])


def _verify_manifest(root: Path, manifest_path: Path) -> dict[str, Any]:
    if not _is_regular_file(manifest_path):
        return _result(["missing manifest"])
    try:
        manifest = json.loads(manifest_path.read_bytes().decode("utf-8"))
    except (ValueError, RecursionError) as error:
        return _result([f"invalid manifest JSON ({type(error).__name__})"])
    if not isinstance(manifest, dict):
        return _result(["manifest JSON root must be an object"])

    errors: list[str] = []
    if manifest.get("schema") != CAMPAIGN_MANIFEST_SCHEMA:
        errors.append(f"unexpected manifest schema: {manifest.get('schema')!r}")
    shape = _shape_errors(manifest)
    if shape:
        return _result(errors + shape)

    mresolved = manifest_path.resolve()
    own_rel = mresolved.relative_to(root).as_posix() if root in mresolved.parents else None
    files, links, others = _scan_tree(root)
    errors += [f"UNSAFE_SYMLINK: {rel}" for rel in links]
    errors += [f"UNSUPPORTED_FILE: {rel}" for rel in others]
    actual = {rel for rel in files if rel != own_rel}
    recorded: dict[str, dict[str, Any]] = manifest["files"]
    errors += [f"MISSING_FILE: {rel}" for rel in sorted(set(recorded) - actual)]
    errors += [f"UNEXPECTED_FILE: {rel}" for rel in sorted(actual - set(recorded))]

    checked_files = 0
    for rel in sorted(actual & set(recorded)):
        checked_files += 1
        path = root / rel
        if _sha256_file(path) != recorded[rel]["sha256"]:
            errors.append(f"DIGEST_MISMATCH: {rel}")
        if path.stat().st_size != recorded[rel]["bytes"]:
            errors.append(f"SIZE_MISMATCH: {rel}")

    posts: list[dict[str, Any]] = manifest["posts"]
    if not posts:
        errors.append("NO_POSTS: a package needs at least one post")
    if manifest["post_count"] != len(posts):
        errors.append("POST_COUNT_MISMATCH")
    if manifest["file_count"] != len(recorded):
        errors.append("FILE_COUNT_MISMATCH")
    if len({entry["id"] for entry in posts}) != len(posts):
        errors.append("DUPLICATE_POST_ID: post ids must be unique")

    specs: list[CampaignPostSpec] = []
    checked_posts = 0
    for entry in posts:
        checked_posts += 1
        spec = CampaignPostSpec(
            id=entry["id"],
            post_path=entry["post_path"],
            urls=tuple(entry["urls"]),
            media_path=entry.get("media_path"),
            alt_text_path=entry.get("alt_text_path"),
            scheduled_date=entry.get("scheduled_date"),
            state=entry.get("state"),
            approval_current=entry.get("approval_current"),
            queue_fingerprint=entry.get("queue_fingerprint"),
            queue_media_path=entry.get("queue_media_path"),
        )
        specs.append(spec)
        errors += [
            f"UNLISTED_POST_FILE: {spec.id}: {rel}" for rel in _named_paths(spec) if rel not in recorded
        ]
        try:
            fingerprint, media_sha, queued = _compute_post_fingerprints(root, spec)
        except (OSError, ValueError, RuntimeError) as error:
            if isinstance(error, OSError) and not _is_absent(error):
                raise
            errors.append(f"POST_READ_ERROR: {spec.id}: {error}")
            continue
        if fingerprint != entry["content_fingerprint"]:
            errors.append(f"CONTENT_FINGERPRINT_MISMATCH: {spec.id}")
        if media_sha != entry.get("media_sha256"):
            errors.append(f"MEDIA_DIGEST_MISMATCH: {spec.id}")
        if queued != spec.queue_fingerprint:
            errors.append(f"QUEUE_FINGERPRINT_MISMATCH: {spec.id}")

    derived = {kind: rel for kind, rel in _DERIVED_DOCS.items() if rel in recorded}
    if manifest["derived_documents"] != derived:
        errors.append(
            "DERIVED_DOC_LIST_MISMATCH: derived_documents must name exactly the "
            "ALL_POSTS.md and CALENDAR.md listed in files"
        )
    for kind, rel in derived.items():
        try:
            fresh = _RENDERERS[kind](root, specs).encode("utf-8")
            if _read_bytes(root, rel) != fresh:
                errors.append(f"DERIVED_DOC_DRIFT: {rel}")
        except (OSError, ValueError, RuntimeError) as error:
            if isinstance(error, OSError) and not _is_absent(error):
                raise
            errors.append(f"DERIVED_DOC_ERROR: {rel}: {error}")

    # Judged again: the record alone must not turn a failing report into a passed one.
    media = [_norm(spec.media_path) for spec in specs if spec.media_path is not None]
    paths = [report["path"] for report in manifest["reports"]]
    _missing, report_errors, judged = _check_required_reports(root, paths, media)
    errors += report_errors
    current = {record["path"]: (record["sha256"], record["outcome"]) for record in judged}
    errors += [
        f"REPORT_MISMATCH: {report['path']}"
        for report in manifest["reports"]
        if current.get(report["path"]) != (report["sha256"], report["outcome"])
    ]

    return _result(errors, checked_files, checked_posts)


def _spec_mismatches(manifest_path: Path, posts: Sequence[CampaignPostSpec]) -> list[str]:
    """How the posts of a readable manifest differ from `posts`, normalised as sealing does."""
    if not _is_regular_file(manifest_path):
        return []  # verification has already said why
    try:
        manifest = json.loads(manifest_path.read_bytes().decode("utf-8"))
    except (ValueError, RecursionError):
        return []
    if not isinstance(manifest, dict) or _shape_errors(manifest):
        return []

    def fields(post_path, media_path, alt_text_path, urls, scheduled_date) -> tuple:
        return (
            _norm(post_path),
            _norm(media_path) if media_path else None,
            _norm(alt_text_path) if alt_text_path else None,
            list(urls),
            scheduled_date,
        )

    keys = ("post_path", "media_path", "alt_text_path", "urls", "scheduled_date")
    sealed = {entry["id"]: fields(*(entry.get(key) for key in keys)) for entry in manifest["posts"]}
    wanted = {spec.id: fields(*(getattr(spec, key) for key in keys)) for spec in posts}
    groups = (
        ("missing from the manifest", wanted.keys() - sealed.keys()),
        ("extra in the manifest", sealed.keys() - wanted.keys()),
        ("different", {key for key in wanted.keys() & sealed.keys() if wanted[key] != sealed[key]}),
    )
    parts = [
        # Every id, however many: the reader has to know which posts to look at.
        f"{label}: {', '.join(i if i.isprintable() else repr(i) for i in sorted(ids))}"
        for label, ids in groups
        if ids
    ]
    return [f"SPEC_MISMATCH: {'; '.join(parts)}"] if parts else []


def discard_stale_manifest(
    package_dir: Path, manifest_relpath: str, reserved: Sequence[str]
) -> list[str]:
    """After a refusal, remove a manifest of ours that no longer verifies. Says what it did.

    A file in `reserved` (see `reserved_paths`) stays, even one that was named as the
    manifest and looks like one.
    """
    root = package_dir.resolve()
    notes: list[str] = []
    for rel in dict.fromkeys((manifest_relpath, DEFAULT_MANIFEST)):
        try:
            path = resolve_writable_inside(root, rel)
            if not _is_regular_file(path) or _manifest_path_errors(root, rel, reserved):
                continue
        except ValueError:
            continue
        except OSError as error:
            # Only "there is no such file" is silent. Otherwise one may well be there.
            if not _is_absent(error):
                notes.append(f"could not check manifest {rel}, so any manifest there was kept: {error}")
            continue
        try:
            if verify_campaign_manifest(root, path)["ok"]:
                continue
        except OSError:
            pass  # a package that cannot be read does not verify
        try:
            path.unlink()
        except OSError as error:
            notes.append(f"could not remove stale manifest {rel}, which no longer verifies: {error}")
        else:
            notes.append(f"removed stale manifest {rel}: it no longer verified")
    return notes


@contextmanager
def stale_manifest_guard(
    package_dir: Path, manifest_relpath: str, reserved: Sequence[str]
) -> Iterator[None]:
    """Apply `discard_stale_manifest` when the block refuses by raising, and say so.

    `reserved` is read at that moment, so the block may add paths as it learns them.
    """
    try:
        yield
    except (OSError, ValueError, RuntimeError) as error:
        notes = discard_stale_manifest(package_dir, manifest_relpath, reserved)
        # A guard inside this one may have said it already.
        notes = [note for note in notes if note not in str(error)]
        if not notes:
            raise
        kinds = (FileNotFoundError, OSError)
        kind = next((item for item in kinds if isinstance(error, item)), ValueError)
        raise kind("; ".join([str(error), *notes])) from error


def _copy_without_symlinks(root: Path, copy_dir: Path) -> None:
    files, links, others = _scan_tree(root)
    if links or others:
        raise ValueError(
            f"negative controls need a package of plain files; found {_listing(links + others)}"
        )
    copy_dir.mkdir()
    for rel in files:
        target = copy_dir / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(root / rel, target, follow_symlinks=False)
    if _scan_tree(copy_dir)[1]:
        raise ValueError("negative-control copy must not contain symlinks")


def _mutate_digest(copy_dir: Path, rel_manifest: str) -> None:
    mpath = resolve_inside(copy_dir, rel_manifest)
    data = json.loads(mpath.read_text(encoding="utf-8"))
    first_file = next(iter(data["files"]))
    data["files"][first_file]["sha256"] = "0" * 64
    mpath.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")


def _mutate_delete_first_file(copy_dir: Path, rel_manifest: str) -> None:
    mpath = resolve_inside(copy_dir, rel_manifest)
    data = json.loads(mpath.read_text(encoding="utf-8"))
    resolve_inside(copy_dir, next(iter(data["files"]))).unlink()


def _mutate_post_body(copy_dir: Path, rel_manifest: str) -> None:
    mpath = resolve_inside(copy_dir, rel_manifest)
    data = json.loads(mpath.read_text(encoding="utf-8"))
    post_file = resolve_inside(copy_dir, data["posts"][0]["post_path"])
    post_file.write_bytes(post_file.read_bytes() + b"\ntampered\n")


def _mutate_extra_file(copy_dir: Path, _rel_manifest: str) -> None:
    name = "UNEXPECTED_EXTRA.txt"
    while os.path.lexists(copy_dir / name):
        name = f"UNEXPECTED_EXTRA_{uuid.uuid4().hex}.txt"
    with open(copy_dir / name, "x", encoding="utf-8") as handle:
        handle.write("tamper\n")


def run_negative_controls(package_dir: Path, manifest_path: Path) -> list[dict[str, Any]]:
    """Run clean and tampered negative-control verification checks in an isolated temp copy."""
    root = package_dir.resolve()
    mpath = manifest_path.resolve()
    if root not in mpath.parents:
        raise ValueError("manifest_path must reside inside package_dir")
    rel_manifest = mpath.relative_to(root).as_posix()

    controls = [
        ("untouched_copy", True, None),
        ("mutated_manifest_digest", False, _mutate_digest),
        ("deleted_file", False, _mutate_delete_first_file),
        ("altered_post_body", False, _mutate_post_body),
        ("unexpected_extra_file", False, _mutate_extra_file),
    ]
    results: list[dict[str, Any]] = []
    for name, expected_ok, mutator in controls:
        with tempfile.TemporaryDirectory(prefix="howlwriter-negctrl-") as tmp:
            copy_dir = Path(tmp) / "pkg"
            _copy_without_symlinks(root, copy_dir)
            if mutator is not None:
                try:
                    mutator(copy_dir, rel_manifest)
                except (ValueError, KeyError, IndexError, TypeError, StopIteration) as err:
                    results.append(
                        {
                            "name": name,
                            "expected_ok": expected_ok,
                            "actual_ok": False,
                            "passed": False,
                            "errors": [f"MUTATOR_ERROR: {type(err).__name__}: {err}"],
                        }
                    )
                    continue
            outcome = verify_campaign_manifest(copy_dir, copy_dir / rel_manifest)
            results.append(
                {
                    "name": name,
                    "expected_ok": expected_ok,
                    "actual_ok": outcome["ok"],
                    "passed": outcome["ok"] is expected_ok,
                    "errors": outcome["errors"],
                }
            )
    return results


def seal_and_verify_campaign(
    package_dir: Path,
    posts: Sequence[CampaignPostSpec],
    *,
    manifest_relpath: str = DEFAULT_MANIFEST,
    required_reports: Sequence[str] = (),
    generate_docs: bool = False,
    verify_only: bool = False,
    exact_tree: bool = False,
) -> dict[str, Any]:
    """Check everything that can refuse, write optional docs, seal the manifest last, and verify."""
    root = package_dir.resolve()
    generated_docs: dict[str, Any] | None = None
    missing_reports: list[str] = []
    errors: list[str] = []
    reports: list[dict[str, str]] = []
    sealed = False
    reserved = reserved_paths(posts, required_reports, exact_tree=exact_tree)

    if not verify_only:
        with stale_manifest_guard(root, manifest_relpath, reserved):
            manifest_path = resolve_writable_inside(root, manifest_relpath)
            refusals, missing_reports, _records = preflight_campaign(
                root,
                posts,
                manifest_relpath=manifest_relpath,
                required_reports=required_reports,
                generate_docs=generate_docs,
                exact_tree=exact_tree,
            )
            if refusals:
                return {
                    "ok": False,
                    "sealed": False,
                    "manifest_path": str(manifest_path),
                    "generated_docs": None,
                    "missing_reports": missing_reports,
                    "reports": [],
                    "verification": None,
                    "negative_controls": [],
                    "errors": refusals + discard_stale_manifest(root, manifest_relpath, reserved),
                }
            if generate_docs:
                generated_docs = generate_campaign_docs(root, posts)
            manifest = build_campaign_manifest(
                root,
                posts,
                manifest_relpath=manifest_relpath,
                required_reports=required_reports,
            )
            write_campaign_manifest(manifest, manifest_path)
            reports = manifest["reports"]
            sealed = True
            # Inside the guard: a manifest that cannot be read back must not stay.
            verification = verify_campaign_manifest(root, manifest_path)
    else:
        manifest_path = resolve_writable_inside(root, manifest_relpath)
        verification = verify_campaign_manifest(root, manifest_path)

    if not verification["ok"]:
        errors.extend(verification["errors"])
    if verify_only:
        if posts:
            errors.extend(_spec_mismatches(manifest_path, posts))
        sealed_data = None
        if verification["ok"]:
            sealed_data = json.loads(manifest_path.read_bytes().decode("utf-8"))
            reports = sealed_data["reports"]
        if required_reports:
            listed = sealed_data["posts"] if sealed_data else []
            media = [_norm(entry["media_path"]) for entry in listed if entry.get("media_path")]
            media += [_norm(spec.media_path) for spec in posts if spec.media_path is not None]
            missing_reports, report_errors, reports = _check_required_reports(
                root, required_reports, list(dict.fromkeys(media))
            )
            errors.extend(report_errors)

    # Controls only mean something against a package that verifies.
    negative_controls: list[dict[str, Any]] = []
    if verification["ok"]:
        negative_controls = run_negative_controls(root, manifest_path)
        for ctrl in negative_controls:
            if not ctrl["passed"]:
                errors.append(
                    f"NEGATIVE_CONTROL_FAILED: {ctrl['name']} "
                    f"(expected_ok={ctrl['expected_ok']}, actual_ok={ctrl['actual_ok']})"
                )
    elif sealed:
        errors.extend(discard_stale_manifest(root, manifest_relpath, reserved))
        try:
            sealed = _is_regular_file(manifest_path)
        except OSError:
            sealed = True  # it cannot be told that it is gone; the errors say why

    controls_ok = bool(negative_controls) and all(ctrl["passed"] for ctrl in negative_controls)
    ok = (not missing_reports) and verification["ok"] and controls_ok and (not errors)
    return {
        "ok": ok,
        "sealed": sealed,
        "manifest_path": str(manifest_path),
        "generated_docs": generated_docs,
        "missing_reports": missing_reports,
        "reports": reports,
        "verification": verification,
        "negative_controls": negative_controls,
        "errors": errors,
    }


__all__ = [
    "CAMPAIGN_MANIFEST_SCHEMA",
    "CREATED_RECORD",
    "CampaignPostSpec",
    "build_campaign_manifest",
    "discard_stale_manifest",
    "generate_campaign_docs",
    "preflight_campaign",
    "render_all_posts_markdown",
    "render_calendar_markdown",
    "reserved_paths",
    "resolve_inside",
    "resolve_writable_inside",
    "run_negative_controls",
    "seal_and_verify_campaign",
    "stale_manifest_guard",
    "verify_campaign_manifest",
    "write_campaign_manifest",
    "write_package_files",
]
