"""The figures of a sentence with what they measure: "3.5 percent", "twelve hospitals", "half", "the second".

Two spellings of one figure are equal: "12" and "twelve", "1,000 ms" and "1 second", "a quarter" and "25%".
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from decimal import Decimal
import re


def _table(*groups: tuple[str, str, float | int | str]) -> dict[str, tuple[str, Decimal]]:
    return {word: (unit, Decimal(str(factor))) for words, unit, factor in groups for word in words.split()}


# Written as they stand ("MB" are bytes, "Mb" are bits), else in small letters and without a plural "s".
_SYMBOLS = _table(
    ("ns", "time", "1e-9"), ("µs us", "time", "1e-6"), ("ms", "time", "1e-3"), ("s", "time", 1),
    ("h", "time", 3600), ("bps", "bit", 1), ("kbps kb/s kbit kbit/s Kbps", "bit", 10**3),
    ("Mb Mbps Mbit Mbit/s Mb/s", "bit", 10**6), ("Gb Gbps Gbit Gbit/s Gb/s", "bit", 10**9),
    ("B", "byte", 1), ("kB KB kB/s KB/s KiB", "byte", 10**3), ("MB MB/s MiB", "byte", 10**6),
    ("GB GB/s GiB", "byte", 10**9), ("TB TB/s TiB", "byte", 10**12), ("PB", "byte", 10**15),
    ("mm", "metre", "1e-3"), ("cm", "metre", "1e-2"), ("m", "metre", 1), ("km", "metre", 10**3),
    ("in", "", 1), ("ft", "foot", 1), ("mg", "gram", "1e-3"), ("g", "gram", 1), ("kg", "gram", 10**3),
    ("ml mL", "litre", "1e-3"), ("l L", "litre", 1), ("Hz", "hertz", 1), ("kHz", "hertz", 10**3),
    ("MHz", "hertz", 10**6), ("GHz", "hertz", 10**9), ("W", "watt", 1), ("kW", "watt", 10**3),
    ("MW", "watt", 10**6), ("GW", "watt", 10**9), ("kWh", "watt-hour", 10**3), ("MWh", "watt-hour", 10**6),
    ("V", "volt", 1), ("kV", "volt", 10**3), ("A", "", 1), ("% pct", "percent", 1), ("bp bps.", "basis", 1),
    ("°C", "celsius", 1), ("°F", "fahrenheit", 1), ("K", "", 1),
    ("$ USD US$", "usd", 1), ("€ EUR", "eur", 1), ("£ GBP", "gbp", 1), ("¥ JPY", "jpy", 1), ("CHF", "chf", 1),
)
_WORDS = _table(
    ("nanosecond", "time", "1e-9"), ("microsecond", "time", "1e-6"), ("millisecond", "time", "1e-3"),
    ("second sec", "time", 1), ("minute min", "time", 60), ("hour hr", "time", 3600), ("day", "time", 86400),
    ("week", "time", 604800), ("fortnight", "time", 1209600), ("month", "month", 1), ("year yr", "month", 12),
    ("decade", "month", 120), ("century centurie", "month", 1200),
    ("bit", "bit", 1), ("kilobit", "bit", 10**3), ("megabit", "bit", 10**6), ("gigabit", "bit", 10**9),
    ("byte", "byte", 1), ("kilobyte", "byte", 10**3), ("megabyte", "byte", 10**6), ("gigabyte", "byte", 10**9),
    ("terabyte", "byte", 10**12), ("petabyte", "byte", 10**15),
    ("millimeter millimetre", "metre", "1e-3"), ("centimeter centimetre", "metre", "1e-2"),
    ("meter metre", "metre", 1), ("kilometer kilometre", "metre", 10**3),
    ("inch inche", "foot", "0.083333"), ("foot feet", "foot", 1), ("yard", "foot", 3), ("mile", "foot", 5280),
    ("milligram", "gram", "1e-3"), ("gram", "gram", 1), ("kilogram kilo", "gram", 10**3),
    ("tonne ton", "gram", 10**6), ("ounce", "ounce", 1), ("acre", "acre", 1), ("hectare", "hectare", 1),
    ("milliliter millilitre", "litre", "1e-3"), ("liter litre", "litre", 1), ("gallon", "gallon", 1),
    ("hertz", "hertz", 1), ("megahertz", "hertz", 10**6), ("gigahertz", "hertz", 10**9),
    ("watt", "watt", 1), ("kilowatt", "watt", 10**3), ("megawatt", "watt", 10**6), ("volt", "volt", 1),
    ("percent percentage", "percent", 1), ("celsiu", "celsius", 1), ("fahrenheit", "fahrenheit", 1),
    ("dollar", "usd", 1), ("euro", "eur", 1), ("pound", "gbp", 1), ("yen", "jpy", 1), ("franc", "chf", 1),
    ("cent", "cent", 1), ("time fold", "times", 1),
)
_SCALES = {"hundred": 100, "thousand": 10**3, "million": 10**6, "billion": 10**9, "trillion": 10**12}
_SCALE_LETTERS = {"k": 10**3, "m": 10**6, "mn": 10**6, "bn": 10**9, "tn": 10**12}
_SMALL = {word: n for n, word in enumerate(
    "zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen "
    "seventeen eighteen nineteen".split())} | {word: 10 * n for n, word in enumerate(
        "twenty thirty forty fifty sixty seventy eighty ninety".split(), 2)}
_ORDINALS = {word: n for n, word in enumerate(
    "first second third fourth fifth sixth seventh eighth ninth tenth eleventh twelfth".split(), 1)}
_PARTS = {"half": 2, "halve": 2, "third": 3, "quarter": 4, "fourth": 4, "fifth": 5, "sixth": 6, "eighth": 8,
          "tenth": 10}
_TIMES = {"twice": 2, "double": 2, "doubled": 2, "doubles": 2, "doubling": 2, "twofold": 2, "threefold": 3,
          "triple": 3, "tripled": 3, "triples": 3, "tripling": 3, "trebled": 3, "quadrupled": 4, "fourfold": 4,
          "tenfold": 10, "halved": "0.5", "halves": "0.5", "halving": "0.5"}
_ROUGH = {"dozens": 12, "scores": 20, "hundreds": 100, "thousands": 10**3, "millions": 10**6, "billions": 10**9}

_BETWEEN = frozenset("more further additional extra full whole consecutive straight other".split())
#: Words before "a week" that make it a duration: "within a week", but not "once a week".
_BEFORE_A_UNIT = frozenset("within for in than after every about under over of lasts takes takes least most half another".split())

_PIECES = {"½": Decimal("0.5"), "¼": Decimal("0.25"), "¾": Decimal("0.75")}
_AFTER_A_UNIT = (["later"], ["ago"], ["earlier"], ["before"], ["after"])
#: "A third of them", "it fell by a third in May", but not "a third reason".
_AFTER_A_SHARE = frozenset("of in as more less to from by since and or over during after before for on at when".split())

_TOKEN = re.compile(
    r"(?P<clock>\b\d{1,2}[:.]\d\d\s?[ap]\.?m\b\.?|\b\d{1,2}:\d\d\b|\b\d{1,2}\s?[ap]\.?m\b\.?)"
    r"|(?P<date>\b\d{4}-\d\d-\d\d\b)|(?P<season>\b(?:19|20)\d\d[-–/]\d\d\b(?![-–/\d]))"
    r"|(?P<share>(?<![\w/])\d{1,2}/\d{1,3}(?![\w/]))"
    # An identifier is a name and no figure: "CVE-2021-44228", "2.15.0", "SHA-256", "2016/679", "v2", "07/01/2018".
    r"|(?P<id>(?!(?:mid|pre|post|early|late|since)-\d)\b[^\W\d_]+[-_./]?\d[\w./-]*\w\b|\b[^\W\d_]{1,8}\d\b"
    r"|\b\d+(?:\.\d+){2,}\b|\b\d+[/_]\d[\w/]*)"
    r"|(?P<number>(?:(?<![\w)\]])[-−])?(?:\d{1,3}(?:,\d{3})+(?!\d)|\d+)(?:\.\d+)?)"
    r"|(?P<sign>US\$|[$€£¥%]|°\s?[CF]\b)|(?P<word>[^\W\d_]+(?:/s)?)|(?P<mark>[^\s\w])",
    re.IGNORECASE)
_YEAR = re.compile(r"(?:1[5-9]|20)\d\d")


@dataclass(frozen=True)
class Figure:
    unit: str  # "" counts things, "year", "ordinal", "times", "percent", "time" (in seconds), ...
    value: Decimal
    text: str
    start: int
    end: int
    #: "one", "two" and "a week" often are no figures. They only say something next to another figure.
    weak: bool = False

    @property
    def key(self) -> tuple[str, Decimal]:
        return self.unit, self.value


def _unit(word: str) -> tuple[str, Decimal] | None:
    return _SYMBOLS.get(word) or _WORDS.get(word.lower().removesuffix("s")) or _WORDS.get(word.lower())


def _spelled(words: list[str], at: int) -> tuple[Decimal, int] | None:
    """The number that begins at a word, and how many tokens it has: "two hundred and fifty", "a dozen"."""
    total = current = Decimal(0)
    used, last = 0, ""
    while at + used < len(words):
        word = words[at + used].lower()
        ahead = words[at + used + 1].lower() if at + used + 1 < len(words) else ""
        if ahead in _SMALL and (word == "-" or word == "and" and last in _SCALES):
            pass
        elif word in _SMALL and (not last or last in _SCALES or (_SMALL[word] < 10 <= _SMALL.get(last, 0) != 10)):
            current += _SMALL[word]
        elif word == "a" and ahead in (*_SCALES, "dozen"):
            current = Decimal(1)
        elif word in _SCALES and last:
            total, current = (total, current * 100) if word == "hundred" else (
                total + current * _SCALES[word], Decimal(0))
        elif word == "dozen":
            return (current or 1) * Decimal(12), used + 1
        elif word == "point" and last in _SMALL and ahead in _SMALL:
            digits = []
            while at + used + 1 < len(words) and _SMALL.get(words[at + used + 1].lower(), 10) < 10:
                digits.append(str(_SMALL[words[at + used + 1].lower()]))
                used += 1
            return total + current + Decimal("0." + "".join(digits)), used + 1
        else:
            break
        last = word if word not in ("-", "and") else last
        used += 1
    if [word.lower() for word in words[at + used:at + used + 3]] in (["and", "a", "half"], ["and", "a", "quarter"]) and last:
        return total + current + (Decimal("0.5") if words[at + used + 2].lower() == "half" else Decimal("0.25")), used + 3
    return (total + current, used) if last else None


def _clock(text: str) -> Decimal:
    hours, minutes = int(re.match(r"\d+", text)[0]), int((re.search(r"[:.](\d\d)", text) or [0, 0])[1])
    if half := re.search(r"([ap])\.?m", text, re.IGNORECASE):
        hours = hours % 12 + (12 if half[1].lower() == "p" else 0)
    return Decimal(60 * hours + minutes)


def read_figures(sentence: str) -> list[Figure]:
    """The figures in their order. "One" is a figure too, so whoever compares has to know that it often is none."""
    found = list(_TOKEN.finditer(sentence))
    words = [token[0] for token in found]

    def figure(unit: str, value: Decimal, first: int, last: int, weak: bool = False) -> Figure:
        start, end = found[first].start(), found[last].end()
        text = sentence[start:end]
        weak = weak or not re.search(r"\d", text) and (value == 1 or unit in ("", "ordinal") and value in (0, 2, 3))
        return Figure(unit, value.normalize(), text, start, end, weak)

    def measured(value: Decimal, first: int, after: int) -> tuple[Figure, int]:
        """The number with its scale and its unit, and the token after them."""
        scale = words[after].lower() if after < len(words) else ""
        if scale in _SCALES:
            value, after = value * _SCALES[scale], after + 1
        elif scale in _SCALE_LETTERS and found[after].start() == found[after - 1].end():
            value, after = value * _SCALE_LETTERS[scale], after + 1
        if after + 1 < len(words) and words[after + 1][0].isalpha() and (
                words[after] == "-" or words[after].lower() in _BETWEEN):
            after += 1  # "a 45-minute test", "two more weeks"
        near = [word.lower() for word in words[after:after + 2]]
        if near and near[0] in ("square", "cubic") and len(near) > 1 and (unit := _unit(near[1])):
            return figure(f"{near[0]} {unit[0]}", value * unit[1], first, after + 1), after + 2
        if near[:1] == ["degrees"]:
            near, after = near[1:], after + 1
        if near == ["per", "cent"]:
            return figure("percent", value, first, after + 1), after + 2
        if near and near[0] in ("percentage", "percent") and near[1:] and near[1].startswith("point"):
            return figure("points", value, first, after + 1), after + 2
        if near and near[0] == "basis":
            return figure("basis", value, first, after), after + 1
        sign = words[first - 1] if first else ""
        if sign in _SYMBOLS and _SYMBOLS[sign][0] in ("usd", "eur", "gbp", "jpy", "chf"):
            return figure(_SYMBOLS[sign][0], value, first - 1, after - 1), after
        if near and (unit := _unit(words[after])) and unit[0]:
            return figure(unit[0], value * unit[1], first, after), after + 1
        if _YEAR.fullmatch(words[first]) and after == first + 1:
            return figure("year", value, first, first), after
        last = after - 1 if words[after - 1] != "-" and words[after - 1].lower() not in _BETWEEN else after - 2
        return figure("", value, first, max(last, first)), last + 1

    figures: list[Figure] = []
    at = 0
    while at < len(found):
        kind, word = found[at].lastgroup, words[at].lower()
        behind = words[at - 1].lower() if at else ""
        ahead, *more = [word.lower() for word in words[at + 1:at + 5]] or [""]
        #: What a word stands for: the unit, the value, how many tokens after it belong to it, and whether it is vague.
        meant: tuple | None = None
        step = 1
        if kind == "clock":
            meant = "clock", _clock(word), 0
        elif kind == "date":
            meant = "date", Decimal(word.replace("-", "")), 0
        elif kind == "season":  # "2016-17"
            figures += [figure("year", Decimal(word[:4]), at, at), figure("year", Decimal(word[:2] + word[-2:]), at, at)]
        elif kind == "share":  # "7/10" and "1/2", but "the ports 80/443"
            one, other = map(Decimal, word.split("/"))
            if one < other <= 100:
                meant = "percent", (100 * one / other).quantize(Decimal("0.1")), 0
            elif word != "24/7":
                figures += [figure("", one, at, at), figure("", other, at, at)]
        elif kind == "number":
            value = Decimal(word.replace(",", "").replace("−", "-"))
            if ahead == "s" and (_YEAR.fullmatch(word) or behind in ("the", "his", "her", "their")):
                meant = "decade", value, 1
            elif ahead in ("st", "nd", "rd", "th"):
                meant = "ordinal", value, 1
            else:
                got, after = measured(value + _PIECES.get(ahead, 0), at, at + (2 if ahead in _PIECES else 1))
                figures.append(got)
                step = after - at
        elif word in _TIMES:
            meant = "times", Decimal(str(_TIMES[word])), 0
        elif word in _ROUGH and ahead == "of":
            meant = "rough", Decimal(_ROUGH[word]), 0
        elif kind == "word":
            part = "".join(more[:1]) if ahead == "-" else ahead
            follows = "".join(more[1:2] if ahead == "-" else more[:1])
            share = _PARTS.get(part.removesuffix("s"))
            one = word in ("a", "one")
            if one and part in _ORDINALS and follows.isalpha() and follows not in _AFTER_A_SHARE:
                share = None  # "a third party"
            time = _WORDS.get(ahead) if word in ("a", "an", "another") else None
            if share and (one or _SMALL.get(word)):  # "two-thirds of them", or only "a quarter"
                value = Decimal(100 * _SMALL.get(word, 1)) / share
                meant = "percent", value.quantize(Decimal("0.1")), 2 if ahead == "-" else 1, (
                    word == "a" and part == "quarter" and follows != "of")
            elif word == "half" and ahead in ("a", "an") and (unit := _unit("".join(more[:1]))):
                meant = unit[0], unit[1] / 2, 2  # "half an hour"
            elif time and more[:3] == ["and", "a", "half"]:
                meant = time[0], time[1] * Decimal("1.5"), 4
            elif time and time[0] in ("time", "month") and (
                    word == "another" or behind in _BEFORE_A_UNIT or more[:1] in _AFTER_A_UNIT):
                meant = *time, 1, True
            elif word == "half":
                meant = "percent", Decimal(50), 0
            elif word == "second" and (behind in ("per", "each", "every") or behind == "a" and not ahead.isalpha()):
                pass
            elif word in _ORDINALS:
                meant = "ordinal", Decimal(_ORDINALS[word]), 0
            elif word in ("noon", "midnight"):
                meant = "clock", Decimal(720 if word == "noon" else 0), 0
            elif word == "pair":
                meant = "", Decimal(2), 0
            elif not (word == "one" and behind in ("no", "any", "every", "some")) and (got := _spelled(words, at)):
                result, after = measured(got[0], at, at + got[1])
                figures.append(result)
                step = after - at
        if meant:
            unit_name, value, others, *vague = meant
            figures.append(figure(unit_name, value, at, at + others, *vague))
            step = others + 1
        at += step
    # "10 to 20 percent" are 10 percent and 20 percent.
    for n in range(len(figures) - 1, 0, -1):
        first, second = figures[n - 1], figures[n]
        if not first.unit and second.unit not in ("year", "ordinal") and re.fullmatch(
                r"\s*(?:to|and|or|[-–—])\s*", sentence[first.end:second.start]):
            figures[n - 1] = replace(first, unit=second.unit, value=(first.value * _factor(second)).normalize())
    return figures


def _factor(figure: Figure) -> Decimal:
    """What its scale and its unit make of the number: 1,000 for "2 km", a million for "$2 million"."""
    factor = Decimal(1)
    for word in re.findall(r"[^\W\d_]+", figure.text):
        factor *= _SCALES.get(word.lower(), 1) * (_unit(word) or ("", 1))[1]
    return factor
