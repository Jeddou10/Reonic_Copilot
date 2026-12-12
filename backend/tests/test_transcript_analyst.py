"""Tests for the C1/C2 adapter use supplied model candidates, not paid calls."""
from __future__ import annotations

import json
from types import SimpleNamespace

import pytest

from copilot.config import Settings
from copilot.fusion import FactStore, VisitContext
from copilot.llm import LLM, BudgetExceeded, Prompt
from copilot.llm.client import LLMTextError
from copilot.pipeline import VisitInput, run_visit
from copilot.transcript import analyst
from copilot.transcript.models import FactBatch
from copilot.transcript.sources import turns, windows


def transcript(*segments):
    return {"segments": [{"speaker": speaker, "timeSeconds": i * 6, "text": text}
                         for i, (speaker, text) in enumerate(segments)]}


def anchor(i, quote, offset=0):
    return {"turn": f"{i}:{offset}", "quote": quote}


def candidate(i, quote, topic="roof.pitch_deg", value=35, **updates):
    return {"topic": topic, "value": value, "object_key": "main", "scope": "visited_property", "kind": "stated",
            "unit": None, "evidence": anchor(i, quote), "context": None, "replaces": None, **updates}


def role(label, value, i, quote):
    return {"label": label, "role": value, "anchors": [anchor(i, quote)]}


class FakeText:
    def __init__(self, roles=(), meeting=(), memo=()):
        self.roles = list(roles)
        self.meeting = list(meeting)
        self.memo = list(memo)
        self.calls = []

    def text_json(self, *, stage, payload, schema, **_):
        self.calls.append((stage, payload))
        if stage == "transcript_roles":
            parsed = schema.model_validate({"roles": self.roles})
        else:
            ids = {t["turn"] for t in payload["turns"]}
            facts = self.meeting if payload["source"] == "meeting" else self.memo
            parsed = schema.model_validate({"facts": [f for f in facts if f["evidence"]["turn"] in ids]})
        return SimpleNamespace(parsed=parsed, model="offline-fake")


def test_pipeline_keeps_meeting_and_memo_index_zero_separate(tmp_path):
    meeting, memo = tmp_path / "meeting.json", tmp_path / "note.json"
    meeting.write_text(json.dumps(transcript(("Speaker 7", "I am your installer. Roof pitch is 35 degrees."))),
                       encoding="utf-8")
    memo.write_text(json.dumps(transcript(("Consultant", "Der Heizkessel ist a gas boiler."))), encoding="utf-8")
    audio = tmp_path / "note.m4a"
    audio.touch()  # C2 uses the already-generated sidecar and does not decode audio.
    llm = FakeText([role("Speaker 7", "consultant", 0, "I am your installer.")],
                   [candidate(0, "Roof pitch is 35 degrees.")],
                   [candidate(0, "a gas boiler", "heating.type", "gas")])
    visit = VisitInput("t1", {"type": "h360Offer", "blocks": []}, [], meeting, {audio: memo})
    result = run_visit(visit, mode="model", inspect=False, double_check=False, llm=llm, out_root=tmp_path / "out")
    pairs = {(f.evidence[0].type, f.evidence[0].file, tuple(f.evidence[0].segments)) for f in result.store.facts.values()}
    assert pairs == {("transcript", None, (0,)), ("voice_note", "note.m4a", (0,))}
    assert result.store.claim("roof:main", "roof.pitch_deg").value == 35
    assert result.store.claim("heating_system:main", "heating.type").value == "gas"
    assert not result.filled["items"]
    report = json.loads((result.run_dir / "transcript_analysis.json").read_text(encoding="utf-8"))
    assert report["facts"] == 2 and report["roles"] == {"Speaker 7": "consultant"}


def test_filters_media_unknown_other_scope_personal_data_and_proposals():
    ctx = VisitContext.from_transcript_json(transcript(
        ("I", "I am the installer. Here is the testimonial."), ("Record", "Our roof pitch is 32 degrees."),
        ("I", "That customer's house is listed."), ("H", "I'd like 15 kWh."), ("I", "I propose 30 kWh."),
        ("?", "The roof pitch is 40 degrees."), ("H", "I own the home."),
    ))
    fake = FakeText([role("I", "consultant", 0, "I am the installer."),
                     role("Record", "media", 0, "Here is the testimonial."),
                     role("H", "homeowner", 6, "I own the home."),
                     role("?", "homeowner", 5, "a fabricated quote")], [
        candidate(1, "32 degrees", value=32),
        candidate(2, "house is listed", "property.listed_building", True, scope="other_property"),
        candidate(3, "15 kWh", "customer.battery_wish", 15, kind="wish"),
        candidate(4, "30 kWh", "customer.battery_wish", 30, kind="wish"),
        candidate(5, "40 degrees", value=40),
        candidate(6, "I own the home", "person.date_of_birth", "1990-01-01"),
    ])
    store = FactStore(ctx)
    report = analyst.run(store, fake)
    assert report.roles["Record"] == "media" and report.roles["?"] == "unknown"
    assert report.summary()["facts"] == 1 and report.summary()["refused"] == 5
    assert next(iter(store.facts.values())).value == 15


