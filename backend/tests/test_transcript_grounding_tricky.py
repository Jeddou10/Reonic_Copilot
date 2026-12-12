"""Tricky dialogue never resolves a wrong value (review of the transcript grounding, 12 Dec): a far context reached
through a common word (M3), a question that replaced a wish (M4), a correction in the next turn that never reached the
earlier id or number (M5), "the customer's" read as another property, and "Sorry, <id>" with the cue before the id."""
from __future__ import annotations

import pytest
from test_transcript_analyst import FakeText, anchor, candidate, role, transcript

from copilot.fusion import FactStore, VisitContext
from copilot.transcript import analyst

INSTALLER = ("I", "I am the installer.")
OWNER = ("H", "I own the house.")
ROLES = [role("I", "consultant", 0, "I am the installer."), role("H", "homeowner", 1, "I own the house.")]
MAIN = "One E S Y, one one six one, two zero four nine three seven."
MAIN_ID = "1ESY1161204937"


def _run(segments, facts, roles=ROLES):
    store = FactStore(VisitContext.from_transcript_json(transcript(*segments)))
    return store, analyst.run(store, FakeText(roles, facts))


# ------------------------------------------------------------------------------------------------ M3: far context

@pytest.mark.parametrize(("question", "answer"), [
    ("How big would you want the PV system?", "We would want ten."),
    ("What do you think about the PV size?", "I think ten."),
    ("Do you know how big the PV should be?", "I know, ten."),
    ("Maybe a bigger PV system then?", "Maybe ten."),
])
def test_a_far_context_shared_only_through_a_common_word_is_out_of_reach(question, answer):
    """"We would want ten" answers the battery question, not the PV question four turns back."""
    segments = [INSTALLER, OWNER, ("I", question), ("H", "Hm, let me see."), ("I", "Sure."),
                ("I", "And the battery?"), ("H", answer)]
    store, report = _run(segments, [
        candidate(6, answer, topic="customer.pv_size_wish", value=10, unit="kWp", kind="wish",
                  context=anchor(2, question))])
    assert not store.facts and report.refused["context_out_of_reach"] == 1, report.refused


def test_a_far_context_named_again_across_a_side_question_stays_in_reach():
    """c-001: a clarifying question in between ("Twenty-two?") does not change the subject; the tank is named again.
    (A first draft also refused far contexts across any question: it lost this true 300 litres.)"""
    segments = [INSTALLER, OWNER, ("H", "That's it. Viessmann. And the tank next to it is the solar tank."),
                ("I", "Vitola 200, 2005, twenty-two kilowatts."), ("H", "Twenty-two? That's a lot for this house."),
                ("I", "Yeah, back then they always oversized."),
                ("I", "And the tank, three hundred litres, two coils. And that's the solar station on the side?")]
    store, report = _run(segments, [
        candidate(6, "And the tank, three hundred litres", topic="hot_water.tank_volume_l", value=300,
                  context=anchor(2, "That's it. Viessmann. And the tank next to it is the solar tank."))])
    assert [f.value for f in store.facts.values()] == [300], report.refused


# ------------------------------------------------------------------------------------------------ M4: a question

ASKED = ("I", "When would you want it done?")
ASAP = ("H", "As soon as possible.")


@pytest.mark.parametrize("later", [
    "Actually, could you do it in two, three months?",
    "Actually, two, three months? Would that work?",
])
def test_a_question_with_a_correction_word_does_not_supersede_a_stated_wish(later):
    store, report = _run([INSTALLER, OWNER, ASKED, ASAP, ("H", later)], [
        candidate(3, "As soon as possible.", topic="customer.timeline", value="asap", kind="wish",
                  context=anchor(2, "When would you want it done?")),
        candidate(4, "two, three months", topic="customer.timeline", value="2_3_months", kind="wish",
                  context=anchor(2, "When would you want it done?"), replaces=anchor(3, "As soon as possible."))])
    assert not any(f.supersedes for f in store.facts.values()), report.refused
    assert all(c.value != "2_3_months" or c.status != "resolved"
               for c in store.resolve("customer:main", "customer.timeline")), report.refused


