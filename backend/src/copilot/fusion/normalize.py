"""Deterministic normalization for the Fact Store write gate and the verifier. No model calls.

Handles the spoken forms found in our transcripts (docs/data/TRANSCRIPT_DIGESTS.md):
- numbers in words: "sixty-six hundred" -> 6600, "a hundred and sixty" -> 160
- colloquial pairs: "seven forty" -> 7.40 or 740, "one ninety-two" -> 1.92 or 192, "two oh two" -> 2.02 or 202,
  "nineteen sixty-six" -> 1966; the unit decides which reading is the value, the others stay candidates
- spelled ids: "one E S Y, one one six one, ..." -> 1ESY1161...; "one"/"oh" next to letters also give I/O candidates
- dates: "Seventeenth of March, nineteen sixty-six" -> 1966-03-17
- quotes: whitespace, case, curly quotes and dashes are normalized before the verbatim check

We tested text2num (alpha2digit) on these phrases: it splits colloquial pairs ("7 40"), ignores "two oh two" and
mangles spelled ids, so this module is our own (decision logged in docs/DECISIONS.md).
"""
from __future__ import annotations

import itertools
import re
import unicodedata
from dataclasses import dataclass, field
from typing import Any

from copilot.fusion.localized import LOCAL_CORRECTION, LOCAL_NOT_NUMBER, measurement_text, needs_quantity_review

UNITS = {
    "zero": 0, "oh": 0, "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8,
    "nine": 9,
}
TEENS = {
    "ten": 10, "eleven": 11, "twelve": 12, "thirteen": 13, "fourteen": 14, "fifteen": 15, "sixteen": 16,
    "seventeen": 17, "eighteen": 18, "nineteen": 19,
}
TENS = {
    "twenty": 20, "thirty": 30, "forty": 40, "fourty": 40, "fifty": 50, "sixty": 60, "seventy": 70, "eighty": 80,
    "ninety": 90,
}
SCALES = {"thousand": 1000, "million": 1_000_000}
NUMBER_WORDS = set(UNITS) | set(TEENS) | set(TENS) | set(SCALES) | {"hundred"}

ORDINALS = {
    "first": 1, "second": 2, "third": 3, "fourth": 4, "fifth": 5, "sixth": 6, "seventh": 7, "eighth": 8, "ninth": 9,
    "tenth": 10, "eleventh": 11, "twelfth": 12, "thirteenth": 13, "fourteenth": 14, "fifteenth": 15,
    "sixteenth": 16, "seventeenth": 17, "eighteenth": 18, "nineteenth": 19, "twentieth": 20, "thirtieth": 30,
}
MONTHS = {
    m: i + 1
    for i, m in enumerate(
        ["january", "february", "march", "april", "may", "june", "july", "august", "september", "october",
         "november", "december"]
    )
}

# Units where a colloquial pair is read as a decimal ("seven forty" metres = 7.40). Everything else reads as
# one number ("one ninety-two" centimetres = 192, "nineteen sixty-six" = 1966).
DECIMAL_PAIR_UNITS = {"m", "kwp", "kw", "t"}
# Units where "48,213" / "48.213" is read as the smaller number (48.213): 48,213 MWh would be 48 GWh, which no house
# uses, while 48.213 MWh = 48,213 kWh is a normal reading. The other reading stays a candidate.
SMALLER_READING_UNITS = {"mwh"}

# unit conversions into a topic's unit: (given, topic) -> factor. Lower-case canonical unit names.
UNIT_FACTORS = {
    ("cm", "m"): 0.01, ("mm", "m"): 0.001, ("m", "cm"): 100, ("mm", "cm"): 0.1,
    ("w", "kw"): 0.001, ("w", "kwp"): 0.001, ("wp", "kwp"): 0.001, ("kw", "kwp"): 1, ("kwh", "kwh"): 1, ("mwh", "kwh"): 1000,
    ("wh", "kwh"): 0.001,
    ("litre", "l"): 1, ("liter", "l"): 1, ("litres", "l"): 1, ("liters", "l"): 1, ("°", "deg"): 1,
    ("degree", "deg"): 1, ("degrees", "deg"): 1, ("metre", "m"): 1, ("meter", "m"): 1, ("metres", "m"): 1,
    ("meters", "m"): 1, ("centimetres", "cm"): 1, ("centimeters", "cm"): 1,
}

# Unit words as they are said or written after a number -> canonical unit. Longest phrases first.
# A unit word counts only right after a number, a digit ("7.4 m", "48,213 kWh") or a number word ("seventy
# centimetres", "one and a half metres"), so nouns like "the meter cupboard" or "I'm" are never read as units.
_AFTER_NUMBER = r"(?:(?<=\d)|\b(?:" + "|".join(sorted(NUMBER_WORDS | {"half"}, key=len, reverse=True)) + r"))\s?-?\s?"
# "meter" (and bare m, w, l) only right after a digit: in speech "meter" is the electricity meter ("one meter for the
# whole house", "two meters in here", "three meter slots"), while a distance is said as "metres" ("two metres wide").
_AFTER_DIGIT = r"(?<=\d)\s?-?\s?"
_UNIT_WORDS: list[tuple[re.Pattern, str]] = [
    (re.compile(after + r"(?P<u>" + p + r")\b"), u) for p, u, after in [
        (r"kilowatt[ -]?hours?|kwh", "kwh", _AFTER_NUMBER), (r"megawatt[ -]?hours?|mwh", "mwh", _AFTER_NUMBER),
        (r"watt[ -]?hours?|wh", "wh", _AFTER_NUMBER), (r"kilowatt[ -]?peak|kwp", "kwp", _AFTER_NUMBER),
        (r"watt[ -]?peak|wp", "wp", _AFTER_NUMBER), (r"kilowatts?|kw", "kw", _AFTER_NUMBER),
        (r"watts?", "w", _AFTER_NUMBER), (r"w", "w", _AFTER_DIGIT),
        (r"centimet(?:re|er)s?|cm", "cm", _AFTER_NUMBER), (r"millimet(?:re|er)s?|mm", "mm", _AFTER_NUMBER),
        (r"metres?", "m", _AFTER_NUMBER), (r"meters?|m", "m", _AFTER_DIGIT),
        (r"lit(?:re|er)s?", "l", _AFTER_NUMBER), (r"l", "l", _AFTER_DIGIT),
        (r"degrees?|deg", "deg", _AFTER_NUMBER),
    ]
]


