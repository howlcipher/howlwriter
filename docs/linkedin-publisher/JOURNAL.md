# LinkedIn Publisher: Progress Journal

Newest entry first. Read this and `ROADMAP.md` at the start of every session.

## 2026-12-24: Visual QA judges the text that is drawn

- Label overlaps and line collisions now use the drawn lines of text, not element boxes. Headings
  are checked against lines too. Each SVG `tspan` and `textPath` is its own label.
- The words of one SVG `<text>` and its spans may meet sideways by 2px more than kerning and
  negative letter spacing pull them together, or sit on lines about 0.9em or more apart. Boxes are
  not shrunk. A turned `<text>` is measured as it lies before the turn.
- A line crosses a label only where it can be seen. A connector behind an opaque box, or one
  that ends at the label's edge, as most flow charts are drawn, no longer fails.
- Looking for a closed shadow root adds an open one to elements that have none. It shows every
  child through a slot, so the card is drawn as before.
- Text that does not fit an input or textarea is `clipped_text`.
- Frames, objects, embeds, canvases, videos and shadow roots fail as `unchecked_content`.
- Generated text and clipped or masked text get a note only.
- Still not judged: colours and contrast, very small text, text covered by another element, and CSS
  counters.

## 2026-12-24: Visual QA looks at every input and overwrites nothing of yours

- `media/`, `html/` and `--html-dir` are searched at any depth and in any letter case. Symlinks and
  folders that cannot be listed are recorded as `unchecked` and fail the run.
- Cards fail on missing or damaged pictures, stylesheets, backgrounds and fonts. Images must be
  complete, not just have a good header. SVG cards are checked at their own size.
- Outputs are refused before anything runs if they would hit an input, each other, or a file this
  command did not write. Older reports and previews have no mark and must be moved aside.
- `--package-dir` is searched even when other inputs are named. Images over a size limit are never
  opened for previews or the contact sheet.
- An output that a card loads is refused.
- Empty cards, SVG files that browsers do not draw, and damaged pictures in `data:` URLs fail. The
  browser itself reports none of them: it shows an error page, the source text, or half a picture.
- Without Pillow, only PNG, JPEG and GIF can be checked. Any other raster picture a card loads
  fails.
- Still open: a cut-off picture or drawing is not caught.

## 2026-12-24: Release package recovery and input checks

- A killed run can be run again. The creation record holds `pending` digests while files are being
  written, and temporary files are named `.howlwriter-<32 hex digits>.tmp`. Each group of writes
  (queue posts, visual QA report, derived documents) notes its own files before writing them,
  because the QA report is not known until the images are in place.
- `--verify-only --spec` refuses a spec that does not match the manifest (`SPEC_MISMATCH`).
- A `--spec` run keeps out of a named repository. Empty posts and control characters in a spec are
  refused. A spec with a line break in `scheduled_date` was accepted before and is not now.
- File system errors end in one `error:` line, exit 1. This includes `--verify-only`, which used to
  report an unreadable file as `VERIFY_ERROR` (exit 3).
- From Python 3.14, `is_file`, `exists` and `lexists` answer False when a file cannot be examined,
  so a locked stale manifest was skipped without a word. The package checks now tell that apart from
  a missing file.
- The two contrast lint expressions have bounded runs (300 characters).

## 2026-12-24: Release package refuses what it cannot vouch for

- `release-package` now refuses drifted derived documents, leftover files, reports that do not say
  pass or are outdated, symlinks, stale or multi-media posts and series errors. See the README.
- `--from-repo` keeps the queue's exact text and records state, approval and `queue_fingerprint`;
  `--approved-only` narrows the package. The manifest layout changed (`derived_documents`,
  `reports`, no `exclude_relpaths`), so packages sealed earlier must be sealed again.
- Only files listed in `CREATED_BY_HOWLWRITER.json` may be written again. A manifest entry or a
  familiar header no longer counts, so files already in a package are left alone. A hand edit ends
  that permission, except that `--generate-docs` renews a derived document whose header is intact.
- The manifest is not signed: it shows that a package is unchanged since sealing, not who sealed it.

## 2026-12-24: Campaign visual QA correctness

- A QA run that did not check every card is `not_executed`, not a pass: `visual-qa` exits 3 and
  `release-package --visual-qa` does not seal. A package with no image and no card is refused too.
- Cut-off text fails (`clipped_text`). Clipped elements without text are treated as decoration,
  so a cut-off image or drawing is not caught.