def test_a_question_whose_earlier_wish_is_no_fact_does_not_stand_as_a_wish():
    store, report = _run([INSTALLER, OWNER, ASKED, ASAP, ("H", "Actually, could you do it in two, three months?")], [
        candidate(4, "two, three months", topic="customer.timeline", value="2_3_months", kind="wish",
                  context=anchor(2, "When would you want it done?"), replaces=anchor(3, "As soon as possible."))])
    assert not store.facts and report.refused["unverified_correction"] == 1, report.refused


def test_a_statement_with_a_correction_word_still_supersedes_the_wish():
    store, report = _run([INSTALLER, OWNER, ASKED, ASAP, ("H", "Actually, two, three months is better.")], [
        candidate(3, "As soon as possible.", topic="customer.timeline", value="asap", kind="wish",
                  context=anchor(2, "When would you want it done?")),
        candidate(4, "two, three months", topic="customer.timeline", value="2_3_months", kind="wish",
                  context=anchor(2, "When would you want it done?"), replaces=anchor(3, "As soon as possible."))])
    later = next(f for f in store.facts.values() if f.value == "2_3_months")
    assert later.supersedes == next(f.id for f in store.facts.values() if f.value == "asap"), report.refused


# ------------------------------------------------------------------------------------------------ M5: next-turn correction

@pytest.mark.parametrize("next_turn", [
    ("I", "Wait, sorry, the last digit is an eight, not a seven."),
    ("H", "No, I think the last one is an eight."),
    ("I", "Sorry, correction: the Y is a Z."),
])
def test_a_meter_id_corrected_in_the_next_turn_is_held(next_turn):
    store, report = _run([INSTALLER, OWNER, ("I", f"The meter number is {MAIN}"), next_turn], [
        candidate(2, MAIN, topic="meter.number", value=MAIN_ID)])
    assert not store.facts and report.refused["corrected_next_turn"] == 1, report.refused


def test_a_number_corrected_in_the_next_turn_is_held():
    store, report = _run([INSTALLER, OWNER, ("I", "The roof pitch is 35 degrees."),
                          ("I", "Sorry, I mean thirty, I misread the gauge.")], [
        candidate(2, "The roof pitch is 35 degrees.", value=35)])
    assert not store.facts and report.refused["corrected_next_turn"] == 1, report.refused


def test_a_next_turn_correction_in_a_voice_note_reaches_the_sentence_before():
    """Voice notes are split into sentences, but a sentence opening with a correction cue stays with the one before
    (sources._SENTENCE_BREAK), so the id is refused inside its own turn."""
    store = FactStore(VisitContext.from_transcript_json(transcript(INSTALLER)))
    store.context.voice_notes["memo.m4a"] = VisitContext.from_transcript_json(transcript(
        ("Consultant", f"The meter number is {MAIN} Wait, sorry, the last digit is an eight."))).segments
    report = analyst.run(store, FakeText(ROLES, memo=[candidate(0, MAIN, topic="meter.number", value=MAIN_ID)]))
    assert not store.facts, report.refused


@pytest.mark.parametrize("next_turn", [
    ("H", "Okay, sounds good."),
    ("I", "Sorry, where is the second meter?"),
    ("I", "Yes, matches. They're zeros, not letters."),
    ("I", "No two point eight point zero, obviously, nothing fed in yet."),  # c-002: "no" without a pause is "none"
])
def test_a_meter_id_without_a_next_turn_correction_is_kept(next_turn):
    store, report = _run([INSTALLER, OWNER, ("I", f"The meter number is {MAIN}"), next_turn], [
        candidate(2, MAIN, topic="meter.number", value=MAIN_ID)])
    assert [f.value for f in store.facts.values()] == [MAIN_ID], report.refused