def unit_in_text(text: str) -> str | None:
    """The unit said with a number ('seventy centimetres' -> 'cm', '7.4 m' -> 'm'), or None. Several different
    units give None: the caller must not guess."""
    t = norm_text(str(text)).replace("°", " deg ")
    found: set[str] = set()
    for pattern, unit in _UNIT_WORDS:
        if pattern.search(t):
            found.add(unit)
            t = pattern.sub(" ", t)  # 'kilowatt hours' must not also count as 'kilowatt'
    return found.pop() if len(found) == 1 else None


_UNIT_NOUNS = re.compile(
    r"\b(?:kilowatt[ -]?hours?|megawatt[ -]?hours?|watt[ -]?hours?|kilowatt[ -]?peak|watt[ -]?peak|kilowatts?|watts?"
    r"|kwh|mwh|kwp|centimet(?:re|er)s?|millimet(?:re|er)s?|metres?|lit(?:re|er)s?|degrees?|cm|mm)\b")
_METER_AFTER_NUMBER_WORD = re.compile(
    r"\b(?:" + "|".join(sorted(NUMBER_WORDS | {"half"}, key=len, reverse=True)) + r")\s?-?\s?meters?\b")


# Spelled-out unit words anywhere in a text, number or not -> canonical unit (bare letters m, w, l left out: "I'm").
_LOOSE_UNITS: list[tuple[str, str]] = [
    (r"kilowatt[ -]?hours?|kwh", "kwh"), (r"megawatt[ -]?hours?|mwh", "mwh"), (r"watt[ -]?hours?|wh", "wh"),
    (r"kilowatt[ -]?peak|kwp", "kwp"), (r"watt[ -]?peak|wp", "wp"), (r"kilowatts?|kw", "kw"), (r"watts?", "w"),
    (r"centimet(?:re|er)s?|cm", "cm"), (r"millimet(?:re|er)s?|mm", "mm"), (r"met(?:re|er)s?", "m"),
    (r"lit(?:re|er)s?", "l"), (r"degrees?|deg", "deg"),
]
_LOOSE_UNIT_WORDS: list[tuple[re.Pattern, str]] = [(re.compile(r"\b(?:" + p + r")\b"), u) for p, u in _LOOSE_UNITS]


def units_mentioned(text: str) -> set[str]:
    """Canonical units of every unit word in the text, tied to a number or not."""
    t = norm_text(str(text)).replace("°", " deg ")
    found: set[str] = set()
    for pattern, unit in _LOOSE_UNIT_WORDS:
        if pattern.search(t):
            found.add(unit)
            t = pattern.sub(" ", t)  # 'kilowatt hours' must not also count as 'kilowatt'
    return found


_NUMBER_START = r"(?:\d|\b(?:" + "|".join(sorted(NUMBER_WORDS | {"half"}, key=len, reverse=True)) + r")\b)"
# across any punctuation: a transcript writes a pause as a full stop ("Metre. Ninety." is still 1.90 m)
_UNIT_THEN_NUMBER = re.compile(
    r"\b(?:" + "|".join(p for p, _ in _LOOSE_UNITS) + r")\b[\s,.;:!?-]+" + _NUMBER_START)


# a unit abbreviation right before digits is a label, not a unit waiting for a second number: "kWh 48213" on a meter
# display or in speech, "kW 24" on a boiler plate
_LABEL_BEFORE_DIGITS = re.compile(r"(?:kwh|mwh|wh|kwp|wp|kw|cm|mm|deg)\s*\d")


def unit_then_number(text: str) -> bool:
    """True when a unit word is directly followed by another number: "a metre twenty" (1.20 m), "metre ninety",
    "Metre. Ninety.", "a kilowatt twenty". The number before the unit and the one after it form one value, so
    neither may be read alone. A unit abbreviation right before digits is a label ("kWh 48213"), not such a unit."""
    t = norm_text(str(text)).replace("°", " deg ")
    return any(not _LABEL_BEFORE_DIGITS.match(t, hit.start()) for hit in _UNIT_THEN_NUMBER.finditer(t))


# "a metre twenty", "one metre twenty", "1 m 20", "Metre. Ninety.", "a kilowatt twenty": a length or power unit followed
# by a number under 100 is ONE value (1.20 m), whichever spelling and whatever `unit` the extractor declares. Only on
# topics measured in m, cm, kW or kWp: "Meter 48213" (the electricity meter) and "In metres? 2019 we built it" keep
# their number on reading and year topics, and a number of 100 or more after the unit is never its decimal part.
COMPOUND_TOPIC_UNITS = {"m", "cm", "kw", "kwp"}
_WORDS_UNDER_100 = (r"(?:(?:" + "|".join(sorted(TENS, key=len, reverse=True)) + r")(?:[\s-]+(?:"
                    + "|".join(sorted(set(UNITS) - {"oh", "zero"}, key=len, reverse=True)) + r"))?|"
                    + "|".join(sorted(set(TEENS) | set(UNITS) - {"oh"}, key=len, reverse=True)) + r")\b")
# the whole number after the unit must stay under 100: "two fifty" (250) after "Meters," is not a decimal part
_SMALL_RUN = (r"(?:\d{1,2}(?![.,]?\d)|" + _WORDS_UNDER_100 + r")(?![\s-]+(?:"
              + "|".join(sorted(NUMBER_WORDS, key=len, reverse=True)) + r")\b)")
