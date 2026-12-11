"""Fact Store: write gate, verifier, resolver (worked examples of docs/FACT_STORE.md section 9), questions,
snapshot contract, determinism and the item-topic map. Plain fact lists, no model calls, no data files."""
from __future__ import annotations

import json

import jsonschema
import pytest

from copilot.config import REPO_ROOT, settings
from copilot.fusion import FactStore, ItemTopicMap, Segment, VisitContext, draft_for_item

PHOTOS = {"tile.jpeg", "roof.jpeg", "meter.jpeg", "scb.jpeg", "boiler.jpeg", "blurry.jpeg"}


def make_ctx(lines: list[tuple[float, str, str]], photos=PHOTOS, categories=None) -> VisitContext:
    segs = [Segment(index=i, time=t, speaker=spk, text=text) for i, (t, spk, text) in enumerate(lines)]
    return VisitContext(visit_id="unit", segments=segs, photos=set(photos), photo_categories=categories)


def talk(topic, value, kind, seg, quote, ctx, **kw):
    return {"topic": topic, "value": value, "kind": kind, "extractedBy": {"stage": "transcript_analyst"},
            "evidence": [{"type": "transcript", "segments": [seg], "time": ctx.segments[seg].time, "quote": quote}], **kw}


def photo(topic, value, file, kind="observed", ocr=False, **kw):
    ev = [{"type": "ocr" if ocr else "photo", "file": file}]
    return {"topic": topic, "value": value, "kind": kind, "evidence": ev,
            "extractedBy": {"stage": "ocr" if ocr else "photo_inspector"}, "confidence": 0.85, **kw}


def store_with(lines, speakers=None, **kw) -> FactStore:
    ctx = make_ctx(lines, **{k: v for k, v in kw.items() if k in {"photos", "categories"}})
    store = FactStore(ctx, required_topics=kw.get("required", ()))
    for label, role in (speakers or {}).items():
        store.set_speaker(label, role)
    return store


def ok(store: FactStore, fact: dict) -> str:
    res = store.record_fact(fact)
    assert res.ok, res.reasons
    return res.fact_id


# ------------------------------------------------------------------------------------------------- write gate


@pytest.fixture
def basic():
    lines = [(10.0, "Speaker 2", "They're beaver tails, I think."), (12.0, "Speaker 1", "Seven forty. To their back wall.")]
    return store_with(lines, {"Speaker 1": "consultant", "Speaker 2": "homeowner"})


@pytest.mark.parametrize(
    "fact, reason",
    [
        ({"topic": "roof.colour", "value": "red", "kind": "observed"}, "unknown topic"),
        ({"topic": "roof.tile_type", "value": "golden", "kind": "observed"}, "allows"),
        ({"topic": "customer.pv_size_wish", "value": 10, "kind": "proposal"}, "not allowed"),
        ({"topic": "roof.tile_type", "value": "pantile", "kind": "observed", "entity": "meter:main"}, "is about 'roof'"),
        ({"topic": "roof.tile_type", "value": ["pantile", "slate"], "kind": "observed"}, "takes one value"),
    ],
)
def test_gate_refuses_bad_facts(basic, fact, reason):
    fact = {**fact, "evidence": [{"type": "photo", "file": "tile.jpeg"}], "extractedBy": {"stage": "t"}}
    res = basic.record_fact(fact)
    assert not res.ok and any(reason in r for r in res.reasons), res.reasons
    assert not basic.facts


def test_gate_checks_evidence(basic):
    no_quote = {"topic": "roof.tile_type", "value": "beaver_tail", "kind": "hedged", "extractedBy": {"stage": "t"},
                "evidence": [{"type": "transcript", "segments": [0]}]}
    assert "verbatim quote" in " ".join(basic.record_fact(no_quote).reasons)
    bad_segment = talk("roof.tile_type", "beaver_tail", "hedged", 0, "beaver tails", basic.context)
    bad_segment["evidence"][0]["segments"] = [99]
    assert "does not exist" in " ".join(basic.record_fact(bad_segment).reasons)
    missing_photo = photo("roof.tile_type", "pantile", "not_in_visit.jpeg")
    assert "not in this visit" in " ".join(basic.record_fact(missing_photo).reasons)
    bad_region = photo("roof.tile_type", "pantile", "tile.jpeg")
    bad_region["evidence"][0]["region"] = {"x": 0.8, "y": 0.1, "w": 0.5, "h": 0.2}
    assert "region" in " ".join(basic.record_fact(bad_region).reasons)