def test_a_no_that_answers_a_question_in_between_corrects_nothing():
    """c-002: "No." answers the homeowner's question, it does not correct the fourteen metres."""
    store, report = _run([INSTALLER, OWNER, ("I", "About fourteen metres to their house."),
                          ("H", "Is the noise going to be an issue?"),
                          ("I", "No. It's about as loud as a fridge. At fourteen metres they won't hear a thing.")], [
        candidate(2, "About fourteen metres to their house.", topic="hp_outdoor.distance_to_neighbour_m", value=14,
                  unit="m", kind="measured")])
    assert [f.value for f in store.facts.values()] == [14], report.refused


def test_a_next_turn_correction_the_model_linked_still_supersedes():
    store, report = _run([INSTALLER, OWNER, ("I", "The roof pitch is 35 degrees."), ("I", "Sorry, 30 degrees.")], [
        candidate(2, "The roof pitch is 35 degrees.", value=35),
        candidate(3, "Sorry, 30 degrees.", value=30, replaces=anchor(2, "The roof pitch is 35 degrees."))])
    [claim] = store.resolve("roof:main", "roof.pitch_deg")
    assert (claim.status, claim.value) == ("resolved", 30), report.refused


# ------------------------------------------------------------------------------------------------ minors

def test_the_customers_own_house_is_the_visited_property():
    store, report = _run([INSTALLER, OWNER, ("I", "The customer's roof pitch is 35 degrees.")], [
        candidate(2, "The customer's roof pitch is 35 degrees.", value=35)])
    assert [f.value for f in store.facts.values()] == [35], report.refused


@pytest.mark.parametrize("text", ["That customer's roof is 35 degrees.", "Another customer's roof is 35 degrees.",
                                  "My neighbour's roof is 35 degrees."])
def test_another_customers_or_neighbours_house_stays_refused(text):
    store, report = _run([INSTALLER, OWNER, ("I", text)], [candidate(2, text, value=35)])
    assert not store.facts and report.refused["scope_needs_review"] == 1, report.refused


def test_a_corrected_id_read_after_sorry_supersedes_the_first_reading():
    wrong, right = "1ESY1161204937", "1ESY1161204938"
    store, report = _run([INSTALLER, OWNER, ("I", f"The meter number is {wrong}."), ("I", f"Sorry, {right}.")], [
        candidate(2, wrong, topic="meter.number", value=wrong),
        candidate(3, right, topic="meter.number", value=right, replaces=anchor(2, wrong),
                  context=anchor(2, f"The meter number is {wrong}."))])
    [claim] = store.resolve("meter:main", "meter.number")
    assert (claim.status, claim.value) == ("resolved", right), report.refused


@pytest.mark.parametrize("text", ["Sorry, the Y is a Z. 1ESY1161204938.", "Sorry, 1ESY1161204938, the gas meter.",
                                  "Sorry, not 1ESY1161204938."])
def test_sorry_before_an_id_with_more_words_stays_refused(text):
    assert not analyst._id_not_corrected(text, "1ESY1161204938")


# ------------------------------------------------------------------------------------------------ review of PR #102

@pytest.mark.parametrize("second", ["Sorry, 1ESY1161204938. No wait, the last one is a nine.",
                                    "Sorry, 1ESY1161204938. Wait, the last one is a nine.",
                                    "Sorry, 1ESY1161204938, nine."])
def test_a_reread_id_corrected_again_in_its_turn_stays_refused(second):
    wrong, right = "1ESY1161204937", "1ESY1161204938"
    store, report = _run([INSTALLER, OWNER, ("I", f"The meter number is {wrong}."), ("I", second)], [
        candidate(2, wrong, topic="meter.number", value=wrong),
        candidate(3, right, topic="meter.number", value=right, replaces=anchor(2, wrong),
                  context=anchor(2, f"The meter number is {wrong}."))])
    assert all(c.value != right or c.status != "resolved" for c in store.resolve("meter:main", "meter.number")), \
        report.refused


