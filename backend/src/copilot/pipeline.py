"""Pipeline orchestration (task A3): run the stages of docs/ARCHITECTURE.md in order and save every intermediate
output under out/runs/<visit>/<timestamp>/.

Implemented today: 1 ingest (checklist, transcript, photos, Fact Store with the item-topic map built for THIS
checklist at runtime), 2 photo triage, 3 slot assignment, 4 photo facts (the inspector writes facts into the Fact
Store), 5 transcript facts, 7 item answering (Radio, Checkbox and Freetext answers from the Fact Store's claims,
copilot.answering), 8 grounding
(every answer and flag checked against this visit's sources, copilot.grounding) and 9 flag rules plus assembly (Image
items, photos, photo flags, flag rules from the Fact Store and follow-ups, copilot.flags.rules; then
copilot.checklist.engine applies the checklist's conditions, sets Signature items to needs_human, asks for required
items still missing and counts the required tasks per segment). An item whose sources this run did not analyse (no
transcript facts in a cache-only run) is left out of the FilledChecklist instead of being reported missing.
Stage 10 (planner edits, added photos) is copilot.refine: it reruns `answer_and_check` and only the stages that changed.

Use:
    from copilot.pipeline import VisitInput, run_visit
    result = run_visit(VisitInput.from_visit_json(path), mode="cascade", max_usd=0.30)

CLI (run from backend/):
    uv run python -m copilot.pipeline ../data/testcases/<id>/visit.json --mode cascade --max-usd 0.30
    uv run python -m copilot.pipeline --photos ../data/raw/images --transcript ../data/raw/transcripts/transcript-1.json
`--max-usd` defaults to 0: then only cached model answers are used and any new call is refused (the photo is
degraded, the run continues). Say the cost and ask before raising it (llm-calls skill).
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Literal

from copilot.answering import answer_items
from copilot.answering.slots_recheck import recheck_slots
from copilot.checklist import engine as checklist_engine
from copilot.config import REPO_ROOT, settings
from copilot.flags import rules as flag_rules
from copilot.fusion import FactStore, VisitContext, crosscheck
from copilot.fusion.mapping import build_item_topic_map, flatten_checklist
from copilot.grounding import GroundingReport
from copilot.grounding import verify as ground
from copilot.llm import BudgetExceeded, LLMConfigError, TranscriptionError
from copilot.photos import inspect as inspector
from copilot.photos import slots as slotmod
from copilot.photos import triage
from copilot.photos.models import PhotoAnalysis
from copilot.photos.panels import panel_checker
from copilot.transcript import analyst, voice_notes

PIPELINE_VERSION = "0.2.0"
OUT_RUNS = REPO_ROOT / "out" / "runs"
SCHEMA_PATH = REPO_ROOT / "contracts" / "filled_checklist.schema.json"
PHOTO_SUFFIXES = {".jpg", ".jpeg", ".png", ".webp"}
Mode = Literal["offline", "model", "cascade"]

# ------------------------------------------------------------------------------------------------ input

@dataclass
class VisitInput:
    visit_id: str
    checklist: dict
    photos: list[Path]
    transcript: Path | None = None
    voice_notes: dict[Path, Path] = field(default_factory=dict)
    """Audio file -> its speech-to-text JSON."""
    raw_voice_notes: list[Path] = field(default_factory=list)
    voice_languages: tuple[str, ...] = ()

    @classmethod
    def from_visit_json(cls, path: Path) -> VisitInput:
        """A test-case visit.json (data/testcases/<id>/visit.json); its paths are relative to the repo."""
        path = Path(path)
        v = json.loads(path.read_text(encoding="utf-8"))
        notes = {REPO_ROOT / n["audio"]: REPO_ROOT / n["transcript"] for n in v.get("voiceNotes", [])
                 if isinstance(n, dict) and n.get("audio") and n.get("transcript")}
        return cls(visit_id=v.get("visitId", path.parent.name),
                   checklist=json.loads((REPO_ROOT / v["checklist"]).read_text(encoding="utf-8")),
                   photos=[REPO_ROOT / p for p in v.get("photos", [])],
                   transcript=REPO_ROOT / v["transcript"] if v.get("transcript") else None, voice_notes=notes)

    @classmethod
    def from_paths(cls, visit_id: str, checklist: Path | None, photos: list[Path],
                   transcript: Path | None = None) -> VisitInput:
        """Photos may be files or folders (every image inside, sorted by name)."""
        files: list[Path] = []
        for p in map(Path, photos):
            files += sorted(f for f in p.iterdir() if f.suffix.lower() in PHOTO_SUFFIXES) if p.is_dir() else [p]
        data = {"type": "transcript-only", "blocks": []}
        if checklist is not None:
            data = json.loads(Path(checklist).read_text(encoding="utf-8"))
        return cls(visit_id=visit_id, checklist=data, photos=files, transcript=Path(transcript) if transcript else None)

    def problems(self) -> list[str]:
        out = [f"photo not found: {p}" for p in self.photos if not p.is_file()]
        names = [p.name for p in self.photos]
        out += [f"two photos share the file name {n}" for n in sorted({n for n in names if names.count(n) > 1})]
        if self.transcript and not self.transcript.is_file():
            out.append(f"transcript not found: {self.transcript}")
        for audio, sidecar in self.voice_notes.items():
            if not audio.is_file():
                out.append(f"voice note not found: {audio}")
            if not sidecar.is_file():
                out.append(f"voice note transcript not found: {sidecar}")
        out += [f"voice note not found: {path}" for path in self.raw_voice_notes if not path.is_file()]
        names = [p.name for p in [*self.voice_notes, *self.raw_voice_notes]]
        out += [f"two voice notes share the filename {n}" for n in sorted({n for n in names if names.count(n) > 1})]
        return out


# ------------------------------------------------------------------------------------------------ result

@dataclass
class PipelineResult:
    filled: dict[str, Any]
    run: dict[str, Any]
    analyses: list[PhotoAnalysis]
    slots: list[slotmod.SlotResult]
    store: FactStore
    run_dir: Path | None
    inspect: inspector.InspectReport | None = None
    visit: VisitInput | None = None
    items: list[dict] = field(default_factory=list)
    """The flattened checklist items (copilot.fusion.mapping.flatten_checklist)."""
    item_map: Any = None
    user_answers: dict[str, dict] = field(default_factory=dict)
    """Item id -> the planner's answer (stage 10, copilot.refine); it replaces the computed one on every rerun."""
    analysed: set[str] = field(default_factory=set)
    """Sources whose facts this run extracted ('photo', 'talk'): item answering leaves out items only they could answer."""


