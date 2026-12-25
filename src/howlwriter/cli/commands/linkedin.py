"""`howlwriter linkedin ...`: manage the private LinkedIn post queue.

Argument parsing and rendering only. Every command works on a publishing
repository directory (``--repo`` or HOWLWRITER_LINKEDIN_REPO), is deterministic,
and needs no model. None of these commands sends anything to LinkedIn.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import stat
from datetime import datetime, timezone
from pathlib import Path
import sys
import unicodedata

from howlwriter.linkedin.approval import ApprovalService
from howlwriter.linkedin.checks import has_errors
from howlwriter.linkedin.content_checks import (
    CHECK_ERROR,
    MIN_IMAGE_EDGE,
    check_series_diversity,
    run_guarded,
)
from howlwriter.linkedin.models import (
    IllegalTransitionError,
    LifecycleState,
    MediaRef,
    Post,
    PostValidationError,
    parse_utc,
)
from howlwriter.linkedin.howlproof import EXECUTABLE_ENV, HowlProofAdapter, find_executable
from howlwriter.linkedin.config import ConfigError
from howlwriter.linkedin.release_package import (
    CampaignPostSpec,
    discard_stale_manifest,
    preflight_campaign,
    reserved_paths,
    resolve_inside,
    resolve_writable_inside,
    seal_and_verify_campaign,
    stale_manifest_guard,
    write_package_files,
)
from howlwriter.linkedin.service import DEFAULT, KEEP, OperationRefused, QueueService
from howlwriter.linkedin.store import PostNotFoundError, QueueStore, StoreError
from howlwriter.linkedin.verification import CONTRACT_FILENAME, DEFAULT_CONTRACT, VerificationService
from howlwriter.linkedin.visual_qa import (
    CARD_SUFFIXES,
    DEFAULT_DOM_VIEWPORT,
    IMAGE_SUFFIXES,
    build_qa_report,
)
from howlwriter.publishing.base import RevisionConflictError

REPO_ENV = "HOWLWRITER_LINKEDIN_REPO"
RESULT_SCHEMA = "howl.result/v1"
EXIT_OK = 0
EXIT_ERROR = 1
EXIT_NOT_READY = 3  # finished, but the outcome is not ready (status "blocked" in the --json envelope)
DEFAULT_ACTOR = "local-cli"


class _FixedClock:
    def __init__(self, moment: datetime) -> None:
        self._moment = moment

    def now(self) -> datetime:
        return self._moment


def add_subparser(subparsers: argparse._SubParsersAction) -> argparse.ArgumentParser:
    parser = subparsers.add_parser(
        "linkedin",
        help="Manage the private LinkedIn post queue and schedule (never sends anything).",
    )
    parser.add_argument(
        "--repo",
        default=None,
        help=f"Path to the private publishing repository (default: ${REPO_ENV}).",
    )
    commands = parser.add_subparsers(dest="linkedin_command", required=True)

    def command(name: str, handler, help_text: str, *, actor: bool = False) -> argparse.ArgumentParser:
        sub = commands.add_parser(name, help=help_text)
        sub.add_argument("--json", action="store_true", help="Emit the result as JSON.")
        if actor:
            sub.add_argument(
                "--actor", default=DEFAULT_ACTOR, help="Who is making this change, for the audit trail."
            )
        sub.set_defaults(handler=_guarded(handler))
        return sub

    command("init", _init, "Create the repository layout and a starter publisher.yaml (publishing off).")

    add = command("add", _add, "Add a draft post.", actor=True)
    add.add_argument("--title", required=True, help="Internal title (not sent to LinkedIn).")
    add.add_argument(
        "--text-file", required=True, help="File holding the post text, or - for standard input."
    )
    add.add_argument("--url", action="append", default=[], help="A link the post references (repeatable).")
    add.add_argument("--image", default=None, help="Image inside the repository's media/ directory.")
    add.add_argument("--alt", default=None, help="Alt text for --image (required with it).")
    add.add_argument("--date", default=None, help="Local scheduled date, YYYY-MM-DD.")
    add.add_argument("--time", default=None, help="Time override, HH:MM; must be a supported slot.")

    edit = command(
        "edit", _edit, "Edit a post. Changing text or links discards verification and approval.", actor=True
    )
    edit.add_argument("id")
    edit.add_argument("--title", default=None)
    edit.add_argument("--text-file", default=None, help="File holding the new text, or - for standard input.")
    edit.add_argument("--url", action="append", default=None, help="Replace the link list (repeatable).")

    listing = command("list", _list, "List posts.")
    listing.add_argument("--state", default=None, help="Only posts in this lifecycle state.")

    command("show", _show, "Inspect one post.").add_argument("id")
    command(
        "validate", _validate, "Run the deterministic checks on one post (exit 3 on errors)."
    ).add_argument("id")
    command(
        "submit", _submit, "Move a draft to READY_FOR_REVIEW after it passes the checks.", actor=True
    ).add_argument("id")
    command("schedule", _schedule, "Queue an APPROVED post on its scheduled date.", actor=True).add_argument(
        "id"
    )
    command(
        "cancel", _cancel, "Take one post out of the queue (keeps its approval).", actor=True
    ).add_argument("id")
    command(
        "archive", _archive, "Archive a post record. Never deletes from LinkedIn.", actor=True
    ).add_argument("id")

    queue = command("queue", _queue, "Preview the queue in schedule order.")
    queue.add_argument("--at", default=None, help="Preview as of this UTC time (YYYY-MM-DDTHH:MM:SSZ).")

    evaluate = command(
        "evaluate", _evaluate, "Dry-run scheduling evaluation: what a run would do. Changes nothing."
    )
    evaluate.add_argument("--at", default=None, help="Evaluate as of this UTC time (YYYY-MM-DDTHH:MM:SSZ).")

    reschedule = command(
        "reschedule",
        _reschedule,
        "Reschedule one unapproved post, or re-queue a FAILED post on its authorized slot. "
        "Approved posts move only through the approval workflow (authorize-schedule).",
        actor=True,
    )
    reschedule.add_argument("id")
    reschedule.add_argument("--date", default=None, help="New local date, YYYY-MM-DD.")
    reschedule.add_argument(
        "--time", default=None, help="New time HH:MM, or 'default' to follow the default slot."
    )

    bulk = command(
        "reschedule-all",
        _reschedule_all,
        "Reschedule every eligible unapproved future post (plan first).",
        actor=True,
    )
    bulk.add_argument("--shift-days", type=int, default=0, help="Move each post by this many days.")
    bulk.add_argument("--time", default=None, help="Set this time on each post, or 'default'.")
    bulk.add_argument("--from-date", default=None, help="Only posts scheduled on or after this date.")
    bulk.add_argument(
        "--apply", action="store_true", help="Apply the plan. Without it the plan is only shown."
    )

    verify = command(
        "verify",
        _verify,
        "Verify a post with HowlProof and the deterministic checks, and store the report. "
        "This never approves or publishes.",
        actor=True,
    )
    verify.add_argument("id")
    verify.add_argument(
        "--allow-network",
        action="store_true",
        help="Also contact each listed link through 'howlproof acquire' (public hosts only).",
    )
    verify.add_argument(
        "--howlproof",
        default=None,
        help=f"Path to the howlproof executable (default: ${EXECUTABLE_ENV}, then PATH).",
    )

    command(
        "review",
        _review,
        "Show exactly what an approval would cover, and the values to confirm. Changes nothing.",
    ).add_argument("id")

    approve = command(
        "approve",
        _approve,
        "Record a human approval. Works only inside the trusted GitHub approval workflow.",
    )
    approve.add_argument("id")
    approve.add_argument("--fingerprint", required=True, help="Content fingerprint shown by 'review'.")
    approve.add_argument(
        "--limitations-digest", required=True, help="Limitations digest shown by 'review'."
    )

    authorize = command(
        "authorize-schedule",
        _authorize_schedule,
        "Authorize an approved post's date and time. Works only inside the trusted GitHub approval "
        "workflow; verification and approval are kept.",
    )
    authorize.add_argument("id")
    authorize.add_argument("--date", default=None, help="New local date, YYYY-MM-DD (default: keep).")
    authorize.add_argument(
        "--time", default=None, help="New time HH:MM, or 'default' (default: keep the current one)."
    )

    pause = command("pause", _pause, "Pause all scheduled publishing.", actor=True)
    pause.add_argument("--reason", default="")
    command("resume", _resume, "Resume scheduled publishing.", actor=True)

    reconcile = command(
        "reconcile", _reconcile, "Resolve an UNCERTAIN post after checking LinkedIn yourself.", actor=True
    )
    reconcile.add_argument("id")
    outcome = reconcile.add_mutually_exclusive_group(required=True)
    outcome.add_argument(
        "--published", metavar="LINKEDIN_ID", help="It is on LinkedIn; record its post ID or URL."
    )
    outcome.add_argument("--not-published", action="store_true", help="It is definitely not on LinkedIn.")

    visual_qa = command(
        "visual-qa",
        _visual_qa,
        "Run image dimension/aspect checks, optional previews/contact sheet, and optional HTML/SVG DOM QA.",
    )
    visual_qa.add_argument(
        "--package-dir",
        default=None,
        help="Optional campaign package directory to scan for media/ and html/ assets.",
    )
    visual_qa.add_argument(
        "--image",
        action="append",
        default=[],
        metavar="LABEL=PATH",
        help="Image asset to check (repeatable).",
    )
    visual_qa.add_argument(
        "--html",
        action="append",
        default=[],
        metavar="LABEL=PATH",
        help="HTML/SVG card to inspect via optional Playwright DOM QA (repeatable).",
    )
    visual_qa.add_argument(
        "--html-dir",
        default=None,
        help="Directory of HTML and SVG cards for optional Playwright DOM QA, subfolders included.",
    )
    visual_qa.add_argument("--report", default=None, help="Optional JSON path to write the QA report.")
    visual_qa.add_argument(
        "--mobile-preview-dir",
        default=None,
        help="Optional directory for 360px mobile previews (skipped cleanly without Pillow).",
    )
    visual_qa.add_argument(
        "--contact-sheet",
        default=None,
        help="Optional PNG path for a labeled contact sheet (skipped cleanly without Pillow).",
    )
    visual_qa.add_argument(
        "--min-edge",
        type=int,
        default=MIN_IMAGE_EDGE,
        help=f"Minimum allowed shortest image edge in pixels (default: {MIN_IMAGE_EDGE}).",
    )
    visual_qa.add_argument(
        "--viewport",
        default=f"{DEFAULT_DOM_VIEWPORT[0]}x{DEFAULT_DOM_VIEWPORT[1]}",
        help="Viewport WxH for HTML/SVG DOM QA (default: 1080x1350).",
    )

    release = command(
        "release-package",
        _release_package,
        "Generate derived campaign docs, run optional visual QA, seal MANIFEST.json last, and verify.",
    )
    release.add_argument(
        "--package-dir",
        required=True,
        help="Target campaign package directory.",
    )
    release.add_argument(
        "--spec",
        default=None,
        help="JSON file containing a list of CampaignPostSpec objects.",
    )
    release.add_argument(
        "--from-repo",
        action="store_true",
        help="Materialize active queue posts from --repo into --package-dir before sealing.",
    )
    release.add_argument(
        "--approved-only",
        action="store_true",
        help="With --from-repo, package only posts that have a current approval.",
    )
    release.add_argument(
        "--generate-docs",
        action="store_true",
        help="Generate ALL_POSTS.md and CALENDAR.md from canonical post.txt files before sealing.",
    )
    release.add_argument(
        "--visual-qa",
        action="store_true",
        help="Run image and HTML DOM QA into VERIFICATION/visual_qa_report.json before sealing.",
    )
    release.add_argument(
        "--require-report",
        action="append",
        default=[],
        metavar="RELPATH",
        help="Relative report path inside --package-dir that must pass before sealing (repeatable).",
    )
    release.add_argument(
        "--manifest",
        default="MANIFEST.json",
        help="Relative manifest path inside --package-dir (default: MANIFEST.json).",
    )
    release.add_argument(
        "--verify-only",
        action="store_true",
        help="Verify an existing sealed package and run negative controls without modifying it.",
    )

    return parser


# (exception type, error code), most specific first.
_ERROR_CODES: tuple[tuple[type[BaseException], str], ...] = (
    (OperationRefused, "refused"),  # includes ApprovalRefused
    (RevisionConflictError, "revision_conflict"),
    (PostNotFoundError, "post_not_found"),
    (StoreError, "store_error"),
    (PostValidationError, "invalid_post"),
    (IllegalTransitionError, "illegal_transition"),
    (ConfigError, "invalid_config"),
    (FileNotFoundError, "file_not_found"),
    (ValueError, "invalid_argument"),
    (RuntimeError, "failed"),
)


def _error_code(error: BaseException) -> str:
    return next(code for kind, code in _ERROR_CODES if isinstance(error, kind))


def _printable(value):
    """`value` with unpaired surrogates escaped: a file name need not be UTF-8, but output must be."""
    if isinstance(value, str):
        return value.encode("utf-8", "backslashreplace").decode("utf-8")
    if isinstance(value, dict):
        return {_printable(key): _printable(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [_printable(item) for item in value]
    return value


def _envelope(args: argparse.Namespace, status: str, data: dict | None, error: dict | None) -> dict:
    envelope = {
        "schema": RESULT_SCHEMA,
        "component": "howlwriter",
        "command": ["linkedin", args.linkedin_command],
        "status": status,
        "data": data,
        "error": error,
    }
    return _printable(envelope)


def _guarded(handler):
    def run(args: argparse.Namespace) -> int:
        try:
            return handler(args)
        except KeyboardInterrupt:
            if args.json:
                failure = {"code": "interrupted", "message": "interrupted"}
                print(json.dumps(_envelope(args, "failed", None, failure), indent=2))
            raise  # main() prints the line and exits 130
        except (RevisionConflictError, ValueError, OSError, RuntimeError) as error:
            if not args.json:
                if isinstance(error, (RevisionConflictError, OSError)):
                    print(f"error: {error}", file=sys.stderr)
                    return EXIT_ERROR
                raise  # main() prints the one-line message and exits 1
            status = "denied" if isinstance(error, OperationRefused) else "failed"
            other_os_error = isinstance(error, OSError) and not isinstance(error, FileNotFoundError)
            code = "io_error" if other_os_error else _error_code(error)
            failure = {"code": code, "message": str(error)}
            print(json.dumps(_envelope(args, status, None, failure), indent=2, ensure_ascii=False))
            print(f"error: {error}", file=sys.stderr)
            return EXIT_ERROR

    return run


def _store(args: argparse.Namespace) -> QueueStore:
    repo = args.repo or os.environ.get(REPO_ENV)
    if not repo:
        raise ValueError(f"no publishing repository given: pass --repo or set {REPO_ENV}")
    return QueueStore(Path(repo).expanduser())


def _service(args: argparse.Namespace) -> QueueService:
    store = _store(args)
    at = getattr(args, "at", None)
    return QueueService(store, _FixedClock(parse_utc(at)) if at else None)


def _emit(args: argparse.Namespace, payload: dict, text: str, *, status: str = "ok") -> None:
    """Print `text`, or under --json a howl.result/v1 envelope whose `data` is `payload`."""
    if args.json:
        print(json.dumps(_envelope(args, status, payload, None), indent=2, ensure_ascii=False))
    else:
        print(_printable(text))


def _read_text(source: str) -> str:
    return sys.stdin.read() if source == "-" else Path(source).read_text(encoding="utf-8")


def _summary(post: Post) -> str:
    when = (
        f"{post.scheduled_date} {post.scheduled_time or 'default time'}"
        if post.scheduled_date
        else "unscheduled"
    )
    return f"{post.id}  {post.state.value:<16}  {when:<24}  {post.title}"


def _changed(args: argparse.Namespace, post: Post, verb: str) -> int:
    _emit(args, post.to_dict(), f"{verb}: {_summary(post)}")
    return 0


def _init(args: argparse.Namespace) -> int:
    store = _store(args)
    created = store.initialize({CONTRACT_FILENAME: DEFAULT_CONTRACT})
    config = store.load_config()
    _emit(
        args,
        {"root": str(store.root), "created": created, "config": config.to_dict()},
        f"Publishing repository ready at {store.root}\n"
        f"  created: {', '.join(created) or 'nothing (already initialized)'}\n"
        f"  publishing_enabled={config.publishing_enabled} dry_run={config.dry_run}",
    )
    return 0


def _media(store: QueueStore, image: str | None, alt: str | None) -> tuple[MediaRef, ...]:
    if image is None:
        if alt is not None:
            raise ValueError("--alt was given without --image")
        return ()
    if not alt or not alt.strip():
        raise ValueError("--image requires --alt: every image needs alt text")
    path = Path(image).expanduser().resolve()
    root = store.root.resolve()
    if root / "media" not in path.parents or not path.is_file():
        raise ValueError(f"--image must be an existing file inside {root / 'media'}")
    digest = hashlib.sha256(path.read_bytes()).hexdigest()
    return (MediaRef(path=path.relative_to(root).as_posix(), sha256=digest, alt_text=alt),)


def _add(args: argparse.Namespace) -> int:
    service = _service(args)
    post = service.add_draft(
        title=args.title,
        text=_read_text(args.text_file),
        actor=args.actor,
        urls=tuple(args.url),
        media=_media(service.store, args.image, args.alt),
        scheduled_date=args.date,
        scheduled_time=args.time,
    )
    return _changed(args, post, "added")


def _edit(args: argparse.Namespace) -> int:
    post = _service(args).update_content(
        args.id,
        actor=args.actor,
        title=args.title,
        text=_read_text(args.text_file) if args.text_file else None,
        urls=tuple(args.url) if args.url is not None else None,
    )
    return _changed(args, post, "edited")


def _list(args: argparse.Namespace) -> int:
    snapshot = _store(args).load_snapshot()
    posts = [post for post in snapshot.posts if not args.state or post.state.value == args.state.upper()]
    posts.sort(key=lambda post: (post.scheduled_date is None, post.scheduled_date or "", post.id))
    lines = [_summary(post) for post in posts] or ["no posts"]
    lines += [f"INVALID {item.path}: {'; '.join(item.problems)}" for item in snapshot.invalid]
    _emit(
        args,
        {
            "posts": [post.to_dict() for post in posts],
            "invalid": [{"path": item.path, "problems": list(item.problems)} for item in snapshot.invalid],
        },
        "\n".join(lines),
        status="blocked" if snapshot.invalid else "ok",
    )
    return EXIT_NOT_READY if snapshot.invalid else EXIT_OK


def _show(args: argparse.Namespace) -> int:
    post = _store(args).load_post(args.id)
    text = (
        f"{_summary(post)}\n"
        f"  fingerprint:  {post.computed_fingerprint()}\n"
        f"  verification: {post.verification_ref.path if post.verification_ref else 'none'}\n"
        f"  approval:     {post.approval_ref.path if post.approval_ref else 'none'}\n"
        f"  attempts:     {len(post.attempts)}\n"
        f"  linkedin id:  {post.linkedin_post_id or 'none'}\n"
        f"  links:        {', '.join(post.urls) or 'none'}\n\n{post.text}"
    )
    _emit(args, post.to_dict(), text)
    return 0


def _validate(args: argparse.Namespace) -> int:
    findings = _service(args).validate(args.id)
    lines = [f"{finding.severity.upper():<8} {finding.code}: {finding.message}" for finding in findings]
    failed = has_errors(findings)
    _emit(
        args,
        {"id": args.id, "ok": not failed, "findings": [finding.to_dict() for finding in findings]},
        "\n".join(lines + [f"{args.id}: {'FAILED' if failed else 'passed the deterministic checks'}"]),
        status="blocked" if failed else "ok",
    )
    return EXIT_NOT_READY if failed else EXIT_OK


def _verify(args: argparse.Namespace) -> int:
    store = _store(args)
    adapter = HowlProofAdapter(find_executable(args.howlproof))
    result = VerificationService(store, adapter).verify(
        args.id, actor=args.actor, allow_network=args.allow_network
    )
    report = result.report
    outcome = report["outcome"]
    lines = [
        f"{args.id}: HowlProof verdict {report['verdict'] or 'none (HowlProof gave no usable result)'}",
        f"  report: {result.report_path}",
    ]
    for record in report["preflight"]:
        lines.append(f"  {record['status']:<14} {record['id']}: {record['summary']}")
    for check in report["howlproof"]["checks"]:
        lines.append(f"  {check['status']:<14} howlproof {check['check_id']}: {check['summary']}")
    lines += [f"  BLOCKER  {item}" for item in outcome["blockers"]]
    lines += [f"  LIMIT    {item}" for item in outcome["limitations"]]
    if result.withdrawn_reason:
        lines.append(f"  BLOCKER  {result.withdrawn_reason}")
    if result.eligible:
        lines.append("Eligible for human approval. This is not an approval and nothing was published.")
    else:
        lines.append(f"Blocked. The post is now {result.post.state.value} with no verification attached.")
    _emit(
        args,
        {
            "id": args.id,
            "eligible": result.eligible,
            "attached": result.attached,
            "state": result.post.state.value,
            "report_path": result.report_path,
            "withdrawn_reason": result.withdrawn_reason,
            "report": report,
        },
        "\n".join(lines),
        status="ok" if result.eligible else "blocked",
    )
    return EXIT_OK if result.eligible else EXIT_NOT_READY


def _approval_service(args: argparse.Namespace) -> ApprovalService:
    # Identity and the approval key come from the process environment GitHub provides, never from
    # command line arguments or repository files.
    return ApprovalService(_store(args), os.environ)


def _review(args: argparse.Namespace) -> int:
    review = _approval_service(args).review(args.id)
    schedule = review["schedule"]
    report = review["verification"]
    lines = [
        f"{review['post_id']}  {review['state']}  {review['title']}",
        f"  schedule:     {schedule['date'] or 'no date'} {schedule['time'] or 'default time'}",
        f"  links:        {', '.join(review['urls']) or 'none'}",
    ]
    for item in review["media"]:
        lines.append(f"  image:        {item['path']} sha256 {item['sha256']}")
        lines.append(f"  alt text:     {item['alt_text']}")
    if report:
        lines.append(f"  verification: {report['path']} ({report['created_at']})")
        lines.append(f"  verdict:      HowlProof {report['verdict']} (advisory; it does not approve)")
    lines += ["", "----- post text -----", review["text"], "----- end of post text -----", ""]
    lines.append(f"Approving accepts these {len(review['limitations'])} limitation(s):")
    lines += [f"  LIMIT    {item}" for item in review["limitations"]]
    lines += [f"  BLOCKER  {item}" for item in review["blockers"]]
    if review["approvable"]:
        lines += [
            "",
            "To approve, start the approval workflow on GitHub yourself with:",
            f"  post_id:            {review['post_id']}",
            f"  fingerprint:        {review['content_fingerprint']}",
            f"  limitations_digest: {review['limitations_digest']}",
            "This command approved nothing.",
        ]
    else:
        lines.append("This post cannot be approved yet.")
    _emit(args, review, "\n".join(lines), status="ok" if review["approvable"] else "blocked")
    return EXIT_OK if review["approvable"] else EXIT_NOT_READY


def _approve(args: argparse.Namespace) -> int:
    post = _approval_service(args).approve(
        args.id, fingerprint=args.fingerprint, accepted_limitations_digest=args.limitations_digest
    )
    return _changed(args, post, "approved")


def _authorize_schedule(args: argparse.Namespace) -> int:
    post = _approval_service(args).authorize_schedule(
        args.id, new_date=args.date, new_time=_time_argument(args.time)
    )
    return _changed(args, post, "schedule authorized")


def _submit(args: argparse.Namespace) -> int:
    return _changed(args, _service(args).submit_for_review(args.id, actor=args.actor), "submitted")


def _schedule(args: argparse.Namespace) -> int:
    return _changed(args, _service(args).schedule(args.id, actor=args.actor), "scheduled")


def _cancel(args: argparse.Namespace) -> int:
    return _changed(args, _service(args).cancel(args.id, actor=args.actor), "cancelled")


def _archive(args: argparse.Namespace) -> int:
    return _changed(args, _service(args).archive(args.id, actor=args.actor), "archived")


def _queue(args: argparse.Namespace) -> int:
    service = _service(args)
    rows = service.preview_queue()
    control = service.store.load_control()
    lines = ["scheduling is PAUSED"] if control.paused else []
    for row in rows:
        when = f"{row['scheduled_date']} {row['scheduled_time']}" if row["scheduled_date"] else "unscheduled"
        status = f" [{row['queue_status']}]" if row["queue_status"] else ""
        lines.append(f"{when:<18} {row['state']:<16}{status} {row['id']}  {row['title']}")
        lines += [f"{'':<18} reason: {reason}" for reason in row["reasons"]]
    _emit(args, {"paused": control.paused, "queue": rows}, "\n".join(lines or ["the queue is empty"]))
    return 0


def _evaluate(args: argparse.Namespace) -> int:
    service = _service(args)
    config = service.store.load_config()
    evaluation = service.evaluate()
    lines = [
        f"as of {evaluation.now} (local day {evaluation.local_date}, {config.timezone})",
        f"decision: {evaluation.action.value} ({evaluation.reason.value})"
        + (f" post {evaluation.candidate_id}" if evaluation.candidate_id else ""),
        f"switches: publishing_enabled={config.publishing_enabled} dry_run={config.dry_run}",
    ]
    lines += [f"note: {note}" for note in evaluation.notes]
    for item in evaluation.assessments:
        lines.append(f"  {item.post_id}: {item.status.value} due {item.due_at}")
        lines += [f"    {reason}" for reason in item.reasons]
    lines.append("This was an evaluation only. Nothing was changed or sent.")
    payload = evaluation.to_dict() | {
        "publishing_enabled": config.publishing_enabled,
        "dry_run": config.dry_run,
        "evaluated_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
    }
    _emit(args, payload, "\n".join(lines))
    return 0


def _time_argument(value: str | None) -> str:
    return KEEP if value is None else (DEFAULT if value == "default" else value)


def _reschedule(args: argparse.Namespace) -> int:
    if args.date is None and args.time is None:
        raise ValueError("give --date, --time, or both")
    post = _service(args).reschedule(
        args.id, actor=args.actor, new_date=args.date, new_time=_time_argument(args.time)
    )
    return _changed(args, post, "rescheduled")


def _reschedule_all(args: argparse.Namespace) -> int:
    service = _service(args)
    options = dict(shift_days=args.shift_days, new_time=_time_argument(args.time), from_date=args.from_date)
    if args.apply:
        plan = service.apply_bulk_reschedule(actor=args.actor, **options)
    else:
        plan = service.plan_bulk_reschedule(**options)
    applied = args.apply and plan.is_applicable
    lines = [
        f"{move.post_id}: {move.describe()}"
        for move in plan.moves
    ]
    lines += [f"CONFLICT: {conflict}" for conflict in plan.conflicts]
    if applied:
        lines.append(f"applied: {len(plan.moves)} post(s) rescheduled")
    elif plan.conflicts:
        lines.append("nothing was changed")
    elif not plan.moves:
        lines.append("no eligible posts; nothing was changed")
    else:
        lines.append("plan only; repeat with --apply to make these changes")
    _emit(
        args,
        plan.to_dict() | {"applied": applied},
        "\n".join(lines),
        status="blocked" if plan.conflicts else "ok",
    )
    return EXIT_NOT_READY if plan.conflicts else EXIT_OK


def _pause(args: argparse.Namespace) -> int:
    control = _service(args).set_paused(True, actor=args.actor, reason=args.reason)
    _emit(args, control.to_dict(), "scheduling is paused")
    return 0


def _resume(args: argparse.Namespace) -> int:
    control = _service(args).set_paused(False, actor=args.actor)
    _emit(args, control.to_dict(), "scheduling is resumed")
    return 0


def _reconcile(args: argparse.Namespace) -> int:
    post = _service(args).reconcile(
        args.id,
        actor=args.actor,
        was_published=not args.not_published,
        linkedin_post_id=args.published,
    )
    return _changed(args, post, "reconciled")


def _parse_labeled_path(raw: str, flag: str) -> tuple[str, Path]:
    if "=" not in raw:
        raise ValueError(f"{flag} must be LABEL=PATH, got {raw!r}")
    label, path_str = raw.split("=", 1)
    label = label.strip()
    path_str = path_str.strip()
    if not label or not path_str:
        raise ValueError(f"{flag} must have non-empty LABEL and PATH, got {raw!r}")
    if "/" in label or "\\" in label or ".." in label:
        raise ValueError(f"{flag} label must not contain path separators: {label!r}")
    return label, Path(path_str).expanduser()


def _parse_viewport(raw: str) -> tuple[int, int]:
    parts = raw.lower().split("x")
    if len(parts) != 2:
        raise ValueError(f"--viewport must be WxH (for example 1080x1350), got {raw!r}")
    try:
        width, height = int(parts[0]), int(parts[1])
    except ValueError:
        raise ValueError(f"--viewport dimensions must be integers, got {raw!r}") from None
    if width <= 0 or height <= 0:
        raise ValueError(f"--viewport dimensions must be positive, got {raw!r}")
    return width, height


def _scan_files(
    top: Path, suffixes: tuple[str, ...], unchecked: list[tuple[Path, str]]
) -> list[tuple[str, Path]]:
    """(path below `top`, path) of every file there with one of `suffixes`, in any letter case.

    Symlinks (`top` included) are never followed; they, and whatever cannot be listed or
    read, are added to `unchecked` as (path, reason).
    """
    try:
        mode = os.lstat(top).st_mode
    except FileNotFoundError:
        return []
    except OSError as error:
        unchecked.append((top, f"cannot be read ({type(error).__name__})"))
        return []
    if stat.S_ISLNK(mode):
        unchecked.append((top, "symlink, not followed"))
        return []

    def _unlisted(error: OSError) -> None:
        unchecked.append((Path(error.filename or top), f"cannot be listed ({type(error).__name__})"))

    found: list[tuple[str, Path]] = []
    for current, dirnames, filenames in os.walk(top, onerror=_unlisted, followlinks=False):
        for name in [*dirnames, *filenames]:
            path = Path(current) / name
            try:
                mode = os.lstat(path).st_mode
            except OSError as error:
                unchecked.append((path, f"cannot be read ({type(error).__name__})"))
                continue
            if stat.S_ISLNK(mode):
                unchecked.append((path, "symlink, not followed"))
            elif stat.S_ISREG(mode):
                if name.lower().endswith(suffixes):
                    found.append((path.relative_to(top).as_posix(), path))
            elif not stat.S_ISDIR(mode):
                unchecked.append((path, "not a regular file"))
    return sorted(found)


def _label_files(
    found: list[tuple[str, Path]], known: list[tuple[str, Path]]
) -> list[tuple[str, Path]]:
    """Label each file by its relative path without suffix.

    Files already in `known`, a list of (label, path), are left out, and its labels are not reused.
    """
    named = {os.path.realpath(path) for _label, path in known}
    found = [(relative, path) for relative, path in found if os.path.realpath(path) not in named]
    taken = {label for label, _path in known}
    full = [relative.replace("/", "-") for relative, _path in found]
    short = [name[: name.rfind(".")] or name for name in full]
    used = set(taken)
    labeled: list[tuple[str, Path]] = []
    for name, stem, (_relative, path) in zip(full, short, found):
        label = name if short.count(stem) > 1 or stem in taken else stem
        candidate, number = label, 2
        while candidate in used:
            candidate, number = f"{label}-{number}", number + 1
        used.add(candidate)
        labeled.append((candidate, path))
    return labeled


def _scan_package_images(
    package_dir: Path, unchecked: list[tuple[Path, str]], known: list[tuple[str, Path]]
) -> list[tuple[str, Path]]:
    media_dir = package_dir.resolve() / "media"
    return _label_files(_scan_files(media_dir, IMAGE_SUFFIXES, unchecked), known)


def _scan_package_html(
    package_dir: Path, unchecked: list[tuple[Path, str]], known: list[tuple[str, Path]]
) -> list[tuple[str, Path]]:
    """The package's cards: HTML and SVG below html/, and SVG below media/."""
    root = package_dir.resolve()
    found = _scan_files(root / "html", CARD_SUFFIXES, unchecked)
    found += _scan_files(root / "media", (".svg",), unchecked)
    return _label_files(found, known)


