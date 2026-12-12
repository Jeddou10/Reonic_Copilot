"""Any checklist (AGENTS.md rule 8, x-001): another checklist's own wording finds the item-topic hints by content
words (copilot.fusion.wording), with type, option and tie guards; the example checklist's map does not change."""
from __future__ import annotations

import json

from copilot.config import settings
from copilot.fusion.mapping import build_item_topic_map
from copilot.fusion.wording import best_match, score, words

EXAMPLE = json.loads((settings.data_catalog / "checklist_items.json").read_text(encoding="utf-8"))


def radio(title: str, options: list[str], kind: str = "Radio") -> dict:
    return {"path": "9.9.9", "block": "", "segment": "", "id": title, "type": kind, "title": title, "description": "",
            "required": True, "parts": [{"id": f"{title}/{o}", "text": o} for o in options], "conditionalAction": None}


def text_item(title: str) -> dict:
    return {**radio(title, []), "type": "Freetext"}


def topics_of(item: dict) -> list[str] | None:
    item_map, _ = build_item_topic_map([item])
    link = item_map.get(item["id"])
    return None if link is None else link.topics


def test_other_wordings_find_the_same_topics():
    assert topics_of(text_item("Electricity meter number")) == ["meter.number"]
    assert topics_of(text_item("Where is the electricity meter?")) == ["meter.location"]
    assert topics_of(radio("Does the meter have to be swapped?", ["Yes", "No"])) == ["meter.change_needed"]
    assert topics_of(radio("Do several meters need to be merged?", ["Yes", "No"])) == ["meters.merge_needed"]
    assert topics_of(radio("Should a second meter be applied for?", ["Yes", "No"])) == ["grid.apply_for_meter"]
    assert topics_of(text_item("Date of birth of the contract holder")) == ["person.date_of_birth"]
    assert topics_of(radio("Solar thermal collectors on the roof?", ["Yes", "No"])) == ["solar_thermal.present"]
    assert topics_of(radio("Distance from the outdoor unit to the nearest neighbouring building",
                           ["< 5 m", "5-10 m", "10-20 m"])) == ["hp_outdoor.distance_to_neighbour_m"]


def test_more_shared_words_break_a_tie_and_the_condition_comes_along():
    item = text_item("Both meter numbers (only if meters are merged)")
    item_map, _ = build_item_topic_map([item])
    link = item_map.get(item["id"])
    assert link.topics == ["meter.number"] and (link.only_if.topic, link.only_if.equals) == ("meters.merge_needed", True)


def test_a_checkbox_takes_the_choice_hint_and_an_option_label_in_other_words():
    item = radio("Where does the hot water come from?", ["Hot water tank", "Instantaneous water heater"], "Checkbox")
    item_map, report = build_item_topic_map([item])
    link = item_map.get(item["id"])
    assert link.topics == ["hot_water.system"]  # not the Freetext "More information about the hot water"
    assert link.value_map == {"storage_tank": item["parts"][0]["id"], "instantaneous_heater": item["parts"][1]["id"]}
    assert not report.problems


def test_unrelated_or_one_word_titles_stay_unmapped():
    assert topics_of(text_item("Photo quality check")) is None
    assert topics_of(text_item("Favourite colour of the front door")) is None
    assert topics_of(radio("Meter?", ["Yes", "No"])) is None  # one shared word is never enough


def test_opposite_sides_and_other_registers_never_match():
    assert score(words("Core hole, inside wall"), words("Wall penetration, outside")) == (0.0, 0)
    assert score(words("Meter 1.8.0 reading"), words("Meter 2.8.0 reading")) == (0.0, 0)
    assert best_match("Wall penetration", [("Wall penetration, inside", "in"), ("Wall penetration, outside", "out")]) is None


def test_the_example_checklist_map_is_unchanged_by_the_fallback():
    _, report = build_item_topic_map(EXAMPLE)
    assert not any("content words" in x for x in report.close)