@pytest.mark.parametrize("after", [
    [("H", "Did you say seven at the end?"), ("I", "No, eight. Sorry.")],
    [("H", "Seven at the end?"), ("I", "No, eight.")],
    [("I", "The last digit is actually an eight, not a seven.")],
    [("I", "Hang on, the last digit is an eight.")],
    [("I", "Scratch that, the last digit is an eight.")],
])
def test_a_meter_id_corrected_after_a_question_or_mid_turn_is_held(after):
    store, report = _run([INSTALLER, OWNER, ("I", f"The meter number is {MAIN}"), *after], [
        candidate(2, MAIN, topic="meter.number", value=MAIN_ID)])
    assert not store.facts and report.refused["corrected_next_turn"] == 1, report.refused


def test_a_meter_id_corrected_by_wait_in_its_own_turn_is_refused():
    text = f"The meter number is {MAIN} Wait, the last digit is an eight."
    store, report = _run([INSTALLER, OWNER, ("I", text)], [candidate(2, MAIN, topic="meter.number", value=MAIN_ID)])
    assert not store.facts, report.refused


@pytest.mark.parametrize("next_turn", ["Sorry, which one is the main one?", "Actually, one more question.",
                                       "Sorry, one second, my phone."])
def test_a_meter_id_followed_by_a_question_or_a_bare_one_is_kept(next_turn):
    store, report = _run([INSTALLER, OWNER, ("I", f"The meter number is {MAIN}"), ("I", next_turn)], [
        candidate(2, MAIN, topic="meter.number", value=MAIN_ID)])
    assert [f.value for f in store.facts.values()] == [MAIN_ID], report.refused


def test_a_question_after_the_quote_in_a_later_sentence_still_asks():
    store, report = _run([INSTALLER, OWNER, ASKED, ASAP, ("H", "Actually, two, three months. Would that work?")], [
        candidate(3, "As soon as possible.", topic="customer.timeline", value="asap", kind="wish",
                  context=anchor(2, "When would you want it done?")),
        candidate(4, "two, three months", topic="customer.timeline", value="2_3_months", kind="wish",
                  context=anchor(2, "When would you want it done?"), replaces=anchor(3, "As soon as possible."))])
    assert not any(f.supersedes for f in store.facts.values()), report.refused


def test_a_wish_asked_as_a_question_next_to_a_stated_wish_settles_nothing():
    """The model sends no `replaces`: the question still does not win over "As soon as possible"."""
    store, report = _run([INSTALLER, OWNER, ASKED, ASAP, ("H", "Actually, could you do it in two, three months?")], [
        candidate(3, "As soon as possible.", topic="customer.timeline", value="asap", kind="wish",
                  context=anchor(2, "When would you want it done?")),
        candidate(4, "two, three months", topic="customer.timeline", value="2_3_months", kind="wish",
                  context=anchor(2, "When would you want it done?"))])
    assert not store.facts and report.refused["asked_wish"] == 1, report.refused


def test_the_customers_old_house_is_another_property():
    text = "The customer's old house had a 35 degree roof."
    store, report = _run([INSTALLER, OWNER, ("I", text)], [candidate(2, text, value=35)])
    assert not store.facts and report.refused["scope_needs_review"] == 1, report.refused


def test_an_answer_after_a_clarifying_question_keeps_its_context():
    """c-003: "A what?" right before the answer is no change of subject (a review proposal to refuse it lost this
    true 2.8.0 reading on the cached eval)."""
    segments = [INSTALLER, OWNER, ("I", "Does yours show a two-point-eight-point-zero?"), ("H", "A what?"),
                ("I", "What goes back into the grid. Let me scroll... there. One hundred twelve kilowatt hours.")]
    store, report = _run(segments, [
        candidate(4, "One hundred twelve kilowatt hours.", topic="meter.reading_2_8_0", value=112, unit="kWh",
                  context=anchor(2, "Does yours show a two-point-eight-point-zero?"))])
    assert [f.value for f in store.facts.values()] == [112], report.refused
