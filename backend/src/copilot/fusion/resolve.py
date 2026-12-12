"""Resolution: from facts to claims, plus the open questions they raise (docs/FACT_STORE.md sections 5 and 6).

Pure and deterministic: the same facts always give the same claims, questions and ids. No model calls, except an
optional `text_judge` for `text` topics that is passed in from outside.
"""
from __future__ import annotations

import hashlib
import math
from dataclasses import dataclass, field

from copilot.fusion.compare import TextJudge, agree, id_readings
from copilot.fusion.context import VisitContext
from copilot.fusion.models import Claim, Entity, Fact, OpenQuestion, QuestionReason, QuestionTarget
from copilot.fusion.normalize import norm_id
from copilot.fusion.topics import Topic, TopicCatalog
from copilot.fusion.verify import LOW_QUALITY, fact_time, speaker_labels

PERSONAL_DATA_ROLES = {"homeowner", "other_present"}


@dataclass
class ResolveSettings:
    require_ocr_for_photo_digits: bool = True
    """Digits read only from a photo (meter numbers, readings, fuse labels) need an agreeing OCR fact or a
    second source; otherwise the claim is `needs_human`."""
    max_question_rounds: int = 2
    """How often the Inspector or transcript search may try one question before it goes to the consultant."""
    ambiguous_id_confidence: float = 0.6
    min_confidence: float = 0.5
    """A resolved claim below this confidence (e.g. a lone hedge) becomes `needs_human`."""
    conflict_penalty: float = 0.85


@dataclass
class _Ranked:
    fact: Fact
    rank: float
    key: str
    time: float | None


@dataclass
class _Cluster:
    members: list[_Ranked] = field(default_factory=list)

    @property
    def head(self) -> _Ranked:
        return self.members[0]

    @property
    def fact_ids(self) -> list[str]:
        return [m.fact.id for m in self.members]


def question_id(entity: str, topic: str, reason: str, target: str, extra: str = "") -> str:
    h = hashlib.sha1(f"{entity}|{topic}|{reason}|{target}|{extra}".encode()).hexdigest()[:10]
    return f"q_{h}"


def precedence(fact: Fact, catalog: TopicCatalog) -> tuple[float, str]:
    """Rank of a fact: lower is stronger. Low-quality photo facts drop below every `stated` fact."""
    order = catalog.precedence
    if fact.source == "user":
        key = "user"
    elif fact.kind == "measured":
        key = "measured"
    elif fact.kind in {"observed", "absent_observed"}:
        key = "observed"
    elif fact.kind == "wish" and fact.speaker_role == "consultant":
        # a wish belongs to the customer: the consultant repeating it ("so ten kWh then") or noting it in a voice
        # note still counts, but never outranks what the customer said
        return order.index("stated:other_present") + 0.25, "wish:consultant"
    elif fact.kind in {"stated", "wish", "announced"}:
        role = fact.speaker_role if fact.speaker_role in {"consultant", "homeowner", "other_present"} else "other_present"
        key = f"stated:{role}"
    else:
        key = fact.kind  # estimated, hedged, inferred
    if key not in order:
        return float(len(order)), key
    rank = float(order.index(key))
    if key == "observed" and set(fact.photo_quality) & LOW_QUALITY:
        return order.index("stated:other_present") + 0.5, "observed:low_quality"
    return rank, key


def is_eligible(fact: Fact, entity: Entity, catalog: TopicCatalog) -> bool:
    never = catalog.never_eligible
    if fact.status != "active" or (fact.verification is not None and not fact.verification.passed):
        return False
    if entity.scope in never.get("scope", []):
        return False
    if fact.speaker_role in never.get("speakerRoles", []):
        return False
    if waits_for_speaker(fact):
        return False
    return fact.kind not in never.get("kinds", [])


def waits_for_speaker(fact: Fact) -> bool:
    """A talk fact whose speaker has no role yet does not count: it could be a testimonial video or a neighbour.
    It becomes eligible as soon as the Transcript Analyst maps the speaker (`FactStore.set_speaker`)."""
    return fact.source == "talk" and fact.speaker_role in (None, "unknown")


