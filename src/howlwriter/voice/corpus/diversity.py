"""The check that catches a profile turning into a costume.

The failure mode this exists for is subtle and would otherwise ship. Apply a
personal voice hard enough and every output starts arriving in the same
shape: the same kind of opening, the same paragraph count, the same closing
move, the same three-beat rhythm. Each individual piece reads fine. Together
they read as an impression of a person rather than as that person, who in
real life writes a 90-word note and a 4000-word paper and does not sound
identical in both.

So generated output is measured against the corpus it came from. Real writing
varies by a certain amount across documents; generated writing should vary by
a comparable amount. Substantially less variation means the profile is being
applied as a template, and the fix belongs in the application layer -- not in
compensating with more literal detail, which would make the cloning worse.

The yardstick has to be as long as the pieces. Word repetition, rates and
averages of a text all depend on its length, so whole papers say nothing about
posts of 200 words. For each batch of pieces, many batches of real passages are
drawn instead: one passage per piece, about as long, each from another
document. Their usual variation is what the pieces are held to, and how often
such a batch varies as little as the pieces do says whether the author could
have written them.

This is a heuristic guard, not a metric. It is calibrated to catch obvious
convergence and to stay quiet otherwise.
"""

from __future__ import annotations

from bisect import bisect_right
from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass, field
import math
import random
import re
import statistics

from howlwriter.voice.corpus.features import DocumentFeatures, extract_features

PASS = "PASS"
WARNING = "WARNING"
FAIL = "FAIL"
NOT_EVALUATED = "NOT_EVALUATED"

#: Generated variation below this share of the corpus's own variation on a
#: dimension counts as convergence on that dimension.
CONVERGENCE_RATIO = 0.45

#: A dimension where the corpus itself barely varies cannot show convergence,
#: so it is skipped rather than counted as a false positive.
MIN_CORPUS_VARIATION = 0.08

#: How far the length of a passage may be from that of the piece it stands for.
LENGTH_TOLERANCE = 0.25

#: Batches of passages that are drawn from the corpus, always the same ones.
PASSAGE_BATCHES = 1000

#: Pieces are not blamed for what more than this share of the corpus's own
#: batches show as well. Without this, a habit that one passage in twenty has
#: would be missed in every second batch of real writing too.
MAX_OWN_SHARE = 0.05

#: How many dimensions must converge before the verdict moves.
WARNING_DIMENSIONS = 4
FAIL_DIMENSIONS = 7

#: Documents that must have a passage of the right length.
#:
#: The comparison here is between coefficients of variation, and a CV computed
#: from two documents is noise wearing a number. A thin slice does not merely
#: weaken the check, it inverts it: a two-document professional slice once
#: produced a corpus CV large enough to clear a real parenthetical convergence
#: that the full corpus caught. Eight is a heuristic floor, chosen as the point
#: where a CV starts to mean something rather than from any property of a
#: particular corpus. Below it a context gives way to the global corpus, and
#: with too few documents there as well nothing is said about variation.
MIN_DOCUMENTS = 8

#: Share of outputs that may share a two-word opening before it is a tic.
MAX_SHARED_OPENING_SHARE = 0.35
MAX_SHARED_CLOSING_SHARE = 0.35

#: Minimum outputs needed to say anything about variation at all.
MIN_SAMPLES = 4

_DIMENSIONS = (
    "sentence_length_mean",
    "sentence_length_stdev",
    "paragraph_words_mean",
    "paragraph_words_stdev",
    "paragraph_sentences_mean",
    "paragraph_sentences_stdev",
    "single_sentence_paragraph_rate",
    "short_sentence_rate",
    "long_sentence_rate",
    "lexical_diversity",
    "transition_rate",
    "sentence_initial_conjunction_rate",
    "fragment_rate",
    "parenthetical_rate",
    "contraction_rate",
    "first_person_rate",
    "question_rate",
    "long_word_rate",
)

