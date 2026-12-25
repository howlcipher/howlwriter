"""`howlwriter publish <file> --to <destination>` -- publish finished deliverables to cloud destinations."""

from __future__ import annotations

import argparse
from pathlib import Path
import sys

from howlwriter.cli import owner
from howlwriter.diagnostic.run_record import compute_sha256, generate_run_id
from howlwriter.integration.improvement import observe
from howlwriter.publishing import (
    PublicationArtifact,
    PublishContext,
    PublishDestination,
    PublishResult,
    get_publisher,
)
from howlwriter.publishing.base import ArtifactPublisher
from howlwriter.publishing.registry import GOOGLE_DOCS_NAMES


def add_subparser(subparsers: argparse._SubParsersAction) -> argparse.ArgumentParser:
    parser = subparsers.add_parser(
        "publish",
        help="Publish a finished deliverable to Google Docs or other destinations.",
    )
    parser.add_argument(
        "file",
        help="Path to file to publish (Markdown, DOCX, or text).",
    )
    parser.add_argument(
        "--to",
        dest="destination",
        required=True,
        help="Publish destination (e.g. google-docs).",
    )
    parser.add_argument(
        "--title",
        default=None,
        help="Document title in target destination (default: derived from filename or file content).",
    )
    parser.add_argument(
        "--folder",
        default=None,
        help="Target folder name or ID in destination (e.g. cloud storage folder ID).",
    )
    parser.add_argument(
        "--out",
        dest="out",
        default=None,
        help="Target file or directory path for local / plain-text publishing.",
    )
    parser.add_argument(
        "--update-doc",
        dest="update_doc_id",
        default=None,
        help="Explicit document ID to update rather than creating a new document.",
    )
    parser.add_argument(
        "--update-mode",
        dest="update_mode",
        choices=["replace", "append"],
        default="replace",
        help="Update mode when updating an existing document ('replace' or 'append').",
    )
    parser.add_argument(
        "--section",
        default=None,
        help="Change only the section under this heading of the --update-doc Google document.",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="With --section: show the difference and send nothing.",
    )
    parser.add_argument(
        "--confirm",
        default=None,
        metavar="CODE",
        help="With --section: send the change with this code, after the owner agreed to exactly it.",
    )
    parser.add_argument(
        "--allow-unverified",
        action="store_true",
        help="Allow publication of documents without prior verification authorization.",
    )
    parser.set_defaults(handler=run)
    return parser


def run(args: argparse.Namespace) -> int:
    file_path = Path(args.file)
    if not file_path.is_file():
        print(f"error: file not found: '{args.file}'", file=sys.stderr)
        return 1

    misfit = _misfit(args)
    if misfit:
        print(f"error: {misfit} Nothing was sent.", file=sys.stderr)
        return 1

    content_bytes = file_path.read_bytes()
    try:
        content_text = content_bytes.decode("utf-8")
        is_text = True
    except UnicodeDecodeError:
        content_text = ""
        is_text = False
    if args.section is not None and not is_text:
        print("error: --section takes Markdown, and this file is not UTF-8 text. Nothing was sent.",
              file=sys.stderr)
        return 1

    # Derive title
    title = args.title
    if not title:
        if is_text and content_text.startswith("# "):
            title = content_text.split("\n", 1)[0][2:].strip()
        else:
            title = file_path.stem.replace("-", " ").replace("_", " ").title()

    run_id = generate_run_id()
    content_hash = compute_sha256(content_text if is_text else content_bytes)

    artifact = PublicationArtifact(
        title=title,
        content=content_text if is_text else content_bytes,
        format=file_path.suffix.lstrip(".").lower() or "txt",
        source_run_id=run_id,
        authorized_sha256=content_hash,
        metadata={"status": "READY" if args.allow_unverified else "UNKNOWN"},
    )

    dest = PublishDestination(
        destination_type=args.destination,
        target=args.out or args.folder or title,
        folder=args.folder,
        update_doc_id=args.update_doc_id,
        update_mode=args.update_mode,
        section=args.section,
        metadata={"title": title, "out": args.out},
    )

    ctx = PublishContext(
        run_id=run_id,
        allow_unverified=args.allow_unverified,
        dry_run=args.dry_run,
        confirmed=args.confirm or "",
    )

    try:
        publisher = get_publisher(args.destination)
    except Exception as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1

    if args.section is not None:
        return _run_section(args, publisher, artifact, dest, ctx)

    print(f"Publishing '{file_path.name}' to {args.destination}...")
    with observe("publish") as observation:
        result = publisher.publish(artifact, dest, ctx)
        if not result.is_success:
            observation.result = "failed"

    if result.is_success:
        print("\nPublication Successful!")
        print(f"  Destination: {result.destination_type}")
        print(f"  Title:       {result.artifact_title}")
        if result.artifact_id:
            print(f"  Document ID: {result.artifact_id}")
        if result.url:
            print(f"  URL:         {result.url}")
        print(f"  Published:   {result.published_at}")
        return 0
    else:
        print(f"\nPublication Failed: {result.status}", file=sys.stderr)
        if result.status == "UNCONFIRMED" and result.url:
            print(f"  The document exists but is not confirmed: {result.url}", file=sys.stderr)
        for diag in result.diagnostics:
            print(f"  - {diag}", file=sys.stderr)
        return 1