- Cards run with scripts off and may load only files below their asset root. Report paths are
  relative or bare names, with `sha256` for each checked image and card.
- `release-package` passes its package directory as `asset_root` and `base_dir`, so a card there
  can load `../media/...` and its report names files relative to the package.

## 2026-12-24: Contrast phrasing across a series, and HowlProof start errors

- `check_series_diversity` adds an advisory `SERIES_REPEATED_CONTRAST_PHRASING` warning:
  `>= 4` active posts and a share of `>= 0.5` with a contrast phrase outside hashtag
  lines. Matching is by fixed English patterns, so read the examples before rewriting.
  Lint findings for ordinary text are unchanged.
- The `not_x_but_y` and `formulaic_contrast` expressions no longer hang on long runs of
  whitespace. Before, "not only" followed by 400 spaces took over four seconds.
- A missing working directory is now reported as such by `evaluate` and `acquire`. The
  interpreter hint from #61 is kept when the executable exists and the `FileNotFoundError`
  does not name another path.

## 2026-12-22: Campaign visual DOM-QA, derived Markdown docs, and release-package CLI

Integrated campaign visual QA and release-package workflows directly into `howlwriter linkedin`:

- `howlwriter.linkedin.visual_qa` adds optional offline headless-Chromium DOM-QA
  (`playwright_available`, `check_html_dom_qa`, `run_dom_qa`, and `build_qa_report(..., html_entries=...)`)
  covering viewport overflow, label overlaps, SVG line-label collisions, and true segment-vs-AABB
  `[data-qa-pill]` overlaps against `<polyline>`/`<path>` geometry via `getScreenCTM()`, degrading
  cleanly (`status="skipped"`, `passed=None`, `reason="playwright_unavailable"`) without Playwright or Chromium.
- `howlwriter.linkedin.release_package` adds canonical derived doc generators
  (`render_all_posts_markdown`, `render_calendar_markdown`, `generate_campaign_docs`) and a
  seal-last workflow (`seal_and_verify_campaign`) that verifies all required non-symlink reports
  exist before writing `MANIFEST.json`, then runs manifest verification and isolated negative controls.
- `howlwriter linkedin visual-qa` and `howlwriter linkedin release-package` expose both workflows
  through the CLI (`howl.result/v1` envelopes, exit `3` when blocked) and `howlwriter interop --json`.

## 2026-11-15, session 1 (Claude Fable 5.2): M0 and M1

State at the end of the session

- Branch: `feat/linkedin-publisher`, created from main `83ad4eb`. Committed locally. Not pushed.
- Current milestone: M1 is VERIFIED and waiting at its gate for owner review. M2 is the
  next milestone and is not authorized yet.
- Nothing was pushed, merged, published, or created remotely. No LinkedIn or GitHub API
  was contacted. No private repository was created.

What was done

- M0: audited HowlWriter and HowlProof from the local checkouts; wrote ARCHITECTURE,
  DECISIONS, THREAT_MODEL, RUNBOOK and ROADMAP.
- M1: package `howlwriter.linkedin` (models, config, store, scheduler, checks, service,
  publisher), command group `howlwriter linkedin`, two JSON Schemas, 199 tests in
  `tests/linkedin/`.

Test evidence (final working tree, Python 3.14.4, one process, low priority)

| Run | Command | Result |
| --- | --- | --- |
| Baseline on main | `pytest -q -m "not contract" --ignore=tests/docs` | 1,935 passed, 11 skipped, 17 failed, 228 s |
| New tests | `pytest tests/linkedin -q` | 199 passed, 18 s |
| Final regression | `pytest -q -m "not contract" --ignore=tests/docs` | 2,134 passed, 11 skipped, 17 failed, 254 s |
| CI lint gate | `flake8 src/ --select=F821,F401` | clean |
| Full flake8 on new code | `flake8 src/howlwriter/linkedin src/howlwriter/cli/commands/linkedin.py` | clean |
| Python 3.11 | `python3.11 -m compileall` on new code and tests | compiles |

The 17 failures are identical before and after. They are in
`tests/publishing/test_campaign_final_release_qa.py` and
`tests/publishing/test_campaign_season_02_qa.py`, which are excluded from version control
on this machine and look for local release folders that do not exist. No tracked test fails.

Not run: browser tests (`tests/docs`), the HowlPlane contract job, and the test suite
under Python 3.11 to 3.13 (CI covers those after a push). The new tests were executed on
3.14 only.