class _Timer:
    def __init__(self) -> None:
        self.stages: list[dict[str, Any]] = []

    def stage(self, name: str, fn: Callable[[], Any], **info: Any) -> Any:
        t0 = time.perf_counter()
        out = fn()
        self.stages.append({"stage": name, "status": "done", "durationS": round(time.perf_counter() - t0, 2), **info})
        return out


def _ingest_recordings(visit: VisitInput, ctx: VisitContext, llm: Any, run_dir: Path | None,
                       *, cache_only: bool) -> list[dict]:
    """Raw recordings and supplied sidecars become the same source in VisitContext."""
    results = []
    for audio in visit.raw_voice_notes:
        row = {"file": audio.name, "audioPath": str(audio.resolve())}
        results.append(row)
        if llm is None:
            row.update(status="skipped", reason="offline mode")
            continue
        try:
            transcript = voice_notes.transcribe_voice_note(audio, llm=llm, languages=visit.voice_languages,
                                                            cache_only=cache_only)
        except (OSError, BudgetExceeded, LLMConfigError, TranscriptionError) as exc:
            row.update(status="failed", reason=str(exc))
            continue
        if run_dir is not None:
            sidecar = Path("voice_notes") / f"{audio.name}.json"
            (run_dir / sidecar).parent.mkdir(parents=True, exist_ok=True)
            (run_dir / sidecar).write_text(transcript.model_dump_json(by_alias=True, exclude_none=True, indent=2) + "\n",
                                          encoding="utf-8")
            row["sidecar"] = sidecar.as_posix()
        ctx.add_voice_note(audio.name, transcript.model_dump(by_alias=True, exclude_none=True))
        row["status"] = "ready"
    return results


