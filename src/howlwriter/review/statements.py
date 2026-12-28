"""Two versions of a text, sentence by sentence: does each sentence still say the same?

An edit may change every word of a sentence, but not who has to do what, how sure it is, how many are meant,
under which condition it holds, what came first, what caused what, and who says so. Rules cannot understand a
text. They look for words with such a job, and for opposites, in sentences that belong together.
"""

from __future__ import annotations

from calendar import month_name
from collections import Counter, defaultdict
from collections.abc import Iterable, Iterator
from dataclasses import dataclass, field, replace
from decimal import Decimal
from difflib import SequenceMatcher
from functools import cached_property
from itertools import chain, permutations
import re
import unicodedata

from howlwriter.domain.figures import UNITS, Figure, read_figures
from howlwriter.domain.markdown import iter_code_blocks
from howlwriter.domain.sentences import split_sentences
from howlwriter.review import word_groups

_FUNCTION_WORDS = frozenset("""
a an the this that these those it its he she they them their his her him we us our you your i me my mine who whom whose
which what where why how there here is are was were be been being am do does did done has have had having will would
shall of in on at to for from with by as into onto over under about between among through during per via and or but nor
so than then too very really quite just also still already yet again even ever such same other another own both either
if when while because although however therefore thus moreover furthermore finally important note noted worth fact way
thing things one ones something someone somebody themselves itself himself herself up out off down more most much
actually basically simply indeed instead upon within without not no never get gets got please
""".split())
_CONTRACTIONS = [(re.compile(old), new) for old, new in (
    (r"\bcan't\b|\bcannot\b", "can not"), (r"\bwon't\b", "will not"), (r"\bshan't\b", "shall not"),
    (r"n't\b", " not"), (r"\b(it|that|there|here|what|he|she|who|let)'s\b", r"\1 is"), (r"'re\b", " are"),
    (r"'ll\b", " will"), (r"'ve\b", " have"), (r"'m\b", " am"), (r"'d\b", " would"), (r"'s\b|(?<=s)'", ""),
    (r"\b(?:go|goes|going|gone|went) up\b|\bup(?= by\s+#)", "rise"),
    (r"\b(?:go|goes|going|gone|went) down\b|\bdown(?= by\s+#)", "fall"),
    (r"\bnot (?:(?:nearly|quite) )?(?:as|so) (?!(?:an?|the|if|that|much|many|far|soon)\b)(?=\w)", "less "),
    (r"\b(?:seem|appear|look|sound)s? ((?:[\w'-]+ ){1,4})to (?:me|us)\b", r"is \1in my opinion"),
    (r"\bat rest\b", "atrest"), (r"\bin transit\b", "intransit"), (r"\be\.g\.", "for example"),
    (r"\bi\.e\.", "that is"),
    # What is said about the saying: "It should be noted that", "It is worth mentioning that".
    (r"\b(?:it (?:is|was|should be|must be|has to be|can be|may be) (?:\w+ ){0,2}(?:to )?(?:note|noted|noting|said|say|saying"
     r"|mention|mentioned|mentioning|remember|remembered|remembering|stress|stressed|emphasi[sz]ed?|added|recogni[sz]ed?)"
     r" that|(?:please )?note that|(?:keep|bear) in mind that|needless to say|of course)\b,?", ""),
    (r"(?<!be )(?<!been )(?<!being )(?<!is )(?<!are )(?<!was )(?<!were )\battribut(?:es?|ed|ing) ((?:(?!to )[\w'-]+ ){1,9})to\b", r"\1 is attributed to"),
    (r"\b(?:express|voic|rais|ha[sd]|hav)\w* (?:\w+ )?(?:reservations|doubts|concerns?|misgivings) (?:about|over)\b",
     "questioned"),
    (r"\bsteps? (?:back|backwards?|in the wrong direction)\b", "setback"),
    (r"\bsteps? (?:forwards?|in the right direction)\b", "improvement"),
    (r"\bnot the (?:one|ones|person|people|man|woman) (?:who|that)\b", "not"), (r"\s+", " "),
)]
#: "In May" and "May was cold", but not "what you may need", also in a heading.
_MONTH = re.compile(r"(?<=[^\s.!?:])(\s+)May\b(?! [A-Z])|^()May(?=['\u2019]s\b| (?:is|was|has|had|will)\b| \W? ?#)")
_CITED_YEAR = re.compile(r"\(\s*(?:19|20)\d\d[a-z]?(?:, pp?\. ?[\d-]+)?\s*\)")
_CITATION = re.compile(r"\((?:see |e\.g\.,? )?[^()\d]{2,80}?,? (?:19|20)\d\d[a-z]?(?:[,;:][^()]*)?\)|\[\d+(?:, ?\d+)*\]")
_LINK = re.compile(r"\]\([^()\s]*\)|<?https?://\S+")
#: A line with nothing else. It says nothing.
_HASHTAGS = re.compile(r"(?m)^[ \t]*(?:#[^\W\d]\w*[ \t]*|#[ \t]\w+(?=[ \t]+#\w))(?:[ \t]*#[^\W\d]\w*)*[ \t]*$")
_NUMBERING = re.compile(r"(?m)^[ \t]*(?:#{1,6}[ \t]+|>[ \t]*)*(?:[-*+][ \t]+)?(?:(?:\*\*)?\d{1,3}(?:\.\d+)*[.)][ \t]+)?")
_ISO_DATE = re.compile(r"(?<![\w-])(\d{4})-(0[1-9]|1[0-2])-([0-3]\d)(?![\w-])")
_CODE = re.compile(r"`([^`\n]+)`")
_TOKEN = re.compile(r"[^\W\d_]+(?:[-'][^\W\d_]+)*|#|[,;:.!?()\"“”—–]")
_CLAUSE_END = frozenset(",;:.!?()\"“”—–")


def _bounded(pattern: str) -> re.Pattern[str]:
    return re.compile(rf"(?<![\w-])(?:{pattern})(?![\w-])")


_MARKS = {name: _bounded(pattern) for name, pattern in word_groups.MARKS.items()}
_OTHER_WORDS = {name: _bounded(pattern) for name, pattern in word_groups.OTHER_WORDS.items()}
_DENIALS = [_bounded(pattern) for pattern in word_groups.DENIALS]
_DENIALS_AFTER = _bounded(word_groups.DENIALS_AFTER)
_OTHER_DENIALS = _bounded(word_groups.OTHER_DENIALS)
_CAUSAL, _AGAINST = _bounded(word_groups.CAUSAL), _bounded(word_groups.AGAINST)
_CHANGES = re.compile(word_groups.CHANGES)
#: Marks whose words hold a denial that says nothing against the clause: "no more than", "not only".
_OWN_DENIAL = frozenset(["optional", "also", "at least", "at most", "by", "few", "most", "some", "only", "sure",
                         "unsure",
                         "unlinked"])
_CLAUSE = re.compile(rf"[,;:.!?()\"“”—–]|(?<![\w-])(?:{word_groups.CLAUSES})(?![\w-])")
_PRECONDITION = [tuple(re.compile(rf"\b(?:{phrase})\b") for phrase in pair) for pair in word_groups.PRECONDITION]
_REPORTS = _bounded(f"{word_groups.REPORTS}|{word_groups.REPORTS_WITH_THAT}")
_NEGATIVE_PREFIX = re.compile(r"^(?:un(?=\w{3})|(?:in|im|il|ir|non|dis|mis)(?=\w{4}))")
_KEEP_LY = frozenset("supply multiply family assembly anomaly reply apply rely comply imply ally fly july italy monopoly".split())
_BE = frozenset("is are was were be been being get got gets".split())
_BEFORE_A_VERB = frozenset("to can could may might must shall should will would not they we you i".split())
_STATES = frozenset("lie lies lay stand stands stood remain remains remained sit sits sat stay stays stayed".split())
_NOUN = re.compile(r"access|.*(?:ment|[ts]ion|[ae]nce)s?|sales?|loss(?:es)?|choices?|deaths?|births?|receipts?|life|lives")
_AUXILIARY = _BE | frozenset("has have had can could may might will would must should do does did".split())
_AUTHOR = frozenset("i we my our me".split())
_DETERMINERS = frozenset("a an the this that these those its their his her our my your of in on at for with by from to #".split())
_AT = re.compile(r"\b(at|during|on|upon|while)(?: (?:the|a|an|its|their|his|her|our|my|your))?(?: [\w-]+)? $")
_ARTICLES = frozenset("a an the this that these those its their his her our my your #".split())
_FULL_NAME = re.compile(r" [A-Z][a-z]+ [a-z]")
_TITLE = re.compile(r"\b(?:Dr|Mr|Mrs|Ms|Prof|St|Sgt|Capt|Lt|Col|Gen|Rev|Sen|Rep|Gov)\. $")
_BY = re.compile(r"(?: (?:\w+ly|there|here|again|together|only))? by +")
_RATE = re.compile(r"\b(?:per|a|an|each|every) (second|minute|hour|day|week|month|quarter|year)\b"
                   r"|\b(hourly|daily|nightly|weekly|monthly|quarterly|yearly|annual(?:ly)?)\b")
_RATES = {"hourly": "hour", "daily": "day", "nightly": "day", "weekly": "week", "monthly": "month",
          "quarterly": "quarter", "yearly": "year", "annual": "year", "annually": "year"}


def _is_adverb(word: str) -> bool:
    return word.endswith("ly") and word not in _KEEP_LY


def _regular_stem(word: str) -> str:
    if len(word) > 5 and _is_adverb(word):
        word = word[:-2]
    for ending, new in (("ies", "y"), ("ied", "y"), ("sses", "ss"), ("xes", "x"), ("ches", "ch"), ("shes", "sh"),
                        ("ing", ""), ("ed", ""), ("s", "")):
        if word.endswith(ending) and len(word) - len(ending) >= 3 and not word.endswith(("ss", "eed", "us", "is")):
            word = word[: -len(ending)] + new
            break
    if len(word) < 4:
        return word
    return (word[:-1] if word[-1] == word[-2] else word).rstrip("e")


_FORMS = {form: _regular_stem(group.split()[0])
          for group in word_groups.IRREGULAR.replace("\n", " ").split(";") for form in group.split()}


def _stem(word: str) -> str:
    word = word.replace("-", "").replace("'", "")
    if (prefix := _NEGATIVE_PREFIX.match(word)) and (base := _FORMS.get(word[prefix.end():])):
        return prefix[0] + base
    return _FORMS.get(word) or _regular_stem(word)


def _groups(text: str) -> list[list[frozenset[str]]]:
    lines = re.sub(r"\n +(?=\S)", " ", text.strip()).splitlines()
    return [[frozenset(map(_stem, side.split())) for side in line.split("|")] for line in lines]


_OPPOSITES = _groups(word_groups.OPPOSITES)
_SIDES: dict[str, list[tuple[int, int]]] = defaultdict(list)
for _number, _group in enumerate(_OPPOSITES):
    for _side, _words in enumerate(_group):
        for _word in _words:
            _SIDES[_word].append((_number, _side))
#: Words such as "prohibited", which deny the clause that they stand in.
_DENYING = frozenset(word for side in re.findall(r"![^|\n]*(?:\n [^|\n]*)*", word_groups.OPPOSITES)
                     for word in _groups(side)[0][0])
_CONVERSES = frozenset(map(_stem, word_groups.CONVERSES.split()))
_ALLOW = _SIDES[_stem("forbid")][0]
_RESTRICTIVE = frozenset(word_groups.RESTRICTIVE.split())
#: "The new pump" and "the pump" are the same, but "new members" are not all members.
_DEFINITE = frozenset("the this that these those its their his her our my your #".split())
_DEGREES = {word: number for number, words in enumerate(word_groups.DEGREES) for word in words.split()}
_DENYING_ADJECTIVES = frozenset(word_groups.DENYING_ADJECTIVES.split())
_DENYING_NOUNS = frozenset(word_groups.DENYING_NOUNS.split())
_PRONOUNS = frozenset("i we you he she it they who which that".split())
_APPROVAL = re.compile(rf"\b(?:with|after|without|upon|on|subject to|obtain\w*|gets?|getting|needs?|requir\w*|has|have|having)\b"
                       rf"[^,.;]{{0,30}}\b(?:{word_groups.APPROVAL})\b")
_CONDITIONAL = _bounded(word_groups.CONDITIONAL)
_APPROVED, _EXCLUSIVE = _bounded(word_groups.APPROVED), _bounded(word_groups.EXCLUSIVE)
_LIGHT = frozenset(map(_stem, word_groups.LIGHT.split()))
_PEOPLE: dict[str, set[int]] = defaultdict(set)
for _number, _words in enumerate(side for line in _groups(word_groups.PEOPLE) for side in line):
    for _word in _words:
        _PEOPLE[_word].add(_number)
