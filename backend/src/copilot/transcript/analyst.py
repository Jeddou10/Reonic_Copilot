"""Stage 5: propose and ground facts from a meeting and each installer memo, independently."""
from __future__ import annotations

import re
from collections import Counter, defaultdict
from collections.abc import Sequence
from dataclasses import dataclass, field
from pathlib import Path

from copilot.fusion import FactStore
from copilot.fusion.context import VOICE_PREFIX
from copilot.fusion.gate import normalize_value
from copilot.fusion.localized import (
    LOCAL_CORRECTION,
    comma_decimal_locale,
    english_separator_misread,
    needs_quantity_review,
)
from copilot.fusion.models import Evidence, ExtractedBy, FactIn, SpeakerRoleName
from copilot.fusion.normalize import SPELLING_LEADS, SPELLING_WORDS, norm_text, roundtrip_readings
from copilot.fusion.store import type_repeat_main
from copilot.llm import LLM, BudgetExceeded, LLMConfigError, load_prompt
from copilot.llm.client import LLMTextError
from copilot.transcript.models import FactBatch, FactCandidate, RoleBatch
from copilot.transcript.search import search_windows
from copilot.transcript.sources import WINDOW_CHARS, Turn, locate, turns, windows

PROMPTS = Path(__file__).with_name("prompts")
MODEL_ERRORS = (BudgetExceeded, LLMConfigError, LLMTextError)
OBJECT_KEY = re.compile(r"[a-z][a-z0-9_-]{0,39}")
CORRECTION = re.compile(r"\b(?:correction|sorry|i mean|not|instead|actually|wait|hang on|hold on|scratch that|oops|"
                        r"my mistake|nein|nicht|korrig\w*)\b|\bno[,!.]|"
                        + LOCAL_CORRECTION,
                        re.IGNORECASE)
LINK_CUE = re.compile(r"\b(?:correction|sorry|i mean|instead|actually)\b|\bno[,!.]|" + LOCAL_CORRECTION,
                      re.IGNORECASE)
_POINT_TERMS = {
    "beam": r"beam|balken|poutre|عارضة", "door": r"door(?:way)?|(?:keller)?tür(?:öffnung)?|porte|(?:ال)?باب",
    "frame": r"frame|türrahmen|cadre", "stairs": r"stairs?|treppe|escalier", "step": r"step|stufe|marche",
    "lintel": r"lintel|türsturz|linteau", "hatch": r"hatch|luke|trappe",
}
POINT = re.compile(r"\b(?:" + "|".join(f"(?P<{k}>{v})" for k, v in _POINT_TERMS.items()) + r")\b", re.IGNORECASE)
POINT_QUALIFIER = re.compile(r"\b(?:front|back|left|right|first|second|vorder\w*|hinter\w*|link\w*|recht\w*|"
                             r"erst\w*|zweit\w*|gauche|droite)\b", re.IGNORECASE)
# "the customer's roof" in an installer memo is the visited house; "that/another customer's" is not
OTHER_PROPERTY = re.compile(r"\b(?:neighbou?r|brother|sister|friend|"
                            r"(?:that|another|other|previous|last|one|a)\s+customer)(?:'s|’s)\b|"
                            r"\bcustomer(?:'s|’s)\s+(?:\w+\s+){0,2}?(?:old|other|former|previous|second|holiday|"
                            r"parents)\b|"
                            r"\b(?:nachbar\w*|bruders?|schwester|voisin\w*|chez (?:mon|ma|mes|le|la|les)|"
                            r"الجار|جاري|جارنا|جيران\w*)\b", re.IGNORECASE)
# Hedge words near the quote: a "stated"/"measured" label on a guess would resolve at full confidence.
HEDGE = re.compile(r"\b(?:i think|i guess|i believe|maybe|perhaps|probably|roughly|approximately|about|around|"
                   r"glaube|vielleicht|wahrscheinlich|ungefähr|ungefaehr|etwa|circa|ca\.|schätz\w*|"
                   r"je pense|je crois|peut-être|environ|à peu près|probablement|"
                   r"أعتقد|ربما|تقريبا|تقريبًا|حوالي)(?!\w)", re.IGNORECASE)
# A consultant suggesting something is not a statement about the house.
SUGGESTION = re.compile(r"\b(?:we would|we'd|i would|i'd|could|should|recommend\w*|suggest\w*|"
                        r"wir würden|würde ich|ich würde|könnten|sollten|empfehle\w*|schlage\w* vor|"
                        r"on pourrait|je propose|je conseille|nous pourrions|نقترح|ننصح)(?!\w)", re.IGNORECASE)
PHOTO_GENERIC_OPEN = re.compile(
    r"\b(?:(?:i|we)(?:['’]ll| will)|let me)\s+(?:just\s+)?(?:take|snap)\s+(?:a|another|one more)\s+"
    r"(?:photo(?:graph)?|picture)\b|\b(?:ich|wir)\s+(?:mache[n]?|werde[n]?)\s+(?:noch\s+)?(?:ein|das)\s+foto\b",
    re.IGNORECASE,
)
PHOTO_UNCERTAIN = re.compile(
    r"\b(?:if|unless|maybe|perhaps|not|instead|wenn|falls|vielleicht|nicht|kein\w*|si|peut[- ]être)\b|[?؟]",
    re.IGNORECASE,
)
PHOTO_COMPLETED = re.compile(
    r"\b(?:i|we)\s+(?:already\s+)?(?:took|got|snapped|shot|photographed)\s+"
    r"(?:(?:a|some|the)\s+)?(?:photos?|pictures?|close-ups?)\b|\b(?:i|we)\s+photographed\b",
    re.IGNORECASE,
)
PHOTO_GENERIC = re.compile(r"\s*(?:(?:of\s+(?:it|this|that|these|those|them|the spot)|davon)(?:\s+too)?)?[.!]?\s*",
                           re.IGNORECASE)
PHOTO_GENERIC_LEAD_IN = {"alright", "anyway", "fine", "good", "great", "okay", "perfect", "thanks", "well"}
# A correction cue after the quoted number, followed by another number: the quoted number was corrected away.
CORRECTED_AFTER = re.compile(r"(?:\b(?:correction|sorry|i mean|actually|make that|wait|ich meine|eigentlich|"
                             r"je veux dire|plutôt)\b|\bno[,!.]|" + LOCAL_CORRECTION + r").*?\d",
                             re.IGNORECASE | re.DOTALL)