# ------------------------------------------------------------------------------------------------ run

def make_llm(mode: Mode, max_usd: float | None) -> Any:
    """The LLM client from .env, with the machine budget lowered to what is already spent + `max_usd` when given."""
    if mode == "offline":
        return None
    from copilot.llm import LLM, CostLog

    cfg = settings
    if max_usd is not None:
        spent = CostLog(cfg.copilot_cache_dir / "cost_log.jsonl").total_usd()
        cfg = cfg.model_copy(update={"copilot_machine_budget_usd": min(cfg.copilot_machine_budget_usd,
                                                                       spent + max_usd)})
    return LLM(cfg)


@dataclass
class Checked:
    answers: list[dict]
    flags: list[dict]
    followups: list[dict]
    grounding: GroundingReport
    assembly: checklist_engine.Assembly
    slots: list[slotmod.SlotResult]
    """The slot results with the planner's photos applied (the input list itself is not changed)."""


def apply_planner_photos(slot_results: list[slotmod.SlotResult],
                         user_answers: dict[str, dict]) -> list[slotmod.SlotResult]:
    """A copy of the slot results where every photo slot the planner set (a filled Image user answer names it in
    `value.slots`) holds exactly the planner's files, confirmed. Slots the planner did not touch keep the pipeline's
    photos, so status, flags and follow-ups stay per slot."""
    import copy

    planner = {iid: a["value"]["slots"] for iid, a in user_answers.items()
               if a.get("type") == "Image" and a.get("status") == "filled" and (a.get("value") or {}).get("slots")}
    if not planner:
        return slot_results
    out = copy.deepcopy(slot_results)
    for r in out:
        files = planner.get(r.slot.item_id, {}).get(r.slot.part_id)
        if files is None:
            continue
        r.placements = [slotmod.Placement(f, "set by the planner", primary=True, usable="good",
                                          confirmed_by="strong_check") for f in files]
        r.unusable, r.doubts, r.evidence = [], [], []
        r.notes = ["Set by the planner."] if files else ["Emptied by the planner."]
        slotmod._set_status(r)
    return out


