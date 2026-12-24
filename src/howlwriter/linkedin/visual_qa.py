"""Visual QA helpers for LinkedIn campaign images and HTML/SVG cards.

Degrades cleanly when optional Pillow or Playwright/Chromium dependencies are
unavailable.
"""

from __future__ import annotations

import hashlib
import importlib.util
import json
import re
from pathlib import Path
from typing import Any, Sequence
from urllib.parse import unquote, urlsplit

from howlwriter.linkedin.content_checks import MAX_IMAGE_PIXELS, MIN_IMAGE_EDGE, image_info

try:
    from PIL import Image, ImageDraw
except ImportError:  # pragma: no cover - tested via monkeypatching Image = None
    Image = None  # type: ignore[assignment]
    ImageDraw = None  # type: ignore[assignment]

DEFAULT_ALLOWED_RATIOS: tuple[tuple[int, int], ...] = ((1, 1), (4, 5), (16, 9), (191, 100))
DEFAULT_MAX_IMAGE_BYTES = 8 * 1024 * 1024
DEFAULT_DOM_VIEWPORT: tuple[int, int] = (1080, 1350)
_PAGE_TIMEOUT_MS = 15_000
_SCRIPT_NOTE = "card contains a script element; scripts were not run"
_FILE_URL_RE = re.compile(r"file://[^\s\"'<>]*")
_ABSOLUTE_PATH_RE = re.compile(r"(?<![\w./:-])/(?:[^\s\"'<>/]+/)+([^\s\"'<>/]*)")
# A quoted path, as exception messages write it: the quotes delimit it even with spaces.
_QUOTED_PATH_RE = re.compile(r"'/[^'\n/]+/[^'\n]*'|\"/[^\"\n/]+/[^\"\n]*\"")
# A file directly below the root. Only error messages are searched for it, because card
# text such as "/about" looks the same.
_ROOT_LEVEL_PATH_RE = re.compile(r"""(?<=['"])/(?=[^\s'"/])|(?<![\w./:<'"-])/(?=[^\s'"<>/])""")