def test_overlap_deduplicates_and_correction_keeps_both_measurement_points():
    # Position 30/31 appears in both windows. Neither duplicate may count as a second observation.
    ctx = VisitContext.from_transcript_json(transcript(
        ("I", "I am the installer."), *[("I", "Checking the house.")] * 29,
        ("I", "The beam measures 185 cm."), ("I", "Correction: the beam measures 190 cm."),
        *[("I", "Checking the house.")] * 9, ("I", "The door measures 198 cm."),
    ))
    topic = "hp_indoor.passage_height_cm"
    fake = FakeText([role("I", "consultant", 0, "I am the installer.")], [
        candidate(30, "185 cm", topic, 185, kind="measured"),
        candidate(31, "190 cm", topic, 190, kind="measured", replaces=anchor(30, "185 cm")),
        candidate(41, "198 cm", topic, 198, kind="measured"),
    ])
    store = FactStore(ctx)
    report = analyst.run(store, fake)
    assert report.completed_windows == 2 and report.summary()["facts"] == 3
    assert store.claim("hp_indoor_site:main", topic).value == 190
    assert {f.value for f in store.facts.values() if f.status == "active"} == {190, 198}


def test_preserves_full_negation_and_withholds_known_unsafe_localized_values():
    ctx = VisitContext.from_transcript_json(transcript(
        ("I", "I am the installer. Thirty-five degrees. Not forty."),
        ("I", "35 Grad. Nicht 40."),
    ))
    store = FactStore(ctx)
    result = analyst.run(store, FakeText([role("I", "consultant", 0, "I am the installer.")], [
        candidate(0, "forty", value=40), candidate(1, "40", value=40),
    ]))
    assert not result.recorded
    assert result.refused == {"unsupported_value": 2}


def test_switching_languages_mid_correction_rejects_old_value_but_keeps_original_evidence():
    ctx = VisitContext()
    text = ("Die Kellertür ist siebzig Zentimeter breit. Nein, ich korrigiere: elle fait 68 centimètres de large. "
            "العرض الصافي ٦٨ سنتيمترًا.")
    ctx.add_voice_note("mixed.m4a", transcript(("I", text)))
    german_and_french, arabic = turns(ctx.voice_notes["mixed.m4a"], split_sentences=True)
    topic = "hp_indoor.passage_width_cm"
    fake = FakeText(memo=[
        candidate(0, "siebzig Zentimeter", topic, 70, kind="measured"),
        candidate(0, "68 centimètres", topic, "68 centimètres", kind="measured"),
        candidate(0, "٦٨ سنتيمترًا", topic, "٦٨ سنتيمترًا", kind="measured",
                  evidence=anchor(0, arabic.text, arabic.start)),
    ])
    store = FactStore(ctx)
    report = analyst.run(store, fake)
    assert len(report.recorded) == 2, report.dump()
    claim = store.claim("hp_indoor_site:main", topic)
    assert claim.status == "resolved" and claim.value == 68
    assert {f.evidence[0].quote for f in store.facts.values()} == {german_and_french.text, arabic.text}
    assert all(f.value == 68 and f.evidence[0].file == "mixed.m4a" for f in store.facts.values())


def test_localized_door_is_same_point_across_separate_turns():
    ctx = VisitContext.from_transcript_json(transcript(
        ("I", "Ich bin der Installateur. Die Kellertür ist 70 Zentimeter breit."),
        ("I", "Je corrige : la porte fait 68 centimètres de large."),
    ))
    topic = "hp_indoor.passage_width_cm"
    fake = FakeText([role("I", "consultant", 0, "Ich bin der Installateur.")], [
        candidate(0, "70 Zentimeter", topic, 70, kind="measured"),
        candidate(1, "68 centimètres", topic, 68, kind="measured", replaces=anchor(0, "70 Zentimeter")),
    ])
    store = FactStore(ctx)
    assert len(analyst.run(store, fake).recorded) == 2
    assert store.claim("hp_indoor_site:main", topic).value == 68
    assert {f.value for f in store.facts.values() if f.status == "active"} == {68}


