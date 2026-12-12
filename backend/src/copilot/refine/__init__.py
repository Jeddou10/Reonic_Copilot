"""Stage 10 Refine: the planner's edits and added photos, then rerun only what they change. Task D3 (backend part).

    from copilot.refine import Edit, refine
    new, report = refine(result, [Edit("item-id", author="Planner", value={"partIds": ["part-id"]})],
                         new_photos=[Path("extra.jpg")])

- **Edits** (`Edit`): `filled` with a value (Radio: one part id, Checkbox: part ids, Freetext: text, Image: photo
  slot id -> files of this visit, only the named slots change and `[]` empties one) or `not_applicable`. Checked against the checklist before anything changes; a bad edit is
  rejected with a reason and changes nothing. Signature items are signed on the device and cannot be edited.
  An accepted edit becomes the item's answer (evidence `user` with the author, confidence 1, the replaced answer in
  `history`) and stays the answer on every later rerun (`PipelineResult.user_answers`; the latest edit wins).
- **Fact Store:** when the item maps to one topic and the edit names one value of it (a bool or enum option of a
  Radio / single Checkbox part, or Freetext on a text topic), the edit is also recorded with
  `store.record_user_correction`: the user beats every source and settles a conflict, so flag rules and the photo
  slots of declined products follow the edit.
- **Rerun what changed:** edits only -> flag rules, grounding and assembly (code, no model call). Edits that change a
  product scope -> also slot assignment. New photos -> triage and photo facts for those photos only, then slot
  assignment over all photos (unchanged photos come from the LLM cache). Every stage in `run.json` says `done` or
  `reused`; `refine.json` lists the edits, the store corrections and what changed (items, flags, follow-ups).
The previous result is not changed: the Fact Store is copied before the edits are written.
"""
from __future__ import annotations

import argparse
import copy
import json
import sys
from dataclasses import dataclass, field, replace
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from copilot.config import REPO_ROOT, settings
from copilot.fusion import crosscheck
from copilot.llm.cost import max_usd_arg
from copilot.photos import inspect as inspector
from copilot.photos import slots as slotmod
from copilot.photos import triage
from copilot.scores import correction_scores, safe_scores
from copilot.transcript.memo import MemoEvidence

EDITABLE = {"Radio", "Checkbox", "Freetext", "Image"}
EDIT_STATUSES = {"filled", "not_applicable"}


@dataclass
class Edit:
    item_id: str
    author: str
    value: dict | None = None
    status: str = "filled"
    note: str | None = None
    at: str | None = None  # trusted API journal timestamp, not a browser input

    @classmethod
    def from_dict(cls, d: dict) -> Edit:
        return cls(item_id=d.get("itemId", ""), author=d.get("author", ""), value=d.get("value"),
                   status=d.get("status", "filled"), note=d.get("note"), at=d.get("at"))


@dataclass
class RefineReport:
    applied: list[dict] = field(default_factory=list)
    rejected: list[dict] = field(default_factory=list)
    store_corrections: list[dict] = field(default_factory=list)
    new_photos: list[str] = field(default_factory=list)
    rejected_photos: list[dict] = field(default_factory=list)
    hidden_edits: list[dict] = field(default_factory=list)
    reran: list[str] = field(default_factory=list)
    reused: list[str] = field(default_factory=list)
    changed_items: list[dict] = field(default_factory=list)
    flags_added: list[str] = field(default_factory=list)
    flags_removed: list[str] = field(default_factory=list)
    followups: tuple[int, int] = (0, 0)
    corrections: list[dict] = field(default_factory=list)
    """`answer_corrected` scores (copilot.scores): did the planner's first edit of an item change our answer?"""

    def summary(self) -> dict[str, Any]:
        return {"edits": len(self.applied), "rejected": len(self.rejected), "hiddenEdits": len(self.hidden_edits), "storeCorrections": len(self.store_corrections),
                "newPhotos": len(self.new_photos), "reran": self.reran, "reused": self.reused,
                "changedItems": len(self.changed_items), "flagsAdded": len(self.flags_added),
                "flagsRemoved": len(self.flags_removed), "followUpsBefore": self.followups[0],
                "followUpsAfter": self.followups[1],
                "answersCorrected": sum(c["value"] == 1.0 for c in self.corrections),
                "answersKept": sum(c["value"] == 0.0 for c in self.corrections)}

    def dump(self) -> dict[str, Any]:
        return {"summary": self.summary(), "applied": self.applied, "rejected": self.rejected,
                "storeCorrections": self.store_corrections, "newPhotos": self.new_photos,
                "rejectedPhotos": self.rejected_photos, "hiddenEdits": self.hidden_edits, "changedItems": self.changed_items,
                "flagsAdded": self.flags_added, "flagsRemoved": self.flags_removed, "corrections": self.corrections}


