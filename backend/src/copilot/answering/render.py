"""Freetext wording by code (task C4, DECISIONS 2026-12-12): the claim values themselves, never a model's words.

Digits and ids are copied exactly; enum keys become words; numbers get their unit. Nothing here knows a checklist.
"""
from __future__ import annotations

import re
from typing import Any

UNITS = {"cm": " cm", "m": " m", "deg": "°", "l": " L", "kWh": " kWh", "kWp": " kWp", "kW": " kW"}
_UNIT_SUFFIX = re.compile(r"_(?:cm|m|deg|l|kwh|kwp|kw)$")


def label(topic_key: str) -> str:
    """'hp_indoor.passage_width_cm' -> 'passage width'; 'hot_water.tank_volume_l' -> 'tank volume'."""
    name = topic_key.split(".", 1)[-1]
    return _UNIT_SUFFIX.sub("", name).replace("_", " ")


def number(x: float) -> str:
    """71.0 -> '71', 1.85 -> '1.85' (digits as recorded, no rounding beyond float noise)."""
    if isinstance(x, bool):
        return "yes" if x else "no"
    if float(x).is_integer():
        return str(int(x))
    return f"{float(x):.4f}".rstrip("0").rstrip(".")


def value_text(topic: Any, value: Any) -> str:
    """One value as plain text: bool -> yes/no, number + unit, enum key -> words, ids and text unchanged."""
    if isinstance(value, list):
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
