"""The write gate: structural checks and value normalization for `FactStore.record_fact`.

A fact that fails here is not stored; the agent gets the reasons and can retry.
(Facts that are well-formed but fail a verifier invariant are stored as `rejected`, see verify.py.)
"""
from __future__ import annotations

from pathlib import Path
from typing import Any

from copilot.fusion.context import VisitContext
from copilot.fusion.localized import measurement_text
from copilot.fusion.models import FactIn
from copilot.fusion.normalize import (
    clean_number,
    compound_unit_value,
    meter_after_number_word,
    norm_enum,
    norm_id,
    parse_bool,
    parse_date,
    parse_number,
    parse_spelled_id,
    stray_unit_word,
    unit_factor,
    unit_in_text,
    unit_then_number,
    units_mentioned,
)
from copilot.fusion.topics import OTHER_PREFIX, Topic, TopicCatalog


def entity_type(entity_id: str) -> str:
    return entity_id.split(":", 1)[0]


def check_and_normalize(
    fi: FactIn, catalog: TopicCatalog, context: VisitContext, facts: dict[str, Any], *, allow_user: bool = False
) -> tuple[dict[str, Any] | None, list[str]]:
    """Return (normalized fields, errors). Normalized fields: entity, value, candidates, unit."""
    errors: list[str] = []
    is_other = fi.topic.startswith(OTHER_PREFIX)
    topic = catalog.get(fi.topic)
    if topic is None and not is_other:
        return None, [f"unknown topic '{fi.topic}': use a key from contracts/topics.json or 'other.<label>'"]

    entity = fi.entity or (topic.default_entity() if topic else "other:main")
    if ":" not in entity:
        errors.append(f"entity '{entity}' must look like 'type:name', e.g. '{entity}:main'")
    elif topic and entity_type(entity) != topic.entity:
        errors.append(f"entity '{entity}' has type '{entity_type(entity)}' but topic '{topic.key}' is about '{topic.entity}'")

    if topic and fi.kind not in topic.eligible_kinds:
        errors.append(f"kind '{fi.kind}' is not allowed for topic '{topic.key}' (allowed: {', '.join(topic.eligible_kinds)})")
    errors += _check_kind_evidence(fi)

    errors += _check_evidence(fi, context)
    if not allow_user and any(e.type == "user" for e in fi.evidence):
        errors.append("evidence type 'user' is only for planner edits: use FactStore.record_user_correction")
    if fi.supersedes:
        old = facts.get(fi.supersedes)
        if old is None:
            errors.append(f"supersedes unknown fact id '{fi.supersedes}'")
        elif (old.entity, old.topic) != (entity, fi.topic):
            errors.append("supersedes must point to a fact on the same entity and topic")
        elif old.status != "active":
            errors.append(f"supersedes a fact that is already {old.status}")

    value, candidates, unit = fi.value, list(fi.candidates or []), fi.unit
    if topic:
        value, candidates, unit, verr = normalize_value(topic, fi)
        errors += verr
    elif value is None:
        errors.append("value is required")
    return ({"entity": entity, "value": value, "candidates": candidates or None, "unit": unit}, errors)


# The kind decides the precedence, so it must fit the evidence: a talk fact labelled 'observed' would outrank
# every statement. 'measured', 'estimated' and 'inferred' may come from any source (tape, drone, document, code; a
# distance judged by eye on a photo is an estimate, which ranks below every statement and is capped at 0.6).
SEEN_KINDS = {"observed", "absent_observed"}
SAID_KINDS = {"stated", "hedged", "wish", "proposal", "announced"}
SEEN_EVIDENCE = {"photo", "ocr"}
SAID_EVIDENCE = {"transcript", "voice_note", "email", "user"}


def _check_kind_evidence(fi: FactIn) -> list[str]:
    types = {e.type for e in fi.evidence}
    if fi.kind in SEEN_KINDS and not types & SEEN_EVIDENCE:
        return [f"kind '{fi.kind}' means seen in a photo: it needs photo or ocr evidence (got {sorted(types)})"]
    if fi.kind in SAID_KINDS and not types & SAID_EVIDENCE:
        return [(f"kind '{fi.kind}' means said or written: it needs transcript, voice_note or email evidence "
                 f"(got {sorted(types)}); use 'observed' for what a photo shows, 'estimated' for a guess by eye")]
    return []


def _check_evidence(fi: FactIn, ctx: VisitContext) -> list[str]:
    errs: list[str] = []
    for n, ev in enumerate(fi.evidence):
        where = f"evidence[{n}]"
        if ev.type in {"transcript", "voice_note"}:
            if not ev.quote:
                errs.append(f"{where}: a {ev.type} fact needs a verbatim quote")
            if ev.type == "transcript":
                if not ev.segments:
                    errs.append(f"{where}: transcript evidence needs segment indices")
                for s in ev.segments or []:
                    if ctx.segment(s) is None:
                        errs.append(f"{where}: segment {s} does not exist in this visit ({len(ctx.segments)} segments)")
            if ev.type == "voice_note":
                if not ev.file:
                    errs.append(f"{where}: voice_note evidence needs the audio file")
                elif Path(ev.file).name not in ctx.voice_notes:
                    errs.append(f"{where}: voice note '{ev.file}' is not in this visit")
                else:
                    if not ev.segments:
                        errs.append(f"{where}: voice_note evidence needs segment indices of its speech-to-text")
                    for s in ev.segments or []:
                        if ctx.voice_segment(ev.file, s) is None:
                            errs.append(f"{where}: segment {s} does not exist in voice note '{ev.file}'")
        if ev.type in {"photo", "ocr"}:
            if not ev.file:
                errs.append(f"{where}: {ev.type} evidence needs the photo file")
            elif ctx.photos is None:
                errs.append(f"{where}: this visit has no photo list; build VisitContext with the photo files")
            elif not ctx.has_photo(ev.file):
                errs.append(f"{where}: photo '{ev.file}' is not in this visit")
        if ev.region is not None:
            r = ev.region
            if min(r.x, r.y) < 0 or r.w <= 0 or r.h <= 0 or r.x + r.w > 1.0001 or r.y + r.h > 1.0001:
                errs.append(f"{where}: region must be fractions inside the image (0..1)")
    return errs


