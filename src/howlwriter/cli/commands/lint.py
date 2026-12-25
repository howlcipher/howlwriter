"""`howlwriter lint PATH [PATH ...]` -- deterministic style lint findings only. No
business logic lives here; this just parses args, calls the engine, and
renders the result."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys

from howlwriter.cli.documents import find_documents, is_one_file, printable, unreadable
from howlwriter.domain.markdown import split_short_form_document
from howlwriter.config.loader import ConfigLoader
from howlwriter.domain.document import Document
from howlwriter.linting.engine import LintEngine
from howlwriter.linting.rules import RuleMatch
from howlwriter.domain.genres import check_genre_conformance, is_short_form_academic, parse_genre
from howlwriter.review.leakage import detect_leakage


def add_subparser(subparsers: argparse._SubParsersAction) -> argparse.ArgumentParser:
    parser = subparsers.add_parser("lint", help="Run the deterministic style linter on files.")
    parser.add_argument(
        "paths", nargs="+", metavar="PATH",
        help="Text or Markdown files, or folders of them (read with their subfolders).")
    parser.add_argument(
        "--config", dest="project_config_path", default=None, help="Project config YAML path."
    )
    parser.add_argument("--json", action="store_true", help="Emit findings as JSON.")
    parser.add_argument(
        "--platform", default=None, metavar="PLATFORM",
        help="Check the text against platform conventions (e.g. 'linkedin'). Reports only; never edits.",
    )
    parser.add_argument(
        "--genre", default=None, metavar="GENRE",
        help="Check the text against an academic genre's conventions: academic_discussion, "
        "academic_peer_reply or academic_research_paper. Reports only; never edits.",
    )
    parser.add_argument(
        "--workflow-leakage", action="store_true",
        help="Also report internal workflow commentary (provenance notes, status codes, task "
        "instructions) that leaked into reader-facing prose. Reports only; never edits.",
    )
    parser.set_defaults(handler=run)
    return parser


_FOLDER_SUFFIXES = (".md", ".markdown", ".txt", ".text")


def run(args: argparse.Namespace) -> int:
    if is_one_file(args.paths):
        return _run_one(args, args.paths[0])
    return _run_several(args)


def _run_one(args: argparse.Namespace, path: str) -> int:
    text = Path(path).read_text(encoding="utf-8")
    genre = parse_genre(args.genre)
    if args.genre and genre is None:
        return _unknown_genre(args)
    config = ConfigLoader().load(project_config_path=args.project_config_path)
    matches = _findings(text, Path(path).stem, genre, config, args)
    if args.json:
        print(json.dumps([m.to_dict() for m in matches], indent=2))
    else:
        _print_findings(matches)
    return 0


def _run_several(args: argparse.Namespace) -> int:
    genre = parse_genre(args.genre)
    if args.genre and genre is None:
        return _unknown_genre(args)
    config = ConfigLoader().load(project_config_path=args.project_config_path)
    entries: list[dict] = []
    counts: list[int] = []
    for path, problem in find_documents(args.paths, _FOLDER_SUFFIXES):
        try:
            if problem:
                raise problem
            text = Path(path).read_text(encoding="utf-8")
        except (OSError, ValueError) as error:
            entries.append(unreadable(path, error))
            continue
        matches = _findings(text, Path(path).stem, genre, config, args)
        entries.append({"path": path, "findings": [m.to_dict() for m in matches]})
        counts.append(len(matches))
        if not args.json:
            print(printable(path))
            _print_findings(matches)
            print()
    unread = len(entries) - len(counts)
    if args.json:
        print(json.dumps({"files": entries}, indent=2))
    elif counts:
        print(_summary(counts, unread))
    return 1 if unread else 0


def _summary(counts: list[int], unread: int) -> str:
    def counted(number: int, noun: str) -> str:
        return f"{number} {noun}{'' if number == 1 else 's'}"

    line = (f"{counted(len(counts), 'document')}, {counted(sum(counts), 'finding')} "
            f"in {sum(1 for n in counts if n)} of them")
    return f"{line}, {unread} not read." if unread else f"{line}."


def _unknown_genre(args: argparse.Namespace) -> int:
    print(f"error: unknown genre {args.genre!r}", file=sys.stderr)
    return 1


def _findings(text: str, title: str, genre, config, args: argparse.Namespace) -> list[RuleMatch]:
    prose = split_short_form_document(text)[0] if is_short_form_academic(genre) else text
    document = Document.parse(prose, title=title)
    matches = LintEngine().run(document, config)
    if genre:
        matches = matches + [
            RuleMatch(rule_code=f.code, matched_text=f.matched_text, message=f.message, severity=f.severity)
            for f in check_genre_conformance(text, genre)
        ]
    if args.workflow_leakage:
        matches = matches + [
            RuleMatch(rule_code=f.code, matched_text=f.matched_text, message=f.message,
                      sentence_index=f.sentence_index, severity=f.severity)
            for f in detect_leakage(text, genre=genre.value if is_short_form_academic(genre) else "")
        ]
    if args.platform:
        from howlwriter.linting.platforms import check_platform_rules

        matches = matches + check_platform_rules(text, args.platform)
    return matches


def _print_findings(matches: list[RuleMatch]) -> None:
    if not matches:
        print("No findings.")
        return

    for match in matches:
        location = "document" if match.paragraph_index is None else f"paragraph {match.paragraph_index}"
        if match.sentence_index is not None:
            location += f", sentence {match.sentence_index}"
        print(f"{match.rule_code} ({location}): {match.message}")
