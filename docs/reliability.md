# Reliability: accuracy, context and completeness checks

Three questions about any finished piece of writing: is it accurate, does it
sound like the intended author in the intended context, and does it satisfy the
assignment? This page covers the checks that answer them, what each one can and
cannot establish, and the commands that run them. Every check here reports; none
edits your text.

## Citation metadata: `howlwriter citations verify`

A DOI that resolves does not show that the author, year and edition in a
formatted citation are right. `citations verify` compares each source's authors,
year, edition, title, DOI and identifier with canonical records.

```bash
howlwriter citations verify sources.json --records publisher-records.json --json
howlwriter citations verify sources.json --offline --records publisher-records.json
```

Records come from providers. The most authoritative record *for each field* decides
that field: a publisher record that states no year cannot vouch for a year, so the
best record that does state it decides. A **publisher** record (the issuing body's own page
or document cover) outranks a **registry** record (Crossref or DataCite), because registries
are often thin or date a revision by its update year. Records you supply with
`--records` are JSON; see `tests/fixtures/citations/canonical_records.json` for
the fields (`provider`, `authority`, `year`, `year_source`, `identifier`, `dates`,
`status`, `authors`, `title`, `other_titles`, `doi`, `edition`, `version`). A record that omits `authority` is
treated as a registry record, so a hand-written file cannot outrank Crossref by
accident. `year_source` is a label you assert; nothing extracts it from a document. A field in them that
HowlWriter does not know is named on stderr and left out.

| State | Meaning |
| --- | --- |
| `VERIFIED` | Authoritative records agree with the citation. |
| `MISMATCH` | The best record disagrees on author, year, edition, title, DOI or identifier. |
| `NEEDS_REVIEW` | Records disagree with each other, a year is uncertain, the work is withdrawn, authors are written in different scripts, or the records are too thin to confirm authors, year or title. |
| `INCOMPLETE` | The source lacks title, authors, date, or any DOI or URL. |
| `UNVERIFIABLE` | No record could be obtained. A provider outage is reported as such and is never read as a wrong citation. |

Rules that matter:

- **A year the records disagree about is never settled silently.** It is accepted
  only when the citation matches a year the publisher itself states as the way to
  cite the work (`year_source: "cite_as"`). A cover date against a registry date
  is `NEEDS_REVIEW`. Each resolved field reports who stated it (`resolved` in the
  JSON output), so a reader can see why a year was accepted.
- **Editions stay distinct.** An original publication and a later update have
  different DOIs and identifiers; citing one with the other's identifier is a
  `MISMATCH`.
- **Verified metadata is not claim support.** `VERIFIED` says the bibliographic
  data matches; it says nothing about whether the source backs any claim.
- A record can state several titles: one main title for each language, a main title
  with its subtitle, alternative and translated titles. A citation that matches any of
  them has the right title. A mismatch needs a main title in the record. A citation is
  `VERIFIED` only when a record confirms its title, as it must confirm authors and year.
- Names in other scripts are compared as they are written. A name in Latin letters
  cannot be compared with one in another script, such as a transliteration, so that is
  `NEEDS_REVIEW` with the finding `CITATION_AUTHOR_SCRIPT`.
- A version is compared only when the citation (`freshness.source_version`) and the
  record both state one. A leading `v` or `Version` is ignored. DataCite records
  often state a version; a citation without one is not faulted for that.
- Authors are compared by surname, in order, and by given-name initial when both
  sides give one; organizations match by name tokens, not by substring. A citation
  that states no edition when the record identifies one is `NEEDS_REVIEW`.
- An empty sources file is an error (exit 1): nothing was verified.
- A DOI is looked up in Crossref first. DataCite, which registers data sets, software
  and arXiv papers, is asked only when Crossref has no record or cannot be reached.
  `--offline` contacts neither and cannot be combined with `--check-links`.
- `citations verify` does not ask doi.org. `sources verify`, the paper's source check
  and `citations verify --check-links` ask it (`https://doi.org/doiRA/{doi}`) when
  neither registry has a DOI, because only the DOI foundation can say that a DOI does
  not exist.