_COMPOUND_UNIT_WORD = r"(?:met(?:re|er)s?|kilowatt[ -]?peak|kwp|kilowatts?|kw)"
_NUMBER_END = r"(?:\d|\b(?:" + "|".join(sorted(NUMBER_WORDS | {"half"}, key=len, reverse=True)) + r"))"
_NUMBER_BEFORE = re.compile(_NUMBER_END + r"\s?-?\s?$")  # a number ends right here (searched up to a position)
# between the unit and its second number: any punctuation, brackets or a slash ("a metre (twenty)", "metre/twenty"),
# spoken fillers ("a metre, uh, twenty"), "and"/"plus"; the second number may start with "point" ("a metre point
# two" is 1.2 m, not 2)
_COMPOUND_SEP = r"[\s,.;:!?()\[\]/-]+"
_FILLER = r"(?:uh|um|erm|er|ah|eh|hm)"
_SECOND_NUMBER = r"(?:" + _SMALL_RUN + r"|point\b)"
# a unit not tied to a number before it ("a metre twenty", "Metre. Ninety.", "a meter and twenty")
# spelled-out words only: an abbreviation in front of a number is a label ("Boiler kW 24, 2005", "in kW, 11")
_COMPOUND_UNIT = re.compile(r"\b(?:met(?:re|er)s?|kilowatt[ -]?peak|kilowatts?)\b" + _COMPOUND_SEP
                            + r"(?:" + _FILLER + _COMPOUND_SEP + r")*(?:(?:and|plus)\s+)?" + _SECOND_NUMBER)
# a unit tied to its number, then only a space and a small number ("one metre twenty", "1 m 20", "1 metre 20");
# a comma or full stop ends the value ("thirty-five kilowatt, 1997", "Seven metres, 2 meters from the fence")
_TIED_COMPOUND_UNIT = re.compile(_NUMBER_END + r"\s?-?\s?(?:" + _COMPOUND_UNIT_WORD + r"|(?<=\d)m|(?<=\d\s)m)\b\s+"
                                 + r"(?:" + _FILLER + r"\s+)*" + _SECOND_NUMBER)


def _without_tied_units(t: str) -> str:
    """Units right after their number masked with '|' of the same length (positions stay valid): such a unit closes
    its number and must not start a compound with the next one."""
    for pattern, _ in _UNIT_WORDS:
        t = pattern.sub(lambda m: "|" * len(m.group(0)), t)
    return t


def _compound_spans(text: str, topic_unit: str | None) -> list[tuple[int, int]]:
    if (topic_unit or "").lower() not in COMPOUND_TOPIC_UNITS:
        return []
    t = norm_text(str(text)).replace("°", " deg ")
    spans = [m.span() for m in _TIED_COMPOUND_UNIT.finditer(t)]
    spans += [m.span() for m in _COMPOUND_UNIT.finditer(_without_tied_units(t))]
    return sorted(spans)


def compound_unit_value(text: str, topic_unit: str | None) -> str | None:
    """The "unit then a number under 100" phrase in the text ("metre twenty", "one metre twenty"), or None, on topics
    measured in m, cm, kW or kWp. Such a value cannot be read safely from the words: refuse it rather than store
    20 m for 1.20 m."""
    spans = _compound_spans(text, topic_unit)
    if not spans:
        return None
    t = norm_text(str(text)).replace("°", " deg ")
    return t[spans[0][0]:spans[0][1]]


def strip_compound_units(quote: str, topic_unit: str | None) -> str:
    """The quote without its "unit then number" phrases, for the round-trip check: "a metre twenty" must not verify
    20 (with `unit: m`), "one metre twenty" neither 1 nor 20, while other numbers in the same quote still count."""
    t = norm_text(str(quote)).replace("°", " deg ")
    parts, pos = [], 0
    for start, end in _compound_spans(quote, topic_unit):
        if start >= pos:  # tied and untied matches may overlap; one cut each
            parts += [t[pos:start], " | "]
            pos = end
    return "".join(parts) + t[pos:]


def meter_after_number_word(text: str) -> bool:
    """True for "meter(s)" right after a number word: "two meters in here", "one meter for the whole house" are
    electricity meters in our transcripts (a distance is said as "metres"), so the value is not a distance."""
    return bool(_METER_AFTER_NUMBER_WORD.search(norm_text(str(text))))


def stray_unit_word(text: str) -> str | None:
    """A unit word the value's number cannot be tied to, or None. Such a value is refused, never guessed:
    'Two. Metres.' or 'a metre twenty' (no number right before the unit) would lose the unit and be read in the
    topic's unit (2 cm, 20 cm); 'two meters' may be two electricity meters or a distance. The noun 'meter' alone
    ('the meter cupboard door sixty') is not a unit word."""
    t = norm_text(str(text)).replace("°", " deg ")
    hit = _METER_AFTER_NUMBER_WORD.search(t)
    if hit:
        return hit.group(0)
    for pattern, _ in _UNIT_WORDS:
        t = pattern.sub(" ", t)  # units right after a number are fine
    hit = _UNIT_NOUNS.search(t)
    return hit.group(0) if hit else None


def unit_factor(given: str | None, topic_unit: str | None) -> float | None:
    """Factor that converts a value in `given` into `topic_unit`; 1 when equal or either is missing; None when the
    two units cannot be converted."""
    if not given or not topic_unit or given.lower() == topic_unit.lower():
        return 1.0
    return UNIT_FACTORS.get((given.lower(), topic_unit.lower()))