def _refuse_outputs_among_inputs(args: argparse.Namespace, package_dir: Path) -> None:
    """An output below media/ or html/ would be read as an input by the next run."""
    folders = [os.path.realpath(package_dir / name) for name in ("media", "html")]
    for flag, value in (
        ("--report", args.report),
        ("--contact-sheet", args.contact_sheet),
        ("--mobile-preview-dir", args.mobile_preview_dir),
    ):
        if not value:
            continue
        target = Path(os.path.realpath(Path(value).expanduser()))
        if any(Path(folder) in (target, *target.parents) for folder in folders):
            raise ValueError(f"{flag} must be a place outside the package's media/ and html/ folders")


def _files_outside_scanned_folders(package_dir: Path) -> list[Path]:
    """Cards and pictures of a package that no folder search reaches."""
    root = package_dir.resolve()
    found: list[Path] = []
    for current, dirnames, filenames in os.walk(root):
        if Path(current) == root:
            dirnames[:] = [d for d in dirnames if d not in ("html", "VERIFICATION")]
        # media/ is searched for pictures and SVG, not for HTML.
        in_media = Path(current).relative_to(root).parts[:1] == ("media",)
        kinds = (".html", ".htm") if in_media else (".html", ".htm", ".svg", ".png", ".jpg", ".jpeg")
        found += [Path(current) / name for name in filenames if name.lower().endswith(kinds)]
    return sorted(found)


