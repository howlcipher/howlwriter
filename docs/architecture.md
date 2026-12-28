# Architecture

## Package layout

```
src/howlwriter/
├── domain/       Document/Paragraph/Sentence, Claim, Source/Evidence,
│                 ProvenanceGraph, VoiceProfile, WritingReport, WritingMode,
│                 SourceAuthority
├── config/       HowlWriterConfig schema, built-in defaults, the layered loader
├── linting/      LintEngine + builtin_rules/ (one module per rule family)
├── humanize/     detector (reuses LintEngine) + SafeRewriter + ModelHumanizer
├── editing/      PassthroughEditor + the model-backed Editor seam
├── redpen/       RedPenEngine (criticism, not rewriting)
├── facts/        HeuristicClaimExtractor + ClaimVerifier
├── research/     the Researcher Protocol, query model, SourceIntegrityVerifier,
│                 SSRF defense, and SourceAuthority classifier
├── academic/     Researched academic paper pipeline: Crossref/arXiv retrieval,
│                 structured drafting, length remediation, outline conformance,
│                 identifier grounding, requirements classification, and verifier
├── materials/    Assignment-materials intake: deterministic directory scan into a
│                 typed ledger (role, hash, extraction status, evidence depth),
│                 requirement extraction from instructions/rubrics, and local
│                 sources. Reuses the voice-corpus extractors.
├── provenance/   Generation-provenance assembly, redaction and sidecar writers
├── evaluation/   Benchmarking and evaluator-calibration framework, plus the
│                 calibrated personal scores: naturalness, voice_match,
│                 drift, perturb (controls), empirical (statistics), and
│                 personal (the `howlwriter evaluate` orchestrator)
├── citations/    CitationStyle registry + one formatter per style
├── voice/        Voice corpus profiling (voice/corpus/: discovery,
│                 extraction, cleanup, quality, dedup, features, traits,
│                 split, aggregation, validation, the private store) plus
│                 CorpusStatsLearner and the VoiceAnalyzer Protocol.
│                 See docs/voice-corpus.md. voice/identity/: Personal Voice
│                 Intelligence (drive scanner, exclusions, provenance,
│                 categories, authorship review, context profiles, chat
│                 evidence, Drive API fallback, private ledger). See
│                 docs/voice-intelligence.md
├── review/       MeaningPreservationReviewer + WritingRole registry
├── output/       LocalOutputManager, safe naming, collision protection, manifests
├── rendering/    Multi-format renderers (Markdown, APA 7 DOCX, PDF, CombinedDocument)
├── publishing/   ArtifactPublisher protocol, registry, Google Docs adapter
├── diagnostic/   Run records (run_record.py) for durable local telemetry, and
│                 explicit, dry-run-first retention (retention.py)
├── web/          FastAPI backend + React SPA local web application
├── integration/  HowlPlaneWritingBridge / ModelRoleNotConfiguredError --
│                 the shared seam executing WritingRoles via HowlPlane
├── pipeline/     run_howl_pipeline -- end-to-end editorial pipeline
└── cli/          argparse root + one module per subcommand, zero business
                  logic of its own
```

`tests/` mirrors this layout package-by-package, plus `tests/fixtures/`
(a draft with deliberate AI-style patterns, a clean human draft, sample
source metadata, and a small voice corpus).

## The domain model

Everything downstream depends on `domain/`, so it was built first (see the
commit history) and never partially. The two ideas worth understanding to
navigate the rest of the codebase:

**Span-addressable text.** `Document.parse()` splits plain text or
Markdown into `Paragraph`s and `Sentence`s (blank-line paragraph breaks, a
regex sentence-boundary heuristic). This is a known-approximate splitter --
it doesn't handle abbreviations or decimals perfectly -- but it's what lets
Red Pen and lint findings cite "paragraph 4, sentence 2" instead of an
opaque string offset, and what lets `Claim.document_span` point a claim
back at the exact sentence it came from.

**The provenance graph is real, not a stub.** `domain/provenance.py`'s
`ProvenanceGraph` is a genuine in-memory data structure over
`{claims, sources, evidence}` with working query methods
(`sources_for_claim`, `claims_for_source`, `evidence_for_claim`,
`unsupported_claims()`, `unaccessed_sources()`) and referential-integrity
checks on `add_evidence`. See [docs/provenance.md](provenance.md).

## Configuration

`config/loader.py::ConfigLoader.load()` implements the spec's layering
order -- `defaults -> mode -> user profile -> project -> request` -- as
field-by-field overrides (`apply_overrides`): a layer only replaces the
fields it actually sets, so a project config that only touches
`banned_words` never clobbers a mode's `citation_style`. The schema
(`config/schema.py`) is deliberately limited to the fields the spec names,
plus one MVP-specific field, `apply_safe_rewrites`, that gates the one
rewrite the humanizer performs on its own. Nothing uses the fields in
`WITHOUT_EFFECT` yet, such as `allowed_sources`. Whoever sets one in a file is
told, and a test keeps that list true. See [docs/humanization.md](humanization.md)
for an example of such a file.

