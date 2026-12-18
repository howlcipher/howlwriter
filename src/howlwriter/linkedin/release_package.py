"""Campaign release manifest builder, verifier, and negative-control harness."""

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
    if ".." in candidate.parts:
        raise ValueError(f"path must not contain '..': {relpath!r}")
    root_resolved = root.resolve()
    resolved = (root_resolved / candidate).resolve()
    if resolved != root_resolved and root_resolved not in resolved.parents:
        raise ValueError(f"path escapes package root: {relpath!r}")
    return resolved


def _is_ignored_rel(rel: str, excluded: set[str]) -> bool:
    if rel in excluded:
        return True
    parts = rel.split("/")
    return "__pycache__" in parts or rel.endswith(".pyc")


def _compute_post_fingerprint(package_dir: Path, spec: CampaignPostSpec) -> tuple[str, str | None]:
    post_file = _resolve_inside(package_dir, spec.post_path)
    body = post_file.read_text(encoding="utf-8").strip()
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

    if manifest.get("schema") != CAMPAIGN_MANIFEST_SCHEMA:
        errors.append(f"unexpected manifest schema: {manifest.get('schema')!r}")

    excluded = set(manifest.get("exclude_relpaths", ["MANIFEST.json"]))
    if manifest_path.resolve().parent == root:
        excluded.add(manifest_path.name)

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


def _mutate_digest(copy_dir: Path, rel_manifest: str) -> None:
    mpath = copy_dir / rel_manifest
    data = json.loads(mpath.read_text(encoding="utf-8"))
    first_file = next(iter(data["files"]))
    data["files"][first_file]["sha256"] = "0" * 64
    mpath.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")


def _mutate_delete_first_file(copy_dir: Path, rel_manifest: str) -> None:
    data = json.loads((copy_dir / rel_manifest).read_text(encoding="utf-8"))
    first_file = next(iter(data["files"]))
    (copy_dir / first_file).unlink()


def _mutate_post_body(copy_dir: Path, rel_manifest: str) -> None:
    data = json.loads((copy_dir / rel_manifest).read_text(encoding="utf-8"))
    first_post = data["posts"][0]
    pfile = copy_dir / first_post["post_path"]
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
            shutil.copytree(root, copy_dir)
            if mutator is not None:
                mutator(copy_dir, rel_manifest)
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


__all__ = [
    "CAMPAIGN_MANIFEST_SCHEMA",
    "CampaignPostSpec",
    "build_campaign_manifest",
    "run_negative_controls",
    "verify_campaign_manifest",
    "write_campaign_manifest",
]
