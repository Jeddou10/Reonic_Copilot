"""Grounding keeps true facts (eval at c-001, c-002, c-003): the customer without an object key, meter ids spelled out
near the word "meter", a far topic question the quote names again. And refuses the false ones a review found."""
from __future__ import annotations

import pytest
from test_transcript_analyst import FakeText, anchor, candidate, role, transcript

from copilot.fusion import FactStore, VisitContext
from copilot.transcript import analyst
from copilot.transcript.sources import WINDOW_TURNS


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

def test_a_spelled_out_meter_id_a_turn_after_two_active_meters_is_kept():
    store, report = _run([INSTALLER, OWNER, ("I", "Two active meters. Let me read the numbers. This is the main one."),
                          ("I", MAIN)], [candidate(3, MAIN, topic="meter.number", value="1ESY1161204937")])
    assert [f.value for f in store.facts.values()] == ["1ESY1161204937"], report.refused


def test_a_misread_spelled_out_meter_number_is_refused():
    """"One" is the digit 1, not the letter I."""
    store, report = _run([INSTALLER, OWNER, ("I", f"The meter number is {MAIN}")], [
        candidate(2, MAIN, topic="meter.number", value="IESY1161204937")])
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

def test_a_far_topic_question_is_in_reach_when_the_quote_names_the_same_thing():
    segments = [INSTALLER, OWNER, ("H", "And the tank next to it is the solar tank."), *[("I", "Hm.")] * 5,
                ("I", "And the tank, three hundred litres, two coils.")]
    store, report = _run(segments, [candidate(8, "And the tank, three hundred litres", topic="hot_water.tank_volume_l",
                                              value=300, context=anchor(2, "And the tank next to it is the solar tank."))])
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


# ------------------------------------------------------------------------------------------------ review: no new false facts

def test_a_meter_reading_after_let_me_read_the_numbers_is_no_meter_number():
    store, report = _run([INSTALLER, OWNER, ("I", "Let me read the numbers."),
                          ("I", "The reading is two seven five one nine four.")], [
        candidate(3, "two seven five one nine four", topic="meter.number", value="275194")])
    assert not store.facts and report.refused["identifier_needs_context"] == 1


def test_another_propertys_meter_read_out_earlier_is_refused():
    store, report = _run([INSTALLER, OWNER, ("H", "I can read the meter numbers. First my brother's, from Bonn."),
                          ("I", "Go ahead."), ("H", MAIN)], [
        candidate(4, MAIN, topic="meter.number", value="1ESY1161204937")])
    assert not store.facts and report.refused["identifier_needs_context"] == 1


def test_a_far_context_across_a_change_of_subject_is_refused():
    segments = [INSTALLER, OWNER, ("I", "And the meter cabinet?"), ("H", "Basement."),
                ("I", "And the service connection box?"), ("H", "Next to it."), ("I", "May I open it?"), ("H", "Sure."),
                ("I", "That has to be replaced, no question.")]
    store, report = _run(segments, [
        candidate(8, "That has to be replaced", topic="meter_cabinet.replacement_needed", value="yes",
                  context=anchor(2, "And the meter cabinet?"))])
    assert not store.facts and report.refused["context_out_of_reach"] == 1


def test_a_property_fact_without_object_key_is_still_refused():
    store, report = _run([INSTALLER, OWNER, ("H", "It is a detached house.")], [
        candidate(2, "It is a detached house.", topic="property.type", value="detached", object_key=None)])
    assert not store.facts and report.refused["unverified_scope_or_object"] == 1


# ------------------------------------------------------------------------------------------------ s-002: confirmed ids

CONFIRMED = ("Let me compare with the meter. One E B Z, zero one zero zero, four two seven, three six eight. "
             "Yes, matches. They're zeros, not letters.")
EBZ = "One E B Z, zero one zero zero, four two seven, three six eight."