# ------------------------------------------------------------------------------------------------ edits

def _plain(text: str) -> str:
    import re
    return re.sub(r"<[^>]+>", "", text or "").strip()


def check_edit(edit: Edit, item: dict | None, photos: set[str]) -> tuple[dict | None, str]:
    """(normalised value, "") or (None, reason). The value matches the contract's ItemAnswer value for the type."""
    if item is None:
        return None, "unknown item"
    if not (edit.author or "").strip():
        return None, "an edit needs an author"
    kind = item.get("type")
    if kind == "Signature":
        return None, "Signature items are signed on the device"
    if kind not in EDITABLE:
        return None, f"{kind} items are display only"
    if edit.status not in EDIT_STATUSES:
        return None, f"status must be one of {sorted(EDIT_STATUSES)}"
    if edit.status == "not_applicable":
        return None, ""
    value = edit.value if isinstance(edit.value, dict) else {}
    parts = {p["id"]: p for p in item.get("parts", [])}
    if kind in ("Radio", "Checkbox"):
        ids = value.get("partIds")
        if not isinstance(ids, list) or not ids or not all(isinstance(i, str) for i in ids):
            return None, "partIds must be a non-empty list of option ids"
        ids = list(dict.fromkeys(ids))
        if any(i not in parts for i in ids):
            return None, f"option ids not in this item: {[i for i in ids if i not in parts]}"
        if kind == "Radio" and len(ids) != 1:
            return None, "a Radio item takes exactly one option"
        return {"partIds": ids, "labels": [_plain(parts[i].get("text", "")) for i in ids]}, ""
    if kind == "Freetext":
        text = value.get("text")
        if not isinstance(text, str) or not text.strip():
            return None, "Freetext needs text"
        return {"text": text.strip()}, ""
    slots = value.get("slots")  # Image: only the photo slots named here change; [] empties a slot
    if not isinstance(slots, dict) or not slots:
        return None, "an Image edit needs slots (photo slot id -> files)"
    out: dict[str, list[str]] = {}
    for pid, files in slots.items():
        if pid not in parts:
            return None, f"photo slot {pid} is not a part of this item"
        if not isinstance(files, list) or not all(isinstance(f, str) for f in files):
            return None, f"slot {pid}: files must be a list of file names"
        files = list(dict.fromkeys(files))
        unknown = [f for f in files if f not in photos]
        if unknown:
            return None, f"slot {pid}: not photos of this visit: {unknown}"
        cap = parts[pid].get("maxAttachments")
        if isinstance(cap, int) and len(files) > cap:
            return None, f"slot {pid}: at most {cap} photos"
        out[pid] = files
    return {"slots": out}, ""


