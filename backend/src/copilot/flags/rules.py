"""Stage 9 flag rules (task C5): planner warnings and follow-up questions from the Fact Store. Code only.

Each rule reads one topic's claim (photo and transcript facts alike; today only photo facts exist) and decides
from the claim's value and status, never from raw model output:

| flag id (contracts/topics.json `flags`) | topic | fires when |
|---|---|---|
| asbestos | roof.asbestos_suspect | True, or a disputed / unsure claim where True is a candidate |
| meter_cabinet_replacement | meter_cabinet.replacement_needed | yes (high), not_sure (medium) |
| main_fuse_unknown | scb.main_fuse_rating | not settled (cover closed, not photographed, unsure) and a heat pump or wallbox is in scope |
| no_hot_water_tank | hot_water.system | an instantaneous heater or combi boiler and no storage tank |
| access_too_narrow | hp_indoor.passage_width_cm / _height_cm | below MIN_PASSAGE_*; not measured -> low reminder |
| outdoor_unit_close_to_neighbour | hp_outdoor.distance_to_neighbour_m | under 10 m (DOMAIN buckets "<5", "5-10") |
| listed_building | property.listed_building | True |
| existing_system_undocumented | pv_existing.present / solar_thermal.present | True, but no photo shows it (names pv_existing.detail, e.g. "balcony kit") |
| solar_thermal_with_pv | solar_thermal.present | True (settled) and PV in scope: removal or keeping must be decided, old pipes capped |
| (generic) conflict | any topic | sources disagree (`conflict` or `crossSourceDisagreement`) and no rule above covers it; a photo-vs-talk dispute on a topic no item links goes on the items of the same entity type |

A rule only fires when this checklist asks about the topic (an item links it) and the customer has not declined that
item's product; safety rules (asbestos, listed building) fire regardless. After a Refine edit that could not reach the
Fact Store (a band such as "Detached (> 50 m)", a two-topic Freetext, an "other" option), the store still holds the old
fact, so a warning must not contradict what the planner answered (`planner_answers`, filled answers only). It is
settled only where the answer says the problem is not there: a neighbour band of 10 m or more; any answer on the
passage when the hit is only the "not measured" reminder; any filled answer on a generic conflict or open question
(the planner chose). Every other rule, and every safety rule, only follows the store. Evidence comes from the facts behind the
claim; the grounding verifier (stage 8) checks it afterwards. Open questions the Fact Store addresses to the
consultant or homeowner become follow-ups. Thresholds and wording: docs/DOMAIN.md "Typical flags a planner wants".
"""
from __future__ import annotations

import re
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

from copilot.answering.render import label, value_text
from copilot.fusion import FactStore
from copilot.fusion.items import ItemTopicMap, is_all_selector, on_visited_property
from copilot.fusion.models import Claim, Fact

MIN_PASSAGE_WIDTH_CM = 70
"""Tower indoor units and tanks are about 60 cm wide and 62-68 cm deep (Clivet, Ecoforest data sheets): narrower
than 70 cm leaves no room to carry them. A guess to confirm with a Reonic installer (docs/DECISIONS.md)."""
MIN_PASSAGE_HEIGHT_CM = 180
"""Tower units are 1.7-2.0 m tall: below 180 cm they must be tilted, which not every unit allows."""
NEIGHBOUR_CLOSE_M = 10
SETTLED = ("resolved",)


@dataclass(frozen=True)
class Hit:
    level: str
    category: str
    text: str
    action: str
    claims: tuple[Claim, ...] = ()
    question: str | None = None
    audience: str = "consultant"


Rule = Callable[["Ctx"], Hit | None]


