"""Offline tests for photo announcements and bounded searches for missing facts."""
from types import SimpleNamespace

import pytest
from test_transcript_analyst import FakeText, anchor, candidate, role, transcript

from copilot.fusion import FactStore, VisitContext
from copilot.llm import BudgetExceeded
from copilot.transcript import analyst
from copilot.transcript.search import MAX_SEARCH_WINDOWS, search_windows
from copilot.transcript.sources import WINDOW_TURNS, turns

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


class SearchLLM(FakeText):
    def __init__(self, recovered=(), *, first_pass=(), cache_miss=False):
        super().__init__(ROLES, first_pass)
        self.recovered = recovered
        self.cache_miss = cache_miss
        self.search_calls = []

    def text_json(self, *, stage, payload, schema, **kwargs):
        if stage != "transcript_search":
            return super().text_json(stage=stage, payload=payload, schema=schema, **kwargs)
        self.search_calls.append((payload, kwargs))
        if self.cache_miss:
            raise BudgetExceeded("not cached")
        return SimpleNamespace(parsed=schema.model_validate({"facts": self.recovered}), model="offline-fake")


@pytest.mark.parametrize("case", ["accepted", "wrong_entity", "invalid_quote", "cache_miss", "already_attempted"])
def test_targeted_search_is_scoped_and_uses_the_same_grounding(case):
    topic = "roof.pitch_deg"
    store = FactStore(VisitContext.from_transcript_json(transcript(*INTRO, ("I", "The roof pitch is 35 degrees.")),
                                                       photos=[]),
                      required_topics={topic})
    good = candidate(2, "35 degrees", topic, 35)
    recovered = {"wrong_entity": {**good, "object_key": "garage"},
                 "invalid_quote": candidate(2, "30 degrees", topic, 30)}.get(case, good)
    first_pass = [candidate(2, "30 degrees", topic, 30)] if case == "already_attempted" else []
    llm = SearchLLM([recovered], first_pass=first_pass, cache_miss=case == "cache_miss")
    report = analyst.run(store, llm, cache_only=True)
    if case == "already_attempted":
        assert not llm.search_calls
    else:
        ((payload, kwargs),) = llm.search_calls
        assert payload["targets"] == [{"entity": "roof:main", "topic": topic}]
        assert kwargs["cache_only"] and kwargs["max_output_tokens"] == 1500
    if case == "accepted":
        assert store.claim("roof:main", topic).value == 35
        assert not store.open_questions("transcript")
    else:
        assert not store.facts
    if case == "cache_miss":
        assert report.dump()["search"]["failures"] == ["BudgetExceeded"]
        assert report.completed_windows == 1 and not report.errors


def test_targeted_search_prefers_segment_hints_and_caps_the_number_of_windows():
    store = FactStore(VisitContext.from_transcript_json(transcript(*INTRO, *(("I", "The roof pitch.") for _ in range(150)))))
    question = store.ask("roof:main", "roof.pitch_deg", "missing", "transcript", "Find pitch.",
                         asked_by="test", candidate_segments=[145])
    picked = list(search_windows(turns(store.context.segments), [question], {"I": "consultant"}))
    assert len(picked) == MAX_SEARCH_WINDOWS
    assert 145 in {t.index for t in picked[0][0]}


@pytest.mark.parametrize(("speaker", "later", "blocked"), [
    ("I", "Correction: the clear opening is 68 centimetres, not 70.", True),
    ("I", "The clear opening is 68 centimetres, not 70.", True),
    ("I", "Sorry, was the opening 68 centimetres?", False),
    ("H", "Correction: the depth is 68 centimetres, not 70.", False),
])
def test_targeted_search_checks_for_later_corrections_outside_selected_windows(speaker, later, blocked):
    topic = "hp_indoor.passage_width_cm"
    opening = "The passage width is 70 centimetres."
    segments = transcript(*INTRO, ("I", opening), *([("I", "Continuing the inspection.")] * WINDOW_TURNS),
                          (speaker, later))
    store = FactStore(VisitContext.from_transcript_json(segments, photos=[]), required_topics={topic})
    llm = SearchLLM([candidate(2, opening, topic, 70, unit="cm", kind="measured")])
    report = analyst.run(store, llm, cache_only=True)
    ((payload, _),) = llm.search_calls
    assert later not in {turn["text"] for turn in payload["turns"]}
    assert report.refused["search_later_correction"] == int(blocked)
    assert [fact.value for fact in store.facts.values()] == ([] if blocked else [70])


def test_targeted_search_does_not_run_after_a_first_pass_cache_miss():
    class FirstPassMiss(SearchLLM):
        def text_json(self, *, stage, payload, schema, **kwargs):
            if stage == "transcript_extract":
                raise BudgetExceeded("not cached")
            return super().text_json(stage=stage, payload=payload, schema=schema, **kwargs)

    topic = "roof.pitch_deg"
    store = FactStore(VisitContext.from_transcript_json(
        transcript(*INTRO, ("I", "The roof pitch is 35 degrees.")), photos=[]), required_topics={topic})
    llm = FirstPassMiss()
    report = analyst.run(store, llm, cache_only=True)
    assert report.errors and report.search_windows == 0 and not llm.search_calls
