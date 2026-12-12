"""Offline tests for photo announcement grounding."""

import pytest
from test_transcript_analyst import FakeText, anchor, candidate, role, transcript

from copilot.fusion import FactStore, VisitContext
from copilot.transcript import analyst

ROLES = [role("I", "consultant", 0, "I am the installer."), role("H", "homeowner", 1, "I own the house.")]
INTRO = [("I", "I am the installer."), ("H", "I own the house.")]
ANNOUNCEMENT = "evidence.photo_announced"


@pytest.mark.parametrize("uploaded", [False, True])
def test_announcement_becomes_a_missing_photo_question_only_if_category_not_uploaded(uploaded):
    sentence = "I'll take a picture of that too."
    ctx = VisitContext.from_transcript_json(transcript(*INTRO, ("I", "The house connection box is below."),
                                                       ("I", sentence)), photos=["box.jpg"] if uploaded else [])
    ctx.set_photo_categories({"box.jpg": ["service_connection_box"]} if uploaded else {})
    store = FactStore(ctx)
    llm = FakeText(ROLES, [candidate(3, sentence, ANNOUNCEMENT, "service_connection_box", kind="announced",
                                     object_key=None, context=anchor(2, "The house connection box"))])
    assert analyst.run(store, llm).summary()["facts"] == 1
    store.resolve()
    store.resolve()  # resolving the announcement fact is not the same as seeing its photo
    questions = [q for q in store.open_questions("consultant") if q.reason == "announced_photo_missing"]
    assert [(q.allowed_values, q.candidate_segments) for q in questions] == (
        [] if uploaded else [(["service_connection_box"], [3])])


@pytest.mark.parametrize("quote", [
    "Let me take pictures of where the scaffold would go.",
    "I'll photograph that one closed.",
    "I'm going to photograph the open cabinet.",
    "Let me get a photo, so the number and the 1.8 reading are both on it.",
    "Let me get a picture of the boiler... and the nameplate.",
    "Perfect, I'll take a close-up of one later.",
    "Je vais prendre une photo du compteur.",
    "Ich fotografiere den Zählerschrank.",
])
def test_announcements_with_varied_wording_raise_missing_photo_questions(quote):
    ctx = VisitContext.from_transcript_json(transcript(*INTRO, ("I", quote)), photos=[])
    ctx.set_photo_categories({})
    store = FactStore(ctx)
    llm = FakeText(ROLES, [candidate(2, quote, ANNOUNCEMENT, "meter_cabinet_open", kind="announced")])
    assert analyst.run(store, llm).summary()["facts"] == 1
    assert any(q.reason == "announced_photo_missing" for q in store.open_questions("consultant"))


@pytest.mark.parametrize(("quote", "category", "key"), [
    ("And the house connection box, the grey one below. I'll take a picture of that too.",
     "service_connection_box", None),
    ("The roof tiles here. I'll take a picture of those.", "roof_tile_closeup", "visit:roof"),
    ("Let me take a photo with a bit of the surroundings.", "hp_outdoor_location", "visit:side_passage"),
    ("I'll photograph the chalk cross for the core hole from outside.", "wall_penetration_outside", "side_passage"),
])
def test_announcement_uses_same_quote_context_and_the_single_visit_entity(quote, category, key):
    ctx = VisitContext.from_transcript_json(transcript(*INTRO, ("I", quote)), photos=[])
    ctx.set_photo_categories({})
    store = FactStore(ctx)
    llm = FakeText(ROLES, [candidate(2, quote, ANNOUNCEMENT, category, kind="announced", object_key=key)])
    analyst.run(store, llm)
    store.resolve()
    assert [(f.entity, f.value) for f in store.facts.values()] == [("visit:main", category)]
    assert [(q.entity, q.allowed_values) for q in store.open_questions("consultant")
            if q.reason == "announced_photo_missing"] == [("visit:main", [category])]


@pytest.mark.parametrize(("speaker", "sentence", "quote"), [
    ("H", "I'll take a picture of the cabinet.", "I'll take a picture of the cabinet."),
    ("I", "I took a picture of the cabinet.", "I took a picture of the cabinet."),
    ("I", "If it is open I'll take a picture of the cabinet.", "I'll take a picture of the cabinet."),
    ("I", "Maybe I'll take a picture of the cabinet.", "I'll take a picture of the cabinet."),
    ("I", "Could you take a picture of the cabinet?", "take a picture of the cabinet"),
    ("I", "I said last time I'll take a picture?", "I'll take a picture"),
    ("I", "I'll take a picture of that.", "I'll take a picture of that."),
    ("I", "Perfect, I'll take a picture of that.", "Perfect, I'll take a picture of that."),
    ("I", "I'll photograph the cabinet if it opens.", "I'll photograph the cabinet"),
    ("I", "Je vais prendre une photo du compteur si la porte s'ouvre.", "Je vais prendre une photo du compteur"),
])
def test_noncommitment_cannot_become_an_announced_photo(speaker, sentence, quote):
    store = FactStore(VisitContext.from_transcript_json(transcript(*INTRO, (speaker, sentence))))
    llm = FakeText(ROLES, [candidate(2, quote, ANNOUNCEMENT, "meter_cabinet_open", kind="announced")])
    assert analyst.run(store, llm).refused["unverified_photo_announcement"] == 1
    assert not store.facts