def resolve_topic(
    entity: Entity,
    topic: Topic,
    facts: list[Fact],
    *,
    catalog: TopicCatalog,
    ctx: VisitContext,
    required: bool = False,
    settings: ResolveSettings | None = None,
    text_judge: TextJudge | None = None,
) -> tuple[Claim, list[OpenQuestion]]:
    """Resolve one entity and topic. `facts` are all facts recorded on it, in any status, in recording order
    (the order matters only for planner edits: the latest edit wins)."""
    settings = settings or ResolveSettings()
    explicit_superseded = sorted(f.id for f in facts if f.status == "superseded")
    eligible = [f for f in facts if is_eligible(f, entity, catalog)]
    eligible, replaced_edits = _latest_user_edit(eligible)
    explicit_superseded = sorted(set(explicit_superseded) | set(replaced_edits))
    base = {"entity": entity.id, "topic": topic.key}

    if topic.multi:
        return _resolve_multi(entity, topic, eligible, explicit_superseded, required, ctx, catalog, settings)

    if not eligible:
        waiting = sum(1 for f in facts if f.status == "active" and waits_for_speaker(f))
        explanation = "No eligible fact. Not mentioned and not visible are not evidence."
        if waiting:
            explanation += f" {waiting} fact(s) wait for their speaker to be mapped to a role."
        claim = Claim(**base, status="unknown", superseded=explicit_superseded, rule=f"{topic.compare}:no_eligible_fact",
                      explanation=explanation)
        return claim, ([_missing_question(entity, topic, ctx)] if required else [])

    eligible, auto_superseded = _correction_chains(topic, eligible, ctx, text_judge, catalog)
    superseded = sorted(set(explicit_superseded) | set(auto_superseded))

    # `absenceIsLocal` (a balcony PV kit is out of a roof photo's frame): when someone states the system exists, photos
    # that did not see it rank below that statement (decision D4: stated or stronger only, never a hedge or a guess)
    local_absence = topic.absence_is_local and any(_says_present(f) for f in eligible)

    def rank_of(f: Fact) -> tuple[float, str]:
        if local_absence and _not_seen_on_photo(f):
            return catalog.precedence.index("stated:other_present") + 0.5, "absent_observed:not_in_frame"
        return precedence(f, catalog)

    ranked = sorted(
        (_Ranked(f, *rank_of(f), fact_time(f, ctx)) for f in eligible),
        key=lambda r: (r.rank, -r.fact.confidence, math.inf if r.time is None else r.time, r.fact.id),
    )
    clusters: list[_Cluster] = []
    for r in ranked:
        home = next((c for c in clusters if agree(topic, c.head.fact, r.fact, text_judge)), None)
        if home is None:
            clusters.append(_Cluster([r]))
        else:
            home.members.append(r)

    win = clusters[0]
    others = clusters[1:]
    # `aggregate: min` (passage width and height): equally strong clusters are different measurement points of one
    # path (the beam on the stairs, the door), so the lowest wins and the higher ones are no tie. Weaker clusters
    # still lose by precedence, even when smaller (a customer's guess never beats a measurement).
    points: list[_Cluster] = []
    if topic.aggregate == "min":
        top = [c for c in clusters if c.head.rank == win.head.rank]
        if len(top) > 1 and all(isinstance(c.head.fact.value, int | float) for c in top):
            points = sorted(top, key=lambda c: c.head.fact.value)  # stable: equal values keep precedence order
            win = points[0]
            others = [c for c in clusters if c is not win]
    opposed = [c for c in others if all(c is not p for p in points)]  # the higher points are not opposition
    opposing = [fid for c in others for fid in c.fact_ids]
    winner = win.head.fact
    value, candidates = _cluster_value(topic, win)
    questions: list[OpenQuestion] = []
    # An observer (each speaker, each photo file, a voice note) disputes the claim only when its OWN strongest fact
    # lost and it is another source than the winner's: evidence that agrees with the winner never creates a dispute,
    # one speaker agreeing does not hide another (consultant 2, homeowner 3), one photo agreeing does not hide another
    # photo, and talk's guess losing to talk's measurement is not photo vs talk (c-001: "six at least" vs "three
    # sixty", with a photo estimate of 3). A planner's edit settles it.
    disputing = _disputing(ranked, opposed, winner, ctx)
    unseen = [f for f in disputing if local_absence and value is True and _not_seen_on_photo(f)]
    disputing = [f for f in disputing if f not in unseen]  # "not in the frame" is no dispute of a stated system
    # D2: a measurement beats estimates and hedges without a dispute (p-002: tape 6.20 m vs a photo estimate of 3 m)
    measured_beats_guesses = (winner.kind == "measured" and bool(opposed)
                              and all(m.fact.kind in GUESS_KINDS for c in opposed for m in c.members))
    cross_source = winner.source != "user" and bool(disputing) and not measured_beats_guesses
    # points measured by different people or sources may be the same point measured twice: the lowest still wins
    # (the safe side), but the planner sees the other reading, as for any disagreement between sources
    if points and winner.source != "user" and len({_observer(m.fact, ctx) for c in points for m in c.members}) > 1:
        cross_source = True
    loser_keys = sorted({c.head.key for c in opposed})
    rule = f"{topic.compare}:{'min:' if points else ''}{win.head.key}" + (f">{'|'.join(loser_keys)}" if loser_keys else "")
    if len(win.members) > 1 and not others:
        rule = f"{topic.compare}:agree({len(win.members)})"

    claim = Claim(
        **base, value=value, candidates=candidates or None, status="resolved", winner=winner.id,
        fact_ids=win.fact_ids, opposing=opposing, superseded=superseded, cross_source_disagreement=cross_source,
        # the confidence is lowered only for real opposition: a higher measurement point does not doubt the lowest
        rule=rule, confidence=_confidence(win, bool(opposed), settings),
    )

    # precedence cannot decide
    if not points and others and others[0].head.rank == win.head.rank:
        values = [_fmt(c.head.fact.value) for c in clusters if c.head.rank == win.head.rank]
        claim.status, claim.value, claim.winner = "conflict", None, None
        claim.fact_ids = [fid for c in clusters for fid in c.fact_ids]
        claim.opposing = []
        claim.rule = f"{topic.compare}:tie:{win.head.key}"
        claim.explanation = f"Equally strong sources disagree: {' vs '.join(values)}."
        sources_involved = {m.fact.source for c in clusters for m in c.members}
        target: QuestionTarget = "inspector" if "photo" in topic.sources and "photo" not in sources_involved else "consultant"
        # only the members at the tied rank: a weaker agreeing statement does not change who read the two ids
        tied = [m.fact for c in clusters if c.head.rank == win.head.rank for m in c.members if m.rank == win.head.rank]
        if topic.object_id and not _one_photo(tied):
            claim.explanation += " " + _second_object_hint(entity)
            if len({_observer(f, ctx) for f in tied}) == 1:
                # one speaker read two ids on purpose: only someone on site knows whether there are two objects, and
                # a photo of both would tie again
                target = "consultant"
        questions.append(_question(entity, topic, "conflict", target, claim.explanation, ctx, clusters))
        return claim, questions

    if points:
        claim.explanation = (
            f"Lowest of {len(points)} measurement points: {_fmt(value)} (also {', '.join(_fmt(c.head.fact.value) for c in points[1:])})."
        )
        if opposed:
            claim.explanation += f" Wins over {', '.join(_fmt(c.head.fact.value) + ' (' + c.head.key + ')' for c in opposed)}."
    elif others:
        claim.explanation = (
            f"{_fmt(value)} from {win.head.key} wins over {', '.join(_fmt(c.head.fact.value) + ' (' + c.head.key + ')' for c in others)}."
        )
        if measured_beats_guesses:
            claim.explanation += " A measurement beats an estimate or a hedge: kept in `opposing`, not a dispute."
        if unseen:
            files = sorted({e.file for f in unseen for e in f.evidence if e.file})
            claim.explanation += (f" Not seen on {', '.join(files)}: a photo shows only its frame, so it does not "
                                  "dispute a stated system.")

    # D3: the speaker of a winning statement later hedged the opposite value ("No, we don't have panels." ... "I think
    # it's still up there."): they took it back, so a person must confirm (a-001 #59/#60)
    # A planner's edit beats everything (Refine relies on it): it settles a taken-back statement too
    retraction = _retraction(topic, win, opposed, ctx, text_judge) if winner.source != "user" else None
    if retraction is not None and _backed(topic, win):
        # a photo or a measurement behind the winning value outweighs the hedge: the claim stays resolved, but the
        # speaker's last word disagrees with it, so the planner sees the dispute
        said_, hedged = retraction
        claim.cross_source_disagreement = True
        claim.explanation = ((claim.explanation or "") + f" The speaker later hedged \"{_quote(hedged)}\" against "
                             f"their \"{_quote(said_)}\"; a photo or a measurement backs {_fmt(value)}.").strip()
    elif retraction is not None:
        said_, hedged = retraction
        claim.status = "needs_human"
        claim.explanation = ((claim.explanation or "") + f" The speaker took back \"{_quote(said_)}\" with a later hedge "
                             f"(\"{_quote(hedged)}\"): confirm with the customer.").strip()
        questions.append(_question(entity, topic, "low_quality", "consultant", claim.explanation, ctx, [win, *opposed]))
        return claim, questions

    # "looked and it is not there" says nothing about a number or a text: no value to fill
    if value is None and topic.value_type != "bool":
        claim.status, claim.winner = "unknown", None
        claim.explanation = "Looked for and not found; no value can be filled."
        if required:
            questions.append(_missing_question(entity, topic, ctx))
        return claim, questions

    # personal data only from an explicit statement by the right person, or typed in by the planner
    if topic.personal_data and not any(
        m.fact.source == "user" or (m.fact.kind == "stated" and m.fact.speaker_role in PERSONAL_DATA_ROLES)
        for m in win.members
    ):
        claim.status = "needs_human"
        claim.explanation = "Personal data is only taken from an explicit statement by the customer side."
        return claim, questions

    # only low-quality photo evidence
    if all(m.fact.source == "photo" and set(m.fact.photo_quality) & LOW_QUALITY for m in win.members):
        claim.status = "needs_human"
        claim.explanation = "Only low-quality photo evidence (" + ", ".join(sorted({q for m in win.members for q in m.fact.photo_quality})) + ")."
        questions.append(_question(entity, topic, "low_quality", "inspector" if len(ctx.photos or []) > 1 else "consultant",
                                   claim.explanation, ctx, [win]))
        return claim, questions

    # digits read from a photo need OCR agreement or a second source
    if topic.compare == "exact_id" and settings.require_ocr_for_photo_digits and winner.source == "photo":
        # two independent readings: a separate OCR fact, a vision read, the talk, or a user entry
        confirmed = len({_reading(m.fact) for m in win.members}) >= 2
        ocr_disagrees = any(_reading(m.fact) == "ocr" for c in others for m in c.members)
        if not confirmed or ocr_disagrees:
            claim.status = "needs_human"
            claim.explanation = (
                "OCR disagrees with the digits read from the photo." if ocr_disagrees
                else "Digits read from a photo without OCR confirmation or a second source."
            )
            questions.append(_question(entity, topic, "ambiguous_id", "inspector", claim.explanation, ctx, [win]))
            return claim, questions

    # a lone weak statement is not enough to fill an item
    if (claim.confidence or 0) < settings.min_confidence:
        claim.status = "needs_human"
        claim.explanation = ((claim.explanation or "") + f" Confidence {claim.confidence} is below {settings.min_confidence}.").strip()
        target = "inspector" if "photo" in topic.sources and winner.source != "photo" else "consultant"
        questions.append(_question(entity, topic, "low_quality", target, claim.explanation, ctx, [win]))
        return claim, questions

    # the customer's wish wins over the consultant's different note of it, but the difference is asked about
    if winner.kind == "wish" and winner.speaker_role != "consultant" and winner.source != "user":
        noted = [c for c in others if any(m.fact.kind == "wish" and m.fact.speaker_role == "consultant" for m in c.members)]
        if noted:
            text = (f"The customer wants {_fmt(value)}; the consultant noted "
                    f"{', '.join(_fmt(c.head.fact.value) for c in noted)}. Confirm with the customer.")
            claim.explanation = ((claim.explanation or "") + " " + text).strip()
            questions.append(_question(entity, topic, "conflict", "consultant", text, ctx, [win, *noted]))

    # spelled ids with ambiguous characters that no other source pins down
    if topic.value_type == "id" and candidates:
        claim.confidence = min(claim.confidence or 1.0, settings.ambiguous_id_confidence)
        claim.explanation = ((claim.explanation or "") + f" Ambiguous reading; alternatives: {', '.join(candidates)}.").strip()
        target = "inspector" if "photo" in topic.sources else "consultant"
        questions.append(_question(entity, topic, "ambiguous_id", target, claim.explanation, ctx, [win]))

    return claim, questions