## The model-backed-role seam

`integration/model_role.py` defines `WritingRole` (WRITER, EDITOR,
HUMANIZER, VOICE_REVIEWER, FACT_CHECKER, RESEARCHER, RED_PEN,
CITATION_VALIDATOR, FINAL_REVIEWER), `ModelRoleNotConfiguredError`, and
`NotConfiguredRole`. Capabilities that use a model route through
`integration/howlplane_bridge.py::HowlPlaneWritingBridge`, binding writing
roles to HowlPlane's `RoleDispatcher`. When no executor is configured for a
role, HowlWriter raises `ModelRoleNotConfiguredError` rather than faking a
result. See [docs/howlplane-integration.md](howlplane-integration.md).

## The lint engine and everything that reuses it

`linting/engine.py::LintEngine.run(document, config)` walks a registry of
pure functions, one per rule family under `linting/builtin_rules/`. Every
rule checks `config.banned_words` / `config.banned_patterns` for itself and
returns no findings when its pattern isn't configured -- nothing is
hard-coded as universally wrong. `humanize/detector.py` re-labels the
humanization-relevant subset of `LintEngine`'s output rather than
maintaining a second, driftable pattern list, and `redpen/critic.py`
imports the same filler-phrase constants from
`linting/builtin_rules/banned_patterns.py` for the same reason.

## End-to-end pipelines

- **The `howl` pipeline (`pipeline/howl.py`):** Runs the full editorial
  sequence `INPUT -> EDIT -> HUMANIZE -> LINT -> RED PEN -> FINAL REVIEW -> OUTPUT`.
- **The `paper` pipeline (`academic/pipeline.py`):** Runs the researched
  academic workflow `SPEC -> RETRIEVAL -> DRAFTING -> LENGTH REMEDIATION -> OUTLINE CHECK -> VERIFICATION -> CITATIONS -> REVIEW -> OUTPUT`.

## Standard Local Output Management

`output/manager.py::LocalOutputManager` provides deterministic local deliverable
management. It writes finished artifacts to a dedicated output directory
(defaulting to `output/` with a tracked `output/.gitkeep` and gitignored files).