def _visual_qa(args: argparse.Namespace) -> int:
    if args.min_edge <= 0:
        raise ValueError("--min-edge must be positive")
    viewport = _parse_viewport(args.viewport)
    if args.package_dir is not None:
        _refuse_outputs_among_inputs(args, Path(args.package_dir).expanduser())

    image_entries: list[tuple[str, Path]] = [
        _parse_labeled_path(raw, "--image") for raw in args.image
    ]
    html_entries: list[tuple[str, Path]] = [
        _parse_labeled_path(raw, "--html") for raw in args.html
    ]

    unchecked: list[tuple[Path, str]] = []
    if args.html_dir is not None:
        html_dir = Path(args.html_dir).expanduser()
        # A symlink, dangling or not, is left to the scan, which records it as unchecked.
        if not (os.path.islink(html_dir) or os.path.isdir(html_dir)):
            raise ValueError(f"--html-dir does not exist or is not a directory: {html_dir}")
        found = _scan_files(html_dir, CARD_SUFFIXES, unchecked)
        html_entries.extend(_label_files(found, html_entries))

    if args.package_dir is not None:
        pkg = Path(args.package_dir).expanduser()
        if not pkg.is_dir():
            raise ValueError(f"--package-dir does not exist or is not a directory: {pkg}")
        # The package is searched whatever else was named.
        image_entries.extend(_scan_package_images(pkg, unchecked, image_entries))
        html_entries.extend(_scan_package_html(pkg, unchecked, html_entries))

    if not image_entries and not html_entries and (args.repo or os.environ.get(REPO_ENV)):
        store = _store(args)
        snapshot = store.load_snapshot()
        if snapshot.invalid:
            bad = ", ".join(item.path for item in snapshot.invalid)
            raise ValueError(f"repository contains invalid post files: {bad}")
        active = sorted(
            (p for p in snapshot.posts if p.state != LifecycleState.ARCHIVED),
            key=lambda p: (p.scheduled_date is None, p.scheduled_date or "", p.id),
        )
        for post in active:
            for media in post.media:
                image_entries.append((post.id, store.root / media.path))

    # A named source that turns out to be empty is a run that checked nothing (not_executed);
    # naming no source at all is a usage error.
    named_source = args.html_dir or args.package_dir or args.repo or os.environ.get(REPO_ENV)
    if not image_entries and not html_entries and not named_source:
        raise ValueError(
            "no images or HTML files given; pass --image, --html, --html-dir, --package-dir, or --repo"
        )

    package_dir = Path(args.package_dir).expanduser() if args.package_dir is not None else None
    report = build_qa_report(
        image_entries,
        base_dir=package_dir if package_dir is not None else Path.cwd(),
        asset_root=package_dir,
        output_path=Path(args.report).expanduser() if args.report else None,
        mobile_preview_dir=Path(args.mobile_preview_dir).expanduser() if args.mobile_preview_dir else None,
        contact_sheet_path=Path(args.contact_sheet).expanduser() if args.contact_sheet else None,
        html_entries=html_entries if html_entries else None,
        viewport=viewport,
        min_edge=args.min_edge,
        unchecked=unchecked,
        others=_files_outside_scanned_folders(package_dir) if package_dir is not None else (),
    )

    verdict_line = report["status"].replace("_", " ").upper()
    if report.get("reason"):
        verdict_line += f": {report['reason']}"
    lines = [f"visual-qa: {verdict_line} ({report['count']} image(s))"]
    for item in report["items"]:
        verdict = "OK" if item["passed"] else "FAIL"
        lines.append(f"  image  {verdict:<4} {item['label']}: {item['path']}")
        for prob in item["problems"]:
            lines.append(f"         - {prob}")
    for entry in report["unchecked"]:
        lines.append(f"  unchecked {entry['path']}: {entry['reason']}")
    lines += [f"  note: {note}" for note in report.get("notes", [])]
    dom_qa = report.get("dom_qa")
    if dom_qa is not None:
        reason = f" ({dom_qa['reason']})" if dom_qa.get("reason") else ""
        lines.append(f"  dom-qa {dom_qa['status'].upper()}{reason} ({dom_qa['count']} html file(s))")
        for item in dom_qa["items"]:
            item_reason = f" ({item['reason']})" if item.get("reason") else ""
            lines.append(f"    {item['status'].upper():<7} {item['label']}{item_reason}: {item['path']}")
            for prob in item["problems"]:
                lines.append(f"            - {prob}")
            for note in item.get("notes", []):
                lines.append(f"            note: {note}")
    if args.report:
        lines.append(f"  report: {args.report}")

    _emit(args, report, "\n".join(lines), status="ok" if report["passed"] else "blocked")
    return EXIT_OK if report["passed"] else EXIT_NOT_READY


