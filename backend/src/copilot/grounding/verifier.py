"""Stage 8, grounding verifier (task A4). Code only, never a model: it never trusts the stage that wrote an answer.

For every `ItemAnswer` (contracts/filled_checklist.schema.json) and every flag:
- **Evidence:** a photo must be a plain file name of this visit; transcript and voice-note evidence must cite valid, contiguous
  segments and carry a quote found in them (whitespace, case, curly quotes and dashes ignored). An accepted quote is
  replaced by the exact text of the segments and `time` by the first segment's time, so the output is verbatim.
  A user correction needs an author. Email evidence cannot be checked yet (no email source is loaded) and is dropped.
  Evidence that fails is dropped and reported, never repaired by guessing.
- **Values:** option ids must belong to the item (Radio exactly one, Checkbox at least one) and labels are rebuilt
  from the checklist; Image slots must be parts of the item and hold files of this visit; Freetext must have text.
- **Status rules** (.claude/skills/evidence-grounding/SKILL.md), applied in this order:
  1. Signature -> `needs_human`, value null.
  2. `filled` or `conflict` with no evidence left -> `missing`, value null (a conflict whose other side is still
     verified -> `needs_human` with that side kept).
  3. Personal data (date of birth, bank details, power of attorney, ...) filled or in conflict without an explicit
     source on every side (a verified quote, a user correction, or a photo of the document for Image items)
     -> `needs_human`, value null.
  4. A value that is broken after the checks (no valid option id, empty text, no photo left) -> `needs_human`, value
     null; on other statuses the unusable value is removed.
  5. A conflict whose other side lost all its evidence -> `needs_human` (never silently `filled`).
  6. `filled` with confidence below `MIN_CONFIDENCE`, or not a number in [0, 1] -> `needs_human`.
  `missing` and `not_applicable` carry no confidence. A second answer for the same item is removed.
- **Flags:** a flag keeps only its verified evidence. A flag that had evidence and lost all of it is removed (its text
  rests on that evidence) and listed in `removed_flags`; a flag that never had any (a missing photo or measurement)
  stays.

Fact-level invariants already run when a fact is written (copilot.fusion.verify); this stage checks what reaches
the planner. Every change is listed in the report, so the UI and the eval can show what was caught.
"""
from __future__ import annotations

import copy
import math
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from copilot.fusion.context import Segment, VisitContext

MIN_CONFIDENCE = 0.5
"""Same threshold as the Fact Store resolver (`min_confidence`): below it a filled answer goes to a human."""

PERSONAL_DATA = re.compile(
    r"date of birth|birth ?date|birthday|geburtsdatum|\biban\b|\bbic\b|bank (?:account|details)|bankverbindung|"
    r"account holder|kontoinhaber|power of attorney|vollmacht|tax (?:id|number)|steuer-?(?:id|nummer)|"
    r"identity card|id card|passport|personalausweis|reisepass", re.IGNORECASE)
"""Item titles that ask for personal data (AGENTS.md rule 5). Generic words, never item ids."""

TALK = ("transcript", "voice_note")
EXPLICIT = {"transcript", "voice_note", "email", "user"}
_EDGE = " .,!?;:\"'“”‘’"
_STRAIGHT = str.maketrans({"’": "'", "‘": "'", "“": '"', "”": '"', "–": "-", "—": "-"})
_SAME = {"'": "['’‘]", '"': "[\"“”]", "-": "[-–—]"}


@dataclass
class GroundingReport:
    checked: int = 0
    """Evidence entries checked (items, alternatives and flags)."""
    dropped: list[dict[str, str]] = field(default_factory=list)
    """{where, type, reason} for every evidence entry removed."""
    changes: list[dict[str, str]] = field(default_factory=list)
    """{itemId, from, to, reason} for every status change, and {itemId, fix} for value repairs."""
    removed_items: list[dict[str, str]] = field(default_factory=list)
    """{itemId, reason}: answers for items that are not in the checklist."""
    removed_flags: list[dict[str, str]] = field(default_factory=list)
    """{flagId, reason}: flags whose every evidence entry was dropped."""

    def summary(self) -> dict[str, Any]:
        return {"evidenceChecked": self.checked, "evidenceDropped": len(self.dropped),
                "statusChanged": sum("to" in c for c in self.changes),
                "valuesRepaired": sum("fix" in c for c in self.changes), "answersRemoved": len(self.removed_items),
                "flagsRemoved": len(self.removed_flags)}

    def dump(self) -> dict[str, Any]:
        return {"summary": self.summary(), "dropped": self.dropped, "changes": self.changes,
                "removedItems": self.removed_items, "removedFlags": self.removed_flags}


