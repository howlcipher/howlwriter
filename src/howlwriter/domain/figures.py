"""The figures of a sentence with what they measure: "3.5 percent", "twelve hospitals", "half", "the second".

Two spellings of one figure are equal: "12" and "twelve", "1,000 ms" and "1 second", "a quarter" and "25%".
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from decimal import Context, Decimal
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
    ("mph", "foot", 5280), ("kph", "metre", 10**3), ("Pa", "pascal", 1), ("hPa mbar", "pascal", 100),
    ("kPa", "pascal", 10**3), ("MPa", "pascal", 10**6), ("kJ", "joule", 10**3), ("kcal", "calorie", 10**3),
    ("cm²", "square metre", "1e-4"), ("m²", "square metre", 1), ("km²", "square metre", 10**6),
    ("m³", "litre", 10**3),
    ("°C", "celsius", 1), ("°F", "fahrenheit", 1), ("K", "", 1),
    ("$ USD US$", "usd", 1), ("€ EUR", "eur", 1), ("£ GBP", "gbp", 1), ("¥ JPY", "jpy", 1), ("CHF", "chf", 1),
)
UNITS = _table(
    ("nanosecond", "time", "1e-9"), ("microsecond", "time", "1e-6"), ("millisecond", "time", "1e-3"),
    ("second sec", "time", 1), ("minute min", "time", 60), ("hour hr", "time", 3600), ("day", "time", 86400),
    ("week", "time", 604800), ("fortnight", "time", 1209600), ("month", "month", 1), ("year yr", "month", 12),
    ("decade", "month", 120), ("century centurie", "month", 1200),
    ("bit", "bit", 1), ("kilobit", "bit", 10**3), ("megabit", "bit", 10**6), ("gigabit", "bit", 10**9),
    ("byte", "byte", 1), ("kilobyte", "byte", 10**3), ("megabyte", "byte", 10**6), ("gigabyte", "byte", 10**9),
    ("terabyte", "byte", 10**12), ("petabyte", "byte", 10**15),
    ("nanometer nanometre", "metre", "1e-9"), ("micrometer micrometre", "metre", "1e-6"),
    ("millimeter millimetre", "metre", "1e-3"), ("centimeter centimetre", "metre", "1e-2"),
    ("meter metre", "metre", 1), ("kilometer kilometre", "metre", 10**3),
    ("inch inche", "foot", "0.0833333333"), ("foot feet", "foot", 1), ("yard", "foot", 3), ("mile", "foot", 5280),
    ("microgram", "gram", "1e-6"), ("milligram", "gram", "1e-3"), ("gram", "gram", 1),
    ("kilogram kilo", "gram", 10**3),
    ("tonne ton", "gram", 10**6), ("ounce", "ounce", 1), ("acre", "square foot", 43560),
    ("hectare", "square metre", 10**4),
    ("pascal", "pascal", 1), ("hectopascal millibar", "pascal", 100), ("kilopascal", "pascal", 10**3),
    ("megapascal", "pascal", 10**6), ("joule", "joule", 1), ("kilojoule", "joule", 10**3), ("calorie", "calorie", 1),
    ("kilocalorie", "calorie", 10**3),
    ("milliliter millilitre", "litre", "1e-3"), ("liter litre", "litre", 1), ("gallon", "gallon", 1),
    ("hertz", "hertz", 1), ("kilohertz", "hertz", 10**3), ("megahertz", "hertz", 10**6),
    ("gigahertz", "hertz", 10**9),
    ("milliwatt", "watt", "1e-3"), ("watt", "watt", 1), ("kilowatt", "watt", 10**3), ("megawatt", "watt", 10**6),
    ("gigawatt", "watt", 10**9), ("millivolt", "volt", "1e-3"),
    ("volt", "volt", 1), ("kilovolt", "volt", 10**3),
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
    "first second third fourth fifth sixth seventh eighth ninth tenth eleventh twelfth thirteenth fourteenth fifteenth"
    " sixteenth seventeenth eighteenth nineteenth twentieth".split(), 1)} | {"thirtieth": 30}
_PARTS = {"half": 2, "halve": 2, "third": 3, "quarter": 4, "fourth": 4, "fifth": 5, "sixth": 6, "eighth": 8,
          "tenth": 10}
_TIMES = {"twice": 2, "double": 2, "doubled": 2, "doubles": 2, "doubling": 2, "twofold": 2, "threefold": 3,
          "triple": 3, "tripled": 3, "triples": 3, "tripling": 3, "trebled": 3, "quadrupled": 4, "fourfold": 4,
          "tenfold": 10, "halved": "0.5", "halves": "0.5", "halving": "0.5"}
_DECADES = {word: 10 * n
            for n, word in enumerate("twenties thirties forties fifties sixties seventies eighties nineties".split(),
                                     2)}
_ROUGH = {"dozens": 12, "scores": 20, "hundreds": 100, "thousands": 10**3, "millions": 10**6, "billions": 10**9}

_BETWEEN = frozenset("more further additional extra full whole consecutive straight other metric".split())
#: Words before "a week" that make it a duration: "within a week", but not "once a week".
_BEFORE_A_UNIT = frozenset("within for in than after every about under over of lasts takes takes least most half another".split())

_PIECES = {"½": Decimal("0.5"), "¼": Decimal("0.25"), "¾": Decimal("0.75")}
_AFTER_A_UNIT = (["later"], ["ago"], ["earlier"], ["before"], ["after"], ["ahead"], ["prior"], ["apart"], ["old"])
#: "A third of them", "it fell by a third in May", but not "a third reason".
_AFTER_A_SHARE = frozenset("of in as more less to from by since and or over during after before for on at when".split())

_MONTHS = ("January February March April May June July August September October November December "
           "Jan Feb Mar Apr Jun Jul Aug Sep Sept Oct Nov Dec").split()
_DAY_MONTH = re.compile(rf"(?: of)? (?:{'|'.join(_MONTHS)})\b")
#: "On May 3 the council met", but not "in May 12 people came".
_MONTH_DAY = re.compile(rf"\b(?:{'|'.join(_MONTHS)})\.? (?:the )?$")
_LAST_DAY = {month[:3]: 30 if month[:3] in ("Apr", "Jun", "Sep", "Nov") else 31
             for month in _MONTHS if month[:3] != "Feb"}
_WEEKDAYS = frozenset("monday tuesday wednesday thursday friday saturday sunday".split())
_AFTER_A_DAY = re.compile(r"(?:\W*$|[,.;:)]| (?:\d{4}|and|as|at|but|for|from|in|on|or|the|through|to|until|when|with)\b)")

_HOUR = r"(?:\d{1,2}|one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve)"
_TOKEN = re.compile(
    # "9:30 a.m.", "18:00", "6 pm", "half past nine", "quarter to eight in the evening", "six o'clock", "six in the morning"
    r"(?P<clock>\b\d{1,2}[:.]\d\d\s?[ap]\.?m\b\.?|\b\d{1,2}:\d\d\b(?: in the (?:morning|afternoon|evening))?"
    r"|\b\d{1,2}\s?[ap]\.?m\b\.?"
    rf"|\b(?:half past|(?:a )?quarter (?:past|to)|(?:{_HOUR}|twenty(?:-five)?) minutes (?:past|to)) (?:{_HOUR}|noon|midday|midnight)\b(?! (?:and a half )?(?:hour|minute|day|week|month|year)s?\b)"
    rf"(?: o['\u2019]clock)?(?: in the (?:morning|afternoon|evening)| at night)?"
    rf"|\b{_HOUR} o['\u2019]clock\b(?: in the (?:morning|afternoon|evening)| at night)?"
    rf"|\b{_HOUR} (?:in the (?:morning|afternoon|evening)|at night)\b)"
    r"|(?P<date>\b\d{4}-\d\d-\d\d\b)|(?P<season>\b(?:19|20)\d\d[-–/]\d\d\b(?![-–/\d]))"
    r"|(?P<share>(?<![\w/])\d{1,2}/\d{1,3}(?![\w/]))"
    # An identifier is a name and no figure: "CVE-2021-44228", "2.15.0", "SHA-256", "2016/679", "v2", "07/01/2018".
    r"|(?P<id>(?!(?:mid|pre|post|early|late|since)-\d)\b[^\W\d_]+[-_./]?\d[\w./-]*\w\b|\b[^\W\d_]{1,8}\d\b"
    r"|\b\d+(?:\.\d+){2,}\b|\b\d+[/_]\d[\w/]*)"
    r"|(?P<number>(?:(?<![\w)\]])[-−])?(?:\d{1,3}(?:,\d{3})+(?!\d)|\d+)(?:\.\d+)?)"
    r"|(?P<sign>US\$|[$€£¥%]|°\s?[CF]\b)|(?P<word>[^\W\d_]+(?:/s)?)|(?P<mark>[^\s\w])",
    re.IGNORECASE)
_YEAR = re.compile(r"(?:1[5-9]|20)\d\d")
_EIGHT_DIGITS = Context(prec=8)  # 36 inches are three feet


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
    return _SYMBOLS.get(word) or UNITS.get(word.lower().removesuffix("s")) or UNITS.get(word.lower())


def _powered(power: str, unit: tuple[str, Decimal]) -> tuple[str, Decimal]:
    """ "Square metres", and "cubic metres" as litres."""
    name, factor = unit
    if power == "square":
        return f"square {name}", factor ** 2
    return ("litre", 1000 * factor ** 3) if name == "metre" else (f"cubic {name}", factor ** 3)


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
    if [word.lower() for word in words[at + used:at + used + 3]] in (["and", "a", "half"],
        ["and", "a", "quarter"]) and last:
        return total + current + (Decimal("0.5") if words[at + used + 2].lower() == "half"
                                  else Decimal("0.25")), used + 3
    return (total + current, used) if last else None


def _clock(text: str) -> Decimal:
    """Minutes since midnight."""
    text = text.lower()
    text = re.sub("(?<= )(?:noon|midday)", "12 pm", text).replace(" midnight", " 12 am")
    hour = re.search(rf"\b{_HOUR}(?!\d)", re.sub(r"^.*(?:past|to) ", "", text))[0]
    hours, minutes = int(_SMALL.get(hour, 0) or hour), int((re.search(r"[:.](\d\d)", text) or [0, 0])[1])
    if part := re.search(r"([ap])\.?m\b|(morning)|(afternoon|evening|night)", text):
        hours = hours % 12 + (12 if part[1] == "p" or part[3] else 0)
    if said := re.search(r"(half|quarter|([\w-]+) minutes) (past|to) ", text):
        first, second = (said[2] or "").partition("-")[::2]
        minutes = {"half": 30, "quarter": 15}.get(said[1]) or (
            int(_SMALL.get(first, 0) or first) + _SMALL.get(second, 0))
        minutes *= 1 if said[3] == "past" else -1
    return Decimal((60 * hours + minutes) % 1440)


def _age(figure: Figure, behind: str) -> Figure:
    """ "Aged three" is three years old."""
    return replace(figure, unit="month", value=12 * figure.value) if behind == "aged" and not figure.unit else figure


def read_figures(sentence: str) -> list[Figure]:
    """The figures in their order. "One" is a figure too, so whoever compares has to know that it often is none."""
    found = list(_TOKEN.finditer(sentence))
    words = [token[0] for token in found]

    def figure(unit: str, value: Decimal, first: int, last: int, weak: bool = False) -> Figure:
        start, end = found[first].start(), found[last].end()
        text = sentence[start:end]
        weak = weak or not re.search(r"\d", text) and bool(
            value == 1 or unit in ("", "ordinal") and value in (0, 2, 3) or re.fullmatch("one [a-z]+", text.lower()))
        return Figure(unit, +value.normalize(_EIGHT_DIGITS), text, start, end, weak)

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
            name, factor = _powered(near[0], unit)
            return figure(name, value * factor, first, after + 1), after + 2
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
            hours = 0
            if unit[0] == "watt":  # "75 kilowatt-hours", "75 kilowatt hours"
                rest = [word.lower() for word in words[after + 1:after + 3]]
                hours = 2 if rest in (["-", "hour"], ["-", "hours"]) else int(rest[:1] in (["hour"], ["hours"]))
            return figure("watt-hour" if hours else unit[0], value * unit[1], first, after + hours), after + hours + 1
        if _YEAR.fullmatch(words[first]) and after == first + 1:
            return figure("year", value, first, first), after
        last = after - 1 if words[after - 1] != "-" and words[after - 1].lower() not in _BETWEEN else after - 2
        return figure("", value, first, max(last, first)), last + 1

    figures: list[Figure] = []
    at = 0
    while at < len(found):
        kind, word = found[at].lastgroup, words[at].lower()
        behind = words[at - 1].lower() if at else ""
        ahead, *more = [word.lower() for word in words[at + 1:at + 7]] or [""]
        #: What a word stands for: the unit, the value, how many tokens after it belong to it, and whether it is vague.
        meant: tuple | None = None
        step = 1
        if kind == "clock":
            meant = "clock", _clock(word), 0
        elif kind == "date":
            meant = "date", Decimal(word.replace("-", "")), 0
        elif kind == "season":  # "2016-17"
            figures += [figure("year", Decimal(word[:4]), at, at),
                        figure("year", Decimal(word[:2] + word[-2:]), at, at)]
        elif kind == "share":  # "7/10" and "1/2", but "the ports 80/443"
            one, other = map(Decimal, word.split("/"))
            if one < other <= 100:
                meant = "percent", (100 * one / other).quantize(Decimal("0.1")), 0
            elif word != "24/7":
                figures += [figure("", one, at, at), figure("", other, at, at)]
        elif kind == "number":
            value = Decimal(word.replace(",", "").replace("−", "-"))
            if ahead == "s" and (_YEAR.fullmatch(word) or behind in ("the", "his", "her", "their")):
                meant = "decade", value - 1900 if 1900 <= value < 2000 else value, 1  # "the 1990s", "the 90s"
            elif ahead in ("st", "nd", "rd", "th"):
                meant = "ordinal", value, 1
            else:
                got, after = measured(value + _PIECES.get(ahead, 0), at, at + (2 if ahead in _PIECES else 1))
                figures.append(_age(got, behind))
                step = after - at
        elif word in _DECADES and behind in ("the", "his", "her", "their", "early", "late"):
            meant = "decade", Decimal(_DECADES[word]), 0
        elif word == "fortnightly":
            meant = "time", UNITS["fortnight"][1], 0
        elif word == "every" and ahead in ("other", "second") and (
                unit := UNITS["week"] if {*more[:1]} & _WEEKDAYS else _unit("".join(more[:1]))):  # "every other day"
            meant = unit[0], 2 * unit[1], 2
        elif word in ("first", "last", "final") and [ahead, *more[:1]] == ["day", "of"] and (
                month := "".join(words[at + 3:at + 4])) in _MONTHS and (word == "first" or month[:3] in _LAST_DAY):
            meant = "day", Decimal(1 if word == "first" else _LAST_DAY[month[:3]]), 2  # "the last day of March"
        elif word == "quarter" and behind not in _SMALL and (
                size := next((n for n, end in ((1, ["hour"]), (2, ["-", "hour"]), (3, ["of", "an", "hour"]))
                              if [ahead, *more][:n] == end), 0)):  # "every quarter of an hour"
            meant = "time", Decimal(900), size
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
            extra = word in ("a", "an") and ahead in ("additional", "extra", "further") and (
                bool(more) and more[0] in UNITS)
            time = UNITS.get(more[0] if extra else ahead) if word in ("a", "an", "another") else None
            of, whole, *_ = [*more[1 if ahead == "-" else 0:][:3], "", ""]
            whole = "".join(more[1 if ahead == "-" else 0:][2:3]) if of == "of" and whole in ("a", "an") else ""
            year = _spelled(words, at + 1) if 15 <= _SMALL.get(word, 0) <= 20 and 10 <= _SMALL.get(ahead, 0) else None
            piece = _unit("".join(more[1:2]) if follows == "-" else follows) if part in ("half", "quarter") else None
            if one and piece and piece[0] not in ("", "times"):  # "a half-hour break", "a quarter mile"
                meant = piece[0], piece[1] / _PARTS[part], 3 if follows == "-" else 2
            elif share and (one or _SMALL.get(word)) and (unit := _unit(whole)):  # "three quarters of an hour"
                size = (unit[1] * _SMALL.get(word, 1) / share).quantize(Decimal("0.001"))
                meant = unit[0], size, 5 if ahead == "-" else 4
            elif year and words[at + 1 + year[1]:][:1] != ["-"]:  # "nineteen forty-five"
                meant = "year", 100 * _SMALL[word] + year[0], year[1]
            elif share and (one or _SMALL.get(word)):  # "two-thirds of them", or only "a quarter"
                value = Decimal(100 * _SMALL.get(word, 1)) / share
                meant = "percent", value.quantize(Decimal("0.1")), 2 if ahead == "-" else 1, (
                    word == "a" and part == "quarter" and follows != "of")
            elif word == "half" and ahead in ("a", "an", "-") and (unit := _unit("".join(more[:1]))):
                meant = unit[0], unit[1] / 2, 2  # "half an hour", "a half-hour"
            elif word == "half" and (unit := _unit(ahead)):  # "every half hour"
                meant = unit[0], unit[1] / 2, 1
            elif time and more[:2] == ["and", "a"] and more[2:3] in (["half"], ["quarter"]):
                meant = time[0], time[1] * Decimal("1.5" if more[2] == "half" else "1.25"), 4
            elif word in UNITS and [ahead, *more[:1]] == ["and", "a"] and more[1:2] in (["half"], ["quarter"]):
                meant = UNITS[word][0], UNITS[word][1] * Decimal("1.5" if more[1] == "half" else "1.25"), 3
            elif word == "half" and ahead == "a" and more[:1] and more[0] in (*_SCALES, "dozen", "square", "cubic"):
                # "half a million litres"
                got, after = measured(Decimal(6), at, at + 3) if more[0] == "dozen" else (
                    measured(Decimal("0.5"), at, at + 2))
                figures.append(got)
                step = after - at
            elif time and time[0] in ("time", "month") and (
                    word == "another" or behind in _BEFORE_A_UNIT or more[:1] in _AFTER_A_UNIT
                    or extra or ahead == "fortnight" and behind not in ("once", "twice", "times")):
                meant = *time, 2 if extra else 1, True
            elif word == "half":
                meant = "percent", Decimal(50), 0
            elif word == "second" and (behind in ("per", "each", "every") or behind == "a" and not ahead.isalpha()):
                pass
            elif _SMALL.get(word, 0) >= 20 and ahead == "-" and (
                    _ORDINALS.get("".join(more[:1]), 10) < 10):  # "twenty-first"
                meant = "ordinal", Decimal(_SMALL[word] + _ORDINALS[more[0]]), 2
            elif word in _ORDINALS:
                meant = "ordinal", Decimal(_ORDINALS[word]), 0
            elif word in ("noon", "midday", "midnight"):
                meant = "clock", Decimal(0 if word == "midnight" else 720), 0
            elif word == "pair":
                meant = "", Decimal(2), 0
            elif not (word == "one" and behind in ("no", "any", "every", "some")) and (got := _spelled(words, at)):
                result, after = measured(got[0], at, at + got[1])
                figures.append(_age(result, behind))
                step = after - at
        if meant:
            unit_name, value, others, *vague = meant
            figures.append(figure(unit_name, value, at, at + others, *vague))
            step = others + 1
        at += step
    for n, one in enumerate(figures):
        if one.unit in ("", "ordinal") and 1 <= one.value <= 31 and one.value % 1 == 0 and (
                _DAY_MONTH.match(sentence, one.end) or _MONTH_DAY.search(sentence, 0, one.start)
                and (one.unit or _AFTER_A_DAY.match(sentence, one.end))):
            figures[n] = replace(one, unit="day", weak=False)  # "3 May", "May 3rd" and "the third of May"
    # "From the first through the fifteenth of July" has two days.
    for n in range(len(figures) - 1, 0, -1):
        first, second = figures[n - 1], figures[n]
        if first.unit == "ordinal" and second.unit == "day" and re.fullmatch(
                r"\s*(?:to|and|or|through|until|till|[-–—])\s*(?:the\s*)?", sentence[first.end:second.start]):
            figures[n - 1] = replace(first, unit="day", weak=False)
    # "Two hours and seven minutes" are 127 minutes.
    for n in range(len(figures) - 1, 0, -1):
        first, second = figures[n - 1], figures[n]
        if first.unit not in ("time", "month", "foot", "gram") or not re.fullmatch(
                r"\s*(?:and\s+)?", sentence[first.end:second.start]):
            continue
        part = {"a half": Decimal("0.5"), "a quarter": Decimal("0.25")}.get(second.text.lower(), Decimal(0))
        more = part * _factor(first)
        if not more and first.unit == second.unit and _factor(first) > max(second.value, _factor(second)):
            more = second.value
        if more:
            figures[n - 1:n + 1] = [replace(first, value=(first.value + more).normalize(), end=second.end,
                                            text=sentence[first.start:second.end], weak=False)]
    # "10 to 20 percent" are 10 percent and 20 percent.
    for n in range(len(figures) - 1, 0, -1):
        first, second = figures[n - 1], figures[n]
        if not first.unit and second.unit not in ("year", "ordinal") and re.fullmatch(
                r"\s*(?:to|and|or|[-–—])\s*", sentence[first.end:second.start]):
            value = first.value * _factor(second)
            if second.unit == "clock":  # "7 to 9 in the morning"
                value = 60 * first.value + (720 if second.value >= 720 and first.value < 12 else 0)
            figures[n - 1] = replace(first, unit=second.unit, value=value.normalize())
    return figures


def _factor(figure: Figure) -> Decimal:
    """What its scale and its unit make of the number: 1,000 for "2 km", a million for "$2 million"."""
    factor, power = Decimal(1), ""
    for word in re.findall(r"[^\W\d_]+", figure.text):
        unit = _unit(word) or ("", Decimal(1))
        factor *= _SCALES.get(word.lower(), 1) * (_powered(power, unit) if power else unit)[1]
        power = word.lower() if word.lower() in ("square", "cubic") else ""
    return factor
