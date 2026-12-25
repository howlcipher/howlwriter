#!/usr/bin/env python3
"""Run the mandatory three-arm structural-realization ablation.

The arms differ in exactly one layer:

* medium_only: LinkedIn mode and humanizer rules, no personal voice.
* shared_band: the personal voice rendered as the previous corpus-wide bands.
* per_piece: the same personal voice plus one seeded empirical realization.

Every response is checkpointed immediately. Raw outputs are also written as
individual Markdown files so an interrupted or partially failed run remains
auditable and no successful generation is silently discarded.

The pieces are judged by passages of the voice's training documents that are as
long as they are. Those documents have to be readable: their text is read into
memory, and only numbers about it are stored. `--evaluate` judges a stored run
again and never calls a model.
"""

from __future__ import annotations

import argparse
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import sys
import time
from typing import Any

DOGFOOD_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(DOGFOOD_DIR))
sys.path.insert(0, str(DOGFOOD_DIR.parent / "src"))

from dogfood_structural_variance_runner import PROMPTS  # noqa: E402
from metrics import analyze_stored_arm, generated_texts, readable_training_texts  # noqa: E402

from howlwriter.config.defaults import default_config  # noqa: E402
from howlwriter.domain.document import Document  # noqa: E402
from howlwriter.domain.generation_provenance import redact  # noqa: E402
from howlwriter.domain.modes import WritingMode  # noqa: E402
from howlwriter.humanize.rewriter import (  # noqa: E402
    ModelHumanizerRewriter,
    _load_voice_profile,
)
from howlwriter.integration.howlplane_bridge import (  # noqa: E402
    HowlPlaneWritingBridge,
    set_howlplane_bridge,
)
from howlwriter.voice.corpus.diversity import piece_lengths  # noqa: E402
from howlwriter.voice.corpus.passages import TrainingText, measured_passages  # noqa: E402
from howlwriter.voice.corpus.store import VoiceStore  # noqa: E402
from howlwriter.voice.realization import derive_structural_realization  # noqa: E402

ARMS = ("medium_only", "shared_band", "per_piece")
SCHEMA = "howlwriter.structural_ablation/v1"


def _configure_provider(provider: str) -> None:
    """Bind every arm to the same provider through the same dispatcher."""
    from howlplane.control_plane.role_binding import RoleBinding, RoleBindingRegistry, RoleDispatcher

    registry = RoleBindingRegistry()
    registry.register_binding(
        RoleBinding(domain="writing", role="humanizer", provider=provider)
    )
    set_howlplane_bridge(
        HowlPlaneWritingBridge(
            dispatcher=RoleDispatcher(binding_registry=registry),
            registry=registry,
        )
    )


def _atomic_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(
        json.dumps(payload, indent=2, ensure_ascii=False),
        encoding="utf-8",
    )
    os.replace(temporary, path)


def _raw_path(output_dir: Path, arm: str, prompt_id: str, repeat: int) -> Path:
    return output_dir / "raw" / arm / f"{prompt_id}_r{repeat:02d}.md"


def _write_raw(
    output_dir: Path,
    arm: str,
    prompt_id: str,
    repeat: int,
    output: str,
) -> str:
    path = _raw_path(output_dir, arm, prompt_id, repeat)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(output.rstrip() + "\n", encoding="utf-8")
    return str(path.relative_to(output_dir))


def _generate(
    *,
    arm: str,
    prompt_text: str,
    profile_path: str,
    target_words: int,
    seed: int,
) -> dict[str, Any]:
    config = default_config()
    config.voice_profile = None if arm == "medium_only" else profile_path
    document = Document.parse(
        prompt_text,
        title="structural_ablation_prompt",
        mode=WritingMode.LINKEDIN,
    )

    realization = None
    if arm == "per_piece":
        profile = _load_voice_profile(profile_path)
        if profile is None:
            raise RuntimeError("local voice profile could not be loaded")
        realization = derive_structural_realization(
            profile=profile,
            mode=WritingMode.LINKEDIN,
            target_words=target_words,
            input_text=prompt_text,
            seed=seed,
            freedom="HIGH",
        )

    result = ModelHumanizerRewriter().rewrite(
        document,
        config,
        realization=realization,
    )
    return {
        "output": result.document.text.strip(),
        "provider": result.provider,
        "model": result.model,
        "provider_duration_seconds": result.duration_seconds,
        "structural_realization": (
            realization.to_dict() if realization is not None else None
        ),
    }