def _resolve_multi(
    entity: Entity, topic: Topic, eligible: list[Fact], superseded: list[str], required: bool, ctx: VisitContext,
    catalog: TopicCatalog, settings: ResolveSettings | None = None,
) -> tuple[Claim, list[OpenQuestion]]:
    """Multi-valued topics: the union of values, but each value follows the same rules as a single topic:
    present vs absent is decided by precedence (tie -> conflict), values seen only on low-quality photos are not
    filled, and a value whose independent sources stay below `min_confidence` (a lone hedge) is not filled either."""
    settings = settings or ResolveSettings()
    base = {"entity": entity.id, "topic": topic.key}
    if not eligible:
        claim = Claim(**base, status="unknown", superseded=superseded, rule="multi:no_eligible_fact",
                      explanation="No eligible fact.")
        return claim, ([_missing_question(entity, topic, ctx)] if required else [])

    def low(f: Fact) -> bool:
        return f.source == "photo" and bool(set(f.photo_quality) & LOW_QUALITY)

    def values_of(f: Fact) -> list:
        return [v for v in (f.value if isinstance(f.value, list) else [f.value]) if v is not None]

    # a planner's edit replaces the whole set (e.g. un-ticking an option), so the union does not apply
    edits = [f for f in eligible if f.source == "user"]
    if edits:
        edit = edits[-1]
        chosen = values_of(edit)
        others = [f for f in eligible if f is not edit and f.kind != "absent_observed"
                  and any(v not in chosen for v in values_of(f))]
        claim = Claim(**base, value=sorted(chosen, key=str) if topic.value_type == "enum" else chosen,
                      status="resolved", winner=edit.id, fact_ids=[edit.id], opposing=sorted(f.id for f in others),
                      superseded=superseded, rule="multi:user", confidence=0.99,
                      explanation="Set by the planner; other sources are kept in `opposing`.")
        return claim, []

    support: dict[object, dict[str, list[Fact]]] = {}
    for f in sorted(eligible, key=lambda f: (_time_or_inf(f, ctx), f.id)):
        for v in (f.value if isinstance(f.value, list) else [f.value]):
            if v is not None:
                side = "absent" if f.kind == "absent_observed" else "present"
                support.setdefault(v, {"present": [], "absent": []})[side].append(f)

    present, absent, weak, unsure, tied, opposing = [], [], [], [], [], []
    for v, sides in support.items():
        best_p = min((precedence(f, catalog)[0] for f in sides["present"]), default=math.inf)
        best_a = min((precedence(f, catalog)[0] for f in sides["absent"]), default=math.inf)
        if sides["present"] and sides["absent"] and best_p == best_a:
            tied.append(v)
        elif best_p < best_a:
            if all(low(f) for f in sides["present"]):
                weak.append(v)
            elif _independent_confidence(sides["present"]) < settings.min_confidence:
                unsure.append(v)  # same rule as a single topic: a lone hedge needs a human
            else:
                present.append(v)
                opposing += [f.id for f in sides["absent"]]
        else:
            absent.append(v)
            opposing += [f.id for f in sides["present"]]

    used = [f for f in eligible if any(v in present for v in (f.value if isinstance(f.value, list) else [f.value]))]
    conf = 1 - math.prod(1 - f.confidence for f in used) if used else 0.0
    value = sorted(present, key=str) if topic.value_type == "enum" else present
    notes = []
    if absent:
        notes.append(f"Seen as absent: {', '.join(map(str, absent))}.")
    if weak:
        notes.append(f"Only on low-quality photos, not filled: {', '.join(map(str, weak))}.")
    if unsure:
        notes.append(f"Too unsure to fill (confidence below {settings.min_confidence}, e.g. a lone hedge): "
                     f"{', '.join(map(str, unsure))}.")
    if tied:
        notes.append(f"Equally strong sources disagree on: {', '.join(map(str, tied))}.")
    # Distinct sources name different values and share none ("a small heater under the sink" vs a photo of a tank).
    # Both may be true, so the union stays the suggested answer, but the planner has to confirm it.
    # Free-text notes never share a value (two sources describing a room differently add up), so they are left out.
    by_source: dict[str, set] = {}
    for f in eligible:
        if f.kind != "absent_observed" and not low(f):
            by_source.setdefault(_disagreement_source(f), set()).update(v for v in values_of(f) if v in present)
    disjoint = [] if topic.value_type == "text" else sorted(
        (a, b) for a in by_source for b in by_source if a < b and by_source[a] and by_source[b]
        and not by_source[a] & by_source[b]
    )
    if disjoint:
        sides = "; ".join(f"{src}: {', '.join(sorted(map(str, by_source[src])))}" for src in sorted(by_source))
        notes.append(f"Sources name different values and share none ({sides}). Both may be true: confirm.")

    status = "conflict" if tied else "needs_human" if ((weak or unsure) and not present) else "resolved"
    claim = Claim(**base, value=value, status=status, winner=None, fact_ids=sorted(f.id for f in eligible),
                  opposing=sorted(set(opposing)), superseded=superseded, candidates=(weak + unsure + tied) or None,
                  cross_source_disagreement=bool(opposing) or bool(disjoint), rule="multi:union",
                  confidence=round(min(conf, 0.99), 3), explanation=" ".join(notes) or None)
    questions = []
    if tied:
        questions.append(_question(entity, topic, "conflict", "consultant", claim.explanation or "", ctx, []))
    elif weak and not present:
        questions.append(_question(entity, topic, "low_quality", "inspector", claim.explanation or "", ctx, []))
    elif unsure:
        talk_only = all(f.source != "photo" for v in unsure for f in support[v]["present"])
        target: QuestionTarget = "inspector" if "photo" in topic.sources and talk_only else "consultant"
        questions.append(_question(entity, topic, "low_quality", target, claim.explanation or "", ctx, []))
    elif disjoint:
        multi = _Cluster([_Ranked(f, 0.0, f.source, None) for f in eligible if f.kind != "absent_observed"])
        questions.append(_question(entity, topic, "conflict", "consultant", claim.explanation or "", ctx, [multi]))
    return claim, questions