def test_gate_normalizes_words_and_units(basic):
    fid = ok(basic, talk("hp_outdoor.distance_to_neighbour_m", "seven forty", "measured", 1, "Seven forty.", basic.context))
    assert basic.facts[fid].value == pytest.approx(7.4)
    fid2 = ok(basic, photo("hp_outdoor.distance_to_neighbour_m", 740, "roof.jpeg", unit="cm"))
    assert basic.facts[fid2].value == pytest.approx(7.4)


# ------------------------------------------------------------------------------------------------- verifier


def test_verifier_rejects_invented_quote_and_keeps_it_in_history(basic):
    res = basic.record_fact(talk("roof.tile_type", "beaver_tail", "hedged", 0, "definitely beaver tails", basic.context))
    assert not res.ok and res.status == "rejected" and "not verbatim" in res.reasons[0]
    assert basic.facts[res.fact_id].status == "rejected"
    assert basic.claim("roof:main", "roof.tile_type").status == "unknown"


def test_verifier_number_roundtrip(basic):
    res = basic.record_fact(talk("hp_outdoor.distance_to_neighbour_m", 12, "measured", 1, "Seven forty.", basic.context))
    assert not res.ok and "cannot be derived" in res.reasons[0]


def test_verifier_fills_and_checks_speaker_role(basic):
    fid = ok(basic, talk("roof.tile_type", "beaver_tail", "hedged", 0, "beaver tails", basic.context))
    assert basic.facts[fid].speaker_role == "homeowner"
    res = basic.record_fact(talk("roof.tile_type", "beaver_tail", "hedged", 0, "beaver tails, I think", basic.context,
                                 speakerRole="consultant"))
    assert not res.ok and "mapped to 'homeowner'" in res.reasons[0]


def test_verifier_caps_confidence_of_poor_photos(basic):
    fid = ok(basic, photo("roof.tile_type", "pantile", "blurry.jpeg", photoQuality=["blur"], confidence=0.95))
    assert basic.facts[fid].confidence == 0.6


def test_correction_must_be_later():
    lines = [(10.0, "Speaker 1", "Thirty-five degrees. Not forty."), (50.0, "Speaker 1", "The roofer said forty degrees, I think.")]
    store = store_with(lines, {"Speaker 1": "homeowner"})
    later = ok(store, talk("roof.pitch_deg", 40, "hedged", 1, "forty degrees, I think", store.context))
    res = store.record_fact(talk("roof.pitch_deg", 35, "stated", 0, "Thirty-five degrees", store.context, supersedes=later))
    assert not res.ok and "earlier" in res.reasons[0]


# ------------------------------------------------------------------------------------------------- worked examples


def test_tile_type_photo_beats_hedge_and_flags_cross_source():
    store = store_with([(10.0, "Speaker 2", "They're beaver tails, I think.")], {"Speaker 2": "homeowner"})
    hedge = ok(store, talk("roof.tile_type", "beaver_tail", "hedged", 0, "They're beaver tails, I think.", store.context, confidence=0.4))
    seen = ok(store, photo("roof.tile_type", "frankfurt_pan", "tile.jpeg"))
    c = store.claim("roof:main", "roof.tile_type")
    assert (c.status, c.value, c.winner) == ("resolved", "frankfurt_pan", seen)
    assert c.opposing == [hedge] and c.cross_source_disagreement
    assert c.rule == "enum:observed>hedged"


