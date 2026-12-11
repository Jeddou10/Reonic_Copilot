"""Build data/catalog/item_topic_map.json: which Fact Store topics answer which checklist item.

The spec below names items by their title and options by their text, never by id; ids are looked up in
data/catalog/checklist_items.json and the result is validated (unknown item, option or topic -> error).
For a new checklist built from the same blocks, rerun this script; unmatched items are reported, not guessed.

Run: uv run python scripts/build_item_topic_map.py
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend" / "src"))

from copilot.fusion.items import ItemTopicMap
from copilot.fusion.models import ItemTopicLink
from copilot.fusion.topics import default_catalog

ITEMS = ROOT / "data" / "catalog" / "checklist_items.json"
OUT = ROOT / "data" / "catalog" / "item_topic_map.json"

YES_NO = {"true": "Yes", "false": "No"}

# (item title, topics, entity selector, {topic value or bucket: option text}, note)
SPEC: list[tuple[str, list[str], str | None, dict[str, str], str | None]] = [
    ("Desired system size in kWp", ["customer.pv_size_wish"], None,
     {"<5": "< 5 kWp", "5-7": "5-7 kWp", "7-10": "7-10 kWp", "10-15": "10-15 kWp", "as_much_as_possible": "As much as possible"},
     "Customer wish only; the consultant's proposal never answers it."),
    ("Does the customer want smart energy management?", ["customer.smart_energy_wish"], None, YES_NO, None),
    ("When should the project be carried out?", ["customer.timeline"], None,
     {"asap": "As soon as possible", "2_3_months": "In 2-3 months", "4_6_months": "In 4-6 months", "6_12_months": "In 6-12 months"},
     "'later' has no option: planner decides."),
    ("Competing offer received?", ["customer.competing_offer"], None, YES_NO, None),
    ("Other customer wishes", ["customer.other_wish", "customer.battery_wish", "customer.wallbox_wish"], None, {}, None),
    ("Is the building listed (heritage protection)?", ["property.listed_building"], None, YES_NO, None),
    ("Ownership", ["property.ownership"], None,
     {"owner_primary_residence": "Owner and primary residence", "owner_only": "Owner only", "not_owner": "Not the owner"}, None),
    ("Can scaffolding be put up?", ["property.scaffolding_possible"], None, YES_NO, None),
    ("More information about the building", ["property.build_year", "property.type", "property.scaffolding_note"], None, {}, None),
    ("Roof pitch", ["roof.pitch_deg"], None, {}, "Main roof; dormers are separate roof entities."),
    ("Tile type", ["roof.tile_type"], None,
     {"beaver_tail": "Beaver tail", "flat_tile": "Flat tile", "pantile": "Pantile", "frankfurt_pan": "Frankfurt pan tile",
      "corrugated_fibre_cement": "Other", "slate": "Other", "metal": "Other", "bitumen": "Other", "other": "Other"}, None),
    ("Meter cabinet replacement", ["meter_cabinet.replacement_needed"], None,
     {"yes": "Yes", "no": "No", "not_sure": "Not sure"}, None),
    ("Meter cabinet number", ["meter_cabinet.number"], None, {}, None),
    ("How is hot water supplied?", ["hot_water.system"], None,
     {"storage_tank": "Hot water storage tank", "instantaneous_heater": "Instantaneous water heater"},
     "combi_boiler has no option: planner decides."),
    ("Is there a solar thermal system?", ["solar_thermal.present"], None, YES_NO, None),
    ("More information about the hot water", ["hot_water.system", "hot_water.tank_volume_l", "hot_water.note"], None, {}, None),
    ("What are the dimensions of the narrowest and lowest passage",
     ["hp_indoor.passage_width_cm", "hp_indoor.passage_height_cm"], None, {}, None),
    ("Anything else noticeable",
     ["hp_indoor.note", "hp_indoor.ceiling_height_cm", "heating.type", "heating.brand_model", "heating.install_year", "heating.power_kw"],
     None, {}, None),
    ("How far is the heat pump's location from neighbouring buildings?", ["hp_outdoor.distance_to_neighbour_m"], None,
     {">50": "Detached (> 50 m)", "20-50": "20-50 m", "10-20": "10-20 m", "5-10": "5-10 m", "<5": "< 5 m"}, None),
    ("More information about the outdoor area", ["hp_outdoor.note"], None, {}, None),
    ("Customer's date of birth", ["person.date_of_birth"], None, {}, "Personal data: explicit statement only."),
    ("Option for reduced grid fees", ["grid.para14a_module"], None, {"module_1": "Module 1", "module_2": "Module 2"}, None),
    ("Connection to the control box", ["grid.control_box_connection"], None,
     {"eebus": "EEBUS (digital)", "relay": "Relay contact"}, None),
    ("Existing PV system (incl. balcony solar)", ["pv_existing.present"], None, YES_NO, None),
    ("Details of the existing system", ["pv_existing.detail"], None, {}, None),
    ("Meter number", ["meter.number"], None, {}, "Main meter."),
    ("Meter location", ["meter.location"], None, {}, None),
    ("If meters are merged: both meter numbers", ["meter.number"], "all meter", {}, None),
    ("Property type", ["property.type"], None,
     {"single_family": "Single-family house", "multi_family": "Multi-family house", "semi_detached": "Semi-detached house",
      "apartment": "Apartment", "barn": "Barn", "garage": "Garage", "carport": "Carport"},
     "'terraced' has no option: planner decides."),
    ("Meters need merging?", ["meters.merge_needed"], None, YES_NO, None),
    ("Meter change needed?", ["meter.change_needed"], None, YES_NO, None),
    ("Apply for a meter?", ["grid.apply_for_meter"], None, YES_NO, None),
]


def _title_matches(title: str, spec: str) -> bool:
    """Exact title, or a long spec that is the start of a longer title followed by a space or '('.
    Short titles like 'Meter number' must match exactly, so 'Meter number (heat pump)' is not mapped by accident."""
    if title == spec:
        return True
    return len(spec) >= 25 and title.startswith(spec) and title[len(spec)] in " ("


def build() -> tuple[list[ItemTopicLink], list[str]]:
    items = json.loads(ITEMS.read_text(encoding="utf-8"))
    fillable = [i for i in items if i["type"] in {"Radio", "Checkbox", "Freetext"}]
    links: list[ItemTopicLink] = []
    errors: list[str] = []
    used_specs: set[int] = set()
    for item in fillable:
        n, spec = next(((n, s) for n, s in enumerate(SPEC) if _title_matches(item["title"], s[0])), (None, None))
        if spec is None:
            continue
        used_specs.add(n)
        title, topics, selector, vmap, note = spec
        by_text = {p["text"]: p["id"] for p in item["parts"]}
        value_map = {}
        for key, text in vmap.items():
            if text not in by_text:
                errors.append(f"{item['path']} {title!r}: option {text!r} not found (options: {list(by_text)})")
            else:
                value_map[key] = by_text[text]
        links.append(ItemTopicLink(
            item_id=item["id"], topics=topics, entity_selector=selector, value_map=value_map or None, note=note,
            path=item["path"], item_type=item["type"], title=item["title"],
        ))
    for n, s in enumerate(SPEC):
        if n not in used_specs:
            errors.append(f"spec {s[0]!r} matched no item")
    unmapped = [f"{i['path']} {i['title']}" for i in fillable if i["id"] not in {link.item_id for link in links}]
    errors += ItemTopicMap(links).validate(items, default_catalog())
    if unmapped:
        print("Items without topics (answered outside the Fact Store, e.g. photo quality checks):")
        for u in unmapped:
            print("  ", u)
    return links, errors


def main() -> int:
    links, errors = build()
    if errors:
        print("\n".join(errors))
        return 1
    catalog = default_catalog()
    OUT.write_text(json.dumps({
        "description": "Generated by scripts/build_item_topic_map.py. Do not edit by hand. Shape: ItemTopicLink in contracts/fact_store.schema.json.",
        "checklist": "data/catalog/checklist_items.json",
        "topicsVersion": catalog.version,
        "links": [link.dump() for link in links],
    }, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"Wrote {len(links)} links to {OUT.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