GUESS_KINDS = {"estimated", "hedged"}


def _says_present(f: Fact) -> bool:
    """A non-photo source states the system exists: stated or measured talk, or a planner edit (never a hedge)."""
    return f.source != "photo" and f.value is True and (f.source == "user" or f.kind in {"stated", "measured"})


def _not_seen_on_photo(f: Fact) -> bool:
    return f.source == "photo" and f.kind == "absent_observed"


def _disputing(ranked: list[_Ranked], opposed: list[_Cluster], winner: Fact, ctx: VisitContext) -> list[Fact]:
    """Per observer, its strongest eligible fact (`ranked` is sorted strongest first), if that fact lost and comes
    from another source than the winner (two speakers alone, or two photos alone, are no photo-vs-talk dispute)."""
    lost = {fid for c in opposed for fid in c.fact_ids}
    best: dict[str, Fact] = {}
    for r in ranked:
        best.setdefault(_dispute_observer(r.fact, ctx), r.fact)
    return [f for f in best.values()
            if f.id in lost and _disagreement_source(f) != _disagreement_source(winner)]


def _dispute_observer(f: Fact, ctx: VisitContext) -> str:
    """Who saw or said it, for disputes: each speaker (per recording), each photo file, else the source."""
    if f.source == "talk":
        return f"{_disagreement_source(f)}:{'|'.join(sorted(speaker_labels(f, ctx)))}"
    if f.source == "photo":
        return "photo:" + ",".join(sorted({e.file for e in f.evidence if e.file}))
    return f.source