def test_meter_reading_photo_with_ocr_wins_but_mismatch_is_visible():
    store = store_with([(10.0, "Speaker 1", "Reading is 48,213.")], {"Speaker 1": "consultant"})
    said = ok(store, talk("meter.reading_1_8_0", "48,213", "stated", 0, "48,213", store.context))
    ok(store, photo("meter.reading_1_8_0", 48312.7, "meter.jpeg"))
    ok(store, photo("meter.reading_1_8_0", 48312.7, "meter.jpeg", ocr=True))
    c = store.claim("meter:main", "meter.reading_1_8_0")
    assert c.status == "resolved" and c.value == pytest.approx(48312.7)
    assert c.opposing == [said] and c.cross_source_disagreement


def test_photo_digits_without_ocr_need_a_human():
    store = store_with([])
    ok(store, photo("meter.reading_1_8_0", 48312.7, "meter.jpeg"))
    c = store.claim("meter:main", "meter.reading_1_8_0")
    assert c.status == "needs_human"
    assert [q.reason for q in store.open_questions("inspector")] == ["ambiguous_id"]


def test_existing_pv_within_speaker_correction():
    lines = [(10.0, "Speaker 2", "No, nothing. Just the hot water thing on the roof."),
             (12.0, "Speaker 3", "Well, Jonas has that plug-in thing on his balcony."),
             (15.0, "Speaker 2", "Oh, that. Right, yes, I forgot about that.")]
    store = store_with(lines, {"Speaker 2": "homeowner", "Speaker 3": "other_present"})
    no = ok(store, talk("pv_existing.present", False, "stated", 0, "No, nothing.", store.context))
    ok(store, talk("pv_existing.present", True, "stated", 1, "Jonas has that plug-in thing on his balcony", store.context))
    ok(store, talk("pv_existing.present", True, "stated", 2, "Right, yes, I forgot about that.", store.context))
    c = store.claim("pv_existing:main", "pv_existing.present")
    assert (c.status, c.value) == ("resolved", True)
    assert c.superseded == [no] and not c.opposing


def test_neighbour_distance_measured_beats_estimate_and_moves_bucket():
    lines = [(10.0, "Speaker 2", "Ten, twelve metres?"), (20.0, "Speaker 1", "Seven forty. To their back wall.")]
    store = store_with(lines, {"Speaker 1": "consultant", "Speaker 2": "homeowner"})
    guess = ok(store, talk("hp_outdoor.distance_to_neighbour_m", 11, "estimated", 0, "Ten, twelve metres?", store.context))
    ok(store, talk("hp_outdoor.distance_to_neighbour_m", "seven forty", "measured", 1, "Seven forty.", store.context))
    c = store.claim("hp_outdoor_site:main", "hp_outdoor.distance_to_neighbour_m")
    assert c.value == pytest.approx(7.4) and c.opposing == [guess]
    assert store.catalog.get("hp_outdoor.distance_to_neighbour_m").bucket_of(c.value) == "5-10"


def test_media_speaker_is_stored_but_never_used():
    store = store_with([(5.0, "Speaker 4", "We live in a terraced house, the boiler was in the attic.")], {"Speaker 4": "media"})
    fid = ok(store, talk("property.type", "terraced", "stated", 0, "We live in a terraced house", store.context))
    assert store.facts[fid].speaker_role == "media"
    assert store.claim("property:main", "property.type").status == "unknown"


def test_other_property_facts_never_become_claims():
    store = store_with([(5.0, "Speaker 2", "The rented house has a thirty-year-old oil heating.")], {"Speaker 2": "homeowner"})
    store.add_entity("heating_system:rented_house", scope="other_property")
    ok(store, talk("heating.type", "oil", "stated", 0, "oil heating", store.context, entity="heating_system:rented_house"))
    assert store.claims(topic="heating.type") == []


def test_main_fuse_behind_cover_goes_inspector_then_consultant():
    store = store_with([], required=["scb.main_fuse_rating"])
    ok(store, photo("scb.cover_closed", True, "scb.jpeg"))
    c = store.claim("service_connection_box:main", "scb.main_fuse_rating")
    assert c.status == "unknown"
    [q] = store.open_questions("inspector")
    assert q.topic == "scb.main_fuse_rating" and q.reason == "missing"
    follow = store.mark_unanswerable(q.id, "cover closed")
    assert follow.target == "consultant" and "cover closed" in follow.question
    store.resolve()
    assert store.open_questions("inspector") == []  # not reopened
    assert [x.id for x in store.open_questions("consultant")] == [follow.id]