Test impact assessment

- Behavior changed: a new command group and package. One existing file changed
  (`cli/main.py`, two lines to register the command).
- Existing tests touching it: `tests/cli/test_interop.py` enumerates every command from
  the live parser and still passes; a new test confirms the new commands appear there.
- `tests/publishing/test_linkedin_campaign_export.py` still asserts that `linkedin` is not
  a `publish --to` destination. That remains intended (DECISIONS D2).
- No obsolete or duplicate tests found. No tests removed.

Things a later session must know

1. `RefuseAllVerifier` and `RefuseAllGate` are the shipped defaults. M2 replaces the
   verification side, M3 the approval side. Do not add an approve command before M3.
2. Items in DECISIONS D12 are unverified claims. Verify them from official documentation
   at the start of M2 and M4.
3. The shared cross agent journal entry is
   `2026-11-15-howlwriter-linkedin-publisher-m0-m1` in `~/.ai-context/journal/`.
4. Untracked `.task_runs/` existed before this work and was left alone.

Next authorized step

None until the owner reviews M1. Recommended next: authorize M2, starting with a deep read
of HowlProof's evaluators and bundle format.

## 2026-11-16: M2 HowlProof integration (verified, at gate)

Authorization: the owner replied "Continue as recommended" to the M1 report. The M1 report
recommended starting M2 with a deep read of HowlProof. That was taken as authorization for
M2 only. It was not taken as authorization to push, so the branch is still local.

What was done

1. Read HowlProof 0.2.0b1 in depth: command line, exit codes, configuration model, verdict
   derivation, evidence bundle format, `secrets.scan`, `research.claims`, `docs.claims`,
   `publication.*`, `acquire`. Ran the real program on a scratch post package to see its
   actual output before writing any adapter code.
2. Decided the split of work between HowlProof and HowlWriter (DECISIONS D13 to D19).
3. Implemented `content_checks.py`, `howlproof.py`, `verification.py`, the `verify`
   command, the report schema, the `verification_max_age_days` setting, and the starter
   contract written by `init`.
4. `attach_verification` now also refreshes a report on an approved or scheduled post;
   new `withdraw_verification` records a blocked result and fails closed.
5. No change to the HowlProof repository.

Test evidence (final working tree, Python 3.14.4, one process, low priority, HowlProof
0.2.0b1 on PATH)

| Run | Command | Result |
| --- | --- | --- |
| LinkedIn tests | `pytest tests/linkedin -q` | 330 passed, 30 s (199 from M1, 131 new) |
| Of which real HowlProof | `pytest tests/linkedin/test_howlproof_contract.py -q` | 20 passed |
| Final regression | `pytest -q -m "not contract" --ignore=tests/docs` | 2,265 passed, 11 skipped, 17 failed, 278 s |
| CI lint gate | `flake8 src/ --select=F821,F401` | clean |
| Full flake8 on M2 files | new modules, the command module and the new test files | clean |
| Python 3.11 | `python3.11 -m compileall` on the package and tests | compiles |
| Live link check | `verify --allow-network` on a scratch post linking `https://example.com/` | REACHABLE, run once by hand |

The 17 failures are the same untracked local release tests as in the M1 baseline. No
tracked test fails.

Not run: browser tests, the HowlPlane contract job, Python 3.11 to 3.13 test runs. The
real HowlProof tests are skipped wherever HowlProof is not installed, which includes
HowlWriter's CI.

Test impact assessment

- Behavior changed: new `verify` command; `init` creates three more entries
  (`howlproof.post.yaml`, `claims/`, `verification/`); `attach_verification` accepts
  approved, scheduled and failed posts; one new configuration key with a default.
- Existing tests: all 199 M1 tests pass unchanged. None was edited or removed.
- New coverage: happy path, each verdict, every error exit, forgery and staleness of
  reports, lifecycle effects, the publish gate, and each deterministic rule with a
  defective and a clean input.
- Gap: exit 3, exit 4, timeouts and redirect handling are exercised with a scripted
  stand-in only.

Mistakes made and caught during this session

- A one off script used to wrap long lines turned one parenthesized condition into a
  tuple (always true) and one subscript into a tuple key. The tests failed immediately and
  both were fixed by hand; the files were then scanned for the same pattern.
- The private address pattern missed an address followed by a full stop. Found by a test,
  fixed, and a regression case added.
- The local path pattern matched paths inside public web addresses. Found by a test, fixed.

Things a later session must know

