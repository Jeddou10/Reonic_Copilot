"""Grounding keeps true facts (eval at c-001, c-002, s-001): the customer without an object key, meter numbers read
out after "let me read the numbers" and spelled out, a topic question 4-8 short turns before the answer."""
from __future__ import annotations

from test_transcript_analyst import FakeText, anchor, candidate, role, transcript

from copilot.fusion import FactStore, VisitContext
from copilot.transcript import analyst


def _run(segments, facts):
    store = FactStore(VisitContext.from_transcript_json(transcript(*segments)))
    return store, analyst.run(store, FakeText(ROLES, facts))


INSTALLER = ("I", "I am the installer.")
OWNER = ("H", "I own the house.")
ROLES = [role("I", "consultant", 0, "I am the installer."), role("H", "homeowner", 1, "I own the house.")]
MAIN = "One E S Y, one one six one, two zero four nine three seven."


# ------------------------------------------------------------------------------------------------ object key

def test_a_customer_fact_without_object_key_is_about_the_one_customer():
    store, report = _run([INSTALLER, OWNER, ("I", "Smart energy management?"), ("H", "That, yes. That makes sense.")], [
        candidate(3, "That, yes. That makes sense.", topic="customer.smart_energy_wish", value=True, kind="wish",
                  object_key=None, context=anchor(2, "Smart energy management?"))])
    assert [(f.entity, f.value) for f in store.facts.values()] == [("customer:main", True)], report.refused


def test_a_meter_fact_without_object_key_is_still_refused():
    """A visit can have two meters: which one is not guessed."""
    store, report = _run([INSTALLER, OWNER, ("I", f"The meter number is {MAIN}")], [
        candidate(2, MAIN, topic="meter.number", value="1ESY1161204937", object_key=None)])
    assert not store.facts and report.refused["unverified_scope_or_object"] == 1


def test_another_property_stays_refused_without_object_key():
    store, report = _run([INSTALLER, OWNER, ("H", "At the company we want PV too.")], [
        candidate(2, "At the company we want PV too.", topic="customer.wants_pv", value=True, kind="wish",
                  object_key=None, scope="other_property")])
    assert not store.facts and report.refused["unverified_scope_or_object"] == 1


# ------------------------------------------------------------------------------------------------ meter numbers

def test_a_spelled_out_meter_number_after_let_me_read_the_numbers_is_kept():
    store, report = _run([INSTALLER, OWNER, ("I", "Two active meters. Let me read the numbers. This is the main one."),
                          ("I", MAIN)], [candidate(3, MAIN, topic="meter.number", value="1ESY1161204937")])
    assert [f.value for f in store.facts.values()] == ["1ESY1161204937"], report.refused


def test_a_misread_spelled_out_meter_number_is_refused():
    """"One" is the digit 1, not the letter I."""
    store, report = _run([INSTALLER, OWNER, ("I", "Let me read the numbers."), ("I", MAIN)], [
        candidate(3, MAIN, topic="meter.number", value="IESY1161204937")])
    assert not store.facts and report.refused["unsupported_value"] == 1


def test_a_meter_number_without_any_cue_is_still_refused():
    store, report = _run([INSTALLER, OWNER, ("I", "Nice weather today."), ("I", MAIN)], [
        candidate(3, MAIN, topic="meter.number", value="1ESY1161204937")])
    assert not store.facts and report.refused["identifier_needs_context"] == 1


def test_spoken_ids_split_at_sentences():
    assert analyst.spoken_ids("And the attic one. One E M H, zero zero one five, eight eight two three zero six.") \
        == ["1EMH0015882306"]
    assert analyst.spoken_ids("The meter number is one, I, T, R, zero zero five seven.") == ["1ITR0057"]
    assert analyst.spoken_ids("one two three") == []  # too short to be an id


# ------------------------------------------------------------------------------------------------ context reach

def test_a_topic_question_six_turns_before_the_answer_is_in_reach():
    segments = [INSTALLER, OWNER, ("I", "And the tank?"), *[("H", "Hm.")] * 5,
                ("H", "Three hundred litres, two coils.")]
    store, report = _run(segments, [candidate(8, "Three hundred litres", topic="hot_water.tank_volume_l", value=300,
                                              context=anchor(2, "And the tank?"))])
    assert [f.value for f in store.facts.values()] == [300], report.refused


def test_a_spelled_out_meter_id_next_to_the_word_meter_is_kept():
    store, report = _run([INSTALLER, OWNER, ("I", f"Main meter... {MAIN}")], [
        candidate(2, MAIN, topic="meter.number", value="1ESY1161204937")])
    assert [f.value for f in store.facts.values()] == ["1ESY1161204937"], report.refused


def test_a_short_number_next_to_the_word_meter_still_needs_the_cue():
    store, report = _run([INSTALLER, OWNER, ("I", "The meter is in the cellar, code one two three four five six.")], [
        candidate(2, "one two three four five six", topic="meter.number", value="123456")])
    assert not store.facts and report.refused["identifier_needs_context"] == 1


# ------------------------------------------------------------------------------------------------ one span, two kinds

def test_one_span_read_with_two_kinds_but_one_value_is_kept_with_the_cautious_kind():
    turn = f"The meter number is {MAIN}"
    store, report = _run([INSTALLER, OWNER, ("I", turn)], [
        candidate(2, MAIN, topic="meter.number", value="1ESY1161204937", kind="measured"),
        candidate(2, MAIN, topic="meter.number", value="1ESY1161204937", kind="stated")])
    assert [(f.value, f.kind) for f in store.facts.values()] == [("1ESY1161204937", "stated")], report.refused
