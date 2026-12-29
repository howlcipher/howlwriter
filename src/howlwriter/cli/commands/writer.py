"""`howlwriter writer <prompt>` -- draft prose from an idea, notes, or assignment topic.

An academic text, or one with sources, is drafted under the academic contract. Any other
text is drafted like an outline that consists of its topic, with the rules of its kind.
"""

from __future__ import annotations

import argparse
import json
import sys

from howlwriter.academic.citations import AcademicCitationManager
from howlwriter.academic.identifiers import find_ungrounded_identifiers
from howlwriter.academic.length import resolve_length_bounds
from howlwriter.academic.research import load_sources_file
from howlwriter.academic.spec import AssignmentSpec
from howlwriter.academic.writer import ModelAcademicWriter
from howlwriter.config.loader import ConfigLoader
from howlwriter.domain.io import atomic_write_text
from howlwriter.domain.modes import WritingMode, parse_mode
from howlwriter.domain.markdown import count_body_words
from howlwriter.domain.outline import Outline
from howlwriter.domain.source import Source
from howlwriter.facts.material import check_material, read_material
from howlwriter.integration.howlplane_bridge import get_howlplane_bridge
from howlwriter.integration.model_role import (
    NotConfiguredRole,
    WritingRole,
)
from howlwriter.outline.claims import facts_to_check, review_additions
from howlwriter.integration.provider_choice import is_local
from howlwriter.outline.short_request import RequestVoice, kind_of, voice_for
from howlwriter.outline.writer import OutlineWriter


def add_subparser(
    subparsers: argparse._SubParsersAction,
) -> argparse.ArgumentParser:
    parser = subparsers.add_parser(
        "writer",
        help="Draft prose from an idea or notes (model-backed).",
        description="Draft prose using an explicitly configured HowlPlane writer role.",
        epilog=(
            "Setup: install HowlPlane in the same Python environment or set "
            "HOWLPLANE_ROOT to its source checkout, then set "
            "HOWLPLANE_ROLE_WRITING_WRITER=<provider> to an available provider. "
            "See docs/howlplane-integration.md. No provider is selected automatically."
        ),
    )
    parser.add_argument("prompt", help="The idea, notes, or topic to write from.")
    parser.add_argument(
        "--mode",
        choices=[mode.value for mode in WritingMode if mode is not WritingMode.CUSTOM],
        default=None,
        help=(
            "Kind of text to write. Without it the writer goes by the prompt alone, or writes an "
            "academic text if --sources is given."
        ),
    )
    parser.add_argument(
        "--sources",
        default=None,
        help="Optional path to sources.json to ground an academic draft.",
    )
    parser.add_argument(
        "--material",
        action="append",
        default=[],
        metavar="FILE",
        help="A file with the facts for the text, such as notes, a report or a change log. Can be repeated. "
             "The model gets it, and every figure of the draft is compared with it.",
    )
    parser.add_argument(
        "--target-words",
        type=int,
        default=None,
        help="Target body word count (default: what the prompt asks for, else what this kind of text needs; "
             "500 for an academic text).",
    )
    parser.add_argument(
        "--out",
        default=None,
        help="Write drafted text to this file.",
    )
    voice = parser.add_mutually_exclusive_group()
    voice.add_argument(
        "--voice",
        default=None,
        help=(
            "Name of a personal voice. Without it the profile of your preferred_identity for this kind of "
            "text is used, if there is one. A remote model gets measured traits, never your sentences."
        ),
    )
    voice.add_argument("--no-voice", action="store_true", help="Write without a personal voice.")
    parser.add_argument(
        "--json",
        action="store_true",
        help=(
            "Print one JSON object with the text, what was assumed, the facts to check, the gaps only the "
            "author can fill, and at most one question."
        ),
    )
    parser.add_argument(
        "--fail-if-blocked",
        action="store_true",
        help=(
            "Exit 3 when the draft cites a work, or names an exact identifier such as a CVE, "
            "that is not in --sources, --material or the prompt."
        ),
    )
    parser.set_defaults(handler=run)
    return parser