# ------------------------------------------------------------------------------------------------ evidence

def find_verbatim(quote: str, text: str) -> str | None:
    """The span of `text` the quote stands for, or None. Whitespace, case, curly quotes and dashes are ignored, edge
    punctuation of the quote too; whole words only ("no" never matches inside "know", "5 kWp" not inside "6,5 kWp")."""
    if not isinstance(quote, str) or not isinstance(text, str):
        return None
    q = re.sub(r"\s+", " ", quote.translate(_STRAIGHT)).strip(_EDGE)
    if len(q) < 2:
        return None
    pattern = "".join(r"\s+" if ch == " " else _SAME.get(ch, re.escape(ch)) for ch in q)
    m = re.search(r"(?<![\w])(?<!\d[.,])" + pattern + r"(?![\w])", text, re.IGNORECASE)
    return m.group(0) if m else None


def _talk_segments(ev: dict, ctx: VisitContext) -> tuple[list[Segment] | None, str]:
    idx = ev.get("segments") or []
    if not idx or any(not isinstance(i, int) or isinstance(i, bool) for i in idx):
        return None, "no segment indices"
    idx = sorted(set(idx))
    if idx != list(range(idx[0], idx[-1] + 1)):
        return None, f"segments {idx} are not contiguous"
    if ev["type"] == "transcript":
        segs = [ctx.segment(i) for i in idx]
    else:
        if not ev.get("file") or ev["file"] not in ctx.voice_notes:
            return None, f"voice note {ev.get('file')!r} is not in this visit"
        segs = [ctx.voice_segment(ev["file"], i) for i in idx]
    if any(s is None for s in segs):
        return None, f"segments {idx} do not exist"
    return segs, ""  # type: ignore[return-value]


def check_evidence(ev: Any, ctx: VisitContext) -> tuple[dict | None, str]:
    """(verified evidence, '') or (None, reason). The returned entry is a copy; quotes and times come from the source."""
    if not isinstance(ev, dict):
        return None, "not an evidence object"
    kind = ev.get("type")
    if kind == "photo":
        if not _visit_photo(ev.get("file"), ctx):
            return None, f"photo {ev.get('file')!r} is not a file of this visit"
        out = dict(ev)
        region = out.get("region")
        if region is not None and not (isinstance(region, dict) and all(
                _number(region.get(k)) and 0 <= region[k] <= 1 for k in ("x", "y", "w", "h"))):
            out.pop("region")  # a bad box is dropped, the photo stays
        return out, ""
    if kind in TALK:
        segs, why = _talk_segments(ev, ctx)
        if segs is None:
            return None, why
        exact = find_verbatim(ev.get("quote"), " ".join(s.text for s in segs))
        if exact is None:
            return None, f"quote {ev.get('quote')!r} is not in segments {[s.index for s in segs]}"
        return {**ev, "segments": [s.index for s in segs], "quote": exact, "time": segs[0].time}, ""
    if kind == "user":
        return (dict(ev), "") if ev.get("author") else (None, "user correction without an author")
    if kind == "email":
        return None, "email evidence cannot be checked (no email source in this visit)"
    return None, f"unknown evidence type {kind!r}"


def _number(x: Any) -> bool:
    return isinstance(x, int | float) and not isinstance(x, bool) and math.isfinite(x)


def _visit_photo(file: Any, ctx: VisitContext) -> bool:
    """A plain file name of this visit ("photos/a.jpg" or "../other/a.jpg" are refused, as by the eval)."""
    return isinstance(file, str) and file == Path(file).name and ctx.has_photo(file)


def _verify_list(evidence: Any, ctx: VisitContext, where: str, report: GroundingReport) -> list[dict]:
    kept = []
    for ev in evidence or []:
        report.checked += 1
        ok, why = check_evidence(ev, ctx)
        if ok is None:
            report.dropped.append({"where": where, "type": str(ev.get("type") if isinstance(ev, dict) else "?"),
                                   "reason": why})
        else:
            kept.append(ok)
    return kept