@dataclass
class Ctx:
    """What a rule may ask: the claim of a topic, whether this checklist asks about it, and which products
    (scope topics such as customer.wants_heat_pump) still have items in scope."""
    store: FactStore
    in_scope_topics: set[str]
    products: set[str] = field(default_factory=set)
    all_objects: set[str] = field(default_factory=set)
    """Topics an item reads over every object of a kind (`entitySelector: "all <type>"`): the rules see what the
    item shows, not only `<type>:main`."""

    def claim(self, topic: str) -> Claim | None:
        t = self.store.catalog.get(topic)
        if t is None:
            return None
        main = self.store.claim(t.default_entity(), topic)
        if topic not in self.all_objects:
            return main
        etype = t.default_entity().split(":", 1)[0]
        settled = [c for c in self.store.claims(topic=topic, entity_type_=etype)
                   if c.status in SETTLED and c.value not in (None, "", []) and on_visited_property(self.store, c.entity)]
        if not settled:
            return main
        if all(isinstance(c.value, (int, float)) and not isinstance(c.value, bool) for c in settled):
            # the narrowest passage point, the closest spot to the neighbours: the side a warning must see
            return min(settled, key=lambda c: c.value)
        if t.multi:
            union = [v for c in settled for v in (c.value if isinstance(c.value, list) else [c.value])]
            first = main if main in settled else settled[0]
            return first.model_copy(update={
                "value": list(dict.fromkeys(union)),
                "fact_ids": list(dict.fromkeys(f for c in settled for f in c.fact_ids)),
                "opposing": list(dict.fromkeys(f for c in settled for f in c.opposing)),
                "candidates": list(dict.fromkeys(v for c in settled for v in (c.candidates or []))) or None,
                "cross_source_disagreement": any(c.cross_source_disagreement for c in settled)})
        return main

    def asked(self, *topics: str) -> bool:
        return any(t in self.in_scope_topics for t in topics)


# ------------------------------------------------------------------------------------------------ helpers

def _values(claim: Claim | None) -> list[Any]:
    """The claim's value; when it is unsure or disputed also its candidates (the value first)."""
    if claim is None:
        return []
    vals: list[Any] = []
    for v in [claim.value, *([] if claim.status in SETTLED else claim.candidates or [])]:
        for x in (v if isinstance(v, list) else [v]):
            if x is not None and x not in vals:
                vals.append(x)
    return vals


def _facts(store: FactStore, claim: Claim | None) -> list[Fact]:
    """Active facts behind the claim, both sides of a dispute."""
    if claim is None:
        return []
    facts = [store.fact(f) for f in dict.fromkeys([*claim.fact_ids, *claim.opposing])]
    return [f for f in facts if f is not None and f.status == "active"]


def _said(store: FactStore, claim: Claim | None) -> list[Any]:
    """Every value any source gave (a photo that saw nothing counts as False): a warning must not miss one side."""
    vals: list[Any] = []
    for f in _facts(store, claim):
        v = False if f.kind == "absent_observed" and f.value is None else f.value
        for x in (v if isinstance(v, list) else [v]):
            if x is not None and x not in vals:
                vals.append(x)
    return vals


def _disputed(claim: Claim | None) -> bool:
    return claim is None or claim.status not in SETTLED or claim.cross_source_disagreement


def _number(store: FactStore, claim: Claim | None) -> float | None:
    """The number a flag talks about: the claim's value when it is settled and undisputed (a tape measure of 6.20 m
    beats a guess of 3 m, so the flag says 6.2); otherwise the smallest value anyone gave (the safe side for distances
    and passages, worded "not confirmed")."""
    def num(v: object) -> bool:
        return isinstance(v, int | float) and not isinstance(v, bool)
    if claim is not None and not _disputed(claim) and num(claim.value):
        return float(claim.value)
    vals = [v for v in [*_values(claim), *_said(store, claim)] if num(v)]
    return min(vals) if vals else None


_HOW = {"measured": "measured", "estimated": "estimated", "hedged": "guessed", "observed": "seen"}


def _sourced_numbers(store: FactStore, claim: Claim | None, unit: str) -> list[str]:
    """Each distinct number behind a disputed claim with where it comes from: '8 m estimated on a photo'."""
    out: list[str] = []
    nums = [f for f in _facts(store, claim) if isinstance(f.value, int | float) and not isinstance(f.value, bool)]
    for f in sorted(nums, key=lambda f: f.value):  # the smallest first: it is why the flag fires
        v = f.value
        if not isinstance(v, int | float) or isinstance(v, bool):
            continue
        if f.source == "photo":
            how, where = _HOW.get(f.kind, "seen"), "on a photo"
        elif f.source == "talk":
            how = _HOW.get(f.kind, "said")
            where = "" if how == "said" else "in the conversation"
        else:  # a planner's entry or a document
            how, where = "given", "by the planner" if f.source == "user" else "in a document"
        part = " ".join(x for x in (f"{v:g} {unit}", how, where) if x)
        if not any(p.startswith(f"{v:g} {unit} ") or p == f"{v:g} {unit}" for p in out):
            out.append(part)
    return out


