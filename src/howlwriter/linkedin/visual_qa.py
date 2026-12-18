"""Visual QA helpers for LinkedIn campaign images (gracefully degrades without Pillow)."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Sequence

from howlwriter.linkedin.content_checks import MAX_IMAGE_PIXELS, MIN_IMAGE_EDGE, image_info

try:
    from PIL import Image, ImageDraw
except ImportError:  # pragma: no cover - tested via monkeypatching Image = None
    Image = None  # type: ignore[assignment]
    ImageDraw = None  # type: ignore[assignment]

DEFAULT_ALLOWED_RATIOS: tuple[tuple[int, int], ...] = ((1, 1), (4, 5), (16, 9), (191, 100))
DEFAULT_MAX_IMAGE_BYTES = 8 * 1024 * 1024


def pillow_available() -> bool:
    """Return True when Pillow's Image and ImageDraw modules are available."""
    return Image is not None and ImageDraw is not None


def check_image_dimensions(
    path: Path,
    *,
    min_edge: int = MIN_IMAGE_EDGE,
    max_bytes: int = DEFAULT_MAX_IMAGE_BYTES,
    allowed_ratios: tuple[tuple[int, int], ...] = DEFAULT_ALLOWED_RATIOS,
    ratio_tolerance: float = 0.03,
) -> dict[str, Any]:
    """Validate image container dimensions, byte size, and aspect ratio without requiring Pillow."""
    problems: list[str] = []
    if not path.is_file():
        return {
            "path": str(path),
            "passed": False,
            "problems": ["file not found"],
        }
    try:
        data = path.read_bytes()
    except OSError as error:
        return {
            "path": str(path),
            "passed": False,
            "problems": [f"unreadable file ({type(error).__name__})"],
        }

    size_bytes = len(data)
    if size_bytes > max_bytes:
        problems.append(f"file size {size_bytes} exceeds max {max_bytes} bytes")

    info = image_info(data)
    if info is None:
        return {
            "path": str(path),
            "bytes": size_bytes,
            "passed": False,
            "problems": problems + ["unsupported or corrupted image header"],
        }

    kind, width, height = info
    if width <= 0 or height <= 0 or width * height > MAX_IMAGE_PIXELS:
        problems.append(f"invalid dimensions {width}x{height}")
    else:
        if min(width, height) < min_edge:
            problems.append(f"shortest edge {min(width, height)}px is below {min_edge}px")
        if allowed_ratios:
            actual_ratio = width / height
            matched = any(
                abs(actual_ratio - (rw / rh)) / (rw / rh) <= ratio_tolerance
                for rw, rh in allowed_ratios
                if rw > 0 and rh > 0
            )
            if not matched:
                problems.append(f"aspect ratio {width}:{height} ({actual_ratio:.3f}) not in allowed set")

    return {
        "path": str(path),
        "bytes": size_bytes,
        "format": kind,
        "width": width,
        "height": height,
        "aspect_ratio": round(width / height, 4) if height else None,
        "passed": len(problems) == 0,
        "problems": problems,
    }


def generate_mobile_preview(
    image_path: Path,
    output_path: Path,
    *,
    width: int = 360,
) -> dict[str, Any]:
    """Generate a downscaled mobile preview PNG, skipping cleanly if Pillow is unavailable."""
    if not pillow_available():
        return {
            "status": "skipped",
            "reason": "pillow_unavailable",
            "source": str(image_path),
            "output": str(output_path),
        }
    if width <= 0:
        raise ValueError("preview width must be positive")
    if not image_path.is_file():
        return {
            "status": "error",
            "reason": "source_missing",
            "source": str(image_path),
            "output": str(output_path),
        }
    output_path.parent.mkdir(parents=True, exist_ok=True)
    with Image.open(image_path) as im:  # type: ignore[union-attr]
        rgb = im.convert("RGB")
        target_height = max(1, int(round(rgb.height * (width / rgb.width))))
        resized = rgb.resize((width, target_height), Image.Resampling.LANCZOS)
        resized.save(output_path, format="PNG", optimize=True)
    return {
        "status": "ok",
        "source": str(image_path),
        "output": str(output_path),
        "width": width,
        "height": target_height,
    }


