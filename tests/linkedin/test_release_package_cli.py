"""`howlwriter linkedin release-package`: one refusal and one clean case per guarantee."""

from __future__ import annotations

import dataclasses
import hashlib
import json
import os
from pathlib import Path

import pytest

from howlwriter.cli.commands import linkedin as linkedin_command
from howlwriter.cli.main import main
from howlwriter.linkedin.models import LifecycleState, content_fingerprint
from howlwriter.linkedin.store import QueueStore
from tests.linkedin.helpers import check_envelope, ref_for
from tests.linkedin.test_campaign_cli import _CLEAN_CARD_HTML, _png_bytes
from tests.linkedin.test_visual_qa import require_chromium


def _cli(capsys, *argv: str, expect: int = 0):
    code = main(["linkedin", *argv])
    captured = capsys.readouterr()
    assert code == expect, captured.out + captured.err
    return captured


class Campaign:
    """A synthetic queue repository and the package made from it."""

    def __init__(self, tmp_path: Path, capsys) -> None:
        self.tmp = tmp_path
        self.capsys = capsys
        self.repo = tmp_path / "repo"
        self.pkg = tmp_path / "pkg"
        self.manifest = self.pkg / "MANIFEST.json"
        _cli(capsys, "--repo", str(self.repo), "init")
        self.store = QueueStore(self.repo)

    def add(self, text: str, *, image: bool = False, date: str | None = None) -> str:
        source = self.tmp / "text.txt"
        source.write_text(text, encoding="utf-8")
        argv = ["--repo", str(self.repo), "add", "--title", "T", "--text-file", str(source)]
        if image:
            card = self.repo / "media" / f"card{len(list((self.repo / 'media').glob('*')))}.png"
            card.write_bytes(_png_bytes(800, 1000, (len(text) % 250, 20, 30)))
            argv += ["--image", str(card), "--alt", "A card"]
        if date:
            argv += ["--date", date]
        out = _cli(self.capsys, *argv, "--json").out
        return json.loads(out)["data"]["id"]

    def change(self, post_id: str, *, keep_fingerprint: bool = False, approve: bool = False, **fields):
        """Rewrite a stored post directly, as the queue or a hand edit would leave it."""
        post = dataclasses.replace(self.store.load_post(post_id), **fields)
        if not keep_fingerprint:
            post.content_fingerprint = post.computed_fingerprint()
        if approve:
            post.approval_ref = ref_for(post)
            if post.state is LifecycleState.DRAFT:
                post.state = LifecycleState.APPROVED
        self.store.post_path(post_id).write_text(post.to_json(), encoding="utf-8")

    def release(self, *argv: str, expect: int = 0) -> dict:
        status = "ok" if expect == 0 else "blocked"
        out = _cli(
            self.capsys,
            "--repo",
            str(self.repo),
            "release-package",
            "--package-dir",
            str(self.pkg),
            *argv,
            "--json",
            expect=expect,
        ).out
        return check_envelope(json.loads(out), "release-package", status)

    def text(self, *argv: str, expect: int = 0):
        return _cli(
            self.capsys,
            "--repo",
            str(self.repo),
            "release-package",
            "--package-dir",
            str(self.pkg),
            *argv,
            expect=expect,
        )

    def entries(self) -> list[dict]:
        return json.loads(self.manifest.read_text(encoding="utf-8"))["posts"]


@pytest.fixture
def campaign(tmp_path: Path, capsys) -> Campaign:
    return Campaign(tmp_path, capsys)


def _errors(result: dict) -> str:
    return "\n".join(result["errors"])


# 1. Derived documents


def test_derived_doc_drift(campaign: Campaign):
    campaign.add("First post body.")
    campaign.release("--from-repo", "--generate-docs")
    campaign.release("--from-repo")
    doc = campaign.pkg / "ALL_POSTS.md"
    doc.write_text(doc.read_text(encoding="utf-8").replace("3 words", "999 words"), encoding="utf-8")
    result = campaign.release("--from-repo", expect=3)
    assert "DERIVED_DOC_DRIFT: ALL_POSTS.md" in _errors(result)
    assert "--generate-docs" in _errors(result) and not campaign.manifest.exists()
    assert campaign.release("--from-repo", "--generate-docs")["sealed"]