def _unsure(claim: Claim | None) -> str:
    return " (not confirmed)" if _disputed(claim) else ""


def _label(topic: str) -> str:
    """Planner wording of a topic, the same as the answers use: 'hot_water.tank_volume_l' -> 'tank volume'."""
    return label(topic)


# ------------------------------------------------------------------------------------------------ rules

def asbestos(c: Ctx) -> Hit | None:
    claim = c.claim("roof.asbestos_suspect")
    if True not in [*_values(claim), *_said(c.store, claim)]:
        return None
    sure = not _disputed(claim) and claim.value is True
    return Hit("high", "safety", "Possible asbestos roof (corrugated fibre cement)" + ("" if sure else
               " (not confirmed: the sources disagree or are unclear)") + ". Do not drill or walk on it before an "
               "assessment.", "Have the roof sheets assessed for asbestos before planning any roof work.", (claim,),
               "Is the roof covered with corrugated fibre cement sheets, and from which year is the building?")


def meter_cabinet(c: Ctx) -> Hit | None:
    claim = c.claim("meter_cabinet.replacement_needed")
    if claim is None or not (c.asked("meter_cabinet.replacement_needed", "meter_cabinet.condition_sign") or c.products):
        return None
    vals = [*_values(claim), *_said(c.store, claim)]
    if "yes" not in vals and "not_sure" not in vals:
        return None
    signs = c.claim("meter_cabinet.condition_sign")
    sign_text = ", ".join(str(v).replace("_", " ") for v in _values(signs)) if signs else ""
    level = "high" if claim.value == "yes" and not _disputed(claim) else "medium"
    return Hit(level, "overlooked", "Meter cabinet replacement likely" + (f": {sign_text}" if sign_text else "")
               + _unsure(claim) + ".", "Plan a meter cabinet replacement in the offer; confirm with an electrician.",
               tuple(x for x in (claim, signs) if x is not None))


LOAD_PRODUCT_SCOPES = {"customer.wants_heat_pump"}
WALLBOX_TOPIC = "customer.wallbox_wish"
"""A heat pump in scope or a wallbox wish makes the main fuse matter (DOMAIN: 'heat pump plus wallbox load')."""


def main_fuse(c: Ctx) -> Hit | None:
    wallbox = c.claim(WALLBOX_TOPIC)
    if not (c.asked("scb.main_fuse_rating") or c.products & LOAD_PRODUCT_SCOPES
            or (wallbox is not None and wallbox.value is True)):
        return None
    claim = c.claim("scb.main_fuse_rating")
    if claim is not None and not _disputed(claim) and claim.value:
        return None
    cover = c.claim("scb.cover_closed")
    facts = _facts(c.store, claim)
    readings = [v for v in _said(c.store, claim) if v]
    if len(readings) > 1:
        head = "Main fuse rating unclear: the readings disagree (" + " vs ".join(map(str, readings)) + ")"
    elif readings:
        source = {f.source for f in facts}
        where = "a photo" if source == {"photo"} else "the conversation" if source == {"talk"} else "the sources"
        head = f"Main fuse rating not confirmed: {readings[0]} from {where}, not double-checked"
    elif cover is not None and True in _values(cover):
        head = "Main fuse rating unknown: the service connection box is closed"
    else:
        head = "Main fuse rating unknown: no fuse rating recorded yet"
    return Hit("medium", "missing", f"{head}. It decides whether a heat pump or wallbox fits the grid connection.",
               "Ask for a photo of the open box or the rating from the grid operator.",
               tuple(x for x in (cover, claim) if x is not None),
               "Could you send a photo of the main fuse in the service connection box (cover open, rating readable)?")