def test_an_id_confirmed_with_not_in_a_later_sentence_is_kept():
    store, report = _run([INSTALLER, OWNER, ("I", "And the meter number. Is it on your bill?"), ("I", CONFIRMED)], [
        candidate(3, EBZ, topic="meter.number", value="1EBZ0100427368")])
    assert [f.value for f in store.facts.values()] == ["1EBZ0100427368"], report.refused


@pytest.mark.parametrize("turn", [
    "The meter number is one E S Y one one six one two zero, no sorry, one E S Z one one six one two zero.",
    "The meter number is one E S Y one one six one two zero. Not sure about the last digit.",
    "Not the house meter. The meter number is one E S Y one one six one two zero.",
    # review of PR #83: corrections without a digit or a doubt word
    "The meter number is one E S Y one one six one two zero. Sorry, that's the gas meter.",
    "The meter number is one E S Y one one six one two zero. Sorry, the Y is a Z.",
    "The meter number is one E S Y one one six one two zero. Actually, ignore that.",
    "The meter number is one E S Y one one six one two zero. Sorry, the last character might be a B.",
])
def test_an_id_with_a_correction_or_doubt_stays_refused(turn):
    store, report = _run([INSTALLER, OWNER, ("I", turn)], [
        candidate(2, "one E S Y one one six one two zero", topic="meter.number", value="1ESY116120")])
    assert not store.facts and report.refused["unsupported_value"] == 1


def test_a_letter_spelled_with_a_spelling_alphabet_word_is_read():
    turn = ("And there's the second meter. Let me read the number. One, L, O, like Otto, G, zero zero six five, "
            "zero one three, three seven seven.")
    quote = "One, L, O, like Otto, G, zero zero six five, zero one three, three seven seven."
    store, report = _run([INSTALLER, OWNER, ("I", turn)], [
        candidate(2, quote, topic="meter.number", value="1LOG0065013377", object_key="workshop")])
    assert [f.value for f in store.facts.values()] == ["1LOG0065013377"], report.refused
    assert analyst.spoken_ids("B, like Otto, one two three four five six.") == ["123456"]  # Otto is no B


@pytest.mark.parametrize(("quote", "suffix"), [
    ("G0065013377", "G0065013377"),
    ("1LO like Otto G0065013317", "G0065013317"),
    ("G 0065013377", "G0065013377"),
])
def test_a_suffix_after_a_spelling_cue_is_not_a_complete_meter_id(quote, suffix):
    rendering = "1LO like Otto G 0065013377" if "G " in quote else f"1LO like Otto {suffix}"
    store, report = _run([INSTALLER, OWNER, ("I", f"The meter number is {rendering}.")], [
        candidate(2, quote, topic="meter.number", value=suffix)])
    assert not store.facts and report.refused["unsupported_value"] == 1


def test_a_standalone_compact_meter_id_is_not_a_fragment():
    value = "G0065013377"
    store, report = _run([INSTALLER, OWNER, ("I", f"The meter number is {value}.")], [
        candidate(2, value, topic="meter.number", value=value)])
    assert [f.value for f in store.facts.values()] == [value], report.refused


@pytest.mark.parametrize(("raw", "expected"), [
    ("3LR as in Romeo Z12569873", "3LRZ12569873"),
    ("7BA wie Anton T21094387", "7BAT21094387"),
    ("3L0 like Otto Z12569873", None),
    ("3LB like Otto Z12569873", None),
])
def test_normalizing_a_raw_meter_id_joins_only_a_confirmed_letter(raw, expected):
    line = f"Its meter number is {raw}."
    store, report = _run([INSTALLER, OWNER, ("I", line)], [
        candidate(2, line, topic="meter.number", value=raw)])
    assert [f.value for f in store.facts.values()] == ([expected] if expected else []), report.refused


@pytest.mark.parametrize(("french_value", "accepted"), [("sept", True), ("six", False)])
def test_an_inline_revision_accepts_repeated_values_but_not_disagreeing_translations(french_value, accepted):
    old = "vier gilt nicht mehr."
    line = f"Nein, {old} Je préfère {french_value} kilowattheures. Seven kilowatt-hours is my final choice."
    topic = "customer.battery_wish"
    store, _ = _run([INSTALLER, OWNER, ("H", line)], [
        candidate(2, line, topic=topic, value=7, unit="kWh", kind="wish", replaces=anchor(2, old))])
    assert store.claim("customer:main", topic).value == (7 if accepted else None)