_WORD = re.compile(r"[A-Za-z][A-Za-z'’-]*")
_SENTENCE = re.compile(r"(?<=[.!?])\s+")
_MARKDOWN_HEADING = re.compile(r"^#{1,6}\s+")
_HASHTAG_LINE = re.compile(r"^(?:#[\w-]+\s*)+$")


@dataclass
class DimensionComparison:
    name: str
    corpus_variation: float = 0.0
    generated_variation: float = 0.0
    #: None where the corpus itself barely varies, so nothing can be compared.
    ratio: float | None = None
    #: Share of the corpus's own batches that vary as little as the pieces.
    own_share: float = 1.0
    converged: bool = False


@dataclass
class DiversityResult:
    verdict: str = NOT_EVALUATED
    dimensions: list[DimensionComparison] = field(default_factory=list)
    repeated_openings: dict[str, int] = field(default_factory=dict)
    repeated_closings: dict[str, int] = field(default_factory=dict)
    rhetorical_signatures: dict[str, int] = field(default_factory=dict)
    top_rhetorical_signature_share: float = 0.0
    opening_classes: dict[str, int] = field(default_factory=dict)
    closing_classes: dict[str, int] = field(default_factory=dict)
    notes: list[str] = field(default_factory=list)
    samples: int = 0
    #: Documents of the corpus that gave passages of the right length.
    documents: int = 0
    #: Dimensions that converge in the corpus's own batches, at most, in 95 of 100.
    own_converged: int = 0

    @property
    def converged_dimensions(self) -> list[str]:
        return [d.name for d in self.dimensions if d.converged]


def _coefficient_of_variation(values: list[float]) -> float:
    """Spread relative to size, so dimensions on different scales compare."""
    usable = [v for v in values if v is not None]
    if len(usable) < 2:
        return 0.0
    mean = math.fsum(usable) / len(usable)
    if abs(mean) < 1e-9:
        return 0.0
    # `statistics` would do this in exact fractions, far too slow for thousands
    # of batches. The rounding keeps equal batches equal in any order.
    return round(math.sqrt(math.fsum((v - mean) ** 2 for v in usable) / len(usable)) / abs(mean), 12)


def _opening_key(text: str) -> str:
    words = _WORD.findall(text.strip())
    return " ".join(w.lower() for w in words[:2]) if len(words) >= 2 else ""


def _closing_key(text: str) -> str:
    sentences = [s for s in _SENTENCE.split(text.strip()) if s.strip()]
    if not sentences:
        return ""
    words = _WORD.findall(sentences[-1])
    return " ".join(w.lower() for w in words[:3]) if len(words) >= 3 else ""


def _repeats(keys: list[str]) -> dict[str, int]:
    counts: dict[str, int] = {}
    for key in keys:
        if key:
            counts[key] = counts.get(key, 0) + 1
    return {key: count for key, count in counts.items() if count > 1}


_FIRST_PERSON_START = re.compile(r"^(I|In my|We|In our|My)\b", re.I)
_TIME_ANECDOTAL_START = re.compile(
    r"^(Last year|A few months ago|Recently|Years ago|In \d{4}|Back when)\b", re.I
)
_PERSONAL_ANECDOTAL_START = re.compile(r"^(When I|The first time I|I remember)\b", re.I)
_CONDITIONAL_START = re.compile(r"^(If|Unless|Whenever|When)\b", re.I)
_CONTEXTUAL_START = re.compile(
    r"^(In\b|Across\b|Under\b|For\b|While\b|As\b|Within\b)", re.I
)
_PROBLEM_START = re.compile(
    r"^(The (?:problem|failure|mistake|risk|trap|myth)|"
    r"(?:Most|Many) .{0,40}\b(?:fail|break|miss|get wrong)\b)",
    re.I,
)
_IMPERATIVE_START = re.compile(
    r"^(?:Start|Stop|Use|Treat|Choose|Build|Keep|Prefer|Avoid|Make|Ask|Cap|"
    r"Set|Limit|Remove|Do|"
    r"Do not|Don't|Never)\b",
    re.I,
)
_LABELLED_CLAIM_START = re.compile(r"^([^:\n]{2,50}):\s+\S")
_FINITE_VERB_IN_LABEL = re.compile(
    r"\b(?:is|are|was|were|be|been|has|have|had|does|do|did|"
    r"improves?|fails?|breaks?|creates?|means?|turns?|makes?)\b",
    re.I,
)


