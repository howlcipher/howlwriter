"""Generated pieces are judged by passages of the corpus that are as long as they are.

Several of the measures depend on how long a text is. A post of 200 words
repeats few words, a paper of 4,000 repeats many, so a yardstick made of whole
documents reported convergence even for the author's own writing.
"""

from __future__ import annotations

from dataclasses import replace
from functools import lru_cache
import itertools
import json
import os
import random

import pytest

from howlwriter.voice.corpus import passages as passages_stage
from howlwriter.voice.corpus.build import SelectedSource, build_voice
from howlwriter.voice.corpus.diversity import (
    FAIL,
    NOT_EVALUATED,
    PASS,
    WARNING,
    DiversityResult,
    _batches,
    _compare_dimensions,
    classify_reasoning_shape,
    compare,
    piece_lengths,
)
from howlwriter.voice.corpus.extract import STATUS_UNAVAILABLE, ExtractionResult
from howlwriter.voice.corpus.features import DocumentFeatures, extract_features
from howlwriter.voice.corpus.passages import cut_passages, measured_passages, training_texts
from howlwriter.voice.corpus.store import VoiceStore

from tests.voice.corpus.conftest import authored_prose, synthetic_prose


@lru_cache
def _corpus(seed: int = 0) -> tuple[str, ...]:
    """Documents between 150 and 6,000 words, most of them short, as in a real corpus."""
    rng = random.Random(seed)
    return tuple(authored_prose(1000 * seed + i, round(150 * 40 ** rng.random())) for i in range(28))


@lru_cache
def _own_pieces(seed: int = 0) -> tuple[str, ...]:
    """What the same author would write: a passage from each of 20 further documents."""
    rng, pieces = random.Random(seed), []
    for index in itertools.count(1000 * seed + 500):
        found = cut_passages(authored_prose(index, 900), [rng.randint(130, 260)])
        pieces += found and [rng.choice(found)]
        if len(pieces) == 20:
            return tuple(pieces)


@lru_cache
def _yardstick(corpus: tuple[str, ...], pieces: tuple[str, ...]):
    return measured_passages(corpus, piece_lengths(pieces))


def _judge(corpus, pieces):
    return compare(_yardstick(tuple(corpus), tuple(pieces)), list(pieces))


# --- the measure ---------------------------------------------------------

@pytest.mark.parametrize("seed", range(4))
def test_the_authors_own_passages_do_not_count_as_converged(seed):
    result = _judge(_corpus(seed=seed), _own_pieces(seed=seed))

    assert result.converged_dimensions == []
    # One batch in twenty may share a progression by chance: a warning, no more.
    assert result.verdict in (PASS, WARNING)
    assert result.documents >= 20
    assert result.own_converged <= 1
    # Nothing is said about first person: this author never uses it.
    assert {d.name: d.ratio for d in result.dimensions}["first_person_rate"] is None


def test_pieces_from_one_mould_still_fail():
    """The check has to stay able to say no."""
    corpus = _corpus()
    mould = authored_prose(77, 200)
    pieces = [mould.replace("a", vowel, 3 * i) for i in range(5) for vowel in "eiou"]

    result = _judge(corpus, pieces)

    assert result.verdict == FAIL
    assert len(result.converged_dimensions) >= 7
    assert all(d.own_share <= 0.05 for d in result.dimensions if d.converged)


def test_whole_documents_of_another_length_are_no_yardstick():
    """Nothing about 200 words can be learned from papers of 3,000."""
    papers = [extract_features(authored_prose(i, 3000)) for i in range(20)]

    result = compare(papers, list(_own_pieces()))

    assert result.dimensions == []
    assert result.converged_dimensions == []
    assert result.verdict in (NOT_EVALUATED, WARNING)
    assert any("about the same length" in note for note in result.notes)


def test_a_batch_takes_one_passage_of_the_right_length_from_each_document():
    """Two passages from one document are more alike than two documents are."""
    def vector(document: int, words: int) -> DocumentFeatures:
        return DocumentFeatures(words=words, sentences=10, paragraphs=document)

    corpus = [[vector(n, words) for words in (100, 140, 200, 260, 900)] for n in range(12)]
    lengths = [120] * 10 + [210] * 10

    documents, batches = _batches(corpus, lengths)

    assert documents == 12 and len(batches) == 1000
    for batch in batches:
        assert sorted(p.paragraphs for p in batch) == list(range(12))
        assert {p.words for p in batch} <= {100, 140, 200, 260}
    # Twenty pieces and twelve documents: every length gets its turn.
    short = sum(p.words <= 140 for batch in batches for p in batch) / 12000
    assert 0.45 < short < 0.55


