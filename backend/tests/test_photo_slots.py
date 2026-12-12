"""Slot assignment (B3): category map, assignment rules, strong-model double-check (fake), contract output."""
from __future__ import annotations

import json
from pathlib import Path

import jsonschema
import pytest

from copilot.config import REPO_ROOT, settings
from copilot.photos import slots as S
from copilot.photos.models import PhotoAnalysis, PhotoQuality
from copilot.photos.taxonomy import category_ids

ITEMS = json.loads((settings.data_catalog / "checklist_items.json").read_text(encoding="utf-8"))
SLOT_MAP = json.loads((settings.data_catalog / "slot_category_map.json").read_text(encoding="utf-8"))
SCHEMA = json.loads((REPO_ROOT / "contracts" / "filled_checklist.schema.json").read_text(encoding="utf-8"))


def photo(file, cats, usable="good", confidence="high", description="", issues=()):
    return PhotoAnalysis(file=file, sha256="0" * 64, category=cats[0], categories=list(cats), description=description,
                         quality=PhotoQuality(blur_score=200, brightness=120, usable=usable, issues=list(issues)),
                         confidence=confidence)


def slot(cats=("wall_penetration_inside",), required=True, max_att=10, verify=None, title="Wall penetration, inside"):
    return S.Slot(part_id="p-" + cats[0], item_id="i-" + cats[0], path="9.9", item_title=title,
                  item_description="Where the pipes go through the wall", part_title=title, part_description="",
                  categories=tuple(cats), required=required, max_attachments=max_att, verify=verify)


# ------------------------------------------------------------------ map

def test_slot_map_covers_every_image_part_with_known_categories():
    parts = {p["id"] for i in ITEMS if i["type"] == "Image" for p in i["parts"]}
    links = SLOT_MAP["links"]
    assert {link["partId"] for link in links} == parts
    known = set(category_ids())
    for link in links:
        assert link["categories"] and set(link["categories"]) <= known, link


def test_load_slots_reads_required_and_limits_from_the_checklist():
    slots, warnings = S.load_slots(ITEMS)
    assert not warnings
    assert len(slots) == len(SLOT_MAP["links"])
    part = next(p for i in ITEMS if i["type"] == "Image" for p in i["parts"])
    s = next(s for s in slots if s.part_id == part["id"])
    assert s.required == bool(part["required"]) and s.max_attachments == part["maxAttachments"]


def test_unknown_part_is_reported_not_guessed():
    item = {"id": "x", "type": "Image", "title": "New photo", "parts": [{"id": "new-part", "title": "New", "required": True}]}
    slots, warnings = S.load_slots([item])
    assert slots == [] and "no category map entry" in warnings[0]


def test_another_checklist_with_new_ids_gets_its_photo_slots_by_title():
    """Tester's report: the map is keyed by the example checklist's part ids, so a checklist with other ids got no
    photo slots at all. Parts are now found by title too; a match that is not word-for-word is reported."""
    import copy

    other = copy.deepcopy(ITEMS)
    for n, item in enumerate(other):
        item["id"] = f"other-item-{n}"
        for k, part in enumerate(item.get("parts", [])):
            part["id"] = f"other-part-{n}-{k}"
            if part.get("title") == "Roof tile":
                part["title"] = "Roof tiles"
    base, _ = S.load_slots(ITEMS)
    slots, warnings = S.load_slots(other)
    assert [(s.categories, s.required, s.verify) for s in slots] == [(s.categories, s.required, s.verify) for s in base]
    assert all(s.part_id.startswith("other-part-") for s in slots)
    assert len(warnings) == 1 and "matched by title to 'Roof tile' (same words)" in warnings[0]


