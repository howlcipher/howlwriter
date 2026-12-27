"""Two versions of a text, sentence by sentence: does each sentence still say the same?

An edit may change every word of a sentence, but not who has to do what, how sure it is, how many are meant,
under which condition it holds, what came first, what caused what, and who says so. Rules cannot understand a
text. They look for words with such a job, and for opposites, in sentences that belong together.
"""

from __future__ import annotations

from collections import Counter, defaultdict
from collections.abc import Iterable, Iterator
from dataclasses import dataclass, field, replace
from decimal import Decimal
from functools import cached_property
from itertools import chain, combinations, permutations
import re
import unicodedata

from howlwriter.domain.figures import Figure, read_figures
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
    (r"\bat rest\b", "atrest"), (r"\bin transit\b", "intransit"), (r"\be\.g\.", "for example"), (r"\bi\.e\.", "that is"),
    # What is said about the saying: "It should be noted that", "It is worth mentioning that".
    (r"\b(?:it (?:is|was|should be|must be|has to be|can be|may be) (?:\w+ ){0,2}(?:to )?(?:note|noted|noting|said|say|saying"
     r"|mention|mentioned|mentioning|remember|remembered|remembering|stress|stressed|emphasi[sz]ed?|added|recogni[sz]ed?)"
     r" that|(?:please )?note that|(?:keep|bear) in mind that|needless to say|of course)\b,?", ""),
    (r"\s+", " "),
)]
#: "In May" and "May was cold", but not "what you may need", also in a heading.
_MONTH = re.compile(r"(?<=[^\s.!?:])(\s+)May\b(?! [A-Z])|^()May(?= (?:is|was|has|had|will)\b| \W? ?#)")
_CITED_YEAR = re.compile(r"\(\s*(?:19|20)\d\d[a-z]?(?:, pp?\. ?[\d-]+)?\s*\)")
_CITATION = re.compile(r"\((?:see |e\.g\.,? )?[^()\d]{2,80}?,? (?:19|20)\d\d[a-z]?(?:[,;:][^()]*)?\)|\[\d+(?:, ?\d+)*\]")
_LINK = re.compile(r"\]\([^()\s]*\)|<?https?://\S+")
#: A line with nothing else. It says nothing.
_HASHTAGS = re.compile(r"(?m)^[ \t]*(?:#[^\W\d]\w*[ \t]*|#[ \t]\w+(?=[ \t]+#\w))(?:[ \t]*#[^\W\d]\w*)*[ \t]*$")
_NUMBERING = re.compile(r"(?m)^[ \t]*(?:#{1,6}[ \t]+|>[ \t]*)*(?:[-*+][ \t]+)?(?:(?:\*\*)?\d{1,3}(?:\.\d+)*[.)][ \t]+)?")
_CODE = re.compile(r"`([^`\n]+)`")
_TOKEN = re.compile(r"[^\W\d_]+(?:[-'][^\W\d_]+)*|#|[,;:.!?()\"“”—–]")
_CLAUSE_END = frozenset(",;:.!?()\"“”—–")


def _bounded(pattern: str) -> re.Pattern[str]:
    return re.compile(rf"(?<![\w-])(?:{pattern})(?![\w-])")


_MARKS = {name: _bounded(pattern) for name, pattern in word_groups.MARKS.items()}
_DENIALS = [_bounded(pattern) for pattern in word_groups.DENIALS]
_DENIALS_AFTER = _bounded(word_groups.DENIALS_AFTER)
#: Marks whose words hold a denial that says nothing against the clause: "no more than", "not only".
_OWN_DENIAL = frozenset(["optional", "also", "at least", "at most", "by", "few", "most", "some", "only", "sure", "unsure"])
_CLAUSE = re.compile(rf"[,;:.!?()\"“”—–]|(?<![\w-])(?:{word_groups.CLAUSES})(?![\w-])")
_PRECONDITION = [tuple(re.compile(rf"\b(?:{phrase})\b") for phrase in pair) for pair in word_groups.PRECONDITION]
_REPORTS = _bounded(f"{word_groups.REPORTS}|{word_groups.REPORTS_WITH_THAT}")
_NEGATIVE_PREFIX = re.compile(r"^(?:un|in|im|il|ir|non|dis|mis)(?=\w{4})")
_KEEP_LY = frozenset("supply multiply family assembly anomaly".split())
_BE = frozenset("is are was were be been being get got gets".split())
_AUXILIARY = _BE | frozenset("has have had can could may might will would must should do does did".split())
_AUTHOR = frozenset("i we my our me".split())
_DETERMINERS = frozenset("a an the this that these those its their his her our my your of in on at for with by from to #".split())
_RATE = re.compile(r"\b(?:per|a|an|each|every) (second|minute|hour|day|week|month|quarter|year)\b"
                   r"|\b(hourly|daily|nightly|weekly|monthly|quarterly|yearly|annual(?:ly)?)\b")