1. The report is tamper evident, not signed. Do not let M3 treat "the report verifies" as
   trust. Options are in DECISIONS D16.
2. M3 must show `outcome.limitations` to the approver and record what was accepted, and
   must decide what a refreshed report means for an existing approval (D17).
3. `VerificationGate` exists but nothing installs it. `RefuseAllGate` is still the default
   and there is still no approve or publish command.
4. Scratch repositories used for manual checks were under the session scratch directory
   and are not part of the repository.

Next authorized step

None. Stop at the M2 gate. Recommended next: owner review of M2, a decision on pushing the
branch, then M3 (human approval), which needs the private repository to exist.

## 2026-11-16: M3 human approval (built locally, live run blocked)

Authorization: the owner replied "continue" to the M2 report. That report named M3 as the
next milestone and listed pushing the branch and creating the private repository as
separate decisions. "continue" was taken as authorization for M3 work that stays local.
Nothing was pushed and no repository was created.

What was done

1. Decided how approvals are authenticated and where identity comes from (DECISIONS D20
   to D25), closing the questions D16 and D17 left open.
2. Added `approval.py`: trust settings and run identity from the environment, approval
   and schedule records with HMAC-SHA256, `ApprovalVerifier`, `ApprovalGate`,
   `publish_gates`, `ApprovalService` (`review`, `approve`, `authorize_schedule`).
3. Added commands `review`, `approve`, `authorize-schedule`; setting
   `approval_max_age_days`; two record schemas; `approvals/` in `init`.
4. `verify` on an approved post now also withdraws it when the new report lists a
   limitation the approval did not accept.
5. Added a workflow template under `docs/linkedin-publisher/workflows/`.
6. Updated four older tests whose wording said approval did not exist yet. The behavior
   they protect (refusal without a trusted verifier or gate) is unchanged.

Mistake caught by the tests: a command line test assumed the real clock was far from the
test clock. It was the same day, so the command approved instead of refusing. The test now
uses the real clock throughout.

Not done, and why

- The workflow has not run on GitHub: no private repository exists. M3 stays IN_PROGRESS.
- GitHub variable semantics and secret exposure rules were not re-verified (D12).

Next: owner decisions listed in ROADMAP M3 and the session report.

## 2026-11-17: pull request, private repository

Authorization: the owner replied "Do all recommendations" to the M3 report. Those were:
open a pull request, create the private repository with only the approval workflow and
an empty queue (the owner adds the key and account ID), and hold M4 until a real
approval run has been observed.

What was done

1. Scanned the branch diff for personal data and secrets (none), pushed
   `feat/linkedin-publisher`, opened pull request #43.
2. Pinned `actions/checkout` (v7.0.1) and `actions/setup-python` (v7.1.0) by commit in the
   template, with a test that keeps every action pinned.
3. Created `howlcipher/howlwriter-linkedin-private` as private (confirmed through the API),
   pushed the `init` layout, the workflow and a README, and set the non-secret variable
   `HOWLWRITER_COMMIT`. GitHub lists the workflow as active.
4. Observed that branch protection is unavailable for this private repository on the free
   plan (HTTP 403) and corrected the runbook, which had asked for it.

Not done: the approval key and approver ID are for the owner to set; no workflow run was
started; M4 not started.

## 2026-11-17: pre-merge review fixes

Authorization: the owner said "Merge and continue". The shipping rules require an
independent review before a merge, so one was run on PR #43 (medium depth). It reported
nine findings; all were checked against the code and seven were defects:

1. Local `reschedule` and `reschedule-all` moved approved posts and kept the approval,
   but the approval gate then blocked them. They now refuse; approved posts move only
   through `authorize-schedule` (`authorized=True` internally).
2. The approval's own slot and every older schedule authorization stayed valid, so a
   superseded slot could be replayed. Now only the newest authenticated authorization
   counts (ordered by `authorized_at`, then the same second collision suffix). More than
   200 records blocks instead of silently ignoring the rest. Deleting the newest record
   is a documented limit (THREAT_MODEL 18).
3. The link check on approval records ran on the resolved path and never fired. It now
   checks each component of the path as written.
4. A dry run returned DRY_RUN before the gates ran. It now reports BLOCKED with reasons.
5. A stop between saving the closed post and updating the ledger left an INTENT entry
   that kept the day used. Recovery now copies the post's closed outcome to the ledger.
6. `verify` decided from a snapshot taken before HowlProof ran without the lock. It now
   refuses to attach or withdraw when the post's revision changed; the report is kept.