def _body_paragraphs(text: str) -> list[str]:
    """Markdown prose blocks, excluding headings and hashtag-only trailers."""
    body: list[str] = []
    for block in re.split(r"\n\s*\n", text.strip()):
        lines = [
            line.strip()
            for line in block.splitlines()
            if line.strip()
            and not _MARKDOWN_HEADING.match(line.strip())
            and not _HASHTAG_LINE.match(line.strip())
        ]
        if lines:
            body.append(" ".join(lines))
    return body


def _first_sentence(text: str) -> str:
    sentences = [s.strip() for s in _SENTENCE.split(text.strip()) if s.strip()]
    return sentences[0] if sentences else text.strip()


def _is_labelled_claim(text: str) -> bool:
    match = _LABELLED_CLAIM_START.match(text)
    if not match:
        return False
    prefix = match.group(1)
    return (
        len(_WORD.findall(prefix)) <= 6
        and _FINITE_VERB_IN_LABEL.search(prefix) is None
    )


def classify_opening(text: str) -> str:
    """Categorize the first rhetorical move, using only the first sentence."""
    paragraphs = _body_paragraphs(text)
    if not paragraphs:
        return "direct_thesis"
    first_line = _first_sentence(paragraphs[0])
    if first_line.endswith("?"):
        return "question"
    if (
        _TIME_ANECDOTAL_START.search(first_line)
        or _PERSONAL_ANECDOTAL_START.search(first_line)
    ):
        return "anecdotal_entry"
    if _FIRST_PERSON_START.search(first_line):
        return "personal_observation"
    if _CONDITIONAL_START.search(first_line):
        return "conditional_setup"
    if _PROBLEM_START.search(first_line):
        return "problem_statement"
    if _IMPERATIVE_START.search(first_line):
        return "recommendation"
    if _is_labelled_claim(first_line):
        return "labelled_claim"
    if _CONTEXTUAL_START.search(first_line):
        return "contextual_statement"
    return "direct_thesis"


_RECOMMEND_END = re.compile(
    r"(?:^(?:Start|Stop|Use|Treat|Choose|Build|Keep|Prefer|Avoid|Make|Ask|Cap|"
    r"Set|Limit|Remove|"
    r"Do not|Don't)\b|\b(?:should|must|ought to|need to|recommend|"
    r"best approach)\b)",
    re.I,
)
_IMPLICATION_END = re.compile(
    r"\b(which means|the result is|the consequence is|that leaves|"
    r"this leaves|therefore|as a result)\b",
    re.I,
)
_PERSONAL_END = re.compile(r"\b(I think|in my view|for me|my take|I suspect)\b", re.I)
_SUMMARY_END = re.compile(
    r"^(?:In short|Ultimately|In summary|To summarize)\b|"
    r"\b(?:comes down to|boils down to)\b",
    re.I,
)
_QUALIFIED_END = re.compile(
    r"^(?:If|Unless)\b|\b(?:may|might|could|likely|probably)\b", re.I
)


def classify_closing(text: str) -> str:
    """Deterministically categorize the rhetorical ending move of a piece."""
    paragraphs = _body_paragraphs(text)
    sentences = [
        s.strip()
        for s in _SENTENCE.split(paragraphs[-1] if paragraphs else "")
        if s.strip()
    ]
    if not sentences:
        return "declarative_stop"
    last_sentence = sentences[-1].strip()
    if last_sentence.endswith("?"):
        return "question"
    if _SUMMARY_END.search(last_sentence):
        return "summary"
    if _RECOMMEND_END.search(last_sentence):
        return "recommendation"
    if _IMPLICATION_END.search(last_sentence):
        return "implication"
    if _PERSONAL_END.search(last_sentence):
        return "personal_reflection"
    if _QUALIFIED_END.search(last_sentence):
        return "qualified_conclusion"
    return "declarative_stop"