_RATES = {"hourly": "hour", "daily": "day", "nightly": "day", "weekly": "week", "monthly": "month",
          "quarterly": "quarter", "yearly": "year", "annual": "year", "annually": "year"}


def _regular_stem(word: str) -> str:
    if word.endswith("ly") and len(word) > 5 and word not in _KEEP_LY:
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
_PEOPLE: dict[str, set[int]] = defaultdict(set)
for _number, _words in enumerate(side for line in _groups(word_groups.PEOPLE) for side in line):
    for _word in _words:
        _PEOPLE[_word].add(_number)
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
    #: The first word after each denial.
    focus: list[_Word] = field(default_factory=list)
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
        or bool(set(map(_stem, before)) & _PEOPLE.keys()) or before[0] in ("no", "any", "only", "every"))


_DENIAL_WORDS = frozenset("nobody nothing none neither nor without lack lacks lacked lacking unlikely improbable yet "
                          "fail failed fails failing unable refuse refused refuses decline declined declines".split())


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
                self.marks[name].append(phrase)
                self.spans.append((start, -end, name))
        self._marked = {at: name for start, end, name in self.spans for at in range(start, end)}
        self.tokens = [(token.start(), token[0]) for token in _TOKEN.finditer(self.plain)]
        #: Every word. "I", "we" and "our" are the same person.
        self.all_stems = frozenset("i" if token in _AUTHOR else _stem(token) for _, token in self.tokens)
        #: The words with a content of their own, in their order.
        self.words = [
            _Word(_stem(token), start, token) for start, token in self.tokens
            if token[0].isalpha() and token not in _FUNCTION_WORDS and not self._mark_at(start)
            and token not in _DENIAL_WORDS
        ]
        self.stems = frozenset(word.stem for word in self.words)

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
            denials = [[match for match in pattern.finditer(text) if self._mark_at(start + match.start()) not in _OWN_DENIAL]
                       for pattern in _DENIALS]
            whole = sum(bool(found) for found in denials)
            after = [start + match.start() for match in _DENIALS_AFTER.finditer(text)]
            denying = [word for word in words if word.stem in _DENYING] + [
                name for at, stop, name in self.spans if name == "forbidden" and start <= at < end
                and "not" not in self.plain[at:stop].split()]
            signs = {word: (whole + sum(at < word.start for at in after)
                            + bool([other for other in denying if other != word])) % 2 for word in words}
            places = [start + match.end() for found in denials for match in found] + [at + 1 for at in after]
            focus = [near[0] for at in places if (near := [word for word in words if word.start >= at] or words[-1:])]
            clause = _Clause(start, end, opener, words, signs, bool(whole), focus)
            said = next((other for other in reversed(clauses) if other.words), None)
            if said and text.startswith("but not "):  # "open on weekdays, but not at weekends"
                clause.inherited = {word: 1 - sign for word, sign in said.signs.items()}
            clauses.append(clause)
        return clauses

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
        for start, _, name in self.spans:
            if name in ("forbidden", "can"):
                denied = next((clause.denied for clause in self.clauses if clause.start <= start < clause.end), False)
                found[_ALLOW[0]].add(int(denied or name == "forbidden"))
        return found

    @cached_property
    def reports(self) -> list[tuple[str, str]]:
        """Who says something: the phrase and the word for the source. "i" stands for the author, "" for unknown."""
        found = []
        for match in _REPORTS.finditer(self.plain):
            before = self.plain[:match.start()].split()
            if re.search(r"\b(?:my|our|me|i)\b", match[0]) or before and before[-1] in _AUTHOR:
                found.append((match[0], "i"))
                continue
            if match[0].startswith(("according", "in ")):
                near = self._clause_after(match.end())[-1:]
            else:  # "Ann claims", but not "the claim"
                near = [] if before and before[-1] in _FUNCTION_WORDS - {"have", "has", "had"} else (
                    self._clause_before(match.start())[-1:])
            found.append((match[0], near[0].stem if near else ""))
        return found

    @cached_property
    def compared(self) -> list[tuple[str, _Word]]:
        """ "Less" and "more" with the word after them."""
        at = {word.start: word for word in self.words}
        return [(token, at[after]) for (_, token), (after, _) in zip(self.tokens, self.tokens[1:])
                if token in _LESS | {"more", "most"} and after in at]

    @cached_property
    def rates(self) -> set[str]:
        return {_RATES.get(word, word) for match in _RATE.finditer(self.plain) for word in match.groups() if word}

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
            first = bool(re.search(r"(?:\n|[.!?:]\s)[\s\"“(*_]*$", near))
            if _CITED_YEAR.match(self.text[match.end():].lstrip()):
                first = False  # "Okafor (2021) found"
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
    common = Counter(word for words in old_words for word in words) | Counter(word for words in new_words for word in words)

    def best(words: frozenset[str], others: list[frozenset[str]]) -> int | None:
        weight = sum(1 / common[word] for word in words)
        scores = [sum(1 / common[word] for word in words & other) for other in others]
        top = max(scores, default=0)
        return scores.index(top) if weight and top >= _BELONGS * weight else None

    links = {(old[n], new[m]) for n, words in enumerate(old_words) if (m := best(words, new_words)) is not None}
    links |= {(old[n], new[m]) for m, words in enumerate(new_words) if (n := best(words, old_words)) is not None}
    links |= _by_place(all_old, all_new, old, new, links)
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
    """The kinds of marks that only one of two sentences has. A word that the other one has in another form is none."""
    return [name for name in names if said.marks.get(name) and not other.marks.get(name) and not any(
        len(word) > 4 and _stem(word) in other.all_stems for phrase in said.marks[name] for word in phrase.split())]


