"""Extract draft and refinement prose from provider responses.

Writer prompts ask for a fenced YAML block whose ``body_markdown`` holds the
draft. HowlPlane parses it into ``structured_output``. A small model often
indents only the first line of the block scalar, so the YAML fails, the
structured output is empty, and the raw reply (fence, keys and claim lists)
used to become the draft. This module recovers the body, and the other keys
when they parse on their own, from such a reply.
"""

from __future__ import annotations

import re
from typing import Any

import yaml

#: Top-level keys that may follow ``body_markdown`` in a writer reply.
_ENVELOPE_KEYS = ("claims_made", "added_claims", "gaps", "word_count_estimate", "warnings", "assumptions", "question")
_BODY_KEY = re.compile(r"^body_markdown:\s*[|>]?[-+]?\s*$", re.MULTILINE)
#: The opening fence of the reply's YAML block.
_OPENING_FENCE = re.compile(r"^```(?:ya?ml)?[ \t]*$", re.MULTILINE)
_NEXT_KEY = re.compile(r"^(?:%s)\s*:" % "|".join(_ENVELOPE_KEYS), re.MULTILINE)
_LIST_START = re.compile(r"\w+[ \t]*:[ \t]*\n[ \t]*-[ \t]")
_LIST_ENTRY = re.compile(r"^[ \t]*-[ \t]+(?:claim:[ \t]*)?(\S.*)$", re.MULTILINE)


def unfenced(text: str) -> str:
    """Model output without a wrapping ``` fence (small models often add one)."""
    text = text.strip()
    if text.startswith("```") and text.endswith("```"):
        text = text.split("\n", 1)[1] if "\n" in text else ""
        text = text[: text.rfind("```")]
    return text.strip()


def _fenced_block(text: str) -> str:
    """From the opening fence to the last closing one: the body may hold fences of its own."""
    opening = _OPENING_FENCE.search(text)
    if opening is None:
        return text
    inner = text[opening.end():]
    closing = inner.rfind("\n```")
    return inner[:closing] if closing >= 0 else inner


def _outdent(lines: list[str]) -> str:
    """Remove the block scalar's indentation, or only the first line's when the rest is unindented.

    A well-formed block scalar indents every line, so the prefix comes off all of them. In the
    broken shape only the first line is indented; the other lines (nested lists, code) are left
    exactly as written.
    """
    first_idx = next((i for i, line in enumerate(lines) if line.strip()), 0)
    first = lines[first_idx] if lines else ""
    indent = len(first) - len(first.lstrip(" "))
    prefix = " " * indent
    if indent and all(line.startswith(prefix) for line in lines if line.strip()):
        return "\n".join(line[indent:] for line in lines).strip()
    return "\n".join(line.lstrip(" ") if i == first_idx else line for i, line in enumerate(lines)).strip()


_STRUCTURAL_LINE = re.compile(r"^(?:\s+\S|\s*-\s|[A-Za-z_]\w*\s*:|\s*$)")


def salvage(raw: str) -> dict[str, Any]:
    """``body_markdown`` and any other parseable keys from a reply whose YAML failed.

    Returns ``{}`` when the reply has no ``body_markdown`` key, so the caller
    keeps its own fallback for a reply that is plain prose.
    """
    text = _fenced_block(raw or "")
    body_key = _BODY_KEY.search(text)
    if body_key is None:
        return {}
    rest = text[body_key.end():]
    # A key line only ends the body when everything from there on is an envelope mapping, or lists of which
    # one is broken. Else a broken list would become a part of the draft.
    body_text, tail = rest, None
    for candidate in _NEXT_KEY.finditer(rest):
        after = rest[candidate.start():]
        try:
            parsed = yaml.safe_load(after)
        except yaml.YAMLError:
            if _LIST_START.match(after) and _looks_like_yaml(after):
                body_text, tail = rest[: candidate.start()], _read_apart(after)
                break
            continue
        if isinstance(parsed, dict) and parsed and all(k in _ENVELOPE_KEYS for k in parsed):
            body_text, tail = rest[: candidate.start()], parsed
            break
    if tail is None:
        # Nothing parsed as a whole. Still end the body at the first key line when everything
        # after it at least looks like YAML (so a broken tail does not leak into the draft).
        for candidate in _NEXT_KEY.finditer(rest):
            if _looks_like_yaml(rest[candidate.start():]):
                body_text = rest[: candidate.start()]
                break
    recovered: dict[str, Any] = {"body_markdown": _outdent(body_text.strip("\n").splitlines())}
    if tail:
        recovered.update(tail)
    return recovered


