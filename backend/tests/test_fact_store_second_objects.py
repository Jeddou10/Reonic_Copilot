"""Second objects of one kind (C3, 2026-12-12): a house with two meters or two hot-water tanks.

Found on the real transcripts: the consultant reads the main meter's number and later the attic meter's (transcript 1,
#151 and #155; transcript 2, #118 and #121), and the customer names a 300 l solar tank and the boiler's 200 l (transcript
2, #154). Recorded on one entity, the correction chain took the later value as a correction and the "Meter number"
item was filled with the wrong meter. Rules (docs/FACT_STORE.md section 12):

- `exact_id` topics: a different id from the same speaker is never an automatic correction (a misread id is corrected
  with an explicit `supersedes`); two ids on one entity are a conflict whose question asks about a second object.
- A second object goes on its own entity (`meter:attic`, `hot_water:boiler`); single-entity items read `<type>:main`.
"""
from __future__ import annotations

import pytest

from copilot.config import settings
from copilot.fusion import FactStore, ItemTopicMap, Segment, VisitContext, draft_for_item

RAW = settings.data_raw
needs_raw = pytest.mark.skipif(not (RAW / "transcripts").exists(), reason="run scripts/setup_data.py first")

METER_NUMBER = "8d990f28-3dc4-43fc-9476-e34b06c5bb4f"
BOTH_METER_NUMBERS_TITLE = "If meters are merged: both meter numbers"
MORE_HOT_WATER = "aeea755f-d220-41f8-9175-f22d35fbc349"

T1_MAIN = (151, "One E S Y, one one six one, two zero four nine three seven.")
T1_ATTIC = (155, "One E M H, zero zero one five, eight eight two three zero six.")
T2_MAIN = (118, "one E S Y, one one six one, eight four two, nine zero seven.")
T2_MOTHER = (121, "One E B Z, zero one zero four, four seven two, three one eight.")


def real_store(n: int) -> FactStore:
    ctx = VisitContext.from_files(RAW / "transcripts" / f"transcript-{n}.json", visit_id=f"t{n}")
    store = FactStore(ctx)
    store.set_speaker("Speaker 1", "consultant")
    store.set_speaker("Speaker 2", "homeowner")
    return store


def said(topic, value, seg, quote, kind="stated", **kw):
    return {"topic": topic, "value": value, "kind": kind, "extractedBy": {"stage": "transcript_analyst"},
            "evidence": [{"type": "transcript", "segments": [seg], "quote": quote}], **kw}


def ok(store, fact) -> str:
    res = store.record_fact(fact)
    assert res.ok, res.reasons
    return res.fact_id


def item_link(item_id=None, title=None):
    import json

    items = json.loads((settings.data_catalog / "checklist_items.json").read_text(encoding="utf-8"))
    if title is not None:
        item_id = next(i["id"] for i in items if i["title"] == title)
    return ItemTopicMap.load().get(item_id)


# ------------------------------------------------------------------------------------- meters


@needs_raw
@pytest.mark.parametrize("n, main, other", [(1, T1_MAIN, T1_ATTIC), (2, T2_MAIN, T2_MOTHER)])
def test_two_meter_numbers_on_one_entity_are_a_conflict_not_a_correction(n, main, other):
    store = real_store(n)
    a = ok(store, said("meter.number", main[1], *main))
    b = ok(store, said("meter.number", other[1], *other))
    claim = store.claim("meter:main", "meter.number")
    assert claim.status == "conflict", claim
    assert claim.value is None and not claim.superseded
    assert set(claim.fact_ids) == {a, b}
    assert "second meter" in claim.explanation
    (q,) = [q for q in store.open_questions() if q.topic == "meter.number"]
    assert q.reason == "conflict" and q.target == "consultant"  # the speaker read two numbers on purpose
    assert "second meter" in q.question and "meter:attic" in q.question
    assert q.candidate_segments == sorted({main[0], other[0]})
    assert draft_for_item(store, item_link(METER_NUMBER)).status == "conflict"


@needs_raw
def test_second_meter_on_its_own_entity_fills_both_items():
    store = real_store(1)
    ok(store, said("meter.number", T1_MAIN[1], *T1_MAIN))
    ok(store, said("meters.merge_needed", True, 150, "Then we'd merge those into one."))  # the item's condition (#43)
    store.add_entity("meter:attic", label="attic flat meter")
    ok(store, said("meter.number", T1_ATTIC[1], *T1_ATTIC, entity="meter:attic"))
    main = store.claim("meter:main", "meter.number")
    assert (main.status, main.value) == ("resolved", "1ESY1161204937")
    assert store.claim("meter:attic", "meter.number").value == "1EMH0015882306"

    draft = draft_for_item(store, item_link(METER_NUMBER))
    assert draft.status == "filled" and [c.value for c in draft.claims] == ["1ESY1161204937"]
    both = draft_for_item(store, item_link(title=BOTH_METER_NUMBERS_TITLE))
    assert both.status == "filled"
    assert sorted(c.value for c in both.claims) == ["1EMH0015882306", "1ESY1161204937"]
    # only the usual spelled-id question (a spoken "one" may be the letter I), no conflict
    assert {q.reason for q in store.open_questions()} == {"ambiguous_id"}


