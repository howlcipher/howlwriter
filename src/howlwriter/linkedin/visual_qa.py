"""Visual QA helpers for LinkedIn campaign images and HTML/SVG cards.

Degrades cleanly when optional Pillow or Playwright/Chromium dependencies are
unavailable.
"""

from __future__ import annotations

import importlib.util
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
DEFAULT_DOM_VIEWPORT: tuple[int, int] = (1080, 1350)

_DOM_QA_JS = r"""
({ width, height, tolerance }) => {
  const SKIP_TAGS = new Set([
    "SCRIPT", "STYLE", "LINK", "META", "TITLE", "NOSCRIPT", "HEAD", "BR", "WBR",
    "DEFS", "CLIPPATH", "MASK", "PATTERN", "MARKER", "SYMBOL",
    "LINEARGRADIENT", "RADIALGRADIENT", "STOP", "FILTER", "DESC", "METADATA"
  ]);
  const NON_RENDERED_ANCESTOR =
    "defs, clipPath, mask, pattern, marker, symbol, linearGradient, radialGradient, filter, head";

  function describeEl(el) {
    const tag = (el.tagName || "").toLowerCase();
    const id = el.id ? "#" + el.id : "";
    const qaLabel = el.getAttribute && el.getAttribute("data-qa-label");
    const qaPill = el.getAttribute && el.getAttribute("data-qa-pill");
    const tagAttr = qaPill ? `[data-qa-pill="${qaPill}"]` : (qaLabel ? `[data-qa-label="${qaLabel}"]` : "");
    const rawText = (el.textContent || "").trim().replace(/\s+/g, " ");
    const snippet = rawText ? ` "${rawText.slice(0, 32)}"` : "";
    return `${tag}${id}${tagAttr}${snippet}`;
  }

  function isRendered(el) {
    if (!el || SKIP_TAGS.has((el.tagName || "").toUpperCase())) return false;
    if (el.closest && el.closest(NON_RENDERED_ANCESTOR)) return false;
    const cs = window.getComputedStyle(el);
    if (!cs) return false;
    if (cs.display === "none" || cs.visibility === "hidden" || cs.visibility === "collapse") {
      return false;
    }
    if (parseFloat(cs.opacity) <= 0) return false;
    let cur = el.parentElement;
    while (cur) {
      const pcs = window.getComputedStyle(cur);
      if (pcs && (pcs.display === "none" || parseFloat(pcs.opacity) <= 0)) return false;
      cur = cur.parentElement;
    }
    return true;
  }

  function hasVisibleStroke(el) {
    const cs = window.getComputedStyle(el);
    if (!cs) return false;
    const stroke = (cs.stroke || "").trim().toLowerCase();
    if (!stroke || stroke === "none" || stroke === "transparent") return false;
    const alphaMatch = stroke.match(/^(?:rgba|hsla)\([^)]*,\s*([0-9.]+)\s*\)$/);
    if (alphaMatch && parseFloat(alphaMatch[1]) <= 0) return false;
    const sw = parseFloat(cs.strokeWidth || "1");
    const so = cs.strokeOpacity !== undefined && cs.strokeOpacity !== "" ? parseFloat(cs.strokeOpacity) : 1;
    return Number.isFinite(sw) && sw > 0 && (!Number.isFinite(so) || so > 0);
  }

  function mapPoint(ctm, x, y) {
    return [ctm.a * x + ctm.c * y + ctm.e, ctm.b * x + ctm.d * y + ctm.f];
  }

  function strokeHalfWidth(el, ctm) {
    const cs = window.getComputedStyle(el);
    const sw = parseFloat((cs && cs.strokeWidth) || "1");
    if (!Number.isFinite(sw) || sw <= 0) return 0;
    if ((el.getAttribute("vector-effect") || "").trim().toLowerCase() === "non-scaling-stroke") {
      return sw / 2;
    }
    const sx = Math.hypot(ctm.a, ctm.b);
    const sy = Math.hypot(ctm.c, ctm.d);
    const scale = (sx + sy) / 2 || 1;
    return (sw * scale) / 2;
  }

  function sampleSubpath(subpathD, ctm) {
    const tmp = document.createElementNS("http://www.w3.org/2000/svg", "path");
    tmp.setAttribute("d", subpathD);
    let total = 0;
    try {
      total = tmp.getTotalLength();
    } catch (_err) {
      return [];
    }
    if (!Number.isFinite(total) || total <= 0) return [];
    const steps = Math.max(8, Math.min(400, Math.ceil(total / 4)));
    const segs = [];
    let prev = tmp.getPointAtLength(0);
    let [px, py] = mapPoint(ctm, prev.x, prev.y);
    for (let i = 1; i <= steps; i++) {
      const pt = tmp.getPointAtLength((total * i) / steps);
      const [nx, ny] = mapPoint(ctm, pt.x, pt.y);
      segs.push([px, py, nx, ny]);
      px = nx;
      py = ny;
    }
    return segs;
  }

  function extractPathSegments(pathEl, ctm) {
    const d = (pathEl.getAttribute("d") || "").trim();
    if (!d) return [];

    const NUM_RE = /^[-+]?(?:\d*\.\d+|\d+\.?)(?:[eE][-+]?\d+)?/;
    const segments = [];
    let pos = 0;
    let cmd = "";
    let cx = 0, cy = 0, sx = 0, sy = 0;
    let prevCtrlX = null, prevCtrlY = null, prevCmd = "";

    function skipSep() {
      while (pos < d.length && /[\s,]/.test(d[pos])) pos++;
    }

    function readNum() {
      skipSep();
      const match = NUM_RE.exec(d.slice(pos));
      if (!match) return null;
      pos += match[0].length;
      const val = parseFloat(match[0]);
      return Number.isFinite(val) ? val : null;
    }

    function readFlag() {
      skipSep();
      if (pos >= d.length) return null;
      const ch = d[pos];
      if (ch !== "0" && ch !== "1") return null;
      pos++;
      return ch === "1" ? 1 : 0;
    }

    function addLine(x1, y1, x2, y2) {
      const [ax, ay] = mapPoint(ctm, x1, y1);
      const [bx, by] = mapPoint(ctm, x2, y2);
      segments.push([ax, ay, bx, by]);
    }

    while (pos < d.length) {
      skipSep();
      if (pos >= d.length) break;
      if (/^[a-zA-Z]$/.test(d[pos])) {
        cmd = d[pos++];
      } else if (!cmd) {
        break;
      }

      if (cmd === "Z" || cmd === "z") {
        if (cx !== sx || cy !== sy) addLine(cx, cy, sx, sy);
        cx = sx;
        cy = sy;
        prevCtrlX = null;
        prevCtrlY = null;
        prevCmd = cmd;
        cmd = "";
        continue;
      }

      if (cmd === "M" || cmd === "m") {
        const x = readNum(), y = readNum();
        if (x === null || y === null) break;
        cx = cmd === "m" ? cx + x : x;
        cy = cmd === "m" ? cy + y : y;
        sx = cx;
        sy = cy;
        prevCtrlX = null;
        prevCtrlY = null;
        prevCmd = cmd;
        cmd = cmd === "m" ? "l" : "L";
      } else if (cmd === "L" || cmd === "l") {
        const x = readNum(), y = readNum();
        if (x === null || y === null) break;
        const nx = cmd === "l" ? cx + x : x;
        const ny = cmd === "l" ? cy + y : y;
        addLine(cx, cy, nx, ny);
        cx = nx;
        cy = ny;
        prevCtrlX = null;
        prevCtrlY = null;
        prevCmd = cmd;
      } else if (cmd === "H" || cmd === "h") {
        const x = readNum();
        if (x === null) break;
        const nx = cmd === "h" ? cx + x : x;
        addLine(cx, cy, nx, cy);
        cx = nx;
        prevCtrlX = null;
        prevCtrlY = null;
        prevCmd = cmd;
      } else if (cmd === "V" || cmd === "v") {
        const y = readNum();
        if (y === null) break;
        const ny = cmd === "v" ? cy + y : y;
        addLine(cx, cy, cx, ny);
        cy = ny;
        prevCtrlX = null;
        prevCtrlY = null;
        prevCmd = cmd;
      } else if (cmd === "C" || cmd === "c") {
        const x1 = readNum(), y1 = readNum(), x2 = readNum(), y2 = readNum(), x = readNum(), y = readNum();
        if (x1 === null || y1 === null || x2 === null || y2 === null || x === null || y === null) break;
        const ax1 = cmd === "c" ? cx + x1 : x1, ay1 = cmd === "c" ? cy + y1 : y1;
        const ax2 = cmd === "c" ? cx + x2 : x2, ay2 = cmd === "c" ? cy + y2 : y2;
        const nx = cmd === "c" ? cx + x : x, ny = cmd === "c" ? cy + y : y;
        segments.push(...sampleSubpath(`M ${cx} ${cy} C ${ax1} ${ay1} ${ax2} ${ay2} ${nx} ${ny}`, ctm));
        prevCtrlX = ax2;
        prevCtrlY = ay2;
        cx = nx;
        cy = ny;
        prevCmd = cmd;
      } else if (cmd === "S" || cmd === "s") {
        const x2 = readNum(), y2 = readNum(), x = readNum(), y = readNum();
        if (x2 === null || y2 === null || x === null || y === null) break;
        const isCubicPrev =
          prevCmd === "C" || prevCmd === "c" || prevCmd === "S" || prevCmd === "s";
        const ax1 = isCubicPrev && prevCtrlX !== null ? 2 * cx - prevCtrlX : cx;
        const ay1 = isCubicPrev && prevCtrlY !== null ? 2 * cy - prevCtrlY : cy;
        const ax2 = cmd === "s" ? cx + x2 : x2, ay2 = cmd === "s" ? cy + y2 : y2;
        const nx = cmd === "s" ? cx + x : x, ny = cmd === "s" ? cy + y : y;
        segments.push(...sampleSubpath(`M ${cx} ${cy} C ${ax1} ${ay1} ${ax2} ${ay2} ${nx} ${ny}`, ctm));
        prevCtrlX = ax2;
        prevCtrlY = ay2;
        cx = nx;
        cy = ny;
        prevCmd = cmd;
      } else if (cmd === "Q" || cmd === "q") {
        const x1 = readNum(), y1 = readNum(), x = readNum(), y = readNum();
        if (x1 === null || y1 === null || x === null || y === null) break;
        const ax1 = cmd === "q" ? cx + x1 : x1, ay1 = cmd === "q" ? cy + y1 : y1;
        const nx = cmd === "q" ? cx + x : x, ny = cmd === "q" ? cy + y : y;
        segments.push(...sampleSubpath(`M ${cx} ${cy} Q ${ax1} ${ay1} ${nx} ${ny}`, ctm));
        prevCtrlX = ax1;
        prevCtrlY = ay1;
        cx = nx;
        cy = ny;
        prevCmd = cmd;
      } else if (cmd === "T" || cmd === "t") {
        const x = readNum(), y = readNum();
        if (x === null || y === null) break;
        const isQuadPrev =
          prevCmd === "Q" || prevCmd === "q" || prevCmd === "T" || prevCmd === "t";
        const ax1 = isQuadPrev && prevCtrlX !== null ? 2 * cx - prevCtrlX : cx;
        const ay1 = isQuadPrev && prevCtrlY !== null ? 2 * cy - prevCtrlY : cy;
        const nx = cmd === "t" ? cx + x : x, ny = cmd === "t" ? cy + y : y;
        segments.push(...sampleSubpath(`M ${cx} ${cy} Q ${ax1} ${ay1} ${nx} ${ny}`, ctm));
        prevCtrlX = ax1;
        prevCtrlY = ay1;
        cx = nx;
        cy = ny;
        prevCmd = cmd;
      } else if (cmd === "A" || cmd === "a") {
        const rx = readNum(), ry = readNum(), rot = readNum();
        const laf = readFlag(), sf = readFlag();
        const x = readNum(), y = readNum();
        if (
          rx === null || ry === null || rot === null ||
          laf === null || sf === null || x === null || y === null
        ) break;
        const nx = cmd === "a" ? cx + x : x, ny = cmd === "a" ? cy + y : y;
        segments.push(...sampleSubpath(`M ${cx} ${cy} A ${rx} ${ry} ${rot} ${laf} ${sf} ${nx} ${ny}`, ctm));
        prevCtrlX = null;
        prevCtrlY = null;
        cx = nx;
        cy = ny;
        prevCmd = cmd;
      } else {
        break;
      }
    }
    return segments;
  }

  function extractSegments(el) {
    const ctm = el.getScreenCTM && el.getScreenCTM();
    if (!ctm) return { segments: [], halfStroke: 0 };
    const tag = (el.tagName || "").toLowerCase();
    const halfStroke = strokeHalfWidth(el, ctm);
    if (tag === "line") {
      const [x1, y1] = mapPoint(ctm, el.x1.baseVal.value, el.y1.baseVal.value);
      const [x2, y2] = mapPoint(ctm, el.x2.baseVal.value, el.y2.baseVal.value);
      return { segments: [[x1, y1, x2, y2]], halfStroke };
    }
    if (tag === "polyline") {
      const pts = el.points;
      const segs = [];
      for (let i = 0; i + 1 < pts.numberOfItems; i++) {
        const a = pts.getItem(i);
        const b = pts.getItem(i + 1);
        const [x1, y1] = mapPoint(ctm, a.x, a.y);
        const [x2, y2] = mapPoint(ctm, b.x, b.y);
        segs.push([x1, y1, x2, y2]);
      }
      return { segments: segs, halfStroke };
    }
    if (tag === "path") {
      return { segments: extractPathSegments(el, ctm), halfStroke };
    }
    return { segments: [], halfStroke };
  }

  function segmentIntersectsRect(x1, y1, x2, y2, rect, pad) {
    const minX = rect.left - pad;
    const maxX = rect.right + pad;
    const minY = rect.top - pad;
    const maxY = rect.bottom + pad;
    let t0 = 0.0;
    let t1 = 1.0;
    const dx = x2 - x1;
    const dy = y2 - y1;
    const edges = [
      [-dx, x1 - minX],
      [ dx, maxX - x1],
      [-dy, y1 - minY],
      [ dy, maxY - y1],
    ];
    for (const [p, q] of edges) {
      if (Math.abs(p) < 1e-9) {
        if (q < 0) return false;
      } else {
        const r = q / p;
        if (p < 0) {
          if (r > t1) return false;
          if (r > t0) t0 = r;
        } else {
          if (r < t0) return false;
          if (r < t1) t1 = r;
        }
      }
    }
    return t0 <= t1;
  }

  const overflow = [];
  const docEl = document.documentElement;
  if (docEl.scrollWidth > docEl.clientWidth + tolerance) {
    overflow.push({
      element: "documentElement",
      detail: `scrollWidth ${docEl.scrollWidth} > clientWidth ${docEl.clientWidth}`,
    });
  }
  if (docEl.scrollHeight > docEl.clientHeight + tolerance) {
    overflow.push({
      element: "documentElement",
      detail: `scrollHeight ${docEl.scrollHeight} > clientHeight ${docEl.clientHeight}`,
    });
  }
  for (const el of document.querySelectorAll("body, body *")) {
    if (!isRendered(el)) continue;
    const rect = el.getBoundingClientRect();
    if (rect.width <= 0 || rect.height <= 0) continue;
    if (
      rect.left < -tolerance ||
      rect.top < -tolerance ||
      rect.right > width + tolerance ||
      rect.bottom > height + tolerance
    ) {
      const b = [
        Math.round(rect.left),
        Math.round(rect.top),
        Math.round(rect.right),
        Math.round(rect.bottom),
      ];
      overflow.push({
        element: describeEl(el),
        rect: {
          left: Math.round(rect.left * 100) / 100,
          top: Math.round(rect.top * 100) / 100,
          right: Math.round(rect.right * 100) / 100,
          bottom: Math.round(rect.bottom * 100) / 100,
        },
        detail: `bounds [${b.join(",")}] exceed viewport ${width}x${height}`,
      });
    }
  }

  const labelNodes = [];
  const seenLabels = new Set();
  for (const el of document.querySelectorAll("[data-qa-label], h1, h2, h3, h4, h5, h6, svg text")) {
    if (seenLabels.has(el) || !isRendered(el)) continue;
    const rect = el.getBoundingClientRect();
    if (rect.width <= 0 || rect.height <= 0) continue;
    seenLabels.add(el);
    labelNodes.push({ el, desc: describeEl(el), rect });
  }

  const label_overlaps = [];
  for (let i = 0; i < labelNodes.length; i++) {
    for (let j = i + 1; j < labelNodes.length; j++) {
      const a = labelNodes[i];
      const b = labelNodes[j];
      if (a.el.contains(b.el) || b.el.contains(a.el)) continue;
      const ow = Math.min(a.rect.right, b.rect.right) - Math.max(a.rect.left, b.rect.left);
      const oh = Math.min(a.rect.bottom, b.rect.bottom) - Math.max(a.rect.top, b.rect.top);
      if (ow > 0.5 && oh > 0.5) {
        label_overlaps.push({
          a: a.desc,
          b: b.desc,
          overlap: {
            width: Math.round(ow * 100) / 100,
            height: Math.round(oh * 100) / 100,
          },
        });
      }
    }
  }

  const strokeGeoms = [];
  for (const el of document.querySelectorAll("svg line, svg path, svg polyline")) {
    if (!isRendered(el) || !hasVisibleStroke(el)) continue;
    const { segments, halfStroke } = extractSegments(el);
    if (!segments.length) continue;
    strokeGeoms.push({
      el,
      tag: (el.tagName || "").toLowerCase(),
      desc: describeEl(el),
      segments,
      halfStroke,
    });
  }

  const svgLabelNodes = [];
  const seenSvgLabels = new Set();
  for (const el of document.querySelectorAll("svg text, [data-qa-label]")) {
    if (seenSvgLabels.has(el) || !isRendered(el)) continue;
    const rect = el.getBoundingClientRect();
    if (rect.width <= 0 || rect.height <= 0) continue;
    seenSvgLabels.add(el);
    svgLabelNodes.push({ el, desc: describeEl(el), rect });
  }

  const line_label_collisions = [];
  for (const label of svgLabelNodes) {
    for (const geom of strokeGeoms) {
      if (label.el.contains(geom.el) || geom.el.contains(label.el)) continue;
      const hit = geom.segments.some(([x1, y1, x2, y2]) =>
        segmentIntersectsRect(x1, y1, x2, y2, label.rect, geom.halfStroke)
      );
      if (hit) {
        line_label_collisions.push({
          label: label.desc,
          line: geom.desc,
        });
      }
    }
  }

  const pillNodes = [];
  const seenPills = new Set();
  for (const el of document.querySelectorAll("[data-qa-pill]")) {
    if (seenPills.has(el) || !isRendered(el)) continue;
    const rect = el.getBoundingClientRect();
    if (rect.width <= 0 || rect.height <= 0) continue;
    seenPills.add(el);
    pillNodes.push({ el, desc: describeEl(el), rect });
  }

  const polyGeoms = strokeGeoms.filter((g) => g.tag === "polyline" || g.tag === "path");
  const pill_polyline_overlaps = [];
  for (const pill of pillNodes) {
    for (const geom of polyGeoms) {
      if (pill.el.contains(geom.el) || geom.el.contains(pill.el)) continue;
      const hit = geom.segments.some(([x1, y1, x2, y2]) =>
        segmentIntersectsRect(x1, y1, x2, y2, pill.rect, geom.halfStroke)
      );
      if (hit) {
        pill_polyline_overlaps.push({
          pill: pill.desc,
          polyline: geom.desc,
        });
      }
    }
  }

  return {
    overflow,
    label_overlaps,
    line_label_collisions,
    pill_polyline_overlaps,
  };
}
"""