_SYNONYMS: dict[str, set[int]] = defaultdict(set)
for _number, _words in enumerate(word_groups.SYNONYMS.strip().splitlines()):
    for _word in _words.split():
        _SYNONYMS[_stem(_word)].add(_number)
_ANYBODY, _NOT_ANYBODY = (frozenset(map(_stem, words.split()))
                          for words in (word_groups.ANYBODY, word_groups.NOT_ANYBODY))
_SAME_NAME = [set(group.split()) for group in word_groups.SAME_NAME.replace("\n", " ").split(";")]
_PREFIXES = [tuple(pair.split()) for pair in word_groups.PREFIX_PAIRS.replace("\n", " ").split(";")]


@dataclass(frozen=True)
class Finding:
    kind: str
    text: str
    sentence: str = ""


@dataclass(frozen=True)
class _Word:
    stem: str
    start: int
    text: str

    @property
    def end(self) -> int:
        return self.start + len(self.text)


@dataclass
class _Clause:
    start: int
    end: int
    opener: str
    words: list[_Word]
    signs: dict[_Word, int]  # 1 if the clause denies it
    denied: bool = False
    #: The first word after each denial. "None of the letters arrived" denies the first or the last one.
    focus: list[list[_Word]] = field(default_factory=list)
    #: What "but not at weekends" denies besides its own words.
    inherited: dict[_Word, int] = field(default_factory=dict)


def _letters(text: str) -> str:
    """Only letters and digits, without accents."""
    text = unicodedata.normalize("NFKD", text)
    return "".join(c for c in text.lower() if c.isalnum())


def _is_permission(plain: str, at: int) -> bool:
    """ "Staff may (not) leave early", but not "staff may be late" and "prices may rise"."""
    before, after = plain[:at].split()[-3:], [word for word in plain[at:].split()[1:3] if word != "not"][:1]
    return after not in (["be"], ["have"], ["well"], ["also"], ["still"]) and bool(before) and (
        before[-1] in ("you", "we", "they", "he", "she", "who", "nobody", "anyone", "everyone", "one", "i")
        or bool(set(map(_stem, before)) & _PEOPLE.keys())
        or before[0] in ("no", "any", "only", "every", "each", "either", "neither"))


class Statement:
    """One sentence, or a few that belong together, and what fixed rules can read in it."""

    def __init__(self, text: str) -> None:
        self.text = text
        self.figures: list[Figure] = read_figures(text)
        plain = _CITED_YEAR.sub(lambda match: " " * len(match[0]), text).replace("#", " ")
        #: Those that become a # in the plain text: all but "one".
        self.placed = [figure for figure in self.figures if figure.key != ("", 1)]
        for figure in reversed(self.placed):
            plain = f"{plain[:figure.start]} # {plain[figure.end:]}"
        plain = _MONTH.sub(r"\1mai", re.sub("[\u2019\u2018\u02bc]", "'", plain)).lower()
        for pattern, new in _CONTRACTIONS:
            plain = pattern.sub(new, plain)
        #: Small letters, no short forms, and # for a figure.
        self.plain = plain.strip()
        found = [(match.start(), -match.end(), name, match[0])
                 for name, pattern in _MARKS.items() for match in pattern.finditer(self.plain)]
        taken = -1
        self.marks: dict[str, list[str]] = defaultdict(list)
        self.spans: list[tuple[int, int, str]] = []
        for start, end, name, phrase in sorted(found):
            if start >= taken:
                taken = -end
                if name == "may" and _is_permission(self.plain, start):
                    name = "can"
                elif phrase in ("may not", "can not") and not _is_permission(self.plain, start):
                    name = phrase[:3]  # "the parcel may not arrive", "the door cannot open"
                elif name in ("by", "from", "more than") and not self._fits(name, phrase, start, -end):
                    name = "aside"
                self.marks[name].append(phrase)
                self.spans.append((start, -end, name))
        self._marked = {at: name for start, end, name in self.spans for at in range(start, end)}
        self.tokens = [(token.start(), token[0]) for token in _TOKEN.finditer(self.plain)]
        denials = {at for pattern in (*_DENIALS, _DENIALS_AFTER) for match in pattern.finditer(self.plain)
                   for at in range(*match.span())}
        #: Every word. "I", "we" and "our" are the same person.
        self.all_stems = frozenset("i" if token in _AUTHOR else _stem(token) for _, token in self.tokens)
        #: The words with a content of their own, in their order.
        self.words = [
            _Word(_stem(token), start, token) for start, token in self.tokens
            if token[0].isalpha() and token not in _FUNCTION_WORDS and not self._mark_at(start)
            and start not in denials
        ]
        self.stems = frozenset(word.stem for word in self.words)

    def _fits(self, name: str, phrase: str, start: int, end: int) -> bool:
        """ "By 3 May" is a date, and "by 3 percent" is not. "Over two weeks" is a time, and "for over two weeks" a length."""
        if not self.plain.startswith("#", end + 1) or phrase not in ("by", "from", "over"):
            return True
        unit = self.placed[self.plain.count("#", 0, end)].unit
        if phrase == "over":
            return unit not in ("time", "month") or bool(re.search(
                r"\b(?:for|last\w*|t[ao]\w*k\w*|after|well|just|is|was|of|with|needs?|needed) $", self.plain[:start]))
        return unit in ("clock", "date", "day", "decade", "ordinal", "season", "year", "")

    def _after(self, word: _Word) -> str:
        """The word with a content that follows directly."""
        return next((after.stem for after in self.words if after.start == word.end + 1), "")

    def _ahead(self, word: _Word) -> str:
        """The word with a content that stands directly before."""
        return next((before.stem for before in self.words if before.end == word.start - 1), "")

    def _before(self, word: _Word, count: int = 1) -> list[str]:
        """The tokens before a word."""
        return [token for start, token in self.tokens if start < word.start][-count:]

    def _place(self, name: str) -> int:
        """Where the first mark of a kind ends."""
        return next((end for _, end, other in self.spans if other == name), len(self.plain))

    @property
    def all_words(self) -> set[str]:
        return {token for _, token in self.tokens}

    def count(self, stem: str) -> int:
        return sum(("i" if token in _AUTHOR else _stem(token))[:5] == stem[:5] for _, token in self.tokens)

    def _mark_at(self, at: int) -> str:
        return self._marked.get(at, "")

    def _clause_after(self, at: int) -> list[_Word]:
        """The words from a place to the end of its clause."""
        end = next((start for start, token in self.tokens if start >= at and token in _CLAUSE_END), len(self.plain))
        return [word for word in self.words if at <= word.start < end]

    def _clause_before(self, at: int) -> list[_Word]:
        begin = max((start for start, token in self.tokens if start < at and token in _CLAUSE_END), default=-1)
        return [word for word in self.words if begin < word.start < at]

    @cached_property
    def clauses(self) -> list[_Clause]:
        """The clauses, each with its words and whether it denies them. Two denials of different kinds cancel out."""
        cuts = list(_CLAUSE.finditer(self.plain))
        starts = [0, *(match.start() for match in cuts)]
        clauses: list[_Clause] = []
        for start, end, opener in zip(starts, [*starts[1:], len(self.plain)], ["", *(match[0] for match in cuts)]):
            words = [word for word in self.words if start <= word.start < end]
            text = self.plain[start:end]
            denials = [[match for match in pattern.finditer(text)
                        if self._mark_at(start + match.start()) not in _OWN_DENIAL]
                       for pattern in _DENIALS]
            whole = sum(bool(found) for found in denials)
            after = [start + match.start() for match in _DENIALS_AFTER.finditer(text)]
            banned = any(name == "forbidden" and start <= at < end and "not" not in self.plain[at:stop].split()
                         for at, stop, name in self.spans)
            denied_by = {word: self._denied_by(word, words) for word in words if word.stem in _DENYING}
            signs = {}
            for word in words:
                last = max((at for at in after if at < word.start), default=len(self.plain))
                kinds = sum(any(start + match.start() < last for match in found) for found in denials)
                by_word = banned or any(word in denied for other, denied in denied_by.items() if other is not word)
                signs[word] = (kinds + sum(at < word.start for at in after) + by_word) % 2
            places = [start + match.end() for found in denials
                      for match in found if match[0] not in ("none", "neither")]
            focus = [[next((word for word in near if word.stem not in _LIGHT), near[0])]
                     for at in [*places, *(at + 1 for at in after)]
                     if (near := [word for word in words if word.start >= at] or words[-1:])]
            focus = focus or [some
                              for word, denied in denied_by.items()
                              if re.fullmatch("(?:un|in|im)\\w*[ai]ble", word.text) and (
                some := [other for other in denied if signs[other]])]  # "is unavailable to passengers"
            for some in focus:  # "no receipts were missing" denies that they were
                some += [other for other, denied in denied_by.items() if some[0] in denied and signs[other]]
            focus += [[word for word in words if word.start > start + match.end()][:1] + words[-1:]
                      for found in denials for match in found if match[0] in ("none", "neither") and words]
            clause = _Clause(start, end, opener, words, signs, bool(whole), focus)
            said = next((other for other in reversed(clauses) if other.words), None)
            if said and text.startswith("but not "):  # "open on weekdays, but not at weekends"
                clause.inherited = {word: 1 - sign for word, sign in said.signs.items()}
            clauses.append(clause)
        return clauses

    def _denied_by(self, denying: _Word, words: list[_Word]) -> list[_Word]:
        """The words of a clause that are denied by a word such as "refuse", "refusal" or "impossible"."""
        before = [token for start, token in self.tokens if start < denying.start and not _is_adverb(token)][-1:]
        after = next((token for start, token in self.tokens if start > denying.start), "")
        later = [word for word in words if word.start > denying.start]
        if denying.text.removesuffix("s") in _DENYING_NOUNS and not (_AUXILIARY | {"to"}) & {*before}:
            return self._next_words(denying.end) if after in ("of", "to", "on", "for", "from", "against",
                                                              "in") else []
        if before == ["being"]:
            return []
        if {*before} & (_BE | _STATES):
            return words if not later or self.plain[denying.end:later[0].start] != " " or (
                denying.text not in _DENYING_ADJECTIVES) else []
        if denying.text in _DENYING_ADJECTIVES or denying.text.endswith("ed") and (
                not before or before[0] in _FUNCTION_WORDS - _AUXILIARY - _PRONOUNS):
            return [] if later and self.plain[denying.end:later[0].start] == " " else words  # "missing labels"
        return later

    @cached_property
    def denies(self) -> bool:
        return any(clause.denied for clause in self.clauses)

    @cached_property
    def precondition(self) -> bool:
        return any((match := first.search(self.plain)) and second.search(self.plain, match.end())
                   for first, second in _PRECONDITION)

    @cached_property
    def signs(self) -> dict[str, set[int]]:
        """For each word whether it is said (0) or denied (1), or both in two places."""
        found: dict[str, set[int]] = defaultdict(set)
        for clause in self.clauses:
            for word, sign in clause.signs.items():
                found[word.stem].add(sign)
        return found

    @cached_property
    def sides(self) -> dict[int, set[int]]:
        """For each group of opposites the sides that the sentence takes. A denial turns them around."""
        found: dict[int, set[int]] = defaultdict(set)
        for clause in self.clauses:
            for word, sign in clause.signs.items():
                for number, side in _SIDES.get(word.stem, ()):
                    if not sign:
                        found[number].add(side)
                    elif len(_OPPOSITES[number]) == 2:
                        found[number].add(1 - side)
        for start, end, name in self.spans:
            if name in ("forbidden", "can"):
                found[_ALLOW[0]].add(int(name == "forbidden" or self._is_denied(start, end)))
        return found

    def _is_denied(self, start: int, end: int) -> bool:
        """ "No visitor can enter" and "can never enter", but not "can enter at no cost"."""
        begin = next((clause.start for clause in self.clauses if clause.start <= start < clause.end), 0)
        ahead = re.compile(r"\s*")
        return any(self._mark_at(match.start()) not in _OWN_DENIAL for pattern in _DENIALS
                   for match in [*pattern.finditer(self.plain, begin, end),
                                 *filter(None, [pattern.match(self.plain, ahead.match(self.plain, end).end())])])

    def _next_words(self, at: int, back: bool = False) -> list[_Word]:
        """The words that belong together from a place on, or up to it: "the head of the finance team" are three."""
        words, found = {word.start: word for word in self.words}, []
        for start, token in reversed(self.tokens) if back else self.tokens:
            if (start < at) != back:
                continue
            if start in words and not _is_adverb(token):
                found.append(words[start])
            elif token in _CLAUSE_END or token in _FUNCTION_WORDS - _AUXILIARY - _DETERMINERS or (
                    found and token not in ("of", "by") and (back or token not in ("the", "a", "an"))):
                break
        return found[::-1] if back else found

    @cached_property
    def reports(self) -> list[tuple[str, frozenset[str]]]:
        """Who says something: the phrase and the words for the source. "i" stands for the author."""
        found = []
        for match in _REPORTS.finditer(self.plain):
            before = self.plain[:match.start()].split()
            if re.search(r"\b(?:my|our|me|i)\b", match[0]) or before and before[-1] in _AUTHOR:
                found.append((match[0], frozenset("i")))
                continue
            if match[0].startswith(("according", "in ")):
                near = self._next_words(match.end())
            elif match[0] == "told" and before and before[-1] in _BE:  # "was told by Ann"
                by = re.match(r" by ", self.plain[match.end():])
                near = self._next_words(match.end() + 4) if by else []
            else:  # "Ann claims", but not "the claim"
                near = [] if before and before[-1] in _FUNCTION_WORDS - {"have", "has", "had"} else (
                    self._next_words(match.start(), back=True))
                if not near and before and before[-1][-1] in ',"”?!':  # "It is old, said Ann"
                    near = self._next_words(match.end())
            found.append((match[0], frozenset(word.stem for word in near)))
        return found

    @cached_property
    def degrees(self) -> list[tuple[str, str]]:
        """ "Completely" or "partly" with the word after it."""
        return [(token, _stem(after))
                for (_, token), (_, after) in zip(self.tokens, self.tokens[1:]) if token in _DEGREES]

    @cached_property
    def compared(self) -> list[tuple[str, _Word]]:
        """ "Less" and "more" with the word after them."""
        at = {word.start: word for word in self.words}
        return [(token, at[after]) for (_, token), (after, _) in zip(self.tokens, self.tokens[1:])
                if token in _LESS | {"more", "most"} and after in at]

    def _stands_at(self, stem: str) -> str:
        """The "at", "on" or "during" in front of a word: "at the opening"."""
        for word in self.words:
            if _akin(word.stem, [stem]) and (match := _AT.search(self.plain[:word.start])):
                return match[1]
        return ""

    @cached_property
    def rates(self) -> set[str]:
        return {_RATES.get(word, word) for match in _RATE.finditer(self.plain) for word in match.groups() if word}

    @cached_property
    def shares(self) -> list[_Word]:
        """The "pupil" of "18 pounds per pupil"."""
        return [word for word in self.words if self._before(word) == ["per"]]

    @cached_property
    def names(self) -> dict[str, str]:
        """Names, abbreviations, identifiers and code: only their letters and digits, and as they stand."""
        text = self.text
        for figure in self.figures:
            text = text[:figure.start] + " " * (figure.end - figure.start) + text[figure.end:]
        found = {_letters(code): code for code in _CODE.findall(self.text)}
        text = _CODE.sub(lambda match: "`" * len(match[0]), text)
        words = re.findall(r"[^\W\d_]{4,}", text)
        heading = sum(word[0].isupper() for word in words) > 0.6 * len(words) and not re.search(r"[,;.!?]", text)
        for match in re.finditer(r"[^\W_](?:[\w./&-]*[^\W_])?", text):
            word, near = match[0], ("\n" + text)[max(0, match.start() - 9):match.start() + 1]
            word = re.sub(r"^(?:mid|pre|post|early|late)-(?=[A-Z])", "", word)  # "mid-September"
            first = bool(re.search(r"(?:\n|[.!?:]\s)[\s\"“(*_]*$", near))
            if _CITED_YEAR.match(self.text[match.end():].lstrip()) or _TITLE.search(near) or (
                    word.lower() not in _FUNCTION_WORDS and _FULL_NAME.match(text, match.end())):
                first = False  # "Okafor (2021) found", "Dr. Okafor", "Lena Moss said"
            capitals = sum(c.isupper() for c in word) > word[0].isupper()
            if len(word) > 1 and (capitals or _is_identifier(word) or word[0].isupper() and not first and not heading
                                  and word.lower() not in _FUNCTION_WORDS):
                found[_letters(word)] = word
        return found


