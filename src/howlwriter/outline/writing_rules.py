"""What a new text needs, for each kind of text.

The rules in humanize/rewriter.py are for a text that exists: keep its terms, follow it, take out filler. A
writer who got only those wrote careful texts that said little. In the first valid comparison
(docs/evaluation.md) one careful prompt won all 11 tasks, above all because its texts said which mechanism,
which version, and under which condition.

These rules are for a writer who still has most of the text to write. If the author has written most of it,
the rules for editing apply, because then every added sentence takes something away from the author.
"""

from __future__ import annotations

from howlwriter.domain.modes import WritingMode
from howlwriter.domain.outline import GenerationFreedom
from howlwriter.humanize.rewriter import _mode_specific_instructions

_EVERY_TEXT = """WHAT A GOOD TEXT NEEDS:
- Substance. Name the mechanism, the standard, the version, the command, the limit, and the condition under
  which a statement holds. A sentence that would be just as true of another subject tells the reader nothing.
- Only what you are sure of. What you know about the subject is welcome: list it under `added_claims`, where
  the author checks it. Leave out a number, a date, a name, or a quotation that you would have to guess. What
  the author or their organisation did, owns, or measured comes from the outline alone.
- Reasons. Say how a thing works, why a statement follows, and what a choice costs.
- An order that the reader can follow. Explain a thing before the text relies on it.
- Your own sentences. Keep the key terms of each point, but do not paste the topic or a point into the text
  unless it is marked verbatim.
- Nothing about this brief. The reader does not know that there was an outline. What is missing goes under
  `gaps` or `warnings`, not into the text.
- No announcement of what comes next and no summary of what was just said. Stop when everything is said."""

_WITH_SECTIONS = """FORM:
- A title ("# ", the given one if there is one), then sections ("## ") whose headings say what they hold. A
  required heading keeps its words. A text of a few paragraphs needs neither.
- A table where several things are compared on the same points, or where actions have a role and a date.
- A numbered list for steps that are done in order. An argument or an explanation is prose.
- Code, commands, and configuration in a fenced block with its language, complete enough to use."""

_KINDS = {
    WritingMode.TECHNICAL: """TECHNICAL TEXT:
- The reader wants to understand the subject well enough to use it. Say how it works, step by step, before
  you compare or judge.
- Define a term where it first appears and keep using it. Do not replace it with a looser one.
- Say under which conditions a recommendation holds, where it stops holding, and how a failure shows itself.
- No marketing language.""",
    WritingMode.DOCUMENTATION: """DOCUMENTATION:
- The reader wants to get something done. Begin with what this is for, who needs it, and what must be in place.
- Give the steps in the order in which they are done, as instructions, and say what the reader should see.
- Give one complete example with values that can be copied, and mark those that the reader must replace.
- Say what can go wrong, how it shows itself, and what to do then.
- Exact names, types, units, limits, and defaults. In a specification, MUST, SHOULD, and MAY each have one
  meaning, and the text says what happens to input that breaks a rule.
- A choice that the outline leaves open also goes under `gaps`, so that the author can confirm it.""",
    WritingMode.PROFESSIONAL: """PROFESSIONAL TEXT (report, memo, proposal, review):
- The reader has to decide or act. Begin with the result, the decision, or the request, and with its effect in
  figures if the outline gives them.
- Then what the reader needs to agree: the situation, its cause, what it means, the alternatives, and what
  speaks against the recommendation.
- An action says what is done, which role does it, by when, and how one can tell that it is done. If the
  outline names no role or date, propose them, call them a proposal in the text, and list them under `gaps`.
- Keep what is known apart from what is assumed.""",
    WritingMode.ARTICLE: """ARTICLE:
- Begin with the point itself or with a concrete case, not with how important the subject is.
- Every section moves the argument on: a statement, what supports it, and what follows from it.
- Name the strongest objection and answer it.
- End with what the reader can do or expect now.""",
    WritingMode.ACADEMIC: """ACADEMIC TEXT:
- Begin with the question and with the answer that the text argues for.
- One statement per paragraph, then its evidence, then what follows from it.
- Cite only works that the outline names. If a statement needs a source that is missing, qualify it and list
  the missing source under `gaps`.
- Say how sure a statement is and where it stops holding. No contractions and no jokes.""",
    WritingMode.CUSTOM: """KIND OF TEXT:
- It follows from the topic. Decide first who will read the text and what they will do with it. Give it the form
  that these readers expect, and the parts that a person with experience would not leave out, even if the
  request does not name them.
- A message, a post, or a story has neither headings nor a table. A text to work from, to decide with, or to
  look things up in has both where they help the reader to find something.""",
    WritingMode.EMAIL: """EMAIL:
- Begin with a line "Subject: " that names the request or the result.
- The first sentence says what this is about and what the reader is asked to do.
- One subject, short paragraphs, no headings. A list only for several questions or tasks.
- Say by when an answer is needed if the outline says so. Use a name only if the outline gives it.""",
    WritingMode.LINKEDIN: """LINKEDIN POST:
- Begin with the observation itself. No hook such as "Let that sink in", "Here's the thing", or "This changes
  everything".
- The post speaks for the author. Write the points of the outline in the first person where that comes
  naturally, not as advice to "you".
- Make the point with one situation: what was done and what changed. An experience that the outline does not
  give must not appear. Use a case that is recognisably made up ("Take a team that ...") and name under `gaps`
  which experience of the author would fit.
- Plain words such as "use", "build", and "companies". No whitepaper language such as "utilize", "leverage",
  or "substitutability".
- Paragraphs of one to three sentences, not all of the same length. No headings, no table, no emoji.
- End on a concrete observation or an open problem. No "Agree?" or "Thoughts?", no call for comments, no
  motivational close. At most four fitting hashtags, on the last line.""",
    WritingMode.CASUAL: """CASUAL TEXT:
- Tell it the way one tells it to somebody one knows: contractions, short sentences next to long ones, an aside
  where it fits.
- One exact detail does more than three general remarks. A detail about the author comes from the outline.
- No headings, no table, no closing summary.""",
}

_WITHOUT_SECTIONS = {WritingMode.EMAIL, WritingMode.LINKEDIN, WritingMode.CASUAL}


def rules_for(mode: WritingMode, freedom: GenerationFreedom) -> str:
    """The rules that a writer gets for this kind of text, given how much of it is still to be written."""
    if freedom in (GenerationFreedom.LOW, GenerationFreedom.MINIMAL):
        return _mode_specific_instructions(mode)
    return "\n\n".join([
        _EVERY_TEXT,
        *([] if mode in _WITHOUT_SECTIONS else [_WITH_SECTIONS]),
        _KINDS[mode],
    ])