_CAUSAL_MOVE = re.compile(
    r"\b(?:because|since|which means|so that|therefore|this means|"
    r"drives?|leads? to|causes?|happens when|works by|fails when)\b",
    re.I,
)
_RULE_MOVE = re.compile(
    r"\b(?:always|never|the rule|what matters is|comes down to|"
    r"should|must|need to|the better approach)\b",
    re.I,
)
_EXAMPLE_MOVE = re.compile(
    r"^(?:For example|For instance|Consider|Take )\b|"
    r"\b(?:a concrete example|in practice)\b",
    re.I,
)
_CONTRAST_MOVE = re.compile(
    r"^(?:But|Yet|However|Instead|By contrast|The alternative)\b|"
    r"\b(?:rather than|not .{0,50} but)\b",
    re.I,
)
_PROBLEM_MOVE = re.compile(
    r"\b(?:the problem|the failure|breaks? down|goes wrong|risk is|"
    r"failure mode|cost is)\b",
    re.I,
)


def classify_reasoning_moves(text: str) -> list[str]:
    """Return semantic paragraph roles before repetition is collapsed."""
    paragraphs = _body_paragraphs(text)
    moves: list[str] = []
    for index, paragraph in enumerate(paragraphs):
        is_first = index == 0
        is_last = index == len(paragraphs) - 1
        if is_first:
            opening = classify_opening(paragraph)
            if opening == "question":
                move = "question"
            elif opening in ("personal_observation", "anecdotal_entry"):
                move = "experience"
            elif opening in ("conditional_setup", "contextual_statement"):
                move = "setup"
            elif opening == "problem_statement" or _PROBLEM_MOVE.search(paragraph):
                move = "problem"
            elif opening == "recommendation":
                move = "recommendation"
            else:
                move = "thesis"
        elif is_last:
            closing = classify_closing(paragraph)
            if closing == "question":
                move = "question"
            elif closing == "recommendation" or _RULE_MOVE.search(paragraph):
                move = "recommendation"
            elif closing == "personal_reflection":
                move = "reflection"
            elif closing in ("implication", "qualified_conclusion"):
                move = "implication"
            else:
                move = "takeaway"
        elif _EXAMPLE_MOVE.search(paragraph):
            move = "example"
        elif _RULE_MOVE.search(paragraph):
            move = "recommendation"
        elif _CAUSAL_MOVE.search(paragraph):
            move = "mechanism"
        elif _CONTRAST_MOVE.search(paragraph):
            move = "contrast"
        elif _PROBLEM_MOVE.search(paragraph):
            move = "problem"
        else:
            move = "explanation"
        moves.append(move)
    return moves or ["thesis"]


def classify_reasoning_shape(text: str) -> str:
    """Describe rhetorical progression independent of paragraph count.

    Consecutive paragraphs doing the same job collapse to one move. That keeps
    a claim followed by two explanation blocks in the same class as a claim
    followed by three; otherwise paragraph-count variance would masquerade as
    reasoning diversity.
    """
    collapsed: list[str] = []
    for move in classify_reasoning_moves(text):
        if not collapsed or collapsed[-1] != move:
            collapsed.append(move)
    return ">".join(collapsed)


def _without_hashtags(text: str) -> str:
    """A line of hashtags is not prose. As a sentence it puts the same fragment into every post."""
    return "\n".join(line for line in text.splitlines() if not _HASHTAG_LINE.match(line.strip()))


def piece_lengths(generated_texts: list[str]) -> list[int]:
    """Words of prose per piece: the lengths that passages of the corpus need."""
    return [words for text in generated_texts if (words := extract_features(_without_hashtags(text)).words)]