def user_answer(edit: Edit, item: dict, value: dict | None, previous: dict | None,
                planner_before: dict | None = None) -> dict:
    """The ItemAnswer for an accepted edit; the replaced answer goes into `history`. For Image items `value.slots`
    holds every photo slot the planner has set so far (earlier edits merged with this one); the pipeline recomputes
    the item from them (copilot.pipeline.apply_planner_photos), so slots the planner did not touch keep their photos."""
    at = edit.at or datetime.now(UTC).isoformat().replace("+00:00", "Z")
    if value and "slots" in value and planner_before and planner_before.get("type") == "Image" \
            and planner_before.get("status") == "filled":
        value = {"slots": {**(planner_before.get("value") or {}).get("slots", {}), **value["slots"]}}
    evidence = [{"type": "user", "author": edit.author.strip(), "at": at, **({"note": edit.note} if edit.note else {})}]
    if value and "slots" in value:
        evidence += [{"type": "photo", "file": f} for files in value["slots"].values() for f in files]
    history = list((previous or {}).get("history") or [])
    if previous is not None:
        history.append({"status": previous.get("status"), "value": previous.get("value"),
                        "evidence": previous.get("evidence", []), "note": previous.get("note"), "replacedAt": at,
                        # a replaced conflict keeps its other sides, so the UI can say what the sources disagreed on
                        **({"alternatives": previous["alternatives"]} if previous.get("alternatives") else {})})
    return {"itemId": item["id"], "type": item["type"], "status": edit.status, "value": value,
            "confidence": 1.0 if edit.status == "filled" else None, "evidence": evidence,
            "note": f"Set by {edit.author.strip()}." + (f" {edit.note}" if edit.note else ""), "history": history}


def topic_value(store: Any, link: Any, item: dict, value: dict | None) -> tuple[str, Any] | None:
    """(topic, value) when the edit names exactly one value of the item's single topic, else None."""
    if link is None or len(link.topics) != 1 or not value:
        return None
    if link.entity_selector and link.entity_selector.startswith("all ") and "text" in value:
        return None  # text over every entity of a type (e.g. both meter numbers): no single value to record
    # one enum option over every entity of a type (hot water supply) is recorded on the main one; number ranges
    # (the distance to the neighbours) are bands, not values, and stay out below
    topic = store.catalog.get(link.topics[0])
    if topic is None:
        return None
    if "partIds" in value and link.value_map and len(value["partIds"]) == 1:
        keys = [k for k, pid in link.value_map.items() if pid == value["partIds"][0]]
        if len(keys) != 1:
            return None
        key = keys[0]
        if topic.value_type == "bool" and key in ("true", "false"):
            return topic.key, key == "true"
        if topic.values and key in topic.values:
            return topic.key, key
        return None  # number ranges are bands, not values
    if "text" in value and topic.value_type not in ("bool", "number") and not topic.values:
        return topic.key, value["text"]
    return None


# ------------------------------------------------------------------------------------------------ refine

def _diff(before: dict, after: dict, report: RefineReport) -> None:
    for iid in list(dict.fromkeys([*before["items"], *after["items"]])):
        a, b = before["items"].get(iid), after["items"].get(iid)
        sa = (a or {}).get("status"), (a or {}).get("value")
        sb = (b or {}).get("status"), (b or {}).get("value")
        if sa != sb:
            report.changed_items.append({"itemId": iid, "from": {"status": sa[0], "value": sa[1]},
                                         "to": {"status": sb[0], "value": sb[1]}})
    ids_a, ids_b = {f["id"] for f in before["flags"]}, {f["id"] for f in after["flags"]}
    report.flags_added = sorted(ids_b - ids_a)
    report.flags_removed = sorted(ids_a - ids_b)
    report.followups = (len(before["followUps"]), len(after["followUps"]))


