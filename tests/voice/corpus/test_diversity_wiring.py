"""The diversity checker has to actually run, and has to stay honest when it does.

Two failures this guards against, and the first is the one that was real.

The checker was fully implemented, fully tested, and invoked from no live code
path: `build.py` recorded NOT_EVALUATED unconditionally because no generated
text exists at corpus-build time, and nothing else called it. A verdict engine
nothing calls cannot catch a regression. The benchmark path now calls it, and
these tests hold that call in place.

The second is the audit's original finding: a FAIL must not be presentable as a
pass, a WARNING must not silently become a PASS, and a NOT_EVALUATED must
survive as itself rather than being rounded up to a result the sample never
supported.
"""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

from howlwriter.voice.corpus import diversity
from howlwriter.voice.corpus.diversity import (
    FAIL,
    NOT_EVALUATED,
    PASS,
    WARNING,
    compare,
)
from howlwriter.voice.corpus.features import extract_features
from howlwriter.voice.corpus.passages import TrainingText

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "dogfood"))

from tests.voice.corpus.conftest import authored_prose, synthetic_prose  # noqa: E402


def _corpus(count: int = 12):
    return [extract_features(synthetic_prose(i, paragraphs=6)) for i in range(count)]


def test_the_benchmark_metrics_module_actually_invokes_the_checker():
    """The regression that mattered: a verdict engine nothing called."""
    from metrics import analyze_batch

    corpus = _corpus()
    generated = [synthetic_prose(200 + i, paragraphs=6) for i in range(8)]

    result = analyze_batch(generated, corpus_features=corpus)

    assert "diversity" in result
    assert result["diversity"]["verdict"] in (PASS, WARNING, FAIL, NOT_EVALUATED)
    # The dimensions travel with the verdict so it can be re-checked rather
    # than taken on trust.
    assert result["diversity"]["dimensions"]
    assert all(
        {"name", "ratio", "converged"} <= set(d) for d in result["diversity"]["dimensions"]
    )


def test_a_batch_that_barely_varies_fails_rather_than_passing():
    corpus = _corpus()
    identical = ["The same sentence structure repeated exactly here."] * 10
    result = compare(corpus, identical)

    assert result.verdict in (FAIL, WARNING, NOT_EVALUATED)
    assert result.verdict != PASS


def test_a_large_length_mismatch_yields_not_evaluated_rather_than_a_pass():
    """Comparing 900-word papers against 30-word posts measures length."""
    corpus = [extract_features(synthetic_prose(i, paragraphs=14)) for i in range(12)]
    short = [
        f"A short post number {i}. It says one thing and stops there quickly."
        for i in range(10)
    ]
    result = compare(corpus, short)

    assert result.verdict != PASS
    if result.verdict == NOT_EVALUATED:
        assert any("length" in note.lower() for note in result.notes)


def test_a_verdict_is_never_upgraded_by_the_serializer():
    """The metrics layer reports the checker's verdict, not a friendlier one."""
    from metrics import diversity_verdict

    corpus = _corpus()
    identical = ["Exactly the same words, every single time, without variation."] * 10

    direct = compare(corpus, identical)
    serialized = diversity_verdict(corpus, identical)

    assert serialized["verdict"] == direct.verdict
    assert serialized["converged_dimensions"] == list(direct.converged_dimensions)


def test_notes_survive_serialization_so_a_weakened_verdict_explains_itself():
    corpus = [extract_features(synthetic_prose(i, paragraphs=14)) for i in range(12)]
    short = [f"Tiny post {i}." for i in range(10)]

    from metrics import diversity_verdict

    payload = diversity_verdict(corpus, short)
    assert payload["notes"], "a weakened or withheld verdict must say why"


def test_the_build_records_not_evaluated_because_no_generated_text_exists_yet():
    """Honest at build time, and it must stay honest rather than defaulting to PASS."""
    import inspect

    from howlwriter.voice.corpus import build

    source = inspect.getsource(build)
    assert "diversity=diversity_stage.NOT_EVALUATED" in source
    assert "diversity=diversity_stage.PASS" not in source


@pytest.fixture
def ablation(monkeypatch, tmp_path):
    """The three-arm benchmark with a made-up corpus and a model that only counts its calls."""
    import per_piece_ablation_runner as runner

    texts = [TrainingText("professional" if i < 3 else "academic", authored_prose(i, 700)) for i in range(12)]
    pieces = iter(range(10_000))
    state = SimpleNamespace(
        calls=[], quota=1000, texts=texts, runner=runner, prompts=runner.PROMPTS,
        path=tmp_path / "per_piece_ablation.json",
    )

    def generate(**call):
        state.calls.append((call["arm"], call["prompt_text"]))
        if len(state.calls) > state.quota:
            raise RuntimeError("quota used up")
        output = authored_prose(5000 + next(pieces), 170) + "\n\n#Harbour #Tides"
        chosen = {"reproducible": True, "model_generation_deterministic": False}
        return {"output": output, "structural_realization": chosen if call["arm"] == "per_piece" else None}

    store = SimpleNamespace(exists=lambda: True, directory=tmp_path)
    monkeypatch.setattr(runner, "PROMPTS", runner.PROMPTS[:8])
    monkeypatch.setattr(runner, "VoiceStore", lambda name: store)
    monkeypatch.setattr(runner, "readable_training_texts", lambda store: (texts, {"not found": 2}))
    monkeypatch.setattr(runner, "_configure_provider", lambda provider: None)
    monkeypatch.setattr(runner, "_generate", generate)

    def run(*options):
        state.calls.clear()
        return runner.main(["--voice", "jane", "--provider", "fake", "--output-dir", str(tmp_path), *options])

    state.run = run
    state.stored = lambda: json.loads(state.path.read_text(encoding="utf-8"))
    return state