def _batches(
    corpus: Sequence[DocumentFeatures | Sequence[DocumentFeatures]], lengths: list[int],
) -> tuple[int, list[list[DocumentFeatures]]]:
    """Draw batches of real passages: one per piece, about as long, each from another document."""
    fitting = []
    for document in corpus:
        passages = [document] if isinstance(document, DocumentFeatures) else document
        fits = [
            [p for p in passages if abs(p.words - length) <= LENGTH_TOLERANCE * length]
            for length in lengths
        ]
        if any(fits):
            fitting.append(fits)
    if len(fitting) < MIN_DOCUMENTS:
        return len(fitting), []
    rng = random.Random(0)
    batches = []
    for _ in range(PASSAGE_BATCHES):
        free, batch = list(fitting), []
        for piece in rng.sample(range(len(lengths)), len(lengths)):
            choice = [index for index, fits in enumerate(free) if fits[piece]]
            if choice:
                batch.append(rng.choice(free.pop(rng.choice(choice))[piece]))
        batches.append(batch)
    return len(fitting), batches


def _variation(features: list[DocumentFeatures], name: str) -> float:
    return _coefficient_of_variation([float(getattr(f, name, 0.0) or 0.0) for f in features])


def _compare_dimensions(
    result: DiversityResult, generated: list[DocumentFeatures], batches: list[list[DocumentFeatures]],
) -> None:
    own_converged = [0] * len(batches)
    for name in _DIMENSIONS:
        own = [_variation(batch, name) for batch in batches]
        ordered, usual = sorted(own), statistics.median(own)

        def share(variation: float) -> float:
            return bisect_right(ordered, variation) / len(ordered)

        def converged(variation: float) -> bool:
            # Where the corpus barely varies either, there is nothing to
            # converge away from.
            return (
                usual >= MIN_CORPUS_VARIATION
                and variation / usual < CONVERGENCE_RATIO
                and share(variation) <= MAX_OWN_SHARE
            )

        variation = _variation(generated, name)
        result.dimensions.append(DimensionComparison(
            name=name,
            corpus_variation=round(usual, 3),
            generated_variation=round(variation, 3),
            ratio=round(variation / usual, 3) if usual >= MIN_CORPUS_VARIATION else None,
            own_share=round(share(variation), 3),
            converged=converged(variation),
        ))
        for index, value in enumerate(own):
            own_converged[index] += converged(value)
    result.own_converged = sorted(own_converged)[int(0.95 * (len(own_converged) - 1))]


def _top_share(shapes: list[str]) -> float:
    return max(Counter(shapes).values(), default=0) / max(1, len(shapes))