_ALLOWED_SPEC_KEYS = frozenset(
    {"id", "post_path", "urls", "media_path", "alt_text_path", "scheduled_date"}
)


def _load_campaign_specs(spec_path: Path) -> list[CampaignPostSpec]:
    # Not Path.is_file, which from Python 3.14 calls a file it cannot examine missing.
    try:
        found = stat.S_ISREG(os.stat(spec_path).st_mode)
    except (FileNotFoundError, NotADirectoryError):
        found = False
    if not found:
        raise FileNotFoundError(f"spec file not found: {spec_path}")
    try:
        raw = json.loads(spec_path.read_text(encoding="utf-8-sig"))
    except UnicodeDecodeError:
        raise ValueError(f"spec file is not UTF-8 text: {spec_path}") from None
    except json.JSONDecodeError as error:
        raise ValueError(f"invalid spec JSON ({spec_path}): {error}") from None
    if not isinstance(raw, list) or not raw:
        raise ValueError("spec JSON must be a non-empty list of CampaignPostSpec objects")

    specs: list[CampaignPostSpec] = []
    seen_ids: set[str] = set()
    for idx, entry in enumerate(raw):
        if not isinstance(entry, dict):
            raise ValueError(f"spec[{idx}] must be an object")
        unknown = sorted(set(entry) - _ALLOWED_SPEC_KEYS)
        if unknown:
            raise ValueError(f"spec[{idx}] has unknown keys: {', '.join(unknown)}")
        post_id = entry.get("id")
        post_path = entry.get("post_path")
        if not isinstance(post_id, str) or not post_id.strip():
            raise ValueError(f"spec[{idx}].id must be a non-empty string")
        if post_id in seen_ids:
            raise ValueError(f"duplicate post id in spec: {post_id!r}")
        seen_ids.add(post_id)
        if not isinstance(post_path, str) or not post_path.strip():
            raise ValueError(f"spec[{idx}].post_path must be a non-empty string")
        urls_raw = entry.get("urls", [])
        if not isinstance(urls_raw, list) or not all(isinstance(u, str) for u in urls_raw):
            raise ValueError(f"spec[{idx}].urls must be a list of strings")
        for opt_key in ("media_path", "alt_text_path", "scheduled_date"):
            val = entry.get(opt_key)
            if val is not None and (not isinstance(val, str) or not val.strip()):
                raise ValueError(f"spec[{idx}].{opt_key} must be a non-empty string or null")
        single_line = [(key, entry.get(key) or "") for key in sorted(_ALLOWED_SPEC_KEYS - {"urls"})]
        for key, value in [*single_line, *(("urls", url) for url in urls_raw)]:
            # Zl and Zp are the Unicode line and paragraph separators.
            if any(unicodedata.category(char) in ("Cc", "Zl", "Zp") for char in value):
                raise ValueError(f"spec[{idx}].{key} must not contain control characters or line breaks")
        specs.append(
            CampaignPostSpec(
                id=post_id,
                post_path=post_path,
                urls=tuple(urls_raw),
                media_path=entry.get("media_path"),
                alt_text_path=entry.get("alt_text_path"),
                scheduled_date=entry.get("scheduled_date"),
            )
        )
    return specs


