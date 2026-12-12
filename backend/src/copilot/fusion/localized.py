"""Conservative numeric view of multilingual evidence; never use it as the displayed quote."""
from __future__ import annotations

import re
import unicodedata

_DIGITS = str.maketrans("٠١٢٣٤٥٦٧٨٩۰۱۲۳۴۵۶۷۸۹٫٬", "01234567890123456789.,")
_AR_MARKS = re.compile(r"[\u061c\u064b-\u065f\u0670\u200e\u200f]")
_NONBREAKING_GROUP = re.compile(r"(?<![\d.,])\d{1,3}(?:[\u00a0\u202f]\d{3})+(?![\d.,])")
_UNRESOLVED_GROUP = re.compile(r"(?<![\d.,])\d{1,3}[ \t]+\d{3}(?![\d.,])")

# Put energy before power and area/volume before length so the shorter unit cannot match their prefix.
_ALIASES = (
    (r"megawatt[ -]?stunden?|megawatt[s -]*heures?|mw\s*[·⋅]\s*h", "mwh"),
    (r"kilowatt[ -]?stunden?|kilowatt[s -]*heures?|كيلو\s?وا[طت]\s+ساعة|kw\s*[·⋅]\s*h", "kwh"),
    (r"watt[ -]?stunden?|watt[s -]*heures?|وا[طت]\s+ساعة|w\s*[·⋅]\s*h", "wh"),
    (r"quadratmeter|mètres?\s+carrés?|metros?\s+cuadrados?|مترا?\s+مربع(?:ا|ة)?", "m2"),
    (r"kubikmeter|mètres?\s+cubes?|مترا?\s+مكعب(?:ا|ة)?", "m3"),
    (r"zentimeter|centimètres?|centímetros?|سنتيمتر(?:ا|ات)?", "cm"),
    (r"millimètres?|ملليمتر(?:ا|ات)?", "mm"),
    (r"mètres?|metros?|متر(?:ا|ات)?|أمتار", "m"),
    (r"grad|degrés?|grados?|درجة|درجات", "deg"),
    (r"كيلو\s?وا[طت]", "kw"),
    (r"وا[طت]", "w"),
    (r"stunden?|heures?|ساعة|ساعات", "hours"),
    (r"لوكس", "lux"),
)
_UNITS = "|".join(f"(?P<u{i}>{pattern})" for i, (pattern, _) in enumerate(_ALIASES))
_BOUND_UNIT = re.compile(r"(?<=\d)\s*(?:" + _UNITS + r")\b")
_UNBOUND_UNIT = re.compile(r"\b(?:" + _UNITS + r")\b")

# Only explicit cues and directly negated numerals are supported; other constructions stay for review.
LOCAL_CORRECTION = (r"\b(?:nein|non)\s*[,!.:;]|\b(?:nein\s+korrektur|gilt nicht mehr|"
                    r"ich korrigiere|je corrige|[أا]قصد|تصحيح)\b")
_FRENCH_SMALL = {"un": 1, "une": 1, "deux": 2, "trois": 3, "quatre": 4, "cinq": 5, "six": 6,
                 "sept": 7, "huit": 8, "neuf": 9, "dix": 10, "onze": 11, "douze": 12}
_SMALL_ENERGY_NUMBER = re.compile(r"\b(" + "|".join(_FRENCH_SMALL) + r")\s+(?=kilowatt[s -]*heures?\b)")
_LOCAL_DIGIT_RUN = r"\d+(?:[.,]\d+)*"
LOCAL_NOT_NUMBER = (r"\b(?:nicht|pas(?:\s+de)?|و?ليس|و?ليست|لا)\s+" + _LOCAL_DIGIT_RUN
                    + r"(?:(?:\s+(?:cm|mm|m|deg|kwh|kw|w)\b)?\s*(?:bis(?: zu)?|à|[-–—])\s*"
                    + _LOCAL_DIGIT_RUN + r")?")
_SUPPORTED_CUES = re.compile(LOCAL_NOT_NUMBER + "|" + LOCAL_CORRECTION)
_LOCAL_NEGATION = re.compile(LOCAL_NOT_NUMBER)
_LOCAL_CORRECTION_CUE = re.compile(LOCAL_CORRECTION)
# A cue word joined by a hyphen is part of a compound ("non-return valve"), not a negation or correction.
_UNSUPPORTED_CUES = re.compile(r"\b(?:nicht|nein|kein\w*|komma|pas|non|virgule|coma|لا|و?ليس|و?ليست|بل)\b(?!-)")
_AMBIGUOUS_SEPARATOR = re.compile(r"(?<![\d.,])0*[1-9]\d*[.,]\d{3}(?![\d.,])")
# Signs that a text uses a comma-decimal language (German, French, Spanish, Arabic): letters outside English or
# frequent function words. Without one, "4,500" is the English thousands form and no locale review is needed.
_COMMA_DECIMAL_CUE = re.compile(
    r"[äöüßàâçéèêëîïôûùñ\u0600-\u06ff]|\b(?:und|ist|sind|wir|ich|nicht|nein|etwa|ungefähr|ungefaehr|komma|"
    r"les|environ|virgule|los|unos|coma|metros)\b", re.IGNORECASE)


def measurement_text(text: str) -> str:
    """Normalize Arabic-script digits and a small vocabulary of units explicitly bound to digits."""
    text = _NONBREAKING_GROUP.sub(lambda m: re.sub(r"\s", "", m[0]), text)
    t = _AR_MARKS.sub("", unicodedata.normalize("NFKC", text).casefold().translate(_DIGITS))
    t = _SMALL_ENERGY_NUMBER.sub(lambda m: f"{_FRENCH_SMALL[m[1]]} ", t)
    return _BOUND_UNIT.sub(lambda m: " " + _ALIASES[int(m.lastgroup[1:])][1], t)


def needs_quantity_review(text: str, *, check_separator: bool = True) -> bool:
    """Reject unresolved local unit/negation patterns or an ambiguous decimal/thousands separator."""
    t = measurement_text(text)
    corrections = list(_LOCAL_CORRECTION_CUE.finditer(t))
    if corrections:
        t = t[corrections[-1].end():]
        if not re.search(r"\d", _LOCAL_NEGATION.sub(" ", t)):
            return True  # A retraction without a replacement is not an affirmed measurement.
    remainder = _SUPPORTED_CUES.sub(" ", t)
    return bool((check_separator and _AMBIGUOUS_SEPARATOR.search(t)) or _UNBOUND_UNIT.search(remainder)
                or _UNSUPPORTED_CUES.search(remainder) or _UNRESOLVED_GROUP.search(t))


def comma_decimal_locale(text: str) -> bool:
    """True when the text reads as a comma-decimal language, so "4,500" may mean 4.5."""
    return bool(_COMMA_DECIMAL_CUE.search(unicodedata.normalize("NFKC", text)))


def english_separator_misread(text: str, value: object) -> bool:
    """In English text "4,500" is 4500 and "4.500" is 4.5. True when `value` only fits the other reading of a
    number in `text`, so a model that read an English quantity the German way is refused instead of recorded."""
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return False
    for m in _AMBIGUOUS_SEPARATOR.finditer(measurement_text(text)):
        num = m.group()
        english = float(num.replace(",", ""))
        other = float(num.replace(",", ".")) if "," in num else float(num.replace(".", ""))
        if abs(value - other) <= 1e-9 and abs(value - english) > 1e-9:
            return True
    return False