def run(args: argparse.Namespace) -> int:
    mode = parse_mode(args.mode)
    if args.sources and mode not in (WritingMode.CUSTOM, WritingMode.ACADEMIC):
        raise ValueError(
            f"--sources grounds an academic draft and cannot be used with --mode {args.mode}. "
            "Leave out --mode, or use --mode academic.")

    if args.material and (args.sources or mode is WritingMode.ACADEMIC):
        raise ValueError("--material is for texts that cite nothing; an academic draft takes --sources")
    material = read_material(args.material)

    bridge = get_howlplane_bridge()
    if not bridge.is_role_configured(WritingRole.WRITER):
        NotConfiguredRole(WritingRole.WRITER).run(args.prompt)
        return 0

    sources: list[Source] = []
    if args.sources:
        try:
            sources = load_sources_file(args.sources)
        except Exception as exc:
            print(f"warning: could not load sources '{args.sources}': {exc}", file=sys.stderr)

    spec = AssignmentSpec(topic=args.prompt, target_words=args.target_words)
    length = resolve_length_bounds(spec)
    if length.contradiction:
        print(f"error: {length.contradiction.replace('target_words', '--target-words')}", file=sys.stderr)
        return 1
    stated = args.target_words is not None or length.stated
    voice = RequestVoice(reason="--no-voice was given")
    if args.sources or mode is WritingMode.ACADEMIC:
        if args.voice:
            raise ValueError("--voice cannot be used for an academic draft; `howlwriter paper` takes a voice")
        voice = RequestVoice(reason="an academic draft has no voice here; `howlwriter paper` takes one")
        if not stated:
            spec.target_words = 500
        outline, gaps = None, []
        draft = ModelAcademicWriter().draft_paper(spec, sources, config=ConfigLoader().load())
    else:
        outline = Outline(topic=args.prompt, mode=args.mode or "",
                          target_words=resolve_length_bounds(spec).target_words if stated else None)
        if not args.no_voice:
            voice = voice_for(outline, _named_kind(args), local=_writer_is_local(bridge), voice=args.voice)
        draft = OutlineWriter().draft(outline, voice_block=voice.block, material=material)
        gaps = draft.gaps
    document = draft.document

    added = [
        claim for claim in draft.added_claims
        if not (isinstance(claim, dict) and claim.get("source_id"))
    ]
    facts = facts_to_check(review_additions(added, outline, research_backed=False))
    given = {"the request": args.prompt, **material}
    problems = _unsupported_specifics(document, sources, "\n".join(given.values()))
    compared = check_material(document.text, given) if material else None
    code = 3 if problems and args.fail_if_blocked else 0
    if args.out:
        atomic_write_text(args.out, document.text)
    if args.json:
        kind = WritingMode.ACADEMIC if outline is None else _named_kind(args)
        print(json.dumps({
            "text": document.text,
            "out": args.out,
            "kind": kind.value if kind else None,
            "words": count_body_words(document.text),
            "assumptions": getattr(draft, "assumptions", []),
            "question": getattr(draft, "question", "") or None,
            "facts_to_check": facts,
            "material_check": compared.to_dict() if compared else None,
            "gaps": gaps,
            "problems": problems,
            "warnings": draft.warnings,
            "voice": voice.to_dict(),
        }, indent=2, ensure_ascii=False))
        return code
    if args.out:
        print(f"Wrote {args.out}")
    else:
        print(document.text)

    for gap in gaps:
        print(f"note: only you can fill this gap: {gap}", file=sys.stderr)
    for remark in draft.warnings:
        print(f"warning: {remark}", file=sys.stderr)
    if question := getattr(draft, "question", ""):
        print(f"note: your answer would change the text most: {question}", file=sys.stderr)
    if facts:
        print("note: check these facts, which the model added:", *facts, sep="\n  - ", file=sys.stderr)
    if compared and compared.findings:
        print("note: check these figures against the material:",
              *(finding.message for finding in compared.findings), sep="\n  - ", file=sys.stderr)
    for problem in problems:
        print(f"warning: {problem}", file=sys.stderr)
    return code


def _writer_is_local(bridge) -> bool:
    """Whether the writer runs on this machine. A provider that is not known counts as remote."""
    provider = bridge.chosen_provider(WritingRole.WRITER)
    if not provider and bridge.registry is not None:
        provider = getattr(bridge.registry.get_binding("writing", WritingRole.WRITER.value), "provider", None)
    return is_local(provider)


def _named_kind(args: argparse.Namespace) -> WritingMode | None:
    """The kind of text from --mode, else from the request itself."""
    return parse_mode(args.mode) if args.mode else kind_of(args.prompt)


def _unsupported_specifics(document, sources: list[Source], prompt: str) -> list[str]:
    """Citations and exact identifiers in the draft that nothing given to the model supports."""
    problems = []
    # A citation that matches no supplied source names a work nobody gave the model.
    unmatched = AcademicCitationManager().analyze_and_build_references(document, sources)
    if unmatched.unmatched_in_text_citations:
        cited = unmatched.unmatched_in_text_citations
        problems.append(f"the draft cites {len(cited)} work(s) that are not in the sources: " + "; ".join(cited))
    grounding = [prompt, *(s.retrieved_text or "" for s in sources)]
    invented = [f.identifier for f in find_ungrounded_identifiers(document.text, grounding)]
    if invented:
        problems.append(
            f"the draft names {len(invented)} exact identifier(s) found in no source or the prompt: "
            + "; ".join(invented)
        )
    return problems