INLINE_CORRECTION_CUE = re.compile(r"\b(?:correction|korrektur)\b|" + LOCAL_CORRECTION, re.IGNORECASE)
HEDGE_WINDOW = 60
CONTEXT_MAX_SEGMENTS = 3
"""A context turn further than this many segments from the evidence is not about the same moment..."""
CONTEXT_FAR_SEGMENTS = 8
"""... unless the quote names the same thing as the context turn (a shared content word: "And the tank next to it"
... "And the tank, three hundred litres"). Without one, a far context can skip a change of subject ("And the meter
cabinet?" ... "And the service connection box?" ... "That has to be replaced")."""
CONTENT_STOP = {"that", "this", "there", "then", "they", "them", "with", "from", "have", "here", "what", "when",
                "where", "which", "just", "okay", "yeah", "well", "also", "still", "your", "would", "could", "should",
                "about", "into", "only", "some", "like", "does", "doesn", "isn", "sure", "right", "good", "need",
                # verbs and fillers of any answer: "We would want ten" shares "want" with any wish question
                "want", "wants", "wanted", "think", "maybe", "know", "mean", "guess", "really", "much", "many", "more",
                "very", "thing", "things", "something", "kind", "going", "will", "were", "been", "said", "other",
                "wollen", "möchte", "möchten", "denke", "glaube", "vielleicht", "weiß", "wissen", "veux", "voulez",
                "pense", "peut"}
MEASURE_CUE = re.compile(r"\b(?:measur\w*|laser|tape|ruler|gemessen|messe\w*|mess\w*|zollstock|maßband|massband|"
                         r"mesur\w*|mètre ruban|قياس|قست|قسنا|بالمتر)", re.IGNORECASE)
METER_ID_CUE = re.compile(r"\b(?:meter\s+(?:cabinet\s+)?(?:number|id)|zählernummer|zählerschranknummer)\b",
                          re.IGNORECASE)
METER_WORD = re.compile(r"\b(?:meters?|zähler\w*)\b", re.IGNORECASE)
METER_ID_SHAPE = re.compile(r"\d[A-Z]{3}\d{8,10}")
"""A meter id as printed on German meters (DIN 43863-5: '1ESY1161204937'), spelled out next to the word 'meter'."""
KIND_CAUTION = {"hedged": 0, "estimated": 1, "stated": 2, "observed": 3, "measured": 4}
"""Two readings of one span that differ only in these kinds keep the more cautious kind; other kinds stay apart."""
REVISION_CUE = re.compile(r"\b(?:realistic(?:ally)?|let'?s be realistic|on second thought|thinking about it|"
                          r"to be honest|realistisch(?:erweise)?|eigentlich|ehrlich gesagt|réalistement)\b",
                          re.IGNORECASE)
"""A change of mind about the customer's own plan ("Let's be realistic. Two, three months from now."): it links a
later wish to the earlier one like a correction word does. Only for customer topics; objects need a correction word."""
SINGLE_ENTITIES = {"customer"}
"""Entities whose facts are the customer's own wishes: a later wish may revise an earlier one with a revision word
("Let's be realistic.", see `_chained`, `_correction_targets`, `_commit`). Objects need a correction word."""
KEYLESS_MAIN_ENTITIES = SINGLE_ENTITIES | {"grid"}
"""Entities a property has exactly once, so a fact without an object key is about `main`: the customer (the model
leaves the key empty for wishes) and the grid connection (the §14a module, the control box, a new meter to apply
for). Elsewhere an empty key means the model was not sure which object: a visit may have two meters, a main roof and a
garage roof, and one turn may announce two photos; property and visit facts without a key stay refused (DECISIONS.md,
"without a key"). Only the key default: the wish-revision paths keep `SINGLE_ENTITIES`."""
DIGIT_WORDS = {"zero": "0", "one": "1", "two": "2", "three": "3", "four": "4", "five": "5", "six": "6", "seven": "7",
               "eight": "8", "nine": "9", "null": "0", "eins": "1", "zwei": "2", "drei": "3", "vier": "4",
               "fünf": "5", "sechs": "6", "sieben": "7", "acht": "8", "neun": "9"}
CORRECTION_OPENS = re.compile(r"^\W*(?:(?:oh|ah|uh|um|hm+|okay|ok)\W+)?(?:(?:wait|sorry|correction|nope|i mean|"
                              r"actually|make that|hold on|hang on|scratch that|oops|my mistake|moment|entschuldigung|"
                              r"korrektur|ich meine|pardon|attends)\b|"
                              r"(?:no|nein|non)\s*[,!.:;])", re.IGNORECASE)
"""A turn that opens with a correction; a bare "No two point eight point zero" says there is none."""
NUMBER_TALK = re.compile(r"\d|\b(?:" + "|".join(w for w in DIGIT_WORDS if w not in {"one", "eins"}) + r"|ten|eleven|twelve|thirteen|fourteen|fifteen|"
                         r"sixteen|seventeen|eighteen|nineteen|twenty|thirty|forty|fifty|sixty|seventy|eighty|ninety|"
                         r"hundred|zehn|elf|zwölf|zwanzig|dreißig|vierzig|fünfzig|hundert|digits?|numbers?|letters?|"
                         r"ziffer\w*|zahl\w*|nummer\w*|buchstabe\w*|chiffre\w*|lettre\w*)\b", re.IGNORECASE)
"""Digits and numbers in a turn; a bare "one" is a word ("which one", "one more thing")."""
NUMBER_TALK_LETTER = re.compile(r"\b[B-HJ-Z]\b")
"""A single capital letter is talk about an id ("the Y is a Z"); 'A' and 'I' are words."""
NOT_NUMBER = re.compile(r"\b(?i:not)\s+(?i:an?\s+|the\s+)?(?:\d|[B-HJ-Z]\b|(?i:" + "|".join(DIGIT_WORDS)
                        + r"|ten|twenty|thirty|forty|fifty|sixty|seventy|eighty|ninety|hundred)\b)")
"""A correction anywhere in the turn: "The last digit is actually an eight, not a seven."."""
CORRECTION_REACH = 2
"""How many following turns may correct an id or a number ("... three seven." / "Wait, sorry, the last digit is an
eight, not a seven.")."""
LIGHTING = re.compile(r"\b(?:beleuchtung\w*|leuchten?|lighting|lux|éclairage|إضاءة|الإضاءة|لوكس)\b", re.IGNORECASE)


