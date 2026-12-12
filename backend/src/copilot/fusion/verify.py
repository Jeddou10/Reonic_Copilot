"""Verifier invariants for facts (docs/FACT_STORE.md section 7). Code only, never a model.

The verifier never trusts the writer; it recomputes. A fact that fails is stored with status `rejected`
and the reason, so the UI and the eval can show what was caught.
"""
from __future__ import annotations

import re

from copilot.fusion.context import VOICE_PREFIX, Segment, VisitContext
from copilot.fusion.models import Fact, SpeakerRole, Verification
from copilot.fusion.normalize import (
    norm_id,
    norm_text,
    parse_date,
    parse_spelled_id,
    quote_in,
    roundtrip_readings,
)
from copilot.fusion.quotes import check_quote
from copilot.fusion.topics import Topic

LOW_QUALITY = {"obstructed", "dark", "blur", "reflection", "ai_text_artifact"}
MINOR_QUALITY = {"finger", "partial_view", "overexposed"}
LOW_QUALITY_CAP = 0.6
MINOR_QUALITY_CAP = 0.8
KIND_CAPS = {"hedged": 0.45, "estimated": 0.6}
"""Confidence caps by kind. The resolver's `min_confidence` is 0.5: a lone hedge -> needs_human."""


def verify_fact(
    fact: Fact,
    topic: Topic | None,
    ctx: VisitContext,
    speakers: dict[str, SpeakerRole],
    facts: dict[str, Fact],
) -> tuple[Fact, Verification]:
    """Return the fact (speaker role filled, confidence capped) and its verification result."""
    checks: list[str] = []
    failures: list[str] = []
    talk = [e for e in fact.evidence if e.type in {"transcript", "voice_note"}]

    # quotes are verbatim in the cited segments (meeting transcript or voice-note speech-to-text)
    # (copilot.fusion.quotes: the same check grounding runs later, so an accepted quote is never dropped there)
    for ev in talk:
        exact, segs, why = check_quote(ctx, ev.type, ev.quote or "", ev.segments or [], ev.file)
        if exact is not None:
            checks.append("quote_verbatim")
        elif segs:
            where = "segments" if ev.type == "transcript" else f"voice note {ev.file!r} segments"
            failures.append(f"quote {ev.quote!r} is not verbatim in {where} {ev.segments}")
        else:
            failures.append(f"quote {ev.quote!r} cannot be checked: {why}")

    # speaker role matches the speaker map, using the segments that actually contain the quote
    labels = speaker_labels(fact, ctx)
    if len(labels) > 1:
        failures.append(f"the quote spans several speakers ({', '.join(sorted(labels))}); cite one speaker per fact")
    elif labels:
        label = next(iter(labels))
        mapped = speakers.get(label)
        if mapped is None and label.startswith(VOICE_PREFIX):
            mapped = SpeakerRole(label=label, role="consultant")  # the consultant records voice notes
        if mapped:
            if fact.speaker_role in (None, "unknown"):
                fact = fact.model_copy(update={"speaker_role": mapped.role})
                checks.append("speaker_role_filled")
            elif fact.speaker_role != mapped.role:
                failures.append(f"speakerRole '{fact.speaker_role}' but {label} is mapped to '{mapped.role}'")
            else:
                checks.append("speaker_role")

    # the normalized value can be re-derived from the quote
    if topic and talk and fact.value is not None:
        quote = " ".join(e.quote or "" for e in talk)
        ok = _roundtrip(fact, topic, quote)
        if ok is True:
            checks.append("value_roundtrip")
        elif ok is False:
            failures.append(f"value {fact.value!r} cannot be derived from the quote {quote!r}")

    # a correction is later than what it corrects, and comes from the same speaker (design section 5.1:
    # corrections across speakers are decided by precedence, not by `supersedes`)
    if fact.supersedes and fact.supersedes in facts:
        old = facts[fact.supersedes]
        t_new, t_old = fact_time(fact, ctx), fact_time(old, ctx)
        old_labels, new_labels = speaker_labels(old, ctx), speaker_labels(fact, ctx)
        if not old_labels or not new_labels:
            # a photo has no speaker: talk must never erase a photo fact (or the reverse); precedence decides instead
            failures.append("supersedes is only for one speaker correcting their own statement; record both facts "
                            "and let precedence decide")
        elif t_new is not None and t_old is not None and t_new < t_old:
            failures.append("a correction cannot be earlier than the fact it supersedes")
        elif old_labels != new_labels:
            failures.append("supersedes across speakers is not allowed; record both facts and let precedence decide")
        else:
            checks.append("correction_order")

    # photo quality caps confidence
    issues = set(fact.photo_quality)
    cap = LOW_QUALITY_CAP if issues & LOW_QUALITY else MINOR_QUALITY_CAP if issues & MINOR_QUALITY else None
    if cap is not None and fact.confidence > cap:
        fact = fact.model_copy(update={"confidence": cap})
        checks.append(f"confidence_capped:{cap}")

    # how sure the speaker was caps confidence too: a lone hedge stays below the resolver's minimum (needs a human),
    # a lone estimate just above it; two independent sources together still fill the item
    kind_cap = KIND_CAPS.get(fact.kind)
    if kind_cap is not None and fact.confidence > kind_cap:
        fact = fact.model_copy(update={"confidence": kind_cap})
        checks.append(f"confidence_capped:{fact.kind}:{kind_cap}")

    verification = Verification(passed=not failures, checks=checks, reason="; ".join(failures) or None)
    return fact, verification