# 2. Leftovers


def test_archived_post_is_not_sealed_again(campaign: Campaign):
    campaign.add("Kept post body.")
    gone = campaign.add("Post that will be archived.")
    assert campaign.release("--from-repo")["sealed"]
    _cli(campaign.capsys, "--repo", str(campaign.repo), "archive", gone)
    result = campaign.release("--from-repo", expect=3)
    assert f"POSTS/{gone}/post.txt" in _errors(result)
    assert (campaign.pkg / "POSTS" / gone / "post.txt").exists()
    # Nothing was written, so the earlier seal still verifies and is kept.
    assert campaign.release("--verify-only")["ok"]


def test_rerun_after_a_queue_edit_replaces_only_sealed_files(campaign: Campaign):
    post = campaign.add("Original body.")
    campaign.release("--from-repo")
    campaign.change(post, text="Edited body.")
    assert campaign.release("--from-repo")["sealed"]
    packaged = campaign.pkg / "POSTS" / post / "post.txt"
    assert packaged.read_bytes() == b"Edited body."

    packaged.write_bytes(b"A hand edit.")
    result = campaign.release("--from-repo", expect=3)
    assert f"WOULD_OVERWRITE: POSTS/{post}/post.txt" in _errors(result)
    assert packaged.read_bytes() == b"A hand edit."


# 3. Reports


def test_required_report_must_pass(campaign: Campaign):
    campaign.add("Body.")
    campaign.pkg.mkdir()
    report = campaign.pkg / "check.json"
    report.write_text('{"passed": false}', encoding="utf-8")
    result = campaign.release("--from-repo", "--require-report", "check.json", expect=3)
    assert "REPORT_NOT_PASSED: check.json" in _errors(result)
    assert not (campaign.pkg / "POSTS").exists()

    report.write_text('{"status": "Passed"}', encoding="utf-8")
    (campaign.pkg / "review.md").write_text("Looks fine.\n", encoding="utf-8")
    out = campaign.text(
        "--from-repo", "--require-report", "check.json", "--require-report", "review.md"
    ).out
    assert "report not_machine_readable (not judged): review.md" in out
    reports = json.loads(campaign.manifest.read_text(encoding="utf-8"))["reports"]
    assert [r["outcome"] for r in reports] == ["passed", "not_machine_readable"]


def test_real_visual_qa_report_passes_the_digest_check(campaign: Campaign):
    campaign.add("Post with a card.", image=True)
    result = campaign.release("--from-repo", "--visual-qa")
    assert result["visual_qa"]["items"][0]["path"].startswith("media/")
    assert [r["outcome"] for r in result["reports"]] == ["passed"]
    rel = "VERIFICATION/visual_qa_report.json"
    assert campaign.release("--from-repo", "--require-report", rel)["sealed"]

    card = next((campaign.pkg / "media").iterdir())
    card.write_bytes(_png_bytes(800, 1000, (1, 2, 3)))
    result = campaign.release("--verify-only", "--require-report", rel, expect=3)
    assert "REPORT_OUTDATED" in _errors(result)


def test_visual_qa_report_names_cards_relative_to_the_package(campaign: Campaign):
    require_chromium()
    campaign.add("Post with a card.", image=True)
    campaign.release("--from-repo")
    card = next((campaign.pkg / "media").iterdir())
    html = campaign.pkg / "html"
    html.mkdir()
    body = f'<img src="../media/{card.name}" width="80"></body>'
    (html / "card.html").write_text(_CLEAN_CARD_HTML.replace("</body>", body), encoding="utf-8")
    result = campaign.release("--from-repo", "--visual-qa")
    assert result["visual_qa"]["dom_qa"]["items"][0]["path"] == "html/card.html"