def _changed(kind: str, old: str, new: str) -> Finding:
    return Finding(kind, f'"{old}" became "{new}".')


def _same_precondition(old: Statement, new: Statement) -> bool:
    """ "Only members may vote" and "you must be a member to vote"."""
    return old.precondition and new.precondition


def obligations(old: Statement, new: Statement) -> Iterator[Finding]:
    """ "Must" is not "should", and "optional" is neither. """
    if _same_precondition(old, new):
        return
    ranks = ("must", "should", "optional", "forbidden")
    lost, gained = _marks(old, new, ranks), _marks(new, old, ranks)
    # "No dog may enter" is a ban as well, and "must not share" can say the same as "must keep". See polarity.
    if 1 in new.sides.get(_ALLOW[0], ()) or "must" in gained:
        lost = [name for name in lost if name != "forbidden"]
    if 1 in old.sides.get(_ALLOW[0], ()) or "must" in lost:
        gained = [name for name in gained if name != "forbidden"]
    free = [_marks(one, other, ("may", "can")) for one, other in ((old, new), (new, old))]
    if lost and gained:
        yield _changed("obligation_changed", _first(old, *lost), _first(new, *gained))
    elif lost and lost != ["optional"] and (instead := free[1] or _marks(new, old, ("will",))):
        yield _changed("obligation_changed", _first(old, *lost), _first(new, *instead))
    elif gained and gained != ["optional"] and free[0]:
        yield _changed("obligation_changed", _first(old, *free[0]), _first(new, *gained))
    elif not old.denies and (one := _marks(old, new, ("can", "will"))) and (other := _marks(new, old, ("can", "will"))):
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


_UNSURE = ("likely", "possible", "unsure", "unlikely")