def _looks_like_yaml(text: str) -> bool:
    return all(_STRUCTURAL_LINE.match(line) for line in text.splitlines())


def _read_apart(tail: str) -> dict[str, Any]:
    """Every key on its own, and the writer's remarks line by line if their list is broken.

    One quotation mark in a sentence is enough to break it. Without its entries it looks as if the writer had
    added nothing and noticed nothing.
    """
    found: dict[str, Any] = {}
    starts = [match.start() for match in _NEXT_KEY.finditer(tail)]
    for start, end in zip(starts, [*starts[1:], len(tail)]):
        block = tail[start:end]
        key = block.partition(":")[0].strip()
        try:
            found[key] = yaml.safe_load(block)[key]
        except yaml.YAMLError:
            entries = [entry.strip().strip("\"'") for entry in _LIST_ENTRY.findall(block)]
            if key == "added_claims":
                found[key] = [{"claim": entry} for entry in entries]
            elif key in ("gaps", "warnings", "assumptions"):
                found[key] = entries
    return found


def remarks(structured: dict[str, Any], key: str) -> list[str]:
    """The sentences of a list like `warnings`. YAML reads one with a colon and no quotes as a mapping."""
    entries = structured.get(key)
    return [
        ", ".join(f"{name}: {value}" for name, value in entry.items()) if isinstance(entry, dict) else str(entry)
        for entry in entries if entry
    ] if isinstance(entries, list) else []


def writer_envelope(result: Any) -> dict[str, Any]:
    """The structured writer reply: parsed by HowlPlane, else salvaged, else the raw text as the body."""
    structured = getattr(result, "structured_output", None) or {}
    body = structured.get("body_markdown")
    if isinstance(body, str) and body.strip():
        return structured
    raw = getattr(result, "raw_output", None) or ""
    return salvage(raw) or {"body_markdown": unfenced(raw)}


_VERDICTS = {
    "PASS": "PASS", "PASS_WITH_WARNINGS": "PASS_WITH_WARNINGS", "FAIL": "FAIL",
    "FLAGGED": "PASS_WITH_WARNINGS", "WARNING": "PASS_WITH_WARNINGS",
}
#: A line that holds nothing but the verdict. The example in the prompt goes on after it.
_VERDICT_LINE = re.compile(
    r"^[ \t\"'*`]*verdict[ \t\"'*`]*:[ \t\"'*`]*([a-z_]+)[ \t\"'*`,]*$", re.IGNORECASE | re.MULTILINE
)
_DESCRIPTION_LINE = re.compile(r"^[ \t\"'-]*description[\"']?[ \t]*:[ \t]*(\S.*)$", re.MULTILINE)


def review_envelope(result: Any, findings: str) -> dict[str, Any] | None:
    """A reviewer's verdict with its list of `findings`, or None if the reply has no clear verdict.

    A colon or a quotation mark in a sentence is enough to make the YAML invalid. The verdict and the
    descriptions are read line by line then. A reply without a verdict must not pass for a pass.
    """
    structured = getattr(result, "structured_output", None)
    if isinstance(structured, dict) and "verdict" in structured:
        verdict = _VERDICTS.get(str(structured["verdict"]).strip().upper())
        return {**structured, "verdict": verdict} if verdict else None
    raw = (getattr(result, "raw_output", None) or "").replace("\r\n", "\n")
    found = {_VERDICTS.get(word.upper()) for word in _VERDICT_LINE.findall(raw)}
    if len(found) != 1 or None in found:
        return None
    descriptions = [text.strip().strip("\"'") for text in _DESCRIPTION_LINE.findall(raw)]
    return {"verdict": found.pop(), findings: [{"description": text} for text in descriptions]}


