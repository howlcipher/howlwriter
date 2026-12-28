"""Rules of an assignment that can be read without understanding its topic: length, sources, citing, looks.

"The paper must be 3 to 5 pages" and "Cite at least five sources" passed for every paper that met
`target_words`, because nothing read the number. "Include an APA 7 reference page" and "Avoid jargon" held
papers back, because their text does not use these words.

Three questions are answered here:

- Which limits does a sentence set (`stated_limits`)? It is read only if each of its words belongs to such a
  rule, or if it begins like "Write a 5-page paper on ...". "Compare at least two hash functions" is about
  the topic. A number counts only if its clause is about the paper as a whole, which "Include a one-page
  bibliography", "Each section needs two sources" and "Do not use more than 40 words from a source" are not.
- Is a sentence about the writing (`says_how_to_write`, `forbids`), or does it say what the paper has to
  tell (`content_of`)? Only the second is looked for in the text.
- Whose length is it? After "Write an abstract." the sentence "At most 250 words." means the abstract
  (`_kinds_in`). `rules_of` finds the rules in a topic that is a whole assignment.

A rule that is not read is named in the report. One that is read wrongly would change the paper.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, replace
from datetime import date
from functools import lru_cache
from typing import TYPE_CHECKING

from howlwriter.academic.assignment_words import (
    CITING_WORDS,
    FORM_WORDS,
    LIMIT_WORDS,
    PAPER_WORDS,
    VERBS,
    words_of,
)
from howlwriter.academic.outline_bridge import author_content
from howlwriter.domain.sentences import split_sentences
from howlwriter.research.authority import KINDS

if TYPE_CHECKING:
    from howlwriter.academic.spec import AssignmentSpec

_NUMBERS = {word: str(number) for number, word in enumerate(
    "one two three four five six seven eight nine ten eleven twelve".split(), 1)}
_NUMBERS |= {"fifteen": "15", "twenty": "20"}

_ABOUT_CITING = re.compile(r"\b(?:cit(?:e|ed|es|ing|ations?)|references?|sources?|bibliography|apa|back)\b")
_SOURCE = re.compile(
    r"\b(?:sources?|references?|citations?|articles?|journals?|studies|publications?|works)\b")
_SOURCES = re.compile(r"\b(?:articles|citations|journals|publications|references|sources|studies|works)\b")
_ONE_SOURCE = re.compile(r"\b(?:article|journal|publication|reference|source|study)\b")
#: These are about every source, unlike "at least 5 articles in scholarly journals".
_FOR_ALL = re.compile(
    r"\b(?:all|any|no|none|only)\b|"
    r"\b(?:articles?|publications?|references?|sources?|studies|works)\b.*"
    r"\b(?:are|can|have|is|may|must|needs?|shall|should)\b")
_NEGATED = re.compile(r"\b(?:no|not|never|cannot|without)\b")

_QUANTITY = re.compile(
    r"(?P<low>\d+(?:\.\d+)?)(?:-(?P<high>\d+(?:\.\d+)?))?[ -]*"
    r"(?:(?!of (?:which|them)\b)(?:[a-z]+[ ,-]+){0,6}?)"
    r"(?P<unit>words?|pages?|citations?(?! (?:style|format))|sources?|references?|articles?|studies|"
    r"publications?|works|journals?|"
    r"(?<=academic )papers|(?<=scholarly )papers|(?<=reviewed )papers)\b")
_LEAST = re.compile(r"\b(?:at least|min(?:imum)?|or more)\b")
_MOST = re.compile(r"\b(?:at most|max(?:imum)?|up to|limit(?:ed)?|within|or (?:less|fewer))\b")
_MORE_THAN = re.compile(r"\b(?:(?:more|longer) than|over|above|exceed)\b")
_LESS_THAN = re.compile(r"\b(?:(?:less|fewer|shorter) than|under|below)\b")

#: Where one rule of a sentence ends and the next begins.
_BREAK = re.compile(
    r"[,;()!?]|\.(?!\d)|\b(?:and|but|citing|in|using|with)\b|"
    r"(?=\b(?:ideally|preferably)\b(?!.*\b(?:pages?|words?)\b))")
#: A number of words or pages in a clause with these is about a part of the paper or about another text.
_PART = re.compile(
    r"\b(?:articles|back|bibliography|cit(?:e|ed|es|ing|ations?)|front|journals?|publications?|references?|"
    r"sources?|studies|works)\b|\b(?:about|from|on) (?:an?|any|that|the|this|your) (?:[a-z]+ )?"
    r"(?:article|document|essay|paper|report|text)\b")
#: "Include one page" and "Use 200 words" are about a part, too, unless they name the paper first.
_ADDS = re.compile(r"\b(?:includ(?:e|es|ing)|provide|us(?:e|ed|ing))\b")
_PAPER = re.compile(
    r"\b(?:assignment|body|document|essay|memo|papers?|proposal|reflection|report|response|submission|text|"
    r"work)\b")

#: What does not count for the length, or is counted with the rest: "5 pages, not including the title page".
_EXTENT = re.compile(
    r"\b(?:excluding|plus|without)(?:[ ,]+(?:abstract|all|an?|and|any|appendi(?:x|ces)|back|bibliography|"
    r"charts?|citations?|figures?|footnotes?|front|graphics?|graphs?|images?|or|references?|tables?|the|your|"
    r"\d+ pages? of)\b)+|"
    r"\bincluding(?:[ ,]+(?:an?|and|any|back|bibliography|citations|front|or|references|the|your|"
    r"\d+ pages? of)\b)+")
#: Numbers of something else that stand in the same sentence: the type and the margins.
_ASIDE = re.compile(r"\b(?:font )?size \d+\b|\b\d+(?:\.\d+)?[ -]*(?:points?|pt|inch(?:es)?)\b")
_YEAR = r"(?:19|20)\d\d"
#: From which years the sources may be: "within the last 5 years", "not older than 2015", "2010-2020".
_YEARS = re.compile(
    r"\b(?:(?P<no>no|none|not) )?(?:(?:are|be|been|were|dated|published|released|written) )*(?:"
    r"(?:(?:during|from|in|over|within) )?(?:the )?(?:last|past|previous) (?:\d+-)?(?P<last>\d+) y(?:ea)?rs?|"
    r"within (?:\d+-)?(?P<within>\d+) y(?:ea)?rs?(?: old)?|"
    r"(?:fewer|less|newer|younger) than (?P<younger>\d+) y(?:ea)?rs?(?: ago| old)?|"
    r"(?P<or_less>\d+) y(?:ea)?rs?(?: old)?,? or (?:less|newer|younger)(?: old)?|"
    r"(?:more|older) than (?P<older>\d+) y(?:ea)?rs?(?: ago| old)?|"
    rf"(?:(?:between|from|in) )?(?P<first>{_YEAR})-(?P<final>{_YEAR})|"
    rf"(?:from )?(?:earlier than|before|older than|prior to) (?P<before>{_YEAR})|"
    rf"(?:after|(?:later|more recent|newer) than) (?P<after>{_YEAR})|"
    rf"(?:(?:from|in|since) )?(?P<or_later>{_YEAR})(?: (?:forward|on|onwards?)|"
    r",? (?:and|or) (?:after|beyond|later|more recent|newer)|"
    r" ?(?:-|and|through|to|until) ?(?:the )?(?:date|now|present|today))|"
    rf"(?:from|since|(?:in|on) or after) (?P<since>{_YEAR})|in (?P<only>{_YEAR}))\b(?![-/]| words)")
#: "Preferably from the last 5 years" is a wish. The search follows it, and a paper need not.
_WISH = re.compile(r"\b(?:ideally|preferably)\b")

_AMOUNT = (
    r"(?:(?:about|approximately|around|at (?:least|most)|between|exactly|over|roughly|under|up to|"
    r"(?:an? )?(?:min(?:imum)?|max(?:imum)?)(?: of)?|"
    r"(?:(?:no|not) )?(?:fewer|less|longer|more|shorter) than) )?"
    r"\d+(?:-\d+)?[ -]*(?:words?|pages?)\b(?: (?:or (?:fewer|less|more)|min(?:imum)?|max(?:imum)?)\b)?"
    r"(?! of (?!content|text\b))")
_TEXT = (
    r"(?:article|case study|essay|letter|literature review|memo|newsletter|paper|post|proposal|reflection|"
    r"report|response|speech|story)\b")
#: What can follow it. "A 1-page paper outline" is another text.
_FOLLOWS = (
    r"(?=\W*$| ?[,;:.()]| (?:about|and|as|based|because|by|due|entitled|for|from|how|in|of|on|that|titled|to|"
    r"using|where|which|why|with|[a-z]+ing)\b)")
_ADJECTIVES = (
    r"(?:(?!(?:about|an?|as|at|by|each|every|for|from|in|max|maximum|min|minimum|of|on|per|the|to|with)\b)"
    r"[a-z]+(?:-[a-z]+)*,? ){0,3}")
_LEAD = (
    r"^(?:(?:also|are|asked|assignment|can|class|could|course|expected|final|finally|first|for|have|help|i|"
    r"in|is|me|module|must|need|next|now|please|project|required|requires|shall|should|students|task|the|"
    r"then|this|to|unit|us|want|we|week|will|you|your)[ ,:]+)*")
_WRITE = r"(?:write|submit|prepare|produce|compose|draft|create|develop|complete)"
_DO = (
    r"(?:(?:please|you (?:are to|must|need to|should|will)) )?"
    r"(?:address|analy[sz]e|answer|apply|argue|assess|compare|consider|contrast|cover|critique|define|"
    r"demonstrate|describe|discuss|evaluate|examine|explain|explore|give|highlight|identify|illustrate|"
    r"interpret|introduce|investigate|justify|list|name|outline|present|propose|reflect|relate|research|"
    r"respond|review|show|state|summari[sz]e|tell|trace|write)\b")
_A = rf"(?:an?|the|your) {_ADJECTIVES}"
#: With one of these the topic follows, and the length is that of the paper all the same: "Write a 5-7 page
#: paper on tides", "Write a paper of at least 5 pages on tides", "In a 3-page essay, discuss tides". But
#: "In a 40-page report, the agency warns of tides" is about another text.
_OPENINGS = tuple(map(re.compile, (
    rf"{_LEAD}{_WRITE} {_A}(?P<limit>{_AMOUNT})[ ,-]+{_ADJECTIVES}{_TEXT}{_FOLLOWS}",
    rf"{_LEAD}{_WRITE} {_A}{_TEXT}[ ,(]+(?:(?:of|(?:that|which) (?:has|is)|with) )?(?P<limit>{_AMOUNT})",
    rf"{_LEAD}in {_A}(?P<limit>{_AMOUNT})[ ,-]+{_ADJECTIVES}{_TEXT}(?=(?:[^,.;]*,)? {_DO})")))
#: These say it only in the topic. In a list, "In 100 words, describe your job" is one question of several.
_TOPIC_OPENINGS = tuple(map(re.compile, (
    rf"{_LEAD}(?:{_WRITE} (?P<limit>{_AMOUNT})|in (?P<within>{_AMOUNT}),? {_DO})",
    rf"{_LEAD}{_DO}.*\bin (?P<limit>{_AMOUNT})\W*$")))
_INSTRUCTS = re.compile(rf"{_LEAD}(?:{_DO}|{_WRITE}\b)")
_ABOUT_IT = r"(?:(?:essay|paper|report)[ ,:]+(?:(?:has|is|must|needs|shall|should|to|will) )+)?"
_ASKS = re.compile(rf"{_LEAD}{_ABOUT_IT}{_DO}")
#: The words of a request. "Include a section on phishing" and "A summary of the attack" ask for the attack.
_PART_ABOUT = (
    r"(?:[\w-]+,?\s+){0,4}?(?:analysis|chapter|comparison|description|discussion|evaluation|explanation|"
    r"overview|paragraph|part|section|summary)\s+(?:about|for|of|on)\b")
_REQUEST = re.compile(
    rf"{_LEAD}{_ABOUT_IT}(?:(?:{_DO}|(?:add|contain|have|include|incorporate|mention|need|provide)\b)"
    rf"(?:\s+{_PART_ABOUT})?|"
    rf"(?:an?|one|the)\s+{_PART_ABOUT})", re.IGNORECASE)
#: "in your own words", "with at least two examples": how the paper has to do it.
_MANNER = re.compile(
    r"[\s,]+(?:by|citing|in|using|with|without)\b(?!-)(?=.*\b(?:"
    r"citations?|citing|colloquialisms|contractions|depth|details?|evidence|examples?|figures?|format|"
    r"jargon|language|manner|pages?|paragraphs?|person|quot(?:es?|ations?|ing)|references?|sentences?|slang|"
    r"sources?|style|tables?|tense|terms|tone|voice|way|words?)\b)", re.IGNORECASE)
#: It stands at the end and is no longer than this.
_LONGEST_MANNER = 300
#: What says something about the sources can stand in front, too: "Using at least five sources, explain ...".
_FIRST = re.compile(rf"((?:citing|using|with)\b[^,]*),\s*(?={_LEAD[1:]}{_DO})", re.IGNORECASE)
_BRACKET = re.compile(r"\s*\(([^()]*)\)\W*$")
#: "Write a research paper about the tides" is about the tides.
_PAPER_ABOUT = re.compile(
    rf"^(?:(?:an?|the|your) )?{_ADJECTIVES}(?:case study|essay|literature review|paper|project|proposal)\s+"
    r"(?:about|on|regarding|that|which)\b\s*", re.IGNORECASE)
#: Parts that a paper names if it has them. "Include an abstract" is checked, "Strong introduction" is not.
_PARTS = (
    r"(?:abstract|appendi(?:x|ces)|background|conclusions?|discussion|figures?|introduction|limitations|"
    r"methods?|results|tables?)")
_HAS_PART = re.compile(
    rf"{_LEAD}{_ABOUT_IT}(?:add|contain|have|include|need|provide|write)s?\b(?=.*\b{_PARTS}\b)"
    rf"(?:[ ,]+(?:{_PARTS}|an?|and|body|both|brief|clear|final|headings?|one|or|paragraphs?|sections?|"
    r"separate|short|the|with|your)\b)+\W*$")
#: With these a word is no sign of the paper: "the claim that ...", "sources of error", "Section 230".
_NOT_THE_PAPER = re.compile(
    r"\b(?:(?:argument|assumption|claim|finding|idea)s? that|sources? of|access points?|in[- ]person|"
    r"e-?readers?|(?:article|section|title) \d+)\b")
#: "Answer all parts of the prompt": the assignment itself.
_THE_QUESTION = re.compile(
    r"\b(?:all|each|every|the|this) (?:[a-z]+ )?(?:prompt|question)s?\b(?! (?:injections?|of)\b)")
#: "Be specific" and "Write for a general audience" are about the paper without a word for it.
_WRITES = re.compile(rf"{_LEAD}(?:be|write)\b(?! (?:about|down|how|on|what|why)\b)")
#: A paper has these, and the world has them, too: "Describe the requirements", "Project goals".
_ALSO_THINGS = frozenset("""
    document documents figure figures finding findings image images limit limits points project projects
    report reports requirement requirements research response responses sequence sequences source sources
    structure support work