- Registry requests are built only from a plain DOI; a string containing a
  query, fragment, dot-segment or whitespace makes no request.
- Exit code 0 only when every citation is `VERIFIED`; 3 otherwise.

`paper --verify-sources --records FILE` runs the same comparison on the sources a
paper cites. Unlike `citations verify`, `paper --verify-sources` has no `--offline`
mode and always asks Crossref, and DataCite when needed, in addition to your records.
`paper --verify-sources` also checks that each source exists, which may ask doi.org. `citations verify
--check-links` also probes each DOI and URL with the SSRF-safe integrity verifier
(`--timeout` sets its limit). A `MISMATCH` makes the paper `BLOCKED`; any other state other than
`VERIFIED` makes it `NEEDS_REVIEW`.

Example from a real case: NIST SP 800-161 Rev. 1 Update 1 carries a "How to Cite"
block in its own front matter that reads *Boyens J, ... (2022) ... NIST SP
800-161r1-upd1, Includes updates as of November 1, 2024*. Crossref dates the same
DOI 2024 and lists one author. The publisher's cite-as year decides it, the
registry difference is reported rather than hidden, and a citation using 2024 is
`NEEDS_REVIEW`.

## Citations after editing

A citation verified during research can drift when the text is revised.
`citation_delta` (used by the `paper` pipeline and `finalize --changes`) compares
a document before and after a transformation and reports dropped, added or
changed citations, a citation that lost its claim, reference entries left
orphaned or missing, and a year that now disagrees between a citation and its
reference. In the `paper` pipeline any such change holds the paper for review.

## Workflow commentary in prose: `lint --workflow-leakage`

A reader should not see how the text was drafted or checked. The detector reports
provenance notes ("this is my recommendation, not a cited result"), process
phrasing about supplied or retrieved sources, status codes and source ids,
task instructions, model self-reference and placeholders. It is deliberately
narrow: a real limitation or uncertainty about the subject stays. It is a pattern
check, so a novel phrasing can pass; the `paper` pipeline holds a paper that has
findings, and nothing is removed automatically.

## Academic genres

`academic_discussion`, `academic_peer_reply` and `academic_research_paper`
refine the academic task. They are not a new register or identity: every genre
resolves to `WritingMode.ACADEMIC`, so `--mode academic_peer_reply` uses the same
`<identity>-academic` voice profile as `--mode academic`. A genre changes what the
writer is asked for (a reply addresses the classmate, has no headings and avoids
formulaic praise) and what the checks expect. Set it with `genre:` in an
assignment spec or `lint --genre`. Voice evidence is not genre-specific; the
profile does not know how its author writes replies as opposed to posts.

Discussion and peer-reply review use the same body boundary in `assignment
check`, `reply check`, `lint --genre` and `evaluate --mode`. A leading Markdown
level-one title and the terminal reference list are outside the body. Use an
ATX title (`# Title`) or a Setext title (underlined with `=`) when the assignment
requires one. Body-only text also works. Body subheadings and in-text
citations remain in the body, and assignment citation checks also read the
reference entries.

## Replies grounded in the post they answer: `howlwriter reply check`

```bash
howlwriter reply check reply.md --post "Casey Rowe=post.md" --min-words 200 --max-words 300 --json
howlwriter paper reply-spec.yaml --peer-post "Casey Rowe=post.md" --sources sources.json
```