def _roundtrip(fact: Fact, topic: Topic, quote: str) -> bool | None:
    """True/False when the check applies, None when it does not (enum, bool and text values are judgements)."""
    if topic.value_type == "number" and isinstance(fact.value, (int, float)):
        # "a metre twenty" is 1.20 m: its "twenty" must not verify a value of 20 (other numbers in the quote still do).
        # Rescale only by a real unit conversion into the topic's unit ("seventy centimetres" -> 0.7 m), never by an
        # arbitrary power of ten (a pitch of 4 must not pass for "forty degrees"), only by the units the quote names
        # ("Ten kilowatt hours." must not verify 10000 kWh through the Wh factor), and a number said with its own unit
        # only by that unit's conversion ("seventy centimetres" must not verify 70 m; "9 kW" leaves the "three" next
        # to it alone; "fifty percent" is no reading at all)
        readings = roundtrip_readings(quote, topic.unit, year=topic.is_year)
        cands = set().union(*(c for c, _ in readings))
        if not cands:
            return False
        v = float(fact.value)
        if any(abs(c * f - v) <= 1e-6 * max(1.0, abs(v)) for cs, fs in readings for c in cs for f in fs):
            return True
        # "ten, twelve metres?" recorded as 11
        return fact.kind in {"estimated", "hedged"} and len(cands) >= 2 and min(cands) <= v <= max(cands)
    if topic.value_type == "id":
        primary, alts = parse_spelled_id(quote)
        readings = {r for r in [primary, *alts] if r}
        value = norm_id(fact.value)
        # the value itself (not the extractor's candidates) must be a spelled reading or whole tokens of the quote
        tokens = re.findall(r"[a-z0-9]+", norm_text(quote))
        windows = {norm_id("".join(tokens[i:j])) for i in range(len(tokens)) for j in range(i + 1, len(tokens) + 1)}
        return value in readings or value in windows
    if topic.value_type == "date":
        return parse_date(quote) == fact.value
    return None


def _cited_segments(ev, ctx: VisitContext) -> list[Segment]:
    """The segments a talk evidence entry cites, in order, from the transcript or from its voice note."""
    if ev.type == "transcript":
        segs = [ctx.segment(i) for i in sorted(ev.segments or [])]
    elif ev.type == "voice_note" and ev.file:
        segs = [ctx.voice_segment(ev.file, i) for i in sorted(ev.segments or [])]
    else:
        return []
    return [s for s in segs if s is not None]


def speaker_labels(fact: Fact, ctx: VisitContext) -> set[str]:
    """Speaker labels of the segments that contain the fact's quotes (all cited segments if a quote spans them).
    Voice-note segments carry the label 'voice:<file>'."""
    labels: set[str] = set()
    for ev in fact.evidence:
        segs = _cited_segments(ev, ctx)
        holding = [seg for seg in segs if quote_in(ev.quote or "", seg.text)]
        labels |= {seg.speaker for seg in holding or segs}
    return labels


def fact_time(fact: Fact, ctx: VisitContext) -> float | None:
    """When the fact was said, from the visit itself (never from the extractor): the time of the segment holding the
    quote plus a tiny offset for the quote's position, so "No, nothing. Well, the balcony kit." keeps its order."""
    times = []
    for ev in fact.evidence:
        segs = _cited_segments(ev, ctx)  # voice notes use their own clock; they only order facts of the same note
        for n, seg in enumerate(segs):
            text, q = norm_text(seg.text), norm_text(ev.quote or "").strip(" .,!?;:\"'")
            pos = text.find(q) if q else -1
            if pos >= 0 or n == len(segs) - 1:
                t = seg.time + (max(pos, 0) / max(len(text), 1)) * 1e-3
                # voice-note sentences carry estimated times that can tie (all 0.0 when timing failed); their order
                # never contradicts the index, so the index breaks ties and a later correction stays later
                times.append(t + seg.index * 2e-3 if seg.speaker.startswith(VOICE_PREFIX) else t)
                break
    return min(times) if times else None