def _is_identifier(word: str) -> bool:
    """ "auth_token", "CVE-2021-44228", "2.15.0" and "07/01/2018", but not "18-year-old", "mid-1950s" and "e.g"."""
    return bool(re.search(r"\d|_|\w\.\w", word)) and not re.fullmatch(
        r"24/7|\d+[-–]?[a-z%]+(?:-[a-z]+)*|(?:mid|pre|post|early|late)-?\d+s?|(?:[a-z]\.)+[a-z]", word)


# --- which sentences belong together ---------------------------------------------------------------------------------

def _units(text: str) -> list[str]:
    """The sentences of a text, its list items and its table rows, without code."""
    for start, end in reversed(list(iter_code_blocks(text))):
        text = f"{text[:start]}\n\n{text[end:]}"
    text = _HASHTAGS.sub("", _LINK.sub("]", text))
    text = _ISO_DATE.sub(lambda match: f"{int(match[3])} {month_name[int(match[2])]} {match[1]}", text)
    parts = re.split(r"\n\s*\n|\n(?=\s*(?:[-*+|#>]|\d+[.)]\s))", text)
    return [sentence.strip() for part in parts for sentence in split_sentences(_NUMBERING.sub("", part))
            if re.search(r"[^\W_]", sentence)]


def _same_words(sentence: str) -> str:
    sentence = re.sub("[\u2019\u2018\u02bc]", "'", sentence).replace("\u2013", "-")
    return re.sub(r"[\s*_`\"“”.,;:!?()]+", " ", sentence).strip().lower()


#: Two sentences belong together if they share this part of the words of one of them.
_BELONGS = 0.3


def pair_up(before: str, after: str) -> list[tuple[str, str]]:
    """The sentences that belong together. One side can be several sentences, or none if nothing belongs to it."""
    all_old, all_new = _units(before), _units(after)
    same = Counter(map(_same_words, all_old)) & Counter(map(_same_words, all_new))
    old, new = _without(all_old, same), _without(all_new, same)
    old_words, new_words = ([_content(all_old[n]) for n in old], [_content(all_new[m]) for m in new])
    # A word that occurs in few sentences says more about which ones belong together.
    common = Counter(chain(*old_words)) | Counter(chain(*new_words))

    def best(words: frozenset[str], others: list[frozenset[str]]) -> int | None:
        weight = sum(1 / common[word] for word in words)
        scores = [sum(1 / common[word] for word in words & other) for other in others]
        top = max(scores, default=0)
        return scores.index(top) if weight and top >= _BELONGS * weight else None

    links = {(old[n], new[m]) for n, words in enumerate(old_words) if (m := best(words, new_words)) is not None}
    links |= {(old[n], new[m]) for m, words in enumerate(new_words) if (n := best(words, old_words)) is not None}
    links |= _by_place(all_old, all_new, old, new, links)
    links |= {(n, new[m])
              for m, n in _split_off(new, new_words, dict(zip(old, old_words)), {(b, a) for a, b in links})}
    links |= {(old[n], m) for n, m in _split_off(old, old_words, dict(zip(new, new_words)), links)}
    pairs, left_old, left_new = [], set(old), set(new)
    while links:
        some = {min(links)}
        while more := {link for link in links - some if any(link[0] == n or link[1] == m for n, m in some)}:
            some |= more
        links -= some
        olds, news = sorted({n for n, _ in some}), sorted({m for _, m in some})
        left_old -= set(olds)
        left_new -= set(news)
        pairs.append((" ".join(all_old[n] for n in olds), " ".join(all_new[m] for m in news)))
    return pairs + [(all_old[n], "") for n in sorted(left_old)] + [("", all_new[m]) for m in sorted(left_new)]


def _split_off(own: list[int], words: list[frozenset[str]], others: dict[int, frozenset[str]],
               links: set[tuple[int, int]],
               ) -> Iterator[tuple[int, int]]:
    """Sentences that are a part of the one that their neighbour belongs to, with it. They have a word of it that the
    neighbour does not have: "300 forms came in, most of them on paper" became "300 forms came in. Most were paper forms." """
    known = dict(zip(own, words))
    for place, number in enumerate(own):
        if not any(one == number for one, _ in links):
            for near in (number - 1, number + 1):
                whole = [other for one, other in links if one == near]
                if whole and 4 * len({word[:5] for word in words[place]} & {word[:5] for word in others[whole[0]]}
                                     - {word[:5] for word in known[near]}) >= len(words[place]) > 0:
                    yield place, whole[0]
                    break


def _by_place(all_old: list[str], all_new: list[str], old: list[int], new: list[int], links: set[tuple[int, int]],
              ) -> set[tuple[int, int]]:
    """Sentences without a common word at the same place: "We must delve into this." became "We must look at it."

    Only where as many sentences are missing as there are new ones."""
    partner = {-1: -1, len(all_old): len(all_new)} | dict(sorted(links))
    kept = {_same_words(sentence): m for m, sentence in enumerate(all_new)}
    partner |= {n: kept[_same_words(all_old[n])] for n in range(len(all_old)) if n not in old}
    runs: list[list[int]] = []
    for n in old:
        if n not in partner:
            if runs and runs[-1][-1] == n - 1:
                runs[-1].append(n)
            else:
                runs.append([n])
    alone = set(new) - {m for _, m in links}
    found: set[tuple[int, int]] = set()
    for run in runs:
        place = range(partner[run[0] - 1] + 1, partner[run[-1] + 1])
        if len(place) == len(run) and alone >= set(place):
            found |= set(zip(run, place))
    return found


def _without(sentences: list[str], same: Counter[str]) -> list[int]:
    """The places of the sentences that are not the same in both texts."""
    left, same = [], same.copy()
    for n, sentence in enumerate(sentences):
        if same[_same_words(sentence)]:
            same[_same_words(sentence)] -= 1
        else:
            left.append(n)
    return left


def _content(sentence: str) -> frozenset[str]:
    said = Statement(sentence)
    return said.stems | {str(figure.key) for figure in said.figures} | said.names.keys()


# --- one rule for each kind of change --------------------------------------------------------------------------------

def _first(said: Statement, *names: str) -> str:
    return next((said.marks[name][0] for name in names if said.marks.get(name)), "")


def _marks(said: Statement, other: Statement, names: Iterable[str]) -> list[str]:
    """The kinds of marks that only one of two sentences has."""
    return [name for name in names
            if said.marks.get(name) and not other.marks.get(name) and not _in_other_words(name, said, other)]


def _in_other_words(name: str, said: Statement, other: Statement) -> bool:
    """Whether the other sentence says the same as a mark without having one: "is rarely late" and "is late on rare
    occasions", "recommends" and "the recommendation of". A word that stands in both sentences does not count."""
    for phrase in said.marks[name]:
        for word in phrase.split()[:1 if name == "part of" else None]:
            if len(word) > 4 and (_stem(word) in other.all_stems or len(word) > 6 and any(
                    word[:6] == stem[:6] for stem in other.all_stems)):
                return True
    return name in _OTHER_WORDS and _has_new(_OTHER_WORDS[name], other, said)


def _has_new(pattern: re.Pattern[str], said: Statement, other: Statement) -> bool:
    """Whether a sentence has one of some words that the other one does not have."""
    return any(not {_stem(word) for word in match[0].split()} <= other.all_stems
               for match in pattern.finditer(said.plain))


def _changed(kind: str, old: str, new: str) -> Finding:
    return Finding(kind, f'"{old}" became "{new}".')


def _only_in(said: Statement, name: str, kind: str, dropped: bool) -> Finding:
    """A mark that one of the two sentences has and that nothing took the place of."""
    return Finding(kind, f'"{_first(said, name)}" was {"dropped" if dropped else "added"}.')


#: "Neither party may leave without a notice" says that it takes a notice.
_NOT_WITHOUT = re.compile(r"\b(?:not|no|never|nobody|neither|none|nothing|forbidden|prohibited)\b[^.;]*\b(?:without|unless|until)\b")
_TAKES = re.compile(r"\b(?:requir\w+|needs?|needed|necessary|only|must|have to|has to|depends? on|subject to)\b")


def _same_precondition(old: Statement, new: Statement) -> bool:
    """ "Only members may vote" and "you must be a member to vote"."""
    return old.precondition and new.precondition or any(
        _NOT_WITHOUT.search(one.plain) and _TAKES.search(other.plain) for one, other in ((old, new), (new, old)))