def hot_water_tank(c: Ctx) -> Hit | None:
    claim = c.claim("hot_water.system")
    if not c.asked("hot_water.system") or claim is None or claim.status not in SETTLED:
        return None
    vals = set(_values(claim))
    if "storage_tank" in vals or not vals & {"instantaneous_heater", "combi_boiler"}:
        return None
    kind = "a combi boiler" if "combi_boiler" in vals else "an instantaneous heater"
    if "storage_tank" in [*(claim.candidates or []), *_said(c.store, claim)] or claim.cross_source_disagreement:
        return Hit("medium", "conflict", f"Possibly no hot water tank (not confirmed: {kind} seen, but a source "
                   "mentions a tank). A heat pump usually needs one.", "Check on site whether there is a hot water "
                   "tank.", (claim,), "Is there a hot water storage tank in the house?")
    return Hit("medium", "overlooked", f"No hot water tank: the house uses {kind}. A heat pump usually needs a new "
               "hot water tank.", "Include a hot water tank in the offer and check the space for it.", (claim,))


def passage(c: Ctx) -> Hit | None:
    topics = ("hp_indoor.passage_width_cm", "hp_indoor.passage_height_cm")
    if not c.asked(*topics):
        return None
    width, height = (c.claim(t) for t in topics)
    w, h = _number(c.store, width), _number(c.store, height)
    narrow = w is not None and w < MIN_PASSAGE_WIDTH_CM
    low = h is not None and h < MIN_PASSAGE_HEIGHT_CM
    small = ([f"width {w:g} cm"] if narrow else []) + ([f"height {h:g} cm"] if low else [])
    claims = tuple(x for x in (width, height) if x is not None)
    if small:
        return Hit("medium", "overlooked", f"Access too narrow for the indoor unit or tank: passage {' and '.join(small)}"
                   f"{_unsure(width if narrow else height)}.",
                   "Check the narrowest passage on site; plan a smaller or split unit if needed.", claims)
    if w is None and h is None:
        return Hit("low", "missing", "Passage to the boiler room not measured (width and height of the narrowest "
                   "point).", "Ask the consultant for the clear width and height of the narrowest passage.", claims,
                   "What are the clear width and height of the narrowest passage to the boiler room?")
    return None


def neighbour(c: Ctx) -> Hit | None:
    claim = c.claim("hp_outdoor.distance_to_neighbour_m")
    d = _number(c.store, claim)
    if not c.asked("hp_outdoor.distance_to_neighbour_m") or d is None or d >= NEIGHBOUR_CLOSE_M:
        return None
    sides = _sourced_numbers(c.store, claim, "m") if _disputed(claim) else []
    if len(sides) > 1 and sides[0].startswith(f"{d:g} m "):  # the listed smallest value is why it fires
        # the flag must not show one number next to a quote that says another (c-002: 8 m guessed on a photo,
        # "About fourteen metres" said): every value with its source, the smallest is why it fires
        text = f"Outdoor unit may be close to neighbours: {' vs '.join(sides)} (not confirmed). Under {NEIGHBOUR_CLOSE_M} m noise limits may apply."
    else:
        text = f"Outdoor unit close to neighbours: about {d:g} m{_unsure(claim)}. Noise limits may apply."
    return Hit("medium", "overlooked", text, "Check the noise limits and the distance to the neighbour's windows.", (claim,),
               "How far is the planned outdoor unit spot from the neighbour's house and windows?")


def listed_building(c: Ctx) -> Hit | None:
    claim = c.claim("property.listed_building")
    if True not in [*_values(claim), *_said(c.store, claim)]:
        return None
    unsure = "" if not _disputed(claim) and claim.value is True else " (not confirmed: the sources disagree)"
    return Hit("high", "overlooked", f"Listed building{unsure}: permits are needed for visible changes.",
               "Check the monument protection rules before planning the roof or outdoor unit.", (claim,))