def _new_payload(
    *,
    provider: str,
    repeats: int,
    target_words: int,
    seed_base: int,
) -> dict[str, Any]:
    return {
        "schema": SCHEMA,
        "experiment": "Per-Piece Structural Realization A/B/C",
        "started_at": datetime.now(timezone.utc).isoformat(),
        "completed_at": None,
        "total_prompts": len(PROMPTS),
        "repeats": repeats,
        "target_words": target_words,
        "seed_base": seed_base,
        "provider_configuration": {
            "role": "writing:humanizer",
            "provider": provider,
            "same_pipeline_for_all_arms": True,
            "model": "PROVIDER_DID_NOT_REPORT_UNLESS_RECORDED_PER_CALL",
        },
        "voice": "local_profile",
        "corpus_evidence": {},
        "structural_evidence": {},
        "arm_definitions": {
            "medium_only": "mode rules; no personal voice profile",
            "shared_band": "mode rules plus prior corpus-wide shared-band voice",
            "per_piece": "mode rules plus seeded joint empirical structural anchor",
        },
        "generations": {arm: [] for arm in ARMS},
        "analysis": {},
    }


def _record_exists(
    payload: dict[str, Any], arm: str, prompt_id: str, repeat: int
) -> bool:
    return any(
        record.get("id") == prompt_id and record.get("repeat") == repeat
        for record in payload["generations"][arm]
    )


def _evaluate(
    payload: dict[str, Any], texts: list[TrainingText], left_out: dict[str, int]
) -> None:
    """Judge every arm by passages of the corpus that are as long as its pieces.

    The measurements of the passages go into the artifact, so a report can be
    checked from it alone. Numbers are the permitted evidence here: no text, no
    profile name, no path and no source key. An earlier evaluation is kept.
    """
    parts = ("corpus_evidence", "structural_evidence", "analysis", "central_success_test")
    earlier = {part: payload[part] for part in parts if payload.get(part)}
    pieces = [text for arm in ARMS for text in generated_texts(payload["generations"][arm])]
    measured = measured_passages([item.text for item in texts], piece_lengths(pieces))
    payload["corpus_evidence"] = {
        "training_documents": len(texts),
        "left_out": left_out,
        "raw_text_persisted": False,
        "source_identity_persisted": False,
    }
    payload["structural_evidence"] = {
        "documents": [
            {"context": item.context, "passages": [passage.to_dict() for passage in passages]}
            for item, passages in zip(texts, measured)
        ],
    }
    payload["analysis"] = {arm: analyze_stored_arm(payload, arm) for arm in ARMS}
    converged = {
        arm: len(
            payload["analysis"][arm]
            .get("diversity", {})
            .get("converged_dimensions", [])
        )
        for arm in ARMS
    }
    payload["central_success_test"] = {
        "criterion": (
            "per_piece converged_dimensions is strictly lower than both "
            "medium_only and shared_band"
        ),
        "converged_dimensions": converged,
        "passed": (
            converged["per_piece"] < converged["medium_only"]
            and converged["per_piece"] < converged["shared_band"]
        ),
    }
    if earlier.get("analysis") not in (None, payload["analysis"]):
        payload.setdefault("earlier_evaluations", []).append(earlier)


def _print_result(payload: dict[str, Any]) -> None:
    """The verdicts, and per dimension how much the pieces vary compared with real passages."""
    results = [payload["analysis"][arm]["diversity"] for arm in ARMS]
    print(f"{'':36s}" + "".join(f"{arm:>13s}" for arm in ARMS))
    print(f"{'verdict':36s}" + "".join(f"{r['verdict']:>13s}" for r in results))
    print(f"{'converged dimensions':36s}" + "".join(f"{len(r['converged_dimensions']):13d}" for r in results))
    print(f"{'in batches of real passages, at most':36s}" + "".join(
        f"{r['own_converged_dimensions']:13d}" for r in results))
    for rows in zip(*(r["dimensions"] for r in results)):
        cells = [
            ("-" if row["ratio"] is None else f"{row['ratio']:.2f}", "*" if row["converged"] else " ")
            for row in rows
        ]
        print(f"{rows[0]['name']:36s}" + "".join(f"{ratio:>12s}{mark}" for ratio, mark in cells))
    print(
        "Variation of the pieces divided by that of real passages of the same length.\n"
        "* = converged, - = real passages barely vary here either."
    )
    corpus = payload["corpus_evidence"]
    left_out = ", ".join(f"{count} {reason}" for reason, count in corpus["left_out"].items())
    print(f"Training documents read: {corpus['training_documents']}. Left out: {left_out or 'none'}.")


def _validate_resume(
    payload: dict[str, Any],
    *,
    provider: str,
    repeats: int,
    target_words: int,
    seed_base: int,
) -> None:
    expected = {
        "schema": SCHEMA,
        "repeats": repeats,
        "target_words": target_words,
        "seed_base": seed_base,
    }
    for key, value in expected.items():
        if payload.get(key) != value:
            raise ValueError(
                f"cannot resume: stored {key}={payload.get(key)!r}, "
                f"requested {value!r}"
            )
    stored_provider = payload.get("provider_configuration", {}).get("provider")
    if stored_provider != provider:
        raise ValueError(
            f"cannot resume: stored provider={stored_provider!r}, "
            f"requested {provider!r}"
        )