@dataclass
class TranscriptReport:
    sources: int = 0
    roles: dict[str, str] = field(default_factory=dict)
    windows: int = 0
    completed_windows: int = 0
    recorded: list[str] = field(default_factory=list)
    refused: Counter[str] = field(default_factory=Counter)
    errors: list[dict] = field(default_factory=list)
    search_windows: int = 0
    search_completed: int = 0
    search_errors: list[str] = field(default_factory=list)

    def summary(self) -> dict:
        return {"sources": self.sources, "rolesMapped": sum(r != "unknown" for r in self.roles.values()),
                "windows": self.windows, "completedWindows": self.completed_windows, "facts": len(self.recorded),
                "refused": sum(self.refused.values()), "errors": len(self.errors)}

    def dump(self) -> dict:
        return {**self.summary(), "roles": self.roles, "recorded": self.recorded,
                "refusals": dict(self.refused), "failures": self.errors,
                "search": {"windows": self.search_windows, "completedWindows": self.search_completed,
                           "failures": self.search_errors}}


@dataclass
class Grounded:
    candidate: FactCandidate
    entity: str
    turn: Turn
    offset: int
    old: tuple[Turn, int] | None
    model: str
    context: Turn | None = None
    chained: bool = False
    """In reach only through the wish it corrects (see `_chained`): `_commit` keeps it only if that link verifies."""