@pytest.mark.parametrize("author, pieces, converged", [
    (0.30, 0.10, True),    # a third of what the author varies
    (0.30, 0.16, False),   # more than 0.45 of it
    (0.05, 0.00, False),   # the author barely varies here either
])
def test_where_the_limits_are(author, pieces, converged):
    def vectors(count: int, spread: float) -> list[DocumentFeatures]:
        means = [20 * (1 + spread * (-1) ** n) for n in range(count)]
        return [DocumentFeatures(words=200, sentence_length_mean=mean) for mean in means]

    result = DiversityResult()
    _compare_dimensions(result, vectors(20, pieces), _batches(vectors(40, author), [200] * 20)[1])

    assert result.converged_dimensions == (["sentence_length_mean"] if converged else [])


@pytest.mark.parametrize("also_flat, expected", [(0, 0), (40, 1)])
def test_the_report_says_how_often_real_passages_would_be_blamed(also_flat, expected):
    """4% of the batches are flat in one measure: rare enough to ignore. With
    another 4% flat in a second measure, more than one batch in twenty is blamed."""
    def batch(sentences: float, paragraphs: float) -> list[DocumentFeatures]:
        return [
            DocumentFeatures(
                words=200, sentence_length_mean=20 * (1 + sentences * (-1) ** n),
                paragraph_words_mean=60 * (1 + paragraphs * (-1) ** n),
            )
            for n in range(20)
        ]

    batches = [batch(0, 0.3)] * 40 + [batch(0.3, 0)] * also_flat + [batch(0.3, 0.3)] * (960 - also_flat)
    result = DiversityResult()
    _compare_dimensions(result, batch(0.3, 0.3), batches)

    assert result.converged_dimensions == [] and result.own_converged == expected


def test_seven_documents_are_too_few_and_eight_are_enough():
    pieces = _own_pieces()

    assert _judge([authored_prose(i, 900) for i in range(7)], pieces).dimensions == []
    assert len(_judge([authored_prose(i, 900) for i in range(8)], pieces).dimensions) == 18


def _with_brackets(texts, share: float) -> list[str]:
    """Plain texts, a `share` of which hold one parenthesis."""
    plain = [text.replace("(", "").replace(")", "") for text in texts]
    return [
        text.replace(" ", " (so) ", 1) if i < share * len(plain) else text
        for i, text in enumerate(plain)
    ]


@pytest.mark.parametrize("share, missed", [(0.05, False), (0.5, True)])
def test_a_habit_is_only_missed_where_the_author_would_have_shown_it(share, missed):
    """No piece has a parenthesis. That says something if every second passage of
    the author has one, and nothing if one in twenty has."""
    corpus = _with_brackets([authored_prose(i, 200) for i in range(40)], share)
    pieces = _with_brackets(_own_pieces(), 0)

    result = _judge(corpus, pieces)

    assert ("parenthetical_rate" in result.converged_dimensions) is missed


@pytest.mark.parametrize("author_varies, verdict", [(True, WARNING), (False, PASS)])
def test_a_shared_progression_is_a_template_only_if_the_author_varies_it(author_varies, verdict):
    """Passages of one or two paragraphs have few progressions to choose from, so
    two thirds alike is no fault where real passages are as alike."""
    shape = "thesis>explanation>takeaway"
    pieces = [piece for piece in _own_pieces() if classify_reasoning_shape(piece) == shape]
    usual = ["thesis", "setup>example", "question>rule"] if author_varies else [shape]
    rng = random.Random(1)
    corpus = [
        [replace(passage, reasoning_shape=rng.choice(usual)) for passage in passages]
        for passages in _yardstick(_corpus(), _own_pieces())
    ]

    result = compare(corpus, pieces)

    assert len(pieces) >= 6 and result.top_rhetorical_signature_share == 1
    assert result.converged_dimensions == []
    assert result.verdict == verdict


def test_a_line_of_hashtags_is_not_prose():
    """As a sentence it would put the same fragment into every post."""
    pieces = _own_pieces()
    posts = [f"{piece}\n\n#Databases #Systems\n#Engineering-Notes" for piece in pieces]

    assert piece_lengths(posts) == piece_lengths(pieces)
    assert _judge(_corpus(), posts) == _judge(_corpus(), pieces)


def test_the_measure_gives_the_same_answer_twice():
    corpus, pieces = _corpus(), _own_pieces()
    assert _judge(corpus, pieces) == _judge(corpus, pieces)


# --- passages ------------------------------------------------------------

def test_a_passage_is_a_run_of_whole_paragraphs_of_about_the_wanted_length():
    text = authored_prose(3, 3000)
    paragraphs = text.split("\n\n")

    passages = cut_passages(text, [150, 200])

    assert len(passages) > 10
    assert len(set(passages)) == len(passages)
    for passage in passages:
        assert passage in text and set(passage.split("\n\n")) <= set(paragraphs)
        assert 112 <= extract_features(passage).words <= 250