7. Shared helpers: `_VERDICT_RANK` and `_dump` are imported instead of duplicated.

The double slot check on FAILED reschedule was removed as part of fix 1. Tests: eight new
regression tests; ten older tests that moved approved posts locally were changed to use
unapproved dated drafts, `authorized=True` (standing in for the workflow) or a direct
file edit (the untrusted move the gate must catch).

## 2026-12-18: Engineering Field Notes V2 dogfood and reusable QA helpers

Built the V2 publication package (`LINKEDIN_CAMPAIGN_ENGINEERING_FIELD_NOTES_2026_12_V2/`)
covering Dec 22, 2026 through Jan 6, 2027, and landed three reusable helpers in
`howlwriter.linkedin`:

- `content_checks.check_series_diversity` now warns on collapsed post-length variance
  (`SERIES_WORD_COUNT_COLLAPSED`, `>= 5` active posts within a `<= 20`-word span) and
  repetitive closing-sentence cadence (`SERIES_REPEATED_CLOSING_CADENCE`, `>= 70%`
  question endings or repeated closing two-word lead-in + terminal punctuation).
- `visual_qa` adds zero-dependency image header/dimension/aspect checks plus optional
  Pillow-backed `360px` mobile previews, contact sheets, and JSON QA reports.
- `release_package` builds SHA-256 campaign manifests tied to
  `models.content_fingerprint` and validates clean vs. tampered negative-control copies.

Operational lessons recorded from the V2 build:

1. **Seal manifests last:** generate `MANIFEST.json` only after every `VERIFICATION/`
   report (`NEGATIVE_CONTROL_RESULTS.md`, `ADVERSARIAL_REVIEW.md`) is written, then run
   isolated negative-control checks in a temporary copy without mutating the sealed tree.
2. **Browser DOM-QA over static Pillow layout:** sequential headless Chromium rendering
   with `page.evaluate()` checks for overflow, bounding-box overlaps, minimum font sizes,
   WCAG contrast, and SVG `[data-qa-pill]` rectangles against polylines eliminates visual
   collisions that Pillow pipelines miss.
3. **Single source of truth for hashes and snippets:** generate `ALL_POSTS.md` directly
   from canonical post data and derive quoted `content_fingerprint` digests and line
   ranges from executed verification scripts (`verify_demos.py`) rather than hand-copying.
4. **Public SHA and lockfile hygiene:** pin every GitHub citation to a verified 40-char
   `origin/main` commit SHA returning HTTP 200; never link public GitHub URLs to local
   `.git/info/exclude` files (`uv.lock` returns 404 on GitHub and predates `reportlab`).
5. **SPA reference alignment:** raw HTTP 200 is not enough for JS-rendered pages (e.g.,
   AWS Builders' Library returns `references-details-empty` until rendered in Chromium).
6. **Local Python 3.14 runtime note:** system Python 3.15 broke `.venv`'s `python3.14`
   symlink; run pytest with uv's Python 3.14 and `PYTHONNOUSERSITE=1` to avoid a broken
   user-site `langsmith` pytest plugin.

## 2026-12-24: Campaign visual QA and release packaging finished

`howlwriter linkedin visual-qa` and `howlwriter linkedin release-package` now cover what the
V2 build did by hand. The package is sealed last, after every report exists, and an untouched
copy and several tampered copies are verified before the command reports success.
`ALL_POSTS.md` and the word counts in the calendar are generated from the posts. No real
campaign has been packaged with these commands yet.

Behaviour to know when returning to an older package:

- `--verify-only` also judges a visual QA report that the manifest does not list.
- A package sealed earlier can report `DERIVED_DOC_DRIFT` when one of its posts has to be
  fenced in `ALL_POSTS.md`. Run it once with `--generate-docs`.
- Outputs of `visual-qa` may not lie inside the package's `media/` or `html/` folders. Move
  previews and contact sheets of earlier runs out of them.

Lessons:

1. **Boxes are not what a reader sees.** Checks on element boxes and font boxes refused 21 of
   45 good cards in a review and passed several broken ones. The check now compares the ink of
   letters, and counts a line only where it is painted and visible.
2. **Collect cards in both directions.** Every rule was tuned against a set of good and bad
   cards, looked at by eye first. A rule that only has bad examples grows false alarms.
3. **Say what was not judged.** Everything the check cannot measure ends up in a problem or a
   note, so that a pass never hides it. The README lists the limits.
