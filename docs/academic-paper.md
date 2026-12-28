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

   An explicit **hard** length ceiling is `length_constraints.max_words`, `max_pages` or a maximum in a sentence of the assignment. Falling outside the *soft* preferred target range (`target_words`/`word_tolerance_percent`, or `target_page_min`/`target_page_max`) while still under any hard ceiling is reported as word-count status `TARGET_MISS` -- a quality signal that triggers a tightening/expansion correction attempt, but does not by itself force `NEEDS_REVIEW`. Only a below-minimum or hard-ceiling breach (`HARD_LIMIT_FAILURE`) is a length-driven blocker; see `academic/length.py`'s `evaluate_word_count_bounds`.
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

`requirements` is free text. HowlWriter sorts each sentence by what can check it:

| Kind | Examples | What happens |
| --- | --- | --- |
| Length | "The paper must be 3 to 5 pages", "At least 1500 words" | The number limits the length of the paper. |
| Sources | "Cite at least five sources", "Use at least five sources, three of which must be peer-reviewed", "Use only scholarly sources", "Use sources from the last five years" | The [search](#what-the-search-asks-for) looks for such sources, and the cited ones are counted by their [kind](source-integrity.md#what-counts-as-scholarly-or-authoritative) and year. A source without a date is from no year. |
| Citing | "Include an APA 7 reference page", "Support factual claims with citations" | Kept if the paper cites a collected source. HowlWriter writes the reference list itself. |
| Content | "Discuss both security risks and possible controls", "Compare at least two hash functions", "Explain why backups do not replace archives" | The paper has to have the words for it. Those of the instruction, such as "Discuss" and "in your own words", do not count. |
| Prohibition | "Do not invent exact technical identifiers", "Do not fabricate sources" | The identifiers and the citations have to be in the collected sources. |
| Style | "Keep the paper concise; avoid padding" | The paper is searched for repetitions. |
| Not checked | "Do not use Wikipedia", "Avoid jargon", "Write in the third person", "Proofread your paper", "Strong introduction and conclusion", "Use 12-point Times New Roman", "The introduction must be at least 200 words" | The report and the web page name the sentence, so that you can check it. It does not hold the paper back. |

A sentence is a rule about the writing if its words fit a paper on any topic. One with other words is content. If HowlWriter takes a rule for content, the paper is `NEEDS_REVIEW` and the report quotes the sentence. Then leave that rule out, or put it under `metadata`.

You can paste a paragraph with several rules, also into `topic`, and each sentence is sorted for itself. Of "Discuss the risks, but do not name vendors" only the risks are looked for. A number limits the paper only if it cannot be about anything else:

- every word of the sentence belongs to such a rule, as in "5-7 pages, not including the title page and references", or
- the sentence begins like "Write a 5-7 page paper on ...", "Write a paper of at least 5 pages on ..." or "In a 3-page essay, discuss ...".
- At the top of `topic`, "In 500 words, explain ...", "Write 500 words on ..." and "Explain ... in 500 words" count as well, if the topic names no other length. Under `requirements` such a sentence can be one question of several.

"Include a one-page bibliography", "Use at most 40 words from a source" and "Write a 200-word response to each article" do not limit the paper. In "Write an abstract. At most 250 words." the number is that of the abstract. After a sentence with content, such as "Explain the tides. At least 800 words.", it is that of the paper in `topic`, unless the topic names another length or has several questions with their own. Under `requirements` it does not count there, because the sentence can be one question of several: put it into a line of its own. The report names each sentence with a number that is not used. It also names one that is checked only in part, such as "3 to 5 pages, double-spaced". Of a pasted `topic` it also names the sentences that tell you something about form, language or handing in. If they are more than five, it gives their number and the first one. In an outline, the style notes and the wishes for the ending are such rules. A claim, a required point, an example or a preserved passage is text for the paper, whatever it says.

- **Which number counts.** The strictest among the sentences, `minimum_sources` and `maximum_sources`. `target_words`, or the range of `target_page_min` and `target_page_max`, is the aim, and the sentences limit it. If neither is set, the paper aims at the length that the outline or a sentence names, a tenth above a minimum, a little below the middle of a range, and otherwise at 2,000 words. It needs four sources only if nothing names a number.
- **Pages are an estimate** of `length_constraints.words_per_page` words each, 275 unless you change it. A paper may therefore miss the pages of a sentence by a tenth, and a sentence that names words counts before one that names pages.
- **An assignment that excludes every paper is refused** before a model is called, for example `target_words: 2000` with "3 to 5 pages", or `maximum_sources: 3` with "at least five sources". The message quotes the sentence. Two sentences that name different lengths, such as "Write a 300-word memo ..." and "Write a 1,500-word essay ...", are refused as well until you set `target_words`. "Write a 1,500-word essay" is no limit: with `target_words: 2000` the paper aims at 2,000 words, and the report warns about it.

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

### What the search asks for

HowlWriter searches Crossref and arXiv if the sources you gave do not suffice.

- **Subject.** If you paste the whole assignment into `topic`, the databases get its subject and not its rules: "tidal power" of "Write a 5-page paper on tidal power. Use APA 7." If it holds nothing but rules, they get the `title`.
- **Kind.** For peer-reviewed sources only Crossref is asked, and only for articles of journals and conferences. arXiv has preprints, which do not count.
- **Years.** Both databases are asked for the years that a sentence names. "The last five years" begin five years before the current one.
- **Number.** A search returns 3 results of each database, or more if the assignment needs more, but never more than 20. There are at most 6 searches, one for the subject and one for each point of the outline.

"Preferably peer-reviewed" is searched for in the same way, but does not hold a paper back.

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