def compare(
    corpus_features: Sequence[DocumentFeatures | Sequence[DocumentFeatures]],
    generated_texts: list[str],
    *,
    context_corpus_features: Sequence[DocumentFeatures | Sequence[DocumentFeatures]] | None = None,
) -> DiversityResult:
    """Compare the variation between generated pieces with that between real passages.

    `corpus_features` holds one entry per TRAINING document: the measurements
    of its passages (`passages.measured_passages`), or a single vector for a
    document that is compared as a whole. Only what is about as long as a
    generated piece is used.

    `context_corpus_features`, when supplied, narrows the yardstick to one
    register. It is only honoured once it has enough documents; see
    `MIN_DOCUMENTS` for why a small slice is worse than no slice at all.
    """
    result = DiversityResult(samples=len(generated_texts))
    generated_texts = [_without_hashtags(text) for text in generated_texts]
    generated = [f for f in map(extract_features, generated_texts) if f.words > 0 and f.sentences > 0]
    if len(generated) < MIN_SAMPLES:
        result.notes.append(
            f"needs at least {MIN_SAMPLES} generated outputs with measurable text; "
            f"got {len(generated)} of {len(generated_texts)}"
        )
        return result

    lengths = [f.words for f in generated]
    batches: list[list[DocumentFeatures]] = []
    source = corpus_features
    if context_corpus_features:
        source = context_corpus_features
        result.documents, batches = _batches(source, lengths)
        if not batches:
            result.notes.append(
                f"context slice held only {result.documents} usable document(s), "
                f"below the {MIN_DOCUMENTS} needed for a meaningful "
                "variation baseline; compared against the full corpus instead"
            )
    if not batches:
        source = corpus_features
        result.documents, batches = _batches(source, lengths)
    if batches:
        _compare_dimensions(result, generated, batches)
        result.notes.append(
            "compared with passages of about the same length from "
            f"{result.documents} of {len(source)} corpus documents"
        )
    else:
        result.notes.append(
            f"only {result.documents} of {len(source)} corpus documents have a passage of "
            f"about the same length as the outputs, below the {MIN_DOCUMENTS} needed; "
            "variation was not compared"
        )

    # Check paragraph count convergence across the batch
    corpus_p_cv = statistics.median(_variation(b, "paragraphs") for b in batches) if batches else 0.0
    gen_p_cv = _variation(generated, "paragraphs")
    paragraph_count_converged = corpus_p_cv >= 0.15 and gen_p_cv < 0.05

    result.repeated_openings = _repeats([_opening_key(t) for t in generated_texts])
    result.repeated_closings = _repeats([_closing_key(t) for t in generated_texts])

    # Compute opening & closing category distributions
    op_classes: dict[str, int] = {}
    cl_classes: dict[str, int] = {}
    signatures: dict[str, int] = {}
    for text in generated_texts:
        oc = classify_opening(text)
        cc = classify_closing(text)
        sig = classify_reasoning_shape(text)
        op_classes[oc] = op_classes.get(oc, 0) + 1
        cl_classes[cc] = cl_classes.get(cc, 0) + 1
        signatures[sig] = signatures.get(sig, 0) + 1

    result.opening_classes = op_classes
    result.closing_classes = cl_classes
    result.rhetorical_signatures = signatures
    top_sig_count = max(signatures.values(), default=0)
    result.top_rhetorical_signature_share = round(top_sig_count / max(1, len(generated_texts)), 4)

    converged = result.converged_dimensions
    total = len(generated_texts)
    worst_opening = max(result.repeated_openings.values(), default=0)
    worst_closing = max(result.repeated_closings.values(), default=0)
    opening_share = worst_opening / total
    closing_share = worst_closing / total
    # Pieces of one or two paragraphs have few progressions to choose from, so
    # real passages can share one as well. Where they do, it is no template.
    own_shapes = [[p.reasoning_shape for p in b if getattr(p, "reasoning_shape", "")] for b in batches]
    own_shares = [_top_share(shapes) for shapes in own_shapes if shapes]
    as_alike = sum(share >= top_sig_count / total for share in own_shares) / max(1, len(own_shares))
    rhetorical_converged = (
        total >= 6 and result.top_rhetorical_signature_share > 0.65 and as_alike <= MAX_OWN_SHARE
    )

    if converged:
        result.notes.append(
            "generated output varies much less than the corpus on: " + ", ".join(converged)
        )
    if paragraph_count_converged:
        result.notes.append(
            f"generated outputs collapsed to uniform paragraph count "
            f"(variation {gen_p_cv:.2f} vs corpus {corpus_p_cv:.2f})"
        )
    if opening_share > MAX_SHARED_OPENING_SHARE:
        result.notes.append(
            f"{worst_opening} of {total} outputs share the same two-word opening"
        )
    if closing_share > MAX_SHARED_CLOSING_SHARE:
        result.notes.append(
            f"{worst_closing} of {total} outputs end the same way"
        )
    if rhetorical_converged:
        top_sig = max(signatures.items(), key=lambda kv: kv[1])[0]
        result.notes.append(
            f"{top_sig_count} of {total} outputs share the exact same rhetorical "
            f"progression ({result.top_rhetorical_signature_share:.0%}): {top_sig}"
        )

    tic_failure = (
        opening_share > MAX_SHARED_OPENING_SHARE
        or closing_share > MAX_SHARED_CLOSING_SHARE
        or paragraph_count_converged
        or rhetorical_converged
    )

    if len(converged) >= FAIL_DIMENSIONS or (len(converged) >= WARNING_DIMENSIONS and tic_failure):
        result.verdict = FAIL
    elif len(converged) >= WARNING_DIMENSIONS or tic_failure:
        result.verdict = WARNING
    elif result.dimensions:
        result.verdict = PASS
        result.notes.append(
            "generated output varies comparably to the corpus across every dimension checked"
        )
    return result
