# Humanization

## What this is not

AI-detector evasion is **not** the objective. AI detectors are unreliable
and are not treated as an objective measurement anywhere in this codebase.
There is no code in this project that tries to beat, fool, or score against
a detector, and none should be added. HowlWriter does **not**:

- call AI detectors,
- optimize detector scores,
- intentionally misspell words,
- inject grammar errors,
- randomly alter punctuation,
- introduce fake personal anecdotes,
- add false uncertainty,
- deliberately corrupt prose,
- rewrite repeatedly until some classifier says 'human'.

The quality target is **authentic writing**, not classifier manipulation.

## What this is

Humanization means making AI-assisted writing read more like the actual author
wrote it. When a Voice Profile exists (see [docs/voice.md](voice.md)), the
target is that author's voice, not a generic 'conversational' template.
Authentic writing often contains fragments, uneven sentence lengths, unusual
transitions, slight repetition, personal expressions, and occasional roughness.
HowlWriter does not remove these simply because a model would normally smooth
them away.

The Humanizer's priorities are:

1. **Preserve facts** -- numbers, dates, percentages, names, attribution,
   technical terms, citations, uncertainty/hedging, and causal meaning.
2. **Preserve intent** -- the author's argument, question, criticism,
   emphasis, and stance.
3. **Preserve author voice** -- uneven rhythm, contractions, personal phrasing,
   concrete details, humor, opinion, mild roughness.
4. **Remove generic LLM habits** -- canned openings, canned conclusions,
   mechanical transitions, formulaic contrasts, repetitive three-part lists,
   generic intensifiers, abstract corporate filler, and artificially uniform
   structure.
5. **Make the minimum necessary edit** -- if the input is already clean and
   natural, the best result is **zero changes**.

## Writing modes

Mode-specific instructions guide the model-backed Humanizer. Current modes:

- `linkedin` / short-form: direct opening, conversational human tone,
  preservation of natural pronouns ('I', 'you', 'your business'), compact
  paragraphs, varied sentence length, no corporate whitepaper jargon, no
  unnecessary conclusions, no algorithmic engagement bait ('Agree?'), no fake
  viral hooks ('Let that sink in'), no hashtag spam (2-4 relevant tags permitted),
  and no emoji bullets.
- `academic`: keep formal clarity, citations, technical terminology,
  qualifications, scholarly tone; remove generic LLM filler but do not
  casualize.
- `technical`: preserve precise terminology and numbers, remove marketing
  language.
- `casual`: keep relaxed voice, contractions, fragments, personal phrasing.

Use a mode from the CLI:

```bash
howlwriter humanize post.md --mode linkedin
howlwriter howl post.md --mode academic
```

## Saying what to change

Without further words HowlWriter only removes wording that sounds generated, and a clean text
comes back as it was. `--instruction` says what else the author wants:

```bash
howlwriter howl proposal.md --instruction "Shorten to 90 words and use the active voice."
howlwriter humanize notes.md --mode email --instruction "Move the deadline to the top."
```

- The instruction outranks the wish to change as little as possible. It does not outrank the
  facts: what stays in the text stays true, and nothing is added that the text does not say.
- The check of the meaning knows the instruction. A passage that had to go is no error, a
  changed figure still is. Numbers that are gone are still listed, so look at them.
- What the instruction needs and the text does not hold, such as a name or a date, is left out
  and named under "Warnings" in the report.
- It needs a model. With `--deterministic` it is an error and is not ignored.
- For a new text, put such wishes into the outline as a `style_note`.

## The pattern families

`humanize/detector.py` detects the humanization-relevant subset of
`linting/engine.py`'s findings (see [docs/architecture.md](architecture.md)
for why the two are not a separate pattern list):