# ------------------------------------------------------------------------------------------------ values

def _options(ids: Any, parts: dict[str, dict]) -> tuple[list[str], list[Any]]:
    """(valid option ids in order, without repeats; ids that are not parts of the item)."""
    ids = ids if isinstance(ids, list) else []
    return list(dict.fromkeys(i for i in ids if isinstance(i, str) and i in parts)), [i for i in ids if i not in parts]


def _label(part: dict) -> str:
    return part.get("text") or part.get("title") or ""


def _check_value(ans: dict, item: dict, ctx: VisitContext, report: GroundingReport) -> str | None:
    """Repairs the value in place; returns why it is unusable, or None when it is fine (or null)."""
    value, kind, iid = ans.get("value"), item["type"], ans["itemId"]
    if value is None:
        return None
    parts = {p["id"]: p for p in item.get("parts") or []}
    if kind in ("Radio", "Checkbox"):
        if not isinstance(value, dict) or not isinstance(value.get("partIds"), list):
            return "value has no option ids"
        valid, bad = _options(value["partIds"], parts)
        if bad:
            report.changes.append({"itemId": iid, "fix": f"dropped option ids not in the item: {bad}"})
        if kind == "Radio" and len(valid) > 1:
            return f"a Radio item has {len(valid)} options"
        if not valid:
            return "no valid option id"
        ans["value"] = {"partIds": valid, "labels": [_label(parts[i]) for i in valid]}
        return None
    if kind == "Freetext":
        text = value.get("text") if isinstance(value, dict) else None
        return None if isinstance(text, str) and text.strip() else "empty text"
    if kind == "Image":
        slots = value.get("slots") if isinstance(value, dict) else None
        if not isinstance(slots, dict):
            return "value has no slots"
        clean = {pid: [f for f in files if _visit_photo(f, ctx)] for pid, files in slots.items()
                 if pid in parts and isinstance(files, list)}
        if clean != slots:
            report.changes.append({"itemId": iid, "fix": "removed slots or files that are not in the item or visit"})
        ans["value"] = {"slots": clean}
        if ans.get("status") in ("filled", "conflict") and not any(clean.values()):
            return "no photo left in any slot"
        return None
    return None


def _check_alternatives(ans: dict, item: dict, report: GroundingReport) -> None:
    """Alternatives keep only verified evidence and valid option ids (labels rebuilt); empty ones are removed."""
    parts = {p["id"]: p for p in item.get("parts") or []}
    kept = []
    for alt in ans.get("alternatives") or []:
        if not isinstance(alt, dict) or not alt.get("evidence"):
            continue
        if "partIds" in alt:
            valid, bad = _options(alt["partIds"], parts)
            if bad:
                report.changes.append({"itemId": ans["itemId"], "fix": f"dropped alternative option ids: {bad}"})
            if not valid:
                continue
            alt["partIds"], alt["value"] = valid, [_label(parts[i]) for i in valid]
        kept.append(alt)
    ans["alternatives"] = kept


def _explicit(evidence: list[dict], kind: str) -> bool:
    """A source a person gave on purpose: a verified quote, a user correction, or a photo of the document (Image)."""
    return any(e["type"] in EXPLICIT or (kind == "Image" and e["type"] == "photo") for e in evidence)


# ------------------------------------------------------------------------------------------------ status

def _set(ans: dict, status: str, reason: str, report: GroundingReport, clear_value: bool = True) -> None:
    if ans["status"] != status:
        report.changes.append({"itemId": ans["itemId"], "from": ans["status"], "to": status, "reason": reason})
    ans["status"] = status
    if clear_value:
        ans["value"] = None
        ans.pop("alternatives", None)
    note = ans.get("note")
    ans["note"] = reason if not note else note if reason in note else f"{note} {reason}"