def test_a_title_shared_by_parts_with_different_categories_is_not_guessed(tmp_path):
    """Review: a title whose entries disagree must not fall through to a near title ("Overviews ...")."""
    links = [{"partId": "a", "partTitle": "Overview", "categories": ["roof_overview"]},
             {"partId": "b", "partTitle": "Overview", "categories": ["meter_cabinet_open"]},
             {"partId": "c", "partTitle": "Overviews of the scaffolding area", "categories": ["scaffolding_area"]}]
    path = tmp_path / "map.json"
    path.write_text(json.dumps({"links": links}), encoding="utf-8")
    item = {"id": "x", "type": "Image", "title": "Overview", "parts": [{"id": "new", "title": "Overview"}]}
    slots, warnings = S.load_slots([item], path)
    assert slots == [] and "no category map entry" in warnings[0]


@pytest.mark.parametrize("title", ["Meter 3.8.0", "Wall penetration"])
def test_a_sibling_title_is_never_matched_to_its_neighbour(title):
    """Review: with a similarity ratio, "outdoor unit" took the indoor categories and "Meter 1.8.0" the 2.8.0
    `verify`. A title that could be either sibling, or names another register, matches nothing."""
    item = {"id": "x", "type": "Image", "title": title, "parts": [{"id": "new", "title": title}]}
    slots, warnings = S.load_slots([item])
    assert slots == [] and "no category map entry" in warnings[0], (title, [s.part_title for s in slots])


@pytest.mark.parametrize(("title", "categories", "verify_has"), [
    ("Location of the heat pump outdoor unit", ("hp_outdoor_location",), None),
    ("Meter 1.8.0", ("meter_reading",), "1.8.0"),
    ("Meter 2.8.0 (readable meter number and reading)", ("meter_reading",), "2.8.0"),
    ("Roof surface", ("roof_overview",), None),
])
def test_a_sibling_title_matched_by_content_words_gets_its_own_entry_not_the_neighbours(title, categories, verify_has):
    """Any checklist (x-001): content words match another wording, but only to the same side and register."""
    item = {"id": "x", "type": "Image", "title": title, "parts": [{"id": "new", "title": title}]}
    slots, warnings = S.load_slots([item])
    assert [s.categories for s in slots] == [categories] and "content words" in warnings[0]
    assert (slots[0].verify is None) if verify_has is None else verify_has in slots[0].verify


def test_another_checklists_photo_wording_gets_the_right_slots():
    """x-001 regression: "Core hole, inside wall" is the inside wall penetration, never the outside one; "Type plate
    of the heating" is the nameplate slot with its readability check; the 2.8.0 photo keeps the 2.8.0 check."""
    cases = [("Core hole, inside wall", "Core hole seen from inside", ("wall_penetration_inside",)),
             ("Core hole, outside wall", "Core hole seen from outside", ("wall_penetration_outside",)),
             ("Existing heating", "Type plate of the heating", ("heating_nameplate",)),
             ("Existing heating", "Heating system overview", ("heating_system", "hot_water_heater")),
             ("Indoor unit spot", "Planned spot for the indoor unit", ("hp_indoor_location",)),
             ("Where will the outdoor unit stand?", "Spot with some of the surroundings", ("hp_outdoor_location",)),
             ("Solar thermal collectors, photos", "Collectors seen from outside", ("solar_thermal",)),
             ("Feed-in meter photo (2.8.0)", "Meter 2.8.0 with readable meter number", ("meter_reading",))]
    for n, (item_title, part_title, categories) in enumerate(cases):
        item = {"id": f"i{n}", "type": "Image", "title": item_title, "parts": [{"id": f"p{n}", "title": part_title}]}
        slots, _ = S.load_slots([item])
        assert [s.categories for s in slots] == [categories], (item_title, part_title)
    plate, _ = S.load_slots([{"id": "i", "type": "Image", "title": "Existing heating",
                              "parts": [{"id": "p", "title": "Type plate of the heating"}]}])
    assert "nameplate" in plate[0].verify