def _quoted_strings(spec_path: Path) -> list[str]:
    """Every quoted string of a spec that cannot be used, readable as JSON or not."""
    text = spec_path.read_text(encoding="utf-8", errors="replace").replace("\\/", "/")
    return re.findall(r'"([^"\n]+)"', text)


def _paths_overlap(first: Path, second: Path) -> bool:
    return first == second or first in second.parents or second in first.parents


def _reject_symlink_ancestors(path: Path, label: str) -> None:
    if path.is_symlink():
        raise ValueError(f"{label} must not be a symlink: {path}")
    # Also reject a non-existent path whose deepest existing parent is a symlink,
    # while allowing OS mount symlinks like /home -> var/home on immutable Linux.
    abs_path = Path(os.path.abspath(path))
    if not abs_path.exists():
        probe = abs_path
        while not probe.exists() and not probe.is_symlink():
            parent = probe.parent
            if parent == probe:
                break
            probe = parent
        if probe.is_symlink() and probe.resolve() != Path.home().resolve().parent:
            raise ValueError(f"{label} must not live beneath a symlink: {probe}")


def _check_from_repo_location(args: argparse.Namespace, package_dir: Path) -> None:
    """Refuse a package directory that is, or touches, the repository."""
    store = _store(args)
    _reject_symlink_ancestors(package_dir, "--package-dir")
    lex_pkg = Path(os.path.abspath(package_dir))
    lex_repo = Path(os.path.abspath(store.root))
    if _paths_overlap(lex_pkg, lex_repo) or _paths_overlap(package_dir.resolve(), store.root.resolve()):
        raise ValueError("--package-dir must be strictly separate from --repo")