def test_visual_qa_does_not_overwrite_a_foreign_report(campaign: Campaign):
    campaign.add("Post with a card.", image=True)
    target = campaign.pkg / "VERIFICATION" / "visual_qa_report.json"
    target.parent.mkdir(parents=True)
    target.write_text('{"passed": true, "mine": 1}', encoding="utf-8")
    result = campaign.release("--from-repo", "--visual-qa", expect=3)
    assert "visual_qa_report.json was not written by this command" in _errors(result)
    assert "mine" in target.read_text(encoding="utf-8")

    # A report copied from elsewhere has the right layout and is still not this command's.
    foreign = '{"pillow_available": true, "items": [], "passed": true}'
    target.write_text(foreign, encoding="utf-8")
    campaign.release("--from-repo", "--visual-qa", expect=3)
    assert target.read_text(encoding="utf-8") == foreign

    target.unlink()
    assert campaign.release("--from-repo", "--visual-qa")["sealed"]
    assert campaign.release("--from-repo", "--visual-qa")["sealed"]


def test_refused_location_leaves_the_repository_alone(campaign: Campaign):
    campaign.add("Body.")
    campaign.release("--from-repo")
    inside = campaign.repo / "pkg"
    inside.mkdir()
    # A manifest of our schema that does not verify here.
    stale = inside / "MANIFEST.json"
    stale.write_bytes(campaign.manifest.read_bytes())
    captured = _cli(
        campaign.capsys,
        "--repo",
        str(campaign.repo),
        "release-package",
        "--package-dir",
        str(inside),
        "--from-repo",
        expect=1,
    )
    assert "strictly separate" in captured.out + captured.err
    assert stale.read_bytes() == campaign.manifest.read_bytes()


def test_manifest_may_not_live_below_posts_or_media(campaign: Campaign):
    campaign.add("Body.")
    for rel in ("POSTS/SEAL.json", "./media/SEAL.json"):
        result = campaign.release("--from-repo", "--manifest", rel, expect=3)
        assert "MANIFEST_PATH" in _errors(result) and not campaign.pkg.exists()

    campaign.release("--from-repo")
    moved = campaign.pkg / "POSTS" / "SEAL.json"
    moved.write_bytes(campaign.manifest.read_bytes())
    result = campaign.release("--from-repo", "--manifest", "POSTS/SEAL.json", expect=3)
    assert "LEFTOVER_FILES: no listed post claims POSTS/SEAL.json" in _errors(result)
    # It looks like a stale manifest, but a file below POSTS/ is never removed for the user.
    assert "removed stale manifest POSTS/SEAL.json" not in _errors(result) and moved.is_file()
    moved.unlink()
    assert campaign.release("--from-repo", "--manifest", "sealed/M.json")["sealed"]


# 4. Post state


def test_unapproved_and_possibly_published_posts_are_named(campaign: Campaign):
    draft = campaign.add("A draft post.")
    failed = campaign.add("An approved post that failed.")
    campaign.change(failed, approve=True)
    campaign.change(failed, keep_fingerprint=True, state=LifecycleState.FAILED)

    out = campaign.text("--from-repo").out
    assert f"not approved: {draft} (state DRAFT)" in out
    assert f"WARNING: {failed} is FAILED; it may already be on LinkedIn" in out
    assert f"not approved: {failed}" not in out
    by_id = {entry["id"]: entry for entry in campaign.entries()}
    assert (by_id[draft]["state"], by_id[draft]["approval_current"]) == ("DRAFT", False)
    assert by_id[failed]["approval_current"] is True
    assert by_id[failed]["queue_fingerprint"] == campaign.store.load_post(failed).content_fingerprint


def test_approved_only(campaign: Campaign):
    campaign.add("A draft post.")
    captured = campaign.text("--from-repo", "--approved-only", expect=1)
    assert "no post with a current approval" in captured.out + captured.err
    assert not campaign.pkg.exists()

    approved = campaign.add("An approved post.")
    campaign.change(approved, approve=True)
    result = campaign.release("--from-repo", "--approved-only")
    assert result["notices"] == []
    assert [entry["id"] for entry in campaign.entries()] == [approved]


def test_stale_fingerprint_is_refused(campaign: Campaign):
    post = campaign.add("Body.")
    campaign.change(post, keep_fingerprint=True, text="Hand edited.")
    captured = campaign.text("--from-repo", expect=1)
    assert "fingerprint is stale" in captured.out + captured.err
    assert not campaign.pkg.exists()