def quote_conversion_factors(quote: str, topic_unit: str | None) -> set[float]:
    """Factors the round-trip check may apply for this quote: 1, plus the conversion of each unit the quote names into
    the topic's unit. A quote that names no unit falls back to every conversion into the topic's unit (the extractor
    may have declared the unit in the `unit` field, which the stored fact does not keep)."""
    # "meter(s)" with no number right before it is the device ("Seventy from the meter box"), not a unit the quote
    # names, so it must not hide the unit the extractor declared in `unit`; "seven meters" still names metres
    t = norm_text(str(quote))
    named = units_mentioned(re.sub(
        r"\bmeters?\b", lambda m: m.group(0) if _NUMBER_BEFORE.search(t, 0, m.start()) else " ", t))
    if not named:
        return conversion_factors(topic_unit)
    return {1.0} | {f for u in named if (f := unit_factor(u, topic_unit)) is not None}


# Units of another kind of quantity right after a number: an area, a volume, a share. They convert into no topic's
# unit, so their number is never a reading ("0.3 cubic metres" is not 0.3 l, "fifty percent" is not a 50 deg pitch).
# norm_text (NFKC) writes m² and m³ as m2 and m3; their 2 and 3 are not numbers either.
_OTHER_KIND_UNITS: list[tuple[re.Pattern, str | None]] = [
    (re.compile(_AFTER_NUMBER + r"(?P<u>(?:square|cubic|sq)\s?met(?:re|er)s?\b|sq\s?m\b|sqm\b|per\s?cent\b|%)"), "other"),
    (re.compile(_AFTER_DIGIT + r"(?P<u>m[23])(?!\d)"), "other"),
    (re.compile(_AFTER_NUMBER + r"(?P<u>(?:lux|lx|hours?)\b)"), "other"),
]
# A unit word standing alone right after a number's clause: "Seventy. Centimetres.", "Sixty-six hundred. Kilowatt
# hours." (a pause written as a full stop). It belongs to that number. The unit nouns are stray_unit_word's: the noun
# "meter" alone is not one. Its unit is read from the word (None here).
_UNIT_ALONE_AFTER_NUMBER: list[tuple[re.Pattern, str | None]] = [
    (re.compile(_NUMBER_END + r"[.,;:!?]+\s+(?P<u>" + _UNIT_NOUNS.pattern + r")(?=\s*(?:[.,;:!?]|$))"), None),
]


# Two numbers joined as a range or a pair share the unit said after the second: "fourteen or sixteen centimetres",
# "a sixteen or a nineteen kilowatt unit", "ten to twelve metres", "seventy maybe eighty centimetres", "70-80 cm",
# "70/80 cm", "3x4 m", "three by four metres", "between seventy and eighty centimetres". A bare "and" does not: "the
# roof is about 35 and 10 metres long" names two things.
_RANGE_SEP = re.compile(r"\s(?:or\s+maybe|or|maybe|to|by|x)\s+(?:an?\s+)?|\s?[-/x]\s?")
_BETWEEN = re.compile(r"\bbetween\s+(.+?)\s+and\s+(.+)$")


def _shares_next_unit(chunk: str) -> bool:
    """True when the text ends with two numbers joined as a range or a pair (_RANGE_SEP, _BETWEEN): the unit right
    after the second then belongs to the first too."""
    tail = chunk.strip()[-120:]  # only the end matters; keeps a long quote linear
    mentions = find_numbers(tail)
    if len(mentions) < 2:
        return False

    def last_number(x: str) -> bool:  # x is exactly the last number of the chunk ("five" is not "twenty-five")
        found = find_numbers(x)
        return (len(found) == 1 and found[0].text == mentions[-1].text and bool(re.match(_NUMBER_START, x))
                and bool(_NUMBER_BEFORE.search(x)))

    between = _BETWEEN.search(tail)
    if between and last_number(between[2]) and len(find_numbers(between[1])) == 1 and _NUMBER_BEFORE.search(between[1]):
        return True
    return any(_NUMBER_BEFORE.search(tail, 0, m.start()) and last_number(tail[m.end():]) for m in _RANGE_SEP.finditer(tail))


def _bound_units(t: str) -> list[tuple[int, int, str, bool]]:
    """(start, end, unit, weak) of every unit word in the normalized text that belongs to the number right before it.
    `weak`: a unit alone after a pause ("2019. Metres?") or "meter(s)" (in speech often the device, "the 2019 meter");
    on a topic without a unit (a year, a count) such a word does not take the number's plain reading away."""
    found = []

    def mask(m: re.Match, unit: str | None, weak: bool) -> str:
        s, e = m.span("u")
        u = m.group("u")
        found.append((s, e, unit or next(iter(units_mentioned(u))), weak or u.startswith("meter")))
        return m.group(0)[:s - m.start()] + "|" * (e - s)  # 'kilowatt hours' must not also count as 'kilowatt'

    for pattern, unit in [*_OTHER_KIND_UNITS, *_UNIT_WORDS, *_UNIT_ALONE_AFTER_NUMBER]:
        weak = pattern is _UNIT_ALONE_AFTER_NUMBER[0][0]
        t = pattern.sub(lambda m, unit=unit, weak=weak: mask(m, unit, weak), t)  # one pass per pattern, same length
    return sorted(found)


# A number the speaker took back is no reading (docs/CHALLENGE.md, self-corrections): "Thirty-five degrees. Not forty."
# (never 40), "the end of two thousand, sorry, ... the end of 2005" (never 2000). "no" counts as a cue only with
# punctuation after it: "no insulation, 18 cm" still gives 18.
_NOT_NUMBER = re.compile(r"\bnot\s+(?:\d+(?:[.,]\d+)*|(?:(?:" + "|".join(sorted(NUMBER_WORDS, key=len, reverse=True))
                         + r")\b[\s-]*)+)|" + LOCAL_NOT_NUMBER)
_CORRECTION_CUE = re.compile(r"\bno[,.!]|\bsorry\b|\bi mean\b|\bcorrection\b|" + LOCAL_CORRECTION)


def _without_retracted(t: str) -> str:
    """The normalized text without numbers the speaker took back: a number right after "not", and every number before
    the last correction cue that a number follows."""
    t = _NOT_NUMBER.sub(" | ", t)
    for cue in reversed(list(_CORRECTION_CUE.finditer(t))):
        if find_numbers(t[cue.end():]):
            return t[cue.end():]
    return t