_MAY_BE_ON_LINKEDIN = frozenset(
    state.value
    for state in (
        LifecycleState.PUBLISHING,
        LifecycleState.PUBLISHED,
        LifecycleState.FAILED,
        LifecycleState.UNCERTAIN,
    )
)


def _materialize_from_repo(
    args: argparse.Namespace, package_dir: Path
) -> tuple[list[CampaignPostSpec], dict[str, bytes], list[Post]]:
    """Plan the package for the queue's posts: (specs, file contents, posts). Writes nothing."""
    store = _store(args)
    repo_root = store.root.resolve()

    snapshot = store.load_snapshot()
    if snapshot.invalid:
        bad = ", ".join(item.path for item in snapshot.invalid)
        raise ValueError(f"repository contains invalid post files: {bad}")
    active = sorted(
        (p for p in snapshot.posts if p.state != LifecycleState.ARCHIVED),
        key=lambda p: (p.scheduled_date is None, p.scheduled_date or "", p.id),
    )
    if not active:
        raise ValueError("no active posts in repository to package")
    if args.approved_only:
        active = [p for p in active if p.approval_is_current]
        if not active:
            raise ValueError("no post with a current approval to package")

    repo_media_root = repo_root / "media"
    claimed_media: dict[str, bytes] = {}
    planned: dict[str, bytes] = {}
    specs: list[CampaignPostSpec] = []

    def plan(rel: str, data: bytes) -> None:
        resolve_writable_inside(package_dir, rel)
        planned[rel] = data

    for post in active:
        if not post.fingerprint_is_current:
            raise ValueError(
                f"post {post.id} was changed outside the queue: its content fingerprint is stale"
            )
        if len(post.media) > 1:
            raise ValueError(f"post {post.id} has more than one media file; a package holds one")
        post_rel = f"POSTS/{post.id}/post.txt"
        # Exactly as stored: the package carries the text an approval covers.
        plan(post_rel, post.text.encode("utf-8"))

        media_rel: str | None = None
        alt_rel: str | None = None
        queue_media_path: str | None = None
        if post.media:
            media = post.media[0]
            raw_media_path = repo_root / media.path
            if raw_media_path.is_symlink():
                raise ValueError(f"post {post.id} references symlinked media: {media.path}")
            src_media = raw_media_path.resolve()
            if repo_media_root not in src_media.parents or not src_media.is_file():
                raise ValueError(f"post {post.id} references missing or invalid media: {media.path}")
            media_bytes = src_media.read_bytes()
            actual_sha = hashlib.sha256(media_bytes).hexdigest()
            if actual_sha != media.sha256:
                raise ValueError(
                    f"post {post.id} media sha256 mismatch for {media.path}"
                )
            dest_name = src_media.name
            if dest_name in claimed_media and claimed_media[dest_name] != media_bytes:
                dest_name = f"{post.id}_{src_media.name}"
                suffix = 2
                while dest_name in claimed_media and claimed_media[dest_name] != media_bytes:
                    dest_name = f"{post.id}_{suffix}_{src_media.name}"
                    suffix += 1
            claimed_media[dest_name] = media_bytes
            media_rel = f"media/{dest_name}"
            plan(media_rel, media_bytes)
            queue_media_path = media.path

            alt_rel = f"POSTS/{post.id}/alt_text.txt"
            plan(alt_rel, media.alt_text.encode("utf-8"))

        specs.append(
            CampaignPostSpec(
                id=post.id,
                post_path=post_rel,
                urls=tuple(post.urls),
                media_path=media_rel,
                alt_text_path=alt_rel,
                scheduled_date=post.scheduled_date,
                state=post.state.value,
                approval_current=post.approval_is_current,
                queue_fingerprint=post.content_fingerprint,
                queue_media_path=queue_media_path,
            )
        )
    return specs, planned, active