def test_more_than_one_media_file_is_refused(campaign: Campaign, monkeypatch):
    post_id = campaign.add("Body.", image=True)
    snapshot = campaign.store.load_snapshot()
    post = snapshot.posts[0]
    post.media = post.media * 2
    post.content_fingerprint = post.computed_fingerprint()
    monkeypatch.setattr(QueueStore, "load_snapshot", lambda self: snapshot)
    captured = campaign.text("--from-repo", expect=1)
    assert f"post {post_id} has more than one media file" in captured.out + captured.err


def test_json_spec_may_not_set_queue_fields(campaign: Campaign):
    campaign.pkg.mkdir()
    (campaign.pkg / "a.txt").write_text("Body.", encoding="utf-8")
    spec = campaign.tmp / "spec.json"
    entry = {"id": "A", "post_path": "a.txt"}
    spec.write_text(json.dumps([{**entry, "approval_current": True}]), encoding="utf-8")
    captured = campaign.text("--spec", str(spec), expect=1)
    assert "unknown keys: approval_current" in captured.out + captured.err
    spec.write_text(json.dumps([entry]), encoding="utf-8")
    assert campaign.release("--spec", str(spec))["sealed"]
    assert campaign.entries()[0]["approval_current"] is None


# 5. Approved text


def test_package_carries_the_queue_text_byte_for_byte(campaign: Campaign):
    post = campaign.add("Body.", image=True)
    stored = campaign.store.load_post(post)
    text = "  Two spaces first.\r\nThen more.  \n\n"
    media = (dataclasses.replace(stored.media[0], alt_text=" Alt with edges \n"),)
    campaign.change(post, text=text, media=media, approve=True)
    assert campaign.release("--from-repo")["sealed"]
    post_dir = campaign.pkg / "POSTS" / post
    assert (post_dir / "post.txt").read_bytes() == text.encode("utf-8")
    assert (post_dir / "alt_text.txt").read_bytes() == b" Alt with edges \n"

    entry = campaign.entries()[0]
    assert entry["queue_fingerprint"] == content_fingerprint(text, (), media)
    assert campaign.release("--verify-only")["ok"]

    data = json.loads(campaign.manifest.read_text(encoding="utf-8"))
    data["posts"][0]["queue_media_path"] = "media/other.png"
    campaign.manifest.write_text(json.dumps(data), encoding="utf-8")
    result = campaign.release("--verify-only", expect=3)
    assert f"QUEUE_FINGERPRINT_MISMATCH: {post}" in _errors(result)


# 6 and 7. Tampering and malformed manifests


@pytest.mark.parametrize("tamper", ["pyc", "symlink", "emptied", "malformed"])
def test_verify_only_reports_tampering(campaign: Campaign, tamper: str):
    campaign.add("Body.")
    campaign.release("--from-repo")
    assert campaign.release("--verify-only")["ok"]
    if tamper == "pyc":
        (campaign.pkg / "x.pyc").write_bytes(b"x")
    elif tamper == "symlink":
        os.symlink(campaign.pkg / "POSTS", campaign.pkg / "alias")
    else:
        data = json.loads(campaign.manifest.read_text(encoding="utf-8"))
        data["posts"] = [] if tamper == "emptied" else [{"id": 1}]
        campaign.manifest.write_text(json.dumps(data), encoding="utf-8")
    before = campaign.manifest.read_bytes()
    result = campaign.release("--verify-only", expect=3)
    assert result["errors"] and campaign.manifest.read_bytes() == before


# 8. Negative controls


def test_existing_extra_file_name_is_left_alone(campaign: Campaign):
    campaign.add("Body.")
    campaign.pkg.mkdir()
    mine = campaign.pkg / "UNEXPECTED_EXTRA.txt"
    mine.write_text("mine", encoding="utf-8")
    result = campaign.release("--from-repo")
    assert all(item["passed"] for item in result["negative_controls"])
    assert mine.read_text(encoding="utf-8") == "mine"

    mine.unlink()
    target = campaign.pkg / "POSTS" / campaign.entries()[0]["id"] / "post.txt"
    os.symlink(target, mine)
    result = campaign.release("--verify-only", expect=3)
    assert "UNSAFE_SYMLINK: UNEXPECTED_EXTRA.txt" in _errors(result)
    assert result["negative_controls"] == [] and target.read_bytes() == b"Body."


# 9. Seal order