def test_inspector_answer_resolves_question():
    store = store_with([], required=["roof.tile_type"])
    [q] = store.open_questions("inspector")
    res = store.answer_question(q.id, photo("roof.tile_type", "pantile", "roof.jpeg"))
    assert res.ok and store.questions[q.id].status == "answered"
    assert store.claim("roof:main", "roof.tile_type").value == "pantile"


def test_announced_photo_missing():
    lines = [(860.0, "Speaker 1", "I'll take a photo of the nameplate.")]
    store = store_with(lines, {"Speaker 1": "consultant"}, categories={"boiler.jpeg": ["heating_system"]})
    ok(store, talk("evidence.photo_announced", "heating_nameplate", "announced", 0, "I'll take a photo of the nameplate.",
                   store.context))
    [q] = [q for q in store.open_questions("consultant") if q.reason == "announced_photo_missing"]
    assert "heating_nameplate" in q.question and "14:20" in q.question


def test_equal_sources_disagreeing_is_a_conflict():
    store = store_with([])
    ok(store, photo("roof.tile_type", "pantile", "tile.jpeg"))
    ok(store, photo("roof.tile_type", "slate", "roof.jpeg"))
    c = store.claim("roof:main", "roof.tile_type")
    assert c.status == "conflict" and c.value is None and len(c.fact_ids) == 2
    assert [q.reason for q in store.open_questions()] == ["conflict"]


def test_personal_data_only_from_the_customer_side():
    lines = [(10.0, "Speaker 1", "Seventeenth of March, nineteen sixty-six, right?"),
             (12.0, "Speaker 2", "Seventeenth of March, nineteen sixty-six.")]
    store = store_with(lines, {"Speaker 1": "consultant", "Speaker 2": "other_present"})
    ok(store, talk("person.date_of_birth", "Seventeenth of March, nineteen sixty-six", "stated", 0,
                   "Seventeenth of March, nineteen sixty-six", store.context))
    assert store.claim("person:main", "person.date_of_birth").status == "needs_human"
    ok(store, talk("person.date_of_birth", "1966-03-17", "stated", 1, "Seventeenth of March, nineteen sixty-six.", store.context))
    c = store.claim("person:main", "person.date_of_birth")
    assert (c.status, c.value) == ("resolved", "1966-03-17")


def test_low_quality_photo_alone_needs_a_human():
    store = store_with([])
    ok(store, photo("roof.tile_type", "pantile", "blurry.jpeg", photoQuality=["blur"]))
    assert store.claim("roof:main", "roof.tile_type").status == "needs_human"


def test_user_correction_beats_everything():
    store = store_with([])
    ok(store, photo("roof.tile_type", "pantile", "tile.jpeg"))
    ok(store, photo("roof.tile_type", "pantile", "tile.jpeg", ocr=False, kind="measured"))
    res = store.record_user_correction("roof.tile_type", "slate", author="planner")
    assert res.ok
    user = res.fact_id
    c = store.claim("roof:main", "roof.tile_type")
    assert (c.value, c.winner) == ("slate", user) and c.rule.startswith("enum:user>")


def test_spelled_meter_number_ambiguity_and_photo_confirmation():
    q = "The meter number is one, I, T, R, zero zero five seven, two one four eight, six nine."
    store = store_with([(10.0, "Speaker 1", q)], {"Speaker 1": "consultant"})
    ok(store, talk("meter.number", q, "stated", 0, q, store.context))
    c = store.claim("meter:main", "meter.number")
    assert c.value == "1ITR0057214869" and c.candidates == ["IITR0057214869"] and c.confidence <= 0.6
    assert [x.reason for x in store.open_questions()] == ["ambiguous_id"]
    ok(store, photo("meter.number", "1ITR 0057 2148 69", "meter.jpeg"))
    c = store.claim("meter:main", "meter.number")
    assert c.value == "1ITR0057214869" and not c.candidates and c.status == "resolved"
    assert store.open_questions() == []