def test_a_part_title_that_extends_a_long_map_title_matches_it():
    title = "Location of the heat pump indoor unit, with the floor"
    item = {"id": "x", "type": "Image", "title": title, "parts": [{"id": "new", "title": title}]}
    slots, warnings = S.load_slots([item])
    assert [s.categories for s in slots] == [("hp_indoor_location",)] and "(prefix)" in warnings[0]


# ------------------------------------------------------------------ assignment

def test_secondary_category_counts_and_primary_ranks_first():
    s = slot(("hp_outdoor_location",), title="HP outdoor")
    photos = [photo("a.jpg", ["scaffolding_area", "hp_outdoor_location"]), photo("b.jpg", ["hp_outdoor_location"])]
    [r] = S.assign(photos, [s])
    assert [p.file for p in r.placements] == ["b.jpg", "a.jpg"]
    assert r.placements[0].primary and not r.placements[1].primary
    assert r.status == "filled"


def test_unusable_never_assigned_degraded_assigned_and_ranked_after_good():
    s = slot(("roof_overview",), title="Roof")
    photos = [photo("bad.jpg", ["roof_overview"], usable="unusable"),
              photo("dim.jpg", ["roof_overview"], usable="degraded", issues=["dark"]),
              photo("ok.jpg", ["roof_overview"], confidence="medium")]
    [r] = S.assign(photos, [s])
    assert [p.file for p in r.placements] == ["ok.jpg", "dim.jpg"]
    assert "degraded" in r.placements[1].reason and "dark" in r.placements[1].reason


def test_cap_at_max_attachments_with_note():
    s = slot(("roof_overview",), max_att=2, title="Roof")
    [r] = S.assign([photo(f"{n}.jpg", ["roof_overview"]) for n in range(4)], [s])
    assert len(r.placements) == 2 and "2 more" in r.notes[0]


def test_secondary_only_is_needs_human_and_verify_is_needs_human():
    [r] = S.assign([photo("a.jpg", ["scaffolding_area", "hp_outdoor_location"])], [slot(("hp_outdoor_location",))])
    assert r.status == "needs_human" and "side subject" in r.notes[0]
    [r] = S.assign([photo("m.jpg", ["meter_reading"])], [slot(("meter_reading",), verify="the 2.8.0 reading is readable")])
    assert r.status == "needs_human" and "2.8.0" in r.notes[0]


def test_empty_slot_is_missing():
    [r] = S.assign([photo("a.jpg", ["roof_overview"])], [slot()])
    assert r.status == "missing" and r.placements == []


# ------------------------------------------------------------------ double-check

class FakeChecker:
    def __init__(self, yes=(), unsure=(), fail=()):
        self.yes, self.unsure, self.fail, self.calls = set(yes), set(unsure), set(fail), []

    def __call__(self, s, path: Path):
        self.calls.append(path.name)
        if path.name in self.fail:
            raise RuntimeError("boom")
        ans = "yes" if path.name in self.yes else "unsure" if path.name in self.unsure else "no"
        return S.SlotCheckVLM(shows_subject=ans, meets_requirement="not_applicable", reason=f"saw {path.name}")


def test_candidates_prefer_same_family_and_skip_unusable():
    s = slot()
    photos = [photo("roof.jpg", ["roof_overview"]),
              photo("outside.jpg", ["wall_penetration_outside"]),
              photo("blurry.jpg", ["wall_penetration_outside"], usable="unusable"),
              photo("misc.jpg", ["other"], confidence="low")]
    names = [a.file for a in S.candidates_for(s, photos)]
    assert names[0] == "outside.jpg" and "misc.jpg" in names
    assert "blurry.jpg" not in names and "roof.jpg" not in names


def test_double_check_fills_missing_slot_when_strong_model_confirms(tmp_path):
    s = slot()
    photos = [photo("outside.jpg", ["wall_penetration_outside"]), photo("misc.jpg", ["other"])]
    results = S.assign(photos, [s])
    check = FakeChecker(yes={"outside.jpg"})
    S.double_check_missing(results, photos, tmp_path, check)
    [r] = results
    assert r.status == "filled" and r.checked
    assert r.placements[0].confirmed_by == "strong_check" and "triage said" in r.placements[0].reason
    assert set(check.calls) == {"outside.jpg", "misc.jpg"}