Key principles:
- **Safe Filename Generation (`naming.py`):** Derived deterministically from document
  titles or specifications. Path separators (`/`, `\`) and directory traversal
  sequences (`..`) are strictly rejected (`PathTraversalError`).
- **Collision Safety:** Existing files will never be silently overwritten. When a
  collision occurs without an explicit overwrite flag, `OutputCollisionError` is
  raised.
- **Publication Manifest (`publication-manifest.json`):** Records all generated
  files, their formats, byte lengths, SHA-256 digests, and links them directly to the
  diagnostic `run_id`.

## Multi-Format Rendering Engine

`rendering/base.py` defines the `DocumentRenderer` protocol returning a deterministic
`RenderedArtifact`. Concrete implementations:
- **`MarkdownRenderer` (`rendering/markdown.py`):** Emits structured Markdown with
  optional YAML frontmatter (title, author, date, style, word count, run ID).
- **`DocxRenderer` (`rendering/docx.py`):** Produces APA 7 compliant Word documents
  using `python-docx`. Includes 1-inch margins, running heads, page numbering, APA 7
  heading hierarchy (Levels 1-5), hanging indents (0.5 in) for References, native tables
  with standard APA 3-line borders, and clickable hyperlinks.
- **`PdfRenderer` (`rendering/pdf.py`):** Generates publication-grade PDFs via Playwright
  headless Chromium with clean CSS print styling (`@page` rules, page counters, serif
  typography), falling back to ReportLab when Chromium is unavailable.
- **`CombinedDocument` (`rendering/combined.py`):** Aggregates multi-section assignments
  (e.g., Main Discussion Post + Peer Responses) into a single cohesive deliverable with
  section headers, word counts, and an integrated references page.

## Assignment materials and evidence precedence

`howlwriter paper assignment.yaml --materials-dir DIR` (or a `materials:` section in the
spec) inventories every file under DIR. Roles (`INSTRUCTIONS`, `RUBRIC`, `REFERENCE`,
`USER_DATA`, `PRIOR_DRAFT`, `AUXILIARY`) come from explicit spec overrides first and
filename heuristics second; the ledger records which. What each may be used for:

1. **Assignment requirements** (spec text plus instructions/rubric lines) say what must
   be done. They are never evidence.
2. **Local material and manually supplied sources.** Reference/data files with extracted
   text become sources (`origin: assignment_materials`, `FULL_TEXT` only when the whole
   document was read, `PARTIAL_TEXT` if truncated); `--sources` entries are
   `origin: user_supplied`. Both pass through the same relevance, authority, freshness,
   claim-verification and citation gates as any other source.
3. **Automatic Crossref/arXiv research**, used only when 2 does not already meet the
   requirements for sources: their number, kind and years (`origin: automatic_research`).

Files that cannot be read as text (pcap, video, images, archives, scanned PDFs) stay in the
ledger with `REQUIRES_EXTERNAL_INSPECTION`, `UNSUPPORTED_FOR_TEXT_EXTRACTION` or
`SCANNED_NO_TEXT` and are never evidence. Symlinks are never followed. The ledger is written
to `<paper>.materials.json` with `--save-artifacts` or `--provenance` and never contains
absolute paths or file text.

External lookups are best-effort but not silent: each Crossref/arXiv query records a
structured outcome (results / no results / failed with category and retryability) that
appears in the report and in the provenance `research` record.

## Artifact Publishing & Human Authority Gating

`publishing/base.py` defines a destination-neutral `ArtifactPublisher` protocol.
Publishers register with `PublisherRegistry` (`publishing/registry.py`).
- **Google Docs Publisher (`publishing/google/`):** Native Google Docs adapter using
  OAuth2 (`google-auth-oauthlib`), requesting only narrow scopes (`documents` and
  `drive.file`), and saving tokens to `~/.howlwriter/credentials/google_token.json`
  with strict `0600` permissions. Supports creating documents in designated folders
  and updating existing documents via `replace` (one batch: `deleteContentRange` over
  the whole body, then a plain-text `insertText`) or `append` (plain text at the end).
  Both modes are plain-text only: `replace` destroys tables, images and formatting.
  With `--section` one section is changed from Markdown and the rest of the document
  stays (see docs/publishing-and-output.md). `blocks.py` reads the Markdown,
  `sections.py` plans and verifies the change, `lines.py` shows it, all three without
  I/O.
- **Human Authority Boundary:** HowlWriter enforces an uncompromising human gate:
  automated publishing is rejected with an error if verification status is not `READY`
  or `PASS`, unless the user explicitly passes `--allow-unverified`.

## Source & Citation Integrity Verification

`research/integrity.py::SourceIntegrityVerifier` verifies the operational health of
sources, orthogonal to the semantic relevance of claim evidence:
- **SSRF Defenses (`validate_url_security`):** Validates all URLs against Server-Side
  Request Forgery. Strictly blocks IPv4/IPv6 loopback (`127.0.0.1`, `::1`), link-local,
  RFC 1918 private subnets (`10.0.0.0/8`, `172.16.0.0/12`, `192.168.0.0/16`), cloud
  metadata endpoints (`169.254.169.254`, `metadata.google.internal`), and non-HTTP schemes
  (`file://`, `ftp://`). Enforces per-hop redirect validation with hop limits and cycle detection.
- **DNS Rebinding Defense:** Multi-address resolution checking plus transport-level post-connect
  socket peer IP verification (`SSRFSafeSyncBackend`) before TLS or HTTP payload transfer.
- **Reachability & Bounded Retrieval:** Executes lightweight HTTP HEAD/GET probes checking
  HTTP status codes, redirects, and content types. HTML body reads are strictly capped at 1 MiB
  with early stream termination, while binary formats (PDF, archives) skip body downloads.
- **DOI Resolution:** Queries the Crossref API (`api.crossref.org/works/{doi}`), then the
  DataCite API (`api.datacite.org/dois/{doi}`) when Crossref has no record or cannot be
  reached, to verify DOI existence and compares
  registered metadata against source title using a normalized
  hybrid metric (`difflib.SequenceMatcher` + token Jaccard + subtitle/publisher handling).
  Any title the record states may match. When neither registry has the DOI, the source
  check asks `doi.org/doiRA/{doi}` which agency registered it, and calls a DOI
  fabricated only if doi.org says that it does not exist.
- **Source Authority Model (`research/authority.py`):** Classifies sources into semantic
  authority tiers (`PRIMARY_LAW`, `STANDARD`, `GOVERNMENT`, `SCHOLARLY`, `VENDOR_PRIMARY`,
  `INDUSTRY`, `NEWS`, `SECONDARY`, `COMMUNITY`, `UNKNOWN`) and detects preferred
  authorities based on assignment topics.

## The CLI

`cli/main.py` builds one `argparse` subcommand per capability and dispatches
to `cli/commands/<name>.py`. Every command module parses its own arguments and
calls straight into the corresponding `howlwriter.<domain>` function --
there is no business logic in the CLI package. A `ModelRoleNotConfiguredError`
raised by any command surfaces as a clean one-line stderr message and exit
code 2, never a traceback.

## Explicit non-goals for v1

- No batch operations that change text. `lint` and `evaluate`, which only read, take
  several documents and folders. Every command that changes a text or asks a model
  works on one, to keep human authority primary.
- No attempt at an invented "voice match %" without a validated distance
  metric -- the field stays `None` and is omitted from rendered reports
  rather than approximated.