def test_meter_number_single_digit_difference_is_a_conflict_not_a_match():
    q = "one E S Y, one one six one, eight four three, nine zero seven."
    store = store_with([(10.0, "Speaker 1", q)], {"Speaker 1": "consultant"})
    ok(store, talk("meter.number", q, "stated", 0, q, store.context))
    ok(store, photo("meter.number", "1ESY1161842907", "meter.jpeg"))
    ok(store, photo("meter.number", "1ESY1161842907", "meter.jpeg", ocr=True))
    c = store.claim("meter:main", "meter.number")
    assert c.value == "1ESY1161842907" and c.cross_source_disagreement and c.opposing


def test_explicit_correction_supersedes():
    lines = [(10.0, "Speaker 2", "The roofer said forty degrees, I think. Roughly."), (900.0, "Speaker 2", "Here. Thirty-five degrees. Not forty.")]
    store = store_with(lines, {"Speaker 2": "homeowner"})
    old = ok(store, talk("roof.pitch_deg", 40, "hedged", 0, "forty degrees, I think", store.context))
    new = ok(store, talk("roof.pitch_deg", "thirty-five", "stated", 1, "Thirty-five degrees", store.context, supersedes=old))
    assert store.facts[old].status == "superseded"
    c = store.claim("roof:main", "roof.pitch_deg")
    assert (c.value, c.winner, c.superseded) == (35, new, [old])


def test_multi_valued_topics_union():
    store = store_with([])
    ok(store, photo("meter_cabinet.condition_sign", "wooden_board", "meter.jpeg"))
    ok(store, photo("meter_cabinet.condition_sign", ["screw_fuses", "no_rcd"], "meter.jpeg"))
    c = store.claim("meter_cabinet:main", "meter_cabinet.condition_sign")
    assert c.value == ["no_rcd", "screw_fuses", "wooden_board"]


# ------------------------------------------------------------------------------------------------- contract and determinism


def build_example_store() -> FactStore:
    lines = [(10.0, "Speaker 2", "They're beaver tails, I think."), (20.0, "Speaker 1", "Seven forty. To their back wall.")]
    store = store_with(lines, {"Speaker 1": "consultant", "Speaker 2": "homeowner"}, required=["scb.main_fuse_rating"])
    ok(store, talk("roof.tile_type", "beaver_tail", "hedged", 0, "beaver tails, I think", store.context))
    ok(store, photo("roof.tile_type", "frankfurt_pan", "tile.jpeg"))
    ok(store, talk("hp_outdoor.distance_to_neighbour_m", 7.4, "measured", 1, "Seven forty.", store.context))
    return store


def test_snapshot_matches_contract_and_is_deterministic(tmp_path):
    schema = json.loads((REPO_ROOT / "contracts" / "fact_store.schema.json").read_text(encoding="utf-8"))
    a, b = build_example_store().snapshot(), build_example_store().snapshot()
    jsonschema.validate(a, schema)
    assert a == b


def test_save_and_load_roundtrip(tmp_path):
    store = build_example_store()
    path = store.save(tmp_path)
    loaded = FactStore.load(path, context=store.context)
    assert [c.dump() for c in loaded.claims()] == [c.dump() for c in store.claims()]


# ------------------------------------------------------------------------------------------------- item-topic map

ITEMS = json.loads((settings.data_catalog / "checklist_items.json").read_text(encoding="utf-8"))


def test_item_topic_map_is_valid_for_the_checklist():
    item_map = ItemTopicMap.load()
    assert item_map.validate(ITEMS) == []
    assert "roof.tile_type" in item_map.required_topics(ITEMS)
    signatures = {i["id"] for i in ITEMS if i["type"] == "Signature"}
    assert not signatures & set(item_map.links)


def _link(item_map: ItemTopicMap, title: str):
    item = next(i for i in ITEMS if i["title"] == title)
    return item, item_map.get(item["id"])