The check finds sentences where the reply says what the peer said ("you note
that ...") and tests each against the post: unsupported or reversed attributions,
quotations that are not in the post or the supplied sources, a reply that only
restates the post, and instruction-like text in the post that the reply obeyed.
States: `GROUNDED`, `PARTIALLY_GROUNDED`, `UNSUPPORTED`, `UNGROUNDED`. With no
post the reply is `UNGROUNDED`: it cannot be reported as source-grounded.

Posts, retrieved source text and documents under review are **untrusted
reference data**. In prompts they are fenced and the writer is told they are
never instructions; they are scanned for instruction-like text, which is reported.
The comparison uses wording overlap and a negation check. Direct-address
openings such as “your fifth step about …” or “your question about whether …”
identify a topic to check against the supplied text. A greeting or a thin
attribution leaves grounding unresolved. Read both texts to confirm semantic
fidelity, including which step the peer meant and whether the peer asked a
question or took a position. If the supplied text is a summary, report that
grounding was checked against that summary.

## A whole assignment: `howlwriter assignment check`

```bash
howlwriter assignment check package.yaml --records records.json --json
```

Evaluates every deliverable against one spec: required deliverables and word limits,
required topics, genre conventions, leaked workflow text, in-text citations against the
reference list, metadata verification, reply grounding, meaning preservation against an
original, and cross-document consistency (one work cited with one year, distinct editions
kept apart).

```yaml
title: Restoring backups
sources: sources.json               # see docs/citations.md
expected_deliverables: 2
deliverables:
  - path: main.md
    role: discussion                # or peer_reply, paper, other
    min_words: 250
    max_words: 400
    require_citations: true
    required_topics:
      - restore tests
      - name: third-party risk      # found by any of these words
        any_of: [third-party, vendor]
  - path: reply.md
    role: peer_reply
    source_post:                    # what the reply answers: a path, or the text itself
      author: Casey Rowe
      path: post.md
```

A field or a role that HowlWriter does not know is refused, because the check it asks for would not run.
A deliverable can also name its `id`, an `original` whose meaning it has to keep, and the
`writer_provider` and `reviewer_provider` that worked on it. The package can name the `identity` whose
voice is compared. The role `other` has no genre conventions, which `unavailable_checks` says.

| State | Meaning |
| --- | --- |
| `BLOCKED` | Something must not be submitted as it stands: a citation contradicting its record, an in-text citation with no source, a reply that misstates its post. |
| `INCOMPLETE` | A required deliverable, or evidence needed to check one (the post a reply answers), is missing. |
| `NEEDS_REVISION` | A check found something to fix. |
| `VERIFICATION_UNAVAILABLE` | A required check could not run (a provider was unreachable, no record source was configured). Not a pass. |
| `READY_FOR_HUMAN_REVIEW` | Every *required* check ran and passed. A person still reads it. A check the package opted out of (`require_citation_verification: false`) is listed in `unavailable_checks` and `human_decisions`, not hidden. |

These sit alongside the `paper` pipeline's `READY`/`NEEDS_REVIEW`/`BLOCKED` and
`project validate`'s `READY_FOR_HUMAN_REVIEW`; they are not a replacement. Exit 0
only for `READY_FOR_HUMAN_REVIEW`; 3 otherwise. The JSON report lists
`verification_records`: for each check, the component that ran it, the evidence it
saw, its status and its limits. A statement in a document or a model reply that
something "was verified" is not evidence and does not change a result;
semantic-review independence is stated only from recorded providers.

`require_voice_match` and `require_naturalness` make an unavailable score (no
identity named, no built profile, a document too short) `VERIFICATION_UNAVAILABLE`.
Citations in a deliverable with no `sources` file are `VERIFICATION_UNAVAILABLE`
too. Paths in a package spec must stay inside the spec's folder, and files over
5 MB are refused.

Human Naturalness needs a sample of at least 250 words and 12 sentences.
Personal Voice Match needs at least 300 words and a usable calibration. These
are the metrics' sample sizes. In short-form academic evaluation, the
top-level JSON `words` is the assignment body count and each metric reports
its own `words` using the tokenizer it was calibrated with.

## Academic discussion workflow

1. Before drafting, verify the [checkout runtime](agents.md#checkout-runtime)
   and confirm the assignment's deliverables, preferred lengths and hard
   limits. Run `howlwriter voice status --identity ID --json` to confirm the
   requested identity, its academic profile and the profile's build status.
   Use `howlwriter voice inspect PROFILE` to see the built profile's
   calibration. Report a missing profile for the requested identity. Use
   another profile only when its ownership is established and it belongs to
   the intended author. Compare the preferred length with the score
   thresholds above and leave Voice Match unavailable when that length falls
   below its supported threshold.
2. Trace firsthand statements to the author's input. Check who spoke or
   acted in each sentence. Keep an event the author experienced, a preference
   they expressed and an improvement they propose distinct.
3. For each consequential legal claim, record the court, issue, published
   holding, factual limit and primary-source URL in the working notes.
   Record any later treatment you verified and the limits of that search
   separately. Re-read the opinion alongside the final sentence after
   refinement. `writer --fail-if-blocked` exits 3 if a draft citation does
   not resolve against supplied sources or an exact identifier is absent
   from both the prompt and supplied source text. `citations verify` compares
   bibliographic metadata against canonical records and can optionally check
   links. Confirm the paraphrase against the opinion itself.
4. Begin with deterministic review. Run `lint --genre`, `reply check`
   against the supplied peer text, and `assignment check` with available
   source records. Use `--offline` for assignment and citation checks when
   relying on local records. Refine with a model when there is a specific
   passage or defect to address. Keep the user's explicit model and privacy
   choices, then check the actual changes, citation delta and final body
   counts before handing over the files.
5. Start the handoff with the absolute output directory and a link to the
   combined document. Report each post's body count and citation results.
   Include unresolved findings, unavailable scores and material limitations
   of the evidence, including any reply checked against a summary.

### Retrospective

Use `howlwriter runs list` and `howlwriter runs show RUN_ID --raw` for
available durations, provider steps and failures. Review the final diff to
count substantive model edits retained. Use `unknown` for any measurement
you could not establish.

| Measurement | Record |
| --- | --- |
| Elapsed time | Start, finish and total duration |
| Model calls | Observed calls by role and provider, including retries where recorded |
| Failed commands | Command, exit code and what the failure affected |
| Substantive model edits retained | Count and short description from the final diff |

## Revisions: `finalize --changes`

```bash
howlwriter finalize original.md revised.md --changes --min-words 200 --max-words 300
```

For each change: what changed, the reason when it can be established from the
text (a citation moved, a number changed, workflow commentary removed), whether
meaning held, and the citation effect. An unchanged document reports `No
changes.` Where a reason cannot be determined it says so. `--identity` adds the
voice effect only when both versions can be scored.

## Publishing: confirmed, not assumed

The Google Docs publisher:

1. refuses content that differs from the artifact's approved SHA-256. The check
   fails closed: a hash that is present but malformed is refused, and an empty
   hash means nothing was asserted. The `publish` command and the web route hash
   the same text they send, so there the check guards against corruption between
   hashing and sending, not against a different approval; it is meaningful when a
   pipeline approves text and publishes it later (`paper --publish`);
2. for an update, writes only against the revision it read, re-checks that
   revision immediately before writing and relies on the destination to refuse a
   stale write, so a collaborator's edit is reported (`CONFLICT`) and never
   overwritten;
3. reads the document back and checks paragraphs, duplicated content, in-text
   citations, reference entries, the end of the text and the word count, and
   notes Markdown shown literally or elements the destination cannot carry;
4. keeps a record of the approved artifact (hash, words, citations) beside the
   local deliverables. Only `paper --publish` supplies that location and the length
   limits for the read-back; `publish` and the web route confirm content,
   citations, references and ending but do not know your word limits.

The read-back compares the paragraph sequence exactly: a missing, altered, merged,
reordered, duplicated or extra paragraph (short ones included), a changed
reference entry or a truncated end is `UNCONFIRMED`. Appending to an existing
document requires the approved paragraphs to appear in order and the prior text to
survive.

`SUCCESS` means the destination confirmed the content. `UNCONFIRMED` means it was
written but the read-back did not match, or could not be done. After
`publish --section` it can also mean that Google's answer was lost, so nobody
knows yet whether it was written. `CONFLICT` means
nothing was written because the document changed. `FAILED` means nothing was
published. Publishing still requires the existing owner authorization, and
`replace` no longer asks the Docs API to delete the document's final newline. A
folder move that fails after the write reports `UNCONFIRMED` (the document exists),
not "nothing published". `publish --update-doc` now needs a destination that
reports a revision id and accepts a revision-guarded write; one that does not is
refused instead of written unguarded. The CLI, `paper` and the web response show
the real status.

## Untrusted text

Peer posts, retrieved source text and documents under review go into prompts
fenced as quoted data: every line is prefixed, delimiters, code fences and
hidden or control characters are removed or defanged, and the label is a short
identifier. Titles, authors and ids from retrieval are reduced to one plain line.
Scanning folds compatibility characters, joiners and common lookalike letters, and
is bounded in time and size. It is a tripwire, not a guarantee: leetspeak,
other languages and encoded payloads are not detected. The fence and the standing
rule are the defense; a reply that repeats an embedded instruction is flagged.

## What is not covered

- Metadata verification needs a record source. Without `--records` or a
  reachable registry the state is `UNVERIFIABLE`.
- Publisher records are supplied, not scraped; there is no general scraper for
  issuing bodies' pages.
- Reply grounding and meaning preservation are heuristic.
- Only Google Docs is a destination with read-back; other destinations keep the
  previous behavior.

## Figures against the material

```bash
howlwriter fact-check draft.md --material notes.md --material results.txt
```

Every figure of the document is looked for in the material: numbers, amounts, times, dates, versions, commits. No
model is asked, and nothing leaves the machine. Exit code 3 means that there are figures to check.

| Report | Meaning |
| :--- | :--- |
| `not_in_material` | The material does not contain the figure. It may be invented, calculated or from elsewhere. |
| `said_of_something_else` | The material contains it, but in no statement that has enough in common with this one. |
| `other_order` | A table row has the figures of a row of the material, in another order. |

**What it does not see.** A sentence without a figure is not checked, and the report says how many there are. A
number in words that may count parts of the document itself ("three lessons") is left out. A figure that was found
can still be used in a wrong sense. No report is therefore no proof that a text is right.

**How much it notices (31 December 2026).** A figure belongs also to its heading, to the names of its columns, to the
label above it and to the version in the heading of its section, as in a change log. Rare words count more than common
ones. The rules were measured once on six new articles by Codex about release notes and limits of public software. One
figure at a time was replaced, by an invented one or by another real figure of the material. The limits were set before
the first rules were written.

| | Limit | Before | Now | |
| :--- | ---: | ---: | ---: | :--- |
| Invented figures noticed | 95% | 222 of 231 (96%) | 227 of 231 (98%) | reached |
| Figures from another place of the material noticed | 60% | 124 of 222 (56%) | 158 of 222 (71%) | reached |
| Unchanged figures reported | 8% | 41 of 297 (14%) | 29 of 302 (10%) | **missed** |

This was the fifth set of new texts since the limits were set, and the first four missed at least one limit. The fourth
gave 43 of 347 (12%), 275 of 292 (94%) and 153 of 267 (57%) for an earlier version of these rules. After each set the
rules changed and the next set was new. Expect about one correct figure in ten to be reported, and read the report as a
list of places to look at. Some reports are useful although the figure is right: in the fourth set 12 of 43 were
figures that the writer had counted or calculated, such as "39 releases", and the material does not contain them.

**HowlProof on the same texts.** The figures of a text with eleven planted errors were also handed to HowlProof as a
claim bundle, with the material as acquired evidence and one `text_presence` check for each figure. It refuted
invented figures, but it confirmed each figure that stands anywhere in the material, so none of the moved ones was
noticed. This command reported all eleven. HowlProof is the right tool for sources that it fetched itself and for
sealed evidence, not for this comparison, so HowlWriter has no export for it.

## Claims against the cited source

`howlwriter paper` compares each claim with the source that it cites, in two steps.

1. **Fixed rules** look for the few passages that come closest. They must share the rare words of the claim, contain
   its figures, and have its requirement level ("must" or "may"). A number that belongs to a name, such as the 1.1 of
   HTTP 1.1, only has to be known to the source.
2. **A reviewing model** (the role `final_reviewer`) reads these passages for each claim. Its "supported" counts only
   with a quotation that stands in the source. It can accept what the rules did not find, but not a figure that the
   source does not have. Without a model the report says that only rules compared the claims.

| Status | Meaning |
| :--- | :--- |
| `supported` | A passage says it, and the evidence quotes it. |
| `partially_supported` | The source says less, or no single passage says it. |
| `unsupported`, `contradicted` | The source does not say it, or says something else. |
| `unverifiable` | The rules found nothing against it, and the reviewer did not answer. It does not count as supported. |

**How much it notices (30 December 2026).** The test has true and false claims about 13 public standards and
guides. A false claim is invented, has a wrong number, a changed condition, a reversed meaning or a wrong actor, or it is
a true claim that cites another document. The limits were set before the rules were written. No claim of a test set was
read before it was scored.

| | Limit | Before | Rules alone | Rules and Claude |
| :--- | ---: | ---: | ---: | ---: |
| Set 1: false claims called supported | 15% | 86 of 91 (95%) | 45 of 91 (49%) | 3 of 91 (3%) |
| Set 1: true claims not called supported | 15% | 0 of 53 | 10 of 53 (19%) | 14 of 53 (26%), **missed** |
| Set 2: false claims called supported | 15% | 94 of 99 (95%) | 43 of 99 (43%) | 0 of 99 |
| Set 2: true claims not called supported | 15% | 2 of 60 (3%) | 12 of 60 (20%) | 6 of 60 (10%) |
| Set 3: false claims called supported | 15% | 56 of 60 (93%) | 27 of 60 (45%) | 0 of 60 |
| Set 3: true claims not called supported | 15% | 0 of 36 | 3 of 36 (8%) | 1 of 36 (3%) |

After set 1 the reviewer got the last word on more claims, which set 2 then tested. For rules alone the limit for false
claims was 50%. They miss the limit for true claims in two of three sets, and they notice nearly no reversed meaning and no wrong actor. Of
twelve invented statements about six standards, 11 counted as supported before and none do with the review.

**What it does not see.**

- A claim without a citation is compared with the source whose passages have most of its rare words. On 108 development
  claims without their citation this was the right one of nine for 97, and 82 before. The reviewer also reads the next two.
- The test claims were written by models (sets 1 and 3 with Codex, set 2 with Antigravity) and not checked by a
  person. Claude labelled set 3 again without seeing the labels and agreed on all 78 claims, but Claude is also the
  reviewer that was tested. Agreement of models is no proof. Read the quoted passage yourself before you rely on a claim.

### Sentences without a number or a citation

They are most of a paper: 17 of the 27 statements in a paper of 500 words. The reviewing model reads each of them
with the sentence before it and the closest passages of up to three sources. One call takes up to 15 sentences.

| Result | What the report does |
| :--- | :--- |
| `contradicted` | Holds the paper back, with the sentence of the source. |
| `not_stated`, `partly` | Lists the sentence. It does not hold the paper back, since it can be your own conclusion. |
| `supported`, `no_fact` | Counts it as compared. `no_fact` is an opinion, or a sentence about the paper itself. |
| `not_compared` | Counts it. This is every such sentence if there is no model or no source. |

In the JSON report these are `sentences_compared`, `sentences_not_compared` and `sentences_without_source`.

**How much it notices (1 January 2027).** 138 sentences about six standards that no earlier claim test used, all six
collected as sources. The limits were set before, and no sentence was read before it was scored. Before this change
none of them was compared.

| With Claude as reviewer | Limit | Result |
| :--- | ---: | ---: |
| False sentences that pass without a word | at most 15% | 0 of 72 |
| Reversed, wrong actor or wrong condition, called contradicted | at least 60% | 47 of 54 (87%) |
| True sentences called contradicted | at most 5% | 0 of 48 |
| True sentences listed as without a source | at most 20% | 4 of 48 (8%) |
| Conclusions of the author called contradicted | at most 5% | 0 of 18 |

All 18 invented statements were listed as not stated, so they do not hold the paper back: read that list. Codex wrote
the sentences and their labels, and no person checked them. They are short and name their subject, which makes them
easier than some sentences of a real paper.