def obligations(old: Statement, new: Statement) -> Iterator[Finding]:
    """ "Must" is not "should", and "optional" is neither. """
    if _same_precondition(old, new) or any(one.precondition and _CONDITIONAL.search(other.plain)
                                           for one, other in ((old, new), (new, old))):
        return
    ranks = ("must", "should", "optional", "forbidden")
    lost, gained = _marks(old, new, ranks), _marks(new, old, ranks)
    # "No dog may enter" is a ban as well, and "must not share" can say the same as "must keep". See polarity.
    if 1 in new.sides.get(_ALLOW[0], ()) or "must" in gained:
        lost = [name for name in lost if name != "forbidden"]
    if 1 in old.sides.get(_ALLOW[0], ()) or "must" in lost:
        gained = [name for name in gained if name != "forbidden"]
    free = [_marks(one, other, ("may", "can")) for one, other in ((old, new), (new, old))]
    for one, other in ((old, new), (new, old)):  # "prohibits" and "discourages"
        if 1 in one.sides.get(_ALLOW[0], ()) and _marks(other, one, ("should",)) and not (
                other.sides.get(_ALLOW[0]) or any(one.marks.get(name) for name in ("must", "should", "forbidden"))):
            banned = next((word.text for word in one.words
                           if _ALLOW[0] in {group for group, _ in _SIDES.get(word.stem, ())}), "forbidden")
            yield _changed("obligation_changed",
                           *((banned, _first(new, "should")) if one is old else (_first(old, "should"), banned)))
            return
    for one, other in ((old, new), (new, old)):  # "authorized the parties to do it" and "directed them to do it"
        if one.sides.get(_ALLOW[0]) == {0} and _marks(other, one, ("must",)) and not (
                other.sides.get(_ALLOW[0]) or one.denies or other.denies
                or any(one.marks.get(name) for name in ("must", "should", "forbidden", "only", "can"))):
            allowed = next((word.text for word in one.words if (_ALLOW[0], 0) in _SIDES.get(word.stem, ())), "")
            if allowed:
                yield _changed("obligation_changed", *(
                    (allowed, _first(new, "must")) if one is old else (_first(old, "must"), allowed)))
                return
    if lost and gained:
        yield _changed("obligation_changed", _first(old, *lost), _first(new, *gained))
    elif lost and lost != ["optional"] and (instead := free[1] or _marks(new, old, ("will",))):
        yield _changed("obligation_changed", _first(old, *lost), _first(new, *instead))
    elif gained and gained != ["optional"] and free[0]:
        yield _changed("obligation_changed", _first(old, *free[0]), _first(new, *gained))
    elif not old.denies and (one := _marks(old, new, ("can", "will"))) and (
            other := _marks(new, old, ("can", "will"))):
        yield _changed("obligation_changed", _first(old, *one), _first(new, *other))
    elif {"must", "should"} & {*lost} and not (_is_order(new) or new.denies or "need" in new.all_stems):
        yield Finding("obligation_removed", f'"{_first(old, *lost)}" was dropped.')
    elif {"must", "should"} & {*gained} and not (_is_order(old) or old.denies or "need" in old.all_stems):
        yield Finding("obligation_added", f'"{_first(new, *gained)}" was added.')


def _is_order(said: Statement) -> bool:
    """ "Encrypt the file": an order has no subject before its verb."""
    for clause in said.clauses:
        first = next((token for start, token in said.tokens if clause.start <= start < clause.end
                      and token not in ("please", "then", "and", "always", clause.opener)), "")
        if clause.words and first == clause.words[0].text and not clause.opener.isalpha():  # not "before use"
            near = said.plain[clause.words[0].end:].split()[:3]
            somebody = clause.words[0].stem in _PEOPLE and near[:1] not in (["the"], ["a"], ["an"], ["your"], ["all"])
            if not somebody and not re.search(r"[^s]s$", first) and not _AUXILIARY & {*near}:
                return True  # "press the button", but not "staff report", "pumps start" and "water is boiled"
    return False


_MAY = re.compile(r"\b(?:may|might|could|(?:is|are) (?:considering|exploring|discussing))\b")
_PLAN = re.compile(r"\b(?:(?:intends?|plans?|promised?|decided|agreed|(?:is|are) (?:planning|set)) to|will)\b")
_UNSURE = ("likely", "possible", "unsure", "unlikely")


def certainty(old: Statement, new: Statement) -> Iterator[Finding]:
    for one, other, kind, what in ((old, new, "hedge_removed", "dropped -- claim may be stronger."),
                                   (new, old, "hedge_added", "added -- claim may be weaker.")):
        words = _marks(one, other, (*_UNSURE, "may"))
        if any(other.marks.get(name) and not one.marks.get(name) for name in (*_UNSURE, "may", "can", "should")):
            words = []
        if words or _marks(one, other, ("about",)):
            yield Finding(kind, f'Hedge word "{_first(one, *words, "about")}" was {what}')
    levels = [[name for name in ("likely", "possible", "may") if said.marks.get(name)] for said in (old, new)]
    if len(levels[0]) == 1 == len(levels[1]) and levels[0] != levels[1] and "likely" in levels[0] + levels[1]:
        yield _changed("hedge_changed", _first(old, *levels[0]), _first(new, *levels[1]))
    for one, other in ((old, new), (new, old)):
        if one.marks.get("unlikely") and not (
                other.marks.get("unlikely") or other.denies or _same_limit(old, new)) and (
                word := _first(other, "likely", "possible", "may", "can", "will")):
            pair = (_first(one, "unlikely"), word)
            yield _changed("hedge_changed", *(pair if one is old else pair[::-1]))
            return
    for one, other in ((old, new), (new, old)):
        if (may := _MAY.search(one.plain)) and (plan := _PLAN.search(other.plain)) and not _MAY.search(other.plain) and not (
                _PLAN.search(one.plain)):
            yield _changed("hedge_changed", *((may[0], plan[0]) if one is old else (plan[0], may[0])))
            return
    if (sure := _marks(new, old, ("sure",))) and not _is_order(old):
        yield Finding("certainty_added", f'"{_first(new, *sure)}" was added -- claim may be stronger.')


_AMOUNTS = ("only", "except", "few", "some", "most", "many", "either", "both", "at least", "at most", "more than",
            "less than", "almost", "too", "part of", "all", "any")


def _same_limit(old: Statement, new: Statement) -> bool:
    """ "It is unlikely that more than nine come" and "probably no more than nine come"."""
    return any((one.denies or one.marks.get("unlikely")) and one.marks.get(more) and other.marks.get(most)
               and not other.marks.get("unlikely")
               for one, other in ((old, new), (new, old))
               for more, most in (("more than", "at most"), ("less than", "at least")))


_BEYOND = re.compile(r"\b(?:below|above|under|over|exceed\w*|(?:more|less|greater|lower|higher) than|before|after)\b")
_ANYWAY = re.compile(r"\b(?:all|any\w*|every\w*|each|either|both|whether|whatever|whoever|whichever|even|not|no|independent\w*"
                     r"|always|though|although|despite)\b")


def amounts(old: Statement, new: Statement) -> Iterator[Finding]:
    lost, gained = _marks(old, new, _AMOUNTS), _marks(new, old, _AMOUNTS)
    if {*lost, *gained} == {"either", "both"} and (old.denies != new.denies or all(
            any(word.stem in _DENYING and _NEGATIVE_PREFIX.match(word.text) for word in said.words)
            for said in (old, new))):
        return  # "no damage to either sail" and "both sails were undamaged"
    if _same_limit(old, new):
        return
    if "except" in lost and new.denies and not old.denies or "except" in gained and old.denies and not new.denies:
        return  # "all except those who left" and "everybody who has not left"
    for marks, other in ((lost, new), (gained, old)):
        for name, same in (("only", "only if"), ("less than", "within"), ("at most", "within")):
            if name in marks and (other.marks.get(same) or _same_precondition(old, new)):
                marks.remove(name)
    if any(one.marks.get("except") and other.marks.get("only") for one, other in ((old, new), (new, old))):
        return  # "all but one was sold" and "only one was not sold"
    for first, second, one, other in ((lost, gained, old, new), (gained, lost, new, old)):
        if first == ["only"] and second == ["all"]:
            some, every = ([word.stem for word in said._next_words(said._place(name))]
                           for said, name in ((one, "only"), (other, "all")))
            if {*every} <= {*some[1:]}:
                return  # "it uses only pasteurized eggs" and "all eggs that it uses are pasteurized"
    for one, other in ((old, new), (new, old)):
        if one.marks.get("inclusive") and _BEYOND.search(other.plain) and not (
                re.search(r"\b(?:or|not|no|at (?:least|most)|up to|until|from)\b", other.plain)):
            yield _only_in(one, "inclusive", "amount_changed", one is old)
            return
        if _marks(one, other, ("whatever",)) and not _ANYWAY.search(other.plain):
            yield _only_in(one, "whatever", "condition_removed" if one is old else "condition_added", one is old)
            return
    everybody = {"all", "any", "both"}
    if lost and gained and not everybody >= {*lost, *gained}:
        yield _changed("amount_changed", _first(old, *lost), _first(new, *gained))
    elif missing := [name for name in lost if name not in everybody | {"either"}]:
        yield Finding("amount_removed", f'"{_first(old, *missing)}" was dropped.')
    elif more := [name for name in gained if name not in everybody | {"either", "some", "many"}]:
        yield Finding("amount_added", f'"{_first(new, *more)}" was added.')
    elif gained == ["both"] and any(figure.key == ("", 1) for figure in old.figures):
        yield _changed("amount_changed", "one", "both")
    elif gained in (["all"], ["both"]) and (word := _freed(old, new, gained[0])):
        yield _changed("amount_changed", word, _first(new, gained[0]))
    elif lost in (["all"], ["both"]) and (word := _freed(new, old, lost[0])):
        yield _changed("amount_changed", _first(old, lost[0]), word)
    elif old.marks.get("only") and new.marks.get("only") and _only(old, new):
        yield Finding("amount_changed", '"only" belongs to something else now.')


def degrees(old: Statement, new: Statement) -> Iterator[Finding]:
    """ "Reasonably reliable" became "completely reliable"."""
    before, after = ({stem: (how, _DEGREES[how]) for how, stem in said.degrees} for said in (old, new))
    for stem in before.keys() & after.keys():
        if before[stem][1] != after[stem][1]:
            yield _changed("amount_changed", before[stem][0], after[stem][0])


def scope(old: Statement, new: Statement) -> Iterator[Finding]:
    """ "Open to new members" became "open to members", or the other way round."""
    for one, other, kind, what in ((old, new, "scope_removed", "was dropped"),
                                   (new, old, "scope_added", "was added")):
        definite = _DEFINITE - {"the"} if one.marks.get("only") or one.marks.get("all") else _DEFINITE
        for word, meant in zip(one.words, one.words[1:]):
            if one._after(word) != meant.stem or word.text not in _RESTRICTIVE or _knows(other, word) or (
                    _RATES.get(word.text) in other.rates or one._before(word) + [word.text] == ["no", "new"]
                    or {*one._before(word, 2)} & definite):
                continue
            for same in other.words:
                ahead = [near for near in other.words if near.end == same.start - 1
                         and near.stem != one._ahead(word) and near.text not in _WHOLE]
                if same.stem == meant.stem and not ahead:
                    yield Finding(kind, f'"{word.text}" {what} before "{meant.text}".')
                    return


_AND = re.compile(r",? (?:and|or|as well as|plus) (?=[a-z])")
_AFTER_A_VERB = _ARTICLES | {"at", "into", "up", "out", "back", "down", "over", "it", "them"}


def items(old: Statement, new: Statement) -> Iterator[Finding]:
    """ "The discount covers machinery and spare parts" became "the discount covers machinery"."""
    for one, other, kind, what in ((old, new, "item_removed", "was dropped"), (new, old, "item_added", "was added")):
        if sum(not _knows(one, word) for word in other.words) > 1:
            continue  # What stood there may be said in other words.
        for match in _AND.finditer(one.plain):
            left, right = one._next_words(match.start(), back=True), one._next_words(match.end())
            if not left or not right or re.search(r"\bbetween (?:[\w'-]+ ){1,4}$", one.plain[:match.start() + 1]):
                continue
            if not _knows(other, left[-1]) and _knows(other, right[-1]) and _is_noun(one, right[-1]) and not (
                    left[-1].text.endswith(("ed", "ing")) or _is_spelled(left[-1].text, other)):
                yield Finding(kind, f'"{left[-1].text}" {what} before "{right[-1].text}".')
                return
            if not _knows(other, left[-1]) or any(_knows(other, word) for word in right) or _is_spelled(
                    "".join(word.text for word in right), other):
                continue
            after = next((token for start, token in one.tokens if start > right[-1].start), "")
            verb = {word.text for word in right} & (_STATES | {"others", "rest"}) or (
                after in _AFTER_A_VERB or not _is_noun(one, right[-1]))
            groups = [{group for group, _ in _SIDES.get(word.stem, ())} for word in (left[-1], right[-1])]
            # Not "the doors open and close".
            if not verb and not groups[0] & groups[1] and not (_is_order(one) and len(right) == 1):
                yield Finding(kind, f'"{" ".join(word.text for word in right)}" {what} after "{left[-1].text}".')
                return


