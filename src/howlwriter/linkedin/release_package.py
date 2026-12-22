"""Campaign release manifest builder, derived Markdown docs, verifier, and negative controls."""

from __future__ import annotations

import hashlib
import json
import shutil
import tempfile
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable, Sequence

from howlwriter.linkedin.models import MediaRef, content_fingerprint

CAMPAIGN_MANIFEST_SCHEMA = "howlwriter.linkedin_campaign_manifest/v1"
_HASH_CHUNK = 1024 * 1024


@dataclass(frozen=True)
class CampaignPostSpec:
    """One post entry inside a packaged LinkedIn campaign directory."""

    id: str
    post_path: str
    urls: tuple[str, ...] = ()
    media_path: str | None = None
    alt_text_path: str | None = None
    scheduled_date: str | None = None


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        while chunk := handle.read(_HASH_CHUNK):
            digest.update(chunk)
    return digest.hexdigest()


def _resolve_inside(root: Path, relpath: str) -> Path:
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
        if current.is_symlink():
            return True
    return False


def _resolve_writable_inside(root: Path, relpath: str) -> Path:
    root_resolved = root.resolve()
    resolved = _resolve_inside(root_resolved, relpath)
    if _has_symlink_component(root_resolved, relpath):
        raise ValueError(f"path must not traverse or target a symlink: {relpath!r}")
    if resolved == root_resolved or resolved.is_dir():
        raise ValueError(f"path must target a file, not a directory: {relpath!r}")
    return resolved


def _is_ignored_rel(rel: str, excluded: set[str]) -> bool:
    if rel in excluded:
        return True
    parts = rel.split("/")
    return "__pycache__" in parts or rel.endswith(".pyc")


def _count_words(text: str) -> int:
    return len(text.split())


def _read_post_body(package_dir: Path, spec: CampaignPostSpec) -> str:
    post_file = _resolve_inside(package_dir, spec.post_path)
    if not post_file.is_file():
        raise FileNotFoundError(f"post file not found: {spec.post_path}")
    return post_file.read_text(encoding="utf-8").strip()


def _compute_post_fingerprint(package_dir: Path, spec: CampaignPostSpec) -> tuple[str, str | None]:
    body = _read_post_body(package_dir, spec)
    media: list[MediaRef] = []
    media_sha: str | None = None
    if spec.media_path is not None:
        media_file = _resolve_inside(package_dir, spec.media_path)
        media_sha = _sha256_file(media_file)
        alt_text = ""
        if spec.alt_text_path is not None:
            alt_file = _resolve_inside(package_dir, spec.alt_text_path)
            alt_text = alt_file.read_text(encoding="utf-8").strip()
        slug = spec.id.lower().replace("_", "-")
        media.append(
            MediaRef(
                path=f"media/{slug}/{Path(spec.media_path).name}",
                sha256=media_sha,
                alt_text=alt_text,
            )
        )
    return content_fingerprint(body, spec.urls, media), media_sha


def render_all_posts_markdown(
    package_dir: Path,
    posts: Sequence[CampaignPostSpec],
    *,
    title: str = "Campaign Posts",
) -> str:
    """Render derived ALL_POSTS.md directly from canonical post.txt files."""
    root = package_dir.resolve()
    sections: list[str] = []
    total_words = 0

    for spec in posts:
        body = _read_post_body(root, spec)
        words = _count_words(body)
        total_words += words
        scheduled = spec.scheduled_date or "unscheduled"
        media_display = f"`{Path(spec.media_path).as_posix()}`" if spec.media_path else "none"
        lines = [
            f"## {spec.id}",
            "",
            f"- **Scheduled date:** {scheduled}",
            f"- **Word count:** {words}",
            f"- **Source:** `{Path(spec.post_path).as_posix()}`",
            f"- **Media:** {media_display}",
        ]
        if spec.urls:
            lines.append(f"- **URLs ({len(spec.urls)}):**")
            for url in spec.urls:
                lines.append(f"  - {url}")
        else:
            lines.append("- **URLs (0):** none")
        lines.extend(["", body])
        sections.append("\n".join(lines))

    header = [
        f"# {title}",
        "",
        f"Derived from canonical `post.txt` files ({len(posts)} post(s), {total_words} words total).",
    ]
    if sections:
        return "\n".join(header) + "\n\n" + "\n\n---\n\n".join(sections) + "\n"
    return "\n".join(header) + "\n"