def answer_and_check(visit: VisitInput, items: list[dict], item_map: Any, store: FactStore,
                     analyses: list[PhotoAnalysis], slot_results: list[slotmod.SlotResult], timer: _Timer,
                     user_answers: dict[str, dict] | None = None, analysed: set[str] | None = None) -> Checked:
    """Stages 7-9 on what the earlier stages produced: Image answers (a required photo slot for a system the facts say
    is not there becomes a suggested not_applicable, copilot.answering.slots_recheck), Radio/Checkbox/Freetext answers from the Fact
    Store (copilot.answering; `analysed` = sources whose facts were extracted), photo flags, flag rules, the planner's answers
    (they replace computed ones; photo flags and follow-ups about an item the planner answered are dropped),
    grounding, assembly. Code only, no model calls: Refine (stage 10) reruns it after every edit."""
    user_answers = user_answers or {}
    # 7 slot re-check: a required photo slot for a system the facts say the house does not have becomes a suggested
    # not_applicable (on a copy; the planner's photos below still win)
    rechecked = recheck_slots(slot_results, store)
    slot_results = apply_planner_photos(rechecked.results, user_answers)
    still_na = {r.slot.item_id for r in slot_results if r.status == "not_applicable"}
    answers = slotmod.image_answers(slot_results, items)
    flags, followups = slotmod.flags_and_followups(slot_results)
    followups += [q for q in rechecked.followups if set(q["itemIds"]) <= still_na]
    # 7 item answering: Radio, Checkbox and Freetext items from the Fact Store's claims, with evidence
    answered = timer.stage("item_answering", lambda: answer_items(items, item_map, store, analysed))
    timer.stages[-1].update({**answered.report.summary(), "slotsNotApplicable": len(rechecked.not_applicable)})
    answers += answered.answers
    followups += answered.followups
    flagged = {e["file"] for f in flags for e in f.get("evidence", []) if e.get("file")}
    flags += triage.photo_flags(analyses, flagged)
    # 9 flag rules: planner warnings and follow-ups from the Fact Store's claims (photo and transcript facts)
    rule_flags, rule_followups = timer.stage("flag_rules", lambda: flag_rules.run(store, item_map, slotmod.items_by_file(slot_results)))
    timer.stages[-1].update({"flags": len(rule_flags), "followUps": len(rule_followups)})
    if user_answers:
        # Image answers the planner filled are recomputed from the slots above (per-slot flags stay right) and carry
        # the planner's evidence and history; every other planner answer replaces the computed one
        photo_set = {iid for iid, a in user_answers.items() if a.get("type") == "Image" and a.get("status") == "filled"}
        replaced = set(user_answers) - photo_set
        def settled(entry: dict) -> bool:
            ids = entry.get("itemIds") or []
            return bool(ids) and all(i in replaced for i in ids)
        flags = [f for f in flags if not settled(f)]  # photo flags only: rule flags come from the (corrected) store
        followups = [q for q in followups + rule_followups if not settled(q)]
        merged = []
        for a in answers:
            u = user_answers.get(a["itemId"])
            if a["itemId"] in replaced:
                continue
            if u is not None:
                files = {e.get("file") for e in u["evidence"] if e.get("type") == "photo"}
                a = {**a, "evidence": u["evidence"] + [e for e in a.get("evidence", []) if e.get("file") not in files],
                     "confidence": 1.0 if a["status"] == "filled" else a.get("confidence"),
                     "note": " ".join(n for n in (u.get("note"), a.get("note")) if n), "history": u.get("history", [])}
            merged.append(a)
        answers = merged + [user_answers[i] for i in replaced]
    else:
        followups += rule_followups
    flags += rule_flags
    # 8 grounding: every answer and flag is checked against this visit's sources before anyone sees it
    answers, flags, grounding = timer.stage("grounding", lambda: ground(answers, items, store.context, flags))
    timer.stages[-1].update(grounding.summary())
    # 9 assembly: conditions (hidden items -> not_applicable), Signature items, follow-ups for required items still
    # missing, required-task progress per segment
    assembly = timer.stage("assembly", lambda: checklist_engine.assemble(visit.checklist, answers, flags, followups))
    timer.stages[-1].update(assembly.summary())
    return Checked(answers, assembly.flags, assembly.followups, grounding, assembly, slot_results)