def refine(prev: Any, edits: list[Edit] | None = None, new_photos: list[Path] | None = None, *, mode: str = "cascade",
           llm: Any = None, max_usd: float | None = 0.0, double_check: bool = True, out_root: Path | None = None,
           workers: int = 4, memo: MemoEvidence | None = None) -> tuple[Any, RefineReport]:
    """Apply edits and new photos to a `PipelineResult` and rerun only the stages they change."""
    from copilot import pipeline as pl

    if prev.visit is None or prev.item_map is None:
        raise ValueError("refine needs a PipelineResult from run_visit (visit and item map missing)")
    started = datetime.now(UTC)
    report = RefineReport()
    timer = pl._Timer()
    store = copy.deepcopy(prev.store)
    items = prev.items
    by_id = {i["id"]: i for i in items}
    item_map = prev.item_map

    # new photos: only files that exist and are not in the visit yet
    known = {p.name for p in prev.visit.photos}
    added: list[Path] = []
    for p in map(Path, new_photos or []):
        why = ("not found" if not p.is_file() else "already in this visit" if p.name in known
               else "not an image" if p.suffix.lower() not in pl.PHOTO_SUFFIXES else "")
        if why:
            report.rejected_photos.append({"file": p.name, "reason": why})
        else:
            added.append(p)
            known.add(p.name)
    visit = replace(prev.visit, photos=[*prev.visit.photos, *added]) if added else prev.visit
    if added:
        store.context.photos = set(store.context.photos or set()) | {p.name for p in added}

    # edits: checked first; accepted ones become user answers and, where they name one topic value, store corrections
    user_answers = dict(prev.user_answers)
    scope_topics = set(getattr(item_map, "scopes", {}).values())
    memo_topics = memo.apply(store) if memo is not None else set()
    scope_changed = bool(memo_topics & scope_topics)
    for n, edit in enumerate(edits or []):
        item = by_id.get(edit.item_id)
        value, why = check_edit(edit, item, known)
        if why:
            report.rejected.append({"itemId": edit.item_id, "reason": why})
            continue
        previous = user_answers.get(edit.item_id) or prev.filled["items"].get(edit.item_id)
        user_answers[edit.item_id] = user_answer(edit, item, value, previous, user_answers.get(edit.item_id))
        report.applied.append({"itemId": edit.item_id, "status": edit.status, "value": value, "author": edit.author})
        tv = topic_value(store, item_map.get(edit.item_id), item, value) if edit.status == "filled" else None
        if tv is None:
            continue
        link = item_map.get(edit.item_id)
        sel = link.entity_selector
        entity = sel if sel and not sel.startswith("all ") else None
        at = user_answers[edit.item_id]["evidence"][0]["at"]  # a new fact per edit: setting a value again wins again
        res = store.record_user_correction(tv[0], tv[1], author=edit.author.strip(), entity=entity,
                                           note=f"checklist edit {n + 1} of item {edit.item_id} at {at}")
        report.store_corrections.append({"itemId": edit.item_id, "topic": tv[0], "value": tv[1], "ok": res.ok,
                                         "reasons": list(getattr(res, "reasons", []) or [])})
        scope_changed |= res.ok and tv[0] in scope_topics

    if llm is None and mode != "offline" and (added or (scope_changed and memo is None)):
        llm = pl.make_llm(mode, max_usd)  # only stages with model calls need it; max_usd 0 keeps them cache-only
    log_before = len(llm.costs.records()) if llm is not None and hasattr(llm, "costs") else 0
    paths = {p.name: p for p in visit.photos}
    analyses, slot_results, inspect_report = prev.analyses, prev.slots, prev.inspect

    if added:
        classify = None
        if mode != "offline":
            from copilot.photos.vision import cascade_classifier, model_classifier
            classify = cascade_classifier(llm) if mode == "cascade" else model_classifier(llm)
        new_analyses = timer.stage("triage", lambda: triage.run(added, classify=classify, workers=workers),
                                   photos=len(added))
        analyses = [*prev.analyses, *new_analyses]
        triage.apply_to_context(store.context, analyses)
        report.new_photos = [a.file for a in new_analyses]
    else:
        new_analyses = []
        timer.stages.append({"stage": "triage", "status": "reused"})

    if added or scope_changed:
        def out_of_scope(item_id: str) -> str | None:
            claim = item_map.out_of_scope(store, item_id)
            return f"the customer declined it ({claim.topic})" if claim is not None else None
        from copilot.photos.panels import panel_checker
        check = slotmod.strong_checker(llm) if double_check and llm is not None and memo is None else None
        panel_check = panel_checker(llm) if llm is not None and memo is None else None
        slot_results, warnings = timer.stage("slots", lambda: slotmod.run(analyses, items, paths, check, out_of_scope,
                                                                          panel_check))
        timer.stages[-1].update({"warnings": warnings})
        if added and prev.inspect is not None and llm is not None:
            new_report = timer.stage("photo_facts", lambda: inspector.run(
                new_analyses, store, paths, llm, workers=workers, panel_check=panel_check,
                required_files=slotmod.required_files(slot_results)), photos=len(new_analyses))
            timer.stages[-1].update(new_report.summary())
            inspect_report = inspector.InspectReport(
                photos=[*prev.inspect.photos, *new_report.photos], skipped=[*prev.inspect.skipped, *new_report.skipped],
                inferred=[*prev.inspect.inferred, *new_report.inferred],
                unanswerable=[*prev.inspect.unanswerable, *new_report.unanswerable])
        else:
            timer.stages.append({"stage": "photo_facts", "status": "reused" if not added else "skipped",
                                 **({} if not added else {"note": "photo facts were off for this visit"})})
        if inspect_report is not None:
            slotmod.drop_unseen_registers(slot_results, inspect_report)
            slotmod.flag_unreadable_readings(slot_results, inspect_report)
    else:
        timer.stages += [{"stage": "slots", "status": "reused"}, {"stage": "photo_facts", "status": "reused"}]

    timer.stages.append({"stage": "transcript_facts", "status": "reused"})  # transcript facts stay in the copied store
    if memo is not None:
        # This is not a completed whole-visit transcript pass (earlier sources may still be unanalysed).
        timer.stages.append({"stage": "voice_note", "status": "done", "file": memo.file, "facts": len(memo.facts)})
    # 6 cross-check again: edits and new photo facts can start or settle a dispute (code only, no model call)
    cross = timer.stage("cross_check", lambda: crosscheck.run(store, timer.stages))
    timer.stages[-1].update(crosscheck.stage_info(cross))
    analysed = set(getattr(prev, "analysed", set()) or set())
    analysed |= pl.sources_analysed(timer.stages) & {"photo"}  # photos inspected in this rerun
    checked = pl.answer_and_check(visit, items, item_map, store, analyses, slot_results, timer, user_answers,
                                  analysed=analysed)
    by_file = slotmod.slots_by_file(checked.slots)
    for iid, why in checked.assembly.visibility.hidden.items():  # an edit on a hidden item is kept, not shown
        if iid in user_answers and iid in checked.assembly.items:
            u = user_answers[iid]
            hidden = checked.assembly.items[iid]
            hidden["history"] = [*u.get("history", []), {"status": u["status"], "value": u["value"],
                                                          "evidence": u["evidence"], "note": u.get("note"),
                                                          "replacedAt": None}]
            hidden["note"] = (hidden.get("note") or "") + " The planner's answer is kept and returns if the condition changes."
            report.hidden_edits.append({"itemId": iid, "reason": why})
    calls = llm.costs.records()[log_before:] if llm is not None and hasattr(llm, "costs") else []
    filled = {**prev.filled, "generatedAt": started.isoformat().replace("+00:00", "Z"),
              "items": checked.assembly.items, "flags": checked.flags, "followUps": checked.followups,
              "photos": [{**a.summary(), "slots": by_file.get(a.file, [])} for a in analyses],
              "stats": {"costUsd": round(prev.filled["stats"]["costUsd"] + sum(c.get("usd", 0.0) for c in calls), 4),
                        "durationS": round(prev.filled["stats"]["durationS"]
                                           + (datetime.now(UTC) - started).total_seconds(), 1),
                        "llmCalls": prev.filled["stats"]["llmCalls"] + len(calls)}}
    report.reran = [s["stage"] for s in timer.stages if s["status"] == "done"]
    report.reused = [s["stage"] for s in timer.stages if s["status"] == "reused"]
    _diff(prev.filled, filled, report)
    assembly = checked.assembly
    score_corrections(prev, user_answers, report, by_id, llm)  # before `run`, so its summary counts them
    run = {**prev.run, "startedAt": filled["generatedAt"], "refineOf": prev.run.get("startedAt"), "stages": timer.stages,
           "answeredItems": len(assembly.items), "photos": pl.photo_counts(analyses),
           "photoFacts": inspect_report.summary() if inspect_report else None,
           "crossCheck": cross,
           "grounding": checked.grounding.summary(),
           "checklist": {**assembly.summary(), "segmentProgress": assembly.progress,
                         "hiddenItems": assembly.visibility.hidden, "undecidedItems": assembly.visibility.undecided},
           "llm": {"calls": len(calls), "cacheHits": sum(bool(c.get("cacheHit")) for c in calls),
                   "newSpendUsd": round(sum(c.get("usd", 0.0) for c in calls), 4)},
           "refine": report.summary(), "contractErrors": pl.contract_errors(filled) + pl.fact_store_errors(store)}
    if llm is not None:  # this step's own model settings; without an LLM nothing was called and the base run's stand
        run.pop("modelNamesMissing", None)
        if missing := pl.missing_model_names(llm):
            run["modelNamesMissing"] = missing
    # the slugged id, like run_visit: the refine folder sits next to its pipeline runs and never leaves out_root
    run_dir = (out_root / pl.slug_visit_id(visit.visit_id) / (datetime.now().strftime("%Y%m%d-%H%M%S-%f") + "-refine")
               if out_root else None)
    if run_dir is not None:
        pl._save(run_dir, filled, run, slot_results, store, inspect_report, grounding=checked.grounding)
        (run_dir / "refine.json").write_text(json.dumps(report.dump(), indent=1, ensure_ascii=False), encoding="utf-8")
    out = pl.PipelineResult(filled, run, analyses, slot_results, store, run_dir, inspect_report, visit=visit,
                            items=items, item_map=item_map, user_answers=user_answers,
                            analysed=analysed)
    return out, report