def test_a_text_of_the_wanted_length_is_one_passage_and_measured_as_a_document():
    first, second = synthetic_prose(4, paragraphs=3), synthetic_prose(5, paragraphs=2)
    text = f"# A title\n\n{first}\n\n## A part\n\n{second}"
    whole = extract_features(text)

    (found,) = measured_passages([text], [whole.words])
    only = max(found, key=lambda passage: passage.words)

    assert (only.words, only.sentences, only.paragraphs) == (whole.words, whole.sentences, whole.paragraphs)
    assert only.lexical_diversity == whole.lexical_diversity
    assert only.reasoning_shape == classify_reasoning_shape(text) == "thesis>explanation>takeaway"
    assert only.heading_rate == 0


@pytest.mark.parametrize("text", ["", "# Only a title", "Too short.", " ".join(["word"] * 900) + "."])
def test_a_text_without_a_fitting_run_gives_no_passage(text):
    assert cut_passages(text, [200]) == []
    assert measured_passages([text], [200]) == [[]]


# --- the private texts ---------------------------------------------------

def _voice(build_corpus, store_root, **options) -> VoiceStore:
    root = build_corpus(16)
    build_voice("jane", [root], store_root=store_root, deterministic_only=True, **options)
    return VoiceStore("jane", root=store_root)


def _training(store: VoiceStore) -> list[str]:
    return sorted(k for k, r in store.load_sources().items() if r.split == "train")


def test_only_unchanged_training_documents_are_read(build_corpus, store_root, corpus_dir):
    store = _voice(build_corpus, store_root)
    training = _training(store)
    assert 8 < len(training) < 16
    gone, edited, copied = (corpus_dir / name for name in (training[0], training[1], training[3]))
    gone.unlink()
    text = edited.read_text(encoding="utf-8")
    edited.write_text(text.translate(str.maketrans("aeiou", "eioua")), encoding="utf-8")  # as long as before
    os.utime(copied, (1, 1))

    sources = json.loads((store.directory / "sources.json").read_text(encoding="utf-8"))
    sources["sources"][training[2]]["inclusion"] = "exclude"
    (store.directory / "sources.json").write_text(json.dumps(sources), encoding="utf-8")

    texts, left_out = training_texts(store)

    assert len(texts) == len(training) - 3
    assert left_out == {"not found": 1, "changed since the profile was built": 1}
    assert {extract_features(t.text).words for t in texts} <= {
        r.words for k, r in store.load_sources().items() if k in training[3:]
    }


def test_an_untouched_file_counts_as_unchanged_when_its_parser_changed(build_corpus, store_root, monkeypatch):
    """A newer PDF library may read a ligature or a hyphen differently."""
    store = _voice(build_corpus, store_root)
    read = passages_stage.extract

    def newer(path):
        result = read(path)
        return replace(result, text=result.text.replace("harbour", "harbor"))

    monkeypatch.setattr(passages_stage, "extract", newer)

    texts, left_out = training_texts(store)

    assert left_out == {} and len(texts) == len(_training(store))
    assert "harbor" in texts[0].text


def test_a_document_that_is_only_partly_the_authors_is_left_out(build_corpus, store_root, corpus_dir):
    """A profile can hold single paragraphs of a document. The rest is not the author's."""
    selection = {
        str(corpus_dir / f"doc{i:02d}.md"): SelectedSource(paragraphs=frozenset({1, 2}) if i % 2 else None)
        for i in range(16)
    }
    store = _voice(build_corpus, store_root, selection=selection)

    texts, left_out = training_texts(store)

    assert left_out == {"used only in part": sum(int(k[-5:-3]) % 2 for k in _training(store))}
    assert len(texts) == len(_training(store)) - left_out["used only in part"]


def _fails(path):
    raise ValueError(f"cannot parse {path}")


@pytest.mark.parametrize("extract", [_fails, lambda path: ExtractionResult(status=STATUS_UNAVAILABLE)])
def test_a_document_that_cannot_be_read_is_counted_and_not_named(
    build_corpus, store_root, monkeypatch, extract,
):
    """A damaged file, or a PDF on a machine without the PDF library."""
    store = _voice(build_corpus, store_root)
    monkeypatch.setattr(passages_stage, "extract", extract)

    texts, left_out = training_texts(store)

    assert texts == []
    assert left_out == {"not readable": len(_training(store))}


def test_a_private_text_does_not_show_when_it_is_printed(build_corpus, store_root):
    texts, _ = training_texts(_voice(build_corpus, store_root))
    assert "systems" in texts[0].text
    assert "systems" not in repr(texts)


def test_a_document_without_a_passage_keeps_its_place():
    """The caller pairs documents with their contexts by position."""
    short, long = "Too short.", authored_prose(1, 900)
    found = measured_passages([short, long, short], [200])
    assert [bool(passages) for passages in found] == [False, True, False]
    assert all(isinstance(item, DocumentFeatures) for item in found[1])