def test_the_ablation_is_judged_by_passages_and_stores_only_numbers_about_them(ablation, monkeypatch):
    from metrics import analyze_stored_arm

    judged = []
    monkeypatch.setattr(diversity, "compare", lambda corpus, *args, **options: (
        judged.append(corpus), compare(corpus, *args, **options))[1])

    assert ablation.run() == 0
    payload = ablation.stored()

    assert all(passage.reasoning_shape for corpus in judged for passages in corpus for passage in passages)
    assert len(judged) == 3

    assert payload["voice"] == "local_profile"
    assert payload["corpus_evidence"]["training_documents"] == 12
    assert payload["corpus_evidence"]["left_out"] == {"not found": 2}
    for arm in ablation.runner.ARMS:
        assert payload["analysis"][arm]["diversity"]["corpus_documents"] == 12
        # Three professional documents are too few to stand in for all twelve.
        assert "context slice held only 3 usable" in payload["analysis"][arm]["diversity"]["notes"][0]
        assert len(payload["analysis"][arm]["diversity"]["dimensions"]) == 18
        # A report can be checked from the artifact, without the private texts.
        assert analyze_stored_arm(payload, arm) == payload["analysis"][arm]
    evidence = json.dumps(payload["structural_evidence"])
    assert not set(re.findall(r"[a-z]{6,}", evidence)) & {
        word for item in ablation.texts for word in re.findall(r"[a-z]{6,}", item.text)
    }
    assert "jane" not in json.dumps(payload) and str(ablation.path.parent) not in json.dumps(payload)


def test_a_stored_run_is_judged_again_without_a_model(ablation, capsys):
    assert ablation.run() == 0
    before = ablation.stored()
    ablation.texts[:] = [TrainingText("academic", authored_prose(100 + i, 900)) for i in range(20)]

    assert ablation.run("--evaluate") == 0

    after = ablation.stored()
    assert ablation.calls == []
    assert after["generations"] == before["generations"]
    assert after["corpus_evidence"]["training_documents"] == 20
    assert [e["analysis"] for e in after["earlier_evaluations"]] == [before["analysis"]]
    shown = capsys.readouterr().out
    assert "converged dimensions" in shown and "lexical_diversity" in shown
    assert shown.endswith("Training documents read: 20. Left out: 2 not found.\n")

    assert ablation.run("--evaluate") == 0
    assert ablation.stored() == after, "judging it again without a change adds nothing"


def test_a_complete_run_passes_the_check_of_its_report_and_a_changed_figure_does_not(
    ablation, monkeypatch, capsys,
):
    """A tuple that became a list in the file once made the check fail for a sound run."""
    import report
    import verify_report

    monkeypatch.setattr(ablation.runner, "PROMPTS", ablation.prompts)
    monkeypatch.setattr(report, "RESULTS_DIR", ablation.path.parent)
    monkeypatch.setattr(verify_report, "RESULTS", ablation.path.parent)
    assert ablation.run() == 0

    assert verify_report.main() == 0, capsys.readouterr().out
    report.report_per_piece_ablation()
    assert "Batches of the corpus's own passages: at most" in capsys.readouterr().out

    changed = ablation.stored()
    changed["analysis"]["per_piece"]["diversity"]["corpus_documents"] += 1
    ablation.path.write_text(json.dumps(changed), encoding="utf-8")
    assert verify_report.main() == 1
    assert "1 report claim(s) no longer hold" in capsys.readouterr().out


def test_a_folder_without_a_stored_run_is_named(ablation):
    with pytest.raises(SystemExit, match="no stored run in"):
        ablation.run("--evaluate")


def test_a_stored_run_without_passages_says_how_to_judge_it(ablation):
    from metrics import analyze_stored_arm

    assert ablation.run() == 0
    old = ablation.stored()
    old["structural_evidence"] = {"training_feature_vectors": [], "professional_feature_vectors": []}

    with pytest.raises(ValueError, match="--evaluate"):
        analyze_stored_arm(old, "per_piece")


def test_no_model_is_called_when_the_corpus_cannot_be_read(ablation, monkeypatch):
    """Sixty calls would be spent on pieces that nothing can judge."""
    import metrics

    monkeypatch.setattr(metrics, "training_texts", lambda store: (ablation.texts[:7], {"not found": 13}))
    monkeypatch.setattr(ablation.runner, "readable_training_texts", metrics.readable_training_texts)

    with pytest.raises(SystemExit, match=r"7 of 20 training documents .*13 not found.*Connect the drive"):
        ablation.run()

    assert ablation.calls == [] and not ablation.path.exists()


def test_ablation_runner_requires_voice_name_instead_of_committing_personal_default(
    monkeypatch,
):
    from per_piece_ablation_runner import parse_args

    monkeypatch.delenv("HOWLWRITER_REVIEW_VOICE", raising=False)
    with pytest.raises(SystemExit):
        parse_args([])


def test_a_resumed_benchmark_tries_failed_calls_again(ablation):
    """A used-up quota fails every later call. Those are gaps, not results."""
    total = len(ablation.runner.PROMPTS) * len(ablation.runner.ARMS)
    ablation.quota = 7

    assert ablation.run() == 1
    answered, ablation.quota = ablation.calls[:7], 1000
    assert ablation.run("--resume") == 0

    assert len(ablation.calls) == total - 7 and not set(ablation.calls) & set(answered)
    assert ablation.run("--resume") == 0
    assert ablation.calls == []