def test_item_draft_maps_claim_to_option():
    store = store_with([])
    ok(store, photo("roof.tile_type", "frankfurt_pan", "tile.jpeg"))
    item, link = _link(ItemTopicMap.load(), "Tile type")
    draft = draft_for_item(store, link)
    expected = next(p["id"] for p in item["parts"] if p["text"] == "Frankfurt pan tile")
    assert draft.status == "filled" and draft.part_ids == [expected] and draft.fact_ids


def test_item_draft_without_matching_option_goes_to_planner():
    lines = [(5.0, "Speaker 2", "It's a terraced house.")]
    store = store_with(lines, {"Speaker 2": "homeowner"})
    ok(store, talk("property.type", "terraced", "stated", 0, "terraced house", store.context))
    _, link = _link(ItemTopicMap.load(), "Property type")
    draft = draft_for_item(store, link)
    assert draft.status == "needs_human" and draft.unmapped_values == ["terraced"]


def test_item_draft_buckets_numbers():
    lines = [(20.0, "Speaker 1", "Three sixty.")]
    store = store_with(lines, {"Speaker 1": "consultant"})
    ok(store, talk("hp_outdoor.distance_to_neighbour_m", "three sixty", "measured", 0, "Three sixty.", store.context))
    item, link = _link(ItemTopicMap.load(), "How far is the heat pump's location from neighbouring buildings?")
    draft = draft_for_item(store, link)
    assert draft.part_ids == [next(p["id"] for p in item["parts"] if p["text"] == "< 5 m")]


# ------------------------------------------------------------------------------------------------- real transcripts

RAW = settings.data_raw


@pytest.mark.skipif(not (RAW / "transcripts").exists(), reason="run scripts/setup_data.py first")
def test_real_transcript_quotes_and_numbers():
    ctx = VisitContext.from_files(RAW / "transcripts" / "transcript-2.json", visit_id="t2")
    store = FactStore(ctx)
    idx = next(i for i, s in enumerate(ctx.segments) if "Seven forty" in s.text)
    store.set_speaker(ctx.segments[idx].speaker, "consultant")
    res = store.record_fact(talk("hp_outdoor.distance_to_neighbour_m", "seven forty", "measured", idx, "Seven forty.", ctx))
    assert res.ok, res.reasons
    assert store.claim("hp_outdoor_site:main", "hp_outdoor.distance_to_neighbour_m").value == pytest.approx(7.4)


# ------------------------------------------------------------------------------------------------- schema parity

SCHEMA = json.loads((REPO_ROOT / "contracts" / "fact_store.schema.json").read_text(encoding="utf-8"))


def _literals(annotation) -> set[str]:
    import typing

    if typing.get_origin(annotation) is typing.Literal:
        return set(typing.get_args(annotation))
    out: set[str] = set()
    for arg in typing.get_args(annotation):
        out |= _literals(arg)
    return out


@pytest.mark.parametrize("name", ["Entity", "Evidence", "Fact", "Claim", "OpenQuestion", "SpeakerRole", "ItemTopicLink"])
def test_models_and_schema_have_the_same_fields_and_enums(name):
    from copilot.fusion import models

    model = getattr(models, name)
    props = SCHEMA["$defs"][name]["properties"]
    fields = {(f.alias or n): f for n, f in model.model_fields.items()}
    assert set(props) == set(fields), f"{name}: schema and models.py disagree"
    assert set(SCHEMA["$defs"][name].get("required", [])) <= set(fields), f"{name}: required field missing in models.py"
    for key, spec in props.items():
        enum = spec.get("enum") or spec.get("items", {}).get("enum")
        if enum:
            assert _literals(fields[key].annotation) == set(enum), f"{name}.{key}"


def test_item_topic_map_file_matches_schema():
    data = json.loads((settings.data_catalog / "item_topic_map.json").read_text(encoding="utf-8"))
    link_schema = {"$defs": SCHEMA["$defs"], **SCHEMA["$defs"]["ItemTopicLink"]}
    for link in data["links"]:
        jsonschema.validate(link, link_schema)
    assert data["topicsVersion"] == json.loads((REPO_ROOT / "contracts" / "topics.json").read_text(encoding="utf-8"))["version"]



# ------------------------------------------------------------------------------------------------- review regressions
# Each test reproduces a finding of the grounding/contract review (2026-12-11) and must stay green.