def undocumented_system(c: Ctx) -> Hit | None:
    hits = []
    for topic, name in (("pv_existing.present", "existing PV system"), ("solar_thermal.present", "solar thermal system")):
        claim = c.claim(topic)
        if claim is None or claim.status not in SETTLED or claim.value is not True or not (c.asked(topic) or c.products):
            continue
        # only a photo that SHOWS the system documents it: a roof photo that did not see a balcony kit does not
        if any(f.source == "photo" and f.kind != "absent_observed" and f.id in claim.fact_ids
               for f in _facts(c.store, claim)):
            continue
        hits.append((name, claim))
    if not hits:
        return None
    names = " and ".join(n for n, _ in hits)
    claims = tuple(cl for _, cl in hits)
    detail = c.claim("pv_existing.detail")
    kinds = [str(v) for v in _values(detail) if isinstance(v, str) and v.strip()]
    if kinds and any(cl.topic == "pv_existing.present" for cl in claims):
        # the planner sees which system was meant (c-003: the son's balcony kit, not a roof system)
        names = names.replace("existing PV system", f"existing PV system ({'; '.join(kinds)})", 1)
        claims = (*claims, detail)
    return Hit("medium", "missing", f"The {names} was mentioned but no photo shows it.",
               "Ask for photos and details (size, age, where it is).", claims,
               f"Could you send photos of the {names}?")


PV_SCOPE = "customer.wants_pv"


def solar_thermal_with_pv(c: Ctx) -> Hit | None:
    """An existing solar thermal system on a roof that gets PV: the two compete for roof area, so the offer must say
    whether it comes off (old collector pipes capped and sealed, glycol drained) or stays and shrinks the PV field
    (TRANSCRIPT_DIGESTS T2 overlooked issues: "Old solar thermal piping ... must be capped and sealed")."""
    claim = c.claim("solar_thermal.present")
    if PV_SCOPE not in c.products or claim is None or claim.status not in SETTLED or claim.value is not True \
            or claim.cross_source_disagreement:
        return None
    return Hit("medium", "overlooked", "Existing solar thermal system on the roof while PV is planned: decide whether "
               "it is removed (pipes capped and sealed, fluid drained) or kept (less roof area for PV).",
               "Agree with the customer on removing or keeping the solar thermal system and price the removal.",
               (claim,), "Should the existing solar thermal system be removed for the PV, or kept?")


RULES: list[tuple[str, tuple[str, ...], Rule]] = [
    ("asbestos", ("roof.asbestos_suspect",), asbestos),
    ("meter_cabinet_replacement", ("meter_cabinet.replacement_needed", "meter_cabinet.condition_sign"), meter_cabinet),
    ("main_fuse_unknown", ("scb.main_fuse_rating", "scb.cover_closed"), main_fuse),
    ("no_hot_water_tank", ("hot_water.system",), hot_water_tank),
    ("access_too_narrow", ("hp_indoor.passage_width_cm", "hp_indoor.passage_height_cm"), passage),
    ("outdoor_unit_close_to_neighbour", ("hp_outdoor.distance_to_neighbour_m",), neighbour),
    ("listed_building", ("property.listed_building",), listed_building),
    ("existing_system_undocumented", ("pv_existing.present", "solar_thermal.present"), undocumented_system),
    ("solar_thermal_with_pv", ("solar_thermal.present",), solar_thermal_with_pv),
]
"""(flag id, topics it covers, rule). Topics of a rule that fired get no extra generic conflict flag."""


# ------------------------------------------------------------------------------------------------ evidence

def claim_evidence(store: FactStore, claims: tuple[Claim, ...] | list[Claim], limit: int = 4) -> list[dict]:
    """Output evidence (filled_checklist.schema.json) from the facts behind the claims, both sides of a dispute.
    OCR evidence is shown as photo evidence. At most `limit` entries, no duplicates."""
    out: list[dict] = []
    for claim in claims:
        for fid in [*claim.fact_ids, *claim.opposing]:
            f = store.fact(fid)
            if f is None or f.status == "rejected":
                continue
            for ev in f.evidence:
                e = ev.dump()
                if e.get("type") == "ocr":
                    e["type"] = "photo"
                if e.get("type") == "photo":
                    seen = "not seen" if f.kind == "absent_observed" and f.value in (None, False) else f.value
                    e.setdefault("note", f"{_label(claim.topic)}: {seen}")
                if e not in out:
                    out.append(e)
    return out[:limit]


# ------------------------------------------------------------------------------------------------ run