def score_corrections(prev: Any, user_answers: dict[str, dict], report: RefineReport, by_id: dict[str, dict],
                      llm: Any = None) -> None:
    """Online evaluation P1: an `answer_corrected` score on the visit's Langfuse trace (run.json `trace.id`) for every
    item the planner edits for the first time. Code only; no-op without a traced visit."""
    from copilot.llm import Tracer

    scores = safe_scores(correction_scores, prev.filled["items"], set(prev.user_answers), user_answers,
                         [a["itemId"] for a in report.applied], by_id)
    report.corrections = [{"name": s.name, "value": s.value, "comment": s.comment, **s.metadata} for s in scores]
    trace_id = (prev.run.get("trace") or {}).get("id")
    if not scores or not trace_id:
        return
    tracer = getattr(llm, "tracer", None)
    if not isinstance(tracer, Tracer):
        tracer = Tracer(settings)
    for s in scores:
        tracer.score(trace_id, s.name, s.value, data_type=s.data_type, comment=s.comment, metadata=s.metadata)
    tracer.flush()


# ------------------------------------------------------------------------------------------------ CLI

def main(argv: list[str] | None = None) -> int:
    """Run a visit (cache only by default), then apply edits and photos. Demo of stage 10."""
    from copilot.pipeline import OUT_RUNS, VisitInput, run_visit

    ap = argparse.ArgumentParser(prog="python -m copilot.refine", description=main.__doc__)
    ap.add_argument("visit", type=Path, help="data/testcases/<id>/visit.json")
    ap.add_argument("--edits", type=Path, help='JSON list of {"itemId", "author", "value" | "status", "note"}')
    ap.add_argument("--photo", type=Path, action="append", default=[], help="a photo to add (repeatable)")
    ap.add_argument("--mode", choices=["offline", "model", "cascade"], default="cascade")
    ap.add_argument("--max-usd", type=max_usd_arg, default=0.0, help="new spend allowed; 0 = cached answers only")
    args = ap.parse_args(argv)
    edits = [Edit.from_dict(d) for d in json.loads(args.edits.read_text(encoding="utf-8"))] if args.edits else []
    first = run_visit(VisitInput.from_visit_json(args.visit), mode=args.mode, max_usd=args.max_usd, out_root=OUT_RUNS)
    new, report = refine(first, edits, args.photo, mode=args.mode, max_usd=args.max_usd, out_root=OUT_RUNS)
    print(json.dumps({"runDir": str(new.run_dir.relative_to(REPO_ROOT)) if new.run_dir else None, **report.summary(),
                      "rejected": report.rejected, "storeCorrections": report.store_corrections,
                      "flagsAdded": report.flags_added, "flagsRemoved": report.flags_removed,
                      "contractErrors": new.run["contractErrors"]}, indent=1, ensure_ascii=False))
    return 0 if not new.run["contractErrors"] else 1


if __name__ == "__main__":
    sys.exit(main())