def test_misread_id_is_corrected_only_with_supersedes():
    segs = [Segment(index=0, time=1.0, speaker="Speaker 1", text="Meter number one E S Y one one six one."),
            Segment(index=1, time=5.0, speaker="Speaker 1", text="Sorry, one E S Y one one six seven.")]
    store = FactStore(VisitContext(visit_id="unit", segments=segs, photos=set()))
    store.set_speaker("Speaker 1", "consultant")
    first = ok(store, said("meter.number", "1ESY1161", 0, "one E S Y one one six one"))
    second = ok(store, said("meter.number", "1ESY1167", 1, "one E S Y one one six seven", supersedes=first))
    claim = store.claim("meter:main", "meter.number")
    assert (claim.status, claim.value, claim.winner) == ("resolved", "1ESY1167", second)
    assert claim.superseded == [first]


def test_other_topics_keep_the_same_speaker_correction_chain():
    segs = [Segment(index=0, time=1.0, speaker="Speaker 2", text="The tank has about three hundred litres."),
            Segment(index=1, time=5.0, speaker="Speaker 2", text="No, wait, it is two hundred.")]
    store = FactStore(VisitContext(visit_id="unit", segments=segs, photos=set()))
    store.set_speaker("Speaker 2", "homeowner")
    early = ok(store, said("hot_water.tank_volume_l", 300, 0, "three hundred litres"))
    ok(store, said("hot_water.tank_volume_l", 200, 1, "it is two hundred"))
    claim = store.claim("hot_water:main", "hot_water.tank_volume_l")
    assert (claim.status, claim.value, claim.superseded) == ("resolved", 200, [early])


# ------------------------------------------------------------------------------------- tanks


@needs_raw
def test_second_tank_on_its_own_entity_keeps_the_main_tank_volume():
    store = real_store(2)
    ok(store, said("hot_water.tank_volume_l", 300, 154, "Solar tank under the stairs. Three hundred litres."))
    store.add_entity("hot_water:boiler", label="the boiler's own tank")
    ok(store, said("hot_water.tank_volume_l", 200, 154, "And the boiler has another two hundred.", entity="hot_water:boiler"))
    main = store.claim("hot_water:main", "hot_water.tank_volume_l")
    assert (main.status, main.value, main.superseded) == ("resolved", 300, [])
    assert store.claim("hot_water:boiler", "hot_water.tank_volume_l").value == 200
    draft = draft_for_item(store, item_link(MORE_HOT_WATER))
    # the item reads every hot-water object (entitySelector "all hot_water"): the main tank first, then the second one
    assert draft.status == "filled" and [(c.entity, c.value) for c in draft.claims
                                         if c.topic == "hot_water.tank_volume_l"] == [("hot_water:main", 300),
                                                                                      ("hot_water:boiler", 200)]


# ------------------------------------------------------------------------------------- review of #45


def unit_store(*lines: tuple[str, str]) -> FactStore:
    segs = [Segment(index=i, time=1.0 + 4 * i, speaker=sp, text=t) for i, (sp, t) in enumerate(lines)]
    store = FactStore(VisitContext(visit_id="unit", segments=segs, photos={"meter.jpeg"}))
    store.set_speaker("Speaker 1", "consultant")
    store.set_speaker("Speaker 2", "homeowner")
    return store


def test_readings_and_fuses_keep_the_spoken_self_correction():
    """A misread reading or fuse is far likelier than a second object: only meter and cabinet numbers changed."""
    store = unit_store(("Speaker 1", "Forty-eight thousand two hundred thirteen."), ("Speaker 1", "Sorry, 48231."),
                       ("Speaker 1", "Main fuse is 63 A."), ("Speaker 1", "No, 50 A."))
    ok(store, said("meter.reading_1_8_0", 48213, 0, "Forty-eight thousand two hundred thirteen."))
    ok(store, said("meter.reading_1_8_0", 48231, 1, "48231"))
    ok(store, said("scb.main_fuse_rating", "63A", 2, "63 A"))
    ok(store, said("scb.main_fuse_rating", "50A", 3, "50 A"))
    assert store.claim("meter:main", "meter.reading_1_8_0").value == 48231
    fuse = store.claim("service_connection_box:main", "scb.main_fuse_rating")
    assert fuse.status != "conflict" and len(fuse.superseded) == 1


def test_a_weaker_agreeing_statement_does_not_move_the_question_away_from_the_consultant():
    store = unit_store(("Speaker 1", T1_MAIN[1]), ("Speaker 2", "One E S Y one one six one two zero four nine three seven, I think."),
                       ("Speaker 1", T1_ATTIC[1]))
    ok(store, said("meter.number", T1_MAIN[1], 0, T1_MAIN[1]))
    ok(store, said("meter.number", "1ESY1161204937", 1, "One E S Y one one six one two zero four nine three seven", kind="hedged"))
    ok(store, said("meter.number", T1_ATTIC[1], 2, T1_ATTIC[1]))
    (q,) = [q for q in store.open_questions() if q.topic == "meter.number" and q.reason == "conflict"]
    assert q.target == "consultant", q


def test_two_reads_of_one_photo_get_no_second_meter_hint():
    store = unit_store(("Speaker 1", "Let me photograph the meter."))
    for stage, value, etype in (("photo_inspector", "1ESY1161204937", "photo"), ("ocr", "1ESY1161204987", "ocr")):
        ok(store, {"topic": "meter.number", "value": value, "kind": "observed", "confidence": 0.85,
                   "extractedBy": {"stage": stage}, "evidence": [{"type": etype, "file": "meter.jpeg"}]})
    claim = store.claim("meter:main", "meter.number")
    assert "second meter" not in (claim.explanation or "")
    assert not any("second meter" in q.question for q in store.open_questions())
