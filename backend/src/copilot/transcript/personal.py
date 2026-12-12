"""Stage 5b: the customer's date of birth, read by code from the meeting transcript (no model call).

The transcript analyst never shows personal-data topics to the model (DECISIONS 2026-12-12). This reader closes
that gap deterministically, right after the analyst has mapped the speakers:

1. a consultant turn that asks for a date of birth ("Your date of birth?", "I need the date of birth of ...");
2. the customer-side turns (homeowner, other present) in the next few segments, up to the consultant's next turn
   after the first answer (usually the read-back);
3. a full date in one of those turns: day, month and year. A two-digit year ("sixty-six") counts only when the
   consultant's read-back confirms day and month with a four-digit year. When the customer side gives more than one
   date (the husband starts, the wife holds the contract), the last one is used only if the read-back confirms it;
4. the answer goes into the Fact Store through `record_fact` as a `stated` fact with the customer's verbatim turn.

Asked but not given ("I'd rather send it by email", "I'll send you a form"), or given in a way we cannot use: an
open question with reason `not_given` to the homeowner, which makes the item `needs_human` (fusion.items) with the
note, never a value. A date said before the question (a phone call: "born in forty-four") is never read.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

from copilot.fusion import FactStore
from copilot.fusion.context import Segment
from copilot.fusion.models import Evidence, ExtractedBy, FactIn
from copilot.fusion.normalize import MONTHS, ORDINALS, TENS, find_numbers, norm_text, parse_date
from copilot.fusion.resolve import PERSONAL_DATA_ROLES

TOPIC = "person.date_of_birth"
STAGE = "personal_data_reader"
WINDOW_SEGMENTS = 6
"""How far after the question an answer may come (a hand-over to the contract holder takes four turns)."""

ASK = re.compile(r"\b(?:dates? of birth|birth ?dates?|d\.?o\.?b\b|geburtsdatum|geburtstag|"
                 r"when (?:were|was) (?:you|he|she|the \w+) born|wann (?:sind|bist|wurden) (?:sie|du)\b.*geboren|"
                 r"(?:your|the customer's|the account holder's) birthday)", re.IGNORECASE)
NOT_ASKING = re.compile(r"\b(?:(?:don't|do not|no) need|already (?:have|got))\b", re.IGNORECASE)
OTHER_PERSON = re.compile(
    r"\b(?:my|our|his|her|their)\s+(?:husband|wife|partner|son|daughter|mother|father|mum|mom|dad|aunt|uncle|"
    r"brother|sister|grand\w+|neighbou?r|friend|tenant)\b|"
    r"\b(?:husband|wife|partner|son|daughter|mother|father|aunt|uncle|brother|sister|neighbou?r)(?:'s|’s)\b|"
    r"\b(?:aunt|uncle)\s+(?-i:[A-Z])|\b(?:he|she|they) (?:was|were) born\b|\bhappy birthday\b|"
    r"\b(?:mein\w*|unser\w*)\s+(?:mann|frau|sohn|tochter|mutter|vater|tante|onkel|bruder|schwester)\b",
    re.IGNORECASE)
HEDGE = re.compile(r"\b(?:i think|i guess|i believe|maybe|perhaps|probably|roughly|about|around|"
                   r"glaube|vielleicht|wahrscheinlich|ungefähr)\b", re.IGNORECASE)


@dataclass(frozen=True)
class SpokenDate:
    day: int
    month: int
    year: int
    full_year: bool
    """The year was said or written with four digits ("nineteen sixty-one", "1961"), not "sixty-one"."""

    @property
    def iso(self) -> str:
        return f"{self.year:04d}-{self.month:02d}-{self.day:02d}"

    def same_day(self, other: SpokenDate) -> bool:
        return (self.day, self.month, self.year % 100) == (other.day, other.month, other.year % 100)


def read_date(text: str) -> SpokenDate | None:
    """Day, month and year from one turn: month names and digits (fusion.normalize.parse_date) or a spoken
    numeric month ("Eleventh of the second, forty-six"). None without all three."""
    iso = parse_date(text)
    toks = re.findall(r"\d+|[a-zäöüß]+", norm_text(text).replace("-", " "))
    if iso:
        y, m, d = (int(p) for p in iso.split("-"))
        if re.search(r"\b\d{1,2}[./]\d{1,2}[./]\d{4}\b|\b\d{4}-\d{2}-\d{2}\b", text):
            return SpokenDate(d, m, y, True)
        month_at = next((i for i, t in enumerate(toks) if t in MONTHS), None)
        tail = toks[month_at + 1:] if month_at is not None else toks
        return SpokenDate(d, m, y, _full_year(tail, y))
    for i in range(len(toks) - 2):
        if toks[i:i + 2] == ["of", "the"] and toks[i + 2] in ORDINALS and ORDINALS[toks[i + 2]] <= 12:
            day = _day(toks[:i])
            year = _year(toks[i + 3:])
            if day is None or year is None:
                return None
            return _valid(day, ORDINALS[toks[i + 2]], *year)
    return None


def _day(toks: list[str]) -> int | None:
    toks = [t for t in toks if t not in {"the", "on"}][-2:]
    for i, t in enumerate(toks):
        if re.fullmatch(r"\d{1,2}", t) and i == len(toks) - 1:
            return int(t)
        if t in ORDINALS:
            prev = toks[i - 1] if i > 0 else ""
            return ORDINALS[t] + TENS.get(prev, 0)
    return None


def _year(toks: list[str]) -> tuple[int, bool] | None:
    for mention in find_numbers(" ".join(toks)):
        value, _ = mention.choose(year=True)
        if 1800 <= value <= 2100:
            return int(value), bool(mention.readings.get("concat") or mention.readings.get("single", 0) >= 1000)
    return None


def _full_year(tail: list[str], year: int) -> bool:
    found = _year(tail)
    return found is not None and found == (year, True)


def _valid(day: int, month: int, year: int, full: bool) -> SpokenDate | None:
    return SpokenDate(day, month, year, full) if 1 <= day <= 31 and 1 <= month <= 12 else None


@dataclass
class Exchange:
    """One question for the date of birth and what followed it."""

    ask: Segment
    given: list[tuple[Segment, SpokenDate]] = field(default_factory=list)
    """Customer-side turns with a full date that may be the answer."""
    set_aside: list[tuple[Segment, SpokenDate, str]] = field(default_factory=list)
    """Customer-side dates that are not an answer (about someone else, a question, a guess)."""
    readback: Segment | None = None

    def answer(self) -> tuple[Segment, SpokenDate] | None:
        """The last date given, when it is usable: a four-digit year or a two-digit one the read-back completes;
        with more than one date in the exchange, only if the read-back confirms the last one."""
        if not self.given:
            return None
        seg, said = self.given[-1]
        back = read_date(self.readback.text) if self.readback else None
        confirmed = back is not None and back.same_day(said) and (back.full_year or not said.full_year
                                                                    or back.year % 100 == said.year % 100)
        distinct = {(d.day, d.month, d.year % 100) for _, d in self.given} | {
            (d.day, d.month, d.year % 100) for _, d, _ in self.set_aside}
        if len(distinct) > 1 and not confirmed:
            return None
        if said.full_year:
            return seg, said
        if confirmed and back.full_year:
            return seg, SpokenDate(said.day, said.month, back.year, True)
        return None

    def others(self, chosen: Segment | None) -> list[str]:
        out = [f"segment {s.index} ({s.speaker}): \"{s.text}\"" for s, _ in self.given if s is not chosen]
        out += [f"segment {s.index} ({s.speaker}, {why}): \"{s.text}\"" for s, _, why in self.set_aside]
        return out


@dataclass
class PersonalReport:
    asked: list[int] = field(default_factory=list)
    recorded: list[str] = field(default_factory=list)
    not_given: list[int] = field(default_factory=list)
    refused: list[str] = field(default_factory=list)

    def summary(self) -> dict:
        return {"dobAsked": self.asked, "dobRecorded": len(self.recorded), "dobNotGiven": self.not_given,
                "dobRefused": self.refused}


def exchanges(segments: list[Segment], roles: dict[str, str]) -> list[Exchange]:
    """Every consultant question for a date of birth with the customer-side turns that follow it."""
    out = []
    for n, seg in enumerate(segments):
        if roles.get(seg.speaker) != "consultant" or not ASK.search(seg.text) or NOT_ASKING.search(seg.text):
            continue
        ex = Exchange(seg)
        answered = False
        for nxt in segments[n + 1:]:
            if nxt.index - seg.index > WINDOW_SEGMENTS:
                break
            role = roles.get(nxt.speaker)
            if role == "consultant":
                if answered:
                    ex.readback = nxt if read_date(nxt.text) else None
                    break
                if ASK.search(nxt.text):
                    break  # asked again: that question gets its own exchange
                continue
            if role not in PERSONAL_DATA_ROLES:
                continue  # media, an unmapped speaker: never an answer
            answered = True
            said = read_date(nxt.text)
            if said is None:
                continue
            if OTHER_PERSON.search(nxt.text):
                ex.set_aside.append((nxt, said, "about someone else"))
            elif "?" in nxt.text:
                ex.set_aside.append((nxt, said, "a question"))
            elif HEDGE.search(nxt.text):
                ex.set_aside.append((nxt, said, "a guess"))
            else:
                ex.given.append((nxt, said))
        out.append(ex)
    return out


def run(store: FactStore) -> PersonalReport:
    """Read the date of birth from the meeting transcript into the store; mark it asked-but-not-given otherwise."""
    report = PersonalReport()
    topic = store.catalog.get(TOPIC)
    segments = store.context.segments
    if topic is None or not segments:
        return report
    roles = {label: sp.role for label, sp in store.speakers.items()}
    entity = topic.default_entity()
    open_notes = []
    for ex in exchanges(segments, roles):
        report.asked.append(ex.ask.index)
        found = ex.answer()
        if found is not None:
            seg, said = found
            note = f"context segment {ex.ask.index} ({ex.ask.speaker}): {ex.ask.text}"
            if ex.readback is not None:
                note += f" | read back at segment {ex.readback.index}: {ex.readback.text}"
            if others := ex.others(seg):
                note += " | also said in this exchange, not used: " + "; ".join(others)
            result = store.record_fact(FactIn(
                topic=TOPIC, entity=entity, kind="stated", value=said.iso,
                evidence=[Evidence(type="transcript", segments=[seg.index], time=seg.time, quote=seg.text, note=note)],
                extracted_by=ExtractedBy(stage=STAGE)))
            if result.ok and result.fact_id and result.status != "rejected":
                report.recorded.append(result.fact_id)
                continue
            report.refused.append(f"segment {seg.index}: " + ("; ".join(result.reasons) or "rejected"))
        report.not_given.append(ex.ask.index)
        heard = ex.others(None)
        open_notes.append((ex, f"Asked at segment {ex.ask.index}; " + (
            "a date was mentioned but could not be confirmed: " + "; ".join(heard) + "." if heard
            else "not given in the conversation.")))
    if open_notes and not report.recorded:
        ex, note = open_notes[-1]
        store.ask(entity, TOPIC, "not_given", "homeowner", note + " Get it from the customer.", asked_by=STAGE,
                  candidate_segments=[ex.ask.index, *(s.index for s, _ in ex.given),
                                      *(s.index for s, _, _ in ex.set_aside)])
    return report