def roundtrip_readings(quote: str, topic_unit: str | None, year: bool = False, *, include_retracted: bool = False,
                       ) -> list[tuple[set[float], set[float]]]:
    """(readings, factors) per number of the quote, for the round-trip check. A number said with its own unit
    ("seventy centimetres", "8000 watts", "Seventy. Centimetres.") is rescaled only by that unit's conversion into the
    topic's unit, and is no reading at all when the unit cannot convert ("nine kW" on a distance, "fifty percent" on a
    pitch, any unit on a topic without one). A number without a unit uses the quote-level factors: "About three from
    the neighbour and the unit is 9 kW" still verifies 3 m, "seventy centimetres so 0.7 metres" no longer 70 m."""
    quote = measurement_text(quote)
    if needs_quantity_review(quote, check_separator=False):
        return []
    t = strip_compound_units(quote, topic_unit)
    if not include_retracted:
        t = _without_retracted(t)
    fallback = quote_conversion_factors(quote, topic_unit)
    out: list[tuple[set[float], set[float]]] = []

    def add(chunk: str, unit: str | None, weak: bool = False) -> None:
        mentions = find_numbers(chunk)
        if weak and not topic_unit:
            unit = None  # "Installed 2019. Metres?", "the 2019 meter" on a year topic: 2019 keeps its reading
        tied = {len(mentions) - 1} if unit is not None else set()  # the number right before the unit
        if tied and len(mentions) > 1 and _shares_next_unit(chunk):
            tied.add(len(mentions) - 2)
        for n, m in enumerate(mentions):
            if n in tied:
                f = unit_factor(unit, topic_unit) if topic_unit else None
                factors = {f} if f is not None else set()
            else:
                factors = fallback
            readings = _mention_readings(m, year)
            if factors and readings:
                out.append((readings, factors))

    pos = 0
    for start, end, unit, weak in _bound_units(t):
        add(t[pos:start], unit, weak)
        pos = end
    add(t[pos:], None)
    return out


def conversion_factors(topic_unit: str | None) -> set[float]:
    """Every factor a real unit conversion into `topic_unit` can apply (1 always). Used by the round-trip check."""
    out = {1.0}
    if topic_unit:
        out |= {f for (_, target), f in UNIT_FACTORS.items() if target == topic_unit.lower()}
    return out


# ---------------------------------------------------------------------------------------------------------- text


def norm_text(s: str) -> str:
    """Lowercase, unify quotes and dashes, collapse whitespace. Used for verbatim quote checks."""
    s = unicodedata.normalize("NFKC", s)
    s = s.replace("’", "'").replace("‘", "'").replace("“", '"').replace("”", '"')
    s = s.replace("–", "-").replace("—", "-").replace("…", "...")
    return re.sub(r"\s+", " ", s).strip().lower()


def quote_in(quote: str, source: str) -> bool:
    """True if the quote appears verbatim in the source text (after `norm_text`, edge punctuation ignored)."""
    q = norm_text(quote).strip(" .,!?;:\"'")
    if len(q) < 2:
        return False
    # whole words only: "no" must not match inside "I don't know"
    return re.search(r"(?<![\w])" + re.escape(q) + r"(?![\w])", norm_text(source)) is not None


def norm_enum(value: Any) -> str:
    return re.sub(r"[\s\-]+", "_", str(value).strip().lower())


def parse_bool(value: Any) -> bool | None:
    if isinstance(value, bool):
        return value
    s = str(value).strip().lower()
    if s in {"true", "yes", "y", "ja", "1", "present"}:
        return True
    if s in {"false", "no", "n", "nein", "0", "absent", "none"}:
        return False
    return None


def norm_id(value: Any) -> str:
    """Canonical id: uppercase, no spaces, dashes, dots, slashes or underscores."""
    return re.sub(r"[\s\-./_]", "", str(value)).upper()


def clean_number(v: float) -> int | float:
    return int(v) if float(v).is_integer() else round(float(v), 6)


# ------------------------------------------------------------------------------------------------------ numbers


@dataclass
class NumberMention:
    """One number said in text. `chunks` are the cardinals said in a row ("seven forty" -> [7, 40])."""

    text: str
    chunks: list[float]
    explicit_decimal: bool = False
    readings: dict[str, float] = field(default_factory=dict)  # single | concat | decimal

    def values(self) -> list[float]:
        out = list(dict.fromkeys(self.readings.values()))
        for c in self.chunks:
            if c not in out:
                out.append(c)
        return out

    def choose(self, unit: str | None = None, year: bool = False) -> tuple[float, list[float]]:
        """Pick the reading for this unit; the other readings become candidates."""
        if "alt" in self.readings and (unit or "").lower() in SMALLER_READING_UNITS:
            value = min(self.readings["single"], self.readings["alt"])
        elif "single" in self.readings:
            value = self.readings["single"]
        elif year and "concat" in self.readings:
            value = self.readings["concat"]
        elif (unit or "").lower() in DECIMAL_PAIR_UNITS and "decimal" in self.readings:
            value = self.readings["decimal"]
        else:
            value = self.readings.get("concat", self.chunks[0])
        if year and value < 100:
            value = 1900 + value if value > 30 else 2000 + value
        return value, [v for v in self.values() if v != value]


_TOKEN_RE = re.compile(r"\d+(?:[.,]\d+)*|[a-z]+|[^\sa-z\d]")


def _tokens(text: str) -> list[str]:
    return _TOKEN_RE.findall(norm_text(text).replace("-", " "))