def test_manifest_may_not_name_a_post(campaign: Campaign):
    post = campaign.add("Body.")
    rel = f"POSTS/{post}/post.txt"
    result = campaign.release("--from-repo", "--manifest", rel, expect=3)
    assert "MANIFEST_PATH" in _errors(result) and not campaign.pkg.exists()
    result = campaign.release("--from-repo", "--manifest", f"{rel}/M.json", expect=3)
    assert "MANIFEST_PATH" in _errors(result) and not campaign.pkg.exists()
    assert campaign.release("--from-repo", "--manifest", "SEAL.json")["sealed"]


def test_visual_qa_failure_removes_a_manifest_that_no_longer_verifies(campaign: Campaign):
    campaign.add("Body.", image=True)
    campaign.release("--from-repo")
    (campaign.pkg / "media" / "tiny.png").write_bytes(_png_bytes(10, 10))
    spec = campaign.tmp / "spec.json"
    entry = campaign.entries()[0]
    keys = ("id", "post_path", "media_path", "alt_text_path")
    spec.write_text(json.dumps([{key: entry[key] for key in keys}]), encoding="utf-8")
    result = campaign.release("--spec", str(spec), "--visual-qa", expect=3)
    assert "removed stale manifest MANIFEST.json" in _errors(result)
    assert not campaign.manifest.exists()


def test_raised_refusal_says_that_it_removed_the_stale_manifest(campaign: Campaign):
    post = campaign.add("Body.")
    campaign.release("--from-repo")
    (campaign.pkg / "stray.txt").write_text("x", encoding="utf-8")
    campaign.change(post, keep_fingerprint=True, text="Hand edited.")
    captured = campaign.text("--from-repo", expect=1)
    assert "removed stale manifest MANIFEST.json" in captured.out + captured.err
    assert not campaign.manifest.exists()


@pytest.mark.parametrize("name", ["ALL_POSTS.md", "CALENDAR.md", "CREATED_BY_HOWLWRITER.json"])
def test_manifest_may_not_live_below_a_file_this_run_writes(campaign: Campaign, name: str):
    campaign.add("Body.")
    argv = ("--from-repo", "--generate-docs", "--manifest", f"{name}/seal.json")
    assert "MANIFEST_PATH" in _errors(campaign.release(*argv, expect=3))
    assert not campaign.pkg.exists()


@pytest.mark.parametrize(
    ("rel", "argv"),
    [
        ("MANIFEST.json", ()),
        ("seal.json", ("--manifest", "seal.json")),
        ("ALL_POSTS.md", ("--generate-docs",)),
        ("CREATED_BY_HOWLWRITER.json", ("--generate-docs",)),
        ("VERIFICATION/visual_qa_report.json", ("--visual-qa",)),
    ],
)
def test_a_spec_inside_the_package_is_never_overwritten(campaign: Campaign, rel: str, argv: tuple):
    post = campaign.pkg / "p.txt"
    post.parent.mkdir()
    post.write_text("Body.", encoding="utf-8")
    spec = campaign.pkg / rel
    spec.parent.mkdir(exist_ok=True)
    spec.write_text(json.dumps([{"id": "P1", "post_path": "p.txt"}]), encoding="utf-8")
    before = _snapshot(campaign.pkg)
    result = campaign.release("--spec", str(spec), *argv, expect=3)
    assert Path(rel).name in _errors(result) and _snapshot(campaign.pkg) == before


def _snapshot(pkg: Path) -> dict[str, bytes]:
    return {p.relative_to(pkg).as_posix(): p.read_bytes() for p in pkg.rglob("*") if p.is_file()}


@pytest.mark.parametrize(
    ("spec_text", "kept"),
    [
        ("[{", False),
        ('[{"id": "P1"}]', False),
        ('[{"id": "P1", "post_path": "MANIFEST.json", "oops": 1}]', True),
        ('[{"id": "P1", "post_path": ".\\/MANIFEST.json"', True),
    ],
)
def test_an_unusable_spec_removes_a_stale_manifest_unless_it_names_it(
    campaign: Campaign, spec_text: str, kept: bool
):
    campaign.add("Body.")
    campaign.release("--from-repo")
    (campaign.pkg / "stray.txt").write_text("x", encoding="utf-8")
    spec = campaign.tmp / "spec.json"
    spec.write_text(spec_text, encoding="utf-8")
    before = _snapshot(campaign.pkg)
    captured = campaign.text("--spec", str(spec), expect=1)
    said_so = "removed stale manifest MANIFEST.json" in captured.out + captured.err
    if not kept:
        before.pop("MANIFEST.json")
    assert said_so is not kept and _snapshot(campaign.pkg) == before