def _speaker_sample(meeting: list[Turn]) -> list[Turn]:
    if sum(len(t.text) for t in meeting) <= 4 * WINDOW_CHARS:
        return meeting
    by_speaker: dict[str, list[int]] = defaultdict(list)
    for i, turn in enumerate(meeting):
        by_speaker[turn.speaker].append(i)
    indices = {j for group in by_speaker.values() for i in (group[0], group[len(group) // 2], group[-1])
               for j in range(max(i - 1, 0), min(i + 2, len(meeting)))}
    return [meeting[i] for i in sorted(indices)]


def _map_roles(meeting: list[Turn], store: FactStore, llm: LLM, report: TranscriptReport, cache_only: bool) -> None:
    labels = sorted({t.speaker for t in meeting if t.speaker and not t.speaker.startswith(VOICE_PREFIX)})
    if not labels:
        return
    sample = {t.ref: t for t in _speaker_sample([t for t in meeting if len(t.text) <= WINDOW_CHARS])}
    anchors: dict[str, dict[SpeakerRoleName, set[int]]] = defaultdict(lambda: defaultdict(set))
    try:
        batch = llm.text_json(stage="transcript_roles", prompt=load_prompt(PROMPTS / "speakers.md"), schema=RoleBatch,
                              payload={"labels": labels, "turns": [t.as_input() for t in sample.values()]},
                              cache_only=cache_only)
    except MODEL_ERRORS as exc:
        report.errors.append({"step": "roles", "reason": type(exc).__name__})
    else:
        for candidate in batch.parsed.roles:
            matches = [locate(a, sample) for a in candidate.anchors]
            if candidate.label not in labels or candidate.role == "unknown":
                continue
            cited = [m[0] for m in matches if m is not None]
            if not cited or len(cited) != len(matches):
                continue
            if candidate.role != "media" and not any(t.speaker == candidate.label for t in cited):
                continue
            anchors[candidate.label][candidate.role].update(t.index for t in cited)
    for label in labels:
        by_role = anchors[label]
        if len(by_role) == 1:
            role, indices = next(iter(by_role.items()))
            store.set_speaker(label, role, segments=indices)
        elif label not in store.speakers:
            store.set_speaker(label, "unknown")
        report.roles[label] = store.speakers[label].role


def _topics(store: FactStore) -> dict:
    return {t.key: {"type": t.value_type, "entity": t.entity, "unit": t.unit, "values": t.values,
                    "special": t.special, "kinds": t.eligible_kinds, "notes": t.notes,
                    "about_neighbours": _about_neighbours(t)}
            for t in store.catalog.topics.values() if "talk" in t.sources and not t.personal_data}


def _ground(candidate: FactCandidate, allowed: dict[str, Turn], roles: dict[str, str], topics: dict,
            model: str, report: TranscriptReport) -> Grounded | None:
    c = candidate
    support = locate(c.evidence, allowed)
    context = locate(c.context, allowed) if c.context else None
    old = locate(c.replaces, allowed) if c.replaces else None
    topic = topics.get(c.topic)
    if topic and c.object_key and c.object_key.startswith(f"{topic['entity']}:"):
        c = c.model_copy(update={"object_key": c.object_key.split(":", 1)[1]})
    if c.topic == "evidence.photo_announced" and (not c.object_key or OBJECT_KEY.fullmatch(c.object_key)):
        c = c.model_copy(update={"object_key": "main"})  # the category identifies the photo; there is only one visit
    if topic is not None and not c.object_key and c.scope == "visited_property" and topic["entity"] in KEYLESS_MAIN_ENTITIES:
        c = c.model_copy(update={"object_key": "main"})  # the customer, the grid connection: there is only one
    if topic is None:
        report.refused["unsupported_topic"] += 1
    elif c.scope != "visited_property" or not c.object_key or not OBJECT_KEY.fullmatch(c.object_key):
        report.refused["unverified_scope_or_object"] += 1
    elif not support or (c.context and not context):
        report.refused["invalid_quote_or_reference"] += 1
    elif context and ((_context_out_of_reach(context[0], support[0], c.evidence.quote)
                       and not (topic["entity"] in SINGLE_ENTITIES and _chained(context[0], old, support[0])))
                      or roles.get(context[0].speaker) not in {"consultant", "homeowner", "other_present"}):
        report.refused["context_out_of_reach"] += 1
    else:
        turn, offset = support
        role = roles.get(turn.speaker)
        assertion = c.evidence.quote
        # An explicit local assertion in a separate sentence is not about the relative's house.
        property_text = assertion if (re.search(r"\b(?:this|our) (?:house|property|home)\b", assertion, re.IGNORECASE)
                                      and re.search(r"[.!?]\s*$", turn.text[:offset])) else turn.text
        hedge_text = _near(turn.text, offset, assertion)
        if c.kind == "measured" and MEASURE_CUE.search(assertion):
            # A prior estimate in a separate clause doesn't qualify the explicitly measured value.
            prefix = turn.text[max(0, offset - HEDGE_WINDOW):offset]
            hedge_text = re.split(r"[,;.!?]", prefix)[-1] + assertion
        if role not in {"consultant", "homeowner", "other_present"}:
            report.refused["unverified_speaker"] += 1
        elif (c.kind == "proposal" or c.kind not in topic["kinds"]
              or ((c.kind == "wish" or topic["entity"] == "customer") and role != "homeowner")):
            report.refused["unsupported_kind"] += 1
        elif ((not topic["about_neighbours"]
               and (OTHER_PROPERTY.search(property_text) or (context and OTHER_PROPERTY.search(context[0].text))))
              or (topic["unit"] in {"kW", "kWh", "kWp"} and LIGHTING.search(turn.text))):
            report.refused["scope_needs_review"] += 1
        elif c.kind == "announced" and (role != "consultant" or not _photo_intent(
                turn.text, offset, c.evidence.quote, has_context=context is not None)):
            report.refused["unverified_photo_announcement"] += 1
        elif (role == "consultant" and c.kind in {"stated", "announced"}
              and SUGGESTION.search(_near(turn.text, offset, c.evidence.quote))):
            report.refused["consultant_suggestion"] += 1
        elif c.kind in {"stated", "measured"} and HEDGE.search(hedge_text) \
                and "hedged" not in topic["kinds"]:
            report.refused["hedge_needs_review"] += 1
        elif topic["type"] == "number" and CORRECTED_AFTER.search(turn.text[offset + len(c.evidence.quote):]):
            report.refused["corrected_in_turn"] += 1
        elif topic["type"] == "id" and not _id_cued(turn, context, allowed, c.value):
            report.refused["identifier_needs_context"] += 1
        elif _needs_locale_review(topic["type"], turn.text, c.value):
            report.refused["quantity_needs_locale_review"] += 1
        elif topic["type"] == "number" and isinstance(c.value, bool):
            report.refused["invalid_value"] += 1
        elif (c.kind == "measured" and role != "consultant" and "stated" not in topic["kinds"]
              and not _measured(turn, context)):
            report.refused["measurement_unverified"] += 1
        else:
            if c.kind in {"stated", "measured"} and HEDGE.search(hedge_text):
                c = c.model_copy(update={"kind": "hedged"})  # a guess is capped like one (fusion KIND_CAPS)
            elif c.kind == "measured" and role != "consultant" and not _measured(turn, context):
                c = c.model_copy(update={"kind": "stated"})  # nobody said it was measured
            far = bool(context) and _context_out_of_reach(context[0], turn, c.evidence.quote)
            # "solar_thermal" as the key of a solar_thermal fact is the main one: one window saying "main" and
            # another "solar_thermal" for the same quote is not a disputed object (p-002 lost "Three." that way)
            return Grounded(c, type_repeat_main(f"{topic['entity']}:{c.object_key}"), turn, offset, old, model,
                            context[0] if context else None, chained=far)
    return None


def _context_out_of_reach(context: Turn, turn: Turn, quote: str) -> bool:
    """A context turn 4-8 segments away is in reach only when the quote names the same thing ("And the tank next to
    it" ... "And the tank, three hundred litres"): in between, anyone may have changed the subject. Verbs and fillers
    of any answer (CONTENT_STOP: "want", "think") name nothing. A question in between is no sign of a new subject: a
    clarifying one ("Twenty-two?", "A what?") is answered by the same thread (DECISIONS 2026-12-12)."""
    distance = abs(context.index - turn.index)
    return distance > CONTEXT_FAR_SEGMENTS or (distance > CONTEXT_MAX_SEGMENTS
                                               and not _content_words(quote) & _content_words(context.text))


def _chained(context: Turn, old: tuple[Turn, int] | None, turn: Turn) -> bool:
    """A customer's revised wish reaches its question through the answer it revises, each step within reach:
    "When would you want it done?" -> "As soon as possible." -> (same speaker) "Let's be realistic. Two, three
    months from now." The revised answer must be a recorded fact that the correction link verifies (`_commit`)."""
    if old is None:
        return False
    before = old[0]
    return (before.speaker == turn.speaker and before.index < turn.index
            and turn.index - before.index <= CONTEXT_MAX_SEGMENTS
            and abs(before.index - context.index) <= CONTEXT_MAX_SEGMENTS
            and abs(turn.index - context.index) <= CONTEXT_FAR_SEGMENTS)


def _remeasured(g: Grounded) -> bool:
    """A measurement that refines the same person's earlier figure, 1-3 turns before, which is no fact here: nothing
    to supersede, the later value stands as said (c-003: "The door is... eighty." / "Eighty with the frame?" / "Hold
    on. Yeah, the frame takes some off. Seventy-six clear."). Another speaker's figure, a farther one, a hedge or a
    question keep the topic held."""
    old = g.old[0] if g.old else None
    text = g.turn.text
    return (old is not None and g.candidate.kind == "measured" and old.speaker == g.turn.speaker
            and 1 <= g.turn.index - old.index <= CONTEXT_MAX_SEGMENTS
            and "?" not in text and not HEDGE.search(text))


def _answer_revised(g: Grounded) -> bool:
    """A far revision whose earlier answer is no recorded fact still reaches its question when the dialogue shows it:
    a turn ending in a question from someone else, answered in the very next turn, revised by the same speaker with a
    revision word, no hedge and no question (c-003: "When would you want it done?" / "As soon as possible." / ... /
    "Let's be realistic. Two, three months from now."). Plain correction words are not enough here: "Could you
    actually do ...?" asks and "No, ... is too late" rejects; neither settles a wish (review of PR #89)."""
    question, answer = g.context, g.old[0] if g.old else None
    if question is None or answer is None:
        return False
    text = g.turn.text
    return (question.text.rstrip().endswith("?") and question.speaker != answer.speaker
            and answer.index == question.index + 1 and "?" not in text
            and bool(REVISION_CUE.search(text)) and not HEDGE.search(text))


def _asked(g: Grounded) -> bool:
    """The quoted words come before a question in their turn: the speaker asks, they do not decide ("Actually, could
    you do it in two, three months?", "Actually, two, three months. Would that work?" change no wish, whatever
    correction word they carry)."""
    return bool(re.search(r"[?؟]", g.turn.text[g.offset:]))


def _content_words(text: str) -> set[str]:
    return {w for w in re.findall(r"[^\W\d_]{4,}", text.lower()) if w not in CONTENT_STOP}


def _id_cued(turn: Turn, context: tuple[Turn, int] | None, allowed: dict[str, Turn], value: object) -> bool:
    """Someone said they are reading a meter number ("The meter number is ...") in the turn or its context turn. Or
    the value has the shape of a meter id, is spelled out in the turn, and the word 'meter' is in the turn or one
    shortly before ("Two active meters. ... This is the main one." / "One E S Y, one one six one, ..."). Never when
    one of those turns is about another property ("my brother's", "the neighbour's meter")."""
    near = [t for t in allowed.values() if turn.index - CONTEXT_FAR_SEGMENTS <= t.index < turn.index]
    talk = [turn, *(context[:1] if context else [])]
    if any(OTHER_PROPERTY.search(t.text) for t in [*talk, *near]):
        return False
    if any(METER_ID_CUE.search(t.text) for t in talk):
        return True
    spoken = re.sub(r"\s+", "", value).upper() if isinstance(value, str) else ""
    return (bool(METER_ID_SHAPE.fullmatch(spoken)) and spoken in spoken_ids(turn.text)
            and any(METER_WORD.search(t.text) for t in [*talk, *near]))


SPELLED_AS = re.compile(r"\b([^\W\d_])\b,?\s+(?:as in|" + "|".join(sorted(SPELLING_LEADS)) + r"),?\s+([^\W\d_]+)",
                        re.IGNORECASE)
"""A letter confirmed with a spelling-alphabet word: "O, like Otto", "L as in Ludwig" (fusion SPELLING_WORDS only)."""
SPLIT_WRITTEN_ID = re.compile(
    r"\b(?P<left>[a-z]|(?=[a-z0-9]*\d)[a-z0-9]{2,}),?\s+(?:as in|" + "|".join(sorted(SPELLING_LEADS)) + r"),?\s+"
    r"(?P<word>[^\W\d_]+),?\s+(?P<right>[a-z]{0,4}\s*\d[a-z0-9]*)\b", re.IGNORECASE,
)
"""An STT rendition can interrupt a compact identifier with a confirmation: `1LO like Otto G0065013377`."""
ID_CONFIRMED = re.compile(r"^\W*(?:(?:yes|ja|right|okay|ok)\W+)*(?:(?:it|that|this)\s+)?(?:matches|is correct|stimmt)\W*$|"
                          r"^\W*(?:they(?:'re| are)|these are|those are|it'?s|that'?s)\s+(?:all\s+)?"
                          r"(?:zeros?|digits|numbers),?\s+not\s+(?:letters|o'?s)\W*$", re.IGNORECASE)
"""The only later sentences that may carry a correction word after an id: a confirmation of the reading."""


def spoken_ids(text: str) -> list[str]:
    """Identifiers spelled out character by character ("One E S Y, one one six one" -> "1ESY1161"): runs of digit
    words, digits and single letters within one sentence, at least 6 characters with a digit. A spelling-alphabet
    word after a letter that starts with it ("O, like Otto") is part of that letter."""
    text = SPELLED_AS.sub(lambda m: m.group(1) if m.group(2).lower() in SPELLING_WORDS
                          and m.group(2)[0].lower() == m.group(1).lower() else m.group(0), text)
    runs, run = [], ""
    for tok in [*re.findall(r"[^\W_]+|[.;:!?]", text), "."]:
        low = tok.lower()
        if low in DIGIT_WORDS:
            run += DIGIT_WORDS[low]
        elif tok.isdigit() or (len(tok) == 1 and tok.isalpha()):
            run += tok.upper()
        else:
            if len(run) >= 6 and any(ch.isdigit() for ch in run):
                runs.append(run)
            run = ""
    return runs


def _id_not_corrected(text: str, value: str) -> bool:
    """No correction touches the id: no correction cue at all, or the id is the only one in the turn and every later
    sentence with a cue only confirms the reading ("... three six eight. Yes, matches. They're zeros, not letters.").
    Anything else with a cue refuses it: "Sorry, that's the gas meter.", "Sorry, the Y is a Z.", a second id."""
    if not CORRECTION.search(text):
        return True
    written = {w.upper() for w in re.findall(r"(?<!\w)(?=[^\W_]*\d)[^\W_]{6,}(?!\w)", text)}
    if set(spoken_ids(text)) | written != {value}:
        return False
    sentences = re.split(r"(?<=[.!?])\s+", text)
    at = next(i for i, part in enumerate(sentences) if value in spoken_ids(part) or value in part.upper())
    return all(_only_cue_then_id(part, value) for part in sentences[:at + 1] if CORRECTION.search(part)) and all(
        ID_CONFIRMED.match(part) for part in sentences[at + 1:]
        if CORRECTION.search(part) or CORRECTION_OPENS.search(part) or NOT_NUMBER.search(part))


ID_LEAD = re.compile(r"^\W*(?:(?:sorry|correction|i mean|actually|wait|make that|no|nein|korrektur|ich meine|"
                     r"entschuldigung|pardon)\b\W*)+", re.IGNORECASE)


def _only_cue_then_id(sentence: str, value: str) -> bool:
    """A sentence up to the id with nothing but correction cues before it: "Sorry.", "Sorry, 1ESY1161204938." re-reads
    the id: after the cues, the sentence reads back as exactly the id, or nothing. Any other word ("Sorry, not ...",
    "Sorry, the Y is a Z.", "Sorry, <id>, nine.") keeps it refused."""
    lead = ID_LEAD.match(sentence)
    if lead is None:
        return False
    words = re.findall(r"[^\W_]+", sentence[lead.end():])
    return "".join(DIGIT_WORDS.get(w.lower(), w.upper()) for w in words) in {"", value}


def _id_has_unsafe_spelling_cue(text: str, start: int, end: int) -> bool:
    """Reject fragments and contradictory letter confirmations in a split written ID."""
    for match in SPLIT_WRITTEN_ID.finditer(text):
        if match["word"].lower() not in SPELLING_WORDS:
            continue
        if (start < match.end() and end > match.start() and (
                start > match.start() or end < match.end() or match["left"][-1].lower() != match["word"][0].lower())):
            return True
    return False


def _about_neighbours(topic) -> bool:
    """Topics whose subject is the neighbours (distance to the next house) may name them."""
    return "neighbo" in topic.key.lower()


def _measured(turn: Turn, context: tuple[Turn, int] | None) -> bool:
    return bool(MEASURE_CUE.search(turn.text) or (context and MEASURE_CUE.search(context[0].text)))


def _near(text: str, offset: int, quote: str) -> str:
    """The quote plus the words just before it, where a hedge or a suggestion qualifies it."""
    return text[max(0, offset - HEDGE_WINDOW):offset + len(quote)]


def _needs_locale_review(topic_type: str, text: str, value: object) -> bool:
    """Separators are checked only in comma-decimal turns: "4,500 kWh" in English is 4500. In English turns a value
    that only fits the other reading ("4,500" taken as 4.5) is refused too."""
    if topic_type not in {"number", "id"}:
        return False
    comma_decimal = comma_decimal_locale(text)
    if needs_quantity_review(text, check_separator=comma_decimal):
        return True
    return topic_type == "number" and not comma_decimal and english_separator_misread(text, value)


def _locally_supported(g: Grounded, store: FactStore) -> bool:
    """A correct number elsewhere in the turn cannot verify the quoted assertion."""
    c = g.candidate
    topic = store.catalog.topics[c.topic]
    if topic.value_type == "text":
        return isinstance(c.value, str) and bool(c.value.strip()) and c.value.strip() in c.evidence.quote
    if topic.value_type not in {"number", "id"}:
        return True
    # Normalization depends on the value and unit; no model-supplied candidates are accepted.
    probe = FactIn(topic=c.topic, value=c.value, unit=c.unit, kind=c.kind,
                   extracted_by=ExtractedBy(stage="transcript_analyst"),
                   evidence=[Evidence(type="transcript", segments=[g.turn.index], quote=c.evidence.quote)])
    normalized, _, _, errors = normalize_value(topic, probe)
    if errors:
        return False
    if topic.value_type == "id":
        # The candidate must carry the spoken identifier, not a reassembled or guessed string.
        if not isinstance(c.value, str) or not c.value.strip() or not _id_not_corrected(
                g.turn.text, re.sub(r"\s+", "", c.value).upper()):
            return False
        # The normalizer can itself pick only the longest fragment from a full raw value.
        normalized_pattern = r"(?<!\w)" + re.escape(str(normalized)) + r"(?!\w)"
        if any(_id_has_unsafe_spelling_cue(g.turn.text, g.offset + hit.start(), g.offset + hit.end())
               for hit in re.finditer(normalized_pattern, c.evidence.quote, re.IGNORECASE)):
            return False
        pattern = r"(?<!\w)" + re.escape(c.value.strip()) + r"(?!\w)"
        if written := re.search(pattern, c.evidence.quote):
            return (len(re.findall(pattern, g.turn.text)) == 1
                    and not _id_has_unsafe_spelling_cue(g.turn.text, g.offset + written.start(), g.offset + written.end()))
        # spelled out: the quote reads back as exactly this id, and the turn says it once
        spoken = re.sub(r"\s+", "", c.value).upper()
        return (spoken in spoken_ids(c.evidence.quote) and spoken_ids(g.turn.text).count(spoken) == 1
                and not _id_has_unsafe_spelling_cue(g.turn.text, g.offset, g.offset + len(c.evidence.quote)))
    if not isinstance(normalized, (int, float)):
        return normalized in (topic.special or [])

    def readings_for(text: str, *, include_retracted: bool = False) -> list[tuple[set[float], set[float]]]:
        return roundtrip_readings(text, topic.unit, year=topic.is_year, include_retracted=include_retracted)

    def matches(readings: list[tuple[set[float], set[float]]]) -> int:
        return sum(any(abs(value * factor - normalized) <= 1e-6 for value in values for factor in factors)
                   for values, factors in readings)

    # A quote normally identifies a single occurrence, but the turn may repeat a standing reading.
    # An explicit inline correction may cite repeated translations of the new value if they all agree.
    affirmed = readings_for(g.turn.text)
    quoted = affirmed if c.evidence.quote == g.turn.text else readings_for(c.evidence.quote)
    if len(affirmed) > 1 and _inline_correction(g):
        return (matches(quoted) == len(affirmed)
                and matches(readings_for(g.turn.text, include_retracted=True)) == len(affirmed)
                and all({round(v * f, 6) for v in values for f in factors} == {round(normalized, 6)}
                        for values, factors in affirmed))
    said = matches(affirmed)
    return said >= 1 and matches(quoted) == 1 and matches(readings_for(g.turn.text, include_retracted=True)) == said


def _inline_correction(g: Grounded) -> bool:
    """A same-turn replacement cites the old words and contains an explicit correction before a new reading."""
    c = g.candidate
    if not g.old or not c.replaces or g.old[0].ref != g.turn.ref or _asked(g):
        return False
    old_start = g.old[1]
    old_end = old_start + len(c.replaces.quote.rstrip(" .,!?;:"))
    end = g.offset + len(c.evidence.quote)
    if old_start < g.offset or old_end >= end:
        return False
    # The cue may be the last words of the old anchor ("X is no longer valid").
    return any(old_end <= cue.end() < end for cue in INLINE_CORRECTION_CUE.finditer(g.turn.text, old_start, end))


def _correction_targets(correction: Grounded, old: Grounded, store: FactStore) -> bool:
    if not correction.old or correction.candidate.replaces is None:
        return False
    turn, offset = correction.old
    assert turn.ref == old.turn.ref
    support = correction.candidate.replaces.quote
    if (turn.speaker != correction.turn.speaker or (turn.index, turn.start) >= (correction.turn.index, correction.turn.start)
            or _asked(correction)
            or not (LINK_CUE.search(correction.turn.text)
                    or (store.catalog.topics[correction.candidate.topic].entity in SINGLE_ENTITIES
                        and REVISION_CUE.search(correction.turn.text) and not HEDGE.search(correction.turn.text)))
            or old.offset >= offset + len(support)
            or offset >= old.offset + len(old.candidate.evidence.quote)):
        return False
    if store.catalog.topics[correction.candidate.topic].aggregate == "min":
        before, after = ({hit.lastgroup for hit in POINT.finditer(g.turn.text)} for g in (old, correction))
        qualifiers = [set(POINT_QUALIFIER.findall(g.turn.text.lower())) for g in (old, correction)]
        if len(before) != 1 or before != after or qualifiers[0] != qualifiers[1]:
            return False
    return True


def _commit(source: str | None, facts: list[Grounded], store: FactStore, report: TranscriptReport,
            version: str, turns_in_order: Sequence[Turn] = ()) -> None:
    # Different interpretations of one occurrence are not independent witnesses. Withhold disputed ones.
    groups: dict[tuple, dict[tuple, list[Grounded]]] = defaultdict(lambda: defaultdict(list))
    held: set[tuple[str, str]] = set()
    for fact in facts:
        c = fact.candidate
        if not _locally_supported(fact, store):
            report.refused["unsupported_value"] += 1
            if c.replaces:
                held.add((fact.entity, c.topic))
            continue
        topic = store.catalog.topics[c.topic]
        key = (fact.turn.index, fact.turn.start, fact.entity, c.topic, fact.offset if topic.multi else 0)
        kind = "ranked" if c.kind in KIND_CAUTION else c.kind  # see KIND_CAUTION
        groups[key][(kind, type(c.value), c.value, c.unit)].append(fact)

    # One quoted span read as two different objects (main roof and garage roof) is not two facts.
    span_entities: dict[tuple, set[str]] = defaultdict(set)
    for key, group in groups.items():
        for variants in group.values():
            for g in variants:
                span_entities[(g.turn.ref, g.offset, g.candidate.topic)].add(g.entity)
    for (_, _, topic_key), entities in span_entities.items():
        if len(entities) > 1:
            report.refused["disputed_object"] += 1
            held.update((e, topic_key) for e in entities)

    selected: list[Grounded] = []
    for key in sorted(groups):
        group = groups[key]
        if len(group) != 1:
            report.refused["disputed_occurrence"] += 1
            held.add((key[2], key[3]))
            continue
        variants = next(iter(group.values()))
        # A window that did not contain the old turn cannot vote down a linked correction.
        linked = {(g.old[0].ref, g.old[1]): g for g in variants if g.old}
        if not linked and any(g.candidate.replaces for g in variants):
            report.refused["unverified_correction"] += 1
            held.add((key[2], key[3]))
            continue
        if len(linked) > 1:
            report.refused["disputed_correction"] += 1
            held.add((key[2], key[3]))
            continue
        selected.append(next(iter(linked.values())) if linked
                        else min(variants, key=lambda g: KIND_CAUTION.get(g.candidate.kind, 2)))

    mentions: dict[tuple[str, str, str], list[Grounded]] = defaultdict(list)
    for g in selected:
        mentions[(g.turn.ref, g.entity, g.candidate.topic)].append(g)
    replacements: dict[int, Grounded] = {}
    for g in selected:
        c = g.candidate
        original = store.context.voice_segment(source, g.turn.index) if source else store.context.segment(g.turn.index)
        ordered_quote = norm_text(g.turn.text).strip(" .,!?;:\"'")
        if original and ordered_quote and norm_text(original.text).count(ordered_quote) > 1:
            held.add((g.entity, c.topic))
            report.refused["ambiguous_occurrence"] += 1
        if g.old:
            if store.catalog.topics[c.topic].value_type == "number" and _inline_correction(g):
                # The withdrawn reading never became a fact; the local numeric round-trip already checked the new one.
                continue
            olds = mentions[(g.old[0].ref, g.entity, c.topic)]
            customer = store.catalog.topics[c.topic].entity in SINGLE_ENTITIES
            if (not olds and customer and g.old[0].speaker == g.turn.speaker and g.old[0].index < g.turn.index
                    and not _asked(g) and (not g.chained or _answer_revised(g))):
                # the same customer's earlier wish is no fact here: nothing to supersede, the later wish stands as said
                continue
            if not olds and _remeasured(g) and not any(o is not g and o.entity == g.entity
                                                         and o.candidate.topic == c.topic for o in selected):
                continue  # no other figure on the topic either: on `min` topics an old one would still win
            matches = [old for old in olds if _correction_targets(g, old, store)]
            if len(matches) != 1:
                held.add((g.entity, c.topic))
                report.refused["unverified_correction"] += 1
            else:
                replacements[id(g)] = matches[0]

    for g in selected:  # a wish asked as a question next to the same person's other wish settles nothing
        if (g.candidate.kind == "wish" and _asked(g) and (g.entity, g.candidate.topic) not in held
                and any(o is not g and o.entity == g.entity and o.candidate.topic == g.candidate.topic
                        and o.turn.speaker == g.turn.speaker for o in selected)):
            held.add((g.entity, g.candidate.topic))
            report.refused["asked_wish"] += 1

    corrected = {id(old) for old in replacements.values()}  # a verified correction link already settles these
    for g in selected:
        if (id(g) not in corrected and (g.entity, g.candidate.topic) not in held
                and store.catalog.topics[g.candidate.topic].value_type in {"number", "id"}
                and _corrected_next(g, turns_in_order)):
            held.add((g.entity, g.candidate.topic))
            report.refused["corrected_next_turn"] += 1

    accepted: dict[int, str] = {}
    for g in selected:
        c, turn = g.candidate, g.turn
        if (g.entity, c.topic) in held:
            continue
        previous = replacements.get(id(g))
        supersedes = accepted.get(id(previous)) if previous else None
        if previous and not supersedes:
            report.refused["unverified_correction"] += 1
            continue
        evidence = Evidence(type="voice_note" if source else "transcript", file=source,
                            segments=[turn.index], time=turn.time, quote=turn.text,
                            note=_context_note(g.context, turn))
        result = store.record_fact(FactIn(topic=c.topic, entity=g.entity, kind=c.kind, value=c.value, unit=c.unit,
                                          evidence=[evidence], supersedes=supersedes,
                                          extracted_by=ExtractedBy(stage="transcript_analyst", model=g.model,
                                                                   prompt_version=version)))
        if result.ok and result.fact_id is not None:
            accepted[id(g)] = result.fact_id
            if not result.duplicate:
                report.recorded.append(result.fact_id)
        else:
            report.refused["fact_store_rejected" if result.fact_id else "fact_store_refused"] += 1


def _corrected_next(g: Grounded, source: Sequence[Turn]) -> bool:
    """One of the next turns opens with a correction and talks digits, letters or numbers: it may fix this id or
    number ("Wait, sorry, the last digit is an eight, not a seven."), which then needs a human; so does "not <a number>"
    anywhere in it. A turn right after someone else's question without numbers answers it ("Is the noise an issue?" /
    "No. ... At fourteen metres ..."); a turn that is itself a question corrects nothing. Within one turn,
    CORRECTED_AFTER and `_id_not_corrected` decide."""
    at = next((i for i, t in enumerate(source) if t.ref == g.turn.ref), None)
    if at is None:
        return False
    for i in range(at + 1, min(at + 1 + CORRECTION_REACH, len(source))):
        t, before = source[i], source[i - 1]
        if t.index - g.turn.index > CONTEXT_MAX_SEGMENTS:
            break
        if t.text.rstrip().endswith(("?", "؟")):
            continue  # "Sorry, which one is the main one?" asks, it corrects nothing
        answers = (before.speaker != t.speaker and before.text.rstrip().endswith(("?", "؟"))
                   and not NUMBER_TALK.search(before.text))  # "Did you say seven?" / "No, eight." still corrects
        opens = CORRECTION_OPENS.search(t.text) and (NUMBER_TALK.search(t.text) or NUMBER_TALK_LETTER.search(t.text))
        if NOT_NUMBER.search(t.text) or (opens and not answers):
            return True
    return False


def _context_note(context: Turn | None, turn: Turn) -> str | None:
    """The turn that made the quote meaningful (the question before a bare "35"), kept with the evidence."""
    if context is None or context.ref == turn.ref:
        return None
    return f"context segment {context.index} ({context.speaker}): {context.text}"


def _photo_intent(text: str, offset: int, quote: str, *, has_context: bool) -> bool:
    """Keep the model's announcement reading unless the wording supplies a reason to withhold it.

    Don't require a particular verb or language: commitments include "I'll photograph it" or "one close-up later".
    Code still checks the speaker, quote, scope and category, and vetoes clear non-commitments.
    """
    generic_open = PHOTO_GENERIC_OPEN.search(quote)
    if not has_context and generic_open and PHOTO_GENERIC.fullmatch(quote[generic_open.end():]):
        # A deictic phrase can refer to the subject already named earlier in the same quote.
        lead_in = quote[:generic_open.start()]
        if not (_content_words(lead_in) - PHOTO_GENERIC_LEAD_IN):
            return False
    start = max(text.rfind(mark, 0, offset) for mark in ".!?") + 1
    stop = offset + len(quote)
    if quote[-1] not in ".!?":
        end = re.search(r"[.!?]", text[stop:])
        stop += end.end() if end else len(text) - stop
    statement = text[start:stop]
    return not (PHOTO_UNCERTAIN.search(statement) or PHOTO_COMPLETED.search(statement))


def _search_missing(store: FactStore, llm: LLM, meeting: list[Turn], topics: dict, report: TranscriptReport,
                    *, attempted_topics: set[str], cache_only: bool) -> None:
    """A bounded second read for still-missing topics. Never second-guess a recorded talk fact."""
    questions = [q for q in store.open_questions("transcript") if q.reason == "missing" and q.topic in topics
                 and q.topic not in attempted_topics
                 and not any(f.source == "talk" and f.status == "active" for f in store.facts_for(q.entity, q.topic))]
    prompt = load_prompt(PROMPTS / "search.md")
    corrections = _last_search_corrections(meeting)
    recovered = []
    for window, targets in search_windows(meeting, questions, report.roles):
        subset = {topic: topics[topic] for _, topic in sorted(targets)}
        report.search_windows += 1
        try:
            batch = llm.text_json(stage="transcript_search", prompt=prompt, schema=FactBatch,
                                  payload={"source": "meeting", "roles": report.roles,
                                           "catalogVersion": store.catalog.version, "topics": subset,
                                           "targets": [{"entity": e, "topic": t} for e, t in sorted(targets)],
                                           "turns": [t.as_input() for t in window]},
                                  max_output_tokens=1500, cache_only=cache_only)
        except MODEL_ERRORS as exc:
            report.search_errors.append(type(exc).__name__)
            continue
        report.search_completed += 1
        allowed = {t.ref: t for t in window}
        for candidate in batch.parsed.facts:
            if candidate.topic not in subset or candidate.replaces or candidate.kind == "announced":
                continue
            row = _ground(candidate, allowed, report.roles, subset, batch.model, report)
            if row and (row.entity, candidate.topic) in targets:
                if (subset[candidate.topic]["type"] in {"number", "id"}
                        and (row.turn.index, row.turn.start) < corrections.get(row.turn.speaker, (-1, -1))):
                    report.refused["search_later_correction"] += 1
                    continue
                recovered.append(row)
    _commit(None, recovered, store, report, f"search@{prompt.version}", meeting)


def _last_search_corrections(meeting: Sequence[Turn]) -> dict[str, tuple[int, int]]:
    """For partial-window recovery only: a later same-speaker correction can invalidate a number or ID.

    Check the whole meeting. When the correction does not clearly identify what it revises, prefer leaving the
    recovered value blank to guessing that it was about a different topic. Questions aren't corrections.
    """
    latest: dict[str, tuple[int, int]] = {}
    for turn in meeting:
        text = turn.text.rstrip()
        if text.endswith(("?", "؟")):
            continue
        if NOT_NUMBER.search(text) or ((CORRECTION_OPENS.search(text) or INLINE_CORRECTION_CUE.search(text))
                                       and (NUMBER_TALK.search(text) or NUMBER_TALK_LETTER.search(text))):
            latest[turn.speaker] = (turn.index, turn.start)
    return latest


def run(store: FactStore, llm: LLM, *, cache_only: bool = False) -> TranscriptReport:
    """Only the adapter writes to the shared store; the model has no tools or write access."""
    report = TranscriptReport()
    ctx = store.context
    meeting = turns(ctx.segments)
    _map_roles(meeting, store, llm, report, cache_only)
    topic_catalog = _topics(store)
    prompt = load_prompt(PROMPTS / "extract.md")
    sources = [(None, meeting), *((name, turns(segments, split_sentences=True))
                                  for name, segments in sorted(ctx.voice_notes.items()))]
    attempted_topics: set[str] = set()
    for file, source in sources:
        if not source:
            continue
        report.sources += 1
        roles = {t.speaker: "consultant" for t in source} if file else report.roles
        if not any(role in {"consultant", "homeowner", "other_present"} for role in roles.values()):
            report.errors.append({"step": "extract", "file": file, "reason": "no_verified_speakers"})
            continue
        rows: list[Grounded] = []
        for turn in source:
            if len(turn.text) > WINDOW_CHARS:
                report.errors.append({"step": "extract", "file": file, "start": turn.index,
                                      "reason": "oversized_turn"})
        for window in windows([t for t in source if len(t.text) <= WINDOW_CHARS]):
            report.windows += 1
            allowed = {t.ref: t for t in window}
            try:
                batch = llm.text_json(stage="transcript_extract", prompt=prompt, schema=FactBatch,
                                      payload={"source": "voice_note" if file else "meeting", "roles": roles,
                                               "catalogVersion": store.catalog.version, "topics": topic_catalog,
                                               "turns": [t.as_input() for t in window]}, cache_only=cache_only)
            except MODEL_ERRORS as exc:
                report.errors.append({"step": "extract", "file": file, "start": window[0].index,
                                      "reason": type(exc).__name__})
                continue
            report.completed_windows += 1
            for candidate in batch.parsed.facts:
                attempted_topics.add(candidate.topic)
                fact = _ground(candidate, allowed, roles, topic_catalog, batch.model, report)
                if fact:
                    rows.append(fact)
        _commit(file, rows, store, report, prompt.version, source)
    if meeting and report.completed_windows and not report.errors:
        _search_missing(store, llm, meeting, topic_catalog, report, attempted_topics=attempted_topics,
                        cache_only=cache_only)
    return report