def build_contact_sheet(
    entries: Sequence[tuple[str, Path]],
    output_path: Path,
    *,
    columns: int = 4,
    thumb_width: int = 360,
    padding: int = 16,
    background: str = "#F2F5F8",
) -> dict[str, Any]:
    """Build a labeled contact sheet image from (label, path) pairs, degrading without Pillow."""
    if not entries:
        return {"status": "skipped", "reason": "no_entries", "output": str(output_path)}
    if not pillow_available():
        return {
            "status": "skipped",
            "reason": "pillow_unavailable",
            "output": str(output_path),
            "count": len(entries),
        }
    if columns <= 0 or thumb_width <= 0:
        raise ValueError("columns and thumb_width must be positive")

    thumbs: list[tuple[str, Any]] = []
    max_h = 1
    for label, path in entries:
        with Image.open(path) as im:  # type: ignore[union-attr]
            rgb = im.convert("RGB")
            th = max(1, int(round(rgb.height * (thumb_width / rgb.width))))
            thumbs.append((label, rgb.resize((thumb_width, th), Image.Resampling.LANCZOS)))
            max_h = max(max_h, th)

    caption_h = 24
    cell_h = max_h + caption_h
    rows = (len(thumbs) + columns - 1) // columns
    sheet_w = padding + columns * (thumb_width + padding)
    sheet_h = padding + rows * (cell_h + padding)

    sheet = Image.new("RGB", (sheet_w, sheet_h), background)  # type: ignore[union-attr]
    draw = ImageDraw.Draw(sheet)  # type: ignore[union-attr]
    for idx, (label, thumb) in enumerate(thumbs):
        row, col = divmod(idx, columns)
        x = padding + col * (thumb_width + padding)
        y = padding + row * (cell_h + padding)
        draw.text((x, y), label, fill="#132238")
        sheet.paste(thumb, (x, y + caption_h))

    output_path.parent.mkdir(parents=True, exist_ok=True)
    sheet.save(output_path, format="PNG", optimize=True)
    return {
        "status": "ok",
        "output": str(output_path),
        "width": sheet_w,
        "height": sheet_h,
        "count": len(thumbs),
    }


def build_qa_report(
    entries: Sequence[tuple[str, Path]],
    *,
    output_path: Path | None = None,
    mobile_preview_dir: Path | None = None,
    contact_sheet_path: Path | None = None,
    min_edge: int = MIN_IMAGE_EDGE,
    max_bytes: int = DEFAULT_MAX_IMAGE_BYTES,
    allowed_ratios: tuple[tuple[int, int], ...] = DEFAULT_ALLOWED_RATIOS,
) -> dict[str, Any]:
    """Run dimension checks, optional mobile previews, and optional contact sheet into a JSON report."""
    items: list[dict[str, Any]] = []
    passed = True
    for label, path in entries:
        dim = check_image_dimensions(
            path,
            min_edge=min_edge,
            max_bytes=max_bytes,
            allowed_ratios=allowed_ratios,
        )
        item: dict[str, Any] = {"label": label, **dim}
        if mobile_preview_dir is not None:
            item["mobile_preview"] = generate_mobile_preview(
                path, mobile_preview_dir / f"{label}_mobile.png"
            )
        if not dim["passed"]:
            passed = False
        items.append(item)

    sheet_result: dict[str, Any] | None = None
    if contact_sheet_path is not None:
        valid_entries = [(label, path) for label, path in entries if path.is_file()]
        sheet_result = build_contact_sheet(valid_entries, contact_sheet_path)

    report = {
        "pillow_available": pillow_available(),
        "passed": passed,
        "count": len(items),
        "items": items,
        "contact_sheet": sheet_result,
    }
    if output_path is not None:
        output_path.parent.mkdir(parents=True, exist_ok=True)
        output_path.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    return report


__all__ = [
    "DEFAULT_ALLOWED_RATIOS",
    "DEFAULT_MAX_IMAGE_BYTES",
    "build_contact_sheet",
    "build_qa_report",
    "check_image_dimensions",
    "generate_mobile_preview",
    "pillow_available",
]