@pytest.mark.parametrize(
    "argv",
    [
        ("--from-repo", "--spec", "spec.json"),
        ("--verify-only", "--generate-docs"),
        ("--spec", "spec.json", "--approved-only"),
        (),
    ],
)
def test_a_contradictory_command_line_touches_nothing(campaign: Campaign, argv: tuple):
    campaign.add("Body.")
    campaign.release("--from-repo")
    (campaign.pkg / "stray.txt").write_text("x", encoding="utf-8")  # the manifest is stale now
    before = _snapshot(campaign.pkg)
    campaign.text(*argv, expect=1)
    assert _snapshot(campaign.pkg) == before


def test_an_unusable_spec_keeps_a_manifest_that_verifies(campaign: Campaign):
    campaign.add("Body.")
    campaign.release("--from-repo")
    before = _snapshot(campaign.pkg)
    campaign.text("--spec", str(campaign.tmp / "missing.json"), expect=1)
    assert _snapshot(campaign.pkg) == before


def test_a_queue_error_does_not_remove_a_post_named_as_manifest(campaign: Campaign):
    post = campaign.add("Body.")
    campaign.release("--from-repo")
    rel = f"POSTS/{post}/post.txt"
    (campaign.pkg / rel).write_bytes(campaign.manifest.read_bytes())
    campaign.change(post, keep_fingerprint=True, text="Hand edited.")
    before = _snapshot(campaign.pkg)
    before.pop("MANIFEST.json")  # stale now, and nothing else claims it
    campaign.text("--from-repo", "--manifest", rel, expect=1)
    assert _snapshot(campaign.pkg) == before


@pytest.mark.parametrize("extra", [(), ("--visual-qa",)])
def test_a_report_on_files_this_run_writes_is_refused_first(campaign: Campaign, extra: tuple):
    post = campaign.add("Body.")
    campaign.release("--from-repo")
    record = campaign.pkg / "CREATED_BY_HOWLWRITER.json"
    digest = hashlib.sha256(record.read_bytes()).hexdigest()
    report = campaign.pkg / "inventory.json"
    items = [{"path": record.name, "sha256": digest}]
    report.write_text(json.dumps({"ok": True, "items": items}), encoding="utf-8")
    argv = ("--from-repo", "--require-report", report.name)
    if not extra:
        assert campaign.release(*argv)["sealed"]  # nothing to write, so the record stays
        campaign.change(post, text="Edited in the queue.")
    before = _snapshot(campaign.pkg)
    result = campaign.release(*argv, *extra, expect=3)
    assert "REPORT_OUTDATED: inventory.json" in _errors(result)
    after = _snapshot(campaign.pkg)
    for files in (before, after):
        files.pop("MANIFEST.json", None)
    assert after == before


# 10. Calendar


def test_calendar_cells_are_escaped(campaign: Campaign):
    campaign.pkg.mkdir()
    (campaign.pkg / "a.txt").write_text("Body.", encoding="utf-8")
    spec = campaign.tmp / "spec.json"
    entry = {"id": "A|`B", "post_path": "a.txt", "scheduled_date": "soon later"}
    spec.write_text(json.dumps([entry]), encoding="utf-8")
    campaign.release("--spec", str(spec), "--generate-docs")
    calendar = (campaign.pkg / "CALENDAR.md").read_text(encoding="utf-8")
    assert "| soon later | A\\|\\`B | 1 | none | 0 |" in calendar


# 11. Series check