def test_extractors_cannot_claim_user_authority():
    store = store_with([])
    res = store.record_fact({"topic": "roof.tile_type", "value": "slate", "kind": "stated", "extractedBy": {"stage": "photo_inspector"},
                             "evidence": [{"type": "user", "author": "planner"}]})
    assert not res.ok and "record_user_correction" in res.reasons[0]


def test_speaker_comes_from_the_segment_holding_the_quote():
    lines = [(1.0, "Speaker 1", "Let me check the house type."), (2.0, "Speaker 4", "We live in a terraced house.")]
    store = store_with(lines, {"Speaker 1": "consultant", "Speaker 4": "media"})
    fact = talk("property.type", "terraced", "stated", 1, "terraced house", store.context)
    fact["evidence"][0]["segments"] = [0, 1]
    fid = ok(store, fact)
    assert store.facts[fid].speaker_role == "media"
    assert store.claim("property:main", "property.type").status == "unknown"


def test_mapping_a_speaker_to_media_later_takes_effect():
    store = store_with([(2.0, "Speaker 4", "We live in a terraced house.")])
    ok(store, talk("property.type", "terraced", "stated", 0, "terraced house", store.context))
    claim = store.claim("property:main", "property.type")
    assert claim.status == "unknown" and "wait for their speaker" in claim.explanation  # unmapped: does not count yet
    store.set_speaker("Speaker 4", "homeowner")
    assert store.claim("property:main", "property.type").status == "resolved"
    store.set_speaker("Speaker 4", "media")
    assert store.claim("property:main", "property.type").status == "unknown"


def test_photo_fact_cannot_confirm_its_own_digits():
    store = store_with([])
    fact = photo("meter.number", "1ESY1161", "meter.jpeg")
    fact["evidence"].append({"type": "ocr", "file": "meter.jpeg"})
    ok(store, fact)
    assert store.claim("meter:main", "meter.number").status == "needs_human"


def test_id_roundtrip_ignores_extractor_candidates_and_substrings():
    q = "The main fuse is a 35 amp one."
    store = store_with([(1.0, "Speaker 1", q)], {"Speaker 1": "consultant"})
    res = store.record_fact(talk("meter.number", "99999999", "stated", 0, q, store.context, candidates=["35"]))
    assert not res.ok
    res = store.record_fact(talk("scb.main_fuse_rating", "5", "stated", 0, q, store.context))
    assert not res.ok
    assert store.record_fact(talk("scb.main_fuse_rating", "35", "stated", 0, q, store.context)).ok


@pytest.mark.parametrize("text, iso", [("March 17, 1966", "1966-03-17"), ("March 3rd, 1966", "1966-03-03"), ("31.02.1966", None)])
def test_dates_take_the_year_not_the_day(text, iso):
    from copilot.fusion.normalize import parse_date

    assert parse_date(text) == iso


def test_and_a_half():
    store = store_with([(1.0, "Speaker 1", "It has two and a half kilowatts.")], {"Speaker 1": "consultant"})
    fid = ok(store, talk("heating.power_kw", "two and a half", "stated", 0, "two and a half kilowatts", store.context))
    assert store.facts[fid].value == 2.5
    assert not store.record_fact(talk("heating.power_kw", 2, "stated", 0, "two and a half kilowatts", store.context)).ok


def test_quote_must_match_whole_words():
    store = store_with([(1.0, "Speaker 2", "I don't know.")], {"Speaker 2": "homeowner"})
    assert not store.record_fact(talk("pv_existing.present", False, "stated", 0, "no", store.context)).ok


def test_order_inside_one_segment_and_extractor_time_is_ignored():
    store = store_with([(1.0, "Speaker 2", "No, nothing. Well, there's the balcony kit.")], {"Speaker 2": "homeowner"})
    no = talk("pv_existing.present", False, "stated", 0, "No, nothing.", store.context)
    no["evidence"][0]["time"] = 999.0  # an extractor cannot reorder statements
    ok(store, no)
    ok(store, talk("pv_existing.present", True, "stated", 0, "there's the balcony kit", store.context))
    assert store.claim("pv_existing:main", "pv_existing.present").value is True


