"""Rules of an assignment that can be read without understanding its topic: length, sources, citing, looks.

"The paper must be 3 to 5 pages" and "Cite at least five sources" passed for every paper that met
`target_words`, because nothing read the number. "Include an APA 7 reference page" failed for papers
that had one, because their text does not use these words.

A sentence is read only if each of its words belongs to such a rule, or if it begins like "Write a 5-page
paper on ...". "Compare at least two hash functions" is about the topic. A number counts only if its clause
is about the paper as a whole, which "Include a one-page bibliography", "Each section needs two sources" and
"Do not use more than 40 words from a source" are not. A rule that is not read is named in the report. One
that is read wrongly would change the paper.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, replace
from typing import TYPE_CHECKING

from howlwriter.academic.outline_bridge import author_content
from howlwriter.domain.sentences import split_sentences
from howlwriter.research.authority import KINDS

if TYPE_CHECKING:
    from howlwriter.academic.spec import AssignmentSpec

_NUMBERS = {word: str(number) for number, word in enumerate(
    "one two three four five six seven eight nine ten eleven twelve".split(), 1)}
_NUMBERS |= {"fifteen": "15", "twenty": "20"}

_WORDS = frozenset("""
    a all an and any are as at be being but by can cannot do does for from go have has in into is it its may
    more must need needs no not of on only or over shall should than that the there these this to total under
    up use used using will with within without you your
    about above approximately around below between exactly exceed fewer least less limit limited longer max
    maximum min minimum most number roughly shorter which
    assignment body content document essay final full main memo paper proposal reflection report response
    submission text typed work
    contain contains include included includes including keep provide required requirement requirements stay
    submit write written brief concise short double spaced spacing long length count counted counting
    exclude excluded excludes excluding page pages word words
    arial calibri current font fonts margin margins new person recent roman side sides size times
    article articles citation citations cite cited cites citing journal papers publication publications
    reference references source sources studies study works
    academic additional authoritative credible different distinct external high journals outside peer
    quality refereed reliable reputable reviewed scholarly separate support supported supporting supports
    apa back bibliography format formatted front style
""".split())

#: With these a sentence says how to cite, and still nothing about the topic. A title page is another matter.
_CITING = (_WORDS - {"front"}) | frozenset("""
    accurate accurately according add appropriate appropriately argument arguments attach claim claims
    complete consistent consistently correct correctly each end every evidence fact facts factual follow
    following formatting full guidelines ideas information list once parenthetical proper properly rules
    statement statements throughout
""".split())
#: With these it says how the paper looks, who speaks in it, what age its sources have or how it is submitted.
_LOOKING = _WORDS | _CITING | frozenset("""
    active inch inches line lines numbered numbers passive past point points present pt single tense voice
    accepted before blackboard canvas day days deadline doc docx due file friday google hour hours late
    microsoft midnight monday pdf saturday sunday thursday tuesday upload wednesday week weeks
    last mix newer old older primary published secondary since types variety year years
    blogs integrity internet online original own plagiarism plagiarize plagiarized tolerated websites
    wikipedia will