""".split())
#: "Explain why active voice is easier to read" is a topic, and "Use active voice" is a rule.
_ALSO_TOPICS = _ALSO_THINGS - {"figure", "figures", "finding", "findings", "source", "sources"} | {
    *"grammar jargon language person plagiarism punctuation slang spelling style text tone usage".split(),
    *"vocabulary voice writing".split()}
#: "The introduction must name the exploit": what it must name is content.
_MUST_TELL = re.compile(
    rf"\b(?:must|(?:has|have|needs?) to|shall|should) (?:be about\b|quote\b|{_DO})|\b(?:is|are) about\b")
#: This asks for a view on the sentence before it: "Students should not use phones in class. Discuss."
_WHAT_DO_YOU_THINK = re.compile(
    r"[.!?:;\"\u201d]\s*(?:argue|assess|comment|discuss|do you agree|evaluate|explain|justify)"
    r"(?:\W+(?:against|agree|and|answer|claim|critically|disagree|explain|for|give|it|justify|not|on|opinion|"
    r"or|position|reasons?|statement|the|this|to what extent|view|whether|why|with|you|your))*\W*$",
    re.IGNORECASE)

#: Whose "must not" is a rule for the author. In "a stage may not use a tool before ..." it is a subject's.
_AUTHOR = (
    r"(?:you|we|students?|authors?|writers?|it|(?:(?:the|your|this|each|every|all) )?(?:final )?"
    r"(?:abstract|assignment|body|citations?|conclusion|document|draft|essay|headings?|introduction|memo|"
    r"papers?|paragraphs?|post|proposal|quot(?:es?|ations?)|reflection|report|response|sections?|sentences?|"
    r"sources?|submission|text|title|work|writing))")
_FORBIDS = re.compile("|".join((
    # "Do not ...", "Style: avoid ...", "Try not to ...", "No contractions"
    r"(?:^|[,;:(.]\s*|\b(?:also|and|but|careful|note|please|sure|try|you)\s+)"
    r"(?:(?:do not|never)(?! (?:fail|hesitate)\b)|not to|avoid|refrain from)\b",
    r"^no (?!(?:fewer|later|less|longer|more|one)\b)(?:(?!(?:are|can|could|did|do|does|had|has|have|is|may|"
    r"might|must|should|was|were|will|would)\b)\S+ ?){1,8}$",
    # "You may not ...", "The paper must never ..."
    rf"\b{_AUTHOR} (?:can|could|do|does|may|must|shall|should|will) (?:not|never)\b",
    r"\b(?:students?|you) are not (?:allowed|permitted|to)\b|\bunder no circumstances\b",
    # "Contractions are not allowed", "Wikipedia may not be used", "Slang should be avoided"
    r"\bnot (?:an? )?(?:be )?(?:accept(?:able|ed)|allowed|cited|counted|credible|graded|included|permitted|"
    rf"quoted|reliable|tolerated|used)\b(?!.*: {_DO})",
    rf"\b(?:banned|be avoided|discouraged|forbidden|prohibited|unacceptable)\b(?!.*: {_DO})",
    r"\bplagiari[sz]\w* (?:can|is|may|must|results?|will)\b")))
#: Where a sentence that asks for content turns to what is forbidden.
_TURN = re.compile(
    r"(?:\s*;\s*(?:(?:and|also|but|please)\s+)*|,?\s+but\s+(?:please\s+)?)"
    r"(?=(?:avoid|do(?: not|n['\u2019]?t)|never|refrain from)\b)|"
    r"(?:,\s+(?:and\s+)?|(?P<and>\s+and\s+))(?:please\s+)?(?=do(?: not|n['\u2019]?t)\b)", re.IGNORECASE)
_INSTEAD = re.compile(r"\binstead\b(?! of\b)", re.IGNORECASE)
#: A sentence with one of these, or with a verb in front, tells the author something. A heading does not.
_TELLS = re.compile(r"\b(?:avoid|due|have to|must|needs? to|never|no|not|please|required|shall|should)\b")
_IN_FRONT = re.compile(r"(?:(?:for|if|in|on|when)\b[^,]*, )?([a-z]*)")
#: So many sentences of a topic about form are named one by one. A pasted syllabus can have a hundred.
_NAMED_ONE_BY_ONE = 5
#: How many words a part of a paper has at most. After "Write an abstract." the sentence "At most 250 words."
#: means the abstract, and "At least 1500 words." cannot.
_LONGEST_PART = tuple((words, re.compile(rf"\b(?:{names})\b")) for words, names in (
    (40, r"bullets?|captions?|headings?|sentences?|subheadings?|subtitles?|titles?"),
    (300, r"annotations?|endnotes?|entr(?:y|ies)|examples?|footnotes?|paragraphs?|quot(?:e|ation)s?|slides?"),
    (500, r"abstracts?"),
    (1000, r"appendi(?:x|ces)|chapters?|conclusions?|drafts?|introductions?|outlines?|posts|repl(?:y|ies)|"
           r"responses|(?:sub)?sections?|(?:each|every) (?:[a-z-]+ )?(?:answer|part|question|task)|"
           r"(?:add|contain|have|include|need|provide)s? (?:an?|one|the) (?:[a-z-]+,? ){0,3}(?:analysis|"
           r"comparison|definition|description|discussion|explanation|list|overview|summary|synopsis|"
           r"table)")))
_WORDS_PER_PAGE = 275
#: With one of these a limit can be that of another thing.
_MEANS_ANOTHER = re.compile(
    r"\b(?:it|its|that|these|this)\b(?! (?:assignment|document|essay|paper|report|submission)\b)")
_MEANS_THE_PAPER = re.compile(r"\b(?:assignment|document|essay|paper|report|submission|total)\b")
_SUBORDINATE = re.compile(r"\b(?:because|how|if|that|what|when|where|whether|which|who|why)\b", re.IGNORECASE)
_LENGTH = re.compile(r"\d[ -]*(?:words?|pages?)\b")
_FOR_EACH = re.compile(r"\b(?:another|each|every|per)\b")

_KINDS = tuple(zip(KINDS, map(re.compile, (
    r"\b(?:peer[ -]?reviewed|refereed|journals?)\b",
    # An academic paper is what the author writes, and academic papers are what the author reads.
    r"\b(?:scholarly|academic)\b"
    r"(?! (?:assignment|essay|format|paper|report|style|submission|text|work)\b)",
    r"\b(?:authoritative|credible|reputable|reliable|high[ -]quality)\b"))))


@dataclass(frozen=True)
class StatedLimit:
    """How much of `unit` the paper may have. Without a number, all its sources have to be of the kind."""

    text: str
    unit: str  # "words", "pages", "sources" or "citations"
    low: float | None = None
    high: float | None = None
    #: "about 1500 words" and "preferably peer-reviewed" are aims, "at most 1500 words" is a limit.
    is_aim: bool = False
    kind: str | None = None
    #: The years from which the sources may be, both included.
    since: int | None = None
    until: int | None = None


#: Different ways to say the same, applied in this order.
_SAME = tuple((re.compile(pattern), same) for pattern, same in (
    (r"(?<=\d),(?=\d{3}\b)", ""),
    (r"(?:>=|\u2265) ?", "at least "), (r"(?:<=|\u2264) ?", "at most "), (r"> ?(?=\d)", "more than "),
    (r"< ?(?=\d)", "fewer than "), (r"~ ?(?=\d)|\bapprox\b\.?", "about "), (r"\b(min|max)\.", r"\1"),
    (r"(?<=\d) ?pp\b\.?", " pages"),
    (r"\b(do|does|did|must|should|could|would|has|have|had|is|are|was|were)n['\u2019]?t\b", r"\1 not"),
    (r"\bcan['\u2019]t\b|\bcannot\b", "can not"), (r"\bwon['\u2019]t\b", "will not"),
    (r"\b(?:do not forget|make sure|remember|be sure) to\b", ""),
    (r"\bword[- ]process(?:ing|or|ed)\b", "word"), (r"\bwriting cent(?:er|re)\b", "tutor"),
    (r"\b(?:title|cover) (?:page )?and (?:the )?references? pages?\b", "front and back"),
    (r"\bapa[ -]?7(?:th)?\b(?: ed(?:ition\b|\.))?|\b(?:7th|seventh) ed(?:ition\b|\.)", "apa"),
    (r"\b(?:references?|works cited) (?:page|list|section)\b", "back"),
    (r"\b(?:title|cover) page\b", "front"),
    (r"\b(?:first|second|third)[ -]person\b", "person"),
    (r"\b(count|length|limit|pages?|words?) (?:do(?:es)?|must|should) not (?:include|count)\b",
     r"\1 excluding"),
    (r"\b(?:not (?:including|counting)|exclusive of|in addition to)\b", "excluding"),
    (r"\(?(?:\+/-|\u00b1|plus or minus) ?10 ?(?:%|percent)\)?", ""),
    (rf"\b(?:{'|'.join(_NUMBERS)})\b", lambda word: _NUMBERS[word[0]]),
    (r"\b(\d+)[ -]hundred\b", r"\g<1>00"), (r"\b(\d+)[ -]thousand\b", r"\g<1>000"),
    (r"\b(last|past|previous) decade\b", r"\1 10 years"),
    (r"^(?:each|every)(?: single)?(?= (?:[a-z-]+ ){0,2}(?:article|publication|reference|source|study) (?:can|has|"
     r"have|is|may|must|needs?|shall|should|will)\b)(?!.*\b(?:pages?|words?)\b)", "any"),
    # "Recent sources (2018+)" are no 2018 sources, and "2000+" words are no year.
    (rf"^((?=.*\b(?:articles?|references?|sources?)\b)(?!.*\b(?:length|pages?|words?)\b).*?\b{_YEAR})\+",
     r"\1 or later"),
    (r"\b(\d+) \(\1\)", r"\1"),
    # The limit stands with its number: "1500 words (minimum)", "at a minimum, the paper must be 5 pages"
    (r"^(at (?:an? )?(?:max(?:imum)?|min(?:imum)?)),", r"\1"),
    (r"[,(] *(or (?:fewer|less|more)|(?:at )?(?:least|max(?:imum)?|min(?:imum)?|most))\b\)?"
     r"(?! (?:of )?\d)(?:, (?=\d))?", r" \1 "),
    # A range: "at least 3 but no more than 5 pages", "5- to 7-page", "1000 words to 1200 words"
    (r"\b(?:at least|minimum of|not? (?:be )?(?:fewer|less|shorter) than) (\d+)"
     r"(?: (?:word|page|source)s?)?,? (?:and|but|n?or) "
     r"(?:at most|maximum of|(?:not? )?(?:longer|more) than) (?=\d)", r"\1-"),
    (r"(\d+)(?: (word|page|source)s?)?\s*(?:- ?to[ -]|-|to|and|or)\s*(?=\d+[ -]*(?(2)\2))", r"\1-"),
    (r"(\d+)\+", r"at least \1"),
    # A label: "Word limit: 1500", "Minimum number of sources: 5"
    (r"^(.*?)\b(word|page|source|reference)s?(?: (?:count|number))?"
     r"((?: limit| max(?:imum)?| min(?:imum)?)?)\s*(?:[:=]| is| of)\s*"
     r"((?:at least |at most |more than |fewer than |up to |minimum |maximum )?)(\d+(?:-\d+)?)\W*$",
     r"\1\3 \4\5 \2s"),
))
#: "At least 5 sources, 3 of which must be peer-reviewed": the 3 are sources, too.
_OF_THESE = re.compile(
    rf"\b(?!{_YEAR}\b)(\d+)(?: of (?:which|them|these|those))?"
    r"(?= (?:(?:must|should|need to|have to) be|are|being|dated|from|published|within)\b)")


#: What a list has in front of a sentence: "2) ", "- ", "Part 1: ".
_MARK = re.compile(
    r"\s*(?:(?:\(?(?:\d{1,2}|[a-z]|[ivx]{1,4})[.):]|\d{1,2}(?:\.\d{1,2})+(?=\s+(?-i:[A-Z]))|\[[ x]?\]|"
    r"[-*#\u2013\u2014\u2022\u25aa\u25cf]+\d*|"
    r"(?:part|q|question|requirement|section|step|task)\s?\d*\s?[-.:)\u2013])\s+)+", re.IGNORECASE)
#: What a sentence is worth: "(10 points)".
_WORTH = re.compile(
    r"\s*[(\[]\d+(?:\.\d+)?\s*(?:%|(?:marks?|percent|points?|pts?)\b)[^)\]]*[)\]]", re.IGNORECASE)


def _bare(text: str) -> str:
    """The sentence without its number in a list and without what it is worth."""
    text = _WORTH.sub("", " ".join(text.split()))
    return text[mark.end():] if (mark := _MARK.match(text)) else text


@lru_cache(maxsize=2048)
def _plain(text: str) -> str:
    """The sentence in small letters, with digits for numbers and "3-5" for a range."""
    text = re.sub(r"[*_`]+(?=\S)|(?<=\S)[*_`]+", "", _bare(text)).lower()
    text = " ".join(text.replace("\u2013", "-").replace("\u2014", " - ").split())
    for pattern, same in _SAME:
        text = " ".join(pattern.sub(same, text).split())
    text = _OF_THESE.sub(
        lambda part: f", {part[1]} sources" if _SOURCE.search(text[:part.start()]) else part[0], text)
    return " ".join(text.split())


def _kind(clause: str) -> str | None:
    """The kind of source that the words ask for: of two the stricter one, and with "or" the other."""
    found = [kind for kind, words in _KINDS if words.search(clause)]
    return found[-1 if re.search(r"\bor\b(?! (?:more|less|fewer))", clause) else 0] if found else None


def _consists_of(plain: str, words: frozenset[str]) -> bool:
    return words_of(plain) <= words


def _clauses(plain: str) -> list[str]:
    """The rules in the sentence. "At least 3 scholarly and peer-reviewed sources" is one."""
    whole = _YEARS.sub(lambda years: "_" * len(years[0]), plain)  # No rule ends within "in the last 5 years".
    numbers = [match.span() for match in _QUANTITY.finditer(whole)]
    breaks = [cut.span() for cut in _BREAK.finditer(whole)
              if not any(start < cut.start() < end for start, end in numbers)]
    starts, ends = [0, *(end for _, end in breaks)], [*(start for start, _ in breaks), len(plain)]
    return [plain[start:end].strip() for start, end in zip(starts, ends)]


def _opening(plain: str, openings: tuple[re.Pattern[str], ...]) -> re.Match[str] | None:
    """How the sentence begins, if that names the length of one text."""
    if _FOR_EACH.search(plain) or len(_LENGTH.findall(plain)) != 1:
        return None
    return next(filter(None, (pattern.search(plain) for pattern in openings)), None)


def _read(text: str) -> tuple[list[str], str, str]:
    """The rules that can be about the whole paper, all that the sentence says about form, and the rest."""
    plain = _EXTENT.sub(", ", _ASIDE.sub("", _plain(text)))
    bare = _YEARS.sub("", plain)
    about_all = _SOURCES.search(bare) and not re.search(r"\d", bare)  # "Support claims with scholarly sources"
    if _consists_of(bare, CITING_WORDS if about_all else LIMIT_WORDS):
        return _clauses(plain), plain, ""
    opening = _opening(plain, _OPENINGS)
    if not opening:
        return [], "", plain
    rest = plain[opening.end():]
    # "... with at least 4 sources" at the end
    end = next((cut.start() for cut in re.finditer(r"\b(?:and|cit(?:e|es|ing)|us(?:e|es|ing)|with)\b", rest)
                if _consists_of(_YEARS.sub("", rest[cut.start():]), LIMIT_WORDS)), len(rest))
    return [opening["limit"], *_clauses(rest[end:])], opening[0] + rest[end:], rest[:end]


def _years(clause: str, negated: bool) -> dict[str, int]:
    """The `since` and `until` that a clause states. Nothing if it has no years, or those of two rules."""
    found = [*_YEARS.finditer(clause)]
    if len(found) != 1:
        return {}
    said = {name: number for name, number in found[0].groupdict().items() if number}
    negated = bool(said.pop("no", None)) or negated
    (name, year), *more = [(name, int(number)) for name, number in said.items()]
    if name in ("last", "or_less", "older", "within", "younger"):
        year = date.today().year - year
    if name in ("before", "older"):  # "Do not use sources from before 2010" allows those from 2010.
        return {"since": year} if negated else {"until": year - 1}
    if negated:
        return {}
    if name in ("first", "only"):
        return {"since": year, "until": more[0][1] if more else year}
    return {"since": year + (name == "after")}


def stated_limits(text: str) -> list[StatedLimit]:
    """What the sentence says about the length of the whole paper and about its sources."""
    found: list[StatedLimit] = []
    about_sources = False
    for said in _read(text)[0]:
        clause = _YEARS.sub("", said)
        about_sources = about_sources or bool(_SOURCE.search(clause))
        quantity, kind, wish = _QUANTITY.search(clause), _kind(clause), _WISH.search(clause)
        negated = bool(_NEGATED.search(clause))
        years = _years(said, negated and not quantity)
        if len(re.findall(r"\d+(?:\.\d+)?(?:-\d+(?:\.\d+)?)?", clause)) != (1 if quantity else 0):
            return []  # It has a number of something else, or numbers that belong together.
        if not quantity:
            if not kind and not years:
                continue
            if kind and negated or re.search(r"\bincluding\b", clause):
                return []  # Some of them have to be of the kind, and the sentence does not say how many.
            for_all = _FOR_ALL.search(said) or _NEGATED.search(said)
            is_one = not for_all and _ONE_SOURCE.search(clause) and not _SOURCES.search(clause)
            if is_one and re.search(r"\b(?:that|the|this)\b", clause):
                return []  # "Cite the article from 2019" says nothing about other sources.
            last = found[-1] if found and found[-1].unit == "sources" else None
            if (last and not (for_all or is_one or wish)
                    and not (kind and last.kind or years and (last.since or last.until))):
                found[-1] = replace(last, kind=kind or last.kind, **years)  # "five sources, scholarly and new"
            elif about_sources:
                found.append(StatedLimit(
                    text, "sources", 1.0 if is_one else None, is_aim=bool(wish), kind=kind, **years))
            continue
        unit = re.sub(r"s$", "", quantity["unit"]) + "s"
        is_length = unit in ("words", "pages")
        unit = unit if is_length or unit == "citations" else "sources"
        if is_length and (_PART.search(clause) or unit == "words" and "page" in clause
                          or _ADDS.search(clause) and not _PAPER.search(clause[:quantity.start()])):
            return []
        if not is_length and (re.search(r"\b(?:front|pages?|words?)\b", clause)
                              or kind and re.search(r"\bincluding\b", clause[quantity.end():])):
            return []
        low, high = float(quantity["low"]), float(quantity["high"]) if quantity["high"] else None
        is_aim, step = False, 0 if is_length else 1
        if high is not None:
            pass
        elif _MORE_THAN.search(clause):
            low, high = (None, low) if negated else (low + step, None)
        elif _LESS_THAN.search(clause):
            low, high = (low, None) if negated else (None, low - step)
        elif negated:
            return []
        elif _MOST.search(clause):
            low, high = None, low
        elif is_length and not _LEAST.search(clause):
            if unit == "words" and low % 5 and clause == quantity[0]:
                return []  # "Word count: 683" stands on a sample page. Nobody asks for it.
            is_aim = True
        elif re.search(r"\bexactly\b", clause):
            high = low
        if is_length:
            years = {}
        elif wish and quantity.start() < wish.start():  # "Use 5 preferably scholarly sources"
            found += [StatedLimit(text, unit, low, high), StatedLimit(text, unit, None, None, True, kind, **years)]
            continue
        found.append(StatedLimit(text, unit, low, high, is_aim or bool(wish) and not is_length, kind, **years))
    aims = [limit.unit for limit in found if limit.is_aim and limit.unit in ("words", "pages")]
    return found if len(aims) == len(set(aims)) else []


def says_how_to_cite(text: str) -> bool:
    """Whether the sentence only asks for citations, for APA style or for a reference page."""
    plain = _plain(text)
    return (_consists_of(plain, CITING_WORDS) and bool(_ABOUT_CITING.search(plain)) and not _kind(plain)
            and not _NEGATED.search(plain) and not re.search(r"\d|\bexcluding\b", plain))


def says_how_to_write(text: str) -> bool:
    """Whether the sentence is only about form, language, quality, submitting or grading of a paper.

    There is nothing to look for in the text of the paper. "Sources are not required" belongs here, too. Any
    other edition of APA than the seventh does not: HowlWriter does not write it, so no paper keeps that rule.
    A word that no list has does not matter if the sentence names twice as many of a paper. Of 900 sentences
    on content, from real assignments and lists of essay topics, none does.
    """
    plain = _plain(text)
    if _HAS_PART.search(plain) or re.search(r"\bapa\b.*\d", plain):
        return False
    asks = _ASKS.search(plain)
    # In "The paper should explain the problem" only what follows the verb can be a word of the paper.
    about = _THE_QUESTION.sub("assignment", _NOT_THE_PAPER.sub("", plain[asks.end():] if asks else plain))
    named, unknown = words_of(about) & PAPER_WORDS, words_of(plain) - FORM_WORDS
    if unknown:
        tells = _MUST_TELL.search(plain) or _REQUEST.search(plain) or plain.endswith("?")
        return not tells and len(named - _ALSO_THINGS) >= 2 * len(unknown)
    writes = _WRITES.search(plain) and not plain.endswith("?")
    return bool(writes or (named - _ALSO_TOPICS if asks else named))


def asks_for_content(text: str) -> bool:
    """Whether the text begins like "Explain ..." or ends like "... Discuss.": its "not" is no rule then."""
    asks = _WHAT_DO_YOU_THINK.search(text) or _REQUEST.search(_bare(text))
    return bool(asks) and not says_how_to_write(text)


def _is_about_form(text: str) -> bool:
    return _consists_of(_YEARS.sub("", _plain(text)), FORM_WORDS)


def _request(text: str) -> tuple[str, str]:
    """What the paper has to have and in which manner: "how tides work" and "in your own words"."""
    text = _bare(text)
    first = _FIRST.match(text)
    if first and not _is_about_form(first[1]):
        first = None
    text = text[first.end():] if first else text
    wanted = text[request.end():] if (request := _REQUEST.search(text)) else text
    manner = next((cut.start() for cut in _MANNER.finditer(wanted, max(0, len(wanted) - _LONGEST_MANNER))
                   if _is_about_form(wanted[cut.start():])), len(wanted))
    return wanted[:manner].strip(), ", ".join(filter(None, (first and first[1], wanted[manner:].strip(" ,"))))


def content_of(text: str) -> str:
    """What the paper has to have: "how tides work" of "Explain how tides work in your own words"."""
    return _request(text)[0] or text


def forbids(text: str) -> bool:
    """Whether the sentence tells the author what not to do: "Don't use Wikipedia", "No contractions".

    "Should pets be banned?" does not.
    """
    plain = _plain(text)
    return not plain.endswith("?") and not asks_for_content(text) and bool(_FORBIDS.search(plain))


def split_what_is_forbidden(text: str) -> list[str]:
    """What the text asks for, and on its own each sentence, or end of a sentence, that forbids something.

    "Discuss the risks, but do not name vendors" has two parts: only the first can be looked for in the paper.
    """
    if _WHAT_DO_YOU_THINK.search(text):
        return [text]
    wanted: list[str] = []
    forbidden: list[str] = []
    for sentence in _sentences(text):
        turn = _TURN.search(sentence) if asks_for_content(sentence) else None
        if turn and not (turn["and"] and _SUBORDINATE.search(sentence[:turn.start()])):
            wanted.append(sentence[:turn.start()])
            forbidden.append(sentence[turn.end():])
        else:
            (forbidden if forbids(sentence) else wanted).append(sentence)
    parts = [*([" ".join(wanted)] if wanted else []), *forbidden]
    return parts if len(parts) > 1 else [text]


def says_more_than_it_checks(text: str) -> bool:
    """Whether a sentence with a limit, a rule for citing or a content also has a rule that nothing checks."""
    limits = stated_limits(text)
    if not limits and not says_how_to_cite(text):
        return bool(_request(text)[1])
    plain, (_, form, rest) = _plain(text), _read(text)
    of_sources = [limit for limit in limits if limit.unit == "sources"]
    if not any(limit.since or limit.until for limit in of_sources) and (
            _YEARS.search(plain) or re.search(r"\b(?:current|recent)\b", form or plain)):
        return True
    looks = r"\b(?:font|margins?|person|spac(?:ed|ing)|typed)\b"
    return bool(re.search(r"\d", rest) or _ASIDE.search(plain) or re.search(looks, form or plain)
                or any(limit.is_aim for limit in of_sources))


def _parts_in(plain: str, is_content: bool) -> str:
    """The words that can name a part of the paper, so that a limit in the next sentence is that of the part.

    "Summarize chapter 3" names no part, and "Describe each attack" as many as there are attacks.
    """
    asks = _ASKS.search(plain)
    if asks and not re.search(r"\b(?:give|write)$", asks[0]):
        return "every part" if _FOR_EACH.search(plain) else ""
    if asks or is_content:
        plain = re.split(r"\b(?:about|for|from|of|on|that)\b", plain)[0]
    return plain if any(names.search(plain) for _, names in _LONGEST_PART) else ""


def _is_of_a_part(limits: list[StatedLimit], before: str) -> bool:
    """Whether the limit can be that of the one part that these words name."""
    size = max(((limit.high or limit.low or 0) * (_WORDS_PER_PAGE if limit.unit == "pages" else 1)
                for limit in limits if limit.unit in ("words", "pages")), default=0)
    parts = [names.findall(before) for words, names in _LONGEST_PART if size <= words]
    return len({part.rstrip("s") for found in parts for part in found}) == 1


def _is_a_length(limits: list[StatedLimit]) -> bool:
    return any(limit.unit in ("words", "pages") for limit in limits)


def _kinds_in(text: str) -> list[tuple[str, str]]:
    """The sentences of the text, and what each one is where it stands.

    A "rule" is about the whole paper, "forbidden" is what the author must not do, and "content" is anything
    else without a limit. The limit in "Write an abstract. At most 250 words." is that of a "part", and in
    "Explain the tides. At most 250 words." it is "open", because the text can have more questions.
    """
    if not _read(text)[2] and stated_limits(text):
        return [(text, "rule")]
    found: list[tuple[str, str]] = []
    before = ""  # What names a part, until a length follows it.
    for sentence in _sentences(text):
        plain, limits = _plain(sentence), stated_limits(sentence)
        is_length = _is_a_length(limits)
        if not limits:
            # "In 500 words, explain how" names a length, too, and rules_of reads it.
            is_rule = says_how_to_cite(sentence) or (
                says_how_to_write(sentence) and not _opening(plain, _TOPIC_OPENINGS))
            kind = "forbidden" if forbids(sentence) else "rule" if is_rule else "content"
            before = _parts_in(plain, kind == "content") or before
        elif ((_opening(plain, _OPENINGS) or not _MEANS_ANOTHER.search(plain))
              and (not is_length or _MEANS_THE_PAPER.search(plain))):
            kind = "rule"
        elif _is_of_a_part(limits, before):
            kind, before = "part", "" if is_length else before
        else:
            kind = "open" if any(kind == "content" for _, kind in found) else "rule"
        found.append((sentence, kind))
    return found


def split_rules(text: str) -> tuple[list[str], str, list[str]]:
    """The rules in the text for the whole paper, its other text, and the limits that are not used.

    These can be the limits of a part of the paper, or of one question of several.
    """
    if author_content(text):
        return [], text, []
    found = _kinds_in(text)
    rest = [sentence for sentence, kind in found if kind in ("content", "forbidden")]
    return ([sentence for sentence, kind in found if kind == "rule"],
            text if len(rest) == len(found) else " ".join(rest),
            [sentence for sentence, kind in found if kind in ("part", "open")])


def _sentences(text: str) -> list[str]:
    """The sentences and the lines of a list. Its numbers stay with the sentence behind them.

    "Do not use Wikipedia. Use your library instead." is one rule.
    """
    found: list[str] = []
    lines = "\n".join(filter(None, map(str.strip, text.splitlines())))
    for line in re.split(r"\n(?=[-*\u2022]|[A-Z]|\(?(?:\d{1,2}|[a-z])[.)]\s)", lines):
        number = ""
        for sentence in split_sentences(line):
            sentence, number = number + sentence, ""
            # The number of a list, or a bracket that a full stop does not close: "(e.g. CVE numbers)"
            if _MARK.fullmatch(sentence + " ") or sentence.count("(") > sentence.count(")"):
                number = sentence + " "
            elif (found and _INSTEAD.search(sentence) and forbids(found[-1])
                  and not asks_for_content(sentence) and not stated_limits(sentence)):
                found[-1] += f" {sentence}"
            else:
                found.append(sentence)
        found += [number.strip()] if number else []
    return found


def _length_in(topic: str) -> str:
    """The length that the topic names at its top: "500 words" of "In 500 words, explain why plans fail"."""
    for sentence in _sentences(topic):
        if opening := _opening(_plain(sentence), _TOPIC_OPENINGS):
            said = opening["limit"] or opening["within"]
            words = sentence.split()
            parts = (" ".join(words[start:start + size]).strip(" ,.;:")
                     for size in range(2, 11) for start in range(len(words)))
            wanted = [replace(limit, text="") for limit in stated_limits(said)]
            return next((part for part in parts
                         if [replace(limit, text="") for limit in stated_limits(part)] == wanted), said)
        if _INSTRUCTS.search(_plain(sentence)):
            break  # What follows can be one question of several.
    return ""


def _lengths_named_in(text: str) -> list[str]:
    """The sentences that ask for some length, so that the report names them."""
    instructs = re.compile(
        r"\b(?:at (?:least|most)|exceed|in (?:an?|\d+)|limit|max(?:imum)?|min(?:imum)?|must|no more than|"
        rf"shall|should|submit|up to|write)\b|[(,:] ?{_AMOUNT}\)?\W*$")
    return [sentence for sentence in _sentences(text)
            if _LENGTH.search(plain := _plain(sentence)) and instructs.search(plain)]


@lru_cache(maxsize=16)
def _rules_in(topic: str) -> tuple[tuple[str, ...], tuple[str, ...]]:
    """The rules in a topic, for people who paste the whole assignment there, and what else the report names.

    "Explain the tides. At most 250 words." is a whole assignment. Its length is that of the paper, unless
    another sentence names that or a second question has its own.
    """
    found = _kinds_in(topic)
    content = " ".join(sentence for sentence, kind in found if kind == "content")
    limits = {sentence: stated_limits(sentence) for sentence, _ in found}
    has_a_length = any(kind == "rule" and _is_a_length(limits[sentence]) for sentence, kind in found)
    opens = [place for place, (sentence, kind) in enumerate(found)
             if kind == "open" and _is_a_length(limits[sentence])]
    named = _lengths_named_in(content)
    has_questions = opens and any(kind == "content" for _, kind in found[opens[0]:opens[-1]])
    is_unclear = has_a_length or named or has_questions
    asks_for_a_view = _WHAT_DO_YOU_THINK.search(topic)
    rules: list[str] = []
    unused: list[str] = []
    form: list[str] = []
    for place, (sentence, kind) in enumerate(found):
        if kind == "part" or is_unclear and place in opens:
            unused.append(sentence)
        elif limits[sentence] or says_how_to_cite(sentence) or kind == "forbidden" and not asks_for_a_view:
            rules.append(sentence)
        elif kind == "rule" and not (plain := _plain(sentence)).endswith("?"):
            form += [sentence] if _TELLS.search(plain) or _IN_FRONT.match(plain)[1] in VERBS else []
    if len(form) > _NAMED_ONE_BY_ONE:
        form = [f'{len(form)} sentences of the topic about form, language or grading, such as "{form[0]}"']
    if not has_a_length and not opens and len(named) < 2 and (length := _length_in(content)):
        rules, named = [*rules, length], []
    return tuple(rules), (*unused, *named, *form)


def _in_passing(sentence: str) -> tuple[str, str]:
    """What a sentence asks for, and what it says about the paper: "tides" and "5 pages, APA 7"."""
    bracket = _BRACKET.search(sentence)
    if bracket and not (re.search(r"\d", bracket[1]) and _is_about_form(bracket[1])):
        bracket = None
    wanted, manner = _request(sentence[:bracket.start()] if bracket else sentence)
    return wanted, ", ".join(filter(None, (manner, bracket and bracket[1])))


def _own_words(text: str, plain: str) -> str:
    """The end of the text that _plain turns into this, without the "on" or "that" it begins with."""
    words = text.split()
    ends = (" ".join(words[start:]) for start in range(len(words)))
    found = next((end for end in ends if _plain(end) == plain.strip()), plain)
    return re.sub(r"^(?:\W*\b(?:about|for|of|on|regarding|that|to|which)\b)*\W*", "", found, flags=re.IGNORECASE)


def subject_of(topic: str) -> str:
    """What a pasted assignment is about: "the tides" of "Write a 5-page paper on the tides. Use APA 7."

    What follows the length of the paper says it best. Without that, it is what the sentences ask for, and
    nothing if they are all rules. A topic without a rule is returned as it is.
    """
    main: list[str] = []
    others: list[str] = []
    found = _kinds_in(topic)
    has_rules = len(found) != sum(kind == "content" for _, kind in found)
    for sentence, kind in found:
        plain = _plain(sentence)
        opening = _opening(plain, (*_OPENINGS, *_TOPIC_OPENINGS))
        rest = _read(sentence)[2] if kind == "rule" else plain[opening.end():] if opening else ""
        if opening and rest.strip(" ."):
            main.append(_own_words(sentence, rest))
        elif kind == "content":
            wanted, manner = _in_passing(sentence)
            others.append(_PAPER_ABOUT.sub("", wanted))
            has_rules = has_rules or bool(opening or manner)
    if not has_rules and not main:
        return topic
    says_it = main and words_of(_plain(" ".join(main))) - FORM_WORDS
    return " ".join(main if says_it or not others else others)


def rules_of(spec: "AssignmentSpec") -> list[str]:
    """The requirements, and the rules in the topic."""
    return [*_rules_in(spec.topic)[0], *spec.requirements]


def unchecked_in_the_topic(spec: "AssignmentSpec") -> list[str]:
    """What the report names: limits that are not used for the paper, and sentences about its form."""
    return [*_rules_in(spec.topic)[1]]


def limits_of(spec: "AssignmentSpec") -> list[StatedLimit]:
    """The limits for the paper. What a question says about its own sources is an aim, which the search follows."""
    rules = [rule for text in rules_of(spec) for rule in split_rules(text)[0]]
    passing = [_in_passing(sentence)[1] for text in (spec.topic, *spec.requirements) if not author_content(text)
               for sentence, kind in _kinds_in(text) if kind == "content"]
    return [*(limit for rule in rules for limit in stated_limits(rule)),
            *(replace(limit, is_aim=True) for said in passing if said for limit in stated_limits(said)
              if limit.unit == "sources")]