def test_inline_correction_can_keep_a_measurement_without_recording_the_withdrawn_number():
    line = "Die lichte Breite beträgt 75 Zentimeter, nein Korrektur, 73 Zentimeter."
    topic = "hp_indoor.passage_width_cm"
    store, _ = _run([INSTALLER, OWNER, ("I", line)], [
        candidate(2, line, topic=topic, value=73, unit="cm", kind="measured",
                  replaces=anchor(2, "75 Zentimeter"))])
    assert [(f.value, f.supersedes) for f in store.facts.values()] == [(73, None)]


@pytest.mark.parametrize(("quote", "wrong"), [
    ("one E S, like seven two three four five", "1ES2345"),
    ("three F like five five two one nine four four", "3F521944"),
])
def test_a_digit_word_after_like_is_never_a_spelling_word(quote, wrong):
    """Review of PR #83: "E S, like seven ..." must not lose the 7."""
    store, report = _run([INSTALLER, OWNER, ("I", f"The meter number is {quote}.")], [
        candidate(2, quote, topic="meter.number", value=wrong)])
    assert not store.facts, report.refused


# ------------------------------------------------------------------------------------------------ c-002: corrected timeline

ANSWER = "That's too soon. Realistically, beginning of next year. So four, five, six months from now. Not before."
QUOTE = "Realistically, beginning of next year. So four, five, six months from now."


def _timeline(between):
    segments = [INSTALLER, OWNER, ("I", "So. When do we install? That's the question."), *between, ("H", ANSWER)]
    return _run(segments, [candidate(len(segments) - 1, QUOTE, topic="customer.timeline", value="4_6_months",
                                     kind="wish", context=anchor(2, "When do we install?"))])


@pytest.mark.parametrize("between", [
    # c-002's real dialogue: no rule tells it from a change of subject, so it stays refused (DECISIONS)
    [("H", "You won't get an answer from me today."), ("I", "Okay."), ("H", "When is your group installation?"),
     ("I", "End of August, actually.")],
    # review of PR #84: a homeowner's question, a question without "?", a consultant statement
    [("H", "And how long until the subsidy is paid out?"), ("I", "Six to twelve months, sadly."), ("H", "Hm.")],
    [("I", "And when does the electric car come"), ("H", "In spring."), ("I", "Okay.")],
    [("I", "Let's look at the battery delivery first. That's about two, three months."), ("H", "Okay."),
     ("I", "Right.")],
])
def test_a_customer_answer_far_from_its_question_is_refused(between):
    store, report = _timeline(between)
    assert not store.facts and report.refused["context_out_of_reach"] == 1


def test_a_customer_answer_after_a_new_consultant_question_is_refused():
    store, report = _timeline([("H", "You won't get an answer from me today."), ("I", "Okay."),
                               ("I", "And what budget did you have in mind?"), ("H", "Let me talk to my wife."),
                               ("I", "Sure.")])
    assert not store.facts and report.refused["context_out_of_reach"] == 1


