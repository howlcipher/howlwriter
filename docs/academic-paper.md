# Academic Paper & Assignment Writing

HowlWriter provides an end-to-end researched academic paper writing and verification pipeline designed to enforce rigorous academic standards, honest provenance, and strict factual grounding.

## Overview

The academic writing workflow is driven by a typed assignment specification (`assignment.yaml`):

```bash
howlwriter paper assignment.yaml --out paper.md
```

### Philosophy & Critical Invariants

1. **Model Memory is Not a Retrieved Source**:
   The engine only permits citations referencing sources that were actually retrieved or provided. Factual claims must be backed by real evidence snippets in the `ProvenanceGraph`.
2. **Deterministic Word Counting**:
   Word counts are calculated deterministically in code on the paper body, excluding front matter and the References section. Bounded length correction passes adjust thin or bloated sections without fabricating facts or altering outline structure.
3. **Outline Conformance**:
   The supplied outline is treated as a hard requirement. The engine deterministically checks that all required topics and sections are represented.
4. **Citation ↔ Reference Consistency**:
   APA 7 in-text citations and reference list entries are generated deterministically from the same `Source` objects.
5. **No Fake Readiness**:
   Each check that holds a paper back is a reason, and the status follows from the reasons: `READY` without any, `BLOCKED` if a source is broken, is out of date for its claim or differs from its record, and `NEEDS_REVIEW` for everything else, such as a missing outline section, a claim without support or a length below the minimum. The report lists the reasons below the status with what each check found, and the web page shows the same list:

   ```text
   STATUS: NEEDS_REVIEW
     Requirements are not covered
       - Explain the encryption of backup tapes
     The review of the consistency did not pass
       - Step two comes before step one.
   ```

   An explicit **hard** length ceiling is `length_constraints.max_words` or `max_pages`. Falling outside the *soft* preferred target range (`target_words`/`word_tolerance_percent`, or `target_page_min`/`target_page_max`) while still under any hard ceiling is reported as word-count status `TARGET_MISS` -- a quality signal that triggers a tightening/expansion correction attempt, but does not by itself force `NEEDS_REVIEW`. Only a below-minimum or hard-ceiling breach (`HARD_LIMIT_FAILURE`) is a length-driven blocker; see `academic/length.py`'s `evaluate_word_count_bounds`.
6. **The Writer's Own Doubts Are Reported**:
   The report lists the writer's warnings, such as a point that no source covers or a source that contradicts another, and with every statement that no source supports.

---

## Assignment Specification Format

An assignment is specified in YAML or JSON:

```yaml
title: Zero Trust and Autonomous AI Agents
type: academic
topic: >
  Examine how autonomous AI agents complicate identity, authorization,
  and access control in enterprise environments.
target_words: 2000
word_tolerance_percent: 10
citation_style: apa7
source_requirements:
  minimum_sources: 6
  prefer_primary_sources: true
  scholarly_or_authoritative: true
requirements:
  - Support factual claims with citations
  - Do not fabricate sources
  - Include an APA 7 reference page
  - Discuss both security risks and possible controls
outline:
  - Introduction
  - Identity challenges for autonomous agents
  - Delegated authorization
  - Excessive and stale permissions
  - Security controls
  - Conclusion
```

A field that HowlWriter does not know is refused before a model is called, because a limit such as a misplaced `max_words` would not be checked. The message lists the known fields and says where else the name exists. A field that stands there twice is refused too, because YAML reads only the last one. Notes of your own belong under `metadata`.