def _state_notices(posts: list[CampaignPostSpec]) -> list[str]:
    notices: list[str] = []
    for spec in posts:
        if spec.approval_current is False:
            notices.append(f"not approved: {spec.id} (state {spec.state}) has no current approval")
        if spec.state in _MAY_BE_ON_LINKEDIN:
            notices.append(f"WARNING: {spec.id} is {spec.state}; it may already be on LinkedIn")
    return notices


def _release_detail_lines(result: dict) -> list[str]:
    lines = [f"  {notice}" for notice in result.get("notices", [])]
    lines += [f"  visual QA note: {note}" for note in result.get("visual_qa", {}).get("notes", [])]
    series = result.get("series_diversity")
    if series:
        for finding in series["findings"]:
            lines.append(
                f"  series {finding['severity'].upper()} {finding['code']}: {finding['message']}"
            )
    for report in result.get("reports", []):
        if report["outcome"] == "not_machine_readable":
            lines.append(f"  report not_machine_readable (not judged): {report['path']}")
    return lines


def _release_refused(
    args: argparse.Namespace,
    manifest_path: Path,
    errors: list[str],
    details: dict,
    *,
    headline: str | None = None,
) -> int:
    """Emit a blocked result for a refusal found before the seal."""
    payload = {
        "ok": False,
        "sealed": False,
        "manifest_path": str(manifest_path),
        "generated_docs": None,
        "missing_reports": [],
        "reports": [],
        "verification": None,
        "negative_controls": [],
        "errors": errors,
        **details,
    }
    lines = [f"release-package: BLOCKED ({headline or f'{args.manifest} was not sealed'})"]
    lines += _release_detail_lines(payload)
    if payload["missing_reports"]:
        lines.append(f"  missing reports: {', '.join(payload['missing_reports'])}")
    lines += [f"  ERROR: {err}" for err in errors]
    _emit(args, payload, "\n".join(lines), status="blocked")
    return EXIT_NOT_READY


_QA_REPORT = "VERIFICATION/visual_qa_report.json"


def _with_own_report(package_dir: Path, required_reports: list[str]) -> list[str]:
    """The required reports, plus our QA report when an earlier run left one: it must not be sealed
    failing or outdated just because this run was not asked for visual QA."""
    try:
        mode = os.stat(package_dir / _QA_REPORT, follow_symlinks=False).st_mode
    except (FileNotFoundError, NotADirectoryError):
        return required_reports
    return [*required_reports, _QA_REPORT] if stat.S_ISREG(mode) else required_reports


def _with_own_report_hint(errors: list[str]) -> list[str]:
    """`errors`, saying how to go on when our QA report is one of the reasons."""
    refused = any(
        error.startswith("REPORT_") and error.partition(": ")[2].startswith(_QA_REPORT) for error in errors
    )
    if not refused:
        return errors
    return [*errors, f"to go on, run again with --visual-qa, or delete {_QA_REPORT}"]