def run(args: argparse.Namespace) -> int:
    output_dir = Path(args.output_dir).expanduser().resolve()
    report_path = output_dir / "per_piece_ablation.json"
    store = VoiceStore(args.voice)
    if not store.exists():
        raise RuntimeError("requested local voice profile does not exist")

    if args.evaluate and not report_path.is_file():
        raise SystemExit(f"no stored run in {output_dir}")
    texts, left_out = readable_training_texts(store)
    if args.evaluate:
        payload = json.loads(report_path.read_text(encoding="utf-8"))
        _evaluate(payload, texts, left_out)
        _atomic_json(report_path, payload)
        _print_result(payload)
        return 0

    profile_path = str(store.directory / "profile.json")
    _configure_provider(args.provider)
    if args.resume and report_path.is_file():
        payload = json.loads(report_path.read_text(encoding="utf-8"))
        _validate_resume(
            payload,
            provider=args.provider,
            repeats=args.repeats,
            target_words=args.target_words,
            seed_base=args.seed_base,
        )
        for arm in ARMS:  # a failed call is a gap, not a result
            payload["generations"][arm] = [r for r in payload["generations"][arm] if r.get("status") != "ERROR"]
    else:
        payload = _new_payload(
            provider=args.provider,
            repeats=args.repeats,
            target_words=args.target_words,
            seed_base=args.seed_base,
        )

    started = time.monotonic()
    total = len(PROMPTS) * args.repeats * len(ARMS)
    completed = sum(len(payload["generations"][arm]) for arm in ARMS)

    for repeat in range(1, args.repeats + 1):
        for prompt_index, item in enumerate(PROMPTS, 1):
            # Rotate order to avoid assigning a provider warm-up/time trend to
            # one arm throughout the campaign.
            offset = (prompt_index + repeat) % len(ARMS)
            ordered_arms = ARMS[offset:] + ARMS[:offset]
            for arm in ordered_arms:
                if _record_exists(payload, arm, item["id"], repeat):
                    continue
                completed += 1
                seed = args.seed_base + repeat * 10_000 + prompt_index
                print(
                    f"[{completed:03d}/{total:03d}] {arm:12s} "
                    f"{item['id']} repeat={repeat}",
                    flush=True,
                )
                call_started = time.monotonic()
                record: dict[str, Any] = {
                    "id": item["id"],
                    "category": item["category"],
                    "prompt": item["sparse_text"],
                    "repeat": repeat,
                    "seed": seed if arm == "per_piece" else None,
                }
                try:
                    generated = _generate(
                        arm=arm,
                        prompt_text=item["sparse_text"],
                        profile_path=profile_path,
                        target_words=args.target_words,
                        seed=seed,
                    )
                    record.update(generated)
                    record["status"] = "OK"
                    record["raw_artifact"] = _write_raw(
                        output_dir,
                        arm,
                        item["id"],
                        repeat,
                        record["output"],
                    )
                except Exception as error:
                    record.update(
                        {
                            "status": "ERROR",
                            "output": "",
                            "error": redact(str(error), mask_paths=True),
                            "structural_realization": None,
                        }
                    )
                    print(f"  ERROR: {record['error']}", flush=True)
                record["wall_duration_seconds"] = round(
                    time.monotonic() - call_started, 3
                )
                payload["generations"][arm].append(record)
                payload["elapsed_seconds"] = round(
                    time.monotonic() - started, 3
                )
                _atomic_json(report_path, payload)

    payload["completed_at"] = datetime.now(timezone.utc).isoformat()
    payload["elapsed_seconds"] = round(time.monotonic() - started, 3)
    _evaluate(payload, texts, left_out)
    _atomic_json(report_path, payload)
    _print_result(payload)
    failures = sum(
        analysis.get("failed", 0) for analysis in payload["analysis"].values()
    )
    print(f"report: {report_path}", flush=True)
    print(f"failures: {failures}", flush=True)
    return 1 if failures else 0


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    default_voice = os.environ.get("HOWLWRITER_REVIEW_VOICE")
    parser.add_argument(
        "--voice",
        default=default_voice,
        required=default_voice is None,
        help=(
            "local voice registry name (or set HOWLWRITER_REVIEW_VOICE); "
            "the name is never written to the benchmark artifact"
        ),
    )
    parser.add_argument("--provider", default="agy")
    parser.add_argument("--repeats", type=int, default=1)
    parser.add_argument("--target-words", type=int, default=200)
    parser.add_argument("--seed-base", type=int, default=20260902)
    parser.add_argument(
        "--output-dir",
        default=str(
            Path("/var/tmp")
            / (
                "howlwriter-per-piece-ablation-"
                + datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
            )
        ),
    )
    parser.add_argument("--resume", action="store_true")
    parser.add_argument(
        "--evaluate",
        action="store_true",
        help="judge the run stored in --output-dir again; calls no model",
    )
    args = parser.parse_args(argv)
    if args.repeats < 1:
        parser.error("--repeats must be at least 1")
    if args.target_words < 1:
        parser.error("--target-words must be positive")
    return args


def main(argv: list[str] | None = None) -> int:
    return run(parse_args(argv))


if __name__ == "__main__":
    raise SystemExit(main())