def verify_answer(answer: dict, item: dict, ctx: VisitContext, report: GroundingReport) -> dict:
    """One answer with verified evidence, a valid value and its final status."""
    ans = copy.deepcopy(answer)
    iid, kind = ans["itemId"], item["type"]
    if ans.get("type") != kind:
        report.changes.append({"itemId": iid, "fix": f"type {ans.get('type')!r} -> {kind!r} (from the checklist)"})
        ans["type"] = kind
    ans["evidence"] = _verify_list(ans.get("evidence"), ctx, f"item {iid}", report)
    if "alternatives" in ans:
        if not isinstance(ans["alternatives"], list):
            ans["alternatives"] = []
        for alt in ans["alternatives"]:
            if isinstance(alt, dict):
                alt["evidence"] = _verify_list(alt.get("evidence"), ctx, f"item {iid} alternative", report)
        _check_alternatives(ans, item, report)
    confidence = ans.get("confidence")
    bad_confidence = confidence is not None and not (_number(confidence) and 0 <= confidence <= 1)
    if bad_confidence:
        report.changes.append({"itemId": iid, "fix": f"invalid confidence {confidence!r} removed"})
        ans["confidence"] = None

    if kind == "Signature":
        _set(ans, "needs_human", "Signatures are always given by a person.", report)
        ans["evidence"], ans["confidence"] = [], None
        return ans

    broken = _check_value(ans, item, ctx, report)
    status, alts = ans["status"], ans.get("alternatives")
    personal = PERSONAL_DATA.search(item.get("title") or "") is not None
    if status in ("filled", "conflict") and not ans["evidence"]:
        if status == "conflict" and alts:  # the winning side lost its evidence, the other side is still verified
            _set(ans, "needs_human", "The suggested side had no verifiable evidence; only the other side remains.",
                 report, clear_value=False)
            ans["value"] = None
        else:
            _set(ans, "missing", "No verifiable evidence (dropped by the grounding check).", report)
    elif status in ("filled", "conflict") and personal and not (
            _explicit(ans["evidence"], kind) and all(_explicit(a["evidence"], kind) for a in alts or [])):
        _set(ans, "needs_human", "Personal data is only filled from an explicit source.", report)
    elif status in ("filled", "conflict") and broken:
        _set(ans, "needs_human", f"The answer could not be used ({broken}); please decide.", report)
    elif status == "conflict" and alts is not None and not alts:
        _set(ans, "needs_human", "The other side of the conflict had no verifiable evidence; please confirm.",
             report, clear_value=False)
    elif status == "filled" and bad_confidence:
        _set(ans, "needs_human", "Confidence was not a number between 0 and 1; please confirm.", report,
             clear_value=False)
    elif status == "filled" and confidence is not None and confidence < MIN_CONFIDENCE:
        _set(ans, "needs_human", "Low confidence; please confirm.", report, clear_value=False)
    elif broken and kind != "Image":  # needs_human, missing or not_applicable with a value that cannot be shown
        report.changes.append({"itemId": iid, "fix": f"unusable value removed ({broken})"})
        ans["value"] = None
    if ans["status"] in ("missing", "not_applicable") and kind != "Image" and ans.get("value") is not None:
        report.changes.append({"itemId": iid, "fix": f"value removed from a {ans['status']} answer"})
        ans["value"] = None
    if ans["status"] in ("missing", "not_applicable"):
        ans["confidence"] = None
    return ans


def verify(answers: list[dict], items: list[dict], ctx: VisitContext,
           flags: list[dict] | None = None) -> tuple[list[dict], list[dict], GroundingReport]:
    """(answers, flags, report). Answers for items not in the checklist are removed; flags keep only verified evidence,
    and a flag that lost all its evidence is removed."""
    report = GroundingReport()
    by_id = {i["id"]: i for i in items}
    out, seen = [], set()
    for a in answers:
        iid = a.get("itemId") if isinstance(a, dict) else None
        item = by_id.get(iid) if isinstance(iid, str) else None
        if item is None:
            report.removed_items.append({"itemId": str(iid), "reason": "item is not in the checklist"})
            continue
        if iid in seen:  # assembly keys items by id: a second answer would silently overwrite the first
            report.removed_items.append({"itemId": iid, "reason": "second answer for the same item"})
            continue
        seen.add(iid)
        out.append(verify_answer(a, item, ctx, report))
    checked_flags = []
    for f in flags or []:
        f = copy.deepcopy(f)
        had = bool(f.get("evidence"))
        f["evidence"] = _verify_list(f.get("evidence"), ctx, f"flag {f.get('id')}", report)
        if had and not f["evidence"]:  # an ungrounded warning never reaches the planner
            report.removed_flags.append({"flagId": str(f.get("id")), "reason": "no verified evidence left"})
            continue
        checked_flags.append(f)
    return out, checked_flags, report