def _release_package(args: argparse.Namespace) -> int:
    # A contradictory command line asks for nothing that can be refused, so nothing is touched.
    if args.spec and args.from_repo:
        raise ValueError("pass either --spec or --from-repo, not both")
    if args.verify_only and (args.from_repo or args.generate_docs or args.visual_qa):
        raise ValueError(
            "--verify-only cannot be combined with --from-repo, --generate-docs, or --visual-qa"
        )
    if not args.verify_only and not args.spec and not args.from_repo:
        raise ValueError("pass --spec or --from-repo unless --verify-only is set")
    if args.approved_only and not args.from_repo:
        raise ValueError("--approved-only needs --from-repo")

    package_dir = Path(args.package_dir).expanduser()

    def require_package_dir() -> None:
        # Not Path.is_dir, which from Python 3.14 calls a directory it cannot examine missing.
        try:
            found = stat.S_ISDIR(os.stat(package_dir).st_mode)
        except (FileNotFoundError, NotADirectoryError):
            found = False
        if not found:
            raise FileNotFoundError(f"package directory not found: {package_dir}")

    if args.verify_only:
        require_package_dir()
        posts = _load_campaign_specs(Path(args.spec).expanduser()) if args.spec else []
        result = seal_and_verify_campaign(
            package_dir,
            posts,
            manifest_relpath=args.manifest,
            required_reports=_with_own_report(package_dir, args.require_report),
            verify_only=True,
        )
        result["errors"] = _with_own_report_hint(result["errors"])
        return _emit_release(args, result)

    # Outside the guard below: it may delete a stale manifest, so never in the repository.
    # A repository named for a --spec run is just as much off limits.
    if args.from_repo or args.repo or os.environ.get(REPO_ENV):
        _check_from_repo_location(args, package_dir)
    if not args.from_repo:
        require_package_dir()
    reserved = reserved_paths(
        [],
        args.require_report,
        visual_qa_relpath=_QA_REPORT if args.visual_qa else None,
        exact_tree=args.from_repo,
    )

    # A refusal from here on must not leave behind a manifest that no longer verifies.
    with stale_manifest_guard(package_dir, args.manifest, reserved):
        posts: list[CampaignPostSpec] = []
        if args.spec:
            spec_path = Path(args.spec).expanduser()
            try:
                posts = _load_campaign_specs(spec_path)
            except ValueError:
                # Which files are posts is unknown, so none that the spec mentions may go.
                reserved += _quoted_strings(spec_path)
                raise
            reserved += reserved_paths(posts)
        return _seal_package(args, package_dir, posts, reserved)


def _seal_package(
    args: argparse.Namespace,
    package_dir: Path,
    posts: list[CampaignPostSpec],
    reserved: list[str],
) -> int:
    qa_report_rel = _QA_REPORT
    pkg_root = package_dir.resolve()
    manifest_target = resolve_writable_inside(pkg_root, args.manifest)
    if args.visual_qa:
        resolve_writable_inside(pkg_root, qa_report_rel)

    planned: dict[str, bytes] = {}
    details: dict = {}
    series_errors: list[str] = []
    if args.from_repo:
        posts, planned, queue_posts = _materialize_from_repo(args, package_dir)
        series = run_guarded("content.series_diversity", lambda: check_series_diversity(queue_posts))
        details["notices"] = _state_notices(posts)
        details["series_diversity"] = series.to_dict()
        series_errors = [
            f"{finding.code}: {finding.message}" for finding in series.findings if finding.severity == "error"
        ]
        if series.status == CHECK_ERROR:
            series_errors.append(f"SERIES_CHECK_ERROR: {series.reason}")

    required_reports = [
        rel for rel in args.require_report if not (args.visual_qa and Path(rel).as_posix() == qa_report_rel)
    ]
    if not args.visual_qa:
        required_reports = _with_own_report(package_dir, required_reports)
    refusals, missing, _records = preflight_campaign(
        package_dir,
        posts,
        manifest_relpath=args.manifest,
        required_reports=required_reports,
        generate_docs=args.generate_docs,
        planned=planned,
        exact_tree=args.from_repo,
        visual_qa_relpath=qa_report_rel if args.visual_qa else None,
    )
    if refusals or series_errors:
        errors = series_errors + refusals + discard_stale_manifest(package_dir, args.manifest, reserved)
        return _release_refused(
            args, manifest_target, _with_own_report_hint(errors), {**details, "missing_reports": missing}
        )
    write_package_files(package_dir, planned)

    if args.visual_qa:
        image_entries: list[tuple[str, Path]] = []
        seen_paths: set[Path] = set()
        for spec in posts:
            if spec.media_path is not None:
                resolved = resolve_inside(pkg_root, spec.media_path)
                if resolved not in seen_paths:
                    seen_paths.add(resolved)
                    image_entries.append((spec.id, resolved))
        unchecked: list[tuple[Path, str]] = []
        image_entries.extend(_scan_package_images(pkg_root, unchecked, image_entries))
        html_entries = _scan_package_html(pkg_root, unchecked, [])
        qa_report = build_qa_report(
            image_entries,
            html_entries=html_entries if html_entries else None,
            base_dir=pkg_root,
            asset_root=pkg_root,
            unchecked=unchecked,
            others=_files_outside_scanned_folders(pkg_root),
        )
        write_package_files(
            pkg_root,
            # A name that is not UTF-8 becomes a JSON escape, which reads back as the same name.
            {qa_report_rel: (json.dumps(qa_report, indent=2) + "\n").encode("utf-8", "backslashreplace")},
        )
        details["visual_qa"] = qa_report
        required_reports.append(qa_report_rel)
        if not qa_report["passed"]:
            refusal = (
                f"visual QA did not run ({qa_report['reason']})"
                if qa_report["status"] == "not_executed"
                else "visual QA failed"
            )
            errors = [f"{refusal}; manifest was not sealed"]
            errors += discard_stale_manifest(package_dir, args.manifest, reserved)
            return _release_refused(
                args,
                manifest_target,
                errors,
                details,
                headline=f"{refusal}; {args.manifest} was not sealed",
            )

    result = seal_and_verify_campaign(
        package_dir,
        posts,
        manifest_relpath=args.manifest,
        required_reports=required_reports,
        generate_docs=args.generate_docs,
        exact_tree=args.from_repo,
    )
    result.update(details)
    return _emit_release(args, result)


def _emit_release(args: argparse.Namespace, result: dict) -> int:
    lines = [
        f"release-package: {'OK' if result['ok'] else 'BLOCKED'} "
        f"(sealed={result['sealed']}, manifest={result['manifest_path']})"
    ]
    if result["generated_docs"]:
        docs = result["generated_docs"]
        lines.append(
            f"  docs: {docs['all_posts_path']}, {docs['calendar_path']} ({docs['post_count']} post(s))"
        )
    lines += _release_detail_lines(result)
    if result["missing_reports"]:
        lines.append(f"  missing reports: {', '.join(result['missing_reports'])}")
    if result["verification"] is not None:
        ver = result["verification"]
        lines.append(
            f"  verification: {'OK' if ver['ok'] else 'FAILED'} "
            f"({ver['checked_files']} file(s), {ver['checked_posts']} post(s))"
        )
    if result["negative_controls"]:
        passed_ctrl = sum(1 for item in result["negative_controls"] if item["passed"])
        lines.append(
            f"  negative controls: {passed_ctrl}/{len(result['negative_controls'])} passed"
        )
    for err in result["errors"]:
        lines.append(f"  ERROR: {err}")

    _emit(args, result, "\n".join(lines), status="ok" if result["ok"] else "blocked")
    return EXIT_OK if result["ok"] else EXIT_NOT_READY