@pytest.mark.parametrize("use_nearby_context", [True, False])
def test_becker_timeline_revision_uses_the_date_the_homeowner_replies_to(use_nearby_context):
    """Replay model candidates, not model accuracy: the old wish and the revision are in different windows."""
    topic = "customer.timeline"
    date = "End of August, actually."
    question = "When do we install?"
    early = "Honestly, as soon as possible. The old boiler is really struggling."
    segments = [INSTALLER, OWNER, ("H", early), *[("I", "Let me take a look.")] * WINDOW_TURNS]
    q = len(segments)
    segments.extend([
        ("I", f"So. {question} That's the question."),
        ("H", "You won't get an answer from me today. Definitely not."),
        ("I", "Okay."),
        ("H", "I'm getting more offers. Sorry. That's just how I do it."),
        ("I", "No, I understand. It's only the slots, and the subsidy going down."),
        ("H", "When is your group installation?"),
        ("I", date),
        ("H", ANSWER),
    ])
    store, report = _run(segments, [
        candidate(2, "as soon as possible", topic, "asap", kind="wish"),
        candidate(q + 7, ANSWER, topic, "4_6_months", kind="wish",
                  context=anchor(q + 6, date) if use_nearby_context else anchor(q, question)),
    ])
    claim = store.claim("customer:main", topic)
    if use_nearby_context:
        assert claim.status == "resolved" and claim.value == "4_6_months", report.dump()
        fact = next(f for f in store.facts.values() if f.value == "4_6_months")
        assert fact.evidence[0].segments == [q + 7] and fact.evidence[0].quote == ANSWER
        assert fact.evidence[0].note == f"context segment {q + 6} (I): {date}"
    else:
        assert claim.value == "asap" and report.refused["context_out_of_reach"] == 1


REAL = [("H", "You won't get an answer from me today."), ("I", "Okay."), ("H", "When is your group installation?"),
        ("I", "End of August, actually.")]


@pytest.mark.parametrize("cites_date", [True, False])
def test_c002_answer_citing_the_turn_it_responds_to_is_kept_and_wins(cites_date):
    """Extract prompt v3: a homeowner wish cites the nearest turn it responds to (or none), not the question seven
    turns back. Grounding keeps it, and the later wish of the same speaker wins over the earlier "as soon as possible"
    (c-002, p-001; transcript-1 turns 12 and 294)."""
    segments = [INSTALLER, OWNER, ("I", "So. When do we install? That's the question."), *REAL, ("H", ANSWER)]
    store, report = _run(segments, [candidate(7, QUOTE, topic="customer.timeline", value="4_6_months", kind="wish",
                                              context=cites_date and anchor(6, "End of August, actually.") or None)])
    assert [f.value for f in store.facts.values()] == ["4_6_months"], report.refused

    early = [INSTALLER, OWNER, ("I", "When would you be ready to install?"),
             ("H", "Honestly, as soon as possible. The old boiler is really struggling."),
             ("I", "So. When do we install? That's the question."), *REAL, ("H", ANSWER)]
    store, report = _run(early, [
        candidate(3, "Honestly, as soon as possible.", topic="customer.timeline", value="asap", kind="wish",
                  context=anchor(2, "When would you be ready to install?")),
        candidate(9, QUOTE, topic="customer.timeline", value="4_6_months", kind="wish",
                  context=cites_date and anchor(8, "End of August, actually.") or None)])
    [claim] = store.resolve("customer:main", "customer.timeline")
    assert (claim.status, claim.value) == ("resolved", "4_6_months"), report.refused


# ------------------------------------------------------------------------------------------------ p-003, c-003, s-002: changes of mind

ASKED = ("I", "When would you want it done?")
ASAP = ("H", "Before the heating season. As soon as possible.")


def test_a_change_of_mind_supersedes_the_earlier_wish():
    """p-003: "Let's be realistic." links the later wish to the earlier one like a correction word, and the question
    four turns back is in reach through the answer it revises (question -> answer -> revision, each within 3)."""
    segments = [INSTALLER, OWNER, ASKED, ASAP, ("I", "I could do October."), ("H", "Two building sites running."),
                ("H", "Let's be realistic. Two, three months from now.")]
    store, report = _run(segments, [
        candidate(3, "As soon as possible.", topic="customer.timeline", value="asap", kind="wish",
                  context=anchor(2, "When would you want it done?")),
        candidate(6, "Two, three months from now.", topic="customer.timeline", value="2_3_months", kind="wish",
                  context=anchor(2, "When would you want it done?"), replaces=anchor(3, "As soon as possible."))])
    later = next(f for f in store.facts.values() if f.value == "2_3_months")
    earlier = next(f for f in store.facts.values() if f.value == "asap")
    assert later.supersedes == earlier.id, report.refused