def _backed(topic: Topic, win: _Cluster) -> bool:
    """The winning value rests on more than talk: a measurement or a photo that shows it. A photo that did not see a
    system that can be out of frame (`absenceIsLocal`) backs nothing."""
    return any(
        f.kind == "measured"
        or (f.source == "photo" and not (topic.absence_is_local and _not_seen_on_photo(f)))
        for f in (m.fact for m in win.members)
    )


def _retraction(topic: Topic, win: _Cluster, opposed: list[_Cluster], ctx: VisitContext,
                text_judge: TextJudge | None) -> tuple[Fact, Fact] | None:
    """(statement, hedge) when the speaker of a winning `stated` fact later hedged a value that disagrees with it.
    The same value hedged again is no retraction; a stated correction is handled by the correction chain."""
    for s in (m.fact for m in win.members if m.fact.kind == "stated" and m.fact.source == "talk"):
        who, when = speaker_labels(s, ctx), fact_time(s, ctx)
        for h in (m.fact for c in opposed for m in c.members if m.fact.kind == "hedged" and m.fact.source == "talk"):
            h_time = fact_time(h, ctx)
            later = when is not None and h_time is not None and h_time > when
            if later and len(who) == 1 and speaker_labels(h, ctx) == who and not agree(topic, s, h, text_judge):
                return s, h
    return None