def test_double_check_keeps_missing_when_rejected_or_failing(tmp_path):
    s = slot()
    photos = [photo("outside.jpg", ["wall_penetration_outside"]), photo("misc.jpg", ["other"])]
    results = S.assign(photos, [s])
    S.double_check_missing(results, photos, tmp_path, FakeChecker(fail={"outside.jpg"}))
    [r] = results
    assert r.status == "missing" and any("failed" in n for n in r.notes)
    flags, followups = S.flags_and_followups(results)
    assert "double-checked" in flags[0]["text"] and followups[0]["audience"] == "consultant"


def test_double_check_skips_optional_and_primary_filled_slots(tmp_path):
    photos = [photo("outside.jpg", ["wall_penetration_outside"])]
    results = S.assign(photos, [slot(required=False), slot(("wall_penetration_outside",))])
    check = FakeChecker(yes={"outside.jpg"})
    S.double_check_missing(results, photos, tmp_path, check)
    assert check.calls == [] and results[0].status == "missing"


def test_double_check_prunes_rejected_secondary_photos(tmp_path):
    s = slot(("hp_outdoor_location",))
    photos = [photo("yes.jpg", ["scaffolding_area", "hp_outdoor_location"]),
              photo("no.jpg", ["roof_overview", "hp_outdoor_location"])]
    results = S.assign(photos, [s])
    S.double_check_missing(results, photos, tmp_path, FakeChecker(yes={"yes.jpg"}))
    [r] = results
    assert [p.file for p in r.placements] == ["yes.jpg"] and r.status == "filled"


def test_double_check_unconfirmed_requirement_stays_needs_human(tmp_path):
    s = slot(("heating_nameplate",), verify="the nameplate text is readable", title="Nameplate")

    def check(_s, path):
        return S.SlotCheckVLM(shows_subject="yes", meets_requirement="no", reason="nameplate too blurry")

    photos = [photo("heat.jpg", ["heating_system"])]
    results = S.assign(photos, [s])
    S.double_check_missing(results, photos, tmp_path, check)
    assert results[0].status == "needs_human" and results[0].placements[0].confirmed_by == "triage"


def test_status_notes_are_recomputed_after_the_double_check(tmp_path):
    # Confirmed side-subject slot: the "please confirm" note must not survive.
    s = slot(("hp_indoor_location",))
    photos = [photo("room.jpg", ["heating_system", "hp_indoor_location"])]
    results = S.assign(photos, [s])
    S.double_check_missing(results, photos, tmp_path, FakeChecker(yes={"room.jpg"}))
    assert results[0].status == "filled" and not any("side subject" in n for n in results[0].notes)

    # Unmet requirement: the note names the requirement, not "side subject".
    s = slot(("heating_nameplate",), verify="the nameplate text is readable", title="Nameplate")
    results = S.assign([photo("heat.jpg", ["heating_system", "heating_nameplate"])], [s])
    assert results[0].notes == ["To confirm on the photo: the nameplate text is readable."]


def test_unsure_candidates_make_needs_human_not_missing(tmp_path):
    s = slot()
    photos = [photo("outside.jpg", ["wall_penetration_outside"])]
    results = S.assign(photos, [s])

    def check(_s, path):
        return S.SlotCheckVLM(shows_subject="unsure", meets_requirement="not_applicable", reason="too dark to tell")

    S.double_check_missing(results, photos, tmp_path, check)
    [r] = results
    assert r.status == "needs_human" and "unsure" in r.placements[0].reason
    flags, _ = S.flags_and_followups(results)
    assert not any(f["category"] == "missing" for f in flags)