def replaced(old: Statement, new: Statement) -> Iterator[Finding]:
    """Something else in a sentence that is the same otherwise: "if the receipt is there" became "if the packaging is there"."""
    first, second = ([(start, token) for start, token in said.tokens if token[0].isalpha() or token == "#"]
                     for said in (old, new))
    same = next((n for n, (one, other) in enumerate(zip(first, second)) if one[1] != other[1]),
                min(len(first), len(second)))
    rest = next((n for n, (one, other) in enumerate(zip(first[same:][::-1], second[same:][::-1]))
                 if one[1] != other[1]),
                min(len(first), len(second)) - same)
    places = [dict(tokens[same:len(tokens) - rest]) for tokens in (first, second)]
    words = [[word for word in said.words if word.start in place] for said, place in zip((old, new), places)]
    if same + rest < 3 or not all(1 <= len(some) <= 3 for some in words) or any(
            _knows(other, word) or _letters(word.text) in said.names
            for said, other, some in ((old, new, words[0]), (new, old, words[1])) for word in some):
        return
    texts = [" ".join(word.text for word in some) for some in words]
    if _alike(*texts) or any(_SYNONYMS.get(one.stem, set()) & _SYNONYMS.get(other.stem, set())
                             for one in words[0] for other in words[1]):
        return
    others = [{*place.values()} - {word.text for word in some} for place, some in zip(places, words)]
    between = others[0] | others[1]
    is_noun = not between - _ARTICLES and all(_is_noun(said, some[-1], some[0])
                                              for said, some in zip((old, new), words))
    is_name = not between and all(len(some) == 1 for some in words) and (
        all("-" in some[0].text for some in words)  # "fixed-price", "cost-plus", "identity check", "address check"
        or all(said._after(some[0]) for said, some in zip((old, new), words)) and any(
            _WHICH.search(some[0].text) or some[0].text in _RESTRICTIVE for some in words))
    opener = next((clause.opener for clause in old.clauses if clause.start <= words[0][0].start < clause.end), "")
    decides = not between - _AUXILIARY and (opener in ("if", "unless", "until", "because") or any(
        name in ("because", "caused by") and end <= words[0][0].start for _, end, name in old.spans))
    if is_noun or is_name or decides:
        yield _changed("term_changed", *texts)


#: Nouns that stand before another one to say which it is: "identity check", "collision coverage".
_WHICH = re.compile(r"(?:[^s]ion|ity|ment|ness|ance|ence|ism|ship|ure|ogy|phy|try)$")


def _is_noun(said: Statement, word: _Word, first: _Word | None = None) -> bool:
    """Whether a word stands where a noun stands: "the cache is", "of instructors", but not "to use" and "is robust"."""
    before = said._before(first or word)
    after = next((token for start, token in said.tokens if start > word.start), "")
    verb = after in _DID or after.endswith("ed") and {*before} & _ARTICLES  # "the restore took", "the pump failed"
    return bool(verb or not said._after(word)) and after not in _ARTICLES and not word.text.endswith("ed") and (
        word.text not in _FORMS or bool({*before} & _ARTICLES)) and not (
        {*before} & (_AUXILIARY | _PRONOUNS | {"to", "not"}) or any(map(_is_adverb, before)))


_DID = frozenset("became began broke brought built came chose drew drove fell found gave grew held kept led lost made met paid"
                 " ran rang rose sent showed sold spent stood stopped took told went won wrote".split())


def _is_spelled(text: str, said: Statement) -> bool:
    """Whether a sentence has a word in another spelling: "ex smoker" and "ex-smoker", "Jamacia" and "Jamaica"."""
    return _letters(text) in _letters(said.plain) or any(_alike(text, word.text) for word in said.words)


def _alike(first: str, second: str) -> bool:
    """Two spellings of one word: "gaurd" and "guard", "labour" and "labor"."""
    return SequenceMatcher(None, first, second).ratio() >= 0.75


def _only(old: Statement, new: Statement) -> bool:
    """ "Only the auditor reads the report" and "the auditor reads only the report"."""
    for one, other in ((old, new), (new, old)):
        (start, end), (at, stop) = (next((a, b) for a, b, name in said.spans if name == "only")
                                    for said in (one, other))
        if not one._clause_before(start) and other._clause_after(stop):  # "for the northern office only"
            return bool({word.stem for word in one._clause_after(end)[:1]}
                        & {word.stem for word in other.words if word.start < at})
    return False


_WHOLE = frozenset("total whole entire complete full".split())


def _freed(old: Statement, new: Statement, mark: str) -> str:
    """ "New customers" became "all customers": the word that went away."""
    end = next(end for _, end, name in new.spans if name == mark)
    meant = {word.stem for word in new._next_words(end)}
    for first, second in zip(old.words, old.words[1:]):
        if second.stem in meant and first.stem not in new.all_stems and first.text not in _WHOLE and (
                old.plain[first.end:second.start] in (" ", "-") and not second.text.endswith(("ly", "ing", "ed"))):
            return first.text
    return ""


_CONDITIONS = ("only if", "even if", "unless", "if", "until")
_NO_CONDITION = frozenset(map(_stem,
                              "wish need necessary possible want like applicable appropriate require delay doubt fail"
                                     " exception".split()))
#: "Gardens that use city water", but not "said that".
_RELATIVE = re.compile(r"(?<=[a-z] )(?:who|whose|which|that)\b")
#: "When the alarm rang", also without an ending that says so.
_PAST = frozenset("was were had did began broke came fell left rang took went".split())


def conditions(old: Statement, new: Statement) -> Iterator[Finding]:
    for one, other, kind, what in ((old, new, "condition_removed", "was dropped"),
                                   (new, old, "condition_added", "was added")):
        if _APPROVAL.search(one.plain) and not _APPROVED.search(other.plain):
            yield Finding(kind, f'"{_APPROVAL.search(one.plain)[0]}" {what}.')
            return
        without = [(match.start(), match.end(), "without") for match in re.finditer(r"\bwithout\b", one.plain)]
        which = [(match.start(), match.end(), "which") for match in _RELATIVE.finditer(one.plain) if any(
            word.end == match.start() - 1 and _knows(other, word) and not word.text.endswith("ed")
            and word.text not in _FORMS
            for word in one.words)]
        # "May enter after the air has been tested", but not "after the storm, the road was closed".
        times = ("before", "after") if any(one.marks.get(mark)
                                           for mark in ("can", "must", "should", "forbidden")) else ()
        for start, end, name in [*one.spans, *without, *which]:
            if name not in (*_CONDITIONS, *times, "without", "which") or name != "which" and any(
                    other.marks.get(mark)
                    for mark in (*_CONDITIONS, *(("before", "after", "then", "ahead") if times else ()))):
                continue
            if name == "without" and _has_new(_OTHER_WORDS[name], other, one) or (
                    name != "which" and _same_precondition(old, new)):
                continue  # "without a charge" and "free", "only after six months" and "six months are a prerequisite"
            clause = [word for word in one._clause_after(end) if word.stem not in _NO_CONDITION]
            if name == "which" and len(clause) < 2:
                continue  # "who are at least 40"
            known = other.all_stems | {_NEGATIVE_PREFIX.sub("", stem) for stem in other.all_stems}  # "uninterrupted"
            if sum(_akin(word.stem, known) or _knows(other, word) for word in clause) < len(clause) / 2:
                phrase = one.plain[start:clause[-1].end]
                if not _is_past(phrase.split()):
                    yield Finding(kind, f'The condition "{phrase}" {what}.')
    if not old.denies and not new.denies:
        first, second = ({"and", "or"} & {token for at, token in said.tokens if not said._mark_at(at)}
                         for said in (old, new))
        if len(first) == 1 == len(second) and first != second:
            yield _changed("condition_changed", *first, *second)
            return
    before, after = (next((name for name in (*_CONDITIONS, "before") if said.marks.get(name)), "")
                     for said in (old, new))
    clauses = [[word for start, end, name in said.spans if name == mark for word in said._clause_after(end)[:9]
                if word.stem not in _NO_CONDITION] for said, mark in ((old, before), (new, after))]
    if min(map(len, clauses)) > 0 and sum(map(len, clauses)) > 3 and not (
            any(_knows(new, word) for word in clauses[0]) or any(_knows(old, word) for word in clauses[1])):
        yield _changed("condition_changed", *(" ".join(word.text for word in clause) for clause in clauses))
        return
    for one, other in ((old, new), (new, old)):
        if one.marks.get("only if") and not other.precondition and not _EXCLUSIVE.search(other.plain) and not any(
                other.marks.get(mark)
                for mark in ("only if", "if", "even if", "before", "only", "must", "unless", "until", "forbidden")):
            yield _only_in(one, "only if", "condition_changed", one is old)
            return
    if {before, after} == {"only if", "if"}:
        plain = old if before == "if" else new
        if plain.marks["if"] == ["once"] or plain.marks.get("must"):
            return  # "once it is paid" and "only after it is paid", "must be paid if it is to be sent"
    if {before, after} in ({"only if", "if"}, {"even if", "if"}, {"only if", "even if"}, {"if", "before"}):
        yield _changed("condition_changed", _first(old, before), _first(new, after))


def _is_past(words: list[str]) -> bool:
    """ "When the alarm rang" says when it was and is no condition, but "once they have passed" is one."""
    return words[0] in ("when", "once", "until", "before", "after") and any(
        word in _PAST or word.endswith("ed") for word in words) and not {"has", "have", "is", "are"} & {*words}


def _knows(said: Statement, word: _Word) -> bool:
    """Whether a sentence has a word, a relative of it, or one that this module knows to mean the same."""
    sides = _SIDES.get(word.stem, ())
    return _akin(word.stem, said.all_stems) or _same_people([word.stem], said.all_stems) or any(
        side in _SIDES.get(other.stem, ()) for side in sides for other in said.words)


_RELATED = re.compile("age?|er|or|ment|al|ful|ness|ity|y|th|ur|iv|anc|enc|abl")


def _akin(stem: str, stems: Iterable[str]) -> bool:
    """The word itself or a relative of it: "believe" and "belief", "leak" and "leakage"."""
    return any(stem[:5] == other[:5] or min(len(stem), len(other)) == 4 and _RELATED.fullmatch(
        max(stem, other, key=len).removeprefix(min(stem, other, key=len))) for other in stems)


def polarity(old: Statement, new: Statement) -> Iterator[Finding]:
    """A statement that became its opposite, with or without a "not"."""
    if not _same_precondition(old, new) and not _same_limit(old, new) and not (
            old.marks.get("unlikely") and new.marks.get("unlikely")):
        for one, other in ((old, new), (new, old)):
            for clause in one.clauses:
                if clause.opener == "unless" and other.marks.get("unless"):
                    continue  # "except when"
                if clause.opener != "unless" and _has_new(_OTHER_DENIALS, other, one) or any(
                        sign and _is_prefixed(word.stem, other) for word, sign in clause.signs.items()):
                    continue  # "no damage to the panel" and "the panel is undamaged"
                verdicts = {word: _agrees(word.stem, sign, other) for word, sign in clause.signs.items() if sign}
                turned = [word.text for word, same in verdicts.items() if same is False]
                same = sum(same is True for same in verdicts.values()) + sum(
                    _agrees(word.stem, sign, other, only_opposites=True) is True
                    for word, sign in clause.inherited.items())
                told = [False in said and True not in said
                        for said in ([verdicts.get(word) for word in some] for some in clause.focus)]
                if any(sign and _agrees(word.stem, sign, other, only_opposites=True)
                       for word, sign in clause.signs.items() if word.text.endswith("ed")
                       or word.text in _FORMS):
                    continue  # "did not change" and "stayed the same"
                if len(turned) > same and any(told):
                    scope = " ".join(turned)
                    yield _lost_negation(scope) if one is old else _new_negation(scope)
                    return
    for key in old.sides.keys() & new.sides.keys():
        if not old.sides[key] & new.sides[key] and bool(old.marks.get("until")) == bool(new.marks.get("until")):  # not "open until eight"
            first, second = ([word for word in said.words if any(g == key for g, _ in _SIDES.get(word.stem, ()))]
                             or [_Word("", start, said.plain[start:end]) for start, end, name in said.spans
                                 if name in ("forbidden", "can")] for said in (old, new))
            if first[0].stem != second[0].stem and not (
                    (first[0].stem in _CONVERSES or " than " in old.plain)
                    and _converse(old, first[0], new, second[0])
                    or _is_said_elsewhere(old, first[0].stem, new, second[0].stem)
                    or _akin(first[0].stem, [second[0].stem]) and (
                        _has_new(_OTHER_DENIALS, old, new) or _has_new(_OTHER_DENIALS, new, old))):
                yield _changed("opposite", first[0].text, second[0].text)
                return
    if (pair := _other_beginning(old, new)) and not _WHETHER.search(f"{old.plain} {new.plain}") and not any(
            one.marks.get("except") and other.marks.get("only") for one, other in ((old, new), (new, old))):
        yield _changed("opposite", *pair)
    more = [{word.stem: (how, word) for how, word in said.compared} for said in (old, new)]
    for stem in more[0].keys() & more[1].keys():
        (first, one), (second, other) = more[0][stem], more[1][stem]
        if (first in _LESS) != (second in _LESS) and not _converse(old, one, new, other):
            yield _changed("opposite", f"{first} {one.text}", f"{second} {other.text}")