| Rule code | What it flags |
| --- | --- |
| `AI_STYLE_BANNED_WORD` | A configured banned word (`delve`, `tapestry`, `crucial` by default) |
| `AI_STYLE_NOT_X_BUT_Y` | 'It is not X, it is Y' / 'It is not just X, it is Y' contrast constructions |
| `AI_STYLE_FORMULAIC_CONTRAST` | 'Not only X but also Y' / 'This is not about X; it is about Y' patterns |
| `AI_STYLE_EMPTY_TRANSITION` | Empty setup phrases such as 'At its core,' 'In today's rapidly evolving...' |
| `AI_STYLE_CANNED_OPENING` | Canned opening phrases (early paragraphs only) |
| `AI_STYLE_CANNED_CONCLUSION` | 'In conclusion,' 'The reality is,' 'Ultimately, it is clear that...' |
| `AI_STYLE_GENERIC_TRANSITION` | Mechanical overuse of `furthermore`, `moreover`, `additionally`, `consequently`, etc. |
| `AI_STYLE_GENERIC_INTENSIFIER` | Abstract intensifiers such as `crucial`, `pivotal`, `transformative`, `groundbreaking` |
| `AI_STYLE_CORPORATE_FILLER` | `leverage`, `synergy`, `unlock`, `empower`, `drive value`, `seamless`, `holistic`, etc. |
| `AI_STYLE_REPETITIVE_TRICOLON` | Three or more parallel three-item lists in one document |
| `AI_STYLE_REPETITIVE_MINI_CONCLUSION` | Paragraphs repeatedly ending with mini-conclusion phrases |
| `AI_STYLE_EXCESSIVE_EM_DASH` | Four or more em dashes in one document |
| `AI_STYLE_REPETITIVE_PARAGRAPH_STRUCTURE` | Three or more paragraphs opening with the same word |
| `AI_STYLE_PARAGRAPH_LENGTH_SYMMETRY` | Paragraphs with suspiciously uniform sentence counts |
| `AI_STYLE_EXCESSIVE_RHETORICAL_QUESTIONS` | Question sentences making up a quarter or more of the document |
| `AI_STYLE_ENGAGEMENT_BAIT` | Formulaic calls for engagement ('Agree?', 'Thoughts?', 'Drop a comment') |
| `AI_STYLE_FAKE_RHETORICAL_HOOK` | Viral hooks ('Let that sink in', 'Here's the thing', 'This changes everything') |
| `AI_STYLE_HASHTAG_SPAM` | Hashtag walls exceeding 4 tags |
| `AI_STYLE_EMOJI_BULLETS` | Emoji used as list bullet points |
| `AI_STYLE_MOTIVATIONAL_SLOP` | Generic corporate cheerleading ('The future belongs to', 'unlock your true potential') |

Excessive headings and excessive bold are detected too
(`AI_STYLE_EXCESSIVE_HEADINGS`, `AI_STYLE_EXCESSIVE_BOLD`), but
`humanize/detector.py` leaves them out of its subset -- they read as
formatting/structure concerns rather than 'this sentence sounds like an
AI wrote it.' They still surface through `howlwriter lint`.

Every rule is config-gated: absent from `config.banned_words` /
`config.banned_patterns`, a rule finds nothing. Nothing here is hard-coded
as universally wrong -- see [docs/architecture.md](architecture.md) for how
the gating works.

`lint`, `howl`, `humanize` and `paper` take your own settings from a file with
`--config config.yaml`:

```yaml
banned_words:              # in place of the built-in list
  - leverage
  - {word: utilize, replacement: use}
banned_patterns: [hashtag_spam, engagement_bait]   # in place of all built-in checks
apply_safe_rewrites: yes   # puts the replacements in
humanization_strength: low
voice_examples: off        # no model sees passages of your own writing
```

A field or a value that HowlWriter does not know stops the command before a model
is called. A setting that nothing uses, and a pattern that no check looks for, are
named.

## Findings over rewrites

The default behavior for every pattern above is **findings-only**. The one
exception is `humanize/rewriter.py`'s `SafeRewriter`: a literal
substitution of a banned word for its configured replacement --
`banned_words: [{word: delve, replacement: 'look into'}]` -- and only when
`config.apply_safe_rewrites` is explicitly set. No pattern-based rewriting
(rewriting a 'not X but Y' sentence, restructuring a paragraph, cutting a
rhetorical question) happens automatically anywhere in this codebase.

Prose-level rewriting that genuinely 'makes this sound less AI' needs
judgment a regex cannot provide. That is `humanize/rewriter.py`'s
`HumanizerRewriter` Protocol -- model-backed, unconfigured by default
(`NotConfiguredHumanizer`), and not invoked by the `howl` pipeline unless a
caller wires an implementation in.

## Zero-change behavior

If the input is already natural and free of the patterns above, the
Humanizer returns the original text exactly and reports zero changes.
A clean human-written paragraph surviving untouched is **success**, not a
failure. The model prompt explicitly instructs the Humanizer to do this.

## Minimal editing and change reasons

Every model-backed edit should have a reason. The Humanizer prompt asks the
model to return a reason from a compact taxonomy:

- `GENERIC_LLM_PHRASE`
- `REDUNDANT_SETUP`
- `CANNED_TRANSITION`
- `CANNED_OPENING`
- `CANNED_CONCLUSION`
- `UNNECESSARY_SUMMARY`
- `VOICE_MISMATCH`
- `OVERPOLISHED`
- `REPETITIVE_STRUCTURE`
- `CORPORATE_FILLER`
- `RHYTHM_NORMALIZATION`
- `FACT_PRESERVATION_NOTE`

`ChangeRecord` stores the reason alongside the description, and
`WritingReport.render_text()` includes it when present. This keeps
Humanizer output explainable without inventing fake precision.

## Voice Profile integration

If `config.voice_profile` is a path to an existing JSON file, the Humanizer
loads it as a `VoiceProfile` and includes real statistics
(sentence-length mean/stdev, contraction rate, fragment rate, etc.) and up
to three representative examples in the prompt. It never synthesizes a fake
'Voice match: 92%' score. If `voice_profile` is not a file path, it is
treated as an author label and no profile is injected.

An identity profile (see [voice-intelligence.md](voice-intelligence.md)) may
carry `supporting_evidence.json` -- tendencies from the author's informal
chat messages. It is rendered last, labelled low weight, and the prompt
states that it never overrides the mode's rules, the context traits, or
formality, and must not introduce casual phrasing. The report's voice match
is filled only from a calibrated profile, as a percentile with its basis.

## Over-polish handling

The Humanizer should often move *away* from unnecessary polish. It must not
upgrade vocabulary, replace simple verbs with formal ones, remove
contractions, add transitions the author did not need, convert opinions
into neutral consultant prose, add summaries, remove humor, or smooth away
mild natural repetition. The goal is to keep the author's actual voice, not
to produce structurally perfect prose.

## Academic boundary

Academic mode stays academically appropriate. It keeps formal clarity,
citation structure, technical terminology, qualifications, and scholarly
tone. It removes generic LLM filler, canned transitions, repetitive
summaries, inflated importance language, and mechanical paragraph
structures. It does not inject casual contractions, jokes, fragments, or
LinkedIn-style language merely because the author's short-form Voice Profile
contains them.

## Meaning preservation

Naturalization may change style but may not change proposition. Two checks look for that: fixed rules, which run
every time, and a second model, the semantic reviewer.

The fixed rules (`review/statements.py`) compare each sentence that changed with the one it was, and quote the place:

| What | For example |
| :--- | :--- |
| Figures and units, also written out | "40 minutes" and "14 minutes", "5 mg" and "5 g", "hourly" and "weekly" |
| Names, terms and identifiers | "CVE-2021-44228" and "CVE-2021-45046", "encrypts" and "hashes" |
| A term in a sentence that is the same otherwise | "the restore took 40 minutes" and "the backup took 40 minutes" |
| Who says it, and citations | "critics say" and "officials say"; "(Lee, 2024)" was dropped |
| Who does it to whom | "the supplier paid the contractor" and "the contractor paid the supplier" |
| How sure it is | "may reduce" and "reduces", "suggests" and "proves" |
| Opinions and other opposites | "praised" and "criticized", "rose" and "fell", "legal" and "illegal" |
| Negation | "does not cover" and "covers", "unlikely" and "likely" |
| How many, and which ones | "most" and "all"; "only managers can" and "managers can"; "new members" and "members" |
| Items of a list | "machinery and spare parts" and "machinery" |
| Conditions | "if the keys are handed in" was dropped; "only if" and "even if" |
| Order and causes | "before" and "after", "is linked to" and "causes" |
| Obligations | "must" and "should", "may" and "must" |
| Whole sentences | one was left out or added |

They do not report another way to say the same thing: "failed to start" and "did not start", "may not" and "is
forbidden", "a quarter" and "25%", "the board approved it" and "it was approved by the board", "is rarely late" and
"is late on rare occasions". Words such as "furthermore" may go, code has to stay as it is, and a passage may move.

Rules do not understand a text. They miss a replaced word if the rest of the sentence changed as well: "The team replaced
the pump after the leak" can become "After the leak, the team replaced the valve". They also miss an adjective or a time
that was dropped ("closed at night", "closed"), "a payment" that became "two payments", and what a sentence only implies.
On the other hand they do not know all words that mean the same, so "the storm" and "the hurricane" can be reported. A
sentence without a common word at the same place counts as a reworded one, not as left out. `PASS` means that the rules
noticed nothing.

How much they notice was counted on pairs of sentences that a model of another provider had made up, and that nobody had
read: of 240 changes they notice 185 (77%), and of 240 harmless edits they report 24 (10%). So about every fourth change
passes, and a report can be wrong: read the quoted place. On revisions by people they do worse, and two of the limits
that were set in advance are missed.
[Stabilization](stabilization.md#gate-4-meaning) has the results for public data and the kinds that are noticed least.

The reports of `howl` and `humanize` end with the status and what holds the text back,
as the report of `paper` does:

```text
STATUS: NEEDS_REVIEW
  The meaning may have changed
    - "$45,000" appeared 1x in the original vs 0x in the revision. In: "The work costs $45,000 and takes eight weeks."
    - "must" became "should". In: "Every team should test the restore."
    - This sentence was left out: "The second site has no backup."
    - The code block that begins with "def read(path):" was changed or removed.
  Banned words are left in the text
    - leverage
```

A verdict that is not `PASS` always comes with its reason: the differences, or else the
summary of the reviewer. `howl` adds a length outside the limits and points of the
outline that are missing. The status stands in the report; the exit code is 0 for every
text that was written.

A review counts only if its verdict can be read. An answer without a clear verdict is
reported as `FAIL` with this reason, never as `PASS`.

A text that a model changed is `READY` only if a model compared it with the original.
The fixed rules alone notice only a part of the changes. Without a model for the role
`final_reviewer` the status is `NEEDS_REVIEW`, and the reason says so. If the reviewer
comes from the provider that wrote the text, the report calls the review a weak check.
`howlwriter --review-provider NAME ...` names another one.

## Code, lists and hashtags

Every command that writes a text gives back what it did not mean to change. Code blocks
(fenced with ``` or `~~~`, or indented), the indentation of lists, two spaces that break a
line, and hashtags stay as they are. The replacement of banned words (`apply_safe_rewrites`)
leaves code, links, file names and hashtags alone too. A word that stays there is still
reported, so the author can decide.

## Red Pen coordination

The Humanizer transforms prose; the Red Pen critiques remaining problems.
They may share explainable categories (corporate filler, redundant setup),
but their responsibilities stay distinct: Humanizer performs the rewrite,
Red Pen flags what is still wrong.