def certainty(old: Statement, new: Statement) -> Iterator[Finding]:
    for one, other, kind, what in ((old, new, "hedge_removed", "dropped -- claim may be stronger."),
                                   (new, old, "hedge_added", "added -- claim may be weaker.")):
        words = _marks(one, other, (*_UNSURE, "may"))
        if any(other.marks.get(name) for name in (*_UNSURE, "may", "can", "should")):
            words = []
        if words or _marks(one, other, ("about",)):
            yield Finding(kind, f'Hedge word "{_first(one, *words, "about")}" was {what}')
    levels = [[name for name in ("likely", "possible") if said.marks.get(name)] for said in (old, new)]
    if len(levels[0]) == 1 == len(levels[1]) and levels[0] != levels[1]:
        yield _changed("hedge_changed", _first(old, *levels[0]), _first(new, *levels[1]))
    if (sure := _marks(new, old, ("sure",))) and not _is_order(old):
        yield Finding("certainty_added", f'"{_first(new, *sure)}" was added -- claim may be stronger.')


_AMOUNTS = ("only", "except", "few", "some", "most", "many", "either", "both", "at least", "at most", "more than",
            "less than", "almost", "too", "all", "any")


def amounts(old: Statement, new: Statement) -> Iterator[Finding]:
    lost, gained = _marks(old, new, _AMOUNTS), _marks(new, old, _AMOUNTS)
    for marks, other in ((lost, new), (gained, old)):
        for name, same in (("only", "only if"), ("less than", "within"), ("at most", "within")):
            if name in marks and (other.marks.get(same) or _same_precondition(old, new)):
                marks.remove(name)
    everybody = {"all", "any", "both"}
    if lost and gained and not everybody >= {*lost, *gained}:
        yield _changed("amount_changed", _first(old, *lost), _first(new, *gained))
    elif {*lost} - everybody - {"either"}:
        yield Finding("amount_removed", f'"{_first(old, *lost)}" was dropped.')
    elif {*gained} - everybody - {"either", "some", "many"}:
        yield Finding("amount_added", f'"{_first(new, *gained)}" was added.')
    elif gained == ["both"] and any(figure.key == ("", 1) for figure in old.figures):
        yield _changed("amount_changed", "one", "both")
    elif gained == ["all"] and (word := _freed(old, new)):
        yield _changed("amount_changed", word, _first(new, "all"))
    elif old.marks.get("only") and new.marks.get("only") and _only(old, new):
        yield Finding("amount_changed", '"only" belongs to something else now.')


def _only(old: Statement, new: Statement) -> bool:
    """ "Only the auditor reads the report" and "the auditor reads only the report"."""
    for one, other in ((old, new), (new, old)):
        (start, end), (at, _) = (next((a, b) for a, b, name in said.spans if name == "only") for said in (one, other))
        if not one._clause_before(start):
            return bool({word.stem for word in one._clause_after(end)[:1]}
                        & {word.stem for word in other.words if word.start < at})
    return False


def _freed(old: Statement, new: Statement) -> str:
    """ "New customers" became "all customers": the word that went away."""
    end = next(end for _, end, name in new.spans if name == "all")
    meant = next(iter(new._clause_after(end)), None)
    for first, second in zip(old.words, old.words[1:]):
        if meant and second.stem == meant.stem and first.stem not in new.all_stems:
            return first.text
    return ""


_CONDITIONS = ("only if", "even if", "unless", "if", "until")
_NO_CONDITION = frozenset(map(_stem, "wish need necessary possible want like applicable appropriate require".split()))
#: "When the alarm rang", also without an ending that says so.
_PAST = frozenset("was were had did began broke came fell left rang took went".split())