def render_calendar_markdown(
    package_dir: Path,
    posts: Sequence[CampaignPostSpec],
    *,
    title: str = "Campaign Calendar",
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
        "| Scheduled Date | Post ID | Word Count | Media Path | URL Count |",
        "| --- | --- | ---: | --- | ---: |",
    ]
    total_words = 0
    for spec in ordered:
        body = _read_post_body(root, spec)
        words = _count_words(body)
        total_words += words
        scheduled = spec.scheduled_date or "unscheduled"
        media_cell = f"`{Path(spec.media_path).as_posix()}`" if spec.media_path else "none"
        lines.append(
            f"| {scheduled} | `{spec.id}` | {words} | {media_cell} | {len(spec.urls)} |"
        )

    lines.extend(["", f"Total posts: {len(ordered)} | Total words: {total_words}"])
    return "\n".join(lines) + "\n"


def generate_campaign_docs(
    package_dir: Path,
    posts: Sequence[CampaignPostSpec],
    *,
    all_posts_relpath: str = "ALL_POSTS.md",
    calendar_relpath: str = "CALENDAR.md",
) -> dict[str, Any]:
    """Generate ALL_POSTS.md and CALENDAR.md inside package_dir from canonical post.txt files."""
    root = package_dir.resolve()
    all_posts_target = _resolve_writable_inside(root, all_posts_relpath)
    calendar_target = _resolve_writable_inside(root, calendar_relpath)
    if all_posts_target == calendar_target:
        raise ValueError("all_posts_relpath and calendar_relpath must be distinct files")

    all_posts_md = render_all_posts_markdown(root, posts)
    calendar_md = render_calendar_markdown(root, posts)
    word_counts = {spec.id: _count_words(_read_post_body(root, spec)) for spec in posts}

    all_posts_target.parent.mkdir(parents=True, exist_ok=True)
    all_posts_target.write_text(all_posts_md, encoding="utf-8")

    calendar_target.parent.mkdir(parents=True, exist_ok=True)
    calendar_target.write_text(calendar_md, encoding="utf-8")

    return {
        "all_posts_path": Path(all_posts_relpath).as_posix(),
        "calendar_path": Path(calendar_relpath).as_posix(),
        "post_count": len(posts),
        "word_counts": word_counts,
    }


def build_campaign_manifest(
    package_dir: Path,
    posts: Sequence[CampaignPostSpec],
    *,
    exclude_relpaths: Iterable[str] = ("MANIFEST.json",),
) -> dict[str, Any]:
    """Build a SHA-256 campaign manifest tied to each post's canonical content_fingerprint."""
    root = package_dir.resolve()
    excluded = {Path(p).as_posix() for p in exclude_relpaths}

    post_entries: list[dict[str, Any]] = []
    for spec in posts:
        fp, media_sha = _compute_post_fingerprint(root, spec)
        post_entries.append(
            {
                "id": spec.id,
                "post_path": Path(spec.post_path).as_posix(),
                "urls": list(spec.urls),
                "media_path": Path(spec.media_path).as_posix() if spec.media_path else None,
                "alt_text_path": Path(spec.alt_text_path).as_posix() if spec.alt_text_path else None,
                "scheduled_date": spec.scheduled_date,
                "media_sha256": media_sha,
                "content_fingerprint": fp,
            }
        )

    files: dict[str, dict[str, Any]] = {}
    for item in sorted(root.rglob("*")):
        if item.is_symlink():
            target = item.resolve()
            if root not in target.parents and target != root:
                raise ValueError(f"symlink escapes package root: {item}")
        if not item.is_file():
            continue
        rel = item.relative_to(root).as_posix()
        if _is_ignored_rel(rel, excluded):
            continue
        files[rel] = {
            "bytes": item.stat().st_size,
            "sha256": _sha256_file(item),
        }

    return {
        "schema": CAMPAIGN_MANIFEST_SCHEMA,
        "generated_at_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "exclude_relpaths": sorted(excluded),
        "post_count": len(post_entries),
        "file_count": len(files),
        "posts": post_entries,
        "files": files,
    }


def write_campaign_manifest(manifest: dict[str, Any], path: Path) -> None:
    """Write a campaign manifest dictionary to disk as formatted JSON."""
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")