def test_requirement_not_met_gives_a_specific_retake_request(tmp_path):
    s = slot(("heating_nameplate",), verify="the nameplate text is readable", title="Nameplate")
    photos = [photo("heat.jpg", ["heating_system"])]
    results = S.assign(photos, [s])

    def check(_s, path):
        return S.SlotCheckVLM(shows_subject="yes", meets_requirement="no", reason="text too small to read")

    S.double_check_missing(results, photos, tmp_path, check)
    flags, followups = S.flags_and_followups(results)
    [f] = [f for f in flags if f["id"].startswith("photo-retake")]
    assert "text too small" in f["text"] and f["category"] == "quality"
    assert "retake" in followups[0]["question"].lower()


def test_only_unusable_photo_asks_for_a_retake_not_a_new_photo():
    s = slot(("heating_nameplate",), title="Nameplate")
    results = S.assign([photo("blurry.jpg", ["heating_nameplate"], usable="unusable", issues=["blur", "finger"])], [s])
    [r] = results
    assert r.status == "missing" and r.unusable == [("blurry.jpg", "blur, finger")]
    flags, followups = S.flags_and_followups(results)
    assert [f["category"] for f in flags] == ["quality"] and "unusable" in flags[0]["text"]
    assert "retake" in followups[0]["question"]


# ------------------------------------------------------------------ output

def test_image_answers_and_flags_match_the_contract():
    slots, _ = S.load_slots(ITEMS)
    photos = [photo("roof.jpg", ["roof_overview", "scaffolding_area"]),
              photo("dim.jpg", ["meter_cabinet_open"], usable="degraded", issues=["dark"]),
              photo("meter.jpg", ["meter_reading"])]
    results = S.assign(photos, slots)
    answers = S.image_answers(results, ITEMS)
    flags, followups = S.flags_and_followups(results)
    defs = SCHEMA["$defs"]

    def validate(obj, name):
        jsonschema.validate(obj, {"$defs": defs, "$ref": f"#/$defs/{name}"})

    for a in answers:
        validate(a, "ItemAnswer")
        if a["status"] == "needs_human" and not a["evidence"]:
            # personal document nobody provided (AGENTS.md rule 5): no evidence, a note says why
            assert a["confidence"] is None and "Personal document" in a["note"], a
        elif a["status"] != "missing":
            assert a["evidence"], a
        else:
            assert a["confidence"] is None
    for f in flags:
        validate(f, "Flag")
    for q in followups:
        validate(q, "FollowUp")
    assert any(f["category"] == "quality" for f in flags)
    assert {"roof.jpg", "dim.jpg", "meter.jpg"} <= set(S.slots_by_file(results))


@pytest.mark.parametrize("missing", [True, False])
def test_item_status_missing_only_when_required_part_empty(missing):
    slots, _ = S.load_slots(ITEMS)
    roof_parts = [s for s in slots if "roof_overview" in s.categories]
    photos = [] if missing else [photo("roof.jpg", ["roof_overview"])]
    answers = {a["itemId"]: a for a in S.image_answers(S.assign(photos, roof_parts), ITEMS)}
    assert answers[roof_parts[0].item_id]["status"] == ("missing" if missing else "filled")