def test_series_error_blocks_and_warning_does_not(campaign: Campaign):
    first = campaign.add("The same opening words start this one. Alpha.")
    second = campaign.add("The same opening words start this one. Beta.")
    result = campaign.release("--from-repo")
    codes = [finding["code"] for finding in result["series_diversity"]["findings"]]
    assert "SERIES_DUPLICATE_OPENING" in codes
    assert "series WARNING SERIES_DUPLICATE_OPENING" in campaign.text("--from-repo").out

    campaign.change(second, text=campaign.store.load_post(first).text)
    before = campaign.manifest.read_bytes()
    result = campaign.release("--from-repo", expect=3)
    assert "SERIES_DUPLICATE_EXACT" in _errors(result) and result["sealed"] is False
    assert campaign.manifest.read_bytes() == before


# 12. Public helpers


def test_command_imports_no_private_release_names():
    assert not [
        name
        for name, value in vars(linkedin_command).items()
        if name.startswith("_")
        and getattr(value, "__module__", "") == "howlwriter.linkedin.release_package"
    ]


# 13. The tool's own report

_OWN_REPORT = "VERIFICATION/visual_qa_report.json"


def _spec_for(campaign: Campaign) -> Path:
    spec = campaign.tmp / "spec.json"
    keys = ("id", "post_path", "media_path", "alt_text_path")
    spec.write_text(json.dumps([{key: e[key] for key in keys} for e in campaign.entries()]), "utf-8")
    return spec


def test_a_failed_qa_report_is_not_sealed_by_the_next_run(campaign: Campaign):
    campaign.add("Body.", image=True)
    campaign.release("--from-repo")
    tiny = campaign.pkg / "media" / "tiny.png"
    tiny.write_bytes(_png_bytes(10, 10))
    spec = _spec_for(campaign)
    campaign.release("--spec", str(spec), "--visual-qa", expect=3)
    result = campaign.release("--spec", str(spec), expect=3)
    assert f"REPORT_NOT_PASSED: {_OWN_REPORT}" in _errors(result)
    assert f"run again with --visual-qa, or delete {_OWN_REPORT}" in _errors(result)
    assert not campaign.manifest.exists()

    (campaign.pkg / _OWN_REPORT).unlink()
    assert campaign.release("--spec", str(spec))["sealed"]


def test_a_passing_qa_report_stays_accepted_until_it_is_outdated(campaign: Campaign):
    campaign.add("Post with a card.", image=True)
    campaign.release("--from-repo", "--visual-qa")
    result = campaign.release("--from-repo")
    assert [r["path"] for r in result["reports"]] == [_OWN_REPORT]
    assert campaign.release("--verify-only")["ok"]

    card = next((campaign.pkg / "media").iterdir())
    spec = _spec_for(campaign)
    card.write_bytes(_png_bytes(800, 1000, (1, 2, 3)))
    result = campaign.release("--spec", str(spec), expect=3)
    assert "REPORT_OUTDATED" in _errors(result) and "--visual-qa" in _errors(result)
    assert campaign.release("--spec", str(spec), "--visual-qa")["sealed"]


def test_verify_only_judges_an_unrecorded_qa_report(campaign: Campaign):
    campaign.add("Body.")
    report = campaign.pkg / _OWN_REPORT
    report.parent.mkdir(parents=True)
    report.write_text('{"passed": true}', encoding="utf-8")
    campaign.release("--from-repo")
    manifest = json.loads(campaign.manifest.read_text(encoding="utf-8"))
    # As a version that did not judge the report would have sealed it.
    report.write_text('{"passed": false}', encoding="utf-8")
    data = report.read_bytes()
    manifest["files"][_OWN_REPORT] = {"bytes": len(data), "sha256": hashlib.sha256(data).hexdigest()}
    manifest["reports"] = []
    campaign.manifest.write_text(json.dumps(manifest), encoding="utf-8")
    result = campaign.release("--verify-only", expect=3)
    assert f"REPORT_NOT_PASSED: {_OWN_REPORT}" in _errors(result)


# 14. Text that cannot be read or printed