_WHETHER = re.compile(r"\b(?:whether|regardless)\b")
_LESS = frozenset(["less", "least", "fewer", "fewest"])


def _agrees(stem: str, sign: int, other: Statement, only_opposites: bool = False) -> bool | None:
    """Whether another sentence says a word in the same sense, None if it does not speak of it."""
    if not only_opposites and (same := next((word for word in other.signs if _akin(word, [stem])), "")):
        return sign in other.signs[same]
    for number, side in _SIDES.get(stem, ()):
        if number in other.sides and (len(_OPPOSITES[number]) == 2 or sign):  # "not common" and "rare"
            return bool(other.sides[number] - {side} if sign else side in other.sides[number])
    return None


def _is_prefixed(stem: str, other: Statement) -> bool:
    """Whether another sentence has the word with a beginning that denies it: "met" and "unmet"."""
    return any(0 in signs and word != stem and _NEGATIVE_PREFIX.sub("", word)[:5] == stem[:5]
               for word, signs in other.signs.items() if _NEGATIVE_PREFIX.match(word))


def _converse(old: Statement, first: _Word, new: Statement, second: _Word) -> bool:
    """ "The museum bought the map from a collector" and "a collector sold the map to the museum"."""
    before, after, left, right = ({word.stem for word in words} for words in (
        [word for word in old.words if word.start < first.start],
        [word for word in old.words if word.start > first.start],
        [word for word in new.words if word.start < second.start],
        [word for word in new.words if word.start > second.start]))
    return bool(before & right - left or after & left - right)


def _other_beginning(old: Statement, new: Statement) -> tuple[str, str] | None:
    """Two words that differ only in a beginning that turns their meaning: "legal", "illegal"; "hyper-", "hypo-"."""
    lost = [word for word in old.words if word.stem not in new.all_stems]
    gained = [word for word in new.words if word.stem not in old.all_stems]
    for first in lost:
        for second in gained:
            a, b = first.stem, second.stem
            if not old.signs[a] & new.signs[b] or any(
                    len(old.sides[number]) > 1 and old.sides[number] == new.sides.get(number)
                    for number, _ in _SIDES.get(a, ())):
                continue  # "is not usual" and "is unusual", or both sentences have both words
            if a == _NEGATIVE_PREFIX.sub("", b) or b == _NEGATIVE_PREFIX.sub("", a):
                if _is_said_elsewhere(old, a, new, b):
                    continue
                return first.text, second.text
            for one, other in _PREFIXES:
                for x, y in ((one, other), (other, one)):
                    if a.startswith(x) and b.startswith(y) and a[len(x):] == b[len(y):]:
                        return first.text, second.text
    return None


def _is_said_elsewhere(old: Statement, first: str, new: Statement, second: str) -> bool:
    """ "It prevented them from entering the first hall, and the second was accessible": "They could enter the second hall, and
    the first was inaccessible"."""
    if second == _NEGATIVE_PREFIX.sub("", first):
        old, first, new, second = new, second, old, first
    return first == _NEGATIVE_PREFIX.sub("", second) != second and not old.denies and (
        _has_new(_OTHER_DENIALS, old, new))


def _lost_negation(scope: str) -> Finding:
    return Finding("negation_removed", f'The negation of "{scope}" was dropped -- the revision may assert the '
                                       "opposite of the original.")


def _new_negation(scope: str) -> Finding:
    return Finding("negation_added", f'A negation of "{scope}" was added -- the revision may deny something the '
                                     "original asserted.")


def reports(old: Statement, new: Statement) -> Iterator[Finding]:
    """Who says it, and whether it is somebody's statement at all."""
    if (cited := _CITATION.search(old.text)) and not _CITATION.search(new.text) and not (
            new.names.keys() & {_letters(word) for word in re.findall(r"[^\W\d_]+", cited[0])}):
        yield Finding("attribution_removed", f'The citation "{cited[0]}" was dropped.')
        return
    before, after = ([(phrase, who) for phrase, who in said.reports if who] for said in (old, new))
    if not new.reports:
        for phrase, who in before:
            if not any(_akin(word, new.all_stems) for word in who):
                yield Finding("attribution_removed", f'Attribution phrase "{phrase}" was dropped.')
                return
    elif before and after and not any(_same_source(one, other, old, new) for _, one in before for _, other in after):
        (phrase, first), (_, second) = before[0], after[0]
        # Not "Lee found" and "Lee's study".
        if (first | second) & _PEOPLE.keys() or not first & new.all_stems and not second & old.all_stems:
            yield Finding("attribution_changed", f'"{phrase}" has another source now.')
    else:
        for phrase, who in after:
            if any(_same_source(one, who, old, new) for _, one in before):
                continue
            who = who & _PEOPLE.keys() or who
            # Not "the inquiry found" and "according to the inquiry".
            if not (who <= _PEOPLE.keys() and _same_people(who, old.all_stems - who)) and all(
                    new.count(word) > old.count(word) for word in who):
                yield Finding("attribution_added", f'Attribution phrase "{phrase}" was added.')
                return


def _same_source(first: frozenset[str], second: frozenset[str], old: Statement, new: Statement) -> bool:
    """ "The clerk" and "the clerk's note", but not "the council's clerk" and "the council's mayor", "Lee" and "Lee's son"."""
    people = [who & _PEOPLE.keys() for who in (first, second)]
    if all(people):
        return _same_people(*people)
    return bool(first & second) and all(
        _akin(word, said.all_stems) for some, said in zip(people, (new, old)) for word in some)


def _same_people(first: Iterable[str], second: Iterable[str]) -> bool:
    groups = [{group for word in words for group in _PEOPLE.get(word, ())} for words in (first, second)]
    return bool(groups[0] & groups[1])


_AFTER_I = re.compile(rf"\bi (?:(?:{'|'.join(sorted(_AUXILIARY))}) )*$")


def people(old: Statement, new: Statement) -> Iterator[Finding]:
    """Somebody else does it, says it or gets it."""
    lost, gained = ([word for word in one.words if word.stem in _PEOPLE and not word.text.endswith("ed") and not (
                        _akin(word.stem, other.all_stems) or _same_people([word.stem], other.stems))]
                    for one, other in ((old, new), (new, old)))
    if lost and gained:
        kinds = [{word.stem for word in words} for words in (lost, gained)]
        if not any(one <= _ANYBODY and not other & _NOT_ANYBODY for one, other in (kinds, kinds[::-1])):
            yield _changed("people_changed", lost[0].text, gained[0].text)
    for one in old.words:
        for other in new.words:
            if one.text.endswith("ed") or other.text.endswith("ed") or not _same_people([one.stem], [other.stem]):
                continue
            ahead = [[word for word in said.words if word.end == who.start - 1]
                     for said, who in ((old, one), (new, other))]
            for first, second in zip(*ahead):  # "the transport committee" and "the finance committee"
                same = _knows(new, first) or _knows(old, second) or _alike(first.text, second.text) or (
                    first.text.endswith(second.text) or second.text.endswith(first.text))
                if not same and not {first.text, second.text} & _RESTRICTIVE and not (
                        _is_described(first) or _is_described(second)
                        or {_letters(first.text), _letters(second.text)} & {*old.names, *new.names}):
                    yield _changed("people_changed", f"{first.text} {one.text}", f"{second.text} {other.text}")
                    return
    for one, other in ((old, new), (new, old)):
        if one is new and "i" in old.all_stems:
            continue  # "our team tested the valves"
        for word in one.words:
            if _AFTER_I.search(one.plain[:word.start]):  # "I tested the valves"
                someone = [near for same in other.words if same.text == word.text
                           for near in other._clause_before(same.start)[-1:]]
                if someone and someone[0].stem not in one.all_stems:
                    yield _changed("people_changed", *(("I", someone[0].text) if one is old else (someone[0].text, "I")))
                    return


def _is_described(word: _Word) -> bool:
    """ "Experienced workers" and "helpful staff" say how they are, "mill workers" and "kitchen staff" which ones."""
    return word.text in _FORMS or bool(
        re.search(r"(?:ed|ful|ous|ive|able|ible|less|ent|ant|al|ic|ary|ish)$", word.text))


def doers(old: Statement, new: Statement) -> Iterator[Finding]:
    """Another one of those who are named does it: "the board wrote it for the mayor", "the mayor wrote it for the board"."""
    for word in old.words:
        for same in new.words:
            if same.stem == word.stem and old.count(word.stem) == 1 == new.count(word.stem):
                first, second = ([one.stem for one in _doer(said, verb)] for said, verb in ((old, word), (new, same)))
                if not first or not second or not {*first} <= new.all_stems or not {*second} <= old.all_stems:
                    continue
                if not {*first} & {*second} and first[-1] in _PEOPLE and second[-1] in _PEOPLE or (
                        first[-1] == second[-1] and {*first} - {*second} and {*second} - {*first}):
                    yield _changed("people_changed", " ".join(one.text for one in _doer(old, word)),
                                   " ".join(one.text for one in _doer(new, same)))
                    return


def _agents(said: Statement, verb: _Word) -> list[_Word]:
    """Who does it in "was written by two students", but not "by 5 percent"."""
    if not (verb.text.endswith("ed") or verb.text in _FORMS) or not (by := _BY.match(said.plain, verb.end)):
        return []
    agents = said._next_words(by.end())
    return agents if not said.plain.startswith("#", by.end()) or agents and agents[0].stem in _PEOPLE else []


def _doer(said: Statement, verb: _Word) -> list[_Word]:
    """Who does it: "The finance team approved" and "was approved by the finance team"."""
    if not _roles(said, verb):
        return []
    if agents := _agents(said, verb):
        return agents
    before = [token for start, token in said.tokens if start < verb.start and not _is_adverb(token)][-2:]
    return [] if (_BE | _STATES) & {*before} else said._next_words(verb.start, back=True)


_ORDER = {"before": 0, "after": 1, "then": 0}
_CAUSE = {"causes": 0, "caused by": 1, "because": 1, "so": 0}


_Sides = tuple[str, frozenset[str], frozenset[str]]


def _sided(said: Statement, table: dict[str, int], with_verbs: bool = False) -> list[_Sides]:
    """For each phrase what comes first (or causes) and what comes second (or is caused)."""
    found = []
    ends = [at for at, token in said.tokens if token in ".;!?"]
    verb = _effect(said) if with_verbs and not any(name in table for _, _, name in said.spans) else ""
    at = re.search(rf"\b{verb}\b", said.plain) if verb else None
    for start, end, name in [*said.spans, *([(*at.span(), "causes")] if at else [])]:
        name = "after" if said.plain[start:end] == "once" and "after" in table else name
        if name in table:
            others = [at for at, _, other in said.spans if other in table]
            stop = min((at for at in [*others, *ends] if at >= end), default=len(said.plain))
            begin = max((at for at in ends if at < start and name != "then"), default=-1)
            left = frozenset(word.stem
                             for word in said.words if begin < word.start < start and not _is_adverb(word.text))
            right = frozenset(word.stem for word in said.words if end <= word.start < stop)
            # "It opened in May and closed the following month."
            if name == "then" and not right and (cut := said.plain.rfind(" and ", 0, start)) >= 0:
                left = frozenset(word.stem for word in said.words if word.start < cut)
                right = frozenset(word.stem for word in said.words if cut < word.start < start)
            if not left:  # "After the merger, prices rose."
                clause = frozenset(word.stem for word in said._clause_after(end))
                left, right = right - clause, clause
            if left and right:
                found.append((said.plain[start:end], *((right, left) if table[name] else (left, right))))
    return found