_REFINEMENT_FIELDS = {"resulting_text", "changes_made", "rationale", "warnings"}
_REFINEMENT_KEY = re.compile(
    r'^["\']?(?:resulting_text|changes_made)["\']?[ \t]*:', re.MULTILINE
)
_REFINEMENT_JSON_KEY = re.compile(r'"(?:resulting_text|changes_made)"\s*:')
_FENCE_LINE = re.compile(r"^( {0,3})(`{3,}|~{3,})([^\n]*)$", re.MULTILINE)


class _RefinementLoader(yaml.SafeLoader):
    """Read data without aliases or silently overwritten mapping keys."""

    def compose_node(self, parent, index):
        if self.check_event(yaml.AliasEvent):
            raise yaml.YAMLError("aliases are ambiguous in a refinement")
        return super().compose_node(parent, index)

    def construct_mapping(self, node, deep=False):
        mapping = {}
        for key_node, value_node in node.value:
            key = self.construct_object(key_node, deep=deep)
            if not isinstance(key, str) or key in mapping:
                raise yaml.YAMLError("refinement mapping keys must be unique strings")
            mapping[key] = self.construct_object(value_node, deep=deep)
        return mapping


def _has_refinement_fields(text: str) -> bool:
    text = text.lstrip()
    return bool(_REFINEMENT_KEY.search(text) or (text.startswith("{") and _REFINEMENT_JSON_KEY.search(text)))


def _refinement_candidates(raw: str) -> list[str]:
    candidates = []
    outside = []
    offset = 0
    opening = None
    for fence in _FENCE_LINE.finditer(raw):
        if opening is None:
            opening = fence
            continue
        indent, marker, tail = fence.groups()
        if tail.strip() or len(indent) > len(opening[1]) or not marker.startswith(opening[2]):
            continue
        content = raw[opening.end() + 1:fence.start()]
        language = opening[3].strip().lower()
        if language in ("", "yaml", "yml", "json"):
            standalone = not (raw[:opening.start()].strip() or raw[fence.end():].strip())
            if _has_refinement_fields(content) or (language and standalone):
                candidates.append(content)
        outside.append(raw[offset:opening.start()])
        offset = fence.end()
        opening = None

    outside.append(raw[offset:])
    unwrapped = "".join(outside).strip()
    unfinished_wrapper = opening is not None and opening[3].strip().lower() in ("yaml", "yml", "json")
    if _has_refinement_fields(unwrapped) or unfinished_wrapper:
        candidates.append(unwrapped)
    return candidates


def refinement_envelope(result: Any) -> dict[str, Any]:
    """Validate a single provider envelope, or preserve an ordinary Markdown response."""
    raw = (result.raw_output or "").replace("\r\n", "\n")
    # The agent CLI can include the echoed prompt before the model's answer.
    if raw.lstrip().startswith("OpenAI Codex"):
        raw = raw.partition("\ncodex\n")[2].partition("\ntokens used\n")[0] or raw
    candidates = _refinement_candidates(raw)

    error = "Invalid refinement response. Ask the provider for one YAML block with resulting_text and changes_made."
    if len(candidates) > 1:
        raise ValueError(error)
    structured = result.structured_output
    if candidates:
        try:
            structured = yaml.load(candidates[0], Loader=_RefinementLoader)
        except (yaml.YAMLError, RecursionError):
            raise ValueError(error) from None
    elif not isinstance(structured, dict) or not (_REFINEMENT_FIELDS & structured.keys()):
        if not raw.strip():
            raise RuntimeError("The provider returned an empty or unparseable refinement response. Retry the command.")
        return {"resulting_text": raw}

    if not isinstance(structured, dict):
        raise ValueError(error)
    text = structured.get("resulting_text")
    changes = structured.get("changes_made", None)
    if not isinstance(text, str) or (not text.strip() and changes != []):
        raise ValueError(error)
    if changes is not None and not isinstance(changes, list):
        raise ValueError(error)
    for change in changes or []:
        if not isinstance(change, (str, dict)):
            raise ValueError(error)
        if isinstance(change, dict) and any(
            field in change and not isinstance(change[field], str) for field in ("description", "reason")
        ):
            raise ValueError(error)
    for field, expected in (("rationale", str), ("warnings", list)):
        if field in structured and not isinstance(structured[field], expected):
            raise ValueError(error)
    if any(not isinstance(warning, str) for warning in structured.get("warnings", [])):
        raise ValueError(error)
    return structured