QUESTION_WORDING = {
    "conflict": "The sources disagree on the {label}: which is right?",
    "low_quality": "Please confirm the {label}: the evidence is weak (a poor photo or a hedged statement).",
    "ambiguous_id": "Please confirm the {label}: it could be read in more than one way.",
    "announced_photo_missing": "A photo of the {label} was announced but is not in the upload: could you add it?",
    "not_given": "The {label} was asked for in the conversation but not given: please get it from the customer.",
}
"""Planner wording for Fact Store questions (their own `question` text is a resolver note, not for people)."""

def _topic_items(item_map: ItemTopicMap, store: FactStore) -> dict[str, list[str]]:
    """Topic -> item ids of this checklist that ask for it and are in scope (product not declined)."""
    out: dict[str, list[str]] = {}
    for item_id, link in item_map.links.items():
        if item_map.out_of_scope(store, item_id) is not None:
            continue
        for t in link.topics:
            out.setdefault(t, []).append(item_id)
    return out


def _items_by_entity_type(store: FactStore, topic_items: dict[str, list[str]]) -> dict[str, list[str]]:
    """Entity type (e.g. solar_thermal) -> in-scope item ids that ask about any topic of that type."""
    out: dict[str, list[str]] = {}
    for key, ids in topic_items.items():
        topic = store.catalog.get(key)
        if topic is not None:
            out.setdefault(topic.entity, [])
            out[topic.entity] += [i for i in ids if i not in out[topic.entity]]
    return out


def _both_sides(store: FactStore, claim: Claim, per_side: int = 2) -> list[dict]:
    """Evidence of the winning side and of the losing side (`claim_evidence` on each), so both stay visible."""
    win = claim_evidence(store, [claim.model_copy(update={"opposing": []})], per_side)
    lose = claim_evidence(store, [claim.model_copy(update={"fact_ids": []})], per_side)
    return win + [e for e in lose if e not in win]


def _band_floor(key: str) -> float | None:
    """Lowest distance of a band option key ("<5" -> 0, "10-20" -> 10, ">50" -> 50), None for anything else."""
    if re.fullmatch(r"<\s*\d+(\.\d+)?", key):
        return 0.0
    m = re.fullmatch(r"(?:>\s*)?(\d+(?:\.\d+)?)(?:\s*-\s*\d+(?:\.\d+)?)?", key)
    return float(m.group(1)) if m else None


def _set_by_user(store: FactStore, topics: tuple[str, ...]) -> bool:
    """True when a planner's edit was recorded on one of the topics (store.record_user_correction)."""
    return any(f.topic in topics and f.status == "active" and "user" in f.evidence_types for f in store.facts.values())


