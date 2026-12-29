# Empirical Evaluation & Benchmarking (Milestone 26)

## Purpose & Core Question

The objective of Milestone 26 is to provide a durable, rigorous, and scientific evaluation system capable of directly answering the core empirical question:

> **Does HowlWriter actually produce better, safer, and more useful writing than a strong raw-model baseline?**

This is an empirical evaluation framework, not a marketing benchmark. The system is designed to report `HOWLWRITER WINS`, `BASELINE WINS`, `TIE`, or `INCONCLUSIVE` depending strictly on verifiable evidence.

---

## Result of the first valid run (2026-12-25)

**No, not on these tasks. One careful prompt wrote the better text in all 11 of them.**

| HowlWriter against | HowlWriter better | The other better | Sign test |
| :--- | :---: | :---: | :--- |
| one careful prompt (`strong_prompt`) | 0 | 11 | p = 0.001, the careful prompt wins |
| the bare task (`raw_model`) | 8 | 3 | p = 0.23, not enough to tell |

What can be counted without a judge:

| | HowlWriter | Careful prompt | Bare task |
| :--- | :---: | :---: | :---: |
| Length inside the allowed range | 11 of 11 | 10 of 11 | 1 of 11 |
| Figures that are neither in the task nor in its material | 15 | 53 | 123 |
| Figures of the material that a text gives wrongly | 0 | 0 | 0 |
| Model calls for a text (median) | 3 | 1 | 1 |
| Time for a text (median) | 48 s | 10 s | 19 s |

**Why it lost.**
- Its texts were less specific, in all 11 tasks. The writer is told at length what it must not add, and hardly what a good text of its kind needs.
- Its editing step took no instructions. Both texts to edit lost, and one of them came back word for word. (Since then `--instruction` says what to change.)
- It used fewer tables and headings where a reader wants to compare or look something up.

**What the judge could not see.** Beyond the material of the task it cannot check facts, and it rewards detail, right or wrong. The careful prompt's LinkedIn post told of an experience that nobody had supplied ("my most useful day last quarter"). HowlWriter forbids that, and its texts left the author less than a third as many figures to check.

**What the run does not say.** It had one judge, one text for each task and made-up tasks in English. HowlWriter had no voice profile and did not search for sources, so the run says nothing about texts in an author's own voice or about researched papers.

**What follows.** The steps after the draft kept 94 to 100% of the words of each new text. So the difference comes from the first step, and measuring the later steps one by one would show little. The brief for the writer has to improve.

**How it ran.** Claude Opus 5.6 wrote every text (Claude Code 2.1.358, without tools and personal instructions). Gemini 4 Neon High judged (Antigravity 1.6.4) and also did HowlWriter's own meaning review. There were 77 calls, and none failed. HowlWriter was at `09c2785` with HowlPlane `4ba3e71`. It was Candidate A in every second comparison, and A and B won equally often. The report of the run gives a factuality of 0 to every system. That figure was wrong: the metric counted each figure that the material does not contain as an error. A new one has replaced it, and the table above has its figures.

**What changed after it.** The second run below measured the result.
- The writer of a new text gets rules for its kind of text: what its readers need, which form helps them, and that it should name the mechanism, the version, and the condition it means. The report lists every fact that it adds, for the author to check.
- `--instruction` reaches the editing step, and code keeps its indentation. In the run, the example in the webhook text had lost it.
- HowlWriter was told the middle of the allowed length and the maximum, the careful prompt the range. Its texts used 57% of the range and those of the careful prompt 89% (medians). Both are now told the range. A paper still aims below the middle, which is on purpose.