def test_a_change_of_mind_whose_earlier_wish_is_no_fact_stands_as_said():
    """c-003, s-002: the model links the correction, but the earlier wish was not recorded in this window."""
    segments = [INSTALLER, OWNER, ASKED, ASAP, ("H", "True. Then before the car comes. Two, three months from now.")]
    store, report = _run(segments, [
        candidate(4, "Two, three months from now.", topic="customer.timeline", value="2_3_months", kind="wish",
                  context=anchor(2, "When would you want it done?"), replaces=anchor(3, "As soon as possible."))])
    assert [(f.value, f.supersedes) for f in store.facts.values()] == [("2_3_months", None)], report.refused


def test_an_object_correction_still_needs_a_correction_word_and_its_old_fact():
    segments = [INSTALLER, OWNER, ("I", "The roof is 35 degrees."), ("I", "Let's be realistic, 30 degrees.")]
    store, report = _run(segments, [
        candidate(3, "30 degrees", value=30, replaces=anchor(2, "35 degrees"))])
    assert not store.facts and report.refused["unverified_correction"] == 1



def _revision(segments, answer_at=3):
    return _run(segments, [
        candidate(len(segments) - 1, "Two, three months from now", topic="customer.timeline", value="2_3_months",
                  kind="wish", context=anchor(2, "When would you want it done?"),
                  replaces=anchor(answer_at, segments[answer_at][1]))])


def test_a_far_revision_of_the_direct_answer_is_kept_without_the_answer_as_a_fact():
    """c-003: question -> its direct answer -> same speaker's revision with a revision word; the answer itself was
    never proposed as a fact."""
    store, report = _revision([INSTALLER, OWNER, ASKED, ASAP, ("I", "I could do October."),
                               ("H", "Two building sites running."),
                               ("H", "Let's be realistic. Two, three months from now.")])
    assert [(f.value, f.supersedes) for f in store.facts.values()] == [("2_3_months", None)], report.refused


@pytest.mark.parametrize(("segments", "answer_at"), [
    # the answer does not follow the question directly (the consultant spoke in between)
    ([INSTALLER, OWNER, ASKED, ("I", "Let me check the calendar."), ASAP, ("H", "Two building sites running."),
      ("H", "Let's be realistic. Two, three months from now.")], 4),
    # review of PR #89: a question, a correction word in a question, a rejection, a question not at the end of the
    # context turn, an answer by the one who asked
    ([INSTALLER, OWNER, ASKED, ASAP, ("I", "We are booked."), ("I", "Two building sites running."),
      ("H", "Is that realistic? Two, three months from now?")], 3),
    ([INSTALLER, OWNER, ASKED, ASAP, ("I", "We are booked."), ("I", "Two building sites running."),
      ("H", "Could you actually manage it? Two, three months from now?")], 3),
    ([INSTALLER, OWNER, ASKED, ASAP, ("I", "Earliest is two, three months from now."), ("I", "Sorry."),
      ("H", "No. Two, three months from now is too late for us.")], 3),
    ([INSTALLER, OWNER, ("I", "When would you want it done? And the roof is fine, we checked."), ASAP,
      ("I", "I could do October."), ("H", "Two building sites running."),
      ("H", "Let's be realistic. Two, three months from now.")], 3),
    ([INSTALLER, OWNER, ("H", "When would you want it done?"), ASAP, ("I", "I could do October."),
      ("H", "Two building sites running."), ("H", "Let's be realistic. Two, three months from now.")], 3),
    # no correction or revision word
    ([INSTALLER, OWNER, ASKED, ASAP, ("I", "I could do October."), ("H", "Two building sites running."),
      ("H", "Two, three months from now.")], 3),
    # a revision word next to a hedge
    ([INSTALLER, OWNER, ASKED, ASAP, ("I", "I could do October."), ("H", "Two building sites running."),
      ("H", "Let's be realistic, maybe. Two, three months from now.")], 3),
])
def test_a_far_revision_without_a_clear_answer_chain_is_refused(segments, answer_at):
    store, report = _revision(segments, answer_at)
    assert not store.facts and report.refused["unverified_correction"] == 1, report.refused


