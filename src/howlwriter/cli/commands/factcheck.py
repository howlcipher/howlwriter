"""`howlwriter fact-check <file>` -- real, deterministic claim extraction
by default (every claim starts UNVERIFIABLE). --verify additionally
attempts real verification, which is unconfigured for the MVP and
surfaces a clean ModelRoleNotConfiguredError rather than a traceback.
--material compares the figures of the document with the files that it was
written from, by fixed rules and without a model."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from howlwriter.domain.document import Document
from howlwriter.domain.provenance import ProvenanceGraph
from howlwriter.facts.extraction import HeuristicClaimExtractor
from howlwriter.facts.material import LIMITATION, MESSAGES, check_material, read_material
from howlwriter.facts.verification import NotConfiguredClaimVerifier


def add_subparser(subparsers: argparse._SubParsersAction) -> argparse.ArgumentParser:
    parser = subparsers.add_parser("fact-check", help="Extract factual claims from a file.")
    parser.add_argument("path")
    parser.add_argument("--verify", action="store_true", help="Attempt verification (model-backed).")
    parser.add_argument(
        "--material", action="append", default=[], metavar="FILE",
        help="Compare every figure of the document with this file. Can be repeated. Exits 3 if a figure is "
             "not in the material, or stands there in a statement about something else.")
    parser.add_argument("--json", action="store_true", help="With --material: print the result as JSON.")
    parser.set_defaults(handler=run)
    return parser


def _run_material(args: argparse.Namespace) -> int:
    document = next(iter(read_material([args.path]).values()))
    result = check_material(document, read_material(args.material))
    if args.json:
        print(json.dumps({"path": args.path, "material": args.material, **result.to_dict()},
                         indent=2, ensure_ascii=False))
        return 3 if result.findings else 0
    for finding in result.findings:
        print(f"{args.path}:{finding.line}: {finding.figure} {MESSAGES[finding.problem]}")
        print(f"    document: {finding.sentence}")
        if finding.nearest:
            print(f"    material: {finding.nearest}  ({Path(finding.nearest_source).name})")
    print(f"{result.figures} figures compared, {len(result.findings)} to check. "
          f"{result.sentences_without_figures} sentences have no figure and were not checked.")
    print(LIMITATION)
    return 3 if result.findings else 0


def run(args: argparse.Namespace) -> int:
    if args.material:
        if args.verify:
            raise ValueError("--material compares by fixed rules and cannot be used with --verify")
        return _run_material(args)
    if args.json:
        raise ValueError("--json needs --material")
    text = Path(args.path).read_text(encoding="utf-8")
    document = Document.parse(text, title=Path(args.path).stem)
    claims = HeuristicClaimExtractor().extract(document)

    if not claims:
        print("No candidate claims found.")
    for claim in claims:
        print(f"[{claim.verification_status.value}] ({claim.claim_type.value}) {claim.text}")
        print(f"    {claim.notes}")

    if args.verify and claims:
        verifier = NotConfiguredClaimVerifier()
        provenance = ProvenanceGraph()
        for claim in claims:
            provenance.add_claim(claim)
        verifier.verify(claims[0], provenance)
    return 0
