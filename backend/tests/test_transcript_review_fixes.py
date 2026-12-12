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


# ------------------------------------------------------------------ grounding-auditor findings (PR #61)


def _pitch_run(speaker_role, text, value=35, **updates):
    intro = "I am the installer." if speaker_role == "consultant" else "I own the house."
    ctx = VisitContext.from_transcript_json(transcript(("A", intro), ("A", text)))
    store = FactStore(ctx)
    quote = updates.pop("quote", "35 Grad")
    report = analyst.run(store, FakeText([role("A", speaker_role, 0, intro)], [
        candidate(1, quote, "roof.pitch_deg", value, **updates)]))
    return store, report


def test_hedged_statement_labelled_stated_is_not_resolved_at_full_confidence():
    store, report = _pitch_run("homeowner", "Ich glaube, das Dach hat vielleicht so 35 Grad.")
    hedged = [f for f in store.facts.values() if f.kind == "hedged"]
    refused = report.refused.get("hedge_needs_review", 0)
    assert (hedged and not [f for f in store.facts.values() if f.kind == "stated"]) or refused == 1
    claim = store.claim("roof:main", "roof.pitch_deg")
    assert claim is None or claim.status != "resolved" or claim.confidence < 0.7


def test_plain_statement_is_still_recorded_as_stated():
    store, report = _pitch_run("homeowner", "Das Dach hat 35 Grad.")
    assert [f.kind for f in store.facts.values()] == ["stated"], report.dump()


def test_consultant_suggestion_is_not_a_statement():
    store, report = _pitch_run("consultant", "Wir würden die Module auf 35 Grad aufständern.")
    assert not store.facts and report.refused.get("consultant_suggestion") == 1


def _merge_run(text, quote, topic="meters.merge_needed"):
    intro = "I am the installer."
    ctx = VisitContext.from_transcript_json(transcript(("A", intro), ("A", text)))
    store = FactStore(ctx)
    report = analyst.run(store, FakeText([role("A", "consultant", 0, intro)], [
        candidate(1, quote, topic, True)]))
    return store, report


def test_consultant_plan_states_a_topic_the_consultant_decides():
    """meters.merge_needed is `consultantDecides`: "we'd merge those" is the consultant's call (c-002/p-001)."""
    store, report = _merge_run("Okay, so two active meters. Then we'd merge those into one.",
                               "Then we'd merge those into one.")
    assert "consultant_suggestion" not in report.refused, report.dump()
    assert store.claim("property:main", "meters.merge_needed").value is True


@pytest.mark.parametrize("text", [
    "We could merge those into one.",  # a mere option, not the call
    "Maybe we'd merge those into one.",  # hedged
])
def test_consultant_option_or_hedge_on_a_decided_topic_is_still_not_stated(text):
    store, report = _merge_run(text, text)
    assert not store.facts and set(report.refused) & {"consultant_suggestion", "hedge_needs_review"}


def test_consultant_suggestion_on_other_topics_is_still_refused():
    """Only `consultantDecides` topics: a consultant's "we'd" about a grid meter application is still a suggestion."""
    store, report = _merge_run("Then we'd apply for a second meter.", "Then we'd apply for a second meter.",
                               topic="grid.apply_for_meter")
    assert not store.facts and report.refused.get("consultant_suggestion") == 1


def test_consultant_decides_is_only_for_stated_talk_topics_and_never_the_customer():
    from copilot.fusion.topics import Topic, default_catalog
    assert {t.key for t in default_catalog().topics.values() if t.consultant_decides} == {"meters.merge_needed"}
    base = {"entity": "customer", "valueType": "bool", "sources": ["talk"], "compare": "none",
            "eligibleKinds": ["stated", "wish"], "cardinality": "single", "consultantDecides": True}
    with pytest.raises(ValueError, match="consultantDecides"):
        Topic.model_validate({"key": "customer.wants_x", **base})
    with pytest.raises(ValueError, match="consultantDecides"):
        Topic.model_validate({"key": "x.y", **base, "entity": "property", "sources": ["photo"]})


@pytest.mark.parametrize("text", [
    "Beim Nachbarn hat das Dach 35 Grad.",
    "Chez mon voisin le toit fait 35 Grad.",
    "سقف الجار 35 Grad.",
])
def test_other_property_in_german_french_arabic_is_refused(text):
    store, report = _pitch_run("homeowner", text)
    assert not store.facts and report.refused.get("scope_needs_review") == 1


@pytest.mark.parametrize(("text", "quote", "value", "recorded"), [
    ("The roof is 30 degrees, actually make that 35 degrees.", "30 degrees", 30, False),
    ("The roof is 30 degrees, actually make that 35 degrees.", "35 degrees", 35, True),
    ("Das Dach hat 30 Grad, nein, 35 Grad.", "30 Grad", 30, False),
    ("The roof is 35 degrees, actually quite steep.", "35 degrees", 35, True),
])
def test_number_corrected_later_in_the_same_turn_is_refused(text, quote, value, recorded):
    store, report = _pitch_run("homeowner", text, value, quote=quote)
    assert bool(store.facts) is recorded, report.dump()
    if not recorded:
        assert report.refused.get("corrected_in_turn") == 1