def _parse_numeral(tok: str) -> list[float] | None:
    """'48,213' -> [48213, 48.213]; '7,40' -> [7.4]; '7.40' -> [7.4]; '1.8.0' (an OBIS code) -> None."""
    if tok.count(".") + tok.count(",") > 1:
        if re.fullmatch(r"\d{1,3}(,\d{3})+", tok) or re.fullmatch(r"\d{1,3}(\.\d{3})+", tok):
            return [float(re.sub(r"[.,]", "", tok))]
        return None
    m = re.fullmatch(r"(\d+)[.,](\d+)", tok)
    if not m:
        return [float(tok)]
    whole, frac = m.groups()
    decimal = float(f"{whole}.{frac}")
    if int(whole) == 0:
        return [decimal]  # 0,072 is a decimal, not a grouped integer 72.
    if len(frac) == 3 and "," in tok:
        return [float(whole + frac), decimal]  # thousands separator is the more common reading
    if len(frac) == 3:
        return [decimal, float(whole + frac)]  # "48.213" is ambiguous in German notation
    return [decimal]


class _ChunkParser:
    """Turns a run of number words into chunks. A new chunk starts when a word cannot continue the cardinal."""

    def __init__(self) -> None:
        self.chunks: list[float] = []
        self.total = 0
        self.cur: int | None = None
        self.last: str | None = None

    def _flush(self) -> None:
        if self.cur is not None or self.total:
            self.chunks.append(self.total + (self.cur or 0))
        self.total, self.cur, self.last = 0, None, None

    def feed(self, w: str) -> None:
        if w in UNITS:
            v = UNITS[w]
            if v and self.last in {"tens", "hundred", "scale"}:
                self.cur = (self.cur or 0) + v
                self.last = "unit"
            else:
                self._flush()
                self.cur, self.last = v, ("zero" if v == 0 else "unit")
        elif w in TEENS:
            if self.last in {"hundred", "scale"}:
                self.cur = (self.cur or 0) + TEENS[w]
            else:
                self._flush()
                self.cur = TEENS[w]
            self.last = "teen"
        elif w in TENS:
            if self.last in {"hundred", "scale"}:
                self.cur = (self.cur or 0) + TENS[w]
            else:
                self._flush()
                self.cur = TENS[w]
            self.last = "tens"
        elif w == "hundred":
            if self.last in {"unit", "teen", "tens", None}:
                self.cur = (self.cur or 1) * 100
                self.last = "hundred"
            else:
                self._flush()
                self.cur, self.last = 100, "hundred"
        elif w in SCALES:
            self.total += (self.cur or 1) * SCALES[w]
            self.cur, self.last = None, "scale"

    def result(self) -> list[float]:
        self._flush()
        return [float(c) for c in self.chunks]


def find_numbers(text: str) -> list[NumberMention]:
    """All numbers in a text, in order. Punctuation and other words separate mentions."""
    toks = _tokens(text)
    mentions: list[NumberMention] = []
    i = 0
    while i < len(toks):
        tok = toks[i]
        if tok[0].isdigit():
            vals = _parse_numeral(tok)
            if vals:
                m = NumberMention(text=tok, chunks=[vals[0]], readings={"single": vals[0]})
                for alt in vals[1:]:
                    m.readings["alt"] = alt
                mentions.append(m)
            i += 1
            continue
        starts_run = tok in NUMBER_WORDS or (tok == "a" and i + 1 < len(toks) and toks[i + 1] in {"hundred", "thousand"})
        if not starts_run:
            i += 1
            continue
        words: list[str] = []
        j = i
        decimal_digits = ""
        explicit_decimal = False
        while j < len(toks):
            t = toks[j]
            nxt = toks[j + 1] if j + 1 < len(toks) else ""
            if t in NUMBER_WORDS:
                words.append(t)
            elif t == "a" and nxt in {"hundred", "thousand"}:
                words.append("one")
            elif t == "and" and words and words[-1] in {"hundred", "thousand"} and nxt in NUMBER_WORDS:
                pass
            elif t == "point" and words and nxt in UNITS:
                k = j + 1
                while k < len(toks) and toks[k] in UNITS:
                    decimal_digits += str(UNITS[toks[k]])
                    k += 1
                explicit_decimal = True
                j = k
                break
            else:
                break
            j += 1
        parser = _ChunkParser()
        for w in words:
            parser.feed(w)
        chunks = parser.result()
        if chunks:
            m = NumberMention(text=" ".join(toks[i:j]), chunks=chunks, explicit_decimal=explicit_decimal)
            if explicit_decimal:
                head = chunks[:-1]
                m.chunks = head + [float(f"{int(chunks[-1])}.{decimal_digits}")]
                m.readings["single"] = m.chunks[-1]
            elif len(chunks) == 1:
                m.readings["single"] = chunks[0]
            else:
                digits = [str(int(c)) for c in chunks]
                m.readings["concat"] = float("".join(digits))
                rest = "".join(digits[1:])
                if 1 <= len(rest) <= 3:
                    m.readings["decimal"] = float(f"{digits[0]}.{rest}")
            if toks[j:j + 3] == ["and", "a", "half"] and not explicit_decimal and len(m.chunks) == 1:
                m.chunks = [m.chunks[0] + 0.5]
                m.readings = {"single": m.chunks[0]}
                m.text += " and a half"
                j += 3
                if j < len(toks) and (toks[j] in SCALES or toks[j] == "hundred"):  # "three and a half thousand"
                    m.chunks = [m.chunks[0] * (SCALES.get(toks[j]) or 100)]
                    m.readings = {"single": m.chunks[0]}
                    m.text += " " + toks[j]
                    j += 1
            mentions.append(m)
        i = max(j, i + 1)
    return mentions


def number_candidates(text: str, year: bool = False) -> set[float]:
    """Every number reading the text supports. Used by the verifier's round-trip check."""
    out: set[float] = set()
    for m in find_numbers(text):
        out |= _mention_readings(m, year)
    return out


def _mention_readings(m: NumberMention, year: bool = False) -> set[float]:
    out: set[float] = set()
    for v in m.values():
        out.add(v)
        if year and v < 100:
            out.update({1900 + v, 2000 + v})
    return out