def _quote(f: Fact) -> str:
    return next((e.quote for e in f.evidence if e.quote), _fmt(f.value))


def _second_object_hint(entity: Entity) -> str:
    """What to do about two different ids on one entity: usually a second object of the same kind (two meters)."""
    kind = entity.type.replace("_", " ")
    return (f"Two different {kind} numbers: is there a second {kind}? If so, record it as its own entity "
            f"(e.g. {entity.type}:attic) and keep {entity.id} for the main one. If one was misread, say which number "
            f"is right.")


def _one_photo(facts: list[Fact]) -> bool:
    """Two readings of the same photo file (vision vs OCR) disagree by a misread, never by a second object."""
    files = {e.file for f in facts for e in f.evidence if e.file}
    return all(f.source in ("photo", "ocr") for f in facts) and len(files) == 1


def _observer(f: Fact, ctx: VisitContext) -> str:
    """Who produced a reading: the speaker for talk, else the source (photo, ocr, document)."""
    return f"talk:{'|'.join(sorted(speaker_labels(f, ctx)))}" if f.source == "talk" else f.source


def _disagreement_source(fact: Fact) -> str:
    """Distinguish recordings for disagreements without changing talk precedence or confidence."""
    files = sorted({ev.file for ev in fact.evidence if ev.type == "voice_note" and ev.file})
    return "voice_note:" + ",".join(files) if fact.source == "talk" and files else fact.source


