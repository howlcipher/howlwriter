# Stabilization

HowlWriter can do a lot. What is missing is evidence that a text gets better through it. Until that evidence
exists, work goes into correctness, writing quality, the author's voice, reliability and real use. New side
features wait.

This page says what has to be shown, how it is measured, and which result counts. It was written **before** the
improvements that it judges. Open work and progress are in HowlProject (project `howlwriter`, milestone
`stabilization`), not here.

Thresholds set on 2026-12-27, for `main` at `493f1eb`. A threshold is changed only with a reason and a date, and
never after the run that it judges.

---

## Where it starts

| Question | Known on 2026-12-27 |
| :--- | :--- |
| Does it write better than one careful prompt? | No. A blind judge preferred the prompt in 11 of 11 tasks ([first valid run](evaluation.md#result-of-the-first-valid-run-2026-12-25)). |
| Does it leave less to check? | Yes. 15 figures that were not in the material, against 53 of the careful prompt and 123 of the bare task. |
| What does it cost? | 3 calls and 48 seconds a text, against 1 call and 10 seconds (medians). Tokens are not reported. |
| Do its texts vary enough? | No. Twenty pieces converged on 9 of 18 dimensions ([measured result](voice-corpus.md#measured-result-2026-12-25)). That run had no text written without HowlWriter, so it cannot say whether HowlWriter or the model is the cause. |
| Does a voice profile help? | Unknown. It was never compared with a model that gets the same writing examples. |
| Do the fixed checks notice a changed meaning? | Partly, see gate 4. |

---

## Gate 1: value

**To show:** With the same task, the same material and the same model, HowlWriter gives the author a better result
than one careful prompt.

Two runs decide, each made once: a development run with the 11 tasks of `core_2`, and at the end a final run with
the 14 tasks that no run has used until then. Nothing is changed after the final run to improve its result.

**Passed if, in the final run,**

1. a blind judge from another provider prefers HowlWriter in at least 6 of 14 tasks. Two equally good systems reach
   that in 79 of 100 runs, a system that wins one task in four only in 11.
2. its texts leave at most half as many figures to check as those of the careful prompt,
3. it keeps the length and the stated requirements at least as often, and
4. no text is missing because HowlWriter failed.

For the development run, the first number is 5 of 11. "Better" is claimed only from 11 of 14, or 9 of 11, on
(p = 0.03). If only the first condition fails, the result is "less to check, but a worse text", and the gate is
not passed. Calls, time and an estimate of the tokens are reported without a threshold.

**Development run, 28 December 2026: missed** ([result](evaluation.md#result-of-the-second-run-2026-12-28)).

| Condition | Limit | Result | |
| :--- | ---: | ---: | :--- |
| 1. The judge prefers HowlWriter to the careful prompt | 5 of 11 | 3 of 11 | **missed** |
| 2. Figures to check, compared with the careful prompt | at most half | 40 of 68 (59%) | **missed** |
| 3. Length kept, compared with the careful prompt | at least as often | 10 and 11 of 11 | **missed** |
| 3. Requirements met, compared with the careful prompt | at least as often | 10 and 9 of 11 | reached |
| 4. No text is missing | 0 | 0 | reached |

The final run has not been made. Its 14 tasks stay unread until the texts are better organized.

A control showed on 28 December 2026 that one text for each task is too few: the careful prompt, run again, lost 4 to 14
against its own earlier texts. The final run therefore needs several texts for each task. How many is fixed before it.

## Gate 2: variety

**To show:** Texts for different subjects are not all built alike, and HowlWriter does not make them more alike
than the model does by itself.

**Measured with** an author whose texts are public, so that everybody can repeat it: twenty pieces on new subjects,
judged by passages of the same length ([method](voice-corpus.md)). The variety is measured after each step (draft,
edit, humanize), and for the same model without HowlWriter.

**Passed if**

1. fewer than 7 of 18 dimensions converge. This limit has been in the code since 2026-09-02.
2. at most one dimension more converges than for the model that is asked directly, with the same writing examples.

Variety that comes from chance, forced sentence lengths or deliberate mistakes does not count as a correction.

## Gate 3: voice

**To show:** A voice profile brings a text closer to its author than the same writing examples in a prompt.

**Measured with** public authors. Half of the texts of an author build the profile, the other half is the yardstick.
The measure is not one of HowlWriter's own: how far the frequencies of function words and of short letter sequences
are from the author's unseen texts, compared with those of nine other authors.

**Passed if** the piece written with the profile is closer to the author in at least 15 of 20 pairs (p = 0.02).
With 8 to 14 of 20 the profile is no better than examples in a prompt, and the recommendation is to simplify it.

An author's own private texts are measured only on their machine, and only numbers leave it. Similarity of style is
no proof of who wrote a text.

## Gate 4: meaning

**To show:** A subtle change of the meaning is noticed also when no second model reads the text, and a harmless
rewording is not reported.

| Fixed checks, at the start | Changes noticed | Other edits reported |
| :--- | ---: | ---: |
| 144 pairs written for the development: numbers, units, attribution, terms, qualifiers, opinions, negation, scope, conditions, order, causes, obligations | 23 of 96 (24%) | 12 of 48 (25%) |
| Revisions of Wikipedia articles ([VitaminC](https://github.com/TalSchuster/VitaminC), 6,000 pairs of the test part) | 1,129 of 2,171 (52%) | 708 of 3,829 (18%) |
| Revisions annotated by hand ([IteraTeR](https://github.com/vipulraheja/IteraTeR), test part): changed meaning, and corrections of the language | 10 of 35 (29%) | 1 of 88 (1%) |
| Whole texts that HowlWriter edited in the first benchmark run. Read by hand, none of the edits changed a fact. | | 3 of 11 |

**Passed if**

1. of pairs that a model of another provider wrote, and that nobody reads before the last measurement, at least 70%
   of the changes are noticed and at most 12% of the harmless edits are reported. That is about three times as many
   and half as many as at the start.
2. in the VitaminC part, the two rates are at least 50 points apart (34 at the start). Its "not factual" edits also
   add details, so a report on one of them is not always wrong.
3. at most 3 of the 88 corrections of the language in the IteraTeR part are reported.
4. in the next benchmark run, at most 2 of the 11 texts get a report that is wrong when it is checked by hand. A
   check that reports something in every text is of no use to the author.
5. each category has a regression test.

The data sets are not part of this repository. Only their training and development parts may be used to improve the
checks.

**First measurement, 27 December 2026: not passed.** The rules had been finished before it (commit `659bc2e`). GPT-6.2
wrote the 120 changes and the 60 harmless edits, and only the counts were looked at.

| Condition | Rules at the start | New rules | |
| :--- | ---: | ---: | :--- |
| 1. Sealed pairs, changes noticed: at least 70% | 35 of 120 (29%) | 88 of 120 (73%) | reached |
| 1. Sealed pairs, harmless edits reported: at most 12% | 28 of 60 (47%) | 12 of 60 (20%) | **missed** |
| 2. VitaminC, distance of the two rates: at least 50 points | 52% and 18%: 34 | 85% and 34%: 51 | reached |
| 3. IteraTeR, language corrections reported: at most 3 of 88 | 1 | 4 | **missed** |
| 4. Texts of the next benchmark run | | | open |
| 5. A regression test for each category | | | reached |

The new rules notice two and a half times as many changes. They also have a cost: more language corrections are
reported than before, and more of the "not factual" edits of Wikipedia (1,316 of 3,829 against 708). Of the changes in
GPT-6.2's pairs they notice nearly all of the numbers, the units and the obligations, and only half of those of who
says something and of the scope.

The rules had been developed with pairs that Claude wrote. On other pairs by Claude, unread as well, they reported only
3 of 60 harmless edits. Examples by one author, even unread ones, say too little about the words of another.

**Second measurement, 27 December 2026: not passed.** The rules were changed with further pairs by GPT-6.2 that were
read, then finished, and measured once on new material: 240 changes and 240 harmless edits by GPT-6.2 that nobody had
read, 6,000 other pairs of the VitaminC test part, and 880 random corrections of the language from the full IteraTeR
test part. No unused corrections labelled by people were left. These labels come from a classifier that was at least 99%
certain; where people had labelled such edits too, they saw a changed meaning in 1 of 145. The selection was fixed
before the measurement, with the same share as limit (30 of 880).

| Condition | Rules at the start | After the first round | After the second round | |
| :--- | ---: | ---: | ---: | :--- |
| 1. Sealed pairs, changes noticed: at least 70% | 62 of 240 (26%) | 162 (68%) | 185 (77%) | reached |
| 1. Sealed pairs, harmless edits reported: at most 12% | 104 of 240 (43%) | 54 (23%) | 24 (10%) | reached |
| 2. VitaminC, distance of the two rates: at least 50 points | 33.3 | 48.9 | 49.3 | **missed** |
| 3. Language corrections reported: at most 3.4% | 39 of 880 (4.4%) | 38 (4.3%) | 43 (4.9%) | **missed** |
| 4. Texts of the next benchmark run with a wrong report: at most 2 of 11 | 3 of 11 | | 4 of 11 | **missed** |
| 5. A regression test for each category | | | | reached |

On pairs by a model the second round helped: more changes noticed, and fewer than half as many false reports. On
revisions by people it did not: the distance in VitaminC hardly moved, and slightly more language corrections are
reported. Least noticed are a changed scope and a changed cause (10 of 20 each) and a replaced term (13 of 20). No third
round of fixed rules is planned: more word lists fit the practice pairs, but hardly carry over to texts by people.

The fourth condition was checked on 28 December 2026. All 8 lines in the 4 texts said that a sentence was left out. Read
by hand, these were filler, reworded headings, and advertising that the task wanted removed.

**Decision of the owner, 28 December 2026:** the gate is not passed, and its limits stay as they are. The fixed checks are
accepted as a help beside a model that reviews the meaning. They do not replace that review.

## Gate 5: real work

**To show:** The whole way from an assignment to the finished file works, and what the reports say is true.

**Measured with** nine pieces of work. Recorded are the steps, the time, the model calls, the corrections by hand and
each defect.

**Passed if** all nine end with a file, every statement of the reports holds when it is checked by hand, and every
defect is corrected or recorded in HowlProject. The second pass has to need fewer corrections by hand than the first.

Made-up assignments are named as such. Nothing is handed in, published or sent.

### Papers

Three assignments with a rubric: outline, draft, research, sources and citations, APA 7, and the finished file. The
outline and the claims stay the author's.

### Posts

Three professional posts with technical claims: sources, the author's voice, and a brief for a picture that explains
something. The three have to differ in their idea and in how they are built.

### Documents

Three documents about Howl projects, such as release notes, an engineering decision and a case study, from the public
material of the projects.

## Gate 6: boundaries

**To show:** It is decided and justified which abilities belong to HowlWriter and which to another Howl project.

**Passed if** each ability in question has a decision (`KEEP`, `INTEGRATE`, `EXTRACT`, `DELEGATE`, `DEPRECATE` or
`DEFER`) with evidence, cost and risk, and changes to other projects are recorded as proposals. Nothing that works
is removed without an approved plan.

## Gate 7: plan and report

**Passed if** HowlProject holds every open item once, with acceptance criteria and dependencies, and the final report
names results, negative findings, costs and remaining weaknesses.

---

## Rules for every measurement

- The judge comes from another provider than the writer. If that is not possible, the report says so.
- A run counts even if its result is bad. A run that broke for a technical reason is named, with the reason.
- A gate that was missed can be measured again after a change, only with new material, and the results of every attempt
  stay in this document. (Added on 27 December 2026, after the first measurement of gate 4.)
- What was used for tuning is never used to judge the result.
- Figures are reported with the number of texts behind them. An estimate is called an estimate.
- A result that a model gave is not presented as the opinion of a person.

## What waits

New places to publish to, a dashboard for publishing, sending posts through the LinkedIn interface, editing hosted
by others, further integrations, and features that have nothing to do with writing wait until the gates are passed.
What exists stays and is kept working.

An exception needs a reason in its HowlProject item: the gate, the security need or the author's workflow that it is
necessary for.

If a gate cannot be passed, the report says why, and whether the ability concerned should be continued, simplified,
redesigned or given up.