def parse_number(value: Any, unit: str | None = None, year: bool = False) -> tuple[float | None, list[float], str | None]:
    """Normalize a number value. Returns (value, candidates, error)."""
    if isinstance(value, bool):
        return None, [], "expected a number, got a boolean"
    if isinstance(value, (int, float)):
        return float(value), [], None
    if value is None:
        return None, [], "missing number"
    mentions = find_numbers(str(value))
    if not mentions:
        return None, [], f"no number found in {value!r}"
    if len(mentions) > 1:
        return None, [], f"several numbers in {value!r}: give one value and put the alternatives in candidates"
    v, cands = mentions[0].choose(unit, year)
    return v, cands, None


# ----------------------------------------------------------------------------------------------------------- ids

_ID_DIGIT_WORDS = {k: str(v) for k, v in UNITS.items()}
SPELLING_WORDS = frozenset(
    ["alfa", "alpha", "bravo", "charlie", "delta", "echo", "foxtrot", "golf", "hotel", "india", "juliett", "juliet", "kilo", "lima", "mike", "november", "oscar", "papa", "quebec", "romeo", "sierra", "tango", "uniform", "victor", "whiskey", "whisky", "xray", "yankee", "zulu", "anton", "berta", "caesar", "cäsar", "charlotte", "dora", "emil", "friedrich", "fritz", "gustav", "heinrich", "ida", "julius", "kaufmann", "konrad", "ludwig", "martha", "nordpol", "otto", "paula", "quelle", "richard", "samuel", "siegfried", "theodor", "ulrich", "viktor", "wilhelm", "xanthippe", "ypsilon", "zacharias", "zeppelin"])
"""Spelling-alphabet words (NATO, German DIN 5009) that may confirm a spelled letter: "O, like Otto"."""
SPELLING_LEADS = frozenset({"like", "wie", "comme"})
_WRITTEN_ID_WITH_CUE = re.compile(
    r"\b(\d+[a-z]+)[, ]*\s+(?:as in|" + "|".join(sorted(SPELLING_LEADS))
    + r")\s+([^\W\d_]+),?\s+([a-z]{0,4}\d{4,})\b", re.IGNORECASE,
)


def parse_spelled_id(text: str, max_candidates: int = 16) -> tuple[str | None, list[str]]:
    """Read an id spelled character by character. Returns (primary reading, alternative readings).

    "one, I, T, R, zero zero five seven" -> ("1ITR0057", ["IITR0057"])
    """
    joined = [left.upper() + right.upper() for left, word, right in _WRITTEN_ID_WITH_CUE.findall(text)
              if word.lower() in SPELLING_WORDS and left[-1].lower() == word[0].lower()]
    if joined:
        # Don't guess which of several complete IDs the quote meant.
        return (joined[0] if len(joined) == 1 else None), []
    # possessive 's is not a spelled letter; sentence punctuation ends an id ("the attic one. One E M H ...")
    clean = re.sub(r"'s\b", "", norm_text(text)).replace("'", "").replace("-", " ")
    toks = re.findall(r"[a-z]+|\d+|\.\.\.|[.?!;]", clean)
    # each piece: (possible strings, source word) or None for a word that is not part of an id
    pieces: list[tuple[list[str], str] | None] = []
    k = 0
    while k < len(toks):
        t = toks[k]
        nxt = toks[k + 1] if k + 1 < len(toks) else ""
        if t[0] in ".?!;":
            pieces.append(None)
            k += 1
            continue
        if t in {"double", "triple"} and nxt:
            base = _ID_DIGIT_WORDS.get(nxt) or (nxt.upper() if len(nxt) == 1 else nxt if nxt.isdigit() else None)
            pieces.append(([base * (2 if t == "double" else 3)], nxt) if base else None)
            k += 2
            continue
        if t.isdigit():
            pieces.append(([t], t))
        elif t in _ID_DIGIT_WORDS:
            pieces.append(([_ID_DIGIT_WORDS[t]], t))
        elif t in TEENS:
            pieces.append(([str(TEENS[t])], t))
        elif t in TENS:
            if nxt in UNITS and UNITS[nxt] > 0:
                pieces.append(([str(TENS[t] + UNITS[nxt])], t))
                k += 1
            else:
                pieces.append(([str(TENS[t])], t))
        elif len(t) == 1:
            pieces.append(([t.upper()], t))
            # a spelling-alphabet word confirms the letter: "O, like Otto", "L as in Ludwig", "O wie Otto"
            lead = 2 if nxt == "as" and k + 2 < len(toks) and toks[k + 2] == "in" else 1 if nxt in SPELLING_LEADS else 0
            word = toks[k + 1 + lead] if lead and k + 1 + lead < len(toks) else ""
            if t.isalpha() and word in SPELLING_WORDS and word[0] == t:
                k += lead + 1
        else:
            pieces.append(None)
        k += 1

    best: tuple[int, int] = (0, 0)
    start = None
    for idx, p in enumerate(pieces + [None]):
        if p is not None and start is None:
            start = idx
        elif p is None and start is not None:
            if idx - start > best[1] - best[0]:
                best = (start, idx)
            start = None
    run = [p for p in pieces[best[0]:best[1]] if p is not None]
    while len(run) > 1 and run[0][1] in {"a", "i"} and run[1][1] in _ID_DIGIT_WORDS:
        run = run[1:]  # "it is a one E S Y ..." -> not "A1ESY"
    if len("".join(opts[0] for opts, _ in run)) < 4:
        return None, []

    options: list[list[str]] = []
    for offset, (opts, tok) in enumerate(run):
        opts = list(opts)
        neighbours = [run[offset - 1][1] if offset > 0 else "", run[offset + 1][1] if offset + 1 < len(run) else ""]
        next_to_letter = any(len(n) == 1 and n.isalpha() for n in neighbours)
        if tok == "one" and next_to_letter:
            opts.append("I")
        if tok == "oh" and next_to_letter:
            opts.append("O")
        options.append(opts)
    readings = ["".join(combo) for combo in itertools.islice(itertools.product(*options), max_candidates + 1)]
    return readings[0], readings[1:]