def _turned(old: Statement, new: Statement, table: dict[str, int], with_verbs: bool = False) -> str | None:
    """The phrase whose two sides were swapped, "" if none was, and None if only one sentence or none has a phrase."""
    before, after = _sided(old, table, with_verbs), _sided(new, table, with_verbs)
    if not before or not after:
        return None
    for _, a, b in before:
        kept = [(len(a & c - d) + len(b & d - c) - len(a & d - c) - len(b & c - d), phrase) for phrase, c, d in after]
        if max(kept)[0] < 0 and (len(before) == len(after) or any(a & d - c and b & c - d for _, c, d in after)):
            return min(kept)[1]
    return ""


_TIMES = {"before": 0, "ahead": 0, "by": 0, "until": 0, "after": 1, "then": 1, "since": 1, "from": 1, "within": 2}


_DEADLINE = re.compile(r"\b(?:deadline|due|latest|last day|expir\w+|time limit)\b")


def order(old: Statement, new: Statement) -> Iterator[Finding]:
    phrase = _turned(old, new, _ORDER)
    if phrase:
        yield Finding("order_changed", f'What comes first was swapped at "{phrase}".')
    if phrase is not None:
        return
    names = [{name for name in _TIMES if said.marks.get(name)} for said in (old, new)]
    times = [{_TIMES[name] for name in some} for some in names]
    if any("by" in one and "within" in other for one, other in (names, names[::-1])) or any(
            "within" in one and "after" in other and _DEADLINE.search(said.plain) for one, other, said in (
                (*names, new), (*names[::-1], old))):
        return  # "no later than two days after it" and "within two days of it"
    if all(times) and not times[0] & times[1] and old.denies == new.denies:
        yield _changed("order_changed", _first(old, *_TIMES), _first(new, *_TIMES))
        return
    for one, other in ((old, new), (new, old)):
        for start, end, name in one.spans:
            if name in ("before", "after") and (what := one._next_words(end)) and (
                    at := other._stands_at(what[-1].stem) or other._stands_at(what[0].stem)):
                words = (one.plain[start:end], at) if one is old else (at, one.plain[start:end])
                yield _changed("order_changed", *words)
                return


_SOLE = re.compile(r"\b(?:entire(?:ly)?|whole|wholly|sole(?:ly)?|the (?:only|main|primary|single)|alone)\b")


def causes(old: Statement, new: Statement) -> Iterator[Finding]:
    phrase = _turned(old, new, _CAUSE)
    if phrase:
        yield Finding("cause_changed", f'Cause and effect were swapped at "{phrase}".')
        return
    if phrase is None and _turned(old, new, _CAUSE, with_verbs=True):
        yield Finding("cause_changed", "Cause and effect were swapped.")
        return
    if len(before := _sided(old, _CAUSE)) == 1 == len(after := _sided(new, _CAUSE)):
        reasons = [[word for word in said.words if word.stem in side[0][1]]
                   for said, side in ((old, before), (new, after))]
        if min(map(len, reasons)) > 1 and all(4 * sum(_knows(other, word) for word in reason) <= len(reason)
                                              for other, reason in ((new, reasons[0]), (old, reasons[1]))):
            yield _changed("cause_changed", *(" ".join(word.text for word in reason) for reason in reasons))
            return
    sources = [[said._next_words(start, back=True) for start, _, name in said.spans if name == "causes"]
               for said in (old, new)]
    if len(sources[0]) == 1 == len(sources[1]) and all(sources[0] + sources[1]):
        first, second = ({word.stem for word in one[0]} for one in sources)
        if not first & second and (first <= new.all_stems and second <= old.all_stems
                                   or len(first) + len(second) > 2 and not any(
                _knows(other, word) for other, one in ((new, sources[0]), (old, sources[1])) for word in one[0])):
            yield _changed("cause_changed", *(" ".join(word.text for word in one[0]) for one in sources))
            return
    if phrase is not None:
        return
    if _marks(old, new, ("adds to",)) and (whole := _SOLE.search(new.plain)) and not _SOLE.search(old.plain):
        yield Finding("causal_escalation", f'"{_first(old, "adds to")}" was dropped and "{whole[0]}" was added.')
        return
    links = (*_CAUSE, "linked", "adds to")
    for one, other in ((old, new), (new, old)):
        if one.marks.get("unlinked") and not (other.marks.get("unlinked") or other.denies) and _first(other, *links):
            yield _changed("cause_changed", _first(old, "unlinked", *links), _first(new, "unlinked", *links))
            return
    strong = _first(new, *_marks(new, old, ("causes", "caused by", "because")))
    if re.match("trigger|prompt|spark", strong) and _marks(old, new, ("if",)):
        return  # "once it is accepted, it has to be paid"
    weak = "" if any(old.marks.get(name) for name in ("causes", "caused by", "because")) else (
        _first(old, *_marks(old, new, ("linked", "adds to", "after"))))
    if not strong and _marks(old, new, ("linked",)) and not _effect(old) and not any(
            new.marks.get(name) for name in _UNSURE):
        strong = _effect(new)  # "is associated with less fatigue" and "reduced fatigue"
    known = _has_new(_CAUSAL, old, new) or _effect(old) not in ("", *new.all_words) or (
        not _marks(new, old, ("causes",)) and _has_new(_AGAINST, old, new))
    if strong and (weak or not known):
        if not re.search(r"\bcaus\w+ (?:no|nothing|neither)\b", new.plain):
            what = f'"{weak}" became' if weak else "Causal language"
            yield Finding("causal_escalation", f'{what} "{strong}"{"" if weak else " was added"}.')
    elif before := _sided(old, _CAUSE):
        instead = _first(new, *_marks(new, old, ("linked", "adds to", "though", "after", "before")))
        if instead and instead != "having" and not any(new.marks.get(name)
                                                       for name in ("causes", "caused by", "because")):
            yield _changed("cause_changed", before[0][0], instead)


def _effect(said: Statement) -> str:
    """A verb that says what something does to something else: "the strike raised prices", but not "prices increased"."""
    tokens = [token for _, token in said.tokens]
    for before, token, after in zip(["", *tokens], tokens, tokens[1:]):
        if not token.endswith(("s", "ed", "ing", "ought")) and not (before in _BEFORE_A_VERB or before.endswith("s")):
            continue  # "lower costs"
        if not _CHANGES.fullmatch(token) or before in _BE or not after[0].isalpha() or _is_adverb(after):
            continue
        if before in _DETERMINERS and (before != "to" or token.endswith(("ed", "ing"))):
            continue  # "the raised prices"
        if after not in _FUNCTION_WORDS or after in ("the", "a", "an", "this", "these", "its", "their", "his", "her",
                                                     "our"):
            return token
    return ""


def swapped(old: Statement, new: Statement) -> Iterator[Finding]:
    """ "Benefits outweigh costs" and "costs outweigh benefits" have the same words."""
    counts = [Counter(word.stem for word in said.words) for said in (old, new)]
    once = {stem for stem, n in counts[0].items() if n == 1 == counts[1][stem]}
    twins = {word.stem: word for word in new.words}
    less = [bool({"less", "fewer"} & {token for _, token in said.tokens}) for said in (old, new)]
    for word in old.words:
        if word.stem not in once or less[0] != less[1] or (
                old._after(word) and old._after(word) == new._after(twins[word.stem])):  # "subsidized lunches"
            continue
        roles = [_roles(old, word), _roles(new, twins[word.stem])]
        if all(roles):
            (a, b), (c, d) = ([side & once for side in role] for role in roles)
            if (a - c) & (d - b) and (b - d) & (c - a):
                yield Finding("sides_swapped", f'Who does what to whom was swapped at "{word.text}".')
                return
    for pivot in ("than", "to"):
        sides = [_split_at(said, pivot) or _split_at(said, "to") for said in (old, new)]
        if all(sides) and sides[0][2] == sides[1][2]:
            (a, b, _), (c, d, _) = sides
            if (a - c) & d and (b - d) & c:
                yield Finding("sides_swapped", f'What stands before and after "{pivot}" was swapped.')
                return
    yield from _exchanged(old, new)


def _roles(said: Statement, word: _Word) -> tuple[set[str], set[str]] | None:
    """Who does it and to whom: the words before and after a verb, or the other way round in "was approved by"."""
    before = [token for start, token in said.tokens if start < word.start and not _is_adverb(token)][-2:]
    after = next((token for start, token in said.tokens if start > word.start and not _is_adverb(token)), "")
    if not before or before[-1] in _DETERMINERS or after == "of" or after in _BE or _NOUN.fullmatch(word.text):
        return None  # a noun, or "the cards printed here are ..."
    if not (word.text.endswith("ed") or word.text in _FORMS
            or re.search("[^s]s$", before[-1]) and not word.text.endswith("s")
            or word.text.endswith("s") and (after in _ARTICLES or _stem(after) in said.stems)):
        return None
    left, right = said._clause_before(word.start), said._clause_after(word.end)
    if word.text.endswith("ed") and after in ("at", "in", "on", "from", "for", "with") and not (
            _BE | _STATES) & {*before} and any(
            other.text.endswith("ed") or other.text in _FORMS for other in right[1:]):
        return None  # "the milk collected at the farm amounted to 50 litres"
    if tool := re.search(r"\b(?:with|through|via|using)\b", said.plain[word.end:]):
        right = [other for other in right if other.start < word.end + tool.start()]
    if _agents(said, word) or (_BE | _STATES) & {*before}:
        by = said.plain.find(" by ", word.end)
        agents = [other for other in right if 0 <= by < other.start]
        return {other.stem for other in agents}, {other.stem for other in left}
    if after in ("at", "in", "during", "near"):  # "measurements resume at the observatory"
        right = []
    return {other.stem for other in left}, {other.stem for other in right}


def _split_at(said: Statement, pivot: str) -> tuple[frozenset[str], frozenset[str], str] | None:
    places = [n for n, (_, token) in enumerate(said.tokens) if token == pivot]
    if len(places) != 1:
        return None
    start = said.tokens[places[0]][0]
    if said.plain[start + len(pivot):].lstrip().startswith("#"):
        return None  # "more than 50 people"
    left, right = (frozenset(word.stem for word in words) for words in (
        said._clause_before(start), said._clause_after(start + len(pivot))))
    words = said.plain[:start].split()
    if pivot == "to":
        return (left, right, "more") if "prefer" in left else None
    how = next((word for word in reversed(words[-6:]) if word in ("more", "less", "fewer") or word.endswith("er")),
               "")
    how = next((word for word in reversed(words) if word in ("more", "better", "worse", "less")),
               "") if not how else how
    return left, right, {"better": "more", "greater": "more", "further": "more", "fewer": "less"}.get(how, how)


def _exchanged(old: Statement, new: Statement) -> Iterator[Finding]:
    """Two figures or names that changed places: "12 clinics and 40 schools", "40 clinics and 12 schools"."""
    known = old.names.keys() | new.names.keys()
    first, second = _bound(old, known), _bound(new, known)
    both = [value for value in first if value in second]
    for n, one in enumerate(both):
        for other in both[n + 1:]:
            a, b, c, d = first[one][1], first[other][1], second[one][1], second[other][1]
            if c & b - a and d & a - b:
                yield Finding("sides_swapped", f'"{second[one][0]}" and "{second[other][0]}" changed places.')
                return


def _bound(said: Statement, names: Iterable[str]) -> dict[object, tuple[str, set[str]]]:
    """Each figure and each name with the words before it."""
    figures = iter(said.placed)
    values = []
    for start, token in said.tokens:
        if token == "#":
            figure = next(figures)
            values.append((figure.key, figure.text, start))
        elif (name := "may" if token == "mai" else _letters(token)) in names:
            values.append((name, token, start))
    return {key: (text, {word.stem for word in said._clause_before(start)[-1:]}
                  | {*re.findall(r"\b(?:from|to)(?= $)", said.plain[:start])}) for key, text, start in values}


def rates(old: Statement, new: Statement) -> Iterator[Finding]:
    if old.rates and new.rates and not old.rates & new.rates and not (
            _ALL_DAY.search(old.text) and _ALL_DAY.search(new.text)):
        yield _changed("number_unit_changed", f"per {min(old.rates)}", f"per {min(new.rates)}")
    elif old.shares and new.shares and not (
            any(_knows(new, word) for word in old.shares) or any(_knows(old, word) for word in new.shares)):
        yield _changed("number_unit_changed", f"per {old.shares[0].text}", f"per {new.shares[0].text}")