def verify_campaign_manifest(package_dir: Path, manifest_path: Path) -> dict[str, Any]:
    """Verify file inventory, SHA-256 digests, and per-post content fingerprints."""
    root = package_dir.resolve()
    errors: list[str] = []
    if not manifest_path.is_file():
        return {"ok": False, "errors": ["missing manifest"], "checked_files": 0, "checked_posts": 0}

    try:
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as error:
        return {
            "ok": False,
            "errors": [f"invalid manifest JSON ({type(error).__name__})"],
            "checked_files": 0,
            "checked_posts": 0,
        }

    if not isinstance(manifest, dict):
        return {
            "ok": False,
            "errors": ["manifest JSON root must be an object"],
            "checked_files": 0,
            "checked_posts": 0,
        }

    if manifest.get("schema") != CAMPAIGN_MANIFEST_SCHEMA:
        errors.append(f"unexpected manifest schema: {manifest.get('schema')!r}")

    excluded = {Path(p).as_posix() for p in manifest.get("exclude_relpaths", ["MANIFEST.json"])}
    mresolved = manifest_path.resolve()
    if root in mresolved.parents:
        excluded.add(mresolved.relative_to(root).as_posix())

    recorded_files: dict[str, dict[str, Any]] = manifest.get("files", {})
    actual_files: set[str] = set()
    for item in sorted(root.rglob("*")):
        if item.is_symlink():
            target = item.resolve()
            if root not in target.parents and target != root:
                errors.append(f"UNSAFE_SYMLINK: {item.relative_to(root).as_posix()}")
                continue
        if not item.is_file():
            continue
        rel = item.relative_to(root).as_posix()
        if _is_ignored_rel(rel, excluded):
            continue
        actual_files.add(rel)

    for rel in sorted(set(recorded_files) - actual_files):
        errors.append(f"MISSING_FILE: {rel}")
    for rel in sorted(actual_files - set(recorded_files)):
        errors.append(f"UNEXPECTED_FILE: {rel}")

    checked_files = 0
    for rel in sorted(actual_files & set(recorded_files)):
        checked_files += 1
        meta = recorded_files[rel]
        try:
            target_path = _resolve_inside(root, rel)
        except ValueError as error:
            errors.append(f"UNSAFE_PATH: {error}")
            continue
        actual_sha = _sha256_file(target_path)
        actual_bytes = target_path.stat().st_size
        if actual_sha != meta.get("sha256"):
            errors.append(f"DIGEST_MISMATCH: {rel}")
        if actual_bytes != meta.get("bytes"):
            errors.append(f"SIZE_MISMATCH: {rel}")

    checked_posts = 0
    for prec in manifest.get("posts", []):
        checked_posts += 1
        pid = prec.get("id", "<unknown>")
        spec = CampaignPostSpec(
            id=pid,
            post_path=prec["post_path"],
            urls=tuple(prec.get("urls", ())),
            media_path=prec.get("media_path"),
            alt_text_path=prec.get("alt_text_path"),
            scheduled_date=prec.get("scheduled_date"),
        )
        try:
            computed_fp, _ = _compute_post_fingerprint(root, spec)
        except (OSError, ValueError) as error:
            errors.append(f"POST_READ_ERROR: {pid}: {error}")
            continue
        if computed_fp != prec.get("content_fingerprint"):
            errors.append(f"CONTENT_FINGERPRINT_MISMATCH: {pid}")

    return {
        "ok": len(errors) == 0,
        "errors": errors,
        "checked_files": checked_files,
        "checked_posts": checked_posts,
    }


def _safe_copy_target(copy_dir: Path, relpath: str) -> Path:
    """Resolve a mutation target strictly inside copy_dir without writing through symlinks."""
    if not isinstance(relpath, str) or not relpath or relpath.startswith("/"):
        raise ValueError(f"path must be relative inside package: {relpath!r}")
    candidate_rel = Path(relpath)
    if candidate_rel.is_absolute() or ".." in candidate_rel.parts:
        raise ValueError(f"path must not contain '..': {relpath!r}")
    copy_root = copy_dir.resolve()
    parent_rel = candidate_rel.parent.as_posix()
    if parent_rel != "." and _has_symlink_component(copy_root, parent_rel):
        raise ValueError(f"negative-control target traverses symlink directory: {relpath!r}")
    direct = copy_root / candidate_rel
    if direct.is_symlink():
        # Break the symlink strictly inside copy_dir before mutating so an absolute
        # in-package symlink can never write back to the original sealed tree.
        direct.unlink()
        direct.write_bytes(b"")
        return direct
    return _resolve_inside(copy_root, relpath)


def _mutate_digest(copy_dir: Path, rel_manifest: str) -> None:
    mpath = _safe_copy_target(copy_dir, rel_manifest)
    data = json.loads(mpath.read_text(encoding="utf-8"))
    first_file = next(iter(data["files"]))
    data["files"][first_file]["sha256"] = "0" * 64
    mpath.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")


def _mutate_delete_first_file(copy_dir: Path, rel_manifest: str) -> None:
    mpath = _resolve_inside(copy_dir, rel_manifest)
    data = json.loads(mpath.read_text(encoding="utf-8"))
    first_file = next(iter(data["files"]))
    copy_root = copy_dir.resolve()
    rel_path = Path(first_file)
    if rel_path.is_absolute() or ".." in rel_path.parts:
        raise ValueError(f"path must not contain '..': {first_file!r}")
    parent_rel = rel_path.parent.as_posix()
    if parent_rel != "." and _has_symlink_component(copy_root, parent_rel):
        raise ValueError(f"negative-control target traverses symlink directory: {first_file!r}")
    target = copy_root / rel_path
    if target.is_symlink() or target.is_file():
        target.unlink()


