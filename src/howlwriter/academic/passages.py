"""The passages of long sources that a prompt has room for.

A standard or a report has more text than one prompt may hold: a provider that takes its prompt as an
argument refuses about 128 KB. Rules choose the passages, so the same assignment gives the same prompt.
Only the writer reads this selection. Claims are compared with everything that was read.
"""

from __future__ import annotations

from dataclasses import replace
import math
import re

from howlwriter.domain.source import DEPTH_PARTIAL_TEXT, Source

#: Bytes of source text in one prompt. The rest of the limit is for the instructions.
ROOM = 80_000
#: Shorter paragraphs, such as headings and items of lists, stay with what follows them.
_SHORT = 300
#: A longer paragraph is divided at the ends of its sentences or lines.
_LONG = 2_000
_LEFT_OUT = "[...]"


def _size(text: str) -> int:
    return len(text.encode("utf-8")) + 2 * text.count("\n") + 4


def _words(text: str) -> set[str]:
    return {word[:7] for word in re.findall(r"[a-z0-9]{3,}", text.lower())}


def _divided(paragraph: str) -> list[str]:
    if len(paragraph) <= _LONG:
        return [paragraph]
    # Text without any end of a sentence is cut where the limit is.
    return [part.strip() for part in re.findall(rf".{{1,{_LONG}}}(?:(?<=[.!?])\s|\n|$)|.{{1,{_LONG}}}", paragraph, re.S)]


def _passages(text: str) -> list[str]:
    passages, held = [], ""
    for paragraph in (part for whole in re.split(r"\n\s*\n", text.strip()) for part in _divided(whole)):
        held = f"{held}\n\n{paragraph}" if held else paragraph
        if len(held) >= _SHORT:
            passages.append(held)
            held = ""
    return passages + [held] if held else passages


def _shares(sizes: list[int], room: int) -> list[int]:
    """Short texts get what they need, and the long ones share the rest equally."""
    shares = [0] * len(sizes)
    for left, i in zip(range(len(sizes), 0, -1), sorted(range(len(sizes)), key=sizes.__getitem__)):
        shares[i] = min(sizes[i], room // left)
        room -= shares[i]
    return shares


def _select(text: str, wanted: set[str], room: int) -> str:
    passages = _passages(text)
    found = [_words(passage) & wanted for passage in passages]
    seen_in = {word: sum(word in words for words in found) for word in wanted}
    worth = [sum(math.log(1 + len(passages) / seen_in[word]) for word in words) for words in found]
    # The start says what the work is.
    order = [0] + sorted(range(1, len(passages)), key=lambda i: (-worth[i], i))
    kept: set[int] = set()
    for i in order:
        cost = _size(passages[i]) + _size(_LEFT_OUT) + 4
        if cost <= room:
            kept.add(i)
            room -= cost
    parts, last = [], -1
    for i in sorted(kept):
        parts += [_LEFT_OUT] * (i != last + 1) + [passages[i]]
        last = i
    return "\n\n".join(parts + [_LEFT_OUT] * (last != len(passages) - 1))


def fit_sources(sources: list[Source], assignment: str, room: int = ROOM) -> tuple[list[Source], list[str]]:
    """The sources with as much text as there is room for, and the ids of those that were shortened."""
    texts = [source.retrieved_text or "" for source in sources]
    sizes = [_size(text) for text in texts]
    if sum(sizes) <= room:
        return sources, []
    wanted, fitted, shortened = _words(assignment), [], []
    for source, text, size, share in zip(sources, texts, sizes, _shares(sizes, room)):
        if size > share:
            source = replace(source, retrieved_text=_select(text, wanted, share), evidence_depth=DEPTH_PARTIAL_TEXT)
            shortened.append(source.id)
        fitted.append(source)
    return fitted, shortened