@pytest.mark.parametrize("which", ["post.txt", "alt.txt", "spec.json"])
def test_a_file_that_is_not_utf8_is_named(campaign: Campaign, which: str):
    campaign.pkg.mkdir()
    (campaign.pkg / "post.txt").write_text("Caf\u00e9.", encoding="utf-8")
    (campaign.pkg / "alt.txt").write_text("A card.", encoding="utf-8")
    (campaign.pkg / "card.png").write_bytes(_png_bytes(800, 1000))
    spec = campaign.tmp / "spec.json"
    entry = {"id": "A", "post_path": "post.txt", "media_path": "card.png", "alt_text_path": "alt.txt"}
    spec.write_text(json.dumps([entry]), encoding="utf-8")
    assert campaign.release("--spec", str(spec))["sealed"]

    target = spec if which == "spec.json" else campaign.pkg / which
    target.write_bytes(b"Caf\xe9.")
    captured = campaign.text("--spec", str(spec), expect=1)
    message = captured.err.strip()
    assert which in message and "not UTF-8" in message and "codec" not in message
    assert len(message.splitlines()) == 1


@pytest.mark.parametrize("as_json", [False, True])
def test_a_file_name_that_is_not_utf8_reaches_the_real_refusal(campaign: Campaign, as_json: bool):
    campaign.add("Body.")
    stray = campaign.pkg / "POSTS" / os.fsdecode(b"caf\xe9.txt")
    stray.parent.mkdir(parents=True)
    stray.write_text("x", encoding="utf-8")
    if as_json:
        out = _errors(campaign.release("--from-repo", expect=3))
    else:
        out = campaign.text("--from-repo", expect=3).out
    assert "LEFTOVER_FILES" in out and "caf\\udce9.txt" in out


def test_a_file_name_that_is_not_utf8_passes_through_visual_qa(campaign: Campaign):
    campaign.add("Body.", image=True)
    campaign.release("--from-repo")
    spec = _spec_for(campaign)
    (campaign.pkg / "media" / os.fsdecode(b"caf\xe9.png")).write_bytes(_png_bytes(800, 1000))
    assert campaign.release("--spec", str(spec), "--visual-qa")["sealed"]
    assert campaign.release("--spec", str(spec))["sealed"]


@pytest.mark.parametrize("passed", [True, False])
def test_a_byte_order_mark_is_accepted_in_spec_and_report(campaign: Campaign, passed: bool):
    campaign.pkg.mkdir()
    (campaign.pkg / "a.txt").write_text("Body.", encoding="utf-8")
    (campaign.pkg / "check.json").write_text(json.dumps({"passed": passed}), encoding="utf-8-sig")
    spec = campaign.tmp / "spec.json"
    spec.write_text(json.dumps([{"id": "A", "post_path": "a.txt"}]), encoding="utf-8-sig")
    result = campaign.release(
        "--spec", str(spec), "--require-report", "check.json", expect=0 if passed else 3
    )
    assert passed or "REPORT_NOT_PASSED: check.json says passed=false" in _errors(result)


@pytest.mark.parametrize("url", ["https://example.com/a\n## p9", "https://example.com/\x1b", "a\u2028b"])
def test_control_characters_in_a_url_are_refused(campaign: Campaign, url: str):
    campaign.pkg.mkdir()
    (campaign.pkg / "a.txt").write_text("Body.", encoding="utf-8")
    spec = campaign.tmp / "spec.json"
    entry = {"id": "A", "post_path": "a.txt", "urls": [url]}
    spec.write_text(json.dumps([entry]), encoding="utf-8")
    captured = campaign.text("--spec", str(spec), expect=1)
    assert "urls must not contain control characters" in captured.err
    spec.write_text(json.dumps([{**entry, "urls": ["https://example.com/caf\u00e9"]}]), "utf-8")
    assert campaign.release("--spec", str(spec))["sealed"]


# 15. Ctrl-C


@pytest.mark.parametrize("as_json", [False, True])
def test_ctrl_c_is_one_line_and_exit_130(campaign: Campaign, monkeypatch, as_json: bool):
    def interrupted(*_args, **_kwargs):
        raise KeyboardInterrupt

    campaign.add("Body.")
    monkeypatch.setattr(linkedin_command, "preflight_campaign", interrupted)
    argv = ["--repo", str(campaign.repo), "release-package", "--package-dir", str(campaign.pkg)]
    captured = _cli(
        campaign.capsys, *argv, "--from-repo", *(["--json"] if as_json else []), expect=130
    )
    assert captured.err == "interrupted\n"
    if as_json:
        assert check_envelope(json.loads(captured.out), "release-package", "failed") is None
    else:
        assert captured.out == ""
