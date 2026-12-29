# HowlWriter

[![CI](https://github.com/howlcipher/howlwriter/actions/workflows/ci.yml/badge.svg)](https://github.com/howlcipher/howlwriter/actions/workflows/ci.yml)

A writing, editing, humanization, research, citation, provenance, and
verification system built to work with [HowlPlane](https://github.com/howlcipher/howlplane).

## What this is

HowlWriter applies HowlPlane's control-plane philosophy to writing instead
of software engineering:

```
PROPOSE -> CHALLENGE -> EVALUATE -> VERIFY -> REVISE -> AUTHORIZE -> OUTPUT
```

Given a draft, HowlWriter can lint it against configurable style rules,
detect (and, only when explicitly configured, safely rewrite) common
LLM-writing habits, critique it without rewriting it, extract candidate
factual claims, track which sources support which claims, format citations
in APA 7, MLA 9, Chicago, IEEE or Harvard, learn an author's voice from a corpus of their own writing,
check whether a rewrite preserved the original's meaning, and run the
whole workflow through a local web interface.

It is **not** another prompt-in-prose-out wrapper. AI models are meant to
be components inside a controlled process where drafts can be proposed,
criticized, researched, fact-checked, rewritten, and verified before being
called finished -- and this version already has a real, working
deterministic core that everything model-backed will plug into. See
[docs/vision.md](docs/vision.md) for the full ambition.

## Why it exists

Humanization here does **not** mean beating AI detectors -- they're
unreliable and are never treated as a measurement in this codebase (see
[docs/humanization.md](docs/humanization.md)). It means producing writing
that reads as authentically human and, when a voice profile exists, as
that specific author. Fact-checking and provenance are first-class, not an
afterthought: HowlWriter never invents a statistic, quotation, author,
date, or citation to fill a gap it can't verify (see
[docs/provenance.md](docs/provenance.md) and
[docs/citations.md](docs/citations.md)).

## Relationship to HowlPlane

HowlWriter defines writing-domain capability contracts and a real
deterministic core. HowlPlane -- or any other runtime a caller wires in --
supplies model execution, provider routing, retries, and orchestration.
HowlWriter never calls a model API itself: every capability that needs one
is a typed `Protocol` with an unconfigured default that fails loudly and
specifically (`ModelRoleNotConfiguredError`) instead of faking a result.
This repository is fully usable standalone for its deterministic
subsystems (linting, citations, provenance, voice statistics, meaning
preservation, red pen) and degrades honestly, never silently, for
model-backed ones. See [docs/architecture.md](docs/architecture.md) and
[docs/howlplane-integration.md](docs/howlplane-integration.md) for the
full boundary, including two integration gaps on HowlPlane's side that
this project surfaced but does not attempt to patch itself.

**Native bounded path (exception to the above).** `howlwriter native` is
the one Writer path that calls a provider directly, and it does so only
through [howl-provider-core](https://github.com/howlcipher/howl-provider-core)
(pinned to `9bf1f78`, shared with HowlCreate and HowlDream for credential redaction):
one operator-declared remote command per request, no shell, a private
temporary working directory, an allowlisted environment, a timeout, an
output cap, and `HOWL_FORBID_LOCAL_INFERENCE` enforced on the child. It
never launches a coding agent and never touches files other than the ones
named on its command line. The HowlPlane agent-backed roles above remain
available and unchanged for the other subcommands.

This repository is adopted by HowlPlane through the committed
[`.ai-project.toml`](.ai-project.toml) manifest, validated against
HowlPlane's own `ai project validate`.

## Architecture

```
src/howlwriter/
├── domain/       Document, Claim, Source/Evidence, ProvenanceGraph,
│                 VoiceProfile, WritingReport, SourceAuthority
├── config/       Layered config: defaults -> mode -> user -> project -> request
├── linting/      Deterministic, configurable style-rule engine
├── humanize/     Humanization detection + model-backed Humanizer contract
├── editing/      Whitespace/heading normalization + model-backed editing seam
├── redpen/       Criticism, not rewriting
├── facts/        Heuristic claim extraction + verification
├── research/     Crossref / arXiv scholarly retrieval, source integrity,
│                 SSRF defense, and semantic authority classification
├── citations/    APA 7, MLA 9, Chicago, IEEE and Harvard formatters
├── voice/        Voice corpus profiling: build a private personal voice
│                 from a corpus of your own writing (voice/corpus/), plus
│                 the original deterministic corpus-stats learner
├── review/       Meaning-preservation review
├── output/       Safe local deliverable management and collision protection
├── rendering/    Multi-format rendering (Markdown, APA 7 DOCX, PDF, combined)
├── publishing/   Destination-neutral publishing & native Google Docs adapter
├── integration/  The shared model-backed-role seam
├── pipeline/     The `howl` end-to-end pipeline
├── academic/     Researched academic paper pipeline
├── evaluation/   Empirical benchmarking, fairness baselines, and judging
├── web/          FastAPI + React local web application
└── cli/          argparse CLI, one subcommand per capability
```

See [docs/architecture.md](docs/architecture.md) for the full walkthrough.

## MVP status

**Real, deterministic, and tested today:**

- The domain model, including a genuinely queryable `ProvenanceGraph`
- Layered configuration
- The style-lint engine, built-in rule families for AI-style patterns
- Humanization detection (reuses the lint engine) and the model-backed
  Humanizer with minimal-edit / zero-change contract
- Voice profile loading and prompt injection, for both hand-authored
  profiles and corpus-derived personal voices
- Writing-mode support (LinkedIn, academic, technical, casual, ...)
- Whitespace/heading normalization (`PassthroughEditor`). Code, line breaks and hashtags stay as they are
- Red Pen (deterministic critique, never auto-rewrites)
- Heuristic claim extraction (every claim starts `UNVERIFIABLE`, honestly)
- Citation formatters for APA 7, MLA 9, Chicago 18 (author-date), IEEE and
  Harvard, including missing-metadata warnings ([docs/citations.md](docs/citations.md))
- The voice corpus-stats learner
- Voice Corpus Profiling: corpus discovery, safe DOCX/ODT/RTF/HTML/TXT/MD
  extraction (PDF via the optional `corpus` extra), academic-apparatus
  cleanup, corpus-quality and context classification, deduplication and
  revision grouping, ~35 deterministic style features, a stable
  train/holdout split, holdout validation, and the private local voice
  registry under `~/.howlwriter/voices/`
- Personal Voice Intelligence ([docs/voice-intelligence.md](docs/voice-intelligence.md)):
  a read-only, resumable, incremental scanner for a mounted drive with
  mandatory per-component directory exclusions; content-based categories and
  provenance-based authorship proposals with an attestation workflow (CLI,
  worksheet, web UI); separate `<identity>-academic` and
  `<identity>-professional` profiles built only from attested documents;
  optional ChatGPT-export evidence kept as low-weight supporting evidence; and
  two independent, empirically calibrated scores (`howlwriter evaluate`):
  Human Naturalness and Personal Voice Match, both percentiles that are
  withheld when the evidence cannot support them, plus voice-drift findings
  and before/after comparison with meaning, factual, citation and requirement
  checks
- Meaning-preservation review: fixed rules compare each changed sentence with the one it
  was (figures and units, names, who says or does it, certainty, negation, quantities,
  conditions, order, causes, obligations, sentences left out), and a second model reads both
- Native structured copy path (`howlwriter native`): Dream-native request intake,
  one bounded howl-provider-core call, a fidelity-checked `howlwriter.copy_package/v1`
  with `FACTUALLY_PRESERVED` / `FACTUAL_REVIEW_REQUIRED` / `FACTUAL_UNIT_DRIFT` /
  `FACTUAL_CONFLICT` per proposal
- The full `howl` pipeline and the CLI subcommands (`howlwriter --help` lists them)
- Local web application (FastAPI + React) with source/claim/verification and publishing UI
- Deterministic local output management under `output/` with path-traversal prevention, collision safety, and `publication-manifest.json`
- Multi-format deliverable renderers: Markdown with frontmatter, APA 7 DOCX (running head, hanging indents, tables, hyperlinks), PDF (Playwright headless Chromium with ReportLab fallback), and `CombinedDocument` for multi-section assignments
  PDF exports fall back to ReportLab Platypus when Chromium is unavailable, with wrapped prose,
  headings, tables, local Markdown figures, and explicit `<!-- pagebreak -->` blocks.
  DOCX preserves prose immediately after headings, embeds local Markdown figures, and preserves fenced command lines.
  It also honors those page breaks. For relative figure paths, pass `RenderContext(metadata={"asset_base_dir": "/path/to/manuscript"})`.
  The fallback uses standard PDF Times, Helvetica, or Courier fonts; it does not promise
  pixel parity with Chromium or substitute evidence for missing image files.

- Source and citation integrity verification (`howlwriter sources verify`) with per-hop redirect SSRF defense (blocking private/loopback/cloud-metadata IPs, loop detection, hop limits), socket peer IP verification against DNS rebinding, bounded streaming retrieval (capped at 1 MiB for HTML, uninspected for binaries), and DOI metadata matching with hybrid title similarity against Crossref and DataCite (data sets, software, arXiv). A DOI is called invented only when doi.org says that it does not exist
- Semantic source authority classification (`PRIMARY_LAW`, `STANDARD`, `GOVERNMENT`, `SCHOLARLY`, `VENDOR_PRIMARY`, etc.) and context-sensitive topic prioritization
- Destination-neutral artifact publishing architecture with human authority gating, and native Google Docs publishing (`howlwriter google auth/status/logout`, `howlwriter publish`) with narrow scopes and plain-text replace/append modes (these do not preserve tables, images or formatting in an existing document)
- Assignment-materials intake (`howlwriter paper --materials-dir`) with a typed material ledger, requirement extraction from instructions/rubrics, local reference evidence with honest provenance and evidence depth, and visible research-failure diagnostics

**Explicit typed interfaces, unconfigured by default (never faked):**

- Model-backed rewriting (`HumanizerRewriter`), prose-level editing
  (`Editor`'s model mode), claim verification (`ClaimVerifier`), research
  (`Researcher`), qualitative voice analysis (`VoiceAnalyzer`), abstract
  corpus style analysis (`voice_analyst`), and semantic meaning
  comparison (`ModelMeaningReviewer`)
- Drafting from nothing (`WRITER`) has no deterministic path at all

**Deferred entirely, named rather than half-built:** folders for commands other than
`lint` and `evaluate`.

## Installation

```bash
# Core only
pip install -e ".[dev]"

# With local web application dependencies
pip install -e ".[dev,web]"

# With full publishing and export dependencies (DOCX, PDF, Google Docs)
pip install -e ".[dev,web,publish]"
```

The development extra includes `httpx2` for the Starlette test client.
Runtime `httpx` remains available for existing integrations.

## Configure model roles

`howlwriter writer --help` describes model setup. Install HowlPlane in the
same Python environment (`pip install 'howlwriter[plane]'`; `howl install`
does this), or set `HOWLPLANE_ROOT=/path/to/howlplane` to its source
checkout (HowlPlane's own `HOWLPLANE_HOME` is a fallback when no installed
HowlPlane can be imported). Explicitly select an installed, authenticated provider before
starting Writer, for example `HOWLPLANE_ROLE_WRITING_WRITER=claude_code`.
The default registry reads exported environment bindings once per process;
configuration files are not automatically loaded for role bindings.
See [HowlPlane integration](docs/howlplane-integration.md) for other roles,
source layouts, and setup details. Missing setup produces an actionable error
and exit status 2; a chosen model with no HowlPlane to run it exits 1.

For a local academic draft with a named voice, put the title and topic in
`assignment.yaml` and supply a vetted source packet:

```bash
howlwriter --provider local --local-model qwen2.5:7b-instruct paper assignment.yaml \
  --identity student --sources sources.json --format md,docx,pdf --save-artifacts
```

Supply enough usable sources to meet the assignment minimum when working
offline. Each evidence excerpt should say what was observed live, what was
tested with a fixture or predicate, and what is still planned. A review
verdict remains necessary for unsupported claims and exact identifiers.
Academic reference exports keep each entry in one paragraph. Word and PDF
apply double spacing and a half-inch hanging indent. Verify uncertain
publication metadata with `howlwriter citations verify` before handoff.

## Using HowlWriter from an AI agent

Agents (Claude Code, Codex, Antigravity, scripts) can drive the CLI and the
local web API: choose the model with `--provider`, read `--json` output and
exit codes. Decisions that belong to the owner (who wrote a document, what
counts as their writing, sending private evidence to a remote model) refuse
without a terminal unless the agent relays the owner's word with
`--owner-confirmed`. See [docs/agents.md](docs/agents.md) and
[AGENTS.md](AGENTS.md).

## Using the CLI

```bash
# Deterministic style lint
howlwriter lint draft.md
howlwriter lint drafts/ notes.md        # several documents, or a folder with its subfolders

# Humanization findings (and, only with --apply, safe banned-word substitutions)
howlwriter humanize draft.md
howlwriter humanize post.md --mode linkedin
howlwriter humanize post.md --mode linkedin --voice-profile ~/.howlwriter/voice.json
howlwriter humanize post.md --mode linkedin --voice jane

# Run the full editorial pipeline
howlwriter howl draft.md --mode linkedin

# Say what to change. Facts stay as they are.
howlwriter howl proposal.md --instruction "Shorten to 90 words and use the active voice."

# Criticism, not rewriting
howlwriter red-pen draft.md          # or: howlwriter critique draft.md

# Real, deterministic claim extraction (every claim starts UNVERIFIABLE)
howlwriter fact-check draft.md --material notes.md

# Citations from collected source metadata: apa7, mla, chicago, ieee or harvard
howlwriter cite apa7 sources.json --form in-text
howlwriter references mla sources.json --markdown

# Was this source actually retrieved?
howlwriter sources sources.json

# Learn a voice profile from an author's own writing (plain text, no model)
howlwriter voice learn post1.txt post2.txt --author "Jane Doe"

# Build a private personal voice from a real corpus of your own documents.
# Stored in ~/.howlwriter/voices/, never committed, no passages retained.
howlwriter voice build --name jane --source ~/Documents/writing --recursive
howlwriter voice inspect jane
howlwriter voice rebuild jane
howlwriter voice list

# Personal Voice Intelligence: scan a mounted drive (read-only, exclusions
# enforced before traversal), attest authorship, build context profiles, and
# score documents. See docs/voice-intelligence.md.
howlwriter voice scan --identity william --source "/path/to/mounted-drive/"
howlwriter voice review --identity william --interactive
howlwriter voice build-identity --identity william --profiles academic,professional
howlwriter evaluate paper.md --mode academic --voice william-academic
howlwriter evaluate drafts/ --mode academic              # one line per document
howlwriter evaluate original.md --compare revised.md --identity william --auto-voice
howlwriter voice sync --identity william
howlwriter voice legacy-reconcile --identity william      # recover sources behind old profiles
howlwriter voice review --identity william --groups       # review related documents together
howlwriter voice workshop --identity william              # answer short prompts to fill evidence gaps
howlwriter humanize draft.md --mode academic --identity william   # automatic context profile

# Native structured copy rewriting: Dream export -> request -> copy package.
# The package (howlwriter.copy_package/v1) is consumed directly by
# `howlcreate develop --from-writer`; schemas live in src/howlwriter/schemas/.
howlwriter native request --from-dream candidate.json --spec copy-spec.json --out request.json
howlwriter native write --request request.json --command-config remote.json --out package.json
# Record an operator edit without crediting Writer with the wording
howlwriter native amend --request request.json --package package.json \
  --item hero --text "..." --reason "restore canonical unit"
# Deterministic factual fidelity: numbers stay bound to what they count
# (exit 4 on FACTUAL_UNIT_DRIFT / FACTUAL_CONFLICT / FACTUAL_REVIEW_REQUIRED)
howlwriter native check --source before.txt --proposal after.txt --evidence canonical.txt

# Compare meaning between two files (e.g. before/after a rewrite)
howlwriter finalize original.md revised.md

# Academic paper / assignment writing from a typed specification
howlwriter paper assignment.yaml --out paper.md
howlwriter paper assignment.yaml --out paper.md --deterministic

# Assignment folder: instructions/rubrics become requirements, readable
# reference documents become local evidence, everything else is inventoried
howlwriter paper assignment.yaml --materials-dir ./assignment-materials --save-artifacts

# Prune old diagnostic run records (dry-run unless --yes is given)
howlwriter runs prune --older-than-days 90
howlwriter runs prune --keep-latest 1000 --yes

# Multi-format academic production (Markdown, APA 7 DOCX, PDF)
howlwriter paper assignment.yaml --format md,docx,pdf --output-dir output/ --verify-sources

# Verify source operational reachability, SSRF protection, and DOI metadata
howlwriter sources verify sources.json

# Google Docs authentication, status, and logout
howlwriter google status
howlwriter google auth
howlwriter google logout

# Publish verified deliverables to Google Docs or cloud storage
howlwriter publish draft.md --to google-docs --title "Research Analysis" --folder <folder-id>
# Change one section and keep the rest: shows the difference and asks before it sends.
howlwriter publish draft.md --to google-docs --update-doc <doc-id> --section "Results" --allow-unverified
# Replace the whole document with plain text.
howlwriter publish draft.md --to google-docs --update-doc <doc-id> --update-mode replace
howlwriter paper assignment.yaml --format md,docx,pdf --publish google_docs

# Outline-guided authorship: write from your ideas, claims, structure and
# sentences. The more you supply, the less the model is free to invent.
howlwriter outline validate post.yaml     # check it, and see the freedom level
howlwriter outline show post.yaml
howlwriter howl --outline post.yaml --provenance
howlwriter paper --outline paper.yaml --provenance-level full
```

Outline mode reports, deterministically and without asking the model, whether
your verbatim passages survived, whether every required point is represented,
and whether your ordering held. The report ends with what you have to look at:
warnings, what only you can add, and every fact that the model added. `--provenance` writes a local, gitignored record
of every model call including the exact prompt HowlWriter sent. See
[docs/outline-authorship.md](docs/outline-authorship.md) and
[docs/provenance.md](docs/provenance.md).

`howlwriter writer <prompt>` drafts prose from notes using the configured Writer role. `--mode` names the kind of text (`linkedin`, `technical`, `email`, `academic` and others); without it the writer goes by the prompt alone, and `--sources` makes it an academic text. The text goes to stdout or `--out`. What the author has to look at goes to stderr: facts that the model added, details that only the author knows, and the writer's own warnings. `--json` gives an AI tool all of this in one object, with the text, what the writer assumed and at most one question; the text never waits for the answer. If `preferred_identity` is set and has a voice profile for the kind of text, that voice is used without being asked for (`--voice NAME` names another, `--no-voice` turns it off). A remote model gets the measured traits of the profile, never its name, your sentences or your own notes in it. `howlwriter research <query>` retrieves scholarly sources. When no model providers are wired in, model-only roles exit with a clear `ModelRoleNotConfiguredError` message rather than doing nothing silently. See [docs/academic-paper.md](docs/academic-paper.md) for details on academic workflows.

### Empirical Benchmarking & Evaluation

```bash
# Audit evaluator calibration, sensitivity gaps, and judge bias (Milestone 26.1)
howlwriter benchmark validate

# List all 36 evaluation cases across 11 categories
howlwriter benchmark list

# Test the benchmark itself with prepared texts (no model, no cost, says nothing about a system)
howlwriter benchmark run --suite core --mock-models

# Compare the systems with your model (uses its quota)
howlwriter --provider claude benchmark run --suite core --baseline raw_model,strong_prompt,howlwriter_full --repeat 3

# View Markdown summary of the last benchmark run
howlwriter benchmark report

# Compare a current run against a reference run to detect regressions
howlwriter benchmark compare --current output/evaluation/benchmark-results.json --reference reference.json
```

See [docs/evaluation.md](docs/evaluation.md) for details on metric calculations, baseline fairness, and judging independence.

### Reliability checks

`citations verify` (citation metadata against canonical records), `reply check`
(a reply against the post it answers), `assignment check` (a whole submission
package), `lint --workflow-leakage --genre ...` and `finalize --changes` check
accuracy, context and completeness without editing your text. A deliverable
with zero counted body words is `INCOMPLETE` even when the package sets no
minimum word count. The Google Docs publisher confirms a publication by
reading it back. See
[docs/reliability.md](docs/reliability.md) for the states, exit codes and limits.
The [academic discussion workflow](docs/reliability.md#academic-discussion-workflow)
covers shared body counts, voice-score thresholds, peer grounding and handoff.

## LinkedIn post queue (in progress)

`howlwriter linkedin` manages a private queue of LinkedIn posts in a directory you choose:
versioned post files, a validated schedule (one post per calendar day, America/Detroit and
08:30 by default), a persistent daily ledger, and a dry-run scheduling evaluation. It is
deterministic and needs no model.

```bash
howlwriter linkedin --repo ~/howlwriter-linkedin-private init
howlwriter linkedin --repo ~/howlwriter-linkedin-private add --title "Title" --text-file post.txt --date 2026-12-01
howlwriter linkedin --repo ~/howlwriter-linkedin-private queue
howlwriter linkedin --repo ~/howlwriter-linkedin-private evaluate
```

`howlwriter linkedin verify <id>` checks a post with the real HowlProof program (credential scan, declared
claims, absolute wording) and with deterministic checks for formatting, Unicode, links,
duplicates, privacy patterns and images, then stores a report. The verdict in the report
is HowlProof's own; a post is either eligible for human approval or blocked. Links are
contacted only with `--allow-network`, through `howlproof acquire`.

`howlwriter linkedin review <id>` shows exactly what an approval would cover. Approval itself is
recorded only by a GitHub Actions workflow you start yourself: it checks your numeric GitHub
account ID and writes an authenticated record that names the content, the verification report
and the limitations you accepted. An approved post moves to another day only through the same
workflow (`authorize-schedule`). That workflow is built and tested locally but has not run on
GitHub yet. Nothing here can contact LinkedIn: the transport is a later milestone. See [docs/linkedin-publisher/](docs/linkedin-publisher/ROADMAP.md)
for the roadmap, architecture, threat model, decisions and runbook.

Campaign visual QA and sealed release packaging are also available from the CLI (both emit
`howl.result/v1` under `--json`, exit `0` when ready, and exit `3` when blocked):

```bash
# Run deterministic image checks, optional Pillow previews/contact sheet, and optional Chromium DOM QA
howlwriter linkedin visual-qa --package-dir ./campaign --report ./campaign-visual-qa.json

# Derive ALL_POSTS.md and CALENDAR.md from post.txt, run visual QA, seal MANIFEST.json last, and verify
howlwriter linkedin release-package --package-dir ./campaign --spec spec.json --generate-docs --visual-qa

# Materialize active queue posts from --repo into a sealed campaign package of its own
howlwriter linkedin --repo ~/howlwriter-linkedin-private release-package --package-dir ./queue-package --from-repo --generate-docs --visual-qa

# Re-verify a sealed package and its isolated negative controls without modifying the tree
howlwriter linkedin release-package --package-dir ./campaign --verify-only
```

Optional Playwright DOM-QA checks, offline, viewport overflow, cut-off text (hidden or ellipsized
by an element's overflow, past the viewport, or too long for an input or textarea), label overlaps,
SVG line-label collisions, and SVG pill-box overlaps against polyline/path segments.

Labels are headings, `data-qa-label` elements and SVG text, `tspan` and `textPath`. Each word is
measured by its ink, not by the box of its font, and a turned word stays a turned box. Two labels
collide when the ink of their letters overlaps by more than 0.06em both ways. Words of one label may
overlap by 0.12em. Words that follow each other in one label or `<text>` may meet, because of
kerning, letter spacing or a letter that leans over. Vertical and curved text keeps the box of its
font, and a `data-qa-label` element counts with its whole box as well. The same text drawn twice
within 0.15em is a halo or shadow.

Lines are the visible strokes of `line`, `path`, `polyline`, `polygon`, `rect`, `circle` and
`ellipse`, and filled rects that are thin (0.25em or less) and at least five times as long. A line
or wave close to level with the text is an underline unless it reaches above the baseline. A stroke
painted under the text is a marker, not a defect, when the letters stand out from it (by about a
quarter in brightness) and one of these holds: it is close to level and its lower edge about reaches
the baseline; or it is at least half an em wide and is pale or holds the whole word. A line counts
only where it is not cut off or covered. Lines under a mask or clip path are not compared, and a
note says so.

What shows by about a fifth or less (21%) is faint. Such text is decoration unless it is painted
over the letters of another label, and such a line is ignored unless it cuts through letters. That
is the opacity times the difference between the colour and the colour below it, taken from the
largest step in red, green or blue. Where the colours cannot be told, as on a picture, a `<use>` or
a `::before` box, under a blend mode or colour filter, or on a page that is dark only through
`color-scheme`, only the opacity counts. The same holds for a card on which no label at all would
show.

Put `data-qa-decoration` on an element to leave it and everything inside it out of the label, line
and pill checks, for example a strike-through drawn on purpose or a dot grid made of dashed lines. A
note lists every such element. Not judged: arrow heads made with `marker`, arrows drawn as filled
polygons, lines made of HTML boxes or borders, and letters squeezed by `textLength`.

A rendered `iframe`, `frame`, `object`, `embed`, `canvas`, `video` or shadow root fails as
`unchecked_content`, because nothing measured what it shows. So does a `<use>` that draws text, and
a card that shows nothing but one flat colour, as a page does that its scripts would have filled. A
`<use>` whose target is not there, or lies in another file that the browser does not draw, is a
`missing_asset`. Text that does not fit on its `textPath` is cut-off text. Finite animations and
transitions are finished before anything is measured, and endless ones are stopped at their base
state. A note names up to three elements with `::before` or `::after` text (two or more letters or
digits, not counting CSS counters), and up to three with text under `clip-path`, `clip` or `mask`;
notes do not change the status. An element that is clipped inside the viewport and loses none of its
own text is treated as decoration, so check images and drawings by eye. Also not judged: whether
text has enough contrast, very small text, and text covered by another element. SVG `<animate>`
elements are not finished. Card scripts are not run, and a card with a `<script>` element gets a
note saying so.

The report's `status` is `passed`, `failed` or `not_executed`, and `passed` is true only for
`passed`. `not_executed` means nothing failed, but HTML cards were given and not all of them were
checked (for example without Playwright or Chromium), or there was no image or card to check.
`visual-qa` exits `0` only for `passed` and `3` otherwise. That includes a `--package-dir`,
`--html-dir` or repository with nothing to check; naming no input at all is a usage error and
exits `1`. Without Pillow, the previews and contact sheet are skipped, which does not change the
status by itself; images are then checked for completeness but not decoded (see below).

A card, and every file it loads, must lie below `--package-dir` (without it, below the card's own
directory) after symlinks are resolved. Anything else, including a remote URL, is a
`blocked_asset` failure. `release-package --visual-qa` uses its `--package-dir` for this, so a card
there can load `../media/...`.
Paths in a `visual-qa` report, including those quoted in messages, are relative to `--package-dir`
(else the current directory), or shortened outside it; a `release-package` report names files
relative to the package. Each checked image and card records its `sha256`.

Folders are searched at any depth, in any letter case. Below `html/` (or `--html-dir`), every
`.html`, `.htm` and `.svg` file is a card. Below `media/`, every `.png`, `.jpg`, `.jpeg`, `.gif`,
`.webp`, `.bmp`, `.tif`, `.tiff`, `.avif` and `.heic` file is an image, and every `.svg` file is a
card. Only PNG, JPEG and GIF images can be checked, so the other types fail. Symlinks in these
folders are not followed: each one, a `media/`, `html/` or `--html-dir` that is itself a symlink,
and any folder that cannot be listed is named under `unchecked`, and the run fails. A label is the
file's path inside the folder without its suffix, with `/` written as `-`. Files that would share a
label keep the suffix, and a number is added if they still match.

A note names the HTML, SVG, PNG and JPEG files of a package that lie outside `html/` and `media/`,
and HTML files in `media/`, because none of them were looked at. It leaves out `VERIFICATION/`,
files that a card loads, and files that `visual-qa` wrote. `--report`, `--contact-sheet` and
`--mobile-preview-dir` may not point below the package's `media/` or `html/`, because the next run
would read the output as an input.

`--package-dir` is always searched, also when `--image`, `--html` or `--html-dir` are given, and a
package file that is also named that way is checked once. `--repo` media is used only when none of
those options yields a file.

An SVG card whose root has absolute `width` and `height` is checked at that size instead of
`--viewport`; a side above 8192 px fails. An HTML card can state its size too, with `<meta
name="viewport" content="width=1200, height=627">`. When both are plain numbers from 200 to 4000, it
is checked at that size and a note says so; any other value keeps `--viewport`. An empty card fails,
and so does an SVG file that browsers do not draw: malformed XML, or a root without
`xmlns="http://www.w3.org/2000/svg"`. Pictures embedded as base64 `data:` URLs are checked like
files. A card also fails with `missing_asset` when a file it asks for is not there, and with
`broken_asset` when an image or font cannot be used.

An image fails when its data is incomplete. With Pillow it is also decoded in full, unless it is
already over a size limit, and a picture a card loads that Pillow cannot decode (for example an AVIF
or HEIC file it has no support for) is broken. Without Pillow only PNG, JPEG and GIF can be checked,
so any other raster picture a card loads (WebP, BMP, TIFF, AVIF, HEIC, ICO) is broken, even a sound
one. An image over a size limit is not opened for a preview or the contact sheet: its preview says
`error`, and the sheet lists it under `skipped`.

`--report`, `--contact-sheet` and `--mobile-preview-dir` never overwrite an input or a file that
`visual-qa` did not write, and two outputs may not be the same file. Such a run stops with exit `1`
before anything is checked or written. A report or PNG from a version before this rule carries no
mark, so move it aside first. An output that a card loads is refused too, after the cards are
inspected and before anything is written. An image that cannot be read or is damaged is a failed
item; its preview says `error`, and the contact sheet lists it under `skipped`.

### What `release-package` refuses

The manifest is **not signed**. It shows that a package is unchanged since sealing, not who sealed
it: anyone who can edit the package can also write a new manifest.

`release-package` does not seal when any of these hold:

- `ALL_POSTS.md` or `CALENDAR.md` exists and differs from a fresh render of the listed posts
  (`DERIVED_DOC_DRIFT`; regenerate with `--generate-docs`). The manifest names these documents, and
  verification renders them again, including one that was left off that list.
- The package holds a `post.txt` that no listed post claims. With `--from-repo`, any other unclaimed
  file below `POSTS/` or `media/` is refused too, for example after a post was archived. Remove the
  files or use an empty directory; nothing is deleted for you.
- A `--require-report` file is missing before the run, empty, a symlink, or a file that this run
  would replace. A `.json` report must be an object with
  `"passed": true`, `"ok": true` or `"status"` `"ok"` or `"passed"` (any letter case), and none of
  those three keys may say otherwise. Files it lists in `items` or `dom_qa.items` with a `path` and
  `sha256` must match what the package will hold after this run, and a report with `items` must
  cover every post's image. No report can list the manifest or, with `--visual-qa`, the QA report
  and `CREATED_BY_HOWLWRITER.json`, because this run writes them. A report that is not `.json`
  cannot be judged: it is accepted and recorded as `not_machine_readable`. Verification judges the
  recorded reports again. With `--visual-qa` the run writes its own QA report and then judges it, so
  that one need not exist before.
- The package holds `VERIFICATION/visual_qa_report.json`, this run does not write it anew (no
  `--visual-qa`), and it would not pass as a `--require-report` file: it says that it failed, is
  outdated or covers other images. `--verify-only` judges it too. Run again with `--visual-qa`, or
  delete the report.
- `--visual-qa` fails or did not run.
- A listed post is empty or holds only white space, format or control characters (`EMPTY_POST`).
- A post, image, alt text, required report or `--manifest` is named like a temporary file of this
  command (`.howlwriter-<32 hex digits>.tmp`; `RESERVED_NAME`).
- The package holds a symlink, there is no post, or `--manifest` does not end in `.json`, names a
  post, image, alt text, derived document or required report, or names an existing file that is not
  a campaign manifest. With `--from-repo`, `--manifest` may not be below `POSTS/` or `media/`.
- With `--from-repo`, two posts share a date or have identical text. Other series findings are
  warnings. The result carries them as `series_diversity`.

Words in `ALL_POSTS.md` and `CALENDAR.md` are counted by splitting at white space, as `wc -w`
does, so hashtags, emoji and dashes that stand alone count. `ALL_POSTS.md` shows each post's text as
it is. A post with a line that could open a Markdown block running into the next post (a code
fence, `<script`, `<pre`, `<style`, `<textarea`, `<!`, `<?`) or that is a heading is shown in a
fenced `text` block instead. The seal covers the files and their contents, not empty folders or
permissions.

`--from-repo` writes each post's text and alt text exactly as the queue stores them, so the
manifest's `queue_fingerprint` can be checked against an approval. It packages every post that is
not archived, approved or not, and prints one line for each post without a current approval and a
warning for each that may already be on LinkedIn (`PUBLISHING`, `PUBLISHED`, `FAILED`,
`UNCERTAIN`). `--approved-only` packages only posts with a current approval. A post whose stored
fingerprint is stale, or that has more than one media file, is refused.

Apart from the manifest, which it recognises by its schema, `release-package` replaces only files
that it wrote itself. It lists them, with their digests, in
`CREATED_BY_HOWLWRITER.json` in the package, which the manifest seals like any other file. A post,
alt text, image or visual QA report is replaced only while it is as last written. A derived document
it wrote is also regenerated by `--generate-docs` after a hand edit, as long as its header is
intact. A file that was already there is never replaced, even if an earlier manifest sealed it:
move it aside or use an empty directory. That includes a report that `visual-qa --report` wrote to
`VERIFICATION/visual_qa_report.json`. The list is not signed either: anyone who can edit the package
can also claim a file there.

A run that was killed part way can be run again with the same options, also after a post's text was
edited. As after any run, files left by a post that was since archived, or that got an image with
another name, are refused as leftovers. Before writing files, the command notes in
`CREATED_BY_HOWLWRITER.json`, under `pending`, what each one is about to hold, so it still knows
them as its own. A temporary file that the killed run left, named
`.howlwriter-<32 hex digits>.tmp`, is ignored by the checks and removed by the next run that passes
them, before it writes or seals. A sealed package holds neither. `--verify-only` removes
nothing and reports such a file as unlisted.

`--verify-only --spec spec.json` also checks that the manifest lists the posts of the spec: the same
ids, each with the same `post_path`, `media_path`, `alt_text_path`, `urls` and `scheduled_date`.
Otherwise it refuses with `SPEC_MISMATCH` and names the ids that are missing, extra or different.

Refusals are found before anything is written, except a `--visual-qa` failure, which leaves the
materialized files and the QA report behind for you to read. A refused seal keeps an earlier
manifest that still verifies, removes one that no longer does, and says so. It never removes a post,
image, alt text, derived document or required report, even one named as `--manifest`. When a spec
cannot be used, it keeps every file that the spec mentions. Options that contradict each other are an
error that touches nothing. A run that writes refuses, with `--from-repo` or when `--repo` or
`HOWLWRITER_LINKEDIN_REPO` names a repository, a `--package-dir` that overlaps that repository, is a
symlink or would be created below one, without touching anything in it. Exit code `3` means the
package was refused. Exit code `1` means the input could not be used, for example
a bad spec, a missing post file, an unsafe path, or a queue post that cannot be packaged. A spec
with a line break or other control character in an `id`, a path, a URL or a `scheduled_date` is a
bad spec. So is a spec, post or alt text that is not UTF-8; the message names the file. A byte order
mark is accepted in a spec and in a JSON report.

A file system error, such as a permission that is missing or a name that is too long, also exits
`1`, with one `error:` line naming the file and the reason (and the usual error result with
`--json`). A file that cannot be examined is reported that way, not as missing. If a manifest that
no longer verifies cannot be removed, or a manifest cannot be examined or read to check it, the
message says so.

Verification (`--verify-only`) ignores no file in the package except the manifest itself. A file or
directory that it cannot read is a file system error like any other (exit `1`), not a finding about
the package.

## Using the local web UI

```bash
howlwriter ui
```

This starts a FastAPI backend and serves the React frontend at
`http://127.0.0.1:8765`. The UI provides:

- A writing workspace with lint, Red Pen, Humanizer, and full Howl pipeline,
  and a field for what you want changed, such as "shorten to 90 words"
- Writing-mode selection (LinkedIn, academic, technical, ...)
- One review window for the Humanizer and the Howl pipeline: both texts, the
  reasons for the changes, what the checks and the models found, and who
  compared the texts. Your draft changes only when you accept
- Academic assignment builder with source/claim/evidence inspector
- Source relevance display (DIRECT / SUPPORTING / TANGENTIAL / IRRELEVANT)
- Evidence-origin display (FULL_TEXT / ABSTRACT / METADATA_ONLY / OTHER)
- Provider / reviewer status panel
- Run history ledger
- Voice Intelligence: corpus dashboard, authorship review, context profiles,
  and side-by-side Naturalness / Voice Match evaluation with drift and
  before/after comparison

The web UI is localhost-only by default and does not phone home. It has no login,
so `--host` refuses anything but loopback unless you also pass
`--allow-network-access`.

## Source relevance and evidence depth

Research sources are classified by relevance to the assignment:

- `DIRECT` -- directly addresses the topic
- `SUPPORTING` -- supports the topic without being central
- `TANGENTIAL` -- marginally related
- `IRRELEVANT` -- not related

Only `DIRECT` and `SUPPORTING` sources count toward the minimum source
requirement. Evidence is classified by what was actually retrieved:

- `FULL_TEXT` -- full paper body was retrieved and inspected
- `ABSTRACT` -- abstract only
- `METADATA_ONLY` -- no body or abstract text
- `OTHER` -- external reference or unknown

`METADATA_ONLY` evidence must not substantiate substantive technical or
statistical claims. The UI surfaces both classifications exactly as the
backend reports them.

## Development

```bash
python3 -m venv .venv && source .venv/bin/activate
pip install --upgrade pip
pip install -e ".[dev]"
python -m playwright install chromium

# Static correctness lint and compilation check
python -m compileall src/ tests/
flake8 src/ tests/ --select=F821,F401,F811,F841,F632,F541

# Run tests
pytest -q
pytest tests/docs/ -v

# (Optional) Build frontend
cd frontend && npm install && npm run build
```

## Known limitations

- No comprehensive scholarly full-text retrieval; academic support is often
  based on abstracts and metadata.
- Relevance classification uses conservative heuristics.
- Upstream metadata can be malformed.
- APA proper-noun/title normalization may require manual inspection.
- Semantic reviewers vary by provider/model.
- Small local models may produce malformed structured Humanizer output.
- Author review remains necessary for final publication.
- Generated batches still converge structurally. On the twenty-prompt benchmark
  of 2026-12-25 the diversity checker returns FAIL with today's per-piece
  targets as well: the pieces vary too little on 9 of 18 dimensions, as many as
  without a voice profile, and one fewer than with the earlier shared bands.
  Sentence length, paragraph size and lexical diversity are among them. That
  run was judged by whole documents; judging it by passages as long as the
  pieces is still to be done.
  Parentheticals are no longer a recognizable signature; overall structural
  spread still is. See
  [docs/voice-corpus.md](docs/voice-corpus.md#measured-result-2026-12-25).
- Most runs cannot produce an APA reference entry for the tool, because the
  configured providers report no model name and APA's template requires a tool
  and a version. The disclosure statement is still generated; the reference is
  withheld with the reason stated rather than filled in with a guess.
- Reviewer independence is tracked only for the meaning reviewer against the
  humanizer. The consistency reviewer and the writer have none.
- HowlWriter records what it sent and what came back. It has no access to any
  model's internal reasoning and makes no claim about it.

See [docs/humanization.md](docs/humanization.md) and
[docs/academic-paper.md](docs/academic-paper.md) for detailed discussions.

## Project planning

The root `.howlproject` marker identifies the canonical HowlWriter plan.
[The product vision](docs/vision.md) describes the pipeline.
[Stabilization](docs/stabilization.md) says what has to be shown, and how, before
new side features are added.

The optional `plane` extra and real HowlPlane integration CI use the same reviewed
immutable revision `49b33ba433dc1d6917b52265d5a27e22a42f31e8`. This includes Mission007
state-exit and published-Frame artifact fixes, and writing prompts reach Claude
unchanged; no owner-installed package is changed
by source verification. Source pins require reviewed release replacement before
published-install readiness can be claimed.

### Optional improvement evidence

Install HowlLoop in the same environment and set `HOWLLOOP_STORE` to a private local
database path. Academic pipeline outcomes, renderer duration, structured validation
outcomes, optional voice score, and publication outcomes are recorded without document
content or filenames. A voice score describes similarity under the selected calibration.
Operator corrections can be reported explicitly with
`howlloop friction RUN_UUID heading_correction`. Unset `HOWLLOOP_STORE` to disable capture.
