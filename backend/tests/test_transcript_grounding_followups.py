"""Follow-ups of the grounding audit of PR #61: object variants of one span, context turn, sentence split, measured."""
from __future__ import annotations

from test_transcript_analyst import FakeText, anchor, candidate, role, transcript

from copilot.fusion import FactStore, VisitContext
from copilot.transcript import analyst
from copilot.transcript.sources import turns


def _run(segments, roles, facts):
    store = FactStore(VisitContext.from_transcript_json(transcript(*segments)))
    return store, analyst.run(store, FakeText(roles, facts))


INSTALLER = ("I", "I am the installer.")
OWNER = ("H", "I own the house.")
ROLES = [role("I", "consultant", 0, "I am the installer."), role("H", "homeowner", 1, "I own the house.")]


def test_one_span_read_as_two_objects_is_disputed():
    store, report = _run([INSTALLER, OWNER, ("H", "The roof is 35 degrees.")], ROLES, [
        candidate(2, "35 degrees", value=35),
        candidate(2, "35 degrees", value=35, object_key="garage"),
    ])
    assert not store.facts and report.refused.get("disputed_object") == 1


def test_two_spans_for_two_objects_are_both_kept():
    store, report = _run([INSTALLER, OWNER, ("H", "The house roof is 35 degrees, the garage roof 20 degrees.")],
                         ROLES, [candidate(2, "35 degrees", value=35),
                                 candidate(2, "20 degrees", value=20, object_key="garage")])
    assert {f.value for f in store.facts.values()} == {35, 20}, report.dump()


def test_context_far_away_is_refused():
    segments = [INSTALLER, OWNER, ("I", "How steep is the roof?"), *[("H", "Hm.")] * 5, ("H", "35 degrees.")]
    store, report = _run(segments, ROLES, [
        candidate(8, "35 degrees", value=35, context=anchor(2, "How steep is the roof?"))])
    assert not store.facts and report.refused.get("context_out_of_reach") == 1


def test_context_from_unmapped_speaker_is_refused():
    segments = [INSTALLER, OWNER, ("X", "How steep is the roof?"), ("H", "35 degrees.")]
    store, report = _run(segments, ROLES, [
        candidate(3, "35 degrees", value=35, context=anchor(2, "How steep is the roof?"))])
    assert not store.facts and report.refused.get("context_out_of_reach") == 1


def test_nearby_context_is_kept_with_the_evidence():
    segments = [INSTALLER, OWNER, ("I", "How steep is the roof?"), ("H", "35 degrees.")]
    store, report = _run(segments, ROLES, [
        candidate(3, "35 degrees", value=35, context=anchor(2, "How steep is the roof?"))])
    (fact,) = store.facts.values()
    assert fact.evidence[0].note == "context segment 2 (I): How steep is the roof?", report.dump()
    assert fact.evidence[0].segments == [3]


def test_neighbour_distance_may_name_the_neighbour():
    store, report = _run([INSTALLER, OWNER, ("H", "The neighbour's house is 12 metres away.")], ROLES, [
        candidate(2, "12 metres", "hp_outdoor.distance_to_neighbour_m", 12)])
    assert len(store.facts) == 1, report.dump()


def test_voice_note_keeps_actually_with_the_corrected_sentence():
    ctx = VisitContext()
    ctx.add_voice_note("memo.m4a", transcript(("I", "Door is 185 cm. Actually 190 cm. Wait, 192 cm. Ich meine 193 cm.")))
    assert len(turns(ctx.voice_notes["memo.m4a"], split_sentences=True)) == 1


def test_homeowner_measured_without_measuring_word_becomes_stated():
    store, report = _run([INSTALLER, OWNER, ("H", "The roof is 35 degrees.")], ROLES, [
        candidate(2, "35 degrees", value=35, kind="measured")])
    assert [f.kind for f in store.facts.values()] == ["stated"], report.dump()


def test_homeowner_who_measured_keeps_measured():
    store, report = _run([INSTALLER, OWNER, ("H", "I measured it, the roof is 35 degrees.")], ROLES, [
        candidate(2, "35 degrees", value=35, kind="measured")])
    assert [f.kind for f in store.facts.values()] == ["measured"], report.dump()


def test_consultant_measurement_needs_no_measuring_word():
    store, report = _run([INSTALLER, OWNER, ("I", "The roof is 35 degrees.")], ROLES, [
        candidate(2, "35 degrees", value=35, kind="measured")])
    assert [f.kind for f in store.facts.values()] == ["measured"], report.dump()


def test_an_object_key_that_repeats_the_type_is_the_main_object_not_a_dispute():
    """p-002: one window keyed "Three." as solar_thermal 'main', another as 'solar_thermal'; both were refused as a
    disputed object, so the 2-seen-vs-3-said collector flag disappeared."""
    store, report = _run([INSTALLER, OWNER, ("H", "Three. Flat collectors.")], ROLES, [
        candidate(2, "Three.", topic="solar_thermal.collector_count", value=3),
        candidate(2, "Three.", topic="solar_thermal.collector_count", value=3, object_key="solar_thermal"),
    ])
    assert not report.refused.get("disputed_object"), report.dump()
    assert [f.entity for f in store.facts.values()] == ["solar_thermal:main"]