# ---------------------------------------------------------------------------------------------------------- dates


def parse_date(value: Any) -> str | None:
    """ISO date (YYYY-MM-DD) from ISO, '17.03.1966', '17/03/1966' or words ('Seventeenth of March, nineteen sixty-six')."""
    s = norm_text(str(value))
    m = re.search(r"\b(\d{4})-(\d{2})-(\d{2})\b", s)
    if m:
        return _iso(int(m[1]), int(m[2]), int(m[3]))
    m = re.search(r"\b(\d{1,2})[./](\d{1,2})[./](\d{4})\b", s)
    if m:
        return _iso(int(m[3]), int(m[2]), int(m[1]))
    toks = _tokens(s)
    month_idx = next((i for i, t in enumerate(toks) if t in MONTHS), None)
    if month_idx is None:
        return None
    month = MONTHS[toks[month_idx]]
    after = find_numbers(" ".join(toks[month_idx + 1:]))
    day = _day_from(toks[:month_idx])
    if day is None:
        day = _day_from(toks[month_idx + 1:month_idx + 4])
        after = after[1:] if day is not None and after else after  # "March 17, 1966": 17 is the day
    year = None
    for mention in after:  # a spoken or written 4-digit year first, then a 2-digit one
        v, _ = mention.choose(year=True)
        if v >= 1000 and 1800 <= v <= 2100 and (mention.readings.get("concat") or mention.readings.get("single", 0) >= 1000):
            year = int(v)
            break
    if year is None and after:
        v, _ = after[0].choose(year=True)
        year = int(v) if 1800 <= v <= 2100 else None
    if day is None or year is None:
        return None
    return _iso(year, month, day)


def _day_from(toks: list[str]) -> int | None:
    toks = [t for t in toks if t not in {"the", "of", "on", ","}]
    for i, t in enumerate(toks):
        m = re.fullmatch(r"(\d{1,2})(st|nd|rd|th)?", t)
        if m:
            return int(m[1])
        if t in ORDINALS:
            prev = toks[i - 1] if i > 0 else ""
            return ORDINALS[t] + TENS.get(prev, 0)
    return None


def _iso(y: int, mo: int, d: int) -> str | None:
    import datetime

    try:
        return datetime.date(y, mo, d).isoformat()  # rejects 31.02.
    except ValueError:
        return None


# ------------------------------------------------------------------------------------------------------ bands
# Checklist options for numbers are ranges written as text ("< 5 kWp", "20-50 m", "Detached (> 50 m)"). They are read
# from the checklist at runtime, so another checklist with other ranges works without code changes.

_NUM = r"(\d+(?:[.,]\d+)?)"
_BAND_PATTERNS = [
    (re.compile(rf"^\D*?{_NUM}\s*(?:-|to|bis)\s*{_NUM}"), "range"),
    (re.compile(rf"(?:<|≤|<=|less than|under|below|up to|bis)\s*{_NUM}"), "below"),
    (re.compile(rf"(?:>|≥|>=|more than|over|above|at least|ab)\s*{_NUM}"), "above"),
]


def _num(s: str) -> float:
    return float(s.replace(",", "."))


def parse_band(text: str) -> tuple[float | None, float | None] | None:
    """Range of a number option: '< 5 kWp' -> (None, 5), '5-7 kWp' -> (5, 7), 'Detached (> 50 m)' -> (50, None).
    None when the text is not a range (e.g. 'As much as possible')."""
    t = norm_text(str(text)).replace("–", "-")
    for pattern, kind in _BAND_PATTERNS:
        m = pattern.search(t)
        if not m:
            continue
        if kind == "range":
            lo, hi = sorted((_num(m.group(1)), _num(m.group(2))))
            return lo, hi
        return (None, _num(m.group(1))) if kind == "below" else (_num(m.group(1)), None)
    return None


def band_key(lo: float | None, hi: float | None) -> str:
    """Canonical key of a range: '<5', '5-7', '>50'. Used as value-map key for number topics."""
    def f(v: float) -> str:
        return str(clean_number(v))
    if lo is None and hi is not None:
        return f"<{f(hi)}"
    if hi is None and lo is not None:
        return f">{f(lo)}"
    return f"{f(lo)}-{f(hi)}"


def band_of_key(key: str) -> tuple[float | None, float | None] | None:
    """Inverse of band_key ('<5' -> (None, 5)); None for keys that are not ranges."""
    k = str(key).replace(" ", "")
    try:
        if k.startswith("<"):
            return None, float(k[1:])
        if k.startswith(">"):
            return float(k[1:]), None
        if "-" in k[1:]:
            i = k.index("-", 1)
            return float(k[:i]), float(k[i + 1:])
    except ValueError:
        return None
    return None


def pick_band(value: float, keys: list[str]) -> str | None:
    """The range key that holds the value. Closed ranges win over open-ended ones, and a shared edge goes to the
    range that starts there: 10 between '5-10' and '10-20' -> '10-20'; 15 with '10-15' as the top range -> '10-15';
    exactly 50 with '20-50' and '> 50' -> '20-50' ('> 50' means more than 50)."""
    bands = [(k, b) for k in keys if (b := band_of_key(k)) is not None]
    closed = [(k, lo, hi) for k, (lo, hi) in bands if lo is not None and hi is not None]
    open_ = [(k, lo, hi) for k, (lo, hi) in bands if lo is None or hi is None]
    passes = (
        [k for k, lo, hi in closed if lo <= value < hi],
        [k for k, lo, hi in closed if value == hi],
        [k for k, lo, hi in open_ if (lo is None and value < hi) or (hi is None and value > lo)],
        [k for k, lo, hi in open_ if value == (hi if lo is None else lo)],
    )
    return next((found[0] for found in passes if found), None)
