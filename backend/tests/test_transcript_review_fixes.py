"""Regressions for the three important review findings on PR #61 (transcript analyst)."""
from __future__ import annotations

from types import SimpleNamespace

import pytest
from test_transcript_analyst import FakeText, candidate, role, transcript

from copilot.config import Settings
from copilot.fusion import FactStore, VisitContext
from copilot.fusion.localized import comma_decimal_locale, english_separator_misread, needs_quantity_review
from copilot.fusion.normalize import roundtrip_readings
from copilot.llm import LLM, Prompt
from copilot.llm.client import LLMTextError
from copilot.transcript import analyst
from copilot.transcript.models import FactBatch


def _values(quote, unit):
    return {v * f for values, factors in roundtrip_readings(quote, unit) for v in values for f in factors}


# ------------------------------------------------------------------ 1: English thousands separator


def _meter_run(text, value):
    ctx = VisitContext.from_transcript_json(transcript(("I", "I am the installer."), ("I", text)))
    store = FactStore(ctx)
    report = analyst.run(store, FakeText([role("I", "consultant", 0, "I am the installer.")], [
        candidate(1, text, "meter.reading_1_8_0", value, unit="kWh")]))
    return store, report


def test_english_thousands_separator_is_recorded():
    store, report = _meter_run("The meter shows 4,500 kilowatt hours.", 4500)
    assert report.recorded and "quantity_needs_locale_review" not in report.refused
    assert store.claim("meter:main", "meter.reading_1_8_0").value == 4500


def test_english_number_read_the_german_way_is_refused():
    store, report = _meter_run("The meter shows 4,500 kilowatt hours.", 4.5)
    assert not store.facts and report.refused.get("quantity_needs_locale_review") == 1


def test_german_turn_still_needs_locale_review():
    store, report = _meter_run("Der Zähler zeigt 4,500 kWh.", 4500)
    assert not store.facts and report.refused.get("quantity_needs_locale_review") == 1


@pytest.mark.parametrize(("text", "comma_decimal"), [
    ("We use about 4,500 kilowatt hours a year.", False),
    ("The meter shows 4,500 kWh.", False),
    ("est. 4,500 kWh", False),
    ("Der Zähler zeigt 4,500 kWh.", True),
    ("Wir haben etwa 4,5 kW.", True),
    ("environ 4,500 kWh", True),
])
def test_comma_decimal_locale(text, comma_decimal):
    assert comma_decimal_locale(text) is comma_decimal


def test_english_separator_misread():
    assert english_separator_misread("about 4,500 kWh", 4.5)
    assert not english_separator_misread("about 4,500 kWh", 4500)
    assert english_separator_misread("pitch 4.500", 4500)
    assert not english_separator_misread("pitch 4.500", 4.5)
    assert not english_separator_misread("no separators, 35 degrees", 35)


# ------------------------------------------------------------------ 2: shared round-trip check


def test_non_return_valve_is_not_a_negation():
    quote = "The non-return valve is fine, the pipe run is 6 metres."
    assert not needs_quantity_review(quote, check_separator=False)
    assert _values(quote, "m") == {6}


def test_english_quotes_keep_their_readings_in_the_shared_check():
    assert _values("The pipe run is 6 metres.", "m") == {6}
    assert 4500 in _values("About 4,500 kWh a year.", "kWh")


def test_german_quotes_still_go_through_the_locale_gate():
    assert _values("Das sind 3 Meter, nein.", "m") == set()  # a retraction without a replacement
    assert _values("35 Grad. Nicht 40.", "deg") == {35}


# ------------------------------------------------------------------ 3: output cap for text calls


def _llm(tmp_path, parse, **over):
    cfg = Settings(_env_file=None, copilot_cache_dir=tmp_path, copilot_text_model="fake", copilot_tracing=False,
                   copilot_text_price_in_per_m=2, copilot_text_price_out_per_m=10, **over)
    return LLM(cfg, client=SimpleNamespace(responses=SimpleNamespace(parse=parse)))


OPTIONS = {"stage": "transcript_extract", "prompt": Prompt(name="t", version="1", text="Read."),
           "payload": {"raw": "A transcript."}, "schema": FactBatch}


def test_text_cap_comes_from_settings(tmp_path):
    calls = []

    def parse(**kw):
        calls.append(kw)
        return SimpleNamespace(status="completed", output_parsed=FactBatch(facts=[]),
                               usage=SimpleNamespace(input_tokens=1, output_tokens=1))

    _llm(tmp_path / "a", parse).text_json(**OPTIONS)
    _llm(tmp_path / "b", parse, copilot_text_max_output_tokens=24000).text_json(**OPTIONS)
    assert [c["max_output_tokens"] for c in calls] == [16000, 24000]


def test_cut_off_answer_says_why_and_is_logged(tmp_path):
    def parse(**kw):
        return SimpleNamespace(status="incomplete", output_parsed=None,
                               incomplete_details=SimpleNamespace(reason="max_output_tokens"),
                               usage=SimpleNamespace(input_tokens=10, output_tokens=16000))

    llm = _llm(tmp_path, parse)
    with pytest.raises(LLMTextError, match="COPILOT_TEXT_MAX_OUTPUT_TOKENS"):
        llm.text_json(**OPTIONS)
    rec = llm.costs.records()[-1]
    assert rec["incomplete"] == "max_output_tokens" and rec["maxOutputTokens"] == 16000 and rec["ok"] is False
