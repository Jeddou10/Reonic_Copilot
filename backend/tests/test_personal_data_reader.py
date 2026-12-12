"""The date-of-birth reader (copilot.transcript.personal): code only, no model call.

Dialogues are written like the example transcripts but with other names and dates; nothing here is read from them.
"""
from __future__ import annotations

from copilot.answering.answer import answer_one
from copilot.fusion import FactStore, VisitContext
from copilot.fusion.items import draft_for_item
from copilot.fusion.models import ItemTopicLink
from copilot.grounding.verifier import GroundingReport, verify_answer
from copilot.transcript import personal
from copilot.transcript.personal import read_date

LINK = ItemTopicLink(item_id="dob", topics=["person.date_of_birth"], item_type="Freetext", title="Date of birth")
ITEM = {"id": "dob", "type": "Freetext", "title": "Customer's date of birth"}


def visit(*turns, roles=None):
    """turns: (speaker, text). Default roles: A consultant, B homeowner, C other present, M media."""
    data = {"segments": [{"speaker": s, "timeSeconds": i * 5.0, "text": t} for i, (s, t) in enumerate(turns)]}
    store = FactStore(VisitContext.from_transcript_json(data))
    for label, role in (roles or {"A": "consultant", "B": "homeowner", "C": "other_present", "M": "media"}).items():
        store.set_speaker(label, role)
    report = personal.run(store)
    return store, report


def item(store):
    draft = draft_for_item(store, LINK)
    answer, _ = answer_one(ITEM, LINK, draft, store)
    return answer


def dob(store):
    claim = store.claim("person:main", "person.date_of_birth")
    return claim.value if claim and claim.status == "resolved" else None


# ------------------------------------------------------------------------------------------------ dates

def test_read_date_forms():
    assert read_date("Fourth of June, nineteen fifty-two.").iso == "1952-06-04"
    assert read_date("Fourth of June, nineteen fifty-two.").full_year
    short = read_date("Fourth of June, fifty-two.")
    assert short.iso == "1952-06-04" and not short.full_year
    assert read_date("Fourth of the sixth, fifty-two. Got it.").iso == "1952-06-04"
    assert read_date("04.06.1952").full_year
    assert read_date("Born in fifty-two.") is None  # no day, no month
    assert read_date("The fourth of June.") is None  # no year


# ------------------------------------------------------------------------------------------------ positive

def test_plain_answer_with_four_digit_year_is_filled():
    store, report = visit(
        ("A", "For the grid registration I need a few things. Your date of birth?"),
        ("B", "Second of August, nineteen fifty-three."),
        ("A", "Second of the eighth, fifty-three. Now the meter."),
    )
    assert dob(store) == "1953-08-02"
    answer = item(store)
    assert answer["status"] == "filled" and "1953" in answer["value"]["text"]
    [ev] = answer["evidence"]
    assert ev["segments"] == [1] and ev["quote"].startswith("Second of August")
    assert "segment 0" in ev["note"]
    assert report.recorded and not report.not_given


def test_hand_over_with_two_digit_year_needs_the_read_back():
    store, _ = visit(
        ("A", "One more thing for the registration: a date of birth. Yours?"),
        ("B", "Mine is the"),
        ("C", "The contract is in my name."),
        ("B", "Oh, right. Then hers."),
        ("C", "Ninth of April, seventy-one."),
        ("A", "Ninth of April, nineteen seventy-one. Thanks."),
    )
    assert dob(store) == "1971-04-09"
    claim = store.claim("person:main", "person.date_of_birth")
    assert store.fact(claim.fact_ids[0]).speaker_role == "other_present"


def test_husband_then_wife_takes_the_confirmed_last_date():
    store, _ = visit(
        ("A", "For the registration I need the date of birth of whoever has the electricity contract."),
        ("B", "Twelfth of July, fifty-five."),
        ("C", "No, the electricity is in my name."),
        ("B", "Oh. Right."),
        ("C", "Thirtieth of October, nineteen sixty-four."),
        ("A", "Thirtieth of the tenth, sixty-four. Thank you."),
    )
    assert dob(store) == "1964-10-30"
    note = item(store)["evidence"][0]["note"]
    assert "Twelfth of July" in note  # the earlier date is shown, not used