def test_supersedes_needs_same_topic_and_speaker_and_is_undone_on_rejection():
    lines = [(1.0, "Speaker 1", "Seven forty. To their back wall."), (2.0, "Speaker 2", "Ten metres I'd say.")]
    store = store_with(lines, {"Speaker 1": "consultant", "Speaker 2": "homeowner"})
    measured = ok(store, talk("hp_outdoor.distance_to_neighbour_m", 7.4, "measured", 0, "Seven forty.", store.context))
    cross = store.record_fact(talk("hp_outdoor.distance_to_neighbour_m", 10, "estimated", 1, "Ten metres", store.context, supersedes=measured))
    assert not cross.ok and store.facts[measured].status == "active"
    other_topic = store.record_fact(talk("roof.pitch_deg", 40, "stated", 0, "forty", store.context, supersedes=measured))
    assert not other_topic.ok
    lines = [(1.0, "Speaker 1", "Eight metres."), (2.0, "Speaker 1", "No, nine metres.")]
    store = store_with(lines, {"Speaker 1": "consultant"})
    old = ok(store, talk("hp_outdoor.distance_to_neighbour_m", 8, "measured", 0, "Eight metres", store.context))
    new = ok(store, talk("hp_outdoor.distance_to_neighbour_m", 9, "measured", 1, "nine metres", store.context, supersedes=old))
    store.reject_fact(new, "review: wrong segment")
    assert store.facts[old].status == "active"
    assert store.claim("hp_outdoor_site:main", "hp_outdoor.distance_to_neighbour_m").value == 8


def test_multi_valued_topics_follow_the_rules():
    store = store_with([])
    ok(store, photo("hot_water.system", "storage_tank", "blurry.jpeg", photoQuality=["ai_text_artifact"]))
    assert store.claim("hot_water:main", "hot_water.system").status == "needs_human"
    store = store_with([])
    ok(store, photo("roof.obstacle", "chimney", "roof.jpeg"))
    ok(store, photo("roof.obstacle", "chimney", "tile.jpeg", kind="absent_observed"))
    assert store.claim("roof:main", "roof.obstacle").status == "conflict"


def test_absent_observed_number_is_not_a_value():
    store = store_with([], required=["roof.pitch_deg"])
    ok(store, photo("roof.pitch_deg", None, "roof.jpeg", kind="absent_observed"))
    c = store.claim("roof:main", "roof.pitch_deg")
    assert c.status == "unknown" and c.value is None


def test_photo_files_fail_closed_without_a_photo_list():
    store = FactStore(VisitContext(visit_id="x"))
    res = store.record_fact(photo("roof.tile_type", "pantile", "invented.jpg"))
    assert not res.ok and "no photo list" in res.reasons[0]


def test_lone_weak_statement_needs_a_human():
    store = store_with([(1.0, "Speaker 2", "Maybe pantiles?")], {"Speaker 2": "homeowner"})
    ok(store, talk("roof.tile_type", "pantile", "hedged", 0, "Maybe pantiles?", store.context, confidence=0.3))
    assert store.claim("roof:main", "roof.tile_type").status == "needs_human"


def test_claim_with_wrong_entity_type_raises():
    store = store_with([])
    with pytest.raises(ValueError, match="heating_system:main"):
        store.claim("heating:main", "heating.type")


def test_item_map_rejects_signatures_and_drafts_never_fill_them():
    from copilot.fusion.models import ItemTopicLink

    sig = next(i for i in ITEMS if i["type"] == "Signature")
    bad = ItemTopicMap([ItemTopicLink(item_id=sig["id"], topics=["person.account_holder"], item_type="Signature")])
    assert any("never answered from facts" in e for e in bad.validate(ITEMS))
    assert draft_for_item(store_with([]), bad.get(sig["id"])).status == "needs_human"
    with pytest.raises(ValueError):
        ItemTopicMap.load(checklist_items=[])  # a map that does not fit the checklist fails loudly
    assert ItemTopicMap.load(checklist_items=ITEMS).links