def test_every_image_item_is_answered_even_without_a_category_map_entry():
    """Another checklist's own wording: a part with no map entry is never dropped and never filled. A whole item
    without one is needs_human; a required unsorted part keeps a mapped item from `filled`."""
    items = [{"id": "x", "type": "Image", "title": "Core hole", "path": "0.0.0",
              "parts": [{"id": "x-p", "title": "Core hole seen from outside", "required": True}]},
             {"id": "m", "type": "Image", "title": "Meter cabinet", "path": "0.0.1",
              "parts": [{"id": "m-a", "title": "Meter cabinet door open", "required": True},
                        {"id": "m-b", "title": "Some part the map does not know", "required": True}]}]
    known = S.Slot(part_id="m-a", item_id="m", path="0.0.1", item_title="Meter cabinet", item_description="",
                   part_title="Meter cabinet door open", part_description="", categories=("meter_cabinet",),
                   required=True, max_attachments=10, verify=None, note=None)
    results = S.assign([photo("cab.jpg", ["meter_cabinet"])], [known])
    answers = {a["itemId"]: a for a in S.image_answers(results, items)}
    assert set(answers) == {"x", "m"}
    assert answers["x"]["status"] == "needs_human" and answers["x"]["value"] == {"slots": {"x-p": []}}
    assert "Core hole seen from outside" in answers["x"]["note"] and answers["x"]["evidence"] == []
    assert answers["m"]["status"] == "needs_human" and answers["m"]["value"]["slots"]["m-b"] == []
    assert answers["m"]["value"]["slots"]["m-a"] == ["cab.jpg"]


def test_a_personal_document_slot_without_a_photo_is_for_a_human_not_missing():
    """Tester's report (a-001): the power-of-attorney items came out "missing"; AGENTS.md rule 5 says personal data
    without an explicit source is `needs_human`. No "Required photo missing" flag either."""
    slots, _ = S.load_slots(ITEMS)
    poa = [s for s in slots if "power_of_attorney" in s.categories]
    results = S.assign([], poa)
    assert poa and all(r.status == "needs_human" and "Personal document" in r.notes[0] for r in results)
    poa_items = {s.item_id for s in poa}
    answers = [a for a in S.image_answers(results, ITEMS) if a["itemId"] in poa_items]
    assert answers and all(a["status"] == "needs_human" for a in answers)


# ------------------------------------------------------------------ after the inspector

class _Rep:
    def __init__(self, file, nd=(), error=None):
        self.file, self.error = file, error
        self.not_determinable = [{"topic": t, "reason": r} for t, r in nd]


class _Report:
    def __init__(self, *photos):
        self.photos = list(photos)


def test_a_meter_photo_without_a_seen_2_8_0_register_leaves_that_slot_only():
    slots, _ = S.load_slots(ITEMS)
    meters = [s for s in slots if "meter_reading" in s.categories]
    feed_in = [s for s in meters if "2.8.0" in (s.verify or "")]
    assert feed_in and len(meters) > len(feed_in)
    results = S.assign([photo("disc.jpg", ["meter_reading"]), photo("read.jpg", ["meter_reading"]),
                        photo("failed.jpg", ["meter_reading"])], meters)
    report = _Report(_Rep("disc.jpg", [("meter.reading_2_8_0", "No separate 2.8.0 register is visible.")]),
                     _Rep("read.jpg"),
                     _Rep("failed.jpg", [("meter.reading_2_8_0", "x")], error="RuntimeError"))
    S.drop_unseen_registers(results, report)
    for r in results:
        files = [p.file for p in r.placements]
        if r.slot in feed_in:
            assert files == ["read.jpg", "failed.jpg"] and any("no 2.8.0 register" in n for n in r.notes)
        else:  # 1.8.0: every meter has it, an unread photo stays for a retake
            assert files == ["disc.jpg", "read.jpg", "failed.jpg"]


def test_a_2_8_0_slot_emptied_by_the_inspector_is_missing_with_no_value_and_no_flag():
    slots, _ = S.load_slots(ITEMS)
    feed_in = [s for s in slots if "meter_reading" in s.categories and "2.8.0" in (s.verify or "")]
    results = S.assign([photo("disc.jpg", ["meter_reading"])], feed_in)
    S.drop_unseen_registers(results, _Report(_Rep("disc.jpg", [("meter.reading_2_8_0", "Only 1.8.0 is shown.")])))
    assert all(r.status == "missing" and not r.placements for r in results)
    assert not any("To confirm" in n for r in results for n in r.notes)
    answers = S.image_answers(results, ITEMS)
    assert answers and all(not any(a["value"]["slots"].values()) for a in answers)
    assert not any(r.slot.required for r in results)  # example checklist: the 2.8.0 photo is optional
    assert S.flags_and_followups(results) == ([], [])