def _misfit(args: argparse.Namespace) -> str:
    """Why these options do not fit together; empty when they do."""
    if args.section is None:
        return "--dry-run and --confirm need --section." if args.dry_run or args.confirm is not None else ""
    if args.dry_run and args.confirm is not None:
        return "--dry-run and --confirm do not go together."
    if not args.update_doc_id:
        return "--section needs --update-doc."
    if args.update_mode == "append":
        return "--section does not go with --update-mode append."
    if args.folder:
        return "--section does not go with --folder."
    if args.destination.strip().lower() not in GOOGLE_DOCS_NAMES:
        return "--section is only for Google Docs."
    return ""


def _run_section(args: argparse.Namespace, publisher: ArtifactPublisher, artifact: PublicationArtifact,
                 dest: PublishDestination, ctx: PublishContext) -> int:
    """Show the difference; send it only when a person agreed to exactly that."""

    def publish() -> PublishResult:
        with observe("publish") as observation:
            result = publisher.publish(artifact, dest, ctx)
            if result.status not in ("SUCCESS", "DRY_RUN", "NOT_CONFIRMED"):
                observation.result = "failed"
        return result

    ask = not args.dry_run and args.confirm is None and owner.has_terminal()
    ctx.dry_run = args.dry_run or ask
    result = publish()
    difference = result.revision_metadata.get("difference")
    if difference:
        print(difference)
    if ask and result.status == "DRY_RUN":
        try:
            answer = input("\nSend this change? [y/N] ")
        except EOFError:
            answer = ""
        if answer.strip().lower() not in ("y", "yes"):
            print("Nothing was sent.")
            return 1
        ctx.dry_run, ctx.confirmed = False, result.revision_metadata["confirm"]
        result = publish()
        if result.status == "NOT_CONFIRMED":
            print("\nThe document or the file changed meanwhile. The difference is now:\n")
            print(result.revision_metadata["difference"])
            print("\nNothing was sent.", file=sys.stderr)
            return 1

    code = result.revision_metadata.get("confirm")
    if result.revision_metadata.get("unchanged"):
        print("\nNothing to change: the section already says this. Nothing was sent.")
        return 0
    if result.status == "SUCCESS":
        print(f"\nSection updated and read back.\n  URL: {result.url}")
        return 0
    if result.status in ("DRY_RUN", "NOT_CONFIRMED"):
        if result.status == "NOT_CONFIRMED" and args.confirm is not None:
            print(f"\nThe code {args.confirm} does not fit the difference above, which is the present one.",
                  file=sys.stderr)
        print("\nNothing was sent. Show the owner this difference. After they agreed to exactly this, "
              f"repeat the command with --confirm {code}")
        if result.status == "DRY_RUN":
            return 0
        return owner.EXIT_OWNER_REQUIRED if args.confirm is None else 1
    print(f"\nPublication Failed: {result.status}", file=sys.stderr)
    if result.status == "UNCONFIRMED":
        print(f"  The change is not confirmed. Look at the document: {result.url}", file=sys.stderr)
    for diag in result.diagnostics:
        print(f"  - {diag}", file=sys.stderr)
    return 1
