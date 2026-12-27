"""Rules of an assignment that can be read without understanding its topic: length, sources, citing, looks.

"The paper must be 3 to 5 pages" and "Cite at least five sources" passed for every paper that met
`target_words`, because nothing read the number. "Include an APA 7 reference page" failed for papers
that had one, because their text does not use these words.

A sentence is read only if each of its words belongs to such a rule. "Each section needs at least two
sources" is about a part and "Compare at least two hash functions" about the topic, so that neither
says anything about the paper as a whole. A rule that is not read is named in the report. One that is
read wrongly would change the paper.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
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
    a all an and any are as at be being by can cannot do does for from go have has in into is it its may more
    must need needs no not of on only or over shall should than that the there these this to total under up
    use used using will with within without you your
    about above approximately around below between exactly exceed fewer least less limit limited longer max
    maximum min minimum most number roughly shorter which
    assignment body document essay final main memo paper proposal reflection report response submission text
    work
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
""".split())
_ABOUT_LOOKS = re.compile(
    r"\b(?:person|(?:active|passive) voice|(?:past|present) tense|font|points?|margins?|spac(?:ed|ing)|front|"
    r"page numbers|submit|upload|due|docx?|pdf|recent|older|newer|years?|primary|secondary|variety)\b")
_ABOUT_CITING = re.compile(r"\b(?:cit(?:e|ed|es|ing|ations?)|references?|sources?|bibliography|apa|back)\b")
_SOURCE = re.compile(r"\b(?:sources?|references?|citations?|articles?|studies|publications?|works)\b")
_NEGATED = re.compile(r"\b(?:no|not|never|cannot|without)\b")

_QUANTITY = re.compile(
    r"(?P<low>\d+(?:\.\d+)?)(?:-(?P<high>\d+(?:\.\d+)?))?[ -]*"
    r"(?P<between>(?!of (?:which|them)\b)(?:[a-z]+[ ,-]+){0,6}?)"
    r"(?P<unit>words?|pages?|citations?|sources?|references?|articles?|studies|publications?|works|"
    r"(?<=academic )papers|(?<=scholarly )papers|(?<=reviewed )papers|(?<=journal )papers)\b")
_LEAST = re.compile(r"\b(?:at least|min(?:imum)?|or more)\b")
_MOST = re.compile(r"\b(?:at most|max(?:imum)?|up to|limit(?:ed)?|within|or (?:less|fewer))\b")
_MORE_THAN = re.compile(r"\b(?:(?:more|longer) than|over|above|exceed)\b")
_LESS_THAN = re.compile(r"\b(?:(?:less|fewer|shorter) than|under|below)\b")

#: "Write a 5-7 page paper on remote work": the topic follows, and the length is that of the paper all the
#: same. "Summarize the 20-page report" and "Write a summary of a 20-page report" are about another text, and
#: "Write a 1-page memo and a 3-page report" is about two.
_WRITE_A = re.compile(
    r"^(?:please )?(?:write|submit|prepare|produce|compose|draft|create|develop|complete) an? "
    r"(?!.*\d[ -]*(?:words?|pages?)\b.*\d[ -]*(?:words?|pages?)\b)"
    r"(?P<limit>(?:(?!(?:of|on|about|for|from|the|an?) )[a-z-]+ ){0,2}\d+(?:-\d+)?[ -]*(?:words?|pages?))[ -]"
    r"(?:(?!(?:of|on|about|for|from|the|an?) )[a-z-]+ ){0,3}"
    r"(?:paper|essay|report|memo|proposal|reflection|article|post|letter|story|speech|newsletter)\b")

#: Numbers of something else that stand in the same sentence: the type, the margins, the age of the sources.
_ASIDE = re.compile(
    r"\b(?:font )?size \d+\b|\b\d+(?:\.\d+)?[ -]*(?:points?|pt|inch(?:es)?)\b|"
    r"\b(?:(?:published|written) )?(?:(?:from|within|in|during) )?(?:the )?(?:last|past) \d+ years?\b|"
    r"\b(?:no|not) (?:older|more) than \d+ years?\b(?: old)?|"
    r"\b(?:(?:published|written) )?(?:after|since|from|in) (?:19|20)\d\d\b(?!-| words)"
    r"(?: or (?:later|newer))?")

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


