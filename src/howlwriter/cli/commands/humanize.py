"""`howlwriter humanize <file>` -- real model-backed humanization through HowlPlane,
or deterministic analysis and safe-word substitutions when opted in."""

from __future__ import annotations

import argparse
from pathlib import Path
import time

from howlwriter.academic.length import count_body_words
from howlwriter.config.loader import ConfigLoader
from howlwriter.diagnostic.run_record import (
    RunRecord,
    classify_failure,
    compute_sha256,
    generate_run_id,
)
from howlwriter.domain.document import Document
from howlwriter.domain.genres import is_short_form_academic
from howlwriter.domain.io import atomic_write_text
from howlwriter.domain.modes import parse_mode
from howlwriter.domain.report import WritingReport
from howlwriter.humanize.detector import detect
from howlwriter.humanize.rewriter import ModelHumanizerRewriter, SafeRewriter
from howlwriter.integration.howlplane_bridge import get_howlplane_bridge
from howlwriter.integration.model_role import WritingRole
from howlwriter.linting.engine import LintEngine
from howlwriter.linting.rules import AI_STYLE_BANNED_WORD
from howlwriter.review.meaning import (
    MeaningPreservationReviewer,
    RealModelMeaningReviewer,
    findings_to_check,
)
from howlwriter.voice.selection import add_selection_arguments, apply_selection
from howlwriter.voice.selection import require_loaded


def _nonempty(value: str) -> str:
    if not value.strip():
        raise argparse.ArgumentTypeError("the instruction is empty")
    return value.strip()


def add_instruction_argument(parser: argparse.ArgumentParser) -> None:
    parser.add_argument(
        "--instruction",
        type=_nonempty,
        default=None,
        metavar="TEXT",
        help="What to change, such as 'shorten to 90 words, active voice'. Without it only wording "
        "that sounds generated is changed. Facts stay as they are in both cases.",
    )


def add_subparser(
    subparsers: argparse._SubParsersAction,
) -> argparse.ArgumentParser:
    parser = subparsers.add_parser(
        "humanize",
        help="Humanize AI-style prose via HowlPlane model execution or deterministic analysis.",
    )
    parser.add_argument("path", help="Path to markdown document to humanize.")
    add_instruction_argument(parser)
    parser.add_argument(
        "--config", dest="project_config_path", default=None,
        help="Path to project configuration YAML/TOML.",
    )
    parser.add_argument(
        "--mode",
        default=None,
        help="Writing mode (linkedin, academic, technical, casual, ...).",
    )
    parser.add_argument(
        "--voice",
        default=None,
        help="Name of a personal voice built with `howlwriter voice build`.",
    )
    parser.add_argument(
        "--voice-profile",
        dest="voice_profile",
        default=None,
        help="Path to a VoiceProfile JSON, or an author label.",
    )
    add_selection_arguments(parser)
    parser.add_argument(
        "--voice-examples",
        choices=("auto", "on", "off"),
        default=None,
        help="Show the model short passages of your own writing as style examples: auto = local "
        "models only (default), on = also remote models (sends those passages), off = never.",
    )
    parser.add_argument(
        "--deterministic",
        action="store_true",
        help="Run in deterministic-only mode without invoking models.",
    )
    parser.add_argument(
        "--safe-only",
        action="store_true",
        help="Alias for --deterministic.",
    )
    parser.add_argument(
        "--apply",
        action="store_true",
        help="Apply configured safe-word substitutions in deterministic mode.",
    )
    parser.add_argument(
        "--out",
        default=None,
        help="Write transformed text to this file (default: <path>.humanized.md in model mode).",
    )
    parser.add_argument(
        "--seed",
        type=int,
        default=None,
        help="Optional seed for deterministic structural realization selection.",
    )
    parser.set_defaults(handler=run)
    return parser