def conditions(old: Statement, new: Statement) -> Iterator[Finding]:
    for one, other, kind, what in ((old, new, "condition_removed", "was dropped"),
                                   (new, old, "condition_added", "was added")):
        without = [(match.start(), match.end(), "without") for match in re.finditer(r"\bwithout\b", one.plain)]
        for start, end, name in [*one.spans, *without]:
            if name not in (*_CONDITIONS, "without") or any(other.marks.get(mark) for mark in _CONDITIONS):
                continue
            clause = [word for word in one._clause_after(end) if word.stem not in _NO_CONDITION]
            known = other.all_stems | {_NEGATIVE_PREFIX.sub("", stem) for stem in other.all_stems}  # "uninterrupted"
            if sum(_akin(word.stem, known) for word in clause) < len(clause) / 2:
                phrase = one.plain[start:clause[-1].end]
                if not _is_past(phrase.split()):
                    yield Finding(kind, f'The condition "{phrase}" {what}.')
    if not old.denies and not new.denies:
        first, second = ({"and", "or"} & {token for _, token in said.tokens} for said in (old, new))
        if len(first) == 1 == len(second) and first != second:
            yield _changed("condition_changed", *first, *second)
            return
    before, after = (next((name for name in (*_CONDITIONS, "before") if said.marks.get(name)), "") for said in (old, new))
    if {before, after} in ({"only if", "if"}, {"even if", "if"}, {"only if", "even if"}, {"if", "before"}):
        yield _changed("condition_changed", _first(old, before), _first(new, after))


def _is_past(words: list[str]) -> bool:
    """ "When the alarm rang" says when it was and is no condition."""
    return words[0] in ("when", "once", "until") and any(word in _PAST or word.endswith("ed") for word in words)


def _akin(stem: str, stems: Iterable[str]) -> bool:
    """The word itself or a relative of it: "believe" and "belief"."""
    return any(stem[:5] == other[:5] for other in stems)


def polarity(old: Statement, new: Statement) -> Iterator[Finding]:
    """A statement that became its opposite, with or without a "not"."""
    if not _same_precondition(old, new):
        for one, other in ((old, new), (new, old)):
            for clause in one.clauses:
                verdicts = {word: _agrees(word.stem, sign, other) for word, sign in clause.signs.items() if sign}
                turned = [word.text for word, same in verdicts.items() if same is False]
                same = sum(same is True for same in verdicts.values()) + sum(
                    _agrees(word.stem, sign, other, only_opposites=True) is True for word, sign in clause.inherited.items())
                told = [verdicts.get(word) for word in clause.focus]
                if len(turned) > same and False in told:
                    scope = " ".join(turned)
                    yield _lost_negation(scope) if one is old else _new_negation(scope)
                    return
    for key in old.sides.keys() & new.sides.keys():
        if not old.sides[key] & new.sides[key]:
            first, second = ([word for word in said.words if any(g == key for g, _ in _SIDES.get(word.stem, ()))]
                             or [_Word("", start, said.plain[start:end]) for start, end, name in said.spans
                                 if name in ("forbidden", "can")] for said in (old, new))
            if first[0].stem != second[0].stem and not (
                    (first[0].stem in _CONVERSES or " than " in old.plain)
                    and _converse(old, first[0], new, second[0])):
                yield _changed("opposite", first[0].text, second[0].text)
                return
    if pair := _other_beginning(old, new):
        yield _changed("opposite", *pair)
    more = [{word.stem: (how, word) for how, word in said.compared} for said in (old, new)]
    for stem in more[0].keys() & more[1].keys():
        (first, one), (second, other) = more[0][stem], more[1][stem]
        if (first in _LESS) != (second in _LESS) and not _converse(old, one, new, other):
            yield _changed("opposite", f"{first} {one.text}", f"{second} {other.text}")


_LESS = frozenset(["less", "least", "fewer", "fewest"])


def _agrees(stem: str, sign: int, other: Statement, only_opposites: bool = False) -> bool | None:
    """Whether another sentence says a word in the same sense, None if it does not speak of it."""
    if not only_opposites and (signs := other.signs.get(next((word for word in other.signs if _akin(word, [stem])), ""))):
        return sign in signs
    for number, side in _SIDES.get(stem, ()):
        if number in other.sides and len(_OPPOSITES[number]) == 2:
            return side ^ sign in other.sides[number]
    return None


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
            if not old.signs[a] & new.signs[b]:
                continue  # "is not usual" and "is unusual"
            if a == _NEGATIVE_PREFIX.sub("", b) or b == _NEGATIVE_PREFIX.sub("", a):
                return first.text, second.text
            for one, other in _PREFIXES:
                for x, y in ((one, other), (other, one)):
                    if a.startswith(x) and b.startswith(y) and a[len(x):] == b[len(y):]:
                        return first.text, second.text
    return None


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
    before, after = ({head: phrase for phrase, head in said.reports if head} for said in (old, new))
    if not new.reports:
        for head, phrase in before.items():
            if head not in new.all_stems:
                yield Finding("attribution_removed", f'Attribution phrase "{phrase}" was dropped.')
                return
    elif before and after and not before.keys() & after.keys():
        first, second = next(iter(before)), next(iter(after))
        if not _same_people(before, after) and ({first, second} & _PEOPLE.keys() or (
                first not in new.all_stems and second not in old.all_stems)):  # "Lee found" and "Lee's study shows"
            yield Finding("attribution_changed", f'"{before[first]}" has another source now.')
    else:
        for head, phrase in after.items():
            if head not in old.all_stems:
                yield Finding("attribution_added", f'Attribution phrase "{phrase}" was added.')
                return