def _time_or_inf(f: Fact, ctx: VisitContext) -> float:
    t = fact_time(f, ctx)
    return math.inf if t is None else t


def _reading(f: Fact) -> str:
    """Independent ways of reading a value: a separate OCR fact, a vision read of the photo, talk, user, document."""
    return "ocr" if f.evidence_types == {"ocr"} else f.source


def _latest_user_edit(facts: list[Fact]) -> tuple[list[Fact], list[str]]:
    """Only the latest planner edit counts (facts arrive in recording order); earlier edits become history."""
    edits = [f for f in facts if f.source == "user"]
    if len(edits) <= 1:
        return facts, []
    replaced = {f.id for f in edits[:-1]}
    return [f for f in facts if f.id not in replaced], sorted(replaced)


def _correction_chains(
    topic: Topic, facts: list[Fact], ctx: VisitContext, text_judge: TextJudge | None, catalog: TopicCatalog
) -> tuple[list[Fact], list[str]]:
    """Within one speaker, a later statement replaces an earlier one it disagrees with, but only if it is at least
    as strong: "seven forty" measured, then "roughly ten, I guess", keeps the measurement (precedence decides).
    Not on `aggregate: min` topics: there a different value is another measurement point, and only an explicit
    `supersedes` replaces a value. Not on `objectId` topics either (meter numbers): a different number read later is usually a
    second meter (the attic's), not a correction; a misread id is corrected with an explicit `supersedes`, and two ids
    left on one entity become a conflict that asks about a second object."""
    if topic.aggregate == "min" or topic.object_id:
        return facts, []
    talk = [f for f in facts if f.source == "talk" and speaker_labels(f, ctx)]
    by_speaker: dict[str, list[Fact]] = {}
    for f in talk:
        labels = speaker_labels(f, ctx)
        by_speaker.setdefault(next(iter(labels)) if len(labels) == 1 else "?", []).append(f)
    dropped: set[str] = set()
    for group in by_speaker.values():
        group.sort(key=lambda f: (_time_or_inf(f, ctx), f.id))
        for i, later in enumerate(group):
            for earlier in group[:i]:
                if earlier.id in dropped or agree(topic, earlier, later, text_judge):
                    continue
                if precedence(later, catalog)[0] <= precedence(earlier, catalog)[0]:
                    dropped.add(earlier.id)
    return [f for f in facts if f.id not in dropped], sorted(dropped)