def run_visit(visit: VisitInput, *, mode: Mode = "cascade", double_check: bool = True, inspect: bool = True,
              llm: Any = None, max_usd: float | None = None, out_root: Path | None = OUT_RUNS,
              workers: int = 4) -> PipelineResult:
    """Run every implemented stage on one visit. `llm` is injected in tests; otherwise one is made from .env, with
    the machine budget lowered to what is already spent + `max_usd` when given."""
    problems = visit.problems()
    if problems:
        raise ValueError("visit input is not usable: " + "; ".join(problems))
    started = datetime.now(UTC)
    timer = _Timer()

    if mode != "offline" and llm is None:
        llm = make_llm(mode, max_usd)
    log_before = len(llm.costs.records()) if llm is not None and hasattr(llm, "costs") else 0
    run_dir = out_root / visit.visit_id / datetime.now().strftime("%Y%m%d-%H%M%S-%f") if out_root is not None else None

    # 1 ingest: the item-topic map (and its product scopes) is built for this checklist, never read from the example
    def ingest():
        items = flatten_checklist(visit.checklist)
        item_map, report = build_item_topic_map(items)
        ctx = VisitContext.from_files(visit.transcript, visit.photos, visit_id=visit.visit_id,
                                      voice_notes=visit.voice_notes or None)
        recordings = _ingest_recordings(visit, ctx, None if mode == "offline" else llm, run_dir, cache_only=max_usd == 0)
        return items, item_map, report, FactStore(ctx, required_topics=item_map.required_topics(items)), recordings

    items, item_map, map_report, store, recordings = timer.stage(
        "ingest", ingest, photos=len(visit.photos), transcript=visit.transcript.name if visit.transcript else None,
    )

    # 5 transcript facts: before photo slots, because the product scope (a declined heat pump or PV system) comes
    # only from talk and decides which photo slots are not applicable in stage 3. Needs only the Fact Store.
    talk = None
    if mode == "offline" or not (store.context.segments or store.context.voice_notes):
        timer.stages.append({"stage": "transcript_facts", "status": "skipped",
                             "note": "offline mode" if mode == "offline" else "no transcript sources"})
    else:
        talk = timer.stage("transcript_facts", lambda: analyst.run(store, llm, cache_only=max_usd == 0))
        timer.stages[-1].update(talk.summary())
        if talk.errors:
            timer.stages[-1]["status"] = "partial" if talk.completed_windows else "skipped"

    # 2 triage
    def classifier():
        if mode == "offline":
            return None
        from copilot.photos.vision import cascade_classifier, model_classifier
        return cascade_classifier(llm) if mode == "cascade" else model_classifier(llm)

    analyses = timer.stage("triage", lambda: triage.run(visit.photos, classify=classifier(), workers=workers,
                                                         run_dir=run_dir), mode=mode)
    triage.apply_to_context(store.context, analyses)

    # 3 slot assignment (+ strong-model double-check); declined products make their photo slots not applicable
    def out_of_scope(item_id: str) -> str | None:
        claim = item_map.out_of_scope(store, item_id)
        return f"the customer declined it ({claim.topic})" if claim is not None else None

    check = slotmod.strong_checker(llm) if double_check and mode != "offline" else None
    # PV or solar thermal is decided by code from visible cues (copilot.photos.panels); reused by the inspector
    panel_check = panel_checker(llm) if mode != "offline" else None
    slot_results, slot_warnings = timer.stage(
        "slots", lambda: slotmod.run(analyses, items, {p.name: p for p in visit.photos}, check, out_of_scope,
                                     panel_check), doubleCheck=check is not None, panelCheck=panel_check is not None)

    # 4 photo facts: the strong model reads only the topics of each photo's categories; digits get a second read
    paths = {p.name: p for p in visit.photos}
    if inspect and mode != "offline":
        report = timer.stage("photo_facts", lambda: inspector.run(
            analyses, store, paths, llm, workers=workers, panel_check=panel_check,
            required_files=slotmod.required_files(slot_results)))
        timer.stages[-1].update(report.summary())
        slotmod.drop_unseen_registers(slot_results, report)  # a meter photo without a seen 2.8.0 register leaves that slot
    else:
        report = None
        timer.stages.append({"stage": "photo_facts", "status": "skipped",
                             "note": "offline mode" if mode == "offline" else "inspect=False"})

    # 6 cross-check: photo vs. talk once both extractors wrote their facts (the rules live in the resolver)
    cross = timer.stage("cross_check", lambda: crosscheck.run(store, timer.stages))
    timer.stages[-1].update(crosscheck.stage_info(cross))
    analysed = sources_analysed(timer.stages)
    checked = answer_and_check(visit, items, item_map, store, analyses, slot_results, timer, analysed=analysed)
    assembly, grounding, flags, followups = checked.assembly, checked.grounding, checked.flags, checked.followups
    by_file = slotmod.slots_by_file(slot_results)
    calls = llm.costs.records()[log_before:] if llm is not None and hasattr(llm, "costs") else []
    filled = {
        "visitId": visit.visit_id, "checklistType": visit.checklist.get("type", ""),
        "pipelineVersion": PIPELINE_VERSION, "generatedAt": started.isoformat().replace("+00:00", "Z"),
        "items": assembly.items, "flags": flags, "followUps": followups,
        "photos": [{**a.summary(), "slots": by_file.get(a.file, [])} for a in analyses],
        "stats": {"costUsd": round(sum(c.get("usd", 0.0) for c in calls), 4),
                  "durationS": round((datetime.now(UTC) - started).total_seconds(), 1), "llmCalls": len(calls)},
    }
    run = {
        "visitId": visit.visit_id, "pipelineVersion": PIPELINE_VERSION, "startedAt": filled["generatedAt"],
        "mode": mode, "doubleCheck": check is not None, "maxUsd": max_usd, "stages": timer.stages,
        "warnings": (slot_warnings + [f"item-topic map: {p}" for p in map_report.problems]
                     + [f"Voice note {r['file']}: {r['reason']}" for r in recordings if r["status"] != "ready"]
                     + (["Transcript analysis was incomplete; see transcript_analysis.json."] if talk and talk.errors else [])),
        "voiceNotes": recordings,
        "itemTopicMap": map_report.lines()[0],
        "answeredItems": len(assembly.items), "checklistItems": sum(i["type"] not in ("Title", "Description") for i in items),
        "photos": photo_counts(analyses),
        "photoFacts": report.summary() if report else None,
        "crossCheck": cross,
        "grounding": grounding.summary(),
        "checklist": {**assembly.summary(), "segmentProgress": assembly.progress,
                      "hiddenItems": assembly.visibility.hidden, "undecidedItems": assembly.visibility.undecided},
        "llm": {"calls": len(calls), "cacheHits": sum(bool(c.get("cacheHit")) for c in calls),
                "newSpendUsd": filled["stats"]["costUsd"]},
        "contractErrors": contract_errors(filled),
    }
    if run_dir is not None:
        _save(run_dir, filled, run, slot_results, store, report, talk, grounding)
    return PipelineResult(filled, run, analyses, slot_results, store, run_dir, report, visit=visit, items=items,
                          item_map=item_map, analysed=analysed)