def _plain(text: str) -> str:
    """The sentence in small letters, with digits for numbers and "3-5" for a range."""
    text = " ".join(text.lower().replace("\u2013", "-").replace("\u2014", " - ").split())
    text = re.sub(r"(?<=\d),(?=\d{3}\b)", "", text)
    text = re.sub(
        r"\bapa[ -]?7(?:th)?\b(?: ed(?:ition\b|\.))?|\b(?:7th|seventh) ed(?:ition\b|\.)", "apa", text)
    text = re.sub(r"\breferences? (?:page|list|section)\b", "back", text)
    text = re.sub(r"\b(?:title|cover) page\b", "front", text)
    text = re.sub(r"\b(?:first|second|third)[ -]person\b", "person", text)
    text = re.sub(r"\bnot (?:including|counting)\b", "excluding", text)
    text = re.sub(r"\(?(?:\+/-|\u00b1|plus or minus) ?10 ?(?:%|percent)\)?", "", text)
    text = re.sub(rf"\b(?:{'|'.join(_NUMBERS)})\b", lambda word: _NUMBERS[word[0]], text)
    text = re.sub(r"\b(\d+) \(\1\)", r"\1", text)
    text = re.sub(
        r"\b(?:at least|minimum of|no (?:less|fewer) than) (\d+)(?: (?:word|page|source)s?)?,? (?:but|and) "
        r"(?:at most|maximum of|no(?:t)? more than) (?=\d)", r"\1-", text)
    text = re.sub(r"(\d+)(?: (word|page|source)s?)?\s*(?:-|to|and|or)\s*(?=\d+[ -]*(?(2)\2))", r"\1-", text)
    text = re.sub(r"(\d+)\+", r"at least \1", text)
    # "at least 5 sources, 3 of which must be peer-reviewed"
    text = re.sub(
        r"\b(\d+)(?: of (?:which|them|these|those))?(?= (?:(?:must|should|need to|have to) be|are|being)\b)",
        lambda part: f"{part[1]} sources" if _SOURCE.search(text[:part.start()]) else part[0], text)
    # "Word limit: 1500", "Minimum number of sources: 5", "Length: 3-5 pages"
    return re.sub(
        r"^(.*?)\b(word|page|source|reference)s?(?: (?:count|number))?((?: limit| minimum| maximum)?)\s*"
        r"(?:[:=]| is| of)\s*((?:at least |at most |up to |minimum |maximum )?)(\d+(?:-\d+)?)\W*$",
        r"\1\3 \4\5 \2s", text)


def _kind(clause: str) -> str | None:
    """The kind of source that the words ask for: of two the stricter one, and with "or" the other."""
    found = [kind for kind, words in _KINDS if words.search(clause)]
    return found[-1 if re.search(r"\bor\b(?! (?:more|less|fewer))", clause) else 0] if found else None


def _belongs(text: str, words: frozenset[str]) -> bool:
    return set(re.findall(r"[^\W\d_]+", text)) <= words