def figures(old: Statement, new: Statement, everywhere: tuple[set, set]) -> Iterator[Finding]:
    """Figures that are gone, new or replaced. One that is still elsewhere in the text is only gone if another replaced it."""
    first, second = (Counter(_same_value(figure) for figure in said.figures) for said in (old, new))
    written = {_same_value(figure): figure for figure in [*new.figures, *old.figures]}
    shared_out = bool(_SHARED_OUT.search(old.plain) or _SHARED_OUT.search(new.plain))
    lost, gained = first - second, second - first
    for own, other, given in ((gained, lost, first), (lost, gained, second)):
        for key in list(own):
            parts = _parts_of(key, given)
            if parts and parts[0] in other:  # "200 of the 800" became "a quarter"
                del own[key]
                for part in parts:
                    other.pop(part, None)
            elif (parts or _follows(key, given, shared_out)) and not any(
                    unit == key[0] for unit, _ in other) or _in_words(
                    key, *((new, old) if own is gained else (old, new))):
                del own[key]
            elif near := next((value
                               for value in other if _is_same(key, value, old, new, first.keys() & second.keys())),
                               None):
                del own[key], other[near]
    digits = [Counter(re.findall(r"\d+(?:\.\d+)?", said.text)) for said in (old, new)]
    if digits[0] == digits[1] and all(not key[0] and re.fullmatch(r"[-\u2212\d.,\s]+", written[key].text)
                                      for key in [*lost, *gained]):
        return  # "Ports 80,443 and 8080" and "ports 80, 443 and 8080"
    for here, there, one, other, kind, words, known in (
            (first, second, lost, gained, "number_removed",
             '"{}" appeared {}x in the original vs {}x in the revision.',
             everywhere[1]),
            (second, first, gained, lost, "number_added", '"{}" appears {}x in the revision vs {}x in the original.',
             everywhere[0])):
        for key in one:
            if key in known and not any(unit == key[0] for unit, _ in other):
                continue
            if written[key].weak and not any(
                    unit == key[0] and (unit == "ordinal" or 1 not in (value, key[1]) or not written[unit, value].weak
                                        or _same_thing(old, new, key, (unit, value))) for unit, value in other):
                continue  # "one of the reasons", "between two texts"
            yield Finding(kind, words.format(written[key].text, here[key], there[key]))


def _same_thing(old: Statement, new: Statement, first: tuple, second: tuple) -> bool:
    """ "One tablet" and "two tablets"."""
    counted = [{word for figure in said.figures if _same_value(figure) in (first, second)
                for word in map(_stem, re.findall(r"[a-z]+", said.text[figure.end:].lower())[:1])}
                for said in (old, new)]
    return bool(counted[0] & counted[1] - {"of"})


_SHARED_OUT = re.compile(r"\b(?:each|every|per|apiece|respectively|equal(?:ly)?|total\w*|combined|altogether|in all|average)\b")


def _follows(key: tuple[str, Decimal], given: Iterable[tuple[str, Decimal]], shared_out: bool) -> bool:
    """Whether a figure follows from two others: "64 women and 58 men" are 122 people, from 1842 to 1849 it is seven years,
    and twenty percent of $50 are $10. "Six rooms with 25 desks each" have 150."""
    unit, wanted = key
    for (one, a), (other, b) in permutations(given, 2):
        share = {"percent": a / 100, "times": a}.get(one)
        found: list[Decimal] = []
        if one == other == unit:
            found = [a + b, a - b]
        elif one == other == "year" and unit == "month":
            found = [12 * (a - b)]
        elif one == other == "clock" and unit == "time":
            found = [60 * (a - b)]
        elif (one, other) in (("year", "month"), ("clock", "time")) and unit == one:
            found = [a + b / (12 if one == "year" else 60), a - b / (12 if one == "year" else 60)]
        elif share and other == unit:
            found = [b * share, b / share, b * (1 + share),
                     *([b * (1 - share), b / (1 - share)] if share < 1 else [])]
        if shared_out and not one and other == unit and a > 1:
            found += [a * b, b / a]
        if shared_out and not unit and one == other and b:
            found.append(a / b)
        if any(abs(value - wanted) <= wanted / 1000 for value in found):
            return True
    return shared_out and unit == "percent" and any(not one and a > 1 and abs(100 / a - wanted) < 1
                                                    for one, a in given)


#: "24 hours a day", "seven days a week" and "24/7" say the same.
_ALL_DAY = re.compile(r"\b(?:24 hours|twenty-four hours|24/7|(?:a?round the|the whole) clock|day (?:and|or) night|all day|continuous(?:ly)?"
                      r"|(?:7|seven) days a week|every day|daily)\b", re.IGNORECASE)


def _in_words(key: tuple[str, Decimal], said: Statement, other: Statement) -> bool:
    """Whether the other sentence says "most" for "more than half", or "an hour" for "60 minutes"."""
    if any(UNITS.get(word) == key for word in re.findall(r"\b(?:an?|one|per) ([a-z]+)", other.text.lower())):
        return True
    if key == ("times", 2) and re.search(r"\b(?:duplicat\w*|doubl\w*|repeat\w*|again)\b", other.plain):
        return True
    if key == ("percent", 100):
        return bool(other.marks.get("all")
                    or re.search(r"\b(?:entire(?:ly)?|whole|full(?:y)?|complete(?:ly)?)\b", other.plain))
    if key in (("time", 86400), ("time", 604800)) and _ALL_DAY.search(said.text):
        return bool(_ALL_DAY.search(other.text))
    if key == ("month", 3) and re.search(r"\b(?:first|second|third|fourth|last|next|this|every|each|per) quarter\b",
                                         other.text.lower()):
        return True
    return key == ("percent", 50) and any(said.marks.get(one) and other.marks.get(two) and not other.marks.get(one)
                                          for one, two in (("more than", "most"), ("less than", "few")))


def _is_same(first: tuple[str, Decimal], second: tuple[str, Decimal], old: Statement, new: Statement,
             both: Iterable[tuple[str, Decimal]]) -> bool:
    """Whether two figures of different kinds say the same."""
    (one, a), (other, b) = sorted([first, second])
    if one == other == "clock":  # "18:00" and "six o'clock"
        return abs(a - b) == 720 and min(a, b) < 720 and not all(
            re.search(r"(?i)[ap]\.?m\b|morning|afternoon|evening|night", figure.text) for said in (old, new)
            for figure in said.figures if figure.key in (first, second))
    if {one, other} <= {"cent", "usd", "eur"} and one != other:
        return a == 100 * b
    if (one == "times") != (other == "times"):  # "1,000 on Friday and twice that on Saturday"
        (_, times), (counted, amount) = (first, second) if one == "times" else (second, first)
        if any(unit == counted and amount == times * value for unit, value in both):
            return True
    if {one, other} == {"celsius", "fahrenheit"}:
        warm, cold = (a, b) if one == "fahrenheit" else (b, a)
        return abs(warm - (cold * 9 / 5 + 32)) < 1
    if (one, other) == ("percent", "times"):  # "fell by half" and "halved", "200 percent" and "twice"
        return a in (100 * abs(b - 1), 100 * b)
    if (one, other) == ("time", "times"):  # "every 30 minutes" and "twice an hour"
        return any(a * b == UNITS[unit][1] for said in (old, new) for unit in said.rates if unit in UNITS)
    if one == other:  # "from 40 to 50" and "by 10 to 50"
        by = [re.findall(r"\bby\s+(\S+)", said.text) for said in (old, new)]
        return any(unit == one and value in (a + b, abs(a - b))
                   for unit, value in both) and bool(by[0]) != bool(by[1])
    return bool(old.marks.get("about") and new.marks.get("about")) and _is_near(first, second)


def _is_near(first: tuple[str, Decimal], second: tuple[str, Decimal]) -> bool:
    """Whether two durations are the same if a month has some 30 days: "six weeks" and "a month and a half"."""
    days = [value * {"month": Decimal("30.4"), "time": 1 / Decimal(86400)}.get(unit, Decimal(0))
            for unit, value in (first, second)]
    return first[0] != second[0] and 0 < min(days) and max(days) < min(days) * Decimal("1.1")


def _parts_of(key: tuple[str, Decimal], given: Iterable[tuple[str, Decimal]]) -> list[tuple[str, Decimal]]:
    """The two figures that a percentage follows from: 200 of 800 are a quarter."""
    return next(([small, large] for small, large in permutations(given, 2)
                 if key[0] == "percent" and small[0] == large[0] != "year" and 0 < small[1] < large[1] and any(
                     abs(100 * share - key[1]) < min(1, key[1] / 10)  # "from 20 to 25" is also 25 percent more
                     for share in (small[1] / large[1], large[1] / small[1] - 1, 1 - small[1] / large[1]))), [])


def _same_value(figure: Figure) -> tuple[str, Decimal]:
    return ("", figure.value) if figure.unit == "ordinal" and figure.value > 3 else figure.key


RULES = (replaced, items, obligations, certainty, amounts, degrees, scope, conditions, polarity, reports, people,
         doers, order, causes, swapped, rates)


def compare_statements(before: str, after: str) -> list[Finding]:
    """What rules can see of a changed meaning, sentence by sentence."""
    found: list[Finding] = []
    pairs = []
    for old, new in ((Statement(first), Statement(second)) for first, second in pair_up(before, after)):
        said = old if old.text else new
        size = len(said.stems) + len(said.marks) + len(said.figures) + said.denies
        if old.text and new.text or size < 3:  # "It is true" may be a part of another one now
            pairs.append((old, new))
        elif old.text:
            found.append(Finding("sentence_removed", "This sentence was left out", old.text))
        else:
            found.append(Finding("sentence_added", "This sentence was added", new.text))
    everywhere = tuple({_same_value(figure) for figure in read_figures(text)} for text in (before, after))
    for old, new in pairs:
        rules = RULES if old.text and new.text else ()
        these = [*chain(*(rule(old, new) for rule in rules)), *figures(old, new, everywhere)]
        for finding in these:
            if not any(_is_part_of(other, finding) for other in these):
                found.append(replace(finding, sentence=(old if finding.kind.endswith("_removed") else new).text))
    return list(dict.fromkeys([*_without_moved(found), *names(before, after, pairs)]))


def _is_part_of(finding: Finding, general: Finding) -> bool:
    """Whether a finding says more about a replaced word: "vendor" and "customer" are different people."""
    if general.kind != "term_changed" or finding.kind == "term_changed":
        return False
    some, all_ = ([set(said.split()) for said in re.findall('"([^"]*)"', one.text)] for one in (finding, general))
    return len(some) == 2 == len(all_) and all(map(set.issubset, some, all_))


def _without_moved(found: list[Finding]) -> list[Finding]:
    """What one sentence lost and another one got has only moved."""
    left = []
    for finding in found:
        lost, gained = finding.kind.endswith("_removed"), finding.kind.endswith("_added")
        twin = finding.kind.replace("_removed", "_added") if lost else finding.kind.replace("_added", "_removed")
        key = finding.text.split('"')[1:2]
        if (lost or gained) and key and any(other.kind == twin and other.text.split('"')[1:2] == key
                                            for other in found):
            continue
        left.append(finding)
    return left


def names(before: str, after: str, pairs: list[tuple[Statement, Statement]]) -> Iterator[Finding]:
    """Names, abbreviations and identifiers that are gone or new. One that is still elsewhere in the text is not gone."""
    old, new = ({key: (name, pair[n].text) for pair in pairs for key, name in pair[n].names.items()} for n in (0, 1))
    plain = [_letters(text) for text in (before, after)]
    short = [{_letters(word) for pattern in (r"[\w./&-]+", r"[\w.]+", r"[^\W\d_]+")
              for word in re.findall(pattern, text)}
             for text in (before, after)]  # "U-21", "U.S." and "US" in "US-based"
    words = [re.findall(r"[^\W\d_]+", text.lower()) for text in (before, after)]
    written_out = _written_out(words[0], new) | _written_out(words[1], old)
    for here, there, kind, what in ((old, 1, "name_removed", "is gone"), (new, 0, "name_added", "is new")):
        for key, (name, sentence) in here.items():
            if len(key) < 4:
                if {key, f"{key}s", key.removesuffix("s")} & short[there]:  # "PC" and "PCs"
                    continue
            elif key in plain[there] or key.isalpha() and key[:max(4, len(key) - 3)] in plain[there]:
                continue  # "Core-OS" and "CoreOS", "Norway" and "Norwegian"
            if key not in written_out and not any(
                    key in group and not group.isdisjoint(words[there]) for group in _SAME_NAME):
                yield Finding(kind, f'"{name}" {what}.', sentence)


def _written_out(words: list[str], names: Iterable[str]) -> set[str]:
    """Abbreviations of the other text that this one writes out, and their words: "PM", "prime", "minister"."""
    found: set[str] = set()
    initials = "".join(word[0] for word in words)
    for name in names:
        if (at := initials.find(name)) >= 0:
            found |= {name, *words[at:at + len(name)]}
    return found