def test_different_qualified_doors_are_not_the_same_measurement_point():
    ctx = VisitContext.from_transcript_json(transcript(
        ("I", "Ich bin der Installateur. Die vordere Tür ist 68 Zentimeter breit."),
        ("I", "Ich korrigiere: die hintere Tür ist nicht 78 Zentimeter, sondern 80 Zentimeter breit."),
    ))
    topic = "hp_indoor.passage_width_cm"
    fake = FakeText([role("I", "consultant", 0, "Ich bin der Installateur.")], [
        candidate(0, "68 Zentimeter", topic, 68, kind="measured"),
        candidate(1, "80 Zentimeter", topic, 80, kind="measured", replaces=anchor(0, "68 Zentimeter")),
    ])
    store = FactStore(ctx)
    report = analyst.run(store, fake)
    assert report.refused == {"unverified_correction": 1} and not store.facts


def test_lighting_power_does_not_become_heating_power():
    ctx = VisitContext()
    ctx.add_voice_note("lighting.m4a", transcript(("I", "Bei der Beleuchtung sind es 72 W.")))
    store = FactStore(ctx)
    result = analyst.run(store, FakeText(memo=[candidate(0, "72 W", "heating.power_kw", 72, unit="W")]))
    assert not store.facts and result.refused == {"scope_needs_review": 1}


def test_wrong_number_in_same_turn_cannot_ground_local_assertion():
    ctx = VisitContext.from_transcript_json(transcript(
        ("I", "I am the installer."), ("I", "The photo caption says 40 degrees. The roof measures 35 degrees."),
        ("I", "That customer's roof was 36 degrees."), ("I", "The customer number is 1ESY1234."),
    ))
    store = FactStore(ctx)
    report = analyst.run(store, FakeText([role("I", "consultant", 0, "I am the installer.")], [
        candidate(1, "The roof measures 35 degrees.", value=40),
        candidate(2, "36 degrees", value=36),
        candidate(3, "1ESY1234", "meter.number", "1ESY1234"),
    ]))
    assert not store.facts
    assert report.refused == {"scope_needs_review": 1, "identifier_needs_context": 1, "unsupported_value": 1}


def test_same_number_elsewhere_does_not_rescue_a_negated_occurrence():
    ctx = VisitContext.from_transcript_json(transcript(
        ("I", "I am the installer."), ("I", "Not 35 degrees for the roof. The attic ladder is at 35 degrees."),
    ))
    store = FactStore(ctx)
    report = analyst.run(store, FakeText([role("I", "consultant", 0, "I am the installer.")], [
        candidate(1, "35 degrees for the roof", value=35),
    ]))
    assert not store.facts and report.refused == {"unsupported_value": 1}


def test_role_cannot_be_grounded_only_in_an_unrelated_speakers_turn():
    ctx = VisitContext.from_transcript_json(transcript(("I", "I am the installer."), ("Unknown", "35 degrees.")))
    fake = FakeText([role("Unknown", "homeowner", 0, "I am the installer.")], [candidate(1, "35 degrees")])
    store = FactStore(ctx)
    report = analyst.run(store, fake)
    assert report.roles["Unknown"] == "unknown" and not store.facts
    assert [stage for stage, _ in fake.calls] == ["transcript_roles"]


def test_overlapping_window_without_earlier_turn_does_not_erase_link():
    ctx = VisitContext.from_transcript_json(transcript(
        ("I", "I am the installer."), *[("I", "Checking the house.")] * 28,
        ("I", "The beam measures 185 cm."), ("I", "Correction: the beam measures 190 cm."),
        *[("I", "Checking the house.")] * 11,
    ))
    topic = "hp_indoor.passage_height_cm"

    class Windowed(FakeText):
        def text_json(self, *, stage, payload, schema, **kw):
            answer = super().text_json(stage=stage, payload=payload, schema=schema, **kw)
            if stage == "transcript_extract" and payload["turns"][0]["turn"] == "30:0":
                answer.parsed.facts[0].replaces = None
            return answer

    llm = Windowed([role("I", "consultant", 0, "I am the installer.")], [
        candidate(29, "185 cm", topic, 185, kind="measured"),
        candidate(30, "190 cm", topic, 190, kind="measured", replaces=anchor(29, "185 cm")),
    ])
    store = FactStore(ctx)
    assert len(analyst.run(store, llm).recorded) == 2
    assert store.claim("hp_indoor_site:main", topic).value == 190


