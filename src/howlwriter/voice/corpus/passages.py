"""Passages of the corpus that are as long as a generated piece.

Many measures of a text depend on its length: a post of 200 words repeats few
words, a paper of 4,000 repeats many. So whole documents are no yardstick for
short pieces. `diversity.py` compares generated pieces with passages of about
the same length instead, and this module cuts and measures them.

The store keeps numbers and no text, so the text has to be read from the
source files again. It stays in memory, as during a build. What leaves this
module for a report is measured: numbers, counts and one category per passage.
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field
from pathlib import Path
import random

from howlwriter.domain.document import Document
from howlwriter.voice.corpus.cleanup import clean_document
from howlwriter.voice.corpus.dedup import content_hash
from howlwriter.voice.corpus.diversity import LENGTH_TOLERANCE, classify_reasoning_shape
from howlwriter.voice.corpus.extract import extract
from howlwriter.voice.corpus.features import _HEADING_LINE, _WORD, DocumentFeatures, extract_features
from howlwriter.voice.corpus.split import TRAIN
from howlwriter.voice.corpus.store import SourceRecord, VoiceStore

#: Attempts to find a passage in one document, each at a random place.
_ATTEMPTS = 60


@dataclass
class PassageFeatures(DocumentFeatures):
    """The measurements of a passage, with the progression of its paragraphs as a category."""

    reasoning_shape: str = ""


@dataclass(frozen=True)
class TrainingText:
    """The cleaned text of one training document. Private, so it is never printed."""

    context: str
    text: str = field(repr=False)


def _read(record: SourceRecord) -> str:
    """The text behind a source record, or the reason (as an exception) why it cannot be used."""
    path = Path(record.path)
    if not path.is_file():
        raise LookupError("not found")
    try:
        extraction = extract(path)
    except Exception:  # noqa: BLE001 -- a parser's message can name the private file
        raise LookupError("not readable") from None
    if not extraction.ok:
        raise LookupError("not readable")
    # Another version of a PDF library can read the same file a little differently.
    file = path.stat()
    same_file = (file.st_size, file.st_mtime) == (record.size, record.mtime)
    if not same_file and content_hash(extraction.text) != record.content_hash:
        raise LookupError("changed since the profile was built")
    text = clean_document(extraction.text).text
    # A profile can hold only the author's paragraphs of a document. The store
    # does not say which, so the rest cannot be told from their writing.
    if abs(extract_features(text).words - record.words) > 0.05 * record.words:
        raise LookupError("used only in part")
    return text


def training_texts(store: VoiceStore) -> tuple[list[TrainingText], dict[str, int]]:
    """Read the training documents of a voice again, and count those left out by reason."""
    texts: list[TrainingText] = []
    left_out: Counter[str] = Counter()
    for _, record in sorted(store.load_sources().items()):
        if record.split != TRAIN or record.inclusion not in ("include", "include_low_weight"):
            continue
        try:
            texts.append(TrainingText(record.context, _read(record)))
        except LookupError as reason:
            left_out[str(reason)] += 1
    return texts, dict(left_out)


def cut_passages(text: str, lengths: Sequence[int]) -> list[str]:
    """Runs of whole paragraphs from random places, each about as long as one of `lengths`.

    Paragraphs stay whole because their size is one of the measures. The places
    are always the same for the same text and lengths.
    """
    paragraphs = [p.raw_text for p in Document.parse(_HEADING_LINE.sub("", text)).paragraphs]
    words = [len(_WORD.findall(p)) for p in paragraphs]
    rng = random.Random(0)
    runs: dict[tuple[int, int], None] = {}
    for _ in range(_ATTEMPTS if paragraphs and lengths else 0):
        wanted, start = rng.choice(lengths), rng.randrange(len(paragraphs))
        total, best, end = 0, LENGTH_TOLERANCE * wanted, 0
        for index in range(start, len(paragraphs)):
            total += words[index]
            if abs(total - wanted) <= best:
                best, end = abs(total - wanted), index + 1
            if total > wanted:
                break
        if end:
            runs[start, end] = None
    return ["\n\n".join(paragraphs[start:end]) for start, end in runs]


def measured_passages(texts: Iterable[str], lengths: Sequence[int]) -> list[list[PassageFeatures]]:
    """For each text the measurements of its passages, an empty list where none fits."""
    return [
        [
            PassageFeatures(
                **extract_features(passage).to_dict(), reasoning_shape=classify_reasoning_shape(passage),
            )
            for passage in cut_passages(text, lengths)
        ]
        for text in texts
    ]