""".split())
_ABOUT_LOOKS = re.compile(
    r"\b(?:person|(?:active|passive) voice|(?:past|present) tense|font|points?|margins?|spac(?:ed|ing)|front|"
    r"page numbers|submit|upload|due|docx?|pdf|recent|older|newer|years?|primary|secondary|variety|"
    r"blogs|excluding|internet|online|original|own|plagiari\w+|websites|wikipedia)\b")
_ABOUT_CITING = re.compile(r"\b(?:cit(?:e|ed|es|ing|ations?)|references?|sources?|bibliography|apa|back)\b")
_SOURCE = re.compile(
    r"\b(?:sources?|references?|citations?|articles?|journals?|studies|publications?|works)\b")
_NEGATED = re.compile(r"\b(?:no|not|never|cannot|without)\b")

_QUANTITY = re.compile(
    r"(?P<low>\d+(?:\.\d+)?)(?:-(?P<high>\d+(?:\.\d+)?))?[ -]*"
    r"(?:(?!of (?:which|them)\b)(?:[a-z]+[ ,-]+){0,6}?)"
    r"(?P<unit>words?|pages?|citations?(?! (?:style|format))|sources?|references?|articles?|studies|"
    r"publications?|works|journals?|"
    r"(?<=academic )papers|(?<=scholarly )papers|(?<=reviewed )papers|(?<=journal )papers)\b")
_LEAST = re.compile(r"\b(?:at least|min(?:imum)?|or more)\b")
_MOST = re.compile(r"\b(?:at most|max(?:imum)?|up to|limit(?:ed)?|within|or (?:less|fewer))\b")
_MORE_THAN = re.compile(r"\b(?:(?:more|longer) than|over|above|exceed)\b")
_LESS_THAN = re.compile(r"\b(?:(?:less|fewer|shorter) than|under|below)\b")

#: Where one rule of a sentence ends and the next begins.
_BREAK = re.compile(r"[,;()!?]|\.(?!\d)|\b(?:and|but|citing|in|using|with)\b")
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
    r"charts?|citations?|figures?|footnotes?|front|graphs?|images?|or|references?|tables?|the|your|"
    r"\d+ pages? of)\b)+|"
    r"\bincluding(?:[ ,]+(?:an?|and|any|back|bibliography|citations|front|or|references|the|your|"
    r"\d+ pages? of)\b)+")
#: Numbers of something else that stand in the same sentence: the type, the margins, the age of the sources.
_ASIDE = re.compile(
    r"\b(?:font )?size \d+\b|\b\d+(?:\.\d+)?[ -]*(?:points?|pt|inch(?:es)?)\b|"
    r"\b(?:(?:published|written) )?(?:(?:from|within|in|during) )?(?:the )?(?:last|past) \d+ years?\b|"
    r"\b(?:no|not) (?:older|more) than \d+ years?\b(?: old)?|"
    r"\b(?:(?:published|written) )?(?:after|since|from|in) (?:19|20)\d\d\b(?!-| words)"
    r"(?: or (?:later|newer))?")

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
    r"(?:(?:please|you (?:are to|must|need to|should|will)) )?(?:analy[sz]e|answer|argue|assess|compare|"
    r"critique|define|describe|discuss|evaluate|examine|explain|explore|give|identify|introduce|outline|"
    r"present|propose|reflect|respond|review|show|summari[sz]e|tell|write)\b")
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
    #: "about 1500 words" is an aim and "at most 1500 words" a limit.
    is_aim: bool = False
    kind: str | None = None


#: Different ways to say the same, applied in this order.
_SAME = tuple((re.compile(pattern), same) for pattern, same in (
    (r"(?<=\d),(?=\d{3}\b)", ""),
    (r"(?:>=|\u2265) ?", "at least "), (r"(?:<=|\u2264) ?", "at most "), (r"> ?(?=\d)", "more than "),
    (r"< ?(?=\d)", "fewer than "), (r"~ ?(?=\d)|\bapprox\b\.?", "about "), (r"\b(min|max)\.", r"\1"),
    (r"(?<=\d) ?pp\b\.?", " pages"),
    (r"\b(?:title|cover) (?:page )?and (?:the )?references? pages?\b", "front and back"),
    (r"\bapa[ -]?7(?:th)?\b(?: ed(?:ition\b|\.))?|\b(?:7th|seventh) ed(?:ition\b|\.)", "apa"),
    (r"\b(?:references?|works cited) (?:page|list|section)\b", "back"),
    (r"\b(?:title|cover) page\b", "front"),
    (r"\b(?:first|second|third)[ -]person\b", "person"),
    (r"\b(?:not (?:including|counting)|do(?:es)? not (?:include|count)|exclusive of|in addition to)\b",
     "excluding"),
    (r"\(?(?:\+/-|\u00b1|plus or minus) ?10 ?(?:%|percent)\)?", ""),
    (rf"\b(?:{'|'.join(_NUMBERS)})\b", lambda word: _NUMBERS[word[0]]),
    (r"\b(\d+)[ -]hundred\b", r"\g<1>00"), (r"\b(\d+)[ -]thousand\b", r"\g<1>000"),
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
    r"((?:at (?:least|most) |(?:an? )?(?:maximum|minimum) of |(?:no )?(?:fewer|less|more) than )?\b\d+)"
    r"(?: of (?:which|them|these|those))?(?= (?:(?:must|should|need to|have to) be|are|being)\b)")


def _plain(text: str) -> str:
    """The sentence in small letters, with digits for numbers and "3-5" for a range."""
    text = " ".join(text.lower().replace("\u2013", "-").replace("\u2014", " - ").split())
    for pattern, same in _SAME:
        text = " ".join(pattern.sub(same, text).split())
    text = _OF_THESE.sub(
        lambda part: f", {part[1]} sources" if _SOURCE.search(text[:part.start()]) else part[0], text)
    return " ".join(text.split())


def _kind(clause: str) -> str | None:
    """The kind of source that the words ask for: of two the stricter one, and with "or" the other."""
    found = [kind for kind, words in _KINDS if words.search(clause)]
    return found[-1 if re.search(r"\bor\b(?! (?:more|less|fewer))", clause) else 0] if found else None


def _belongs(text: str, words: frozenset[str]) -> bool:
    return set(re.findall(r"[^\W\d_]+", text)) <= words


def _clauses(plain: str) -> list[str]:
    """The rules in the sentence. "At least 3 scholarly and peer-reviewed sources" is one."""
    numbers = [match.span() for match in _QUANTITY.finditer(plain)]
    breaks = [cut.span() for cut in _BREAK.finditer(plain)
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
    if _belongs(plain, _WORDS):
        return _clauses(plain), plain, ""
    opening = _opening(plain, _OPENINGS)
    if not opening:
        return [], "", plain
    rest = plain[opening.end():]
    # "... with at least 4 sources" at the end
    end = next((cut.start() for cut in re.finditer(r"\b(?:and|cit(?:e|es|ing)|us(?:e|es|ing)|with)\b", rest)
                if _belongs(rest[cut.start():], _WORDS)), len(rest))
    return [opening["limit"], *_clauses(rest[end:])], opening[0] + rest[end:], rest[:end]


def stated_limits(text: str) -> list[StatedLimit]:
    """What the sentence says about the length of the whole paper and about its sources."""
    found: list[StatedLimit] = []
    for clause in _read(text)[0]:
        quantity, kind = _QUANTITY.search(clause), _kind(clause)
        negated = bool(_NEGATED.search(clause))
        if len(re.findall(r"\d+(?:\.\d+)?(?:-\d+(?:\.\d+)?)?", clause)) != (1 if quantity else 0):
            return []  # It has a number of something else, or numbers that belong together.
        if not quantity:
            if kind and (negated or re.search(r"\bincluding\b", clause)):
                return []  # Some of them have to be of the kind, and the sentence does not say how many.
            if kind and found and found[-1].unit == "sources" and not found[-1].kind:
                found[-1] = replace(found[-1], kind=kind)  # "five sources, all of which must be scholarly"
            elif kind and _SOURCE.search(clause):
                found.append(StatedLimit(text, "sources", kind=kind))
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
            is_aim = True
        elif re.search(r"\bexactly\b", clause):
            high = low
        found.append(StatedLimit(text, unit, low, high, is_aim, None if is_length else kind))
    aims = [limit.unit for limit in found if limit.is_aim]
    return found if len(aims) == len(set(aims)) else []


def says_how_to_cite(text: str) -> bool:
    """Whether the sentence only asks for citations, for APA style or for a reference page."""
    plain = _plain(text)
    return (_belongs(plain, _CITING) and bool(_ABOUT_CITING.search(plain))
            and not _NEGATED.search(plain) and not re.search(r"\d|\bexcluding\b", plain))


def says_how_it_looks(text: str) -> bool:
    """Whether the sentence is only about looks, the grammatical person, submitting or the age of sources.

    "Sources are not required" belongs here, too: there is nothing to check.
    """
    plain = _plain(text)
    return _belongs(plain, _LOOKING) and bool(
        _ABOUT_LOOKS.search(plain) or _NEGATED.search(plain) and _ABOUT_CITING.search(plain))


def says_more_than_it_limits(text: str) -> bool:
    """Whether a sentence with a limit or a rule for citing also has a rule that nothing checks."""
    plain, (_, form, rest) = _plain(text), _read(text)
    looks = r"\b(?:current|font|margins?|person|recent|spac(?:ed|ing)|typed)\b"
    return bool(re.search(r"\d", rest) or _ASIDE.search(plain) or re.search(looks, form or plain))


def split_rules(text: str) -> tuple[list[str], str]:
    """The sentences of the text that are such a rule on their own, and the rest of the text.

    In "Write an abstract. Maximum 250 words." the second sentence is about the abstract. After any other
    sentence a rule has to name the paper, and a pronoun may mean something that the rule does not say.
    """
    if author_content(text):
        return [], text
    if not _read(text)[2] and stated_limits(text) or says_how_to_cite(text):
        return [text], ""
    rules: list[str] = []
    rest: list[str] = []
    for sentence in _sentences(text):
        plain = _plain(sentence)
        is_clear = _opening(plain, _OPENINGS) or not re.search(r"\b(?:it|its|that|these|this)\b", plain)
        stands_alone = not rest or is_clear and (
            re.search(r"\b(?:assignment|document|essay|paper|report|submission)\b", plain)
            or all(limit.unit not in ("words", "pages") for limit in stated_limits(sentence)))
        is_rule = stated_limits(sentence) or says_how_to_cite(sentence) or says_how_it_looks(sentence)
        (rules if stands_alone and is_rule else rest).append(sentence)
    return (rules, " ".join(rest)) if rules else ([], text)


def _sentences(text: str) -> list[str]:
    lines = re.split(r"\n\s*(?=[-*\u2022]|[A-Z])", text)
    return [sentence for line in lines for sentence in split_sentences(line)]


def _length_in(topic: str) -> str:
    """The length that the topic names at its top: "500 words" of "In 500 words, explain why plans fail"."""
    for sentence in _sentences(topic):
        if opening := _opening(_plain(sentence), _TOPIC_OPENINGS):
            said = opening["limit"] or opening.groupdict().get("within") or ""
            words = sentence.split()
            parts = (" ".join(words[start:start + size]).strip(" ,.;:")
                     for size in range(1, 9) for start in range(len(words)))
            wanted = [replace(limit, text="") for limit in stated_limits(said)]
            return next((part for part in parts
                         if [replace(limit, text="") for limit in stated_limits(part)] == wanted), said)
        if _INSTRUCTS.search(_plain(sentence)):
            break  # What follows can be one question of several.
    return ""


def _other_lengths_in(topic: str) -> list[str]:
    """What else the topic says about a length, so that the report names it."""
    instructs = re.compile(
        r"\b(?:at (?:least|most)|exceed|in (?:an?|\d+)|limit|max(?:imum)?|min(?:imum)?|must|no more than|"
        r"shall|should|submit|up to|write)\b")
    return [sentence for sentence in _sentences(topic)
            if _LENGTH.search(plain := _plain(sentence)) and instructs.search(plain)]


def rules_of(spec: "AssignmentSpec") -> list[str]:
    """The requirements, and such rules from the topic, because people paste the whole assignment there."""
    rules, rest = split_rules(spec.topic)
    lengths = _other_lengths_in(rest)
    has_a_length = any(limit.unit in ("words", "pages") for rule in rules for limit in stated_limits(rule))
    if not has_a_length and len(lengths) < 2 and (length := _length_in(rest)):
        lengths = [length]
    return [*rules, *lengths, *spec.requirements]


def limits_of(spec: "AssignmentSpec") -> list[StatedLimit]:
    rules = [rule for text in rules_of(spec) for rule in split_rules(text)[0]]
    return [limit for rule in rules for limit in stated_limits(rule)]