def _same_people(first: Iterable[str], second: Iterable[str]) -> bool:
    return bool({g for word in first for g in _PEOPLE.get(word, ())} & {g for word in second for g in _PEOPLE.get(word, ())})


_AFTER_I = re.compile(rf"\bi (?:(?:{'|'.join(sorted(_AUXILIARY))}) )*$")


def people(old: Statement, new: Statement) -> Iterator[Finding]:
    """Somebody else does it, says it or gets it."""
    lost, gained = ([word for word in one.words if word.stem in _PEOPLE and not _akin(word.stem, other.all_stems)
                     and not any(_same_people([word.stem], [someone.stem]) for someone in other.words)]
                    for one, other in ((old, new), (new, old)))
    if lost and gained:
        yield _changed("people_changed", lost[0].text, gained[0].text)
    for word in old.words:
        if _AFTER_I.search(old.plain[:word.start]):  # "I tested the valves"
            someone = [near for same in new.words if same.text == word.text for near in new._clause_before(same.start)[-1:]]
            if someone and someone[0].stem not in old.all_stems:
                yield _changed("people_changed", "I", someone[0].text)
                return


_ORDER = {"before": 0, "after": 1, "then": 0}
_CAUSE = {"causes": 0, "caused by": 1, "because": 1, "so": 0}


def _sided(said: Statement, table: dict[str, int]) -> dict[str, tuple[str, frozenset[str], frozenset[str]]]:
    """For each phrase what comes first (or causes) and what comes second (or is caused)."""
    found: dict[str, tuple[str, frozenset[str], frozenset[str]]] = {}
    for start, end, name in said.spans:
        if name in table:
            left = frozenset(word.stem for word in said.words if word.start < start)
            right = frozenset(word.stem for word in said.words if word.start >= end)
            if not left:  # "After the merger, prices rose."
                clause = frozenset(word.stem for word in said._clause_after(end))
                left, right = right - clause, clause
            if left and right:
                found.setdefault(name, (said.plain[start:end], *((right, left) if table[name] else (left, right))))
    return found


def _turned(old: Statement, new: Statement, table: dict[str, int]) -> str | None:
    """The phrase whose two sides were swapped, "" if none was, and None if only one sentence or none has a phrase."""
    before, after = _sided(old, table), _sided(new, table)
    if not before or not after:
        return None
    name = next((name for name in before if name in after), "")
    _, a, b = before.get(name) or next(iter(before.values()))
    phrase, c, d = after.get(name) or next(iter(after.values()))
    return phrase if len(a & d - c) + len(b & c - d) > len(a & c - d) + len(b & d - c) else ""


_TIMES = {"before": 0, "ahead": 0, "by": 0, "until": 0, "after": 1, "then": 1, "since": 1, "from": 1, "within": 2}


def order(old: Statement, new: Statement) -> Iterator[Finding]:
    phrase = _turned(old, new, _ORDER)
    if phrase:
        yield Finding("order_changed", f'What comes first was swapped at "{phrase}".')
    if phrase is not None:
        return
    times = [{_TIMES[name] for name in _TIMES if said.marks.get(name)} for said in (old, new)]
    if all(times) and not times[0] & times[1] and old.denies == new.denies:
        yield _changed("order_changed", _first(old, *_TIMES), _first(new, *_TIMES))