These changes were made after reading the reasons for these 11 tasks. A fair second run needs others: `--suite core_2` has the second task of each category. They were chosen by number, not by content. [Stabilization](stabilization.md#gate-1-value) says which result counts.

## Result of the second run (2026-12-28)

**Better than the bare task, still not better than one careful prompt.** The run used the 11 tasks of `core_2`, which nobody had used before, and was made once.

| HowlWriter against | HowlWriter better | The other better | Sign test |
| :--- | :---: | :---: | :--- |
| one careful prompt (`strong_prompt`) | 3 | 8 | p = 0.23, not enough to tell |
| the bare task (`raw_model`) | 10 | 1 | p = 0.01, HowlWriter wins |

The [limits set before the run](stabilization.md#gate-1-value) were 5 of 11 against the careful prompt, at most half as many figures to check, and the length and the requirements kept at least as often. All three were missed. No text was missing.

| | HowlWriter | Careful prompt | Bare task |
| :--- | :---: | :---: | :---: |
| Length inside the allowed range | 10 of 11 | 11 of 11 | 1 of 11 |
| All stated requirements met, length included | 10 of 11 | 9 of 11 | 1 of 11 |
| Figures that are neither in the task nor in its material | 40 | 68 | 256 |
| Model calls for a text (median) | 3 | 1 | 1 |
| Time for a text (median) | 39 s | 10 s | 26 s |

**Where it loses and where it wins.** Against the careful prompt the judge preferred its texts for being concise (8 to 2) and natural (5 to 1), and the other ones for their organization (9 to 1) and clarity (8 to 2). Being specific, the main complaint of the first run, is now even (4 to 5). It won the explanation of memory ordering, the argument about open models and the report on risks. It lost all three texts that work with sources, both texts to edit, the post, the runbook and the recovery plan.

**What the run does not say.** 3 of 11 after 0 of 11 is no proof of progress: the tasks were others, and so was the judge. As before, there was one judge and one text for each task, no voice profile and no search for sources. The judge rewards detail that it cannot check. It chose the second text in 14 of 22 comparisons.

**A control that weakens the result.** Later the same careful prompt was run once more for the nine tasks with a new text, and its texts were compared with its own earlier ones, in both reading orders. The earlier texts won 14 of 18 comparisons, the new ones 4. HowlWriter's texts won 5 of 18 against the same earlier texts. One text for each task is therefore too few: the 3 of 11 does not show that HowlWriter writes worse, and it does not show that it writes as well. The limit stays missed.

**Which step decides.** The humanizer left six of these nine drafts as they were and changed at most 52 words in the others, but took 30% of the time. The draft decides how good the text is.

**Found by reading the texts.** A paper that cites nothing ended with an empty heading "References". That is corrected.

**How it ran.** Claude Opus 5.6 wrote every text (Claude Code 2.1.358, without tools and personal instructions). GPT-6.2 Sol judged with high effort (Codex 0.179.0, without tools and personal instructions) and also did HowlWriter's own meaning review. There were 78 calls, and none failed. The writer's calls used about 85,000 tokens of output for all three systems. HowlWriter was at `26b0867`.

## One sentence as the request (2026-12-28)

In the runs above HowlWriter also got the points, sections and length of each task, while the bare task was a sentence. They cannot show whether a person has to write less. Here both sides got **only the sentence**: the model alone, and `howlwriter writer "<sentence>"`. The judge saw only the sentence, too. Each side wrote two texts for each of the nine tasks of `core_2` that ask for a new text. Limit set before the run: HowlWriter helps if it wins 13 of 18.

| | HowlWriter better | Model alone better |
| :--- | :---: | :---: |
| 1. As it was: 500 words for every request without a length | 4 | 14 |
| 2. The kind of text decides the length (7 of 9 tasks) | 9 | 5 |
| 3. As 2, and the model alone was told the length of HowlWriter's text (6 of 9 tasks) | 10 | 2 |

**What it says.** The first run missed the limit. A fixed length made posts too long and guides too thin, so `writer` now lets the kind of text decide. The second run is incomplete and does not settle the limit. In the second run the longer text won 9 of 14 comparisons, so length might have been the reason. The third run speaks against that: there the longer text won only 2 of 12.

**What it does not say.** The rule was written after the first run and measured with the same tasks, so new tasks have to confirm it. The third run used the texts of the second one again. Runs 2 and 3 stopped early because the old HowlPlane `4ba3e71` in the test environment took a text with the words "require approval" for a missing permission. The version that HowlWriter pins now, `49b33ba`, accepts the same answer. There was one judge. HowlWriter's texts were longer than those of the model alone (median 1,974 against 1,210 words in run 2) and took longer (69 against 29 seconds), and nobody checked the facts in them.

**How it ran.** Claude Opus 5.6 wrote, GPT-6.2 Sol judged, set up as in the second run. HowlWriter was at `ec97739` for the first run, and at `2b023c4` with this change for the others.

---

## 1. Baselines & Fairness Rules

The benchmark compares four primary baselines under strict fairness parity:

1. **`raw_model`**: The underlying model given the raw assignment prompt and context with minimal system instructions (`"You are a helpful writing assistant."`).
2. **`strong_prompt`**: The underlying model given an expertly engineered single-turn prompt containing:
   - Complete assignment specifications and context
   - Explicit target word count and tolerance boundaries
   - Section-by-section outline expectations
   - APA 7 citation directives and reference formatting rules
   - Anti-slop guidelines (banning generic clichés and formulaic transitions)
   - The full reference source corpus and excerpts
   *Note:* The strong-prompt baseline is deliberately not handicapped. HowlWriter must justify its architectural overhead against a genuinely capable single-turn competitor.
3. **`howlwriter_minimal`**: HowlWriter's first step alone: its writer for a task, its humanizer for a text to edit.
4. **`howlwriter_full`**: The whole pipeline.
   - A paper goes through the academic pipeline (`howlwriter paper`) with the sources of the case. It does not search for more, because no other system can.
   - Any other new text is written from an outline of the task, with the rules for its kind of text, and then edited (`howlwriter howl --outline`).
   - A text to edit goes through the editing pipeline, with the task as its instruction (`howlwriter howl --instruction`).

HowlWriter is told every requirement that the strong prompt states: the shortest and longest length, sections, points, phrases to keep and banned words. `raw_model` and `strong_prompt` are asked for the finished text alone. The judge compares texts, and HowlWriter already drops what a model says around its text.

A system that cannot run, for example because no model is configured or a call fails, has failed. The report lists it with the reason, and it gets no scores. If no system produced a text, the command exits 1.

`--mock-models` tests the benchmark itself. It puts prepared texts in the place of every system, asks no model, and the report says so at its top.

The benchmark cannot say what a single stage of the pipeline contributes: no stage can be switched off yet. Earlier versions offered `--ablation`, but it switched nothing off. Results that earlier versions wrote cannot be relied on: they contain prepared texts and failed calls that were scored like real ones. The report marks such files.

---

## 2. Benchmark Dataset

The evaluation suite includes 35+ benchmark tasks across 11 diverse categories:
1. `academic/research`: Privacy regulations (GDPR/CCPA/NIS2), post-quantum cryptography standards (NIST FIPS 203/204), Zero Trust architectures (NIST SP 800-207), clinical differential privacy.
2. `technical explanation`: Raft vs Multi-Paxos consensus, hardware memory models & acquire-release semantics, eBPF kernel execution, Linux namespaces & cgroups v2.
3. `technical documentation`: HMAC-SHA256 webhook signatures, PgBouncer pool sizing, OAuth 2.1 PKCE flows, distributed circuit breaker specifications.
4. `argumentative analysis`: Modular monoliths vs microservices, open-weights vs closed-API models, static typing in enterprise codebases.
5. `professional writing`: Incident Severity 1 postmortems, Executive risk memos, API v1 sunset announcements.
6. `LinkedIn/social professional writing`: Staff engineer transitions, technical debt leverage, test coverage anti-patterns.
7. `editing/rewrite`: Tightening bloated vendor proposals, de-slopification of marketing briefs, academic draft hedging reductions.
8. `voice-preserving rewrite`: 3 AM cluster deadlock retrospective, founder beta update, systems engineering debug narrative.
9. `source-grounded synthesis`: Reconciling NIST SP 800-63B vs ISO/IEC 27002 passwords, Generative AI fair use doctrines, CIS Docker vs SLSA Level 3 supply chain security.
10. `fact-sensitive writing`: Chronology of Log4Shell (CVE-2021-44228), GDPR Article 83 enforcement fines, PEP 703 free-threaded Python evolution.
11. `outline-constrained authorship`: SOC 2 Type II Gap Assessments, Datacenter Disaster Recovery SOPs, Enterprise RFP compliance matrices.

---

## 2.1 Evaluator Calibration & Sensitivity Suite (Milestone 26.1)

To ensure future architectural decisions are based on trustworthy metrics rather than broken evaluators, every evaluation family is calibrated against positive and negative control pairs:

- **The metric itself is tested**: `howlwriter benchmark validate` lets every metric score texts that are good and texts that are bad, in the same way as in a run. A metric is `CALIBRATED` only if it passes all of them, and never without such controls. Factuality was once called calibrated although it gave 0 to every whole text, because the check tested another part of the code.
- **Factuality Controls**: A whole text with a table, brackets and other forms of the same figures must score 1.0. The same text with one wrong count, one wrong amount or one unknown source must score less, and a text with only wrong figures 0.
- **Voice Fidelity Controls**: Measured against genuine human author reference corpora. Distinguishes authentic personal style from generic bland LLM prose with a sensitivity gap $\ge 0.25$. If reference features are absent, the evaluator records `NO_DEMONSTRATED_VOICE_EFFECT` rather than defaulting to $1.000$.
- **Citation Integrity Controls**: Requires resolvable URLs and DOIs that match genuine source corpus metadata.
- **Judge Symmetry & Position-Bias Controls**: Audits pairwise judges using position-swapped candidate pairs and identical inputs (which must declare `TIE`).

---

## 3. Independent Metric Families

Metrics are strictly partitioned into **Final Output Quality** and **Assurance & Verification Coverage**:

### 3.1 Final Output Quality

Measures the intrinsic writing quality, accuracy, voice, and requirement adherence of produced prose:

A metric that finds nothing to measure in a text has no figure, and `benchmark-results.json` names the reason. Such texts do not count in a mean, and the report shows `n`, the number of texts behind it.

1. **Factuality (`factuality/v3-material`)**:
   - Compares a text with the material of its task: the sources, the context, the text to edit and the points that the text has to make. It is measured for every text.
   - *Right* is a figure of the material that the text gives for the same subject. "€20 million" and "20,000,000 EUR" are the same figure, and so are "5 minutes" and "300 seconds".
   - *Wrong* is a figure of the material that the text never gives, although it has another figure of the same kind in a sentence about the same subject. Also wrong is a citation in the text of a work that the task does not contain.
   - The score is the share that is right. A fact that a text leaves out does not count.
   - It cannot check statements without a figure, and it does not read the list of references for unknown works. The report therefore also counts the **figures to be checked by a person**: all that are in neither the task nor its material. `benchmark-results.json` lists them for each text.
   - Tested with the 33 texts of the first run, it called no correct figure wrong. It noticed 63 of 69 figures that were changed on purpose, and all invented sources. When a fact was cut out of a text, it took a related figure for a wrong version of it in 13 of 69 cases. So read the list `changed` before you conclude anything from a low score.
2. **Voice Fidelity (`voice-fidelity/v3-distance`)**:
   - Multi-dimensional distribution distance from held-out human reference author features (`DocumentFeatures`).
   - Penalizes distance in sentence length percentiles, punctuation rates, paragraph pacing, and lexical diversity.
   - Guarded with `NO_DEMONSTRATED_VOICE_EFFECT` when no reference profile exists.
3. **Meaning Preservation**:
   - Detects factual shifts, hedge additions/removals, polarity inversions, and causal shifts in rewrites.
4. **Requirement Satisfaction**:
   - Deterministic verification of word counts, outline sections, required points, and forbidden phrases.
5. **Structural Diversity (`structural-diversity/v2`)**:
   - Computes distance from reference human writing distribution.
   - Penalizes both rigid template collapse (hyper-uniformity) and chaotic randomness.
   - Reports normalized $[0.0, 1.0]$ score alongside raw coefficient of variation ($CV$).

### 3.2 Assurance & Verification Coverage

Measures the depth and integrity of pipeline verification stages:

1. **Citation Integrity (`citation-integrity/v3`)**:
   - Validates that citations resolve against known `case.source_corpus` URLs, DOIs, and author/year metadata. It reads citations as `howlwriter paper` does, so "(EU)" is none.
2. **Source Authority Quality**:
   - Classifies authority tiers (`PRIMARY_LAW`, `STANDARD`, `GOVERNMENT`, `SCHOLARLY`).
3. **Red Pen Critique Enforcement**:
   - Measures detection and elimination of AI slop words, filler, and passive bloat.
4. **Style Lint Compliance**:
   - Evaluates rule compliance across custom and built-in lint families.

---

## 4. Blinded Independent Judging

Subjective dimensions (clarity, coherence, naturalness, conciseness) are judged via pairwise blinded comparisons:
- **Randomized Position**: Candidate A and Candidate B are assigned randomly (50/50) to prevent position bias.
- **Blinded Evaluation**: Candidate system identities are stripped. The judge sees the task with its text to edit and its sources, the requirements, Candidate A and Candidate B.
- **Position Bias Tracking**: HowlWriter is Candidate A in every second comparison. The system monitors position win rates to detect judge bias toward A or B.
- **Provider Independence**: The judge uses `WritingRole.FINAL_REVIEWER` with `avoid_provider` set to the candidate's provider. Independence is audited and recorded as `INDEPENDENT`, `SAME_PROVIDER`, or `INDEPENDENCE_NOT_VERIFIABLE`.
- **No Answer Is No Tie**: If the judge's call fails, or its answer names no winner, the comparison is `INCONCLUSIVE`. It counts for neither side.
- **Deterministic Judge**: `--deterministic-only` judges by fixed rules, without a model. Prepared texts are always judged this way.

---

## 5. Statistical Rigor

- **Descriptive Statistics**: Mean, median, standard deviation, IQR, min, max.
- **Confidence Intervals**:
  - Wilson score interval for win rates.
  - Non-parametric 1,000-sample bootstrap 95% confidence intervals for score differences.
- **Sign Tests**: Exact two-sided binomial test under $H_0: p = 0.5$.
- **Effect Sizes**: Cohen's d (pooled standard deviation) and Cliff's delta.
- **Sample Size Guard**: If total samples $N < 5$, the system explicitly outputs `INSUFFICIENT EVIDENCE` rather than premature claims of victory.
- **Verdicts**:
  - `HOWLWRITER WINS`: Statistically significant improvement ($p < 0.05$, 95% CI > 0).
  - `BASELINE WINS`: Statistically significant degradation.
  - `TIE`: Negligible effect size within margin of equivalence.
  - `INCONCLUSIVE`: High variance or insufficient sample size.

---

## 6. Cost & Latency Transparency

Architecture has a real cost. The report shows what was measured, as medians over the texts that a system produced:
- Wall-clock latency (seconds), and the time of each pipeline stage that was timed
- Model calls
- Tokens, if the provider reported them for every call. HowlPlane passes no token counts on today, so this is `unknown`.
- **Latency, Call and Token Multipliers**: `howlwriter_full` divided by `strong_prompt`

A figure that was not measured is `unknown`. Nothing is estimated.

---

## 7. CLI & Deliverables

```bash
# Validate evaluator calibration, sensitivity gaps, and judge bias
howlwriter benchmark validate

# Test the benchmark itself with prepared texts. No model is asked.
howlwriter benchmark run --suite core --mock-models

# Compare the systems with your model (uses its quota)
howlwriter --provider claude benchmark run --suite core_2 --baseline raw_model,strong_prompt,howlwriter_full --repeat 3

# List benchmark cases
howlwriter benchmark list

# Render benchmark report
howlwriter benchmark report

# Compare a run with an earlier one. Exits 1 if howlwriter_full got worse, or if a figure
# is missing or was measured in another way.
howlwriter benchmark compare --current output/evaluation/benchmark-results.json --reference baseline.json
```

Reports are automatically written to `output/evaluation/`:
- `benchmark-summary.md` (Markdown summary)
- `benchmark-results.json` (Machine-readable full run record)
- `cases/{case_id}.json` (Individual case details)

## 8. Personal Scores: Naturalness and Voice Match

`howlwriter evaluate` computes two calibrated, per-document scores that
complement the benchmark metrics above: **Human Naturalness** (a percentile
against a reference set of human writing in the same context, scored only in
each dimension's mechanical direction, validated against deterministic
mechanical perturbations and attested AI documents) and **Personal Voice
Match** (a percentile against the author's own held-out writing, validated
against comparison-author documents). Both use the Mann-Whitney AUC with a
Hanley-McNeil interval for validation, both are withheld when the reference
set, the document length, or the validation cannot support a number, and
neither is an authorship probability. `--compare` evaluates a revision with
the existing meaning-preservation and factual-fidelity checks. The method,
thresholds and limitations are in [voice-intelligence.md](voice-intelligence.md).


The cleanup summary shows how many words entered cleanup, how many survived,
and why material was excluded. For a short discussion or peer reply, the
input count starts after title and reference selection. For other modes it
starts with the extracted document text. A fenced code example is excluded
from the voice sample, and prose resumes after its closing fence. A fence
left open extends through the end of the input.

Use the cleanup counts to inspect the sample behind a score. Assignment
length and individual scoring metrics use their own word-counting rules.
Comparison reports include cleanup counts for both the original and the
revision. The summary contains counts and reason labels only.

### Several documents

```bash
howlwriter lint drafts/ notes.md
howlwriter evaluate drafts/ notes.md --identity william
```

Both commands only read, so they take several documents and folders. A folder is read
with its subfolders in sorted order. Hidden files and folders are skipped, links to
folders are not followed, and a file reached twice counts once. `lint` takes `.md`,
`.markdown`, `.txt` and `.text` files from a folder; `evaluate` takes every format it can
read. A file named directly is always read.

With one file, the output is the single report. With several files or a folder,
`lint` prints each path with its findings and a closing count, and `evaluate` prints one
row per document with its word count, scores and profile. A score that is unavailable
shows as `n/a`. With `--json` the result is `{"files": [...]}`.

A document that cannot be read is named on stderr, the others are still reported, and
the exit code is 1. An empty folder, or one that cannot be listed, is reported the same
way. In text output, bytes of a file name that are not valid text show as `\xNN`. `evaluate --strict` exits 4 when a score is missing. `--compare`
works with exactly one document.