def sources_analysed(stages: list[dict]) -> set[str]:
    """'photo' when stage 4 inspected at least one photo, 'talk' when stage 5 completed at least one window."""
    status = {s["stage"]: s["status"] for s in stages}
    photos = any(s["stage"] == "photo_facts" and s["status"] == "done" and s.get("inspected", 0) > 0 for s in stages)
    out = {"photo"} if photos else set()
    return out | ({"talk"} if status.get("transcript_facts") in ("done", "partial") else set())


def _count(analyses: list[PhotoAnalysis], usable: str) -> int:
    return sum(a.quality.usable == usable for a in analyses)


def photo_counts(analyses: list[PhotoAnalysis]) -> dict[str, Any]:
    return {"total": len(analyses), "good": _count(analyses, "good"), "degraded": _count(analyses, "degraded"),
            "unusable": _count(analyses, "unusable"),
            "escalated": sum(bool(a.triaged_by.escalations) for a in analyses),
            "needsHuman": [a.file for a in analyses if a.triaged_by.needs_human],
            "modelFailed": [a.file for a in analyses if any("triage model failed" in n for n in a.quality.notes)]}


def contract_errors(filled: dict) -> list[str]:
    """Validation errors of the FilledChecklist against contracts/filled_checklist.schema.json (empty = valid)."""
    import jsonschema

    schema = json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))
    validator = jsonschema.Draft202012Validator(schema)
    return [f"{'/'.join(map(str, e.absolute_path))}: {e.message}"[:300] for e in validator.iter_errors(filled)]