def test_cannot_link_a_door_reading_as_a_correction_of_the_beam():
    ctx = VisitContext.from_transcript_json(transcript(
        ("I", "I am the installer."), ("I", "The beam measures 185 cm."),
        ("I", "Correction: the door measures 198 cm."),
    ))
    topic = "hp_indoor.passage_height_cm"
    store = FactStore(ctx)
    report = analyst.run(store, FakeText([role("I", "consultant", 0, "I am the installer.")], [
        candidate(1, "185 cm", topic, 185, kind="measured"),
        candidate(2, "198 cm", topic, 198, kind="measured", replaces=anchor(1, "185 cm")),
    ]))
    assert report.refused == {"unverified_correction": 1} and not store.facts


def test_a_broken_correction_anchor_does_not_make_the_old_value_settle():
    ctx = VisitContext.from_transcript_json(transcript(
        ("I", "I am the installer. It is 35 degrees."), ("I", "Correction: the roof measures 32 degrees."),
    ))
    store = FactStore(ctx)
    report = analyst.run(store, FakeText([role("I", "consultant", 0, "I am the installer.")], [
        candidate(0, "35 degrees"), candidate(1, "32 degrees", value=32, replaces=anchor(0, "35 percent")),
    ]))
    assert report.refused == {"unverified_correction": 1} and not store.facts


def test_repeated_memo_excerpt_withholds_topic_instead_of_inventing_order():
    ctx = VisitContext()
    text = "Roof pitch is 35 degrees. Roof pitch is 40 degrees. Roof pitch is 35 degrees."
    ctx.add_voice_note("note.m4a", transcript(("I", text)))
    refs = turns(ctx.voice_notes["note.m4a"], split_sentences=True)
    memo = [candidate(0, t.text, value=value, evidence=anchor(0, t.text, t.start))
            for t, value in zip(refs, [35, 40, 35], strict=True)]
    store = FactStore(ctx)
    report = analyst.run(store, FakeText(memo=memo))
    assert report.refused == {"ambiguous_occurrence": 2} and not store.facts


def test_voice_memo_excerpt_keeps_original_index_time_and_negation():
    ctx = VisitContext()
    ctx.add_voice_note("note.webm", transcript(("installer", "Hi there. Thirty-five degrees. Not forty.")))
    refs = turns(ctx.voice_notes["note.webm"], split_sentences=True)
    assert refs[1].index == 0 and refs[1].text == "Thirty-five degrees. Not forty."
    assert [t.ref for chunk in windows(refs) for t in chunk] == [t.ref for t in refs]
    store = FactStore(ctx)
    report = analyst.run(store, FakeText(memo=[candidate(0, "Thirty-five degrees", evidence=anchor(
        0, "Thirty-five degrees", offset=refs[1].start,
    ))]))
    assert report.recorded
    evidence = store.facts[report.recorded[0]].evidence[0]
    assert evidence.quote == "Thirty-five degrees. Not forty." and evidence.segments == [0] and evidence.time == 0


def test_text_wrapper_caches_success_only_and_respects_zero_spend(tmp_path):
    calls = []

    def parse(**kw):
        calls.append(kw)
        return SimpleNamespace(status="incomplete" if len(calls) == 1 else "completed", output_parsed=FactBatch(facts=[]),
                               usage=SimpleNamespace(input_tokens=10, output_tokens=5))

    config = Settings(_env_file=None, copilot_cache_dir=tmp_path, copilot_text_model="fake", copilot_tracing=False,
                      copilot_text_price_in_per_m=2, copilot_text_price_out_per_m=10)
    llm = LLM(config, client=SimpleNamespace(responses=SimpleNamespace(parse=parse)))
    options = {"stage": "transcript_extract", "prompt": Prompt(name="t", version="1", text="Read the data."),
               "payload": {"raw": "Original transcript."}, "schema": FactBatch}
    with pytest.raises(LLMTextError):
        llm.text_json(**options)
    assert not llm.text_json(**options).cache_hit and llm.text_json(**options).cache_hit
    assert len(calls) == 2 and calls[0]["instructions"] == "Read the data." and calls[0]["store"] is False
    offline = LLM(config.model_copy(update={"copilot_machine_budget_usd": 0.0}))
    assert offline.text_json(**options).cache_hit
    with pytest.raises(BudgetExceeded):
        offline.text_json(**{**options, "payload": {"raw": "A different transcript."}})
    with pytest.raises(BudgetExceeded):
        llm.text_json(**{**options, "payload": {"raw": "Another transcript."}}, cache_only=True)
    assert len(calls) == 2