With `scholarly_or_authoritative: true` a paper is `NEEDS_REVIEW` when it cites a source that is neither scholarly nor from an authority, and the report names the source. It also names one whose kind HowlWriter cannot tell, and you can settle that in the sources file ([what counts](source-integrity.md#what-counts-as-scholarly-or-authoritative)). What HowlWriter finds itself comes from Crossref and arXiv and counts as scholarly. Material that came with the assignment is not asked about. With `prefer_primary_sources: true` the writer is told to cite the original rather than a report about it, which is not checked afterwards. Neither is asked for unless the assignment says so.

`requirements` is free text, but each item is automatically classified into one of four kinds and routed to the validator best suited to check it, rather than every item being scored by the same content-word-overlap coverage check:

| Kind | Example | Validated by |
| --- | --- | --- |
| Positive content | "Discuss both security risks and possible controls" | Requirements coverage (word overlap) |
| Prohibition | "Do not invent exact technical identifiers..." | Identifier grounding (for the identifier-fabrication sub-type); other prohibitions are reported as present but not automatically validated |
| Length | "Maximum 10 pages" | Length evaluation (`word_count_status`) |
| Style/output | "Keep the paper concise; avoid padding" | Redundancy detection |

An optional `known_identifiers: [...]` field lists exact technical identifiers (CVE IDs, ATT&CK technique IDs, etc.) known to be legitimate for the assignment, so the identifier-grounding check accepts them even if no retrieved source happens to quote them verbatim.

---

## Source Freshness Gating

HowlWriter validates that citations do not treat obsolete or superseded sources as current authorities without explicit justification.

### Freshness Semantics
* `CURRENT`: The source is currently active, supported, or authoritative.
* `SUPERSEDED`: The source has been formally replaced, deprecated, or superseded by a newer edition or release (e.g. NIST SP 800-61 Rev. 2 superseded by Rev. 3).
* `HISTORICAL_REQUIRED`: The source is historical or obsolete by definition, but required specifically for historical lineage or evolution analysis.
* `VERSION_UNKNOWN`: Freshness or release version metadata is unknown or unverified.

### Independence from Evidence Depth
Freshness evaluates **authority currency**, which is orthogonal to **evidence depth**:
* `Evidence Depth` measures how much text is retrieved (`METADATA_ONLY`, `ABSTRACT`, `FULL_TEXT`).
* `Freshness` measures whether the source is appropriate for the claim's temporal context. A full-text source can still be superseded, and a metadata-only source can be current.

### Verification Rules
* **Rule A (Current authority)**: `CURRENT` source supporting a current-state claim passes verification.
* **Rule B (Superseded authority as current)**: `SUPERSEDED` source supporting an unqualified current-state claim flags `NEEDS_REVIEW` and generates actionable replacement diagnostics with `superseded_by`.
* **Rule C (Intentional historical research)**: `SUPERSEDED` source supporting an explicit historical claim (`intentional_historical_use`, historical phrasing, or assignment-level `allow_historical_sources`) passes without penalty.
* **Rule D (Historical-required)**: `HISTORICAL_REQUIRED` source with historical claim passes; with a current-state claim it flags `NEEDS_REVIEW`.
* **Rule E (Version unknown)**: `VERSION_UNKNOWN` source supporting a current-state claim flags `NEEDS_REVIEW`; time-insensitive claims pass cleanly.
* **Rule F (Explicit version mismatch)**: When a claim explicitly specifies an authority version (e.g. `v19.2`) that conflicts with the cited source (e.g. `v15`), the evidence is rejected with non-supporting notes and status `BLOCKED`.

---

## The Academic Pipeline

```
ASSIGNMENT SPEC
      │
      ▼
RESEARCH PLAN & RETRIEVAL (Crossref / arXiv / local sources)
      │
      ▼
STRUCTURED DRAFTING (Writer role grounded in retrieved sources)
      │
      ▼
LENGTH EVALUATION & CORRECTION (Bounded retries)
      │
      ▼
OUTLINE CONFORMANCE CHECK
      │
      ▼
CLAIM VERIFICATION & PROVENANCE GRAPH (Source ↔ Evidence ↔ Claim)
      │
      ▼
HUMANIZATION (Academic tone preservation)
      │
      ▼
DETERMINISTIC LINTING & RED PEN CRITIQUE
      │
      ▼
INDEPENDENT SEMANTIC REVIEW
      │
      ▼
APA 7 REFERENCES GENERATION & ATTACHMENT
      │
      ▼
WRITING REPORT & RUN RECORD DIAGNOSTICS
```

---

## CLI Usage

### 1. Generating an Academic Paper

```bash
howlwriter paper assignment.yaml --out paper.md
```

Options:
- `--out <path>`: Destination markdown file path.
- `--config <path>`: Optional project config path.
- `--sources <sources.json>`: Pre-collected sources to use for offline or deterministic runs.
- `--deterministic`: Runs without model provider invocations.
- `--materials-dir <dir>`: Folder of assignment materials (instructions, rubrics, reference documents, data). Also settable as `materials.directory` in the spec (relative to the spec file). Instructions and rubrics add requirements; readable reference text becomes local evidence; everything else is inventoried honestly. See `docs/architecture.md`.
- `--format`, `--output-dir`, `--overwrite`, `--verify-sources`, `--publish`, `--update-doc`, `--update-mode`: multi-format output and publishing (see `docs/publishing-and-output.md`).
- `--save-artifacts`: Emits auxiliary `<out>.sources.json`, `<out>.report.json` and (with `--materials-dir`) `<out>.materials.json` files.

Spec section for materials (optional):

```yaml
materials:
  directory: ./assignment-materials   # relative to this file
  roles:                               # explicit roles beat filename heuristics
    syllabus.pdf: REFERENCE
    week3/notes.docx: REFERENCE
```

### 2. Drafting Prose Directly

```bash
howlwriter writer "Examine zero-trust identity for autonomous agents" --mode academic --target-words 1000 --out draft.md
```

### 3. Researching Scholarly Sources

```bash
howlwriter research "zero trust autonomous AI agents" --max-sources 5 --out sources.json
```