def run(args: argparse.Namespace) -> int:
    if args.instruction and (args.deterministic or args.safe_only):
        raise ValueError("--instruction needs a model and cannot be combined with --deterministic")
    mode = parse_mode(args.mode)
    short_form = is_short_form_academic(args.mode)
    config = ConfigLoader().load(
        mode=mode, project_config_path=args.project_config_path
    )
    if getattr(args, "voice_examples", None):
        config.voice_examples = args.voice_examples
    apply_selection(
        config,
        voice=getattr(args, "voice", None),
        voice_profile=args.voice_profile,
        spec_value=config.voice_profile,
        spec_source="config",
        identity=getattr(args, "identity", None),
        auto_voice=getattr(args, "auto_voice", False),
        allow_generic=getattr(args, "allow_generic", False),
        mode=mode.value if mode else None,
    )

    source_text = Path(args.path).read_bytes().decode("utf-8")
    text = source_text.replace("\r\n", "\n").replace("\r", "\n")
    document = Document.parse(text, title=Path(args.path).stem, mode=mode)

    lint_before = LintEngine().run(document, config)
    findings = detect(document, config)

    # Ask now (on a terminal) which model to use; "continue without a model"
    # takes the rule-based path below instead of stopping.
    if not (args.deterministic or args.safe_only):
        bridge = get_howlplane_bridge()
        if not bridge.is_role_configured(WritingRole.HUMANIZER) and bridge.no_model:
            if args.instruction:
                raise ValueError("--instruction needs a model")
            print("Continuing without a model: rule-based humanization only.")
            args.deterministic = True

    # 1. Deterministic-only path
    if args.deterministic or args.safe_only:
        if args.apply:
            config.apply_safe_rewrites = True

        for finding in findings:
            location = (
                "document"
                if finding.paragraph_index is None
                else f"paragraph {finding.paragraph_index}"
            )
            print(f"{finding.rule_code} ({location}): {finding.message}")
        if not findings:
            print("No humanization findings.")

        result = SafeRewriter().rewrite(document, config)
        for change in result.changes:
            print(f"applied: {change.description}")

        if args.out:
            atomic_write_text(args.out, result.document.text)
            print(f"Wrote {args.out}")
        return 0

    # 2. Real model-backed path via HowlPlane
    start_time = time.time()
    active_run_id = generate_run_id()
    input_sha256 = compute_sha256(document.text)
    input_chars = len(document.text)

    print("Running deterministic analysis...")
    print(
        f"  Detected {len(findings)} humanization patterns, "
        f"{len(lint_before)} lint matches."
    )

    humanizer_provider: str | None = None
    realization = None
    if config.voice_profile:
        from howlwriter.humanize.rewriter import _load_voice_profile
        from howlwriter.voice.realization import derive_structural_realization

        profile = _load_voice_profile(config.voice_profile)
        require_loaded(config, profile)
        if profile is not None:
            input_words = count_body_words(text, short_form=short_form)
            realization = derive_structural_realization(
                profile=profile,
                mode=mode,
                target_words=input_words,
                input_text=document.text,
                seed=args.seed,
                freedom="MINIMAL" if input_words > 100 else "HIGH",
            )

    try:
        # ModelHumanizerRewriter will raise ModelRoleNotConfiguredError if unconfigured
        print("Invoking HUMANIZER role via HowlPlane...")
        humanize_res = ModelHumanizerRewriter().rewrite(
            document,
            config,
            cwd=Path(args.path).parent,
            run_id=active_run_id,
            realization=realization,
            instruction=args.instruction,
        )
        transformed_doc = humanize_res.document
        output_text = humanize_res.replacement_text if humanize_res.replacement_text is not None else source_text
        humanizer_provider = humanize_res.provider

        lint_after = LintEngine().run(transformed_doc, config)
        meaning_res = MeaningPreservationReviewer().compare(
            document, transformed_doc
        )

        bridge = get_howlplane_bridge()
        semantic_res = None
        meaning_reviewer_provider = None
        reviewer_independence = "NOT_REVIEWED"

        if bridge.is_role_configured(WritingRole.FINAL_REVIEWER):
            print("Invoking MEANING_REVIEWER role via HowlPlane...")
            semantic_res = RealModelMeaningReviewer().compare(
                document,
                transformed_doc,
                humanizer_provider=humanize_res.provider,
                cwd=Path(args.path).parent,
                run_id=active_run_id,
                instruction=args.instruction,
            )
            meaning_reviewer_provider = semantic_res.provider
            reviewer_independence = semantic_res.independence_status

        banned_word_count = sum(
            1 for m in lint_after if m.rule_code == AI_STYLE_BANNED_WORD
        )
        ai_style_count = len(lint_after) - banned_word_count

        if semantic_res is not None and semantic_res.verdict == "FAIL":
            status = "NEEDS_REVIEW"
        elif (
            meaning_res.status != "PASS"
            or (
                semantic_res is not None
                and semantic_res.verdict == "PASS_WITH_WARNINGS"
            )
            or (humanizer_provider is not None and banned_word_count > 0)
        ):
            status = "NEEDS_REVIEW"
        else:
            status = "READY"

        total_duration = round(time.time() - start_time, 2)
        report = WritingReport(
            status=status,
            run_id=active_run_id,
            mode=str(document.mode.value) if document.mode else None,
            humanizer_provider=humanize_res.provider,
            meaning_reviewer_provider=meaning_reviewer_provider,
            reviewer_independence=reviewer_independence,
            lint_before_count=len(lint_before),
            lint_after_count=len(lint_after),
            banned_words=banned_word_count,
            ai_style_warnings=ai_style_count,
            meaning_preservation=meaning_res.status,
            semantic_meaning_status=(
                semantic_res.verdict if semantic_res else None
            ),
            meaning_findings=findings_to_check(meaning_res, semantic_res),
            humanizer_duration_seconds=humanize_res.duration_seconds,
            meaning_reviewer_duration_seconds=(
                semantic_res.duration_seconds if semantic_res else None
            ),
            total_duration_seconds=total_duration,
            changes=list(humanize_res.changes),
            change_count=len(humanize_res.changes),
            actual_body_words=count_body_words(output_text, short_form=short_form),
            warnings=list(humanize_res.warnings),
        )
        from howlwriter.evaluation.personal import attach_voice_match

        attach_voice_match(report, config.voice_profile, transformed_doc.text)

        out_path = (
            Path(args.out)
            if args.out
            else Path(args.path).with_suffix(".humanized.md")
        )
        atomic_write_text(out_path, output_text)
        print(f"Wrote {out_path}")
        print()
        print(report.render_text())

        record = RunRecord(
            run_id=active_run_id,
            command="humanize",
            writing_mode=str(document.mode.value) if document.mode else None,
            success=True,
            status=status,
            humanizer_provider=humanize_res.provider,
            humanizer_model=humanize_res.model,
            meaning_reviewer_provider=meaning_reviewer_provider,
            meaning_reviewer_model=(
                semantic_res.model if semantic_res else None
            ),
            reviewer_independence=reviewer_independence,
            lint_before_count=len(lint_before),
            lint_after_count=len(lint_after),
            banned_words=banned_word_count,
            ai_style_warnings=ai_style_count,
            meaning_preservation=meaning_res.status,
            semantic_meaning_status=(
                semantic_res.verdict if semantic_res else None
            ),
            changes_count=len(humanize_res.changes),
            humanizer_duration_seconds=humanize_res.duration_seconds,
            meaning_reviewer_duration_seconds=(
                semantic_res.duration_seconds if semantic_res else None
            ),
            total_duration_seconds=total_duration,
            input_path=str(args.path),
            input_chars=input_chars,
            input_sha256=input_sha256,
            output_path=str(out_path),
            output_chars=len(output_text),
            output_sha256=compute_sha256(output_text),
            exit_code=0,
        )
        try:
            record.save()
        except Exception:
            pass
        return 0
    except Exception as exc:
        total_duration = round(time.time() - start_time, 2)
        try:
            failure_record = RunRecord(
                run_id=active_run_id,
                command="humanize",
                writing_mode=str(document.mode.value) if document.mode else None,
                success=False,
                status="BLOCKED",
                humanizer_provider=humanizer_provider,
                failure_category=classify_failure(exc),
                error_message=str(exc),
                total_duration_seconds=total_duration,
                input_path=str(args.path),
                input_chars=input_chars,
                input_sha256=input_sha256,
                exit_code=1,
            )
            failure_record.save()
        except Exception:
            pass
        raise