def pillow_available() -> bool:
    """Return True when Pillow's Image and ImageDraw modules are available."""
    return Image is not None and ImageDraw is not None


def playwright_available() -> bool:
    """Return True when the optional Playwright package is discoverable."""
    try:
        return importlib.util.find_spec("playwright") is not None
    except (ImportError, ModuleNotFoundError, ValueError):
        return False


def _empty_dom_checks() -> dict[str, list[dict[str, Any]]]:
    return {
        "overflow": [],
        "label_overlaps": [],
        "line_label_collisions": [],
        "pill_polyline_overlaps": [],
    }


def _validate_viewport(viewport: tuple[int, int]) -> tuple[int, int]:
    if len(viewport) != 2:
        raise ValueError(f"viewport must be (width, height), got {viewport!r}")
    width, height = int(viewport[0]), int(viewport[1])
    if width <= 0 or height <= 0:
        raise ValueError(f"viewport dimensions must be positive, got {width}x{height}")
    return width, height


def _load_sync_playwright():
    from playwright.sync_api import sync_playwright

    return sync_playwright


def check_html_dom_qa(
    html_path: Path,
    *,
    viewport: tuple[int, int] = DEFAULT_DOM_VIEWPORT,
) -> dict[str, Any]:
    """Run offline headless-Chromium DOM-QA checks on a local HTML/SVG file.

    Checks viewport overflow, label overlaps, line-label collisions, and SVG
    pill-box overlaps against polyline/path segments. Degrades cleanly with
    ``status="skipped"`` and ``reason="playwright_unavailable"`` when
    Playwright or Chromium is unavailable.
    """
    width, height = _validate_viewport(viewport)
    vp_dict = {"width": width, "height": height}
    empty_checks = _empty_dom_checks()

    if not html_path.is_file():
        return {
            "path": str(html_path),
            "status": "failed",
            "passed": False,
            "viewport": vp_dict,
            "checks": empty_checks,
            "problems": ["file not found"],
        }

    if not playwright_available():
        return {
            "path": str(html_path),
            "status": "skipped",
            "passed": None,
            "reason": "playwright_unavailable",
            "viewport": vp_dict,
            "checks": empty_checks,
            "problems": [],
        }

    try:
        sync_playwright = _load_sync_playwright()
    except Exception:
        return {
            "path": str(html_path),
            "status": "skipped",
            "passed": None,
            "reason": "playwright_unavailable",
            "viewport": vp_dict,
            "checks": empty_checks,
            "problems": [],
        }

    def _abort_external(route: Any) -> None:
        url = route.request.url
        if url.startswith("file://") or url.startswith("data:") or url == "about:blank":
            route.continue_()
        else:
            route.abort()

    try:
        with sync_playwright() as pw:
            try:
                browser = pw.chromium.launch(headless=True)
            except Exception:
                return {
                    "path": str(html_path),
                    "status": "skipped",
                    "passed": None,
                    "reason": "playwright_unavailable",
                    "viewport": vp_dict,
                    "checks": empty_checks,
                    "problems": [],
                }
            try:
                context = browser.new_context(
                    viewport={"width": width, "height": height},
                    offline=True,
                )
                try:
                    page = context.new_page()
                    page.route("**/*", _abort_external)
                    page.goto(html_path.resolve().as_uri(), wait_until="load")
                    checks = page.evaluate(
                        _DOM_QA_JS,
                        {"width": width, "height": height, "tolerance": 1.0},
                    )
                finally:
                    context.close()
            finally:
                browser.close()
    except Exception as error:
        return {
            "path": str(html_path),
            "status": "failed",
            "passed": False,
            "viewport": vp_dict,
            "checks": empty_checks,
            "problems": [f"dom qa execution error ({type(error).__name__}): {error}"],
        }

    problems: list[str] = []
    for item in checks["overflow"]:
        problems.append(f"overflow: {item['element']} ({item['detail']})")
    for item in checks["label_overlaps"]:
        problems.append(
            f"label_overlap: {item['a']} overlaps {item['b']} "
            f"({item['overlap']['width']}x{item['overlap']['height']}px)"
        )
    for item in checks["line_label_collisions"]:
        problems.append(f"line_label_collision: {item['label']} intersects {item['line']}")
    for item in checks["pill_polyline_overlaps"]:
        problems.append(f"pill_polyline_overlap: {item['pill']} intersects {item['polyline']}")

    passed = len(problems) == 0
    return {
        "path": str(html_path),
        "status": "ok" if passed else "failed",
        "passed": passed,
        "viewport": vp_dict,
        "checks": checks,
        "problems": problems,
    }


