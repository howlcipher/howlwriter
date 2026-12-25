"""`howlwriter cite <style> <sources.json> [--form ...]` -- formats
citations from collected source metadata. Never invents missing metadata;
CITATION_METADATA_MISSING warnings are printed to stderr."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from howlwriter.citations.apa7 import CitationResult
from howlwriter.citations.styles import CitationStyle, get_formatter
from howlwriter.domain.source import Source, source_from_dict


def add_subparser(subparsers: argparse._SubParsersAction) -> argparse.ArgumentParser:
    parser = subparsers.add_parser("cite", help="Format citations from collected source metadata.")
    parser.add_argument("style", choices=[s.value for s in CitationStyle], help="Citation style.")
    parser.add_argument("sources_path", help="Path to a JSON file containing a list of source objects.")
    parser.add_argument(
        "--form",
        choices=["reference", "in-text", "narrative", "page"],
        default="page",
        help="Which citation form to render (default: a full reference page).",
    )
    parser.add_argument("--markdown", action="store_true", help="Write italics as *...*.")
    parser.set_defaults(handler=run)
    return parser


def _load_sources(path: str) -> list[Source]:
    raw = json.loads(Path(path).read_text(encoding="utf-8"))
    return [source_from_dict(entry) for entry in raw]


def _print_warnings(result: CitationResult) -> None:
    for warning in result.warnings:
        print(f"{warning.code}: {warning.message}", file=sys.stderr)


def run(args: argparse.Namespace) -> int:
    style = CitationStyle(args.style)
    formatter = get_formatter(style)
    sources = _load_sources(args.sources_path)

    if args.form == "page":
        result = formatter.reference_page(sources, markdown=args.markdown)
        print(result.text)
        _print_warnings(result)
        return 0

    method = {
        "reference": formatter.reference_entries,
        "in-text": formatter.in_text_citations,
        "narrative": formatter.narratives,
    }[args.form]

    for result in method(sources, markdown=args.markdown):
        print(result.text)
        _print_warnings(result)
    return 0