def test_a_declined_item_with_an_optional_unsorted_part_stays_not_applicable():
    """Review of the every-item change: all mapped parts not_applicable (customer declined) and one optional part
    with no map entry: the item stays not_applicable, no "please pick the photo"."""
    item = {"id": "hp", "type": "Image", "title": "Heat pump photos", "path": "0.0.0",
            "parts": [{"id": "pA", "title": "Heat pump outdoor unit", "required": True},
                      {"id": "pB", "title": "Optional odd wording", "required": False}]}
    slot = S.Slot(part_id="pA", item_id="hp", path="", item_title="Heat pump photos", item_description="",
                  part_title="Heat pump outdoor unit", part_description="", categories=("x",), required=True,
                  max_attachments=3)
    r = S.SlotResult(slot=slot, status="not_applicable", notes=["Suggested not applicable: declined."])
    (a,) = S.image_answers([r], [item])
    assert a["status"] == "not_applicable" and "pick the photo" not in (a["note"] or "")
    item["parts"][1]["required"] = True  # a required part nobody sorted: a person decides
    assert S.image_answers([r], [item])[0]["status"] == "needs_human"


def _reading_slots():
    slots, _ = S.load_slots(ITEMS)
    reading = [s for s in slots if "meter_reading" in s.categories and "1.8.0" in (s.verify or "")]
    assert reading
    return reading


def test_1_8_0_photos_nobody_can_read_get_a_retake_flag_from_the_inspector():
    """a-001: the glare photo and a too-small display both sit in 'Photo of meter 1.8.0', status needs_human, but
    nobody asked for a new photo (the strong double-check skips optional slots)."""
    results = S.assign([photo("glare.jpg", ["meter_reading"]), photo("small.jpg", ["meter_reading"])], _reading_slots())
    before = [r.status for r in results]
    S.flag_unreadable_readings(results, _Report(
        _Rep("glare.jpg", [("meter.reading_1_8_0", "Strong glare obscures the display; no digits are legible.")]),
        _Rep("small.jpg", [("meter.reading_1_8_0", "The display digits are too small.")])))
    assert [r.status for r in results] == before and all(s == "needs_human" for s in before)
    assert all(p.retake and p.retake_by == "inspector" for r in results for p in r.placements)
    flags, followups = S.flags_and_followups(results)
    retakes = [f for f in flags if f["id"].startswith("photo-retake-")]
    assert len(retakes) == len(results) and followups
    assert all("Photo inspector: Strong glare" in f["text"] and "Strong model" not in f["text"] for f in retakes)


def test_no_1_8_0_retake_when_one_photo_is_readable_or_was_not_inspected():
    for report in (_Report(_Rep("glare.jpg", [("meter.reading_1_8_0", "glare")]), _Rep("read.jpg")),
                   _Report(_Rep("glare.jpg", [("meter.reading_1_8_0", "glare")]),
                           _Rep("read.jpg", [("meter.reading_1_8_0", "x")], error="RuntimeError")),
                   _Report(_Rep("glare.jpg", [("meter.reading_1_8_0", "glare")]))):
        results = S.assign([photo("glare.jpg", ["meter_reading"]), photo("read.jpg", ["meter_reading"])],
                           _reading_slots())
        S.flag_unreadable_readings(results, report)
        assert not any(p.retake for r in results for p in r.placements)
        assert not [f for f in S.flags_and_followups(results)[0] if f["id"].startswith("photo-retake-")]


def test_an_unreadable_meter_number_alone_raises_no_retake():
    results = S.assign([photo("serial.jpg", ["meter_reading"])], _reading_slots())
    S.flag_unreadable_readings(results, _Report(_Rep("serial.jpg", [("meter.number", "serial too small")])))
    assert not any(p.retake for r in results for p in r.placements)