def _cluster_value(topic: Topic, cluster: _Cluster) -> tuple[object, list]:
    winner = cluster.head.fact
    if topic.value_type != "id":
        return winner.value, []
    common = id_readings(winner)
    for m in cluster.members[1:]:
        common &= id_readings(m.fact)
    primary = norm_id(winner.value) if norm_id(winner.value) in common else min(common)
    return primary, sorted(common - {primary})


def _independent_confidence(facts: list[Fact]) -> float:
    """Combined confidence of facts, counting each independent source once (one photo file set, one speaker role)."""
    by_source: dict[tuple, float] = {}
    for f in facts:
        if f.evidence_types & {"transcript", "voice_note"}:
            key: tuple = ("talk", f.speaker_role)  # one speaker is one source, even when the fact also cites a photo
        elif f.source == "photo":
            key = ("photo", tuple(sorted({e.file or "" for e in f.evidence})))
        else:
            key = (f.source, f.speaker_role)
        by_source[key] = max(by_source.get(key, 0.0), f.confidence)
    return 1 - math.prod(1 - c for c in by_source.values())


def _confidence(cluster: _Cluster, opposed: bool, settings: ResolveSettings) -> float:
    conf = _independent_confidence([m.fact for m in cluster.members])
    if opposed:
        conf *= settings.conflict_penalty
    return round(min(conf, 0.99), 3)


def _missing_question(entity: Entity, topic: Topic, ctx: VisitContext) -> OpenQuestion:
    if "photo" in topic.sources and ctx.photos != set():
        target: QuestionTarget = "inspector"
    elif "talk" in topic.sources and ctx.segments:
        target = "transcript"
    else:
        target = "consultant"
    return _question(entity, topic, "missing", target, f"No evidence yet for {topic.key} ({entity.id}).", ctx, [])


def _question(
    entity: Entity, topic: Topic, reason: QuestionReason, target: QuestionTarget, text: str, ctx: VisitContext,
    clusters: list[_Cluster],
) -> OpenQuestion:
    photos = sorted({e.file for c in clusters for m in c.members for e in m.fact.evidence if e.file and e.type in {"photo", "ocr"}})
    segs = sorted({s for c in clusters for m in c.members for s in m.fact.segments})
    allowed = list(topic.values) if topic.values else ([True, False] if topic.value_type == "bool" else None)
    return OpenQuestion(
        id=question_id(entity.id, topic.key, reason, target), entity=entity.id, topic=topic.key, reason=reason,
        target=target, question=text, allowed_values=allowed, candidate_photos=photos or None,
        candidate_segments=segs or None, asked_by="resolver",
    )


def _fmt(v: object) -> str:
    return "unknown" if v is None else str(v)
