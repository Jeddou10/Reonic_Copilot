"""Freetext wording by code (task C4, DECISIONS 2026-12-12): the claim values themselves, never a model's words.

Digits and ids are copied exactly; enum keys become words; numbers get their unit. Nothing here knows a checklist.
"""
from __future__ import annotations

import re
from typing import Any

UNITS = {"cm": " cm", "m": " m", "deg": "°", "l": " L", "kWh": " kWh", "kWp": " kWp", "kW": " kW"}
_UNIT_SUFFIX = re.compile(r"_(?:cm|m|deg|l|kwh|kwp|kw)$")


GENERIC = {"note", "type", "detail", "system", "number", "location", "active", "condition_sign"}
"""Topic names that say nothing without their family: 'heating.type' -> 'heating type', not 'type'."""


def _family(topic_key: str) -> str:
    """'solar_thermal' -> 'solar thermal'; 'pv_existing' -> 'existing pv'."""
    fam = topic_key.split(".", 1)[0]
    if fam.endswith("_existing"):
        fam = "existing_" + fam[: -len("_existing")]
    return fam.replace("_", " ")


def label(topic_key: str) -> str:
    """'hp_indoor.passage_width_cm' -> 'passage width'; 'hot_water.tank_volume_l' -> 'tank volume';
    'solar_thermal.present' -> 'solar thermal'; 'heating.type' -> 'heating type'."""
    name = topic_key.split(".", 1)[-1]
    if name == "present":
        return _family(topic_key)
    if name in GENERIC:
        return f"{_family(topic_key)} {name.replace('_', ' ')}"
    return _UNIT_SUFFIX.sub("", name).replace("_", " ")


BARE_NUMBER_END = re.compile(
    r"(?:\d[\d.,]*|\b(?:zero|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve|thirteen|fourteen|fifteen|"
    r"sixteen|seventeen|eighteen|nineteen|twenty|thirty|forty|fifty|sixty|seventy|eighty|ninety|hundred|thousand)"
    r"(?:-\w+)?)\s*[.!?]*$", re.IGNORECASE)
"""A quoted text ending in a number with no unit or noun ("I'd hoped for forty") only reads with the turn it answers.
'one' is left out: "keep the old one" is a whole clause."""


def is_fragment(text: str) -> bool:
    return bool(BARE_NUMBER_END.search(text.strip()))


def number(x: float) -> str:
    """71.0 -> '71', 1.85 -> '1.85', 1.23456 -> '1.23456': the digits as recorded, never rounded to fewer."""
    if isinstance(x, bool):
        return "yes" if x else "no"
    if float(x).is_integer():
        return str(int(x))
    text = f"{float(x):.12g}"  # 12 significant digits: every recorded digit, no float noise (0.1 + 0.2 -> 0.3)
    return f"{float(x):.12f}".rstrip("0").rstrip(".") if "e" in text else text


def sentence(text: str) -> str:
    """Capital first letter, unless the text starts with an id or a number ('xk-44', '1ESY…' stay exact)."""
    first = re.split(r"[\s:;,]", text, maxsplit=1)[0] if text else ""
    return text[:1].upper() + text[1:] if first.isalpha() else text


def plain(topic: Any, text: str) -> str:
    """Resolver wording with the topic's enum keys as words: 'corrugated_fibre_cement' -> 'corrugated fibre cement',
    'False' -> 'no' for a yes/no topic. Ids and numbers are not touched."""
    if not text or topic is None:
        return text
    keys = [*(topic.values or []), *(topic.special or [])]
    for key in sorted({k for k in keys if "_" in k}, key=len, reverse=True):
        text = re.sub(rf"\b{re.escape(key)}\b", key.replace("_", " "), text)
    if topic.value_type == "bool":
        text = re.sub(r"\bTrue\b", "yes", re.sub(r"\bFalse\b", "no", text))
    return text


def value_text(topic: Any, value: Any) -> str:
    """One value as plain text: bool -> yes/no, number + unit, enum key -> words, ids and text unchanged."""
    if isinstance(value, list):
        if topic is not None and topic.value_type == "text":
            # quoted texts are whole clauses: "The cooker we'd like to keep; I'd hoped for forty", never "keep., I'd"
            return "; ".join(t for t in (value_text(topic, v).strip().rstrip(".,;:") for v in value) if t)
        return ", ".join(value_text(topic, v) for v in value)
    if isinstance(value, bool):
        return "yes" if value else "no"
    if isinstance(value, int | float):
        return number(value) + UNITS.get(getattr(topic, "unit", None) or "", "")
    if value is None:
        return ""
    if topic is not None and (topic.value_type == "enum" or value in (topic.special or [])):
        return str(value).replace("_", " ")
    return str(value)