def run_dom_qa(
    entries: Sequence[tuple[str, Path]],
    *,
    viewport: tuple[int, int] = DEFAULT_DOM_VIEWPORT,
    output_path: Path | None = None,
) -> dict[str, Any]:
    """Run DOM-QA across a sequence of (label, html_path) pairs."""
    width, height = _validate_viewport(viewport)
    vp_dict = {"width": width, "height": height}
    available = playwright_available()

    if not entries:
        report: dict[str, Any] = {
            "playwright_available": available,
            "status": "skipped",
            "passed": None,
            "reason": "no_entries",
            "viewport": vp_dict,
            "count": 0,
            "items": [],
        }
    else:
        items: list[dict[str, Any]] = []
        for label, path in entries:
            res = check_html_dom_qa(path, viewport=(width, height))
            items.append({"label": label, **res})

        statuses = [item["status"] for item in items]
        skipped_count = sum(1 for s in statuses if s == "skipped")
        if any(s == "failed" for s in statuses):
            overall_status = "failed"
            overall_passed: bool | None = False
            reason: str | None = None
        elif all(s == "skipped" for s in statuses):
            overall_status = "skipped"
            overall_passed = None
            reason = items[0].get("reason", "playwright_unavailable")
        elif skipped_count > 0:
            overall_status = "partial"
            overall_passed = None
            reason = f"{skipped_count} of {len(statuses)} html file(s) skipped"
        else:
            overall_status = "ok"
            overall_passed = True
            reason = None

        report = {
            "playwright_available": available and overall_status != "skipped",
            "status": overall_status,
            "passed": overall_passed,
            "viewport": vp_dict,
            "count": len(items),
            "skipped_count": skipped_count,
            "items": items,
        }
        if reason is not None:
            report["reason"] = reason

    if output_path is not None:
        output_path.parent.mkdir(parents=True, exist_ok=True)
        output_path.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    return report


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
    html_entries: Sequence[tuple[str, Path]] | None = None,
    viewport: tuple[int, int] = DEFAULT_DOM_VIEWPORT,
    min_edge: int = MIN_IMAGE_EDGE,
    max_bytes: int = DEFAULT_MAX_IMAGE_BYTES,
    allowed_ratios: tuple[tuple[int, int], ...] = DEFAULT_ALLOWED_RATIOS,
) -> dict[str, Any]:
    """Run image checks, optional previews/sheet, and optional HTML DOM-QA into a JSON report."""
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

    report: dict[str, Any] = {
        "pillow_available": pillow_available(),
        "passed": passed,
        "count": len(items),
        "items": items,
        "contact_sheet": sheet_result,
    }

    if html_entries is not None:
        dom_qa = run_dom_qa(html_entries, viewport=viewport)
        report["playwright_available"] = dom_qa["playwright_available"]
        report["dom_qa"] = dom_qa
        if dom_qa["status"] == "failed":
            report["passed"] = False

    if output_path is not None:
        output_path.parent.mkdir(parents=True, exist_ok=True)
        output_path.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    return report


__all__ = [
    "DEFAULT_ALLOWED_RATIOS",
    "DEFAULT_DOM_VIEWPORT",
    "DEFAULT_MAX_IMAGE_BYTES",
    "build_contact_sheet",
    "build_qa_report",
    "check_html_dom_qa",
    "check_image_dimensions",
    "generate_mobile_preview",
    "pillow_available",
    "playwright_available",
    "run_dom_qa",
]