def test_grounding_keeps_the_quote_backed_answer():
    store, _ = visit(
        ("A", "Your date of birth?"),
        ("B", "Second of August, nineteen fifty-three."),
    )
    checked = verify_answer(item(store), ITEM, store.context, GroundingReport())
    assert checked["status"] == "filled" and "1953" in checked["value"]["text"]


# ------------------------------------------------------------------------------------------------ negative

def test_birthday_on_a_phone_call_before_the_question_is_not_read():
    store, report = visit(
        ("B", "Hello? Uncle Fritz! Happy birthday! Born the third of May, nineteen forty, I know."),
        ("B", "Sorry, my uncle."),
        ("A", "No problem. For the registration I need your date of birth."),
        ("B", "Do I have to tell you that now? I'd rather send it by email."),
        ("A", "Of course, whenever suits you."),
    )
    assert dob(store) is None
    answer = item(store)
    assert answer["status"] == "needs_human" and answer["value"] is None
    assert "Asked at segment 2; not given in the conversation." in answer["note"]
    assert report.not_given == [2]


def test_two_digit_year_without_read_back_is_not_used():
    store, _ = visit(
        ("A", "Your date of birth, please?"),
        ("B", "Fourth of June, fifty-two."),
        ("A", "Thanks. Now the roof."),
    )
    assert dob(store) is None
    answer = item(store)
    assert answer["status"] == "needs_human" and answer["value"] is None
    assert "Fourth of June, fifty-two." in answer["note"]


def test_refusal_is_needs_human_not_missing():
    store, _ = visit(
        ("A", "I'll need the date of birth of the account holder."),
        ("B", "It goes in my name."),
        ("A", "I'll send you a form with the offer, you just fill it in."),
    )
    assert item(store)["status"] == "needs_human"
    [q] = [q for q in store.open_questions() if q.reason == "not_given"]
    assert q.target == "homeowner" and q.candidate_segments == [0]


def test_someone_elses_birthday_in_the_answer_window_is_not_used():
    store, _ = visit(
        ("A", "And your date of birth?"),
        ("B", "My husband's is the first of March, nineteen fifty, but mine I'd rather not say."),
        ("A", "That's fine."),
    )
    assert dob(store) is None
    answer = item(store)
    assert answer["status"] == "needs_human" and "about someone else" in answer["note"]


def test_two_different_dates_without_read_back_are_not_used():
    store, _ = visit(
        ("A", "Your date of birth?"),
        ("B", "Twelfth of July, nineteen fifty-five."),
        ("C", "Thirtieth of October, nineteen sixty-four."),
        ("A", "Okay. Next, the heating."),
    )
    assert dob(store) is None
    assert item(store)["status"] == "needs_human"


def test_media_speaker_and_late_dates_are_ignored():
    store, _ = visit(
        ("A", "Your date of birth?"),
        ("M", "Fifth of May, nineteen eighty."),  # the television
        ("B", "I'll email it."),
        ("A", "Fine. The boiler then."),
        ("B", "It was installed on the first of May, nineteen ninety-eight."),
    )
    assert dob(store) is None
    assert item(store)["status"] == "needs_human"


def test_without_a_question_nothing_is_marked():
    store, report = visit(("A", "Let's look at the roof."), ("B", "Sure."))
    assert not report.asked and item(store)["status"] == "missing"
    assert not [q for q in store.open_questions() if q.reason == "not_given"]


def test_planner_edit_settles_a_not_given_date():
    store, _ = visit(("A", "Your date of birth?"), ("B", "I'll email it."), ("A", "Fine."))
    assert item(store)["status"] == "needs_human"
    store.record_user_correction("person.date_of_birth", "1953-08-02", author="planner")
    assert item(store)["status"] == "filled"
    assert not [q for q in store.open_questions() if q.reason == "not_given"]
