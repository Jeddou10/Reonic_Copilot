"""The gate may normalize a value; evidence still keeps its original script and wording."""
import pytest

from copilot.fusion import FactStore, VisitContext
from copilot.fusion.localized import needs_quantity_review
from copilot.fusion.normalize import roundtrip_readings


def _values(quote, unit):
    return {value * factor for values, factors in roundtrip_readings(quote, unit) for value in values for factor in factors}


@pytest.mark.parametrize(("quote", "unit", "expected"), [
    ("68 Zentimeter", "cm", {68}),
    ("68 centimètres", "m", {0.68}),
    ("العرض ٦٨ سنتيمترًا", "cm", {68}),
    ("0,072 kW", "kw", {0.072}),
    ("٣٦٠ واط ساعة", "kwh", {0.36}),
    ("0,36 Kilowattstunden", "kw", set()),
    ("0,36 Kilowattstunden", "kwh", {0.36}),
    ("0,36 kilowatts-heures", "kwh", {0.36}),
    ("0,36 kW", "kwh", set()),
    ("0,072 kW·h", "kw", set()),
    ("0,072 Megawattstunden", "kwh", {72}),
    ("48 213 Kilowattstunden", "kwh", {48213}),
    ("48 213 Kilowattstunden", "kwh", set()),
    ("٦٨ مترًا مربعًا", "m", set()),
    ("68 mètres carrés", "m", set()),
    ("320 lux", "kw", set()),
    ("35 Grad. Nicht 40.", "deg", {35}),
    ("35 Grad. Nein, das muss ich nachmessen.", "deg", set()),
    ("Nicht 40 bis 45 Grad.", "deg", set()),
    ("Nicht 40 Grad bis 45 Grad.", "deg", set()),
    ("35 Grad. Nein, 32 Grad. Nein, das muss ich nachmessen.", "deg", set()),
    ("35 degrés, pas de 40 degrés.", "deg", {35}),
    ("٣٥ درجة، وليس ٤٠ درجة.", "deg", {35}),
])
def test_bound_units_and_negations(quote, unit, expected):
    assert _values(quote, unit) == expected


def test_holds_unsupported_words_and_ambiguous_grouping():
    assert needs_quantity_review("achtundsechzig Zentimeter")
    assert needs_quantity_review("ثمانية وستون سنتيمترًا")
    assert needs_quantity_review("48.213 kWh")
    assert not needs_quantity_review("٠٫٠٧٢ كيلوواط")


def test_store_normalizes_arabic_script_value_but_keeps_its_evidence_verbatim():
    text = "العرض الصافي ٦٨ سنتيمترًا."
    ctx = VisitContext()
    ctx.add_voice_note("note.m4a", {"segments": [{"text": text}]})
    store = FactStore(ctx)
    result = store.record_fact({"topic": "hp_indoor.passage_width_cm", "kind": "measured", "value": "٦٨ سنتيمترًا",
                                "evidence": [{"type": "voice_note", "file": "note.m4a", "segments": [0], "quote": text}],
                                "extractedBy": {"stage": "test"}})
    assert result.ok, result.reasons
    fact = store.facts[result.fact_id]
    assert fact.value == 68 and fact.evidence[0].quote == text