def test_a_revision_word_next_to_a_hedge_links_nothing():
    """Review of PR #84: "Eigentlich egal, vielleicht auch später" is no change of mind."""
    segments = [INSTALLER, OWNER, ASKED, ("H", "Two, three months from now."),
                ("H", "Honestly, to be honest, maybe later.")]
    store, report = _run(segments, [
        candidate(3, "Two, three months from now.", topic="customer.timeline", value="2_3_months", kind="wish",
                  context=anchor(2, "When would you want it done?")),
        candidate(4, "maybe later", topic="customer.timeline", value="later", kind="wish",
                  context=anchor(2, "When would you want it done?"),
                  replaces=anchor(3, "Two, three months from now."))])
    assert not any(f.supersedes for f in store.facts.values()), report.refused


# ------------------------------------------------------------------------------------------------ c-003: a measurement refined

DOOR = ("I", "Then let me measure. The door is... eighty.")
FRAME = ("H", "Eighty with the frame?")
CLEAR = ("I", "Hold on. Yeah, the frame takes some off. Seventy-six clear.")


def _passage(segments, earlier, kind="measured", quote=None, extra=()):
    i = len(segments) - 1
    return _run(segments, [*extra, candidate(i, quote or segments[i][1], topic="hp_indoor.passage_width_cm", value=76,
                                             unit="cm", kind=kind, replaces=anchor(earlier, "eighty"))])


def test_a_refined_measurement_whose_first_figure_is_no_fact_is_kept():
    """c-003: the model links "Seventy-six clear" to "The door is... eighty.", which it never proposed as a fact."""
    store, report = _passage([INSTALLER, OWNER, DOOR, FRAME, CLEAR], 2)
    assert [(f.value, f.supersedes) for f in store.facts.values()] == [(76, None)], report.refused


@pytest.mark.parametrize(("segments", "earlier", "kind"), [
    # the figure it corrects was said by someone else
    ([INSTALLER, OWNER, ("H", "The door is about eighty, I think."), FRAME, CLEAR], 2, "measured"),
    # the figure is more than 3 turns back
    ([INSTALLER, OWNER, DOOR, FRAME, ("I", "Okay."), ("H", "Mind the step."), CLEAR], 2, "measured"),
    # not a measurement
    ([INSTALLER, OWNER, DOOR, FRAME, ("I", "Hold on. Yeah, the frame takes some off. Seventy-six clear.")], 2,
     "stated"),
    # a hedged or questioned figure
    ([INSTALLER, OWNER, DOOR, FRAME, ("I", "Hold on. The frame takes some off. Seventy-six clear?")], 2, "measured"),
])
def test_a_refined_measurement_without_the_same_measurer_close_by_stays_held(segments, earlier, kind):
    store, report = _passage(segments, earlier, kind)
    assert not store.facts and report.refused["unverified_correction"] == 1, report.refused


def test_a_refined_measurement_with_a_hedge_in_its_turn_stays_held():
    """Review of PR #94: the hedge is outside the quote, so the kind stays `measured` and the turn check decides."""
    hedged = ("I", "Hold on, maybe I should check the frame again, it takes some off, I am not sure. Seventy-six clear.")
    store, report = _passage([INSTALLER, OWNER, DOOR, FRAME, hedged], 2, quote="Seventy-six clear.")
    assert not store.facts and report.refused["unverified_correction"] == 1, report.refused


def test_a_refined_measurement_next_to_another_figure_on_the_topic_stays_held():
    """Review of PR #94: an earlier width that is a fact would win on a `min` topic, so the topic stays held."""
    segments = [INSTALLER, ("I", "Let me measure the hall. Seventy."), DOOR, FRAME, CLEAR]
    earlier = candidate(1, "Seventy.", topic="hp_indoor.passage_width_cm", value=70, unit="cm", kind="measured")
    store, report = _passage(segments, 2, extra=[earlier])
    assert report.refused["unverified_correction"] == 1 and 76 not in [f.value for f in store.facts.values()], \
        report.refused


