"""Visual QA helpers for LinkedIn campaign images and HTML/SVG cards.

Degrades cleanly when optional Pillow or Playwright/Chromium dependencies are
unavailable.
"""

from __future__ import annotations

import base64
import hashlib
import importlib.util
import io
import json
import math
import os
import re
import stat
import struct
import uuid
import zlib
from html.parser import HTMLParser
from pathlib import Path
from typing import Any, Sequence
from urllib.parse import unquote, urlsplit
from xml.etree import ElementTree

from howlwriter.linkedin.content_checks import MAX_IMAGE_PIXELS, MIN_IMAGE_EDGE, image_info

try:
    from PIL import Image, ImageDraw
except ImportError:  # pragma: no cover - tested via monkeypatching Image = None
    Image = None  # type: ignore[assignment]
    ImageDraw = None  # type: ignore[assignment]

DEFAULT_ALLOWED_RATIOS: tuple[tuple[int, int], ...] = ((1, 1), (4, 5), (16, 9), (191, 100))
DEFAULT_MAX_IMAGE_BYTES = 8 * 1024 * 1024
DEFAULT_DOM_VIEWPORT: tuple[int, int] = (1080, 1350)
CARD_SUFFIXES = (".html", ".htm", ".svg")
IMAGE_SUFFIXES = (
    ".png", ".jpg", ".jpeg", ".gif", ".webp", ".bmp", ".tif", ".tiff", ".avif", ".heic",
)
REPORT_SCHEMA = "howlwriter.linkedin_visual_qa/v1"
MAX_SVG_SIDE = 8192
_PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"
_SOFTWARE = "howlwriter visual-qa"
_DAMAGED = "image data is incomplete or damaged"
_STRUCTURE_CHECKED = ("png", "jpeg", "gif")  # the types that can be checked without Pillow
_ISOBMFF_BRANDS = (
    b"avif", b"avis", b"heic", b"heix", b"heim", b"heis", b"hevc", b"hevx", b"mif1", b"msf1",
)
_NOT_RENDERED = (  # how the problems of an image that must not be opened for drawing start
    "file not found",
    "unreadable file",
    "unsupported or corrupted image header",
    "file size ",
    "invalid dimensions ",
    _DAMAGED,
)
# CSS pixels per unit for the absolute lengths an SVG root may declare.
_SVG_UNITS = {
    "": 1.0, "px": 1.0, "pt": 96 / 72, "pc": 16.0, "in": 96.0,
    "cm": 96 / 2.54, "mm": 96 / 25.4, "q": 96 / 101.6,
}
_SVG_LENGTH_RE = re.compile(
    r"\s*\+?((?:\d+(?:\.\d*)?|\.\d+)(?:e[+-]?\d+)?)\s*(px|pt|pc|in|cm|mm|q)?\s*", re.IGNORECASE
)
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
    return sampleShape(tmp, ctm);
  }

  function sampleShape(tmp, ctm) {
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
    const joined = (points) => points.slice(1).map((b, i) =>
      [...mapPoint(ctm, ...points[i]), ...mapPoint(ctm, ...b)]);
    if (tag === "line") {
      return { segments: joined([[el.x1.baseVal.value, el.y1.baseVal.value],
        [el.x2.baseVal.value, el.y2.baseVal.value]]), halfStroke };
    }
    if (tag === "polyline" || tag === "polygon") {
      const points = [...Array(el.points.numberOfItems).keys()]
        .map((i) => [el.points.getItem(i).x, el.points.getItem(i).y]);
      if (tag === "polygon" && points.length) points.push(points[0]);
      return { segments: joined(points), halfStroke };
    }
    if (tag === "path") {
      return { segments: extractPathSegments(el, ctm), halfStroke };
    }
    if (tag === "rect" && !el.rx.baseVal.value && !el.ry.baseVal.value) {
      const [x, y, w, h] = ["x", "y", "width", "height"].map((name) => el[name].baseVal.value);
      return { segments: joined([[x, y], [x + w, y], [x + w, y + h], [x, y + h], [x, y]]),
        halfStroke };
    }
    return { segments: sampleShape(el, ctm), halfStroke };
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

  // Measure the card as it ends up: entry animations finished, endless ones at their base state.
  function settle() {
    for (const animation of document.getAnimations()) {
      try {
        if (animation.effect.getComputedTiming().endTime === Infinity) animation.cancel();
        else animation.finish();
      } catch (_err) {
        animation.cancel();
      }
    }
  }
  settle();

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

  const SVG_LABELS = "text, tspan, textPath";
  function isSvgText(el) {
    return el.namespaceURI === SVG_NS && ["text", "tspan", "textPath"].includes(el.tagName);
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
          if (r.width > 0 && r.height > 0) rects.push(
            Object.assign(r, { word: word[0], text: node, at: word.index }));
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
  const at = (x, y) => [Math.round(x), Math.round(y)];
  function cornerOf(el) {
    const r = el.getBoundingClientRect();
    return at(r.left, r.top);
  }

  // A form field draws its value or placeholder itself, so there is no text node to measure.
  const NO_TEXT_INPUTS = new Set(["checkbox", "radio", "range", "color", "file", "image", "hidden"]);
  const PLACEHOLDER_INPUTS = new Set([
    "text", "search", "url", "tel", "email", "password", "number",
  ]);
  function fieldExcess(el) {
    return [
      ["right", el.scrollWidth - el.clientWidth],
      ["bottom", el.scrollHeight - el.clientHeight],
    ];
  }

  // An input's placeholder does not count towards its scroll size: measure it as the value.
  function placeholderExcess(el) {
    const type = el.getAttribute("type");
    el.type = "text";
    el.value = el.placeholder;
    const excess = fieldExcess(el);
    el.value = "";
    if (type === null) el.removeAttribute("type");
    else el.setAttribute("type", type);
    return excess;
  }

  // The text a form control draws without a text node to measure, else "".
  function fieldText(el) {
    if (el.localName === "textarea") return (el.value || el.placeholder).trim();
    if (el.localName === "select") {
      const listed = el.multiple || el.size > 1 ? el.options : el.selectedOptions;
      return [...listed].map((option) => option.label).join(" ").trim();
    }
    if (el.localName !== "input" || NO_TEXT_INPUTS.has(el.type)) return "";
    return (el.value || (PLACEHOLDER_INPUTS.has(el.type) ? el.placeholder : "")).trim();
  }

  function addFieldLoss(el) {
    if (!fieldText(el)) return;
    const input = el.localName === "input";
    const excess = input && !el.value ? placeholderExcess(el) : fieldExcess(el);
    for (const [side, pixels] of excess) {
      if (pixels > tolerance) {
        clipped_text.push({ element: describeEl(el), side, pixels, at: cornerOf(el) });
      }
    }
  }

  // Chromium draws no letter that falls off its path, and gives it an empty box. This covers
  // startOffset, text-anchor, pathLength, textLength and a path that is not there.
  function undrawnLetters(el) {
    let text = el.textContent.replace(/\s+/g, " ");
    const count = el.getNumberOfChars();
    if (count < text.length) text = text.trimStart();
    let lost = 0;
    for (let i = 0; i < count; i++) {
      const box = el.getExtentOfChar(i);
      if (text[i] !== " " && !box.x && !box.y && !box.width && !box.height) lost++;
    }
    return lost;
  }
  const shortPaths = new Set();
  for (const el of document.querySelectorAll("textPath")) {
    if (el.namespaceURI !== SVG_NS || !isRendered(el)) continue;
    const lost = undrawnLetters(el);
    if (!lost) continue;
    shortPaths.add(el);
    clipped_text.push({
      element: describeEl(el),
      detail: `does not fit on its path, ${lost} character(s) are not drawn`,
      at: cornerOf(el),
    });
  }

  const overflow = [];
  const excused = [];
  for (const el of document.querySelectorAll(svgDocument ? "*" : "body, body *")) {
    if (!isRendered(el)) continue;
    // Reported above; where its undrawn letters are said to be means nothing.
    if (el.namespaceURI === SVG_NS && shortPaths.has(el.closest("textPath"))) continue;
    if (el.localName === "input" || el.localName === "textarea") addFieldLoss(el);
    const texts = textRects(el);
    const lost = {};
    if (texts.length) {
      const chain = clippers(el, true);
      const turned = chain.filter((c) => c !== viewportSource && isTurned(c));
      const bounds = clipBounds(chain.filter((c) => !turned.includes(c)));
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
        clipped_text.push({ element: describeEl(el), side, pixels: Math.round(pixels * 10) / 10,
          at: cornerOf(el) });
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
      // Clipped inside the card with all of its own text left: decoration.
      if (!Object.keys(lost).length && !fieldText(el)) {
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
  settle();  // showing an element again starts its animations anew
  overflow.unshift(...documentOverflow);

  // Screen rectangles of a turned label are only its bounding box.
  function isTurnedLabel(el) {
    if (isTurned(el)) return true;
    const ctm = el.namespaceURI === SVG_NS && el.getScreenCTM && el.getScreenCTM();
    return Boolean(ctm) &&
      (Math.abs(ctm.b) > 1e-4 || Math.abs(ctm.c) > 1e-4 || ctm.a < 0 || ctm.d < 0);
  }

  // A floated, positioned or sideways shifted box inside a label has lines of its own.
  function flowRoot(node, label) {
    for (let p = node; p && p !== label; p = p.parentElement) {
      const cs = window.getComputedStyle(p);
      if (cs.position === "absolute" || cs.position === "fixed" || cs.cssFloat !== "none") return p;
      if (cs.position === "relative" && parseFloat(cs.left)) return p;
    }
    return label;
  }

  // A canvas element that is never attached: unlike an OffscreenCanvas it sees the card's fonts.
  const fontMetrics =
    document.createElementNS("http://www.w3.org/1999/xhtml", "canvas").getContext("2d");

  function measure(cs, text) {
    fontMetrics.font = `${cs.fontStyle} ${cs.fontWeight} 100px ${cs.fontFamily}`;
    fontMetrics.fontKerning = "normal";
    return fontMetrics.measureText(text);
  }

  function transformed(cs, text) {
    if (cs.textTransform === "uppercase") return text.toUpperCase();
    if (cs.textTransform === "lowercase") return text.toLowerCase();
    if (cs.textTransform !== "capitalize") return text;
    return text.replace(/\p{L}/u, (first) => first.toUpperCase());
  }

  // Where the ink of `text` lies when its font box is `r`; null if that cannot be told.
  function ink(cs, text, r) {
    const m = measure(cs, transformed(cs, text));
    const cell = m.fontBoundingBoxAscent + m.fontBoundingBoxDescent;
    if (!(cell > 0 && m.actualBoundingBoxAscent + m.actualBoundingBoxDescent > 0)) return null;
    const em = (r.height * 100) / cell, k = em / 100;
    const base = r.bottom - m.fontBoundingBoxDescent * k;
    return {
      em, base,
      left: r.left - m.actualBoundingBoxLeft * k, right: r.left + m.actualBoundingBoxRight * k,
      top: base - m.actualBoundingBoxAscent * k, bottom: base + m.actualBoundingBoxDescent * k,
    };
  }

  // How far the last letter of a word leans over its end, in em, like an italic f.
  function overhang(cs, text) {
    const m = measure(cs, [...transformed(cs, text)].pop());
    return Math.max(0, m.actualBoundingBoxRight - m.width) / 100;
  }

  const corners = (b) => [[b.left, b.top], [b.right, b.top], [b.right, b.bottom], [b.left, b.bottom]]
    .map(([x, y]) => [b.c * x - b.s * y, b.s * x + b.c * y]);

  // A box lies along its baseline: (c, s) is that direction and the sides are measured in it.
  // `turn` takes the rectangle from where it lies untransformed to where it is drawn.
  function makeBox(turn, r, base, em) {
    const b = { c: 1, s: 0, left: r.left, right: r.right, top: r.top, bottom: r.bottom, base, em };
    if (turn) {
      const length = Math.hypot(turn.a, turn.b) || 1;
      b.c = turn.a / length;
      b.s = turn.b / length;
      const own = (x, y) => {
        const [X, Y] = mapPoint(turn, x, y);
        return [b.c * X + b.s * Y, b.c * Y - b.s * X];
      };
      const points = [own(r.left, r.top), own(r.right, r.top), own(r.right, r.bottom), own(r.left, r.bottom)];
      const xs = points.map((p) => p[0]), ys = points.map((p) => p[1]);
      if (base !== null) b.base = own(r.left, base)[1];
      Object.assign(b, { left: Math.min(...xs), right: Math.max(...xs),
        top: Math.min(...ys), bottom: Math.max(...ys) });
      b.em = em * Math.sqrt(Math.abs(turn.a * turn.d - turn.b * turn.c));
    }
    const xs = corners(b).map((p) => p[0]), ys = corners(b).map((p) => p[1]);
    return Object.assign(b, { x0: Math.min(...xs), x1: Math.max(...xs),
      y0: Math.min(...ys), y1: Math.max(...ys) });
  }

  // How the text of a turned element is turned. A probe inside it shows its screen matrix
  // with and without the transforms.
  function turnOf(node) {
    if (!isTurnedLabel(node)) return null;
    let probe = isSvgText(node) ? node.closest("text") : null;
    const added = !probe;
    if (added) {
      probe = document.createElementNS(SVG_NS, "svg");
      probe.setAttribute("style", "position:absolute;width:0;height:0");
      node.append(probe);
    }
    const drawn = probe.getScreenCTM();
    const local = inLocalFrame(node, () => probe.getScreenCTM());
    if (added) probe.remove();
    return drawn && local ? drawn.multiply(local.inverse()) : null;
  }

  const pixel = document.createElementNS("http://www.w3.org/1999/xhtml", "canvas")
    .getContext("2d", { willReadFrequently: true });
  const colours = new Map();
  // Any CSS colour as red, green, blue and alpha, each from 0 to 1.
  function rgba(colour) {
    if (!colours.has(colour)) {
      pixel.clearRect(0, 0, 1, 1);
      pixel.fillStyle = colour;
      pixel.fillRect(0, 0, 1, 1);
      colours.set(colour, [...pixel.getImageData(0, 0, 1, 1).data].map((value) => value / 255));
    }
    return colours.get(colour);
  }
  const alphaOf = (colour) => rgba(colour)[3];

  function opacityOf(el) {
    let opacity = 1;
    for (let p = el; p; p = p.parentElement) opacity *= parseFloat(window.getComputedStyle(p).opacity);
    return opacity;
  }

  function paintAlpha(paint, own) {
    if (paint === "none") return 0;
    return (paint.startsWith("url") ? 1 : alphaOf(paint)) * parseFloat(own || "1");
  }

  // How much of a text or line shows is its opacity times how far its colour is from the
  // colour below it: the largest step in red, green or blue. About a fifth or less is faint, so
  // that the pale greys of common palettes are (#cbd5e1 on white is 0.204).
  const FAINT = 0.21;
  const step = (a, b) => Math.max(...[0, 1, 2].map((i) => Math.abs(a[i] - b[i])));
  // `others` are the colours that can be there; a colour that cannot be told counts as far off.
  const apart = (colour, others) =>
    colour && others ? Math.max(...others.map((other) => step(colour, other))) : 1;
  const over = (below, [r, g, b, alpha]) => [r, g, b].map((v, i) => below[i] + (v - below[i]) * alpha);

  const bare = (cs) => cs.backgroundImage === "none" && alphaOf(cs.backgroundColor) === 0;
  // The page itself takes the background of <html> or, without one, that of <body>.
  const pageSource = document.body && bare(rootStyle) ? document.body : docEl;
  const PICTURES = new Set(["img", "video", "canvas", "iframe", "frame", "object", "embed"]);
  const NOTHING = { alpha: 0, layers: [] };
  const UNKNOWN = { alpha: 0, layers: null };

  // The box of a ::before or ::after cannot be looked at, but it may be the background.
  const hasPaintedPseudo = (el) => ["::before", "::after"].some((which) => {
    const cs = window.getComputedStyle(el, which);
    return cs.content !== "none" && cs.content !== "normal" && !bare(cs);
  });

  // The background of a box: the alpha it surely has everywhere, and its layers from the top,
  // each with the colours it can have at a point. Without layers, that cannot be told.
  function boxPaint(el) {
    const cs = window.getComputedStyle(el);
    if (/text/.test(cs.backgroundClip)) return NOTHING;
    const setting = (name, i) => cs[name].split(", ")[i % cs[name].split(", ").length];
    let through = 1 - alphaOf(cs.backgroundColor);
    let known = !PICTURES.has(el.localName) && !hasPaintedPseudo(el);
    const layers = [];
    const images = cs.backgroundImage.match(/[\w-]+\((?:[^()]|\((?:[^()]|\([^()]*\))*\))*\)|none/g);
    (images || []).forEach((image, i) => {
      if (image === "none") return;
      const found = /gradient\(/.test(image) &&
        image.match(/\b(?:rgba?|hsla?|hwb|lab|lch|oklab|oklch|color)\([^()]*\)|transparent/g);
      if (!found) {
        known = false;
        return;
      }
      const stops = found.map(rgba);
      // Only a gradient that fills the box can be counted on.
      const fills = /^auto( auto)?$/.test(setting("backgroundSize", i)) &&
        setting("backgroundPosition", i) === "0% 0%" && setting("backgroundRepeat", i) === "repeat";
      if (fills) through *= 1 - Math.min(...stops.map((stop) => stop[3]));
      layers.push(fills ? stops : [...stops, [0, 0, 0, 0]]);
    });
    layers.push([rgba(cs.backgroundColor)]);
    return { alpha: 1 - through, layers: known ? layers : null };
  }

  const page = boxPaint(pageSource);
  // Below its background a page is white, or dark if the card asks for a dark scheme.
  const scheme = document.querySelector('meta[name="color-scheme" i]')?.content;
  const canvas = /dark/i.test(`${rootStyle.colorScheme} ${scheme}`) ? null : [1, 1, 1];

  // The fill or stroke of an SVG shape, in the same form.
  function shapePaint(value, opacity) {
    if (value === "none") return NOTHING;
    const faded = ([r, g, b, a], own) => [r, g, b, a * parseFloat(own) * parseFloat(opacity)];
    const gradient = value.match(/^url\("?#([^")]+)"?\)/);
    const stops = !value.startsWith("url") ? [faded(rgba(value), 1)]
      : [...((gradient && document.getElementById(gradient[1])?.querySelectorAll("stop")) || [])]
        .map((stop) => window.getComputedStyle(stop))
        .map((stop) => faded(rgba(stop.stopColor), stop.stopOpacity));
    if (!stops.length) return UNKNOWN;
    return { alpha: Math.min(...stops.map((stop) => stop[3])), layers: [stops] };
  }

  const paints = new Map();
  function paintsOf(el) {
    if (paints.has(el)) return paints.get(el);
    let found = {};
    if (el === pageSource) {
      found.box = hasPaintedPseudo(el) ? UNKNOWN : NOTHING;
    } else if (el.namespaceURI !== SVG_NS || el.parentNode.namespaceURI !== SVG_NS) {
      found.box = boxPaint(el);
    } else if (el instanceof SVGGeometryElement) {
      const cs = window.getComputedStyle(el);
      found = { fill: shapePaint(cs.fill, cs.fillOpacity), stroke: shapePaint(cs.stroke, cs.strokeOpacity),
        width: 2 * strokeHalfWidth(el, el.getScreenCTM()) };
    } else {
      found.box = ["image", "use"].includes(el.localName) ? UNKNOWN : NOTHING;
    }
    paints.set(el, found);
    return found;
  }

  // What an element that was hit at a point paints there. For text of this height, lines and
  // thin bars are left out: they cross the text and are not its background.
  function paintAt(el, x, y, height = 0) {
    const { box, fill, stroke, width } = paintsOf(el);
    if (box && !box.layers) return box;
    const b = height && el.getBoundingClientRect();
    const thin = height && Math.min(b.width, b.height) <= 0.25 * height;
    if (box) return thin ? NOTHING : box;
    const point = new DOMPoint(x, y).matrixTransform(el.getScreenCTM().inverse());
    const there = [];
    if (stroke !== NOTHING && width > 0.25 * height && el.isPointInStroke(point)) there.push(stroke);
    if (fill !== NOTHING && !thin && el.isPointInFill(point)) there.push(fill);
    if (there.length < 2) return there[0] || NOTHING;
    return {
      alpha: 1 - (1 - stroke.alpha) * (1 - fill.alpha),
      layers: stroke.layers && fill.layers && [...stroke.layers, ...fill.layers],
    };
  }

  const blended = (cs) => cs.mixBlendMode !== "normal" || Boolean(cs.maskImage && cs.maskImage !== "none");

  // The opacity of an element beside a line or text. A group that holds both fades them alike,
  // so only what lies below it counts. Blending or a mask makes it uncertain: then none is sure.
  function fade(el, other) {
    let alpha = 1;
    for (let p = el; p && !p.contains(other); p = p.parentElement) {
      const cs = window.getComputedStyle(p);
      if (blended(cs)) return 0;
      alpha *= parseFloat(cs.opacity);
    }
    return alpha;
  }

  // Whether an element may show in other colours than its style says.
  function recoloured(el, other = null) {
    for (let p = el; p && !(other && p.contains(other)); p = p.parentElement) {
      const cs = window.getComputedStyle(p);
      const filter = cs.filter.replace(/\b(blur|drop-shadow|opacity)\((?:[^()]|\([^()]*\))*\)/g, "").trim();
      if (blended(cs) || !["", "none"].includes(filter)) return true;
    }
    return false;
  }

  // Set when not one text of the card would show: then something unknown paints its background.
  let misread = false;

  // The colours that can lie below `other` where these elements were hit; null if unknown.
  function groundOf(below, other, x, y, height = 0) {
    if (misread) return null;
    const layers = [];
    let open = true;
    for (const el of below) {
      const { alpha, layers: own } = paintAt(el, x, y, height);
      if (own && !own.length) continue;
      if (!own || recoloured(el, other)) return null;
      const shown = fade(el, other);
      layers.push(...own.map((stops) => stops.map(([r, g, b, a]) => [r, g, b, a * shown])));
      if (alpha * shown > 0.99) {
        open = false;
        break;
      }
    }
    if (open && (!page.layers || (!canvas && page.alpha < 0.99))) return null;
    let grounds = [canvas || [1, 1, 1]];
    for (const stops of [...layers, ...(open ? page.layers : [])].reverse()) {
      grounds = grounds.flatMap((ground) => stops.map((stop) => over(ground, stop)));
      if (grounds.length > 200) return null;
    }
    return grounds;
  }

  // What paints a text, its fill and its outline: the alpha of each, and its colour, or null
  // where that cannot be told.
  const inks = new Map();
  function inksOf(el) {
    if (inks.has(el)) return inks.get(el);
    const cs = window.getComputedStyle(el);
    const svg = el.namespaceURI === SVG_NS;
    const parts = svg
      ? [[cs.fill, cs.fillOpacity, "1"], [cs.stroke, cs.strokeOpacity, cs.strokeWidth]]
      : [[cs.webkitTextFillColor, "1", "1"], [cs.webkitTextStrokeColor, "1", cs.webkitTextStrokeWidth]];
    let clipped = false;
    for (let p = el; p && !svg; p = p.parentElement) {
      clipped = clipped || /text/.test(window.getComputedStyle(p).backgroundClip);
    }
    const unknown = recoloured(el);
    const found = clipped ? [{ alpha: 1, colour: null }] : parts
      .filter(([paint, , width]) => paint !== "none" && parseFloat(width) > 0)
      .map(([paint, opacity]) => ({ alpha: paintAlpha(paint, opacity),
        colour: unknown || paint.startsWith("url") ? null : rgba(paint) }))
      .filter(({ alpha }) => alpha > 0);
    inks.set(el, found);
    return found;
  }

  // How opaque text is painted, how much of it shows on these colours, and how far a colour is
  // from its letters.
  const textStrength = (el) => opacityOf(el) * Math.max(0, ...inksOf(el).map((ink) => ink.alpha));
  const textShows = (el, grounds) => opacityOf(el) *
    Math.max(0, ...inksOf(el).map(({ alpha, colour }) => alpha * apart(colour, grounds)));
  const fromLetters = (el, colour) =>
    Math.max(0, ...inksOf(el).map((ink) => apart(colour, ink.colour && [ink.colour])));

  // Whether letters stand out in brightness from each of these colours.
  const brightness = ([r, g, b]) => 0.299 * r + 0.587 * g + 0.114 * b;
  const standsOut = (el, grounds) => !grounds || inksOf(el).some(({ colour }) => !colour ||
    grounds.every((ground) => Math.abs(brightness(colour) - brightness(ground)) > 0.24));

  // Faint text is decoration. It is looked at along its letters, and from the top of a capital to
  // the baseline, because a shape or a line may lie below only a part of it.
  const SPOTS = [0.5, 0.18, 0.78].flatMap((v) => [0.2, 0.5, 0.8].map((u) => [u, v]));
  function isFaint(node, rects) {
    if (textStrength(node) <= FAINT) return true;
    let found = false;
    for (const r of [rects[0], rects[rects.length - 1]]) {
      const height = Math.min(r.width, r.height);
      for (const [u, v] of SPOTS) {
        const x = r.left + u * (r.right - r.left), y = r.top + v * (r.bottom - r.top);
        const stack = document.elementsFromPoint(x, y);
        const place = stack.indexOf(node);
        if (place < 0) continue;
        if (textShows(node, groundOf(stack.slice(place), node, x, y, height)) > FAINT) return false;
        found = true;
      }
    }
    return found;
  }

  const marked = (el) => Boolean(el.closest("[data-qa-decoration]"));

  // The words of a label as boxes around their ink. With `own`, spans that are labels are left
  // out. Vertical and curved text, and what has no ink to measure, keeps its font box.
  function wordsOf(label, own) {
    const words = [];
    for (const node of [label, ...label.querySelectorAll("*")]) {
      if (own && node.closest(SVG_LABELS) !== label) continue;
      if (!isRendered(node) || marked(node)) continue;
      const drawn = textRects(node);
      if (!drawn.length) continue;
      const faint = isFaint(node, drawn);
      const turn = turnOf(node);
      const rects = turn ? inLocalFrame(node, () => textRects(node)) : drawn;
      const cs = window.getComputedStyle(node);
      const level = !/^(vertical|sideways)/.test(cs.writingMode) && !node.closest("textPath");
      const group = flowRoot(node, label);
      for (const r of rects) {
        const i = level ? ink(cs, r.word, r) : null;
        const cell = makeBox(turn, r, null, parseFloat(cs.fontSize));
        // As wide as its advance, so that no letter lies outside its word. The measured text can
        // be much wider: letter spacing narrows it, and half of a broken word is only a part.
        const word = i
          ? makeBox(turn, { left: Math.min(r.left, i.left), right: r.right + overhang(cs, r.word) * i.em,
            top: i.top, bottom: i.bottom }, i.base, i.em)
          : cell;
        words.push(Object.assign(word, { node, cs, turn, group, rect: r, level, faint,
          from: cell.left, to: cell.right, text: transformed(cs, r.word) }));
      }
    }
    return words;
  }

  const segmenter = new Intl.Segmenter();
  // Letters that join or stack have no ink of their own; their word stands for them.
  const JOINED = /[\u0590-\u08ff\u0900-\u109f\ufb1d-\ufefc]/;

  function lettersOf(word) {
    if (!word.level || word.base === null || JOINED.test(word.text)) return [word];
    if (word.letters) return word.letters;
    const read = () => {
      const letters = [];
      const { word: text, text: node, at: start } = word.rect;
      const range = document.createRange();
      for (const { segment, index } of segmenter.segment(text)) {
        range.setStart(node, start + index);
        range.setEnd(node, start + index + segment.length);
        const r = range.getBoundingClientRect();
        const i = r.height > 0 ? ink(word.cs, segment, r) : null;
        if (i) letters.push(makeBox(word.turn, i, i.base, i.em));
      }
      return letters;
    };
    const letters = word.turn ? inLocalFrame(word.node, read) : read();
    word.letters = letters.length ? letters : [word];
    return word.letters;
  }

  // How far two boxes reach into each other, in the direction where that is least.
  function depth(p, q) {
    const a = corners(p), b = corners(q);
    let least = Infinity;
    for (const { c, s } of p.c === q.c && p.s === q.s ? [p] : [p, q]) {
      for (const [x, y] of [[c, s], [-s, c]]) {
        const u = a.map(([X, Y]) => X * x + Y * y), v = b.map(([X, Y]) => X * x + Y * y);
        least = Math.min(least,
          Math.min(Math.max(...u), Math.max(...v)) - Math.max(Math.min(...u), Math.min(...v)));
      }
    }
    return least;
  }

  // The size of the overlap when ink of a letter reaches more than `allowed` into another, and a
  // point in it.
  function collision(p, q, allowed) {
    if (depth(p, q) <= allowed) return null;
    for (const a of lettersOf(p)) {
      for (const b of lettersOf(q)) {
        if (depth(a, b) <= allowed) continue;
        return { size: [Math.min(p.x1, q.x1) - Math.max(p.x0, q.x0), Math.min(p.y1, q.y1) - Math.max(p.y0, q.y0)],
          point: [(Math.max(a.x0, b.x0) + Math.min(a.x1, b.x1)) / 2,
            (Math.max(a.y0, b.y0) + Math.min(a.y1, b.y1)) / 2] };
      }
    }
    return null;
  }

  // How many screen pixels the font and the letter spacing pull the right word into the left.
  function pull(p, q) {
    const [left, right] = p.left <= q.left ? [p, q] : [q, p];
    const size = parseFloat(left.cs.fontSize);
    const tightened = Math.max(0, -(parseFloat(left.cs.letterSpacing) || 0)) / size || 0;
    let kern = 0;
    if (left.cs.fontKerning !== "none") {
      const last = [...left.text].pop(), first = [...right.text][0];
      const advance = (text) => measure(left.cs, text).width;
      kern = Math.max(0, advance(last) + advance(first) - advance(last + first)) / 100;
    }
    return (kern + tightened) * left.em;
  }

  // Elements without pointer events cannot be found at a point, so they get them for now.
  const untouchable = [...document.querySelectorAll("*")]
    .filter((el) => el.style && window.getComputedStyle(el).pointerEvents === "none")
    .map((el) => [el, el.getAttribute("style")]);
  // Through the attribute: a style set as a property can leave an empty attribute behind.
  for (const [el, style] of untouchable) {
    el.setAttribute("style", `${style || ""};pointer-events:auto !important`);
  }

  const labelNodes = [];
  for (const el of document.querySelectorAll(
    "[data-qa-label], h1, h2, h3, h4, h5, h6, svg text, svg tspan, svg textPath")) {
    if (!isRendered(el) || marked(el)) continue;
    const explicit = el.hasAttribute("data-qa-label");
    const svgText = isSvgText(el);
    const root = svgText ? el.closest("text") : null;
    const words = wordsOf(el, svgText && !explicit);
    const own = new Set(root ? words.filter((w) => w.node.closest(SVG_LABELS) === el) : []);
    // The whole box too where the author asks for it, or where there is no text to measure.
    let box = null;
    if (explicit || (!svgText && !el.textContent.trim())) {
      const turn = turnOf(el);
      const r = turn ? inLocalFrame(el, () => el.getBoundingClientRect()) : el.getBoundingClientRect();
      if (r.width > 0 && r.height > 0) {
        box = makeBox(turn, r, null, parseFloat(window.getComputedStyle(el).fontSize));
      }
    }
    // An SVG label without text of its own is not a label; its spans are.
    if (!words.length && !box) continue;
    labelNodes.push({ el, desc: describeEl(el), words, own, root, box });
  }
  const texts = labelNodes.flatMap((label) => label.words);
  misread = texts.length > 0 && texts.every((word) => word.faint);
  if (misread) for (const word of texts) word.faint = textStrength(word.node) <= FAINT;

  const sameAngle = (p, q) => Math.abs(p.c - q.c) < 0.02 && Math.abs(p.s - q.s) < 0.02;
  const sameLine = (p, q) => p.base !== null && q.base !== null && sameAngle(p, q) &&
    Math.abs(p.base - q.base) <= 0.3 * Math.min(p.em, q.em);

  // Words set one after the other meet by kerning, by letter spacing, and where a letter leans
  // over, like an italic f before a bracket. That is how the font is made.
  const setInTurn = (p, q) => sameAngle(p, q) &&
    Math.min(p.to, q.to) - Math.max(p.from, q.from) <=
      Math.max(1, 0.06 * Math.min(p.em, q.em)) + pull(p, q);

  // How deep two words may reach into each other; null if they are not to be compared.
  function allowedDepth(a, b) {
    const p = a.word, q = b.word;
    const em = Math.min(p.em, q.em);
    if (p.faint && q.faint || (p.faint || q.faint) && !(p.text && q.text)) return null;
    // The same text twice on nearly one spot is a halo or a shadow.
    if (p.text && p.text === q.text && p.base !== null && q.base !== null && sameAngle(p, q) &&
      Math.abs(p.left - q.left) <= 0.15 * em && Math.abs(p.base - q.base) <= 0.15 * em) return null;
    const ink = Math.max(1, 0.06 * em);
    if (a.label === b.label) {
      if (p.base === null || q.base === null || setInTurn(p, q)) return null;
      return Math.max(1, 0.12 * em);
    }
    const { el, root } = a.label;
    if (root && root === b.label.root) {
      // Spans of one <text> are kerned and set tight on purpose.
      if (!a.own || !b.own || setInTurn(p, q)) return null;
      return sameLine(p, q) ? ink + pull(p, q) : ink;
    }
    if (el.contains(b.label.el) || b.label.el.contains(el)) return null;
    // Font boxes of adjacent SVG text lines touch by a pixel or two.
    if (!p.text || !q.text) return isSvgText(el) && isSvgText(b.label.el) ? 2 : 0.5;
    return ink;
  }

  // Faint text behind other text is decoration. In front of it, it cuts through the letters.
  function cuts(pale, strong, [x, y]) {
    const stack = document.elementsFromPoint(x, y);
    const place = stack.indexOf(pale.node);
    return place >= 0 && place < stack.indexOf(strong.node) && opacityOf(pale.node) *
      Math.max(...inksOf(pale.node).map(({ alpha, colour }) => alpha * fromLetters(strong.node, colour))) > FAINT;
  }

  const entries = labelNodes.flatMap((label, index) =>
    [...label.words, ...(label.box ? [label.box] : [])].map(
      (word) => ({ word, label, index, own: label.own.has(word) })));
  entries.sort((a, b) => a.word.y0 - b.word.y0);
  const worst = new Map();
  for (let i = 0; i < entries.length; i++) {
    for (let j = i + 1; j < entries.length && entries[j].word.y0 < entries[i].word.y1; j++) {
      if (entries[j].word.x0 >= entries[i].word.x1 || entries[j].word.x1 <= entries[i].word.x0) continue;
      const pair = [entries[i], entries[j]];
      const [a, b] = entries[i].index <= entries[j].index ? pair : pair.reverse();
      const allowed = allowedDepth(a, b);
      const hit = allowed === null ? null : collision(a.word, b.word, allowed);
      if (!hit || (a.word.faint && !cuts(a.word, b.word, hit.point)) ||
        (b.word.faint && !cuts(b.word, a.word, hit.point))) continue;
      const { size } = hit;
      const key = a.index * labelNodes.length + b.index;
      const found = worst.get(key);
      if (!found || size[0] * size[1] > found.size[0] * found.size[1]) worst.set(key, { a, b, size });
    }
  }
  const round = (value) => Math.round(value * 100) / 100;
  const label_overlaps = [...worst.keys()].sort((x, y) => x - y).map((key) => {
    const { a, b, size } = worst.get(key);
    return {
      a: a.label.desc, a_at: at(a.word.x0, a.word.y0),
      b: b.label.desc, b_at: at(b.word.x0, b.word.y0),
      overlap: { width: round(size[0]), height: round(size[1]) },
    };
  });

  // A filled rect this much longer than thick is drawn as a line.
  function barOf(el, ctm) {
    const cs = window.getComputedStyle(el);
    const strength = paintAlpha(cs.fill, cs.fillOpacity) * opacityOf(el);
    const [x, y, w, h] = ["x", "y", "width", "height"].map((name) => el[name].baseVal.value);
    const [a, b, c, d] = [[x, y], [x + w, y], [x + w, y + h], [x, y + h]].map((p) => mapPoint(ctm, ...p));
    const length = (p, q) => Math.hypot(q[0] - p[0], q[1] - p[1]);
    const wide = length(a, b), high = length(b, c);
    const thick = Math.min(wide, high);
    if (!(thick > 0 && Math.max(wide, high) >= 5 * thick)) return null;
    const middle = (p, q) => [(p[0] + q[0]) / 2, (p[1] + q[1]) / 2];
    const ends = wide > high ? [middle(a, d), middle(b, c)] : [middle(a, b), middle(d, c)];
    return { segments: [[...ends[0], ...ends[1]]], halfStroke: thick / 2, strength, bar: true,
      colour: cs.fill.startsWith("url") || recoloured(el) ? null : rgba(cs.fill) };
  }

  const strokeGeoms = [];
  const maskedLines = [];
  for (const el of document.querySelectorAll(
    "svg line, svg path, svg polyline, svg polygon, svg rect, svg circle, svg ellipse")) {
    if (!isRendered(el) || marked(el)) continue;
    const found = [];
    if (hasVisibleStroke(el)) {
      const cs = window.getComputedStyle(el);
      const strength = paintAlpha(cs.stroke, cs.strokeOpacity) * opacityOf(el);
      found.push({ ...extractSegments(el), strength,
        colour: cs.stroke.startsWith("url") || recoloured(el) ? null : rgba(cs.stroke) });
    }
    const ctm = el.localName === "rect" && el.getScreenCTM();
    if (ctm) found.push(barOf(el, ctm));
    const drawn = found.filter((geom) => geom && geom.segments.length);
    if (!drawn.length) continue;
    let masked = false;
    for (let p = el; p; p = p.parentElement) masked = masked || hides(window.getComputedStyle(p));
    if (masked) maskedLines.push(el);
    for (const geom of drawn) {
      let [x0, y0, x1, y1] = [Infinity, Infinity, -Infinity, -Infinity];
      for (const [a, b, c, d] of geom.segments) {
        [x0, x1] = [Math.min(x0, a, c), Math.max(x1, a, c)];
        [y0, y1] = [Math.min(y0, b, d), Math.max(y1, b, d)];
      }
      strokeGeoms.push({ ...geom, el, masked, tag: el.localName, desc: describeEl(el),
        width: x1 - x0, height: y1 - y0 });
    }
  }

  // Whether a stroke holds a whole word, like a ribbon or a chart ring.
  function holds(geom, box) {
    const inverse = geom.el.getScreenCTM().inverse();
    const inset = 0.1 * box.em;
    return corners({ ...box, left: box.left + inset, right: box.right - inset,
      top: box.top + inset, bottom: box.bottom - inset })
      .every(([x, y]) => geom.el.isPointInStroke(new DOMPoint(x, y).matrixTransform(inverse)));
  }

  // A stroke under the text is wanted when the letters stand out from it, and it is an underline or
  // highlighter whose lower edge about reaches the baseline, or a broad one that is pale or a ribbon.
  function isMarker(geom, box, [x1, y1, x2, y2], lineY, level, shows, grounds) {
    if (box.node && !grounds.some((colours) => standsOut(box.node, colours))) return false;
    const thick = 2 * geom.halfStroke;
    const broad = thick >= 0.5 * box.em;
    // Brush strokes are often tilted, so a broad one is judged at the middle of the word.
    const part = Math.max(0, Math.min(1, ((box.left + box.right) / 2 - x1) / (x2 - x1 || 1)));
    const middle = broad ? y1 + (y2 - y1) * part : lineY;
    if (level && box.base !== null && box.base - middle <= (broad ? 0.8 : 0.6) * thick) return true;
    return broad && !geom.bar && (shows <= 0.5 || box.base === null || holds(geom, box));
  }

  // Where a line can be seen crossing a box, else null. The segment is given in the box's own
  // direction. Flow charts draw their connectors first and the boxes on top.
  function seenAt(label, geom, [x1, y1, x2, y2], box, bottom, level) {
    const within = (value, low, high) => Math.max(low + 0.5, Math.min(high - 0.5, value));
    const steps = Math.min(4000, Math.max(1, Math.ceil(Math.hypot(x2 - x1, y2 - y1) / 2)));
    for (let i = 0; i <= steps; i++) {
      const lineX = x1 + ((x2 - x1) * i) / steps;
      const lineY = y1 + ((y2 - y1) * i) / steps;
      // The point of the box nearest to this point of the line.
      const u = within(lineX, box.left, box.right), v = within(lineY, box.top, bottom);
      const distance = Math.hypot(u - lineX, v - lineY);
      if (distance > geom.halfStroke + 0.5) continue;
      const x = box.c * u - box.s * v, y = box.s * u + box.c * v;
      const stack = document.elementsFromPoint(x, y);
      const found = stack.indexOf(geom.el);
      // Nothing is painted beside the end of a line, in the gaps of a dashed one, or where an
      // <svg> or another element cuts it off.
      if (found < 0) continue;
      let alpha = geom.strength;
      for (const el of stack.slice(0, found)) {
        alpha *= 1 - paintAt(el, x, y).alpha * fade(el, geom.el);
      }
      if (alpha <= FAINT) continue;
      const text = stack.findIndex((el) => label.el.contains(el));
      const under = text >= 0 ? text < found
        : Boolean(geom.el.compareDocumentPosition(label.el) & Node.DOCUMENT_POSITION_FOLLOWING);
      const ground = groundOf(stack.slice(found + 1), geom.el, x, y);
      const shows = alpha * apart(geom.colour, ground);
      if (under) {
        if (shows <= FAINT) continue;
        // Where the colour below the line is unknown, the letters can be read on it, so it is
        // black or white, whichever suits them. Then the line lies on top of that.
        const grounds = (ground ? [ground] : [[[0, 0, 0]], [[1, 1, 1]]]).map((colours) => geom.colour &&
          colours.map((colour) => over(colour, [...geom.colour.slice(0, 3), alpha])));
        // A label without any text is its box; nothing can be a marker behind it.
        if (label.words.some((word) => !word.faint) &&
          isMarker(geom, box, [x1, y1, x2, y2], lineY, level, shows, grounds)) continue;
      } else {
        // Over the text, a line in the colour of the background cuts through the letters.
        const cut = box.node ? alpha * fromLetters(box.node, geom.colour) : 0;
        if (Math.max(shows, cut) <= FAINT) continue;
      }
      return [x, y];
    }
    return null;
  }

  // What a line can cross: the words, the space between two words of one line, and the box.
  function crossable(label) {
    const words = label.words.filter((word) => !word.faint).sort((a, b) => a.left - b.left);
    const gaps = [];
    const reached = [];
    for (const word of words) {
      const k = reached.findIndex((w) => w.group === word.group && sameLine(w, word));
      if (k < 0) {
        reached.push(word);
        continue;
      }
      const last = reached[k];
      const top = Math.max(last.top, word.top), bottom = Math.min(last.bottom, word.bottom);
      if (word.left > last.right && bottom > top) {
        const gap = { c: word.c, s: word.s, left: last.right, right: word.left, top, bottom,
          base: Math.min(last.base, word.base), em: Math.min(last.em, word.em) };
        const xs = corners(gap).map((p) => p[0]), ys = corners(gap).map((p) => p[1]);
        gaps.push(Object.assign(gap, { x0: Math.min(...xs), x1: Math.max(...xs),
          y0: Math.min(...ys), y1: Math.max(...ys) }));
      }
      if (word.right > last.right) reached[k] = word;
    }
    return [...words, ...gaps, ...(label.box ? [label.box] : [])];
  }

  function crossing(label, boxes, geom) {
    const pad = geom.halfStroke;
    for (const [x1, y1, x2, y2] of geom.segments) {
      const left = Math.min(x1, x2) - pad, right = Math.max(x1, x2) + pad;
      const top = Math.min(y1, y2) - pad, under = Math.max(y1, y2) + pad;
      for (const box of boxes) {
        if (right < box.x0 || left > box.x1 || under < box.y0 || top > box.y1) continue;
        if (geom.bar && !(2 * pad <= 0.25 * box.em)) continue;
        const own = (x, y) => [box.c * x + box.s * y, box.c * y - box.s * x];
        const segment = [...own(x1, y1), ...own(x2, y2)];
        // An underline is no crossing: a level line, or a wave, counts only above the baseline.
        const level = Math.abs(segment[3] - segment[1]) <= 0.18 * Math.abs(segment[2] - segment[0]) ||
          (!box.s && geom.height <= 0.3 * box.em && geom.width >= 4 * geom.height);
        const bottom = level && box.base !== null
          ? Math.min(box.bottom, box.base - 0.06 * box.em) : box.bottom;
        if (bottom <= box.top || !segmentIntersectsRect(...segment, { ...box, bottom }, pad)) continue;
        const point = seenAt(label, geom, segment, box, bottom, level);
        if (point) return { word: box, point };
      }
    }
    return null;
  }

  const line_label_collisions = [];
  for (const label of labelNodes) {
    const boxes = crossable(label);
    for (const geom of strokeGeoms) {
      if (geom.masked || geom.strength <= FAINT) continue;
      if (label.el.contains(geom.el) || geom.el.contains(label.el)) continue;
      const hit = crossing(label, boxes, geom);
      if (hit) {
        line_label_collisions.push({
          label: label.desc, label_at: at(hit.word.x0, hit.word.y0),
          line: geom.desc, line_at: at(...hit.point),
        });
      }
    }
  }

  for (const [el, style] of untouchable) {
    if (style === null) el.removeAttribute("style");
    else el.setAttribute("style", style);
  }

  const pillNodes = [];
  const seenPills = new Set();
  for (const el of document.querySelectorAll("[data-qa-pill]")) {
    if (seenPills.has(el) || !isRendered(el) || marked(el)) continue;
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
      const hit = geom.segments.find(([x1, y1, x2, y2]) =>
        segmentIntersectsRect(x1, y1, x2, y2, pill.rect, geom.halfStroke)
      );
      if (hit) {
        pill_polyline_overlaps.push({
          pill: pill.desc, pill_at: at(pill.rect.left, pill.rect.top),
          polyline: geom.desc, polyline_at: at(hit[0], hit[1]),
        });
      }
    }
  }

  // Text that is drawn but cannot be measured: named in a note.
  const REPLACED = new Set([
    "img", "input", "textarea", "select", "video", "audio", "iframe", "frame", "canvas",
    "object", "embed",
  ]);

  // The styles of the element's ::before and ::after that draw text.
  function generatedStyles(el) {
    if (el.namespaceURI === SVG_NS || REPLACED.has(el.localName)) return [];
    if (SKIP_TAGS.has(el.tagName.toUpperCase())) return [];
    for (let p = el; p; p = p.parentElement) {
      const cs = window.getComputedStyle(p);
      if (cs.display === "none" || parseFloat(cs.opacity) <= 0) return [];
    }
    return ["::before", "::after"].map((pseudo) => window.getComputedStyle(el, pseudo)).filter((cs) => {
      if (cs.display === "none" || cs.visibility !== "visible" || parseFloat(cs.opacity) <= 0) {
        return false;
      }
      // Only the quoted strings are text; image addresses and counter arguments are not.
      const content = cs.content.replace(
        /(?:url|counters?|[\w-]*gradient|image-set)\((?:"(?:[^"\\]|\\.)*"|[^")])*\)/g, "")
        .split(/"\s*\/\s*"/)[0] + '"';
      const text = (content.match(/"(?:[^"\\]|\\.)*"/g) || []).join("");
      return (text.match(/[\p{L}\p{N}]/gu) || []).length >= 2;
    });
  }

  function hides(cs) {
    const clips = cs.clip !== "auto" && (cs.position === "absolute" || cs.position === "fixed");
    return clips || cs.clipPath !== "none" || Boolean(cs.maskImage && cs.maskImage !== "none");
  }

  function maskedText(el) {
    const generated = generatedStyles(el);
    const own = isRendered(el) && Boolean(fieldText(el) || textRects(el).length);
    if (!own && !generated.length) return false;
    if (generated.some(hides)) return true;
    for (let p = el; p; p = p.parentElement) {
      if (hides(window.getComputedStyle(p))) return true;
    }
    return false;
  }

  const everything = [...document.querySelectorAll("*")];
  const unmeasured = {
    generated: everything.filter((el) => generatedStyles(el).length).slice(0, 3).map(describeEl),
    masked: everything.filter(maskedText).slice(0, 3).map(describeEl),
    masked_lines: maskedLines.slice(0, 3).map(describeEl),
    decoration: everything.filter((el) => el.hasAttribute("data-qa-decoration")).map(describeEl),
  };

  // Content nobody measured. Card scripts are off, so a closed shadow root can only be a
  // declared one; asking for an open root then throws. Where it does not throw, the new root
  // shows every child through a slot, so the card is drawn as before. Keep this last: it
  // changes the page, which is thrown away after the checks.
  const EMBEDDED = new Set(["iframe", "frame", "object", "embed", "canvas", "video"]);
  const SHADOW_HOSTS = new Set([
    "article", "aside", "blockquote", "body", "div", "footer", "h1", "h2", "h3", "h4", "h5",
    "h6", "header", "main", "nav", "p", "section", "span",
  ]);
  // Hyphenated names that are not custom elements and can never have a shadow root.
  const RESERVED_NAMES = new Set([
    "annotation-xml", "color-profile", "font-face", "font-face-src", "font-face-uri",
    "font-face-format", "font-face-name", "missing-glyph",
  ]);
  function hasClosedRoot(el) {
    const tag = el.localName;
    if (el.namespaceURI !== "http://www.w3.org/1999/xhtml") return false;
    const custom = /^[a-z][^A-Z]*-[^A-Z]*$/.test(tag) && !RESERVED_NAMES.has(tag);
    if (!SHADOW_HOSTS.has(tag) && !custom) return false;
    let root;
    try {
      root = el.attachShadow({ mode: "open", slotAssignment: "manual" });
    } catch (_err) {
      return true;
    }
    const slot = document.createElementNS("http://www.w3.org/1999/xhtml", "slot");
    root.append(slot);
    // By hand: a default slot would drop a child that has a slot attribute.
    slot.assign(...[...el.childNodes].filter(
      (node) => node.nodeType === Node.ELEMENT_NODE || node.nodeType === Node.TEXT_NODE));
    return false;
  }
  const unchecked_content = everything.filter(isRendered)
    .filter((el) => EMBEDDED.has(el.localName) || el.shadowRoot || hasClosedRoot(el))
    .map((el) => ({ element: describeEl(el) }));

  // What a <use> draws cannot be measured, so text there is unchecked. A target that is not
  // there, or in another file that was not drawn, is an icon missing on the card.
  function useProblem(use, nested, seen) {
    const href = use.href.baseVal;
    const [address, ...fragment] = href.split("#");
    const local = href && (!address ||
      new URL(address, document.baseURI).href === document.URL.split("#")[0]);
    if (!local) {
      const box = !nested && href ? use.getBBox() : null;
      return box && (box.width || box.height) ? null : "missing";
    }
    const id = fragment.join("#");
    let target = document.getElementById(id);
    if (!target) {
      try {
        target = document.getElementById(decodeURIComponent(id));
      } catch (_err) { /* not percent-encoded */ }
    }
    if (!target) return "missing";
    if (seen.has(target)) return null;
    seen.add(target);
    const inside = [target, ...target.querySelectorAll("*")];
    if (inside.some((n) => ["text", "foreignObject"].includes(n.localName) && n.textContent.trim())) {
      return "text";
    }
    const problems = inside.filter((n) => n.localName === "use").map((n) => useProblem(n, true, seen));
    return problems.find(Boolean) || null;
  }
  const missing_uses = [];
  for (const el of everything) {
    if (el.localName !== "use" || el.namespaceURI !== SVG_NS || !isRendered(el)) continue;
    const problem = useProblem(el, false, new Set());
    const element = `use href="${el.href.baseVal}"`;
    if (problem === "text") unchecked_content.push({ element: `${element} (draws text)` });
    if (problem === "missing") missing_uses.push({ element });
  }

  return {
    overflow,
    label_overlaps,
    line_label_collisions,
    pill_polyline_overlaps,
    clipped_text,
    unchecked_content,
    missing_uses,
    unmeasured,
  };
}
"""


# Images the browser cannot decode, and fonts it could not load. Kept apart from the layout
# checks above.
_ASSET_QA_JS = r"""
async () => {
  await document.fonts.ready;
  const images = [];
  for (const img of document.querySelectorAll("img")) {
    const src = img.getAttribute("src");
    if (src === null && !img.getAttribute("srcset") && !img.currentSrc) continue;
    try {
      await img.decode();
    } catch (_err) {
      images.push(img.currentSrc || (src ? img.src : ""));
    }
  }
  const fonts = [];
  for (const face of document.fonts) {
    if (face.status === "error") fonts.push(face.family);
  }
  // Embedded images make no request, and a browser draws a truncated one without an error.
  const embedded = new Set();
  const note = (value) => {
    for (const url of (value || "").match(/data:image\/[\w.+-]+;base64,[^"')]*/gi) || []) embedded.add(url);
  };
  for (const el of document.querySelectorAll("*")) {
    if (el.localName === "img") note(el.currentSrc);
    if (el.localName === "image" && el.href) note(el.href.baseVal);
    for (const pseudo of [null, "::before", "::after"]) {
      const style = getComputedStyle(el, pseudo);
      for (const value of [style.backgroundImage, style.maskImage, style.borderImageSource, style.content]) {
        note(value);
      }
    }
  }
  return { images, fonts, embedded: [...embedded] };
}
"""

# True when the browser accepts these bytes as a font.
_FONT_PROBE_JS = r"""
async (encoded) => {
  const bytes = Uint8Array.from(atob(encoded), (c) => c.charCodeAt(0));
  try {
    await new FontFace("visual-qa-probe", bytes.buffer).load();
    return true;
  } catch (_err) {
    return false;
  }
}
"""


def _png_chunks(data: bytes):
    """Yield (tag, payload, crc_ok) for each whole chunk of a PNG, up to IEND."""
    offset = len(_PNG_SIGNATURE)
    while offset + 12 <= len(data):
        (length,) = struct.unpack(">I", data[offset:offset + 4])
        end = offset + 12 + length
        if end > len(data):
            return
        tag = data[offset + 4:offset + 8]
        payload = data[offset + 8:end - 4]
        (crc,) = struct.unpack(">I", data[end - 4:end])
        yield tag, payload, zlib.crc32(tag + payload) == crc
        if tag == b"IEND":
            return
        offset = end


def _png_complete(data: bytes) -> bool:
    has_data = False
    for index, (tag, payload, crc_ok) in enumerate(_png_chunks(data)):
        if not crc_ok or (index == 0 and (tag != b"IHDR" or len(payload) != 13)):
            return False
        has_data = has_data or tag == b"IDAT"
        if tag == b"IEND":
            return has_data and not payload
    return False


def _jpeg_complete(data: bytes) -> bool:
    """True when an end-of-image marker follows a start of scan. Segments are skipped whole, so
    the end marker of an embedded thumbnail does not count."""
    offset, scanned = 2, False
    while True:
        offset = data.find(b"\xff", offset)
        if offset < 0 or offset + 1 >= len(data):
            return False
        marker = data[offset + 1]
        if marker == 0xFF:
            offset += 1
        elif marker == 0xD9:
            return scanned
        elif marker in (0x00, 0x01) or 0xD0 <= marker <= 0xD8:
            offset += 2
        else:
            if offset + 4 > len(data):
                return False
            (length,) = struct.unpack(">H", data[offset + 2:offset + 4])
            if length < 2:
                return False
            scanned = scanned or marker == 0xDA
            offset += 2 + length


def _sniff(data: bytes) -> str | None:
    """The raster format the first bytes announce, or None."""
    if data.startswith(_PNG_SIGNATURE):
        return "png"
    if data.startswith(b"\xff\xd8\xff"):
        return "jpeg"
    if data[:6] in (b"GIF87a", b"GIF89a"):
        return "gif"
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "webp"
    if data[4:8] == b"ftyp" and data[8:12] in _ISOBMFF_BRANDS:
        return "isobmff"
    if data[:2] == b"BM" and data[6:10] == b"\x00\x00\x00\x00":
        return "bmp"
    if data[:4] in (b"II*\x00", b"MM\x00*", b"II+\x00", b"MM\x00+"):
        return "tiff"
    if data[:4] == b"\x00\x00\x01\x00":
        return "ico"
    return None


def _image_complete(data: bytes, *, decode: bool = True) -> bool:
    """Whether the file holds the whole image. With Pillow (and `decode`), every frame is decoded.

    Without Pillow only PNG, JPEG and GIF can be checked, so no other type counts as complete.
    """
    kind = _sniff(data)
    if kind in _STRUCTURE_CHECKED and image_info(data) is None:
        return False
    if kind == "png" and not _png_complete(data):
        return False
    if kind == "jpeg" and not _jpeg_complete(data):
        return False
    if kind == "gif" and not data.rstrip(b"\x00").endswith(b";"):
        return False
    if not decode:
        return True
    if Image is None:
        return kind in _STRUCTURE_CHECKED  # anything else is unverified
    try:
        with Image.open(io.BytesIO(data)) as im:
            for frame in range(getattr(im, "n_frames", 1)):
                im.seek(frame)
                im.load()
    except Exception:  # including a type this Pillow cannot read: unverified is not complete
        return False
    return True


def _broken_image(path: Path, data: bytes) -> bool:
    """Whether a file a card loads is an image (by content or name) that is not usable."""
    suffix = path.name.lower()
    if suffix.endswith(".svg"):
        return _svg_root(data) is None
    if _sniff(data) is None:
        if not suffix.endswith(IMAGE_SUFFIXES):
            return False
        if suffix.endswith((".png", ".jpg", ".jpeg", ".gif", ".webp")):
            return True
    return not _image_complete(data)


def _write_atomic(target: Path, data: bytes) -> None:
    """Replace `target` in one step through a temporary file next to it.

    `release-package` recognises this name and removes what a killed run left in a package.
    """
    temporary = target.parent / f".howlwriter-{uuid.uuid4().hex}.tmp"
    try:
        target.parent.mkdir(parents=True, exist_ok=True)
        try:
            with open(temporary, "xb") as handle:
                handle.write(data)
            os.replace(temporary, target)
        finally:
            temporary.unlink(missing_ok=True)
    except OSError as error:
        raise ValueError(f"cannot write {target.name} ({type(error).__name__})") from None


def _save_png(image: Any, target: Path) -> None:
    """Write a PNG marked as made by this command, so a later run may replace it."""
    from PIL.PngImagePlugin import PngInfo

    marker = PngInfo()
    marker.add_text("Software", _SOFTWARE)
    buffer = io.BytesIO()
    image.save(buffer, format="PNG", optimize=True, pnginfo=marker)
    _write_atomic(target, buffer.getvalue())


def _written_by_us(path: Path) -> bool:
    """Whether an existing file is a report or PNG that this command wrote."""
    if path.is_symlink() or not path.is_file():
        return False
    try:
        data = path.read_bytes()
    except OSError:
        return False
    if data.startswith(_PNG_SIGNATURE):
        wanted = b"Software\x00" + _SOFTWARE.encode("ascii")
        return any(tag == b"tEXt" and payload == wanted for tag, payload, _crc in _png_chunks(data))
    try:
        report = json.loads(data.decode("utf-8"))
    except (ValueError, RecursionError):
        return False
    return isinstance(report, dict) and report.get("schema") == REPORT_SCHEMA


def _same_target(first: Path, second: Path) -> bool:
    if os.path.realpath(first) == os.path.realpath(second):
        return True
    try:
        return os.path.samefile(first, second)
    except OSError:
        return False


def _check_outputs(inputs: Sequence[Path], outputs: Sequence[Path]) -> None:
    """Raise ValueError if writing `outputs` could destroy anything. Writes nothing."""
    for index, output in enumerate(outputs):
        if any(_same_target(output, source) for source in inputs):
            raise ValueError(f"refusing to write {output}: it is one of the inputs")
        real = Path(os.path.realpath(output))
        for other in outputs[index + 1:]:
            other_real = Path(os.path.realpath(other))
            if _same_target(output, other) or real in other_real.parents or other_real in real.parents:
                raise ValueError(f"refusing to write {output}: it collides with another output, {other}")
        if os.path.lexists(output) and not _written_by_us(output):
            raise ValueError(f"refusing to overwrite {output}: visual-qa did not write it")
        parent = next((p for p in Path(os.path.abspath(output)).parents if os.path.lexists(p)), None)
        if parent is not None and not parent.is_dir():
            raise ValueError(f"refusing to write {output}: {parent} is not a directory")


def _preview_names(labels: Sequence[str]) -> list[str]:
    """One preview file name per label, never the same twice (ignoring letter case)."""
    used: set[str] = set()
    names: list[str] = []
    for label in labels:
        raw = label.encode("utf-8", "surrogateescape")
        if len(raw) > 200:
            label = f"{raw[:180].decode('utf-8', 'ignore')}-{hashlib.sha256(raw).hexdigest()[:8]}"
        name, number = f"{label}_mobile.png", 2
        while name.casefold() in used:
            name, number = f"{label}-{number}_mobile.png", number + 1
        used.add(name.casefold())
        names.append(name)
    return names


def _broken_data_image(url: str) -> bool:
    """Whether a base64 ``data:image/`` URL holds an image that is not usable."""
    header, _comma, encoded = url.partition(",")
    encoded = "".join(unquote(encoded).split())
    try:
        data = base64.b64decode(encoded + "=" * (-len(encoded) % 4), validate=True)
    except ValueError:
        return True
    if "svg" in header.lower():
        return _svg_root(data) is None
    return not data or not _image_complete(data)


def _svg_root(data: bytes) -> ElementTree.Element | None:
    """The root element of a file that browsers draw as SVG, else None.

    Without well-formed XML and the SVG namespace they show an error page or the source text,
    and no layout check objects to either.
    """
    try:
        root = ElementTree.fromstring(data)
    except (ElementTree.ParseError, LookupError, ValueError):
        return None
    return root if root.tag == "{http://www.w3.org/2000/svg}svg" else None


def _svg_canvas(root: ElementTree.Element) -> tuple[float, float] | None:
    """The size in pixels of an SVG whose root has absolute width and height, else None."""
    sides: list[float] = []
    for name in ("width", "height"):
        match = _SVG_LENGTH_RE.fullmatch(root.get(name, ""))
        if match is None:
            return None
        sides.append(float(match.group(1)) * _SVG_UNITS[(match.group(2) or "").lower()])
    return (sides[0], sides[1]) if min(sides) > 0 else None


class _ViewportMeta(HTMLParser):
    """The content of the last viewport meta tag; comments and scripts are not tags."""

    content = ""

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        values = dict(attrs)
        if tag == "meta" and (values.get("name") or "").lower() == "viewport":
            self.content = values.get("content") or ""


def _stated_size(data: bytes) -> tuple[int, int] | None:
    """The size an HTML card states as plain numbers in its viewport meta tag, else None."""
    meta = _ViewportMeta()
    meta.feed(data.decode("utf-8", "replace"))
    pairs = dict(re.findall(r"([\w-]+)\s*=\s*([^\s,;]+)", meta.content.lower()))
    sides = [pairs.get("width", ""), pairs.get("height", "")]
    if not all(re.fullmatch(r"[0-9]{3,4}", side) and 200 <= int(side) <= 4000 for side in sides):
        return None
    return int(sides[0]), int(sides[1])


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
        "unchecked_content": [],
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


def _asset_path(url: str) -> Path | None:
    """The resolved file behind a ``file:`` URL, or None for anything else."""
    parts = urlsplit(url)
    if parts.scheme != "file":
        return None
    try:
        return Path(unquote(parts.path)).resolve()
    except (OSError, RuntimeError, ValueError):
        return None


def _asset_name(target: Path, root: Path) -> str:
    return target.relative_to(root).as_posix() if root in target.parents else target.name


def _is_regular_file(path: Path) -> bool:
    try:
        return stat.S_ISREG(os.stat(path).st_mode)
    except (OSError, ValueError):
        return False


def _check_assets(page: Any, card: Path, root: Path, fonts: set[Path], refused_font: bool) -> list[str]:
    """Problems with images and fonts that only the browser can see, after the page loaded."""
    problems: list[str] = []
    for frame in getattr(page, "frames", None) or [page]:
        found = frame.evaluate(_ASSET_QA_JS)
        for url in found.get("images", []):
            if not url:
                problems.append("broken_asset: empty src")
            elif url.startswith("data:"):
                problems.append("broken_asset: data: URL")
            elif _asset_problem(url, card, root) is None:
                target = _asset_path(url)
                if target is None:
                    problems.append(f"broken_asset: {_file_name(url)}")
                elif _is_regular_file(target):  # a missing file is already reported
                    problems.append(f"broken_asset: {_asset_name(target, root)}")
        if any(_broken_data_image(url) for url in found.get("embedded", [])):
            problems.append("broken_asset: data: URL")
        families = found.get("fonts", [])
        if not families:
            continue
        damaged = []
        for path in sorted(fonts):
            try:
                encoded = base64.b64encode(path.read_bytes()).decode("ascii")
            except OSError:
                encoded = ""
            if not frame.evaluate(_FONT_PROBE_JS, encoded):
                damaged.append(f"broken_asset: {_asset_name(path, root)}")
        # A face without a damaged file of its own (a data: URL, say) is named by family.
        if not damaged and not refused_font:
            damaged = [f"broken_asset: font {family}" for family in families]
        problems += damaged
    return problems


def _is_one_flat_colour(page: Any, blank: Any) -> bool:
    """Whether the card looks like a page that only has the colour of its top left corner."""
    corner = page.screenshot(animations="disabled", clip={"x": 0, "y": 0, "width": 1, "height": 1})
    row = zlib.decompress(b"".join(data for tag, data, _ in _png_chunks(corner) if tag == b"IDAT"))
    colour = "rgb({}, {}, {})".format(*row[1:4])  # after the row's filter byte
    blank.evaluate("(colour) => { document.documentElement.style.background = colour; }", colour)
    return page.screenshot(animations="disabled") == blank.screenshot()


def _inspect_card(
    browser: Any,
    card: Path,
    root: Path,
    size: tuple[int, int],
    blocked: list[str],
    requested: set[Path],
) -> tuple[dict[str, Any], bool]:
    """Load one card in a fresh context; return (checks, has_script).

    Refusals go to `blocked`, and every local file the card asks for to `requested`.
    """
    width, height = size

    fonts: set[Path] = set()
    refused_font = False

    def _note(problem: str) -> None:
        if problem not in blocked:
            blocked.append(problem)

    def _guard(route: Any) -> None:
        nonlocal refused_font
        url = route.request.url
        asked = _asset_path(url)
        if asked is not None:
            requested.add(asked)
        is_font = getattr(route.request, "resource_type", "") == "font"
        problem = _asset_problem(url, card, root)
        target = _asset_path(url) if problem is None else None
        if target is not None and not _is_regular_file(target):
            problem = f"missing_asset: {_asset_name(target, root)}"
        if problem is not None:
            refused_font = refused_font or is_font
            _note(problem)
            route.abort()
            return
        if target is not None:
            if is_font:
                fonts.add(target)
            try:
                broken = _broken_image(target, target.read_bytes())
            except OSError:
                broken = True
            if broken:
                _note(f"broken_asset: {_asset_name(target, root)}")
        route.continue_()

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
        # First, so that fonts have finished loading before the layout is measured.
        for problem in _check_assets(page, card, root, fonts, refused_font):
            _note(problem)
        checks = page.evaluate(_DOM_QA_JS, {"width": width, "height": height, "tolerance": 1.0})
        # Only asked of a card that would otherwise pass.
        failed = blocked or any(found for kind, found in checks.items() if kind != "unmeasured")
        if not failed and hasattr(page, "screenshot") and _is_one_flat_colour(page, context.new_page()):
            why = " (card scripts are not run)" if has_script else ""
            checks["unchecked_content"].append({"element": f"nothing visible was drawn{why}"})
    finally:
        context.close()
    return checks, has_script


def check_html_dom_qa(
    html_path: Path,
    *,
    viewport: tuple[int, int] = DEFAULT_DOM_VIEWPORT,
    asset_root: Path | None = None,
    _session: _BrowserSession | None = None,
    _requested: set[Path] | None = None,
) -> dict[str, Any]:
    """Run offline headless-Chromium DOM-QA checks on a local HTML/SVG file.

    Checks viewport overflow, cut-off text, label overlaps, line-label collisions,
    and SVG pill-box overlaps against polyline/path segments, with the card's own
    scripts disabled. The card and every file it loads must lie below `asset_root`
    (default: its parent directory); anything else is a ``blocked_asset`` problem. A file that
    is not there is ``missing_asset``; an image or font that cannot be used is ``broken_asset``.
    An SVG with absolute width and height, and an HTML card whose viewport meta tag gives both as
    numbers, is checked at that size, not at `viewport`. Degrades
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

    try:
        data = card.read_bytes()
    except OSError as error:
        return _rejected(f"unreadable file ({type(error).__name__})")
    if not data.strip():
        return _rejected("file is empty")
    canvas = stated = None
    if html_path.suffix.lower() in (".html", ".htm"):
        stated = _stated_size(data)
        if stated is not None:
            width, height = stated
            vp_dict = {"width": width, "height": height}
    if html_path.suffix.lower() == ".svg":
        svg = _svg_root(data)
        if svg is None:
            return _rejected("not a usable SVG (malformed XML, or no svg root in the SVG namespace)")
        canvas = _svg_canvas(svg)
    if canvas is not None:
        if all(math.isfinite(side) for side in canvas):
            width, height = (max(1, math.ceil(side - 1e-6)) for side in canvas)
            vp_dict = {"width": width, "height": height}
        if max(canvas) > MAX_SVG_SIDE:
            return _rejected(
                f"svg canvas {canvas[0]:g}x{canvas[1]:g} has a side above {MAX_SVG_SIDE}px"
            )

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
        requested = _requested if _requested is not None else set()
        checks, has_script = _inspect_card(browser, card, root, (width, height), blocked, requested)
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

    def _at(element: str, point: Sequence[int]) -> str:
        return f"{element} at {point[0]},{point[1]}"

    for item in checks["clipped_text"]:
        detail = item.get("detail") or f"loses {item['pixels']}px on the {item['side']}"
        problems.append(f"clipped_text: {_at(item['element'], item['at'])} {detail}")
    for item in checks["overflow"]:
        problems.append(f"overflow: {item['element']} ({item['detail']})")
    for item in checks["label_overlaps"]:
        problems.append(
            f"label_overlap: {_at(item['a'], item['a_at'])} overlaps {_at(item['b'], item['b_at'])} "
            f"({item['overlap']['width']}x{item['overlap']['height']}px)"
        )
    for item in checks["line_label_collisions"]:
        problems.append(
            f"line_label_collision: {_at(item['label'], item['label_at'])} "
            f"intersects {_at(item['line'], item['line_at'])}"
        )
    for item in checks["pill_polyline_overlaps"]:
        problems.append(
            f"pill_polyline_overlap: {_at(item['pill'], item['pill_at'])} "
            f"intersects {_at(item['polyline'], item['polyline_at'])}"
        )
    for item in checks["unchecked_content"]:
        problems.append(f"unchecked_content: {item['element']}")
    for item in checks.pop("missing_uses", []):
        problems.append(f"missing_asset: {item['element']}")

    # Notes do not change the status; they name what nobody could measure.
    unmeasured = checks.pop("unmeasured", {})
    notes = [_SCRIPT_NOTE] if has_script else []
    if stated is not None:
        notes.append(f"checked at {width}x{height}, the size its viewport meta tag states")
    for kind, what in (
        ("generated", "text drawn by ::before or ::after was not measured"),
        ("masked", "text under clip-path, clip or mask may be hidden and was not judged"),
        ("masked_lines", "lines under clip-path, clip or mask were not compared with labels"),
    ):
        if unmeasured.get(kind):
            notes.append(f"{what}: {', '.join(unmeasured[kind])}")
    # Every one is named, so that the attribute cannot hide a defect unseen.
    if unmeasured.get("decoration"):
        notes.append(
            "left out of the label and line checks by data-qa-decoration: "
            + ", ".join(unmeasured["decoration"])
        )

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
    if notes:
        result["notes"] = notes
    return result


def run_dom_qa(
    entries: Sequence[tuple[str, Path]],
    *,
    viewport: tuple[int, int] = DEFAULT_DOM_VIEWPORT,
    output_path: Path | None = None,
    asset_root: Path | None = None,
    _requested: set[Path] | None = None,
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
                    path, viewport=(width, height), asset_root=asset_root, _session=session,
                    _requested=_requested,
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
    """Validate image dimensions, byte size, aspect ratio and completeness.

    Pillow is not required; with it the image is also decoded, unless a size limit failed.
    """
    problems: list[str] = []
    try:
        if not path.is_file():
            return {
                "path": str(path),
                "passed": False,
                "problems": ["file not found"],
            }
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
    too_large = size_bytes > max_bytes or width * height > MAX_IMAGE_PIXELS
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

    if not _image_complete(data, decode=not too_large):
        problems.append(_DAMAGED)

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

    def _error(reason: str) -> dict[str, Any]:
        return {
            "status": "error",
            "reason": reason,
            "source": str(image_path),
            "output": str(output_path),
        }

    try:
        if not image_path.is_file():
            return _error("source_missing")
        with Image.open(image_path) as im:  # type: ignore[union-attr]
            rgb = im.convert("RGB")
            target_height = max(1, int(round(rgb.height * (width / rgb.width))))
            resized = rgb.resize((width, target_height), Image.Resampling.LANCZOS)
            _save_png(resized, output_path)
    except Exception as error:
        return _error(f"{type(error).__name__}: {_scrub_error(error, [image_path, output_path])}")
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
    skipped: Sequence[str] = (),
) -> dict[str, Any]:
    """Build a labeled contact sheet image from (label, path) pairs, degrading without Pillow.

    Images that cannot be opened are left out and named under ``skipped``, after the labels
    the caller already passes there.
    """
    left_out = list(skipped)
    if not entries and not left_out:
        return {"status": "skipped", "reason": "no_entries", "output": str(output_path)}
    if not pillow_available():
        return {
            "status": "skipped",
            "reason": "pillow_unavailable",
            "output": str(output_path),
            "count": len(entries),
            "skipped": left_out,
        }
    if columns <= 0 or thumb_width <= 0:
        raise ValueError("columns and thumb_width must be positive")

    thumbs: list[tuple[str, Any]] = []
    max_h = 1
    for label, path in entries:
        try:
            with Image.open(path) as im:  # type: ignore[union-attr]
                rgb = im.convert("RGB")
                th = max(1, int(round(rgb.height * (thumb_width / rgb.width))))
                thumbs.append((label, rgb.resize((thumb_width, th), Image.Resampling.LANCZOS)))
                max_h = max(max_h, th)
        except Exception:
            left_out.append(label)
    if not thumbs:
        return {
            "status": "skipped",
            "reason": "no_usable_images",
            "output": str(output_path),
            "skipped": left_out,
        }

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

    _save_png(sheet, output_path)
    return {
        "status": "ok",
        "output": str(output_path),
        "width": sheet_w,
        "height": sheet_h,
        "count": len(thumbs),
        "skipped": left_out,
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
    unchecked: Sequence[tuple[Path, str]] | None = None,
    others: Sequence[Path] = (),
) -> dict[str, Any]:
    """Run image checks, optional previews/sheet, and optional HTML DOM-QA into a JSON report.

    ``status`` is "passed", "failed" or "not_executed" (nothing failed, but HTML cards
    were not all checked, or nothing was checked at all); ``passed`` is true only for
    "passed". `unchecked` lists (path, reason) for what the caller could not look at; any
    entry fails the report. Recorded and quoted paths are relative to `base_dir`, or bare
    file names outside it. A note names the files in `others` that were neither checked, loaded
    by a card nor written by this command. Raises ValueError, before anything is checked or written, when an
    output is an input, two outputs collide, or an output is a file this command did not write.
    It also raises, after the cards are inspected and before anything is written, when a card
    loads an output.
    """
    previews: list[Path] = []
    if mobile_preview_dir is not None:
        names = _preview_names([label for label, _path in entries])
        previews = [mobile_preview_dir / name for name in names]
    outputs = [p for p in (output_path, contact_sheet_path) if p is not None] + previews
    _check_outputs([path for _label, path in [*entries, *(html_entries or [])]], outputs)

    # Cards first: what they load is only known afterwards, and must not be overwritten.
    requested: set[Path] = set()
    dom_qa: dict[str, Any] | None = None
    if html_entries is not None:
        dom_qa = run_dom_qa(
            html_entries, viewport=viewport, asset_root=asset_root, _requested=requested
        )
        for output in outputs:
            if any(_same_target(output, asked) for asked in requested):
                raise ValueError(f"refusing to write {output}: a card loads it")

    items: list[dict[str, Any]] = []
    usable: list[tuple[str, Path]] = []
    unusable: list[str] = []
    passed = True
    for index, (label, path) in enumerate(entries):
        dim = check_image_dimensions(
            path,
            min_edge=min_edge,
            max_bytes=max_bytes,
            allowed_ratios=allowed_ratios,
        )
        item: dict[str, Any] = {"label": label, **dim}
        # Neither a broken image nor one over a size limit is opened again for a preview or sheet.
        broken = next((p for p in dim["problems"] if p.startswith(_NOT_RENDERED)), None)
        if broken is None:
            usable.append((label, path))
        else:
            unusable.append(label)
        if previews:
            if broken is not None and pillow_available():
                preview = {
                    "status": "error",
                    "reason": "source_missing" if broken == "file not found" else broken,
                    "source": str(path),
                    "output": str(previews[index]),
                }
            else:
                preview = generate_mobile_preview(path, previews[index])
            item["mobile_preview"] = preview
            if preview["status"] == "error" and item["passed"]:
                item["passed"] = False
                item["problems"].append(f"mobile preview failed: {preview['reason']}")
        passed = passed and item["passed"]
        items.append(item)

    sheet_result: dict[str, Any] | None = None
    if contact_sheet_path is not None:
        sheet_result = build_contact_sheet(usable, contact_sheet_path, skipped=unusable)
        for item in items:
            label = item["label"]
            if item["passed"] and label not in unusable and label in sheet_result.get("skipped", []):
                item["passed"] = passed = False
                item["problems"].append("left out of the contact sheet: the image cannot be opened")

    report: dict[str, Any] = {
        "schema": REPORT_SCHEMA,
        "pillow_available": pillow_available(),
        "passed": passed,
        "count": len(items),
        "items": items,
        "contact_sheet": sheet_result,
        "unchecked": [],
    }
    base = base_dir.resolve() if base_dir is not None else None
    named: set[Path] = set()
    for path, reason in unchecked or ():
        # The parent is resolved, not the entry itself: a symlink is named, not its target.
        where = path.parent.resolve() / path.name
        if where in named:  # found by more than one search
            continue
        named.add(where)
        inside = base is not None and base in where.parents
        shown = where.relative_to(base).as_posix() if inside else path.name or "."
        report["unchecked"].append({"path": shown, "reason": reason})

    if dom_qa is not None:
        report["playwright_available"] = dom_qa["playwright_available"]
        report["dom_qa"] = dom_qa

    dom_status = report["dom_qa"]["status"] if html_entries else None
    if not passed or dom_status == "failed" or report["unchecked"]:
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
    seen = {os.path.realpath(p) for p in [*checked, *requested, *outputs]}
    unseen = [p for p in others if os.path.realpath(p) not in seen and not _written_by_us(p)]
    if unseen:
        names = [_portable_path(str(p.parent.resolve() / p.name), base) for p in unseen[:5]]
        more = f" and {len(unseen) - 5} more" if len(unseen) > 5 else ""
        report["notes"] = [f"not looked at: {', '.join(names)}{more}"]
    checked += [p for p in (asset_root, mobile_preview_dir, contact_sheet_path) if p is not None]
    _make_portable(report, base_dir, checked)

    if output_path is not None:
        _write_atomic(output_path, (json.dumps(report, indent=2) + "\n").encode("utf-8"))
    return report


__all__ = [
    "CARD_SUFFIXES",
    "IMAGE_SUFFIXES",
    "MAX_SVG_SIDE",
    "REPORT_SCHEMA",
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