def _mutate_post_body(copy_dir: Path, rel_manifest: str) -> None:
    mpath = _resolve_inside(copy_dir, rel_manifest)
    data = json.loads(mpath.read_text(encoding="utf-8"))
    first_post = data["posts"][0]
    pfile = _safe_copy_target(copy_dir, first_post["post_path"])
    pfile.write_text(pfile.read_text(encoding="utf-8") + "\ntampered\n", encoding="utf-8")


def _mutate_extra_file(copy_dir: Path, _rel_manifest: str) -> None:
    (copy_dir / "UNEXPECTED_EXTRA.txt").write_text("tamper\n", encoding="utf-8")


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
            shutil.copytree(root, copy_dir, symlinks=True)
            if mutator is not None:
                try:
                    mutator(copy_dir, rel_manifest)
                except (
                    OSError,
                    json.JSONDecodeError,
                    KeyError,
                    IndexError,
                    StopIteration,
                    ValueError,
                ) as err:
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


def _check_required_reports(
    root: Path, required_reports: Sequence[str]
) -> tuple[list[str], list[str]]:
    missing: list[str] = []
    errors: list[str] = []
    for rel in required_reports:
        try:
            resolved = _resolve_inside(root, rel)
        except ValueError as err:
            missing.append(rel)
            errors.append(f"invalid required report path {rel!r}: {err}")
            continue
        if _has_symlink_component(root, rel):
            missing.append(rel)
            errors.append(f"required report must not be a symlink: {rel}")
            continue
        if not resolved.is_file():
            missing.append(rel)
            errors.append(f"missing required report: {rel}")
    return missing, errors


def seal_and_verify_campaign(
    package_dir: Path,
    posts: Sequence[CampaignPostSpec],
    *,
    manifest_relpath: str = "MANIFEST.json",
    required_reports: Sequence[str] = (),
    generate_docs: bool = False,
    all_posts_relpath: str = "ALL_POSTS.md",
    calendar_relpath: str = "CALENDAR.md",
    exclude_relpaths: Iterable[str] = ("MANIFEST.json",),
    verify_only: bool = False,
) -> dict[str, Any]:
    """Generate optional docs, enforce required reports before sealing MANIFEST.json last, and verify."""
    root = package_dir.resolve()
    manifest_path = _resolve_writable_inside(root, manifest_relpath)
    manifest_rel = Path(manifest_relpath).as_posix()
    effective_excludes = {Path(p).as_posix() for p in exclude_relpaths} | {manifest_rel}

    generated_docs: dict[str, Any] | None = None
    missing_reports: list[str] = []
    errors: list[str] = []
    sealed = False

    if not verify_only:
        if generate_docs:
            generated_docs = generate_campaign_docs(
                root,
                posts,
                all_posts_relpath=all_posts_relpath,
                calendar_relpath=calendar_relpath,
            )

        missing_reports, report_errors = _check_required_reports(root, required_reports)
        if missing_reports:
            return {
                "ok": False,
                "sealed": False,
                "manifest_path": str(manifest_path),
                "generated_docs": generated_docs,
                "missing_reports": missing_reports,
                "verification": None,
                "negative_controls": [],
                "errors": report_errors,
            }

        manifest = build_campaign_manifest(
            root,
            posts,
            exclude_relpaths=sorted(effective_excludes),
        )
        write_campaign_manifest(manifest, manifest_path)
        sealed = True
    elif required_reports:
        missing_reports, report_errors = _check_required_reports(root, required_reports)
        errors.extend(report_errors)

    verification = verify_campaign_manifest(root, manifest_path)
    if not verification["ok"]:
        errors.extend(verification["errors"])

    negative_controls: list[dict[str, Any]] = []
    if manifest_path.is_file():
        negative_controls = run_negative_controls(root, manifest_path)
        for ctrl in negative_controls:
            if not ctrl["passed"]:
                errors.append(
                    f"NEGATIVE_CONTROL_FAILED: {ctrl['name']} "
                    f"(expected_ok={ctrl['expected_ok']}, actual_ok={ctrl['actual_ok']})"
                )

    controls_ok = bool(negative_controls) and all(ctrl["passed"] for ctrl in negative_controls)
    ok = (not missing_reports) and verification["ok"] and controls_ok and (not errors)
    return {
        "ok": ok,
        "sealed": sealed,
        "manifest_path": str(manifest_path),
        "generated_docs": generated_docs,
        "missing_reports": missing_reports,
        "verification": verification,
        "negative_controls": negative_controls,
        "errors": errors,
    }


__all__ = [
    "CAMPAIGN_MANIFEST_SCHEMA",
    "CampaignPostSpec",
    "build_campaign_manifest",
    "generate_campaign_docs",
    "render_all_posts_markdown",
    "render_calendar_markdown",
    "run_negative_controls",
    "seal_and_verify_campaign",
    "verify_campaign_manifest",
    "write_campaign_manifest",
]