def run(store: FactStore, item_map: ItemTopicMap,
        photo_items: dict[str, list[str]] | None = None,
        planner_answers: dict[str, dict] | None = None) -> tuple[list[dict], list[dict]]:
    """(flags, follow-ups) from the Fact Store, in contract shape (contracts/filled_checklist.schema.json).
    `photo_items` (file -> Image item ids, from slot assignment) also links a flag to the photo items whose photos
    it cites, e.g. the main-fuse flag to "Photo of the service connection box". `planner_answers`: item id -> the
    planner's filled answer from Refine (not photo slots); see the module docstring for what it settles."""
    planner_answers = {i: a for i, a in (planner_answers or {}).items() if a.get("status") == "filled"}
    topic_items = _topic_items(item_map, store)
    products = {t for i, t in item_map.scopes.items() if item_map.out_of_scope(store, i) is None}
    all_objects = {t for link in item_map.links.values() if is_all_selector(link) for t in link.topics}
    ctx = Ctx(store, set(topic_items), products, all_objects)
    flags: list[dict] = []
    followups: list[dict] = []
    covered: set[str] = set()

    def items_for(topics: tuple[str, ...], evidence: list[dict] | None = None) -> list[str]:
        by_photo = [i for e in evidence or [] if e.get("type") == "photo"
                    for i in (photo_items or {}).get(e.get("file", ""), [])]
        return list(dict.fromkeys([*(i for t in topics for i in topic_items.get(t, [])), *by_photo]))

    def answered(topics: tuple[str, ...]) -> list[dict] | None:
        """The planner's answers on every in-scope item asking about the topics, None when one is left open or the
        edit reached the store (then the rules already ran on the planner's value)."""
        asking = items_for(topics)
        if not asking or any(i not in planner_answers for i in asking) or _set_by_user(store, topics):
            return None
        return [planner_answers[i] for i in asking]

    def far_band(answer: dict) -> bool:
        link = item_map.get(answer["itemId"])
        keys = {pid: k for k, pid in (link.value_map or {}).items()} if link is not None else {}
        floors = [_band_floor(keys.get(pid, "")) for pid in (answer.get("value") or {}).get("partIds", [])]
        return bool(floors) and all(f is not None and f >= NEIGHBOUR_CLOSE_M for f in floors)

    def settled_by_planner(flag_id: str, topics: tuple[str, ...], hit: Hit) -> bool:
        answers = answered(topics)
        if answers is None:
            return False
        if flag_id == "outdoor_unit_close_to_neighbour":
            return all(far_band(a) for a in answers)
        if flag_id == "access_too_narrow":
            return hit.category == "missing"  # "not measured": the planner gave the passage; "too narrow" stays
        return False

    questioned: set[str] = set()
    for flag_id, topics, rule in RULES:
        hit = rule(ctx)
        if hit is None:  # a rule that stays silent leaves its topics to the generic conflict flag and questions
            continue
        covered.update(topics)
        if settled_by_planner(flag_id, topics, hit):
            questioned.update(topics)
            continue
        evidence = claim_evidence(store, hit.claims)
        item_ids = items_for(topics, evidence)
        flags.append({"id": f"rule-{flag_id}", "level": hit.level, "category": hit.category, "text": hit.text,
                      "itemIds": item_ids, "evidence": evidence, "suggestedAction": hit.action})
        if hit.question:
            followups.append({"itemIds": item_ids, "audience": hit.audience, "question": hit.question})
            questioned.update(topics)

    by_entity = _items_by_entity_type(store, topic_items)
    for claim in store.claims():  # generic: disputed topics no rule covers
        if claim.topic in covered or not (claim.status == "conflict" or claim.cross_source_disagreement):
            continue
        if claim.topic in ctx.in_scope_topics:
            if answered((claim.topic,)) is not None:
                continue
            evidence = claim_evidence(store, [claim])
            item_ids = items_for((claim.topic,), evidence)
        else:
            # A photo-vs-talk dispute on a topic no item asks about (c-001: 2 collectors on the photos, "Three." said)
            # must not stay silent (AGENTS rule 3): it goes on the items that ask about the same kind of thing (the
            # "Solar thermal" item). Photo-vs-photo ties on such topics stay quiet; so do kinds no item asks about.
            topic = store.catalog.get(claim.topic)
            linked = by_entity.get(topic.entity, []) if topic is not None else []
            if not (claim.cross_source_disagreement and linked):
                continue
            evidence = _both_sides(store, claim)
            item_ids = list(dict.fromkeys([*linked, *items_for((), evidence)]))
        topic_def = store.catalog.get(claim.topic)  # values in words: "frankfurt pan", "6.2 m", "yes"
        sides = " vs ".join(dict.fromkeys(value_text(topic_def, v) for v in _said(store, claim))) or "different values"
        flags.append({"id": f"rule-conflict-{claim.topic}", "level": "medium", "category": "conflict",
                      "text": f"Sources disagree on the {_label(claim.topic)} ({claim.topic}): {sides}.",
                      "itemIds": item_ids, "evidence": evidence,
                      "suggestedAction": "Check which source is right; a photo usually beats a spoken guess."})

    asked = {q["question"] for q in followups}
    for q in store.open_questions():
        # "missing" questions are left out: an item nobody answered already shows status `missing` (and an empty
        # photo slot its own flag), and one question per empty topic would bury the real ones; conflicts and
        # low-quality evidence are questions for a person
        if q.target not in ("consultant", "homeowner") or q.reason == "missing" or q.topic in questioned \
                or q.topic not in ctx.in_scope_topics or answered((q.topic,)) is not None:
            continue
        text = QUESTION_WORDING.get(q.reason, "Please confirm the {label}.").format(label=_label(q.topic))
        if text not in asked:
            asked.add(text)
            followups.append({"itemIds": items_for((q.topic,)), "audience": q.target, "question": text})
    return flags, followups