# ------------------------------------------------------------------------------------------------ c-001: a number said twice

def _width(text, quote, value=71):
    return _run([INSTALLER, OWNER, ("I", text)], [
        candidate(2, quote, topic="hp_indoor.passage_width_cm", value=value, unit="cm", kind="measured",
                  object_key="boiler_room_door")])


def test_a_number_repeated_in_its_own_turn_with_one_reading_is_kept():
    """c-001 #68: "Seventy-one. Seventy-one wide, ..." says 71 twice, both times 71."""
    store, report = _width("Seventy-one. Seventy-one wide, and one ninety-eight high.", "Seventy-one wide")
    assert [(f.entity, f.value) for f in store.facts.values()] == [("hp_indoor_site:boiler_room_door", 71)], \
        report.refused


@pytest.mark.parametrize(("text", "quote"), [
    # the value is negated in the turn: the quote cites the negated reading
    ("Not seventy-one wide, seventy-two.", "seventy-one wide"),
    # the value is negated elsewhere in the turn: the standing repeat cannot license it
    ("Not seventy-one. Seventy-two. Sorry, seventy-one wide after all.", "seventy-one wide after all"),
    # the value is withdrawn by a correction cue earlier in the turn, then said again
    ("Seventy-one wide? No, seventy-two. Well, seventy-one wide at the frame.", "seventy-one wide at the frame"),
])
def test_a_repeated_number_with_a_negated_or_withdrawn_reading_is_refused(text, quote):
    store, report = _width(text, quote)
    assert not store.facts and report.refused["unsupported_value"] == 1, report.refused


def test_a_quote_carrying_the_number_twice_is_still_refused():
    """The quote itself must carry the value once: which of its two mentions is the assertion is not guessed."""
    store, report = _width("Seventy-one, seventy-one wide.", "Seventy-one, seventy-one wide")
    assert not store.facts and report.refused["unsupported_value"] == 1, report.refused


# ------------------------------------------------------------------------------------------------ s-001: the one grid connection

GRID = [INSTALLER, OWNER, ("H", "Then let's do module two."), ("H", "I apply for the second meter."),
        ("I", "And the control box from the grid operator gets connected to the heat pump with a relay contact.")]


def test_grid_facts_without_object_key_are_about_the_one_grid_connection():
    """s-001 #139-141: the model leaves the key empty; a property has one grid connection."""
    store, report = _run(GRID, [
        candidate(2, "Then let's do module two.", topic="grid.para14a_module", value="module_2", object_key=None),
        candidate(3, "I apply for the second meter.", topic="grid.apply_for_meter", value=True, object_key=None),
        candidate(4, "gets connected to the heat pump with a relay contact", topic="grid.control_box_connection",
                  value="relay", object_key=None)])
    assert sorted((f.entity, f.topic, f.value) for f in store.facts.values()) == [
        ("grid:main", "grid.apply_for_meter", True), ("grid:main", "grid.control_box_connection", "relay"),
        ("grid:main", "grid.para14a_module", "module_2")], report.refused


def test_a_grid_object_correction_still_needs_a_correction_word():
    """Only the key default is widened: a grid fact is no wish, a revision word does not supersede an earlier one."""
    segments = [INSTALLER, OWNER, ("H", "Module one sounds simpler."), ("I", "Okay."),
                ("H", "Let's be realistic. Module two.")]
    store, report = _run(segments, [
        candidate(2, "Module one sounds simpler.", topic="grid.para14a_module", value="module_1", object_key=None),
        candidate(4, "Let's be realistic. Module two.", topic="grid.para14a_module", value="module_2",
                  object_key=None, replaces=anchor(2, "Module one sounds simpler."))])
    assert "module_2" not in [f.value for f in store.facts.values()] and report.refused["unverified_correction"], \
        report.refused