def causes(old: Statement, new: Statement) -> Iterator[Finding]:
    phrase = _turned(old, new, _CAUSE)
    if phrase:
        yield Finding("cause_changed", f'Cause and effect were swapped at "{phrase}".')
    if phrase is not None:
        return
    strong = _first(new, *_marks(new, old, ("causes", "caused by", "because")))
    if strong and not re.search(r"\bcaus\w+ (?:no|nothing|neither)\b", new.plain):
        weak = _first(old, *_marks(old, new, ("linked", "adds to", "after", "though")))
        what = f'"{weak}" became' if weak else "Causal language"
        yield Finding("causal_escalation", f'{what} "{strong}"{"" if weak else " was added"}.')
    elif before := _sided(old, _CAUSE):
        instead = _first(new, *_marks(new, old, ("linked", "adds to", "though", "after", "before")))
        if instead and instead != "having":
            yield _changed("cause_changed", next(iter(before.values()))[0], instead)


def swapped(old: Statement, new: Statement) -> Iterator[Finding]:
    """ "Benefits outweigh costs" and "costs outweigh benefits" have the same words."""
    counts = [Counter(word.stem for word in said.words) for said in (old, new)]
    once = {stem for stem, n in counts[0].items() if n == 1 == counts[1][stem]}
    twins = {word.stem: word for word in new.words}
    less = [bool({"less", "fewer"} & {token for _, token in said.tokens}) for said in (old, new)]
    for word in old.words:
        roles = [_roles(old, word), _roles(new, twins[word.stem])] if word.stem in once and less[0] == less[1] else [None]
        if all(roles):
            (a, b), (c, d) = ([side & once for side in role] for role in roles)
            if (a - c) & (d - b) and (b - d) & (c - a):
                yield Finding("sides_swapped", f'Who does what to whom was swapped at "{word.text}".')
                return
    for pivot in ("than", "to"):
        sides = [_split_at(said, pivot) for said in (old, new)]
        if all(sides) and sides[0][2] == sides[1][2]:
            (a, b, _), (c, d, _) = sides
            if (a - c) & d and (b - d) & c:
                yield Finding("sides_swapped", f'What stands before and after "{pivot}" was swapped.')
                return
    yield from _exchanged(old, new)


def _roles(said: Statement, word: _Word) -> tuple[set[str], set[str]] | None:
    """Who does it and to whom: the words before and after a verb, or the other way round in "was approved by"."""
    before = [token for start, token in said.tokens if start < word.start][-2:]
    after = next((token for start, token in said.tokens if start > word.start), "")
    if not before or before[-1] in _DETERMINERS:
        return None  # a noun
    if not (word.text.endswith("ed") or word.text in _FORMS or before[-1].endswith("s")
            or word.text.endswith("s") and (after in _DETERMINERS or _stem(after) in said.stems)):
        return None
    left, right = said._clause_before(word.start), said._clause_after(word.end)
    if tool := re.search(r"\b(?:with|through|via|using)\b", said.plain[word.end:]):
        right = [other for other in right if other.start < word.end + tool.start()]
    if _BE & {*before}:
        by = said.plain.find(" by ", word.end)
        agents = [other for other in right if 0 <= by < other.start]
        return {other.stem for other in agents}, {other.stem for other in left}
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
        return (left, right, "prefer") if "prefer" in left else None
    how = next((word for word in reversed(words[-6:]) if word in ("more", "less", "fewer") or word.endswith("er")), "")
    return left, right, how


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
    if old.rates and new.rates and not old.rates & new.rates:
        yield _changed("number_unit_changed", f"per {min(old.rates)}", f"per {min(new.rates)}")