def normalize_value(topic: Topic, fi: FactIn) -> tuple[Any, list[Any], str | None, list[str]]:
    """Normalize `fi.value` (and candidates) to the topic's type. Returns (value, candidates, unit, errors)."""
    vt, raw_value = topic.value_type, fi.value
    cands_in = list(fi.candidates or [])
    absent = fi.kind == "absent_observed"

    if vt == "bool":
        if absent and raw_value is None:
            return False, [], None, []
        b = parse_bool(raw_value)
        if b is None:
            return None, [], None, [f"topic '{topic.key}' needs true/false, got {raw_value!r}"]
        if absent and b:
            return None, [], None, ["absent_observed means 'looked and not there': value must be false"]
        return b, [], None, []

    if vt == "number":
        if absent and raw_value is None:
            return None, [], topic.unit, []
        if isinstance(raw_value, str) and topic.special and norm_enum(raw_value) in topic.special:
            return norm_enum(raw_value), [], topic.unit, []
        if isinstance(raw_value, str):
            raw_value = measurement_text(raw_value)
        # "a metre twenty" / "a meter twenty" is one value (1.20 m): refuse it whatever `unit` says, never store 20
        compound = compound_unit_value(raw_value, topic.unit) if isinstance(raw_value, str) else None
        if compound:
            why = (f"{topic.key}: the unit in {raw_value!r} is unclear ({compound!r} is one value, like 'a metre "
                   f"twenty' = 1.20 m): leave it to a human; setting `unit` does not help")
            return None, [], None, [why]
        # the unit: the `unit` field, else a unit word inside the value ("seventy centimetres"), else the topic's
        given = fi.unit
        if given is None and isinstance(raw_value, str) and topic.unit:
            stray = stray_unit_word(raw_value)
            # a stray unit at the topic's own scale cannot be misread ("Sixty-six hundred. Kilowatt hours." on a kWh
            # topic): keep the number in the topic's unit. Not when another number follows the unit ("a metre twenty"
            # is 1.20 m, not 20 m), and not for "meter(s)" after a number word ("two meters in here" are the
            # electricity meters, not 2 m)
            mentioned = units_mentioned(raw_value)
            if (stray and mentioned and all(unit_factor(u, topic.unit) == 1.0 for u in mentioned)
                    and not unit_then_number(raw_value) and not meter_after_number_word(raw_value)):
                stray = None
            if stray:
                why = (f"{topic.key}: the unit in {raw_value!r} is unclear ({stray!r} is not right after a number, or "
                       f"'meter' may be the device): give the number with its unit ('2 m') or set `unit`")
                return None, [], None, [why]
            given = unit_in_text(raw_value)
        factor = unit_factor(given, topic.unit)
        if factor is None:
            return None, [], None, [f"unit '{given}' cannot be converted to '{topic.unit}' for '{topic.key}'"]
        v, cands, err = parse_number(raw_value, given or topic.unit, year=topic.is_year)
        if err:
            return None, [], None, [f"{topic.key}: {err}"]
        extra = []
        for c in cands_in:
            cv, _, cerr = parse_number(c, given or topic.unit, year=topic.is_year)
            if not cerr and cv is not None:
                extra.append(cv)
        value = clean_number(v * factor)
        candidates = [clean_number(c * factor) for c in dict.fromkeys(extra + cands) if c * factor != value]
        return value, candidates, topic.unit, []

    if vt == "enum":
        allowed = topic.values or []
        items = raw_value if isinstance(raw_value, list) else [raw_value]
        if absent and raw_value is None:
            return None, [], None, []
        normed = [norm_enum(x) for x in items if x is not None]
        bad = [x for x in normed if x not in allowed]
        if bad or not normed:
            return None, [], None, [f"topic '{topic.key}' allows {allowed}, got {raw_value!r}"]
        if not topic.multi and len(normed) > 1:
            return None, [], None, [f"topic '{topic.key}' takes one value; record one fact per value or pick one"]
        return (normed if topic.multi and isinstance(raw_value, list) else normed[0]), [], None, []

    if vt == "id":
        if absent and raw_value is None:
            return None, [], None, []
        if raw_value is None or not str(raw_value).strip():
            return None, [], None, [f"topic '{topic.key}' needs an id"]
        s = str(raw_value)
        primary, alts = (parse_spelled_id(s) if any(c.isalpha() and c.islower() for c in s) and " " in s else (None, []))
        value = primary or norm_id(s)
        candidates = [norm_id(c) for c in cands_in] + alts
        return value, [c for c in dict.fromkeys(candidates) if c != value], None, []

    if vt == "date":
        iso = parse_date(raw_value) if raw_value is not None else None
        if iso is None:
            return None, [], None, [f"topic '{topic.key}' needs a date, got {raw_value!r}"]
        return iso, [], None, []

    # text
    if absent and raw_value is None:
        return None, [], None, []
    if raw_value is None or not str(raw_value).strip():
        return None, [], None, [f"topic '{topic.key}' needs a non-empty text"]
    return str(raw_value).strip(), [], None, []