def slot_dump(results: list[slotmod.SlotResult]) -> list[dict]:
    return [{"partId": r.slot.part_id, "itemId": r.slot.item_id, "slot": r.slot.label, "required": r.slot.required,
             "status": r.status, "checked": r.checked, "notes": r.notes,
             "unusable": [{"file": f, "problems": why} for f, why in r.unusable],
             "placements": [{"file": p.file, "reason": p.reason, "primary": p.primary, "usable": p.usable,
                             "confirmedBy": p.confirmed_by, "retake": p.retake} for p in r.placements]}
            for r in results]


def _save(run_dir: Path, filled: dict, run: dict, results: list[slotmod.SlotResult], store: FactStore,
          report: inspector.InspectReport | None = None, talk: analyst.TranscriptReport | None = None,
          grounding: GroundingReport | None = None) -> None:
    run_dir.mkdir(parents=True, exist_ok=True)
    def write(name: str, data: Any) -> None:
        (run_dir / name).write_text(json.dumps(data, indent=1, ensure_ascii=False), encoding="utf-8")
    write("slots.json", slot_dump(results))
    if report is not None:
        write("inspect.json", report.dump())
    if talk is not None:
        write("transcript_analysis.json", talk.dump())
    if grounding is not None:
        write("grounding.json", grounding.dump())
    write("fact_store.json", store.snapshot())
    write("filled_checklist.json", filled)
    write("run.json", run)


# ------------------------------------------------------------------------------------------------ CLI

def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Run the pipeline on one visit (see module docstring).")
    ap.add_argument("visit", nargs="?", type=Path, help="visit.json of a test case")
    ap.add_argument("--photos", nargs="*", type=Path, help="photo files or folders (instead of visit.json)")
    ap.add_argument("--transcript", type=Path)
    ap.add_argument("--voice-note", type=Path, action="append", default=[], help="recording to transcribe (repeatable)")
    ap.add_argument("--language", action="append", default=[], help="optional voice language hint (repeatable)")
    ap.add_argument("--checklist", type=Path, help="checklist JSON; optional for a transcript-only run")
    ap.add_argument("--visit-id", default="adhoc")
    ap.add_argument("--mode", choices=["offline", "model", "cascade"], default="cascade")
    ap.add_argument("--no-double-check", action="store_true")
    ap.add_argument("--no-inspect", action="store_true", help="skip stage 4 (photo facts, strong model)")
    ap.add_argument("--max-usd", type=float, default=0.0, help="new spend allowed; 0 = cached answers only")
    args = ap.parse_args(argv)
    if args.visit:
        if args.photos or args.transcript or args.checklist:
            ap.error("a visit manifest already specifies photos, transcript, and checklist")
        visit = VisitInput.from_visit_json(args.visit)
    elif args.photos or args.transcript or args.voice_note:
        checklist = args.checklist
        if checklist is None and args.photos:
            checklist = REPO_ROOT / "data" / "raw" / "checklist" / "checklist.example.en.json"
        visit = VisitInput.from_paths(args.visit_id, checklist, args.photos or [], args.transcript)
    else:
        ap.error("give a visit.json, --photos, --transcript, or --voice-note")
    visit.raw_voice_notes = args.voice_note
    visit.voice_languages = tuple(args.language)
    res = run_visit(visit, mode=args.mode, double_check=not args.no_double_check, inspect=not args.no_inspect,
                    max_usd=args.max_usd)
    r = res.run
    print(json.dumps({k: r[k] for k in ("visitId", "mode", "answeredItems", "checklistItems", "photos",
                                          "photoFacts", "voiceNotes", "llm", "contractErrors")}, indent=1))
    print(f"flags: {len(res.filled['flags'])}, follow-ups: {len(res.filled['followUps'])}")
    print(f"saved: {res.run_dir}")
    incomplete = args.voice_note and (any(row["status"] != "ready" for row in r["voiceNotes"])
                                      or any(stage["stage"] == "transcript_facts" and stage["status"] != "done"
                                             for stage in r["stages"]))
    return 1 if r["contractErrors"] or incomplete else 0


if __name__ == "__main__":
    sys.exit(main())