def figures(old: Statement, new: Statement, everywhere: tuple[set, set]) -> Iterator[Finding]:
    """Figures that are gone, new or replaced. One that is still elsewhere in the text is only gone if another replaced it."""
    first, second = (Counter(_same_value(figure) for figure in said.figures) for said in (old, new))
    written = {_same_value(figure): figure for figure in [*new.figures, *old.figures]}
    lost, gained = first - second, second - first
    for own, other, given in ((gained, lost, first), (lost, gained, second)):
        for key in list(own):
            parts = _parts_of(key, given)
            if parts and parts[0] in other:  # "200 of the 800" became "a quarter"
                del own[key]
                for part in parts:
                    other.pop(part, None)
            elif (parts or _is_sum(key, given)) and not any(unit == key[0] for unit, _ in other):
                del own[key]
    digits = [Counter(re.findall(r"\d+(?:\.\d+)?", said.text)) for said in (old, new)]
    if digits[0] == digits[1] and all(not key[0] and re.search(r"\d", written[key].text) for key in [*lost, *gained]):
        return  # "Ports 80,443 and 8080" and "ports 80, 443 and 8080"
    for here, there, one, other, kind, words, known in (
            (first, second, lost, gained, "number_removed", '"{}" appeared {}x in the original vs {}x in the revision.',
             everywhere[1]),
            (second, first, gained, lost, "number_added", '"{}" appears {}x in the revision vs {}x in the original.',
             everywhere[0])):
        for key in one:
            if key in known and not any(unit == key[0] for unit, _ in other):
                continue
            if written[key].weak and not any(unit == key[0] and (1 not in (value, key[1]) or not written[unit, value].weak
                                                                 or _same_thing(old, new, key, (unit, value)))
                                             for unit, value in other):
                continue  # "one of the reasons", "between two texts"
            yield Finding(kind, words.format(written[key].text, here[key], there[key]))


def _same_thing(old: Statement, new: Statement, first: tuple, second: tuple) -> bool:
    """ "One tablet" and "two tablets"."""
    counted = [{word for figure in said.figures if _same_value(figure) in (first, second)
                for word in map(_stem, re.findall(r"[a-z]+", said.text[figure.end:].lower())[:1])} for said in (old, new)]
    return bool(counted[0] & counted[1] - {"of"})


def _is_sum(key: tuple[str, Decimal], given: Iterable[tuple[str, Decimal]]) -> bool:
    """ "64 women and 58 men" are 122 people."""
    values = [value for unit, value in given if unit == key[0]]
    return any(key[1] in (one + other, abs(one - other)) for one, other in combinations(values, 2))


def _parts_of(key: tuple[str, Decimal], given: Iterable[tuple[str, Decimal]]) -> list[tuple[str, Decimal]]:
    """The two figures that a percentage follows from: 200 of 800 are a quarter."""
    return next(([small, large] for small, large in permutations(given, 2)
                 if key[0] == "percent" and small[0] == large[0] != "year" and 0 < small[1] < large[1]
                 and abs(100 * small[1] / large[1] - key[1]) < min(1, key[1] / 10)), [])


def _same_value(figure: Figure) -> tuple[str, Decimal]:
    return ("", figure.value) if figure.unit == "ordinal" and figure.value > 3 else figure.key


RULES = (obligations, certainty, amounts, conditions, polarity, reports, people, order, causes, swapped, rates)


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
        for finding in chain(*(rule(old, new) for rule in rules), figures(old, new, everywhere)):
            found.append(replace(finding, sentence=(old if finding.kind.endswith("_removed") else new).text))
    return list(dict.fromkeys([*_without_moved(found), *names(before, after, pairs)]))


def _without_moved(found: list[Finding]) -> list[Finding]:
    """What one sentence lost and another one got has only moved."""
    left = []
    for finding in found:
        lost, gained = finding.kind.endswith("_removed"), finding.kind.endswith("_added")
        twin = finding.kind.replace("_removed", "_added") if lost else finding.kind.replace("_added", "_removed")
        key = finding.text.split('"')[1:2]
        if (lost or gained) and key and any(other.kind == twin and other.text.split('"')[1:2] == key for other in found):
            continue
        left.append(finding)
    return left


def names(before: str, after: str, pairs: list[tuple[Statement, Statement]]) -> Iterator[Finding]:
    """Names, abbreviations and identifiers that are gone or new. One that is still elsewhere in the text is not gone."""
    old, new = ({key: (name, pair[n].text) for pair in pairs for key, name in pair[n].names.items()} for n in (0, 1))
    plain = [_letters(text) for text in (before, after)]
    short = [{_letters(word) for pattern in (r"[\w./&-]+", r"[\w.]+", r"[^\W\d_]+") for word in re.findall(pattern, text)}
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