def stated_limits(text: str) -> list[StatedLimit]:
    """What the sentence says about the length of the whole paper and about its sources."""
    plain = _ASIDE.sub("", _plain(text))
    if not _belongs(plain, _WORDS) and (paper := _WRITE_A.search(plain)):
        plain = " ".join(word for word in paper["limit"].split() if _belongs(word, _WORDS))
    quantities = list(_QUANTITY.finditer(plain))
    if not _belongs(plain, _WORDS) or len(quantities) != len(
            re.findall(r"\d+(?:\.\d+)?(?:-\d+(?:\.\d+)?)?", plain)):
        return []  # It is about something else, or has a number of something else.
    found, start = [], 0
    for index, match in enumerate(quantities):
        end = quantities[index + 1].start() if index + 1 < len(quantities) else len(plain)
        behind = re.match(
            r"[ (]*(?:min(?:imum)?|max(?:imum)?|limit|or (?:more|less|fewer))\b|", plain[match.end():])
        cue = f"{plain[start:match.start()]} {match['between']} {behind[0]}"
        unit = re.sub(r"s$", "", match["unit"]) + "s"
        unit = unit if unit in ("words", "pages", "citations") else "sources"
        low, high = float(match["low"]), float(match["high"]) if match["high"] else None
        negated, step = bool(_NEGATED.search(cue)), unit in ("sources", "citations")
        is_aim = False
        if high is not None or _LEAST.search(cue):
            pass
        elif _MOST.search(cue):
            low, high = None, low
        elif _MORE_THAN.search(cue):
            low, high = (None, low) if negated else (low + step, None)
        elif _LESS_THAN.search(cue):
            low, high = (low, None) if negated else (None, low - step)
        elif unit in ("words", "pages"):
            is_aim = True
        kind = _kind(plain[start:end]) if step else None
        if kind and re.search(r"\bincluding\b", plain[match.end():end]):
            return []  # Some of them have to be of the kind, and the sentence does not say how many.
        found.append(StatedLimit(text, unit, low, high, is_aim, kind))
        start = match.end() + behind.end()
    if not found and not _NEGATED.search(plain) and (kind := _kind(plain)) and _SOURCE.search(plain):
        found.append(StatedLimit(text, "sources", kind=kind))
    return found


def says_how_to_cite(text: str) -> bool:
    """Whether the sentence only asks for citations, for APA style or for a reference page."""
    plain = _plain(text)
    return (_belongs(plain, _CITING) and bool(_ABOUT_CITING.search(plain))
            and not _NEGATED.search(plain) and not re.search(r"\d", plain))


def says_how_it_looks(text: str) -> bool:
    """Whether the sentence is only about looks, the grammatical person, submitting or the age of sources.

    "Sources are not required" belongs here, too: there is nothing to check.
    """
    plain = _plain(text)
    return _belongs(plain, _LOOKING) and bool(
        _ABOUT_LOOKS.search(plain) or _NEGATED.search(plain) and _ABOUT_CITING.search(plain))


def says_more_than_it_limits(text: str) -> bool:
    """Whether a sentence with a limit or a rule for citing also has a rule that nothing checks."""
    plain = _plain(text)
    paper = None if _belongs(plain, _LOOKING) else _WRITE_A.search(plain)
    return bool(
        paper and re.search(r"\d", plain[paper.end():]) or _ASIDE.search(plain)
        or re.search(r"\b(?:current|font|margins?|person|recent|spac(?:ed|ing))\b", plain))


def split_rules(text: str) -> tuple[list[str], str]:
    """The sentences of the text that are such a rule on their own, and the rest of the text.

    In "Write an abstract. Maximum 250 words." the second sentence is about the abstract. After any other
    sentence a rule has to name the paper, and a pronoun may mean something that the rule does not say.
    """
    if author_content(text):
        return [], text
    if _belongs(_ASIDE.sub("", _plain(text)), _WORDS) and stated_limits(text) or says_how_to_cite(text):
        return [text], ""
    rules: list[str] = []
    rest: list[str] = []
    lines = re.split(r"\n\s*(?=[-*\u2022]|[A-Z])", text)
    for sentence in (sentence for line in lines for sentence in split_sentences(line)):
        plain = _plain(sentence)
        stands_alone = not rest or not re.search(r"\b(?:it|its|that|these|this)\b", plain) and (
            bool(re.search(r"\b(?:assignment|document|essay|paper|report|submission)\b", plain))
            or all(limit.unit not in ("words", "pages") for limit in stated_limits(sentence)))
        is_rule = stated_limits(sentence) or says_how_to_cite(sentence) or says_how_it_looks(sentence)
        (rules if stands_alone and is_rule else rest).append(sentence)
    return (rules, " ".join(rest)) if rules else ([], text)


def rules_of(spec: "AssignmentSpec") -> list[str]:
    """The requirements, and such rules from the topic, because people paste the whole assignment there."""
    return [*split_rules(spec.topic)[0], *spec.requirements]


def limits_of(spec: "AssignmentSpec") -> list[StatedLimit]:
    rules = [rule for text in rules_of(spec) for rule in split_rules(text)[0]]
    return [limit for rule in rules for limit in stated_limits(rule)]