_DOM_QA_JS = r"""
({ width, height, tolerance }) => {
  const SKIP_TAGS = new Set([
    "SCRIPT", "STYLE", "LINK", "META", "TITLE", "HEAD", "BR", "WBR",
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
    const alphaMatch =
      stroke.match(/^(?:rgba|hsla)\([^)]*,\s*([0-9.]+%?)\s*\)$/) ||
      stroke.match(/\/\s*([0-9.]+(?:e-?\d+)?%?|none)\s*\)$/);
    if (alphaMatch && (alphaMatch[1] === "none" || parseFloat(alphaMatch[1]) <= 0)) return false;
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
    if (cs.getPropertyValue("vector-effect").trim().toLowerCase() === "non-scaling-stroke") {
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

  const docEl = document.documentElement;
  const SVG_NS = "http://www.w3.org/2000/svg";
  const rootStyle = window.getComputedStyle(docEl);
  // The overflow of <html>, or of <body> when <html> is visible, applies to the viewport.
  const viewportSource =
    rootStyle.overflowX === "visible" && rootStyle.overflowY === "visible" ? document.body : docEl;
  const viewportStyle = viewportSource ? window.getComputedStyle(viewportSource) : rootStyle;
  // A standalone SVG file has no body, and nothing outside its canvas is ever visible.
  const svgDocument = docEl.namespaceURI === SVG_NS;
  const viewportClipsX = svgDocument || viewportStyle.overflowX !== "visible";
  const viewportClipsY = svgDocument || viewportStyle.overflowY !== "visible";

  function establishesFixedBlock(cs) {
    const set = (value) => Boolean(value) && value !== "none";
    return (
      set(cs.transform) || set(cs.translate) || set(cs.rotate) || set(cs.scale) ||
      set(cs.perspective) || set(cs.filter) || set(cs.backdropFilter) ||
      /paint|layout|strict|content/.test(cs.contain || "") ||
      /transform|perspective|filter|translate|rotate|scale/.test(cs.willChange || "")
    );
  }

  function isSvgText(el) {
    return el.namespaceURI === SVG_NS && el.tagName === "text";
  }

  // Scrollbars need no allowance: Playwright hides them in headless Chromium.
  function clipBox(el, cs) {
    if (el.namespaceURI === SVG_NS) {
      const tag = el.tagName;
      if (tag !== "svg" && tag !== "foreignObject") return null;
      if (tag === "foreignObject" || el.parentNode.namespaceURI === SVG_NS) {
        const ctm = tag === "foreignObject" ? el.getScreenCTM() : el.parentNode.getScreenCTM();
        if (!ctm) return null;
        const x = el.x.baseVal.value, y = el.y.baseVal.value;
        const [x1, y1] = mapPoint(ctm, x, y);
        const [x2, y2] = mapPoint(ctm, x + el.width.baseVal.value, y + el.height.baseVal.value);
        return { left: Math.min(x1, x2), right: Math.max(x1, x2),
                 top: Math.min(y1, y2), bottom: Math.max(y1, y2) };
      }
    } else if (cs.display === "inline" || cs.display === "contents") {
      return null;
    }
    const r = el.getBoundingClientRect();
    const px = (value) => parseFloat(value) || 0;
    const svg = el.namespaceURI === SVG_NS;
    // Untransformed border-box size; an outer <svg> has no offsetWidth or offsetHeight.
    const layoutSize = (dimension, first, second) => {
      if (!svg) return dimension === "width" ? el.offsetWidth : el.offsetHeight;
      if (cs.boxSizing === "border-box") return px(cs[dimension]);
      return [first, second].reduce(
        (sum, side) => sum + px(cs[`padding${side}`]) + px(cs[`border${side}Width`]), px(cs[dimension]));
    };
    // Each axis has its own scale: transforms need not be uniform.
    const layoutWidth = layoutSize("width", "Left", "Right");
    const layoutHeight = layoutSize("height", "Top", "Bottom");
    const scaleX = layoutWidth ? r.width / layoutWidth : 1;
    const scaleY = layoutHeight ? r.height / layoutHeight : 1;
    const inset = (side, scale) =>
      (px(cs[`border${side}Width`]) + (svg ? px(cs[`padding${side}`]) : 0)) * scale;
    return { left: r.left + inset("Left", scaleX), right: r.right - inset("Right", scaleX),
             top: r.top + inset("Top", scaleY), bottom: r.bottom - inset("Bottom", scaleY) };
  }

  function applyClip(bounds, el, cs) {
    if (el === viewportSource) return;
    const paint = /paint|strict|content/.test(cs.contain || "");
    const clipX = paint || cs.overflowX !== "visible";
    const clipY = paint || cs.overflowY !== "visible";
    if (!clipX && !clipY) return;
    const box = clipBox(el, cs);
    if (!box) return;
    if (clipX) {
      bounds.minX = Math.max(bounds.minX, box.left);
      bounds.maxX = Math.min(bounds.maxX, box.right);
    }
    if (clipY) {
      bounds.minY = Math.max(bounds.minY, box.top);
      bounds.maxY = Math.min(bounds.maxY, box.bottom);
    }
  }

  // The containing-block chain that can clip: absolute and fixed boxes escape some ancestors.
  function clippers(el, includeSelf) {
    const own = window.getComputedStyle(el);
    const chain = includeSelf ? [el] : [];
    let position = own.position;
    for (let p = el.parentElement; p && p !== docEl; p = p.parentElement) {
      const cs = window.getComputedStyle(p);
      if (p.namespaceURI !== SVG_NS) {
        if (cs.display === "contents") continue;
        if (position === "fixed" && !establishesFixedBlock(cs)) continue;
        if (position === "absolute" && cs.position === "static" && !establishesFixedBlock(cs)) continue;
      }
      chain.push(p);
      position = cs.position;
    }
    return chain;
  }

  function unbounded() {
    return { minX: -Infinity, maxX: Infinity, minY: -Infinity, maxY: Infinity };
  }

  function clipBounds(chain) {
    const bounds = unbounded();
    for (const el of chain) applyClip(bounds, el, window.getComputedStyle(el));
    if (viewportClipsX) {
      bounds.minX = Math.max(bounds.minX, 0);
      bounds.maxX = Math.min(bounds.maxX, width);
    }
    if (viewportClipsY) {
      bounds.minY = Math.max(bounds.minY, 0);
      bounds.maxY = Math.min(bounds.maxY, height);
    }
    return bounds;
  }

  // The client rects of an element's own visible text; whitespace is never measured. SVG
  // spans (<tspan>, <textPath>, <a>) are elements of their own, each judged by its own
  // visibility and position.
  function textRects(el) {
    if (el.namespaceURI === SVG_NS && !el.closest("text")) return [];
    const rects = [];
    for (const node of el.childNodes) {
      if (node.nodeType !== Node.TEXT_NODE) continue;
      for (const word of node.nodeValue.matchAll(/\S+/g)) {
        const range = document.createRange();
        range.setStart(node, word.index);
        range.setEnd(node, word.index + word[0].length);
        for (const r of range.getClientRects()) {
          if (r.width > 0 && r.height > 0) rects.push(r);
        }
      }
    }
    return rects;
  }

  // Blank space a tight line-height leaves above and below the glyphs, outside the line box.
  function lineSlack(el, rect) {
    if (el.namespaceURI === SVG_NS) return 0;
    const lineHeight = parseFloat(window.getComputedStyle(el).lineHeight);
    if (!Number.isFinite(lineHeight)) return 0;
    let scale = el.offsetHeight ? el.getBoundingClientRect().height / el.offsetHeight : 1;
    if (!(scale > 0) || Math.abs(scale - 1) < 0.02) scale = 1;
    const content = rect.height / scale;
    return Math.max(0, Math.min((content - lineHeight) / 2, 0.2 * content)) * scale;
  }

  // True when screen rectangles misstate this box: rotated, skewed, flipped or 3D.
  function isTurned(el) {
    for (let p = el; p; p = p.parentElement) {
      const cs = window.getComputedStyle(p);
      if (cs.transform !== "none") {
        const m = new DOMMatrixReadOnly(cs.transform);
        if (!m.is2D || Math.abs(m.b) > 1e-4 || Math.abs(m.c) > 1e-4 || m.a < 0 || m.d < 0) return true;
      }
      if (cs.rotate !== "none" && !/^0[a-z]*$/.test(cs.rotate)) return true;
      if (cs.scale !== "none" && /(^|\s)-/.test(cs.scale)) return true;
    }
    return false;
  }

  // Measure with the transforms of `el` and its ancestors set to identity. Text inside `el`
  // shares those transforms, so what is cut off stays the same. Identity (not "none") keeps
  // the containing blocks, and therefore the layout.
  function inLocalFrame(el, measure) {
    const identity = {
      transform: "matrix(1, 0, 0, 1, 0, 0)", rotate: "0deg", scale: "1", translate: "0px",
    };
    const saved = [];
    for (let p = el; p; p = p.parentElement) {
      const cs = window.getComputedStyle(p);
      const changed = Object.keys(identity).filter((name) => cs[name] && cs[name] !== "none");
      if (!changed.length) continue;
      saved.push([p, p.getAttribute("style")]);
      p.style.setProperty("transition", "none", "important");
      for (const name of changed) p.style.setProperty(name, identity[name], "important");
    }
    try {
      return measure();
    } finally {
      for (const [p, style] of saved) {
        if (style === null) p.removeAttribute("style");
        else p.setAttribute("style", style);
      }
    }
  }

  // Record in `lost` the most pixels of the element's own text outside `bounds`, per side.
  function addTextLoss(el, bounds, lost) {
    for (const r of textRects(el)) {
      const slack = lineSlack(el, r);
      const sides = [
        ["left", Math.min(r.width, bounds.minX - r.left), tolerance],
        ["right", Math.min(r.width, r.right - bounds.maxX), tolerance],
        ["top", Math.min(r.height, bounds.minY - r.top), tolerance + slack],
        ["bottom", Math.min(r.height, r.bottom - bounds.maxY), tolerance + slack],
      ];
      for (const [side, pixels, allowed] of sides) {
        if (pixels > allowed) lost[side] = Math.max(lost[side] || 0, pixels);
      }
    }
  }

  const clipped_text = [];
  const overflow = [];
  const excused = [];
  for (const el of document.querySelectorAll(svgDocument ? "*" : "body, body *")) {
    if (!isRendered(el)) continue;
    const texts = textRects(el);
    if (texts.length) {
      const chain = clippers(el, true);
      const turned = chain.filter((c) => c !== viewportSource && isTurned(c));
      const bounds = clipBounds(chain.filter((c) => !turned.includes(c)));
      const lost = {};
      addTextLoss(el, {
        minX: Math.max(bounds.minX, 0), maxX: Math.min(bounds.maxX, width),
        minY: Math.max(bounds.minY, 0), maxY: Math.min(bounds.maxY, height),
      }, lost);
      for (const clipper of turned) {
        inLocalFrame(clipper, () => {
          const local = unbounded();
          applyClip(local, clipper, window.getComputedStyle(clipper));
          addTextLoss(el, local, lost);
        });
      }
      for (const [side, pixels] of Object.entries(lost)) {
        clipped_text.push({ element: describeEl(el), side, pixels: Math.round(pixels * 10) / 10 });
      }
    }
    const rect = el.getBoundingClientRect();
    if (rect.width <= 0 || rect.height <= 0) continue;
    if (
      rect.left < -tolerance ||
      rect.top < -tolerance ||
      rect.right > width + tolerance ||
      rect.bottom > height + tolerance
    ) {
      if (!texts.length) {
        const bounds = clipBounds(clippers(el, false));
        const left = Math.max(rect.left, bounds.minX), right = Math.min(rect.right, bounds.maxX);
        const top = Math.max(rect.top, bounds.minY), bottom = Math.min(rect.bottom, bounds.maxY);
        const clipped =
          left > rect.left || top > rect.top || right < rect.right || bottom < rect.bottom;
        const remainsInside =
          right <= left || bottom <= top ||
          (left >= -tolerance && top >= -tolerance &&
            right <= width + tolerance && bottom <= height + tolerance);
        if (clipped && remainsInside) {
          excused.push(el);
          continue;
        }
      }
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

  // Document scroll size, measured without the excused decorations (their styles are restored).
  const styles = excused.map((el) => el.getAttribute("style"));
  for (const el of excused) el.style.setProperty("display", "none", "important");
  const documentOverflow = [];
  if (docEl.scrollWidth > docEl.clientWidth + tolerance) {
    documentOverflow.push({
      element: "documentElement",
      detail: `scrollWidth ${docEl.scrollWidth} > clientWidth ${docEl.clientWidth}`,
    });
  }
  if (docEl.scrollHeight > docEl.clientHeight + tolerance) {
    documentOverflow.push({
      element: "documentElement",
      detail: `scrollHeight ${docEl.scrollHeight} > clientHeight ${docEl.clientHeight}`,
    });
  }
  excused.forEach((el, i) => {
    if (styles[i] === null) el.removeAttribute("style");
    else el.setAttribute("style", styles[i]);
  });
  overflow.unshift(...documentOverflow);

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
      // The line boxes of adjacent SVG text lines touch by a pixel or two.
      const minimum = isSvgText(a.el) && isSvgText(b.el) ? 2 : 0.5;
      if (ow > minimum && oh > minimum) {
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
    clipped_text,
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
        "clipped_text": [],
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


class _BrowserSession:
    """One headless Chromium, launched when the first card needs it."""

    def __init__(self) -> None:
        self._manager: Any = None
        self._browser: Any = None
        self._unavailable = False

    def open(self) -> Any:
        """Return the browser, or None when Playwright or Chromium is unavailable."""
        if self._browser is not None or self._unavailable:
            return self._browser
        try:
            sync_playwright = _load_sync_playwright()
        except Exception:
            self._unavailable = True
            return None
        manager = sync_playwright()
        pw = manager.__enter__()
        self._manager = manager
        try:
            self._browser = pw.chromium.launch(headless=True)
        except Exception:
            self._unavailable = True
        return self._browser

    def close(self) -> None:
        browser, self._browser = self._browser, None
        manager, self._manager = self._manager, None
        try:
            if browser is not None:
                browser.close()
        except Exception:
            pass  # a browser that already died cannot be closed again
        finally:
            if manager is not None:
                manager.__exit__(None, None, None)


def _file_name(match_text: str) -> str:
    return unquote(match_text).rstrip("/").rsplit("/", 1)[-1] or "<path>"


def _scrub_error(error: Exception, known_paths: Sequence[Path]) -> str:
    """First line of an exception message with every filesystem path reduced to its name."""
    lines = str(error).strip().splitlines()
    message = lines[0] if lines else ""
    for path in sorted(known_paths, key=lambda item: len(str(item)), reverse=True):
        if path.name:
            message = message.replace(path.as_uri(), path.name).replace(str(path), path.name)
    return _ROOT_LEVEL_PATH_RE.sub("", _strip_paths(message))


def _strip_paths(text: str) -> str:
    """`text` with every file URL and absolute path in it reduced to its last name."""
    text = _FILE_URL_RE.sub(lambda match: _file_name(match.group(0)), text)

    def _quoted(match: re.Match[str]) -> str:
        quote, path = match.group(0)[0], match.group(0)[1:-1]
        return f"{quote}{path.rstrip('/').rsplit('/', 1)[-1]}{quote}"

    text = _QUOTED_PATH_RE.sub(_quoted, text)
    return _ABSOLUTE_PATH_RE.sub(lambda match: match.group(1) or "<path>", text)


def _asset_problem(url: str, card: Path, root: Path) -> str | None:
    """Why a card may not load `url`, or None when it may."""
    if url.startswith("data:") or url in ("about:blank", "about:srcdoc"):
        return None
    parts = urlsplit(url)
    if parts.scheme != "file":
        return f"blocked_asset: {url} (remote URL)"
    name = _file_name(parts.path)
    if parts.netloc not in ("", "localhost"):
        return f"blocked_asset: {name} (file on another host)"
    try:
        target = Path(unquote(parts.path)).resolve()
    except (OSError, RuntimeError, ValueError):
        return f"blocked_asset: {name} (path cannot be resolved)"
    if root in target.parents:
        return None
    return f"blocked_asset: {name} (outside the card's asset root)"


def _inspect_card(
    browser: Any,
    card: Path,
    root: Path,
    size: tuple[int, int],
    blocked: list[str],
) -> tuple[dict[str, Any], bool]:
    """Load one card in a fresh context; return (checks, has_script). Refusals go to `blocked`."""
    width, height = size

    def _guard(route: Any) -> None:
        problem = _asset_problem(route.request.url, card, root)
        if problem is None:
            route.continue_()
            return
        if problem not in blocked:
            blocked.append(problem)
        route.abort()

    context = browser.new_context(
        viewport={"width": width, "height": height},
        offline=True,
        java_script_enabled=False,
    )
    try:
        context.route("**/*", _guard)
        page = context.new_page()
        page.set_default_timeout(_PAGE_TIMEOUT_MS)
        page.set_default_navigation_timeout(_PAGE_TIMEOUT_MS)
        page.goto(card.as_uri(), wait_until="load")
        has_script = bool(page.evaluate("() => document.querySelector('script') !== null"))
        checks = page.evaluate(_DOM_QA_JS, {"width": width, "height": height, "tolerance": 1.0})
    finally:
        context.close()
    return checks, has_script


def check_html_dom_qa(
    html_path: Path,
    *,
    viewport: tuple[int, int] = DEFAULT_DOM_VIEWPORT,
    asset_root: Path | None = None,
    _session: _BrowserSession | None = None,
) -> dict[str, Any]:
    """Run offline headless-Chromium DOM-QA checks on a local HTML/SVG file.

    Checks viewport overflow, cut-off text, label overlaps, line-label collisions,
    and SVG pill-box overlaps against polyline/path segments, with the card's own
    scripts disabled. The card and every file it loads must lie below `asset_root`
    (default: its parent directory); anything else is a ``blocked_asset`` problem. Degrades
    cleanly with ``status="skipped"`` and ``reason="playwright_unavailable"`` when
    Playwright or Chromium is unavailable.
    """
    width, height = _validate_viewport(viewport)
    vp_dict = {"width": width, "height": height}
    empty_checks = _empty_dom_checks()

    def _rejected(problem: str) -> dict[str, Any]:
        return {
            "path": str(html_path),
            "status": "failed",
            "passed": False,
            "viewport": vp_dict,
            "checks": empty_checks,
            "problems": [problem],
        }

    if not html_path.is_file():
        return _rejected("file not found")

    # Known without a browser, so it fails whether or not Chromium is installed.
    try:
        card = html_path.resolve()
        root = (asset_root if asset_root is not None else html_path.parent).resolve()
    except (OSError, RuntimeError, ValueError):
        return _rejected(f"blocked_asset: {html_path.name} (path cannot be resolved)")
    if root not in card.parents:
        return _rejected(f"blocked_asset: {html_path.name} (outside the card's asset root)")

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

    session = _session if _session is not None else _BrowserSession()
    blocked: list[str] = []
    digest: str | None = None
    known_paths = [card, root, html_path.absolute()]

    def _failed(problem: str) -> dict[str, Any]:
        result = {
            "path": str(html_path),
            "status": "failed",
            "passed": False,
            "viewport": vp_dict,
            "checks": empty_checks,
            "problems": [problem, *blocked],
        }
        if digest is not None:
            result["sha256"] = digest
        return result

    try:
        digest = hashlib.sha256(card.read_bytes()).hexdigest()
        browser = session.open()
        if browser is None:
            return {
                "path": str(html_path),
                "status": "skipped",
                "passed": None,
                "reason": "playwright_unavailable",
                "viewport": vp_dict,
                "checks": empty_checks,
                "problems": [],
            }
        if not browser.is_connected():
            return _failed("dom qa execution error: the browser disconnected")
        checks, has_script = _inspect_card(browser, card, root, (width, height), blocked)
        if hashlib.sha256(card.read_bytes()).hexdigest() != digest:
            return _failed("card file changed while it was being checked")
    except Exception as error:
        return _failed(
            f"dom qa execution error ({type(error).__name__}): {_scrub_error(error, known_paths)}"
        )
    finally:
        if _session is None:
            session.close()

    problems: list[str] = list(blocked)
    for item in checks["clipped_text"]:
        problems.append(
            f"clipped_text: {item['element']} loses {item['pixels']}px on the {item['side']}"
        )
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
    result: dict[str, Any] = {
        "path": str(html_path),
        "status": "ok" if passed else "failed",
        "passed": passed,
        "viewport": vp_dict,
        "checks": checks,
        "problems": problems,
        "sha256": digest,
    }
    if has_script:
        result["notes"] = [_SCRIPT_NOTE]
    return result


def run_dom_qa(
    entries: Sequence[tuple[str, Path]],
    *,
    viewport: tuple[int, int] = DEFAULT_DOM_VIEWPORT,
    output_path: Path | None = None,
    asset_root: Path | None = None,
) -> dict[str, Any]:
    """Run DOM-QA across a sequence of (label, html_path) pairs, using one browser."""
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
        session = _BrowserSession()
        try:
            for label, path in entries:
                res = check_html_dom_qa(
                    path, viewport=(width, height), asset_root=asset_root, _session=session
                )
                items.append({"label": label, **res})
        finally:
            session.close()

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
    digest = hashlib.sha256(data).hexdigest()
    if size_bytes > max_bytes:
        problems.append(f"file size {size_bytes} exceeds max {max_bytes} bytes")

    info = image_info(data)
    if info is None:
        return {
            "path": str(path),
            "bytes": size_bytes,
            "sha256": digest,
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
        "sha256": digest,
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


def _portable_path(raw: str, base: Path | None) -> str:
    """`raw` relative to `base` in POSIX form when it lies below it, otherwise only its name."""
    path = Path(raw)
    if base is not None:
        try:
            return path.resolve().relative_to(base).as_posix()
        except (OSError, RuntimeError, ValueError):
            pass
    return path.name


def _scrub_value(value: Any, prefixes: Sequence[tuple[str, str]]) -> Any:
    """`value` with filesystem paths removed from every string nested in it."""
    if isinstance(value, dict):
        # Path fields are already portable; rewriting them again could damage odd names.
        return {
            key: item if key in ("path", "source", "output") else _scrub_value(item, prefixes)
            for key, item in value.items()
        }
    if isinstance(value, list):
        return [_scrub_value(item, prefixes) for item in value]
    if not isinstance(value, str):
        return value
    for prefix, replacement in prefixes:
        value = value.replace(prefix, replacement)
    return _strip_paths(value)


def _make_portable(
    report: dict[str, Any], base_dir: Path | None, checked: Sequence[Path] = ()
) -> None:
    """Replace every filesystem path the report records or quotes, in place.

    `checked` are the files and roots of this run; naming them literally also covers
    paths containing spaces, which a pattern cannot delimit.
    """
    base = base_dir.resolve() if base_dir is not None else None
    literal: dict[str, str] = {}
    if base is not None:
        for directory in (base, base_dir.absolute()):
            literal[f"{directory.as_uri()}/"] = literal[f"{directory}/"] = ""
    literal[f"{Path.home()}/"] = ""
    for path in checked:
        for form in (path.absolute(), path.resolve()):
            if form.name:
                short = _portable_path(str(form), base)
                literal[form.as_uri()] = literal[str(form)] = short
    # Longest first, so a file is replaced before the directory that holds it.
    prefixes = sorted(literal.items(), key=lambda pair: len(pair[0]), reverse=True)
    records: list[dict[str, Any]] = list(report["items"])
    records += [item["mobile_preview"] for item in report["items"] if "mobile_preview" in item]
    if report["contact_sheet"] is not None:
        records.append(report["contact_sheet"])
    if "dom_qa" in report:
        records += report["dom_qa"]["items"]
    for record in records:
        for key in ("path", "source", "output"):
            if key in record:
                record[key] = _portable_path(record[key], base)
    report.update(_scrub_value(report, prefixes))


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
    base_dir: Path | None = None,
    asset_root: Path | None = None,
) -> dict[str, Any]:
    """Run image checks, optional previews/sheet, and optional HTML DOM-QA into a JSON report.

    ``status`` is "passed", "failed" or "not_executed" (nothing failed, but HTML cards
    were not all checked, or nothing was checked at all); ``passed`` is true only for
    "passed". Recorded and quoted paths are relative to `base_dir`, or bare file names outside it.
    """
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
        dom_qa = run_dom_qa(html_entries, viewport=viewport, asset_root=asset_root)
        report["playwright_available"] = dom_qa["playwright_available"]
        report["dom_qa"] = dom_qa

    dom_status = report["dom_qa"]["status"] if html_entries else None
    if not passed or dom_status == "failed":
        status = "failed"
    elif html_entries and dom_status != "ok":
        status = "not_executed"
        report["reason"] = report["dom_qa"].get("reason") or "html cards were not checked"
    elif not entries and not html_entries:
        status = "not_executed"
        report["reason"] = "no image or html card was checked"
    else:
        status = "passed"
    report["status"] = status
    report["passed"] = status == "passed"
    checked = [path for _label, path in [*entries, *(html_entries or [])]]
    checked += [p for p in (asset_root, mobile_preview_dir, contact_sheet_path) if p is not None]
    _make_portable(report, base_dir, checked)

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
