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
from copilot.config import REPO_ROOT, lowered, settings
from copilot.flags import rules as flag_rules
from copilot.fusion import FactStore, VisitContext, crosscheck
from copilot.grounding import GroundingReport
from copilot.grounding import verify as ground
from copilot.ingest import PHOTO_SUFFIXES, VisitInput, create_store, slug_visit_id  # noqa: F401  re-exported
from copilot.llm import BudgetExceeded, LLMConfigError, Tracer, TranscriptionError, check_max_usd, max_usd_arg
from copilot.photos import inspect as inspector
from copilot.photos import slots as slotmod
from copilot.photos import triage
from copilot.photos.models import PhotoAnalysis
from copilot.photos.panels import panel_checker
from copilot.scores import safe_scores, visit_scores
from copilot.transcript import analyst, personal, voice_notes

PIPELINE_VERSION = "0.2.0"
OUT_RUNS = REPO_ROOT / "out" / "runs"
SCHEMA_PATH = REPO_ROOT / "contracts" / "filled_checklist.schema.json"
FACT_STORE_SCHEMA_PATH = REPO_ROOT / "contracts" / "fact_store.schema.json"
Mode = Literal["offline", "model", "cascade"]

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
    """Times each stage for run.json; with a tracer, each stage is also a Langfuse span, so the model calls a stage
    makes are nested under it in the visit's trace."""

    def __init__(self, tracer: Tracer | None = None) -> None:
        self.stages: list[dict[str, Any]] = []
        self.tracer = tracer

    def stage(self, name: str, fn: Callable[[], Any], **info: Any) -> Any:
        t0 = time.perf_counter()
        if self.tracer is None:
            out = fn()
        else:
            with self.tracer.span(name, metadata=info or None):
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
    """The LLM client from .env, with the machine budget lowered to what is already spent + `max_usd` when given.
    A NaN, infinite or negative `max_usd` raises ValueError (callers in code: API, eval, refine)."""
    if max_usd is not None:
        check_max_usd(max_usd)
    if mode == "offline":
        return None
    from copilot.llm import LLM, CostLog

    cfg = settings
    if max_usd is not None:
        spent = CostLog(cfg.copilot_cache_dir / "cost_log.jsonl").total_usd()
        cfg = cfg.model_copy(update={"copilot_machine_budget_usd": lowered(cfg.copilot_machine_budget_usd,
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


def apply_planner_photos(slot_results: list[slotmod.SlotResult], user_answers: dict[str, dict],
                         items: list[dict] | None = None) -> list[slotmod.SlotResult]:
    """A copy of the slot results where every photo slot the planner set (a filled Image user answer names it in
    `value.slots`) holds exactly the planner's files, confirmed. Slots the planner did not touch keep the pipeline's
    photos, so status, flags and follow-ups stay per slot. A part with no slot (no category map entry, another
    checklist's wording) gets one from `items` when the planner sets it, so the planner's photos are never lost."""
    import copy

    planner = {iid: a["value"]["slots"] for iid, a in user_answers.items()
               if a.get("type") == "Image" and a.get("status") == "filled" and (a.get("value") or {}).get("slots")}
    if not planner:
        return slot_results
    out = copy.deepcopy(slot_results)
    known = {(r.slot.item_id, r.slot.part_id) for r in out}
    for item in items or []:
        for part in item.get("parts") or [] if item["id"] in planner else []:
            if (item["id"], part["id"]) not in known and part["id"] in planner[item["id"]]:
                out.append(slotmod.SlotResult(slotmod.Slot(
                    part_id=part["id"], item_id=item["id"], path=item.get("path", ""), item_title=item.get("title", ""),
                    item_description="", part_title=part.get("title") or "", part_description="", categories=(),
                    required=bool(part.get("required")), max_attachments=int(part.get("maxAttachments") or 10),
                    verify=None, note=None)))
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
    """Stages 7-9 on what the earlier stages produced: Image answers (a required photo slot for a system someone said
    is not there becomes not_applicable, copilot.answering.slots_recheck), Radio/Checkbox/Freetext answers from the Fact
    Store (copilot.answering; `analysed` = sources whose facts were extracted), photo flags, flag rules, the planner's answers
    (they replace computed ones; flags and follow-ups about items the planner answered are dropped),
    grounding, assembly. Code only, no model calls: Refine (stage 10) reruns it after every edit."""
    user_answers = user_answers or {}
    # 7 slot re-check: a required photo slot for a system someone said the house does not have becomes
    # not_applicable (on a copy; the planner's photos below still win). Photos that saw nothing never do.
    rechecked = recheck_slots(slot_results, store)
    slot_results = apply_planner_photos(rechecked.results, user_answers, items)
    answers = slotmod.image_answers(slot_results, items)
    flags, followups = slotmod.flags_and_followups(slot_results)
    # 7 item answering: Radio, Checkbox and Freetext items from the Fact Store's claims, with evidence
    answered = timer.stage("item_answering", lambda: answer_items(items, item_map, store, analysed))
    timer.stages[-1].update({**answered.report.summary(), "slotsNotApplicable": len(rechecked.not_applicable)})
    answers += answered.answers
    followups += answered.followups
    flagged = {e["file"] for f in flags for e in f.get("evidence", []) if e.get("file")}
    flags += triage.photo_flags(analyses, flagged)
    # Image answers the planner filled are recomputed from the slots (per-slot flags stay right) and carry the
    # planner's evidence and history; every other planner answer replaces the computed one
    photo_set = {iid for iid, a in user_answers.items() if a.get("type") == "Image" and a.get("status") == "filled"}
    replaced = set(user_answers) - photo_set
    # 9 flag rules: planner warnings and follow-ups from the Fact Store's claims (photo and transcript facts); a
    # warning the planner's answer contradicts is settled, also where the edit could not reach the store
    rule_flags, rule_followups = timer.stage("flag_rules", lambda: flag_rules.run(
        store, item_map, slotmod.items_by_file(slot_results), planner_answers={i: user_answers[i] for i in replaced}))
    timer.stages[-1].update({"flags": len(rule_flags), "followUps": len(rule_followups)})
    if user_answers:
        def settled(entry: dict) -> bool:
            ids = entry.get("itemIds") or []
            return bool(ids) and all(i in replaced for i in ids)
        flags = [f for f in flags if not settled(f)]  # photo flags; rule flags are settled in flag_rules.run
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
    # after assembly: entries for hidden items are gone, so a merged entry never names a not_applicable item
    assembly.flags[:] = merge_same_text(assembly.flags, "text")
    assembly.followups[:] = dedupe_followups(assembly.followups)
    timer.stages[-1].update(assembly.summary())
    return Checked(answers, assembly.flags, assembly.followups, grounding, assembly, slot_results)


def run_visit(visit: VisitInput, *, mode: Mode = "cascade", double_check: bool = True, inspect: bool = True,
              llm: Any = None, max_usd: float | None = None, out_root: Path | None = OUT_RUNS,
              workers: int = 4) -> PipelineResult:
    """Run every implemented stage on one visit. `llm` is injected in tests; otherwise one is made from .env, with
    the machine budget lowered to what is already spent + `max_usd` when given.

    With Langfuse keys in .env the visit is one trace (session = visit id): a span per stage, every model call a
    generation inside its stage, and a short summary of the result as the trace output (copilot.llm.tracing)."""
    if max_usd is not None:
        check_max_usd(max_usd)  # also with an injected llm: `max_usd == 0` decides cache-only stages
    problems = visit.problems()
    if problems:
        raise ValueError("visit input is not usable: " + "; ".join(problems))
    if mode != "offline" and llm is None:
        llm = make_llm(mode, max_usd)
    tracer = getattr(llm, "tracer", None)
    args = {"mode": mode, "double_check": double_check, "inspect": inspect, "llm": llm, "max_usd": max_usd,
            "out_root": out_root, "workers": workers}
    if not isinstance(tracer, Tracer) or not tracer.enabled:
        return _run_visit(visit, **args)
    try:
        with tracer.run("site-visit", session_id=visit.visit_id, tags=[f"mode:{mode}"], input=trace_input(visit),
                        metadata={"pipelineVersion": PIPELINE_VERSION,
                                  "checklistType": visit.checklist.get("type", "")}) as trace:
            ref = tracer.trace_ref()
            result = _run_visit(visit, **args, tracer=tracer, trace_ref=ref)
            trace.update(output=trace_output(result))
            for s in safe_scores(visit_scores, result.run, result.filled):  # online evaluation (copilot.scores)
                # Contract error messages can echo answer values (quotes); COPILOT_TRACE_TEXT=0 keeps only the count.
                comment = s.comment if tracer.cfg.copilot_trace_text or s.name != "contract_errors" else None
                tracer.score(ref and ref["id"], s.name, s.value, data_type=s.data_type, comment=comment,
                             metadata=s.metadata)
    finally:
        tracer.flush()  # also after a crash, so the ERROR trace arrives; short CLI runs exit right after
    return result


def trace_input(visit: VisitInput) -> dict[str, Any]:
    """What the visit trace shows as input: counts and file names only, not the transcript text."""
    return {"visitId": visit.visit_id, "photos": len(visit.photos),
            "transcript": visit.transcript.name if visit.transcript else None,
            "voiceNotes": len(visit.raw_voice_notes), "checklistType": visit.checklist.get("type", "")}


def trace_output(result: PipelineResult) -> dict[str, Any]:
    """What the visit trace shows as output: how the checklist came out, not the answers themselves."""
    r, filled = result.run, result.filled
    statuses: dict[str, int] = {}
    for answer in filled["items"].values():
        statuses[answer.get("status", "?")] = statuses.get(answer.get("status", "?"), 0) + 1
    return {"answeredItems": r["answeredItems"], "checklistItems": r["checklistItems"], "statuses": statuses,
            "flags": len(filled["flags"]), "followUps": len(filled["followUps"]), "grounding": r["grounding"],
            "contractErrors": len(r["contractErrors"]), "warnings": len(r["warnings"]), "llm": r["llm"],
            "runDir": result.run_dir.name if result.run_dir else None}


def _run_visit(visit: VisitInput, *, mode: Mode, double_check: bool, inspect: bool, llm: Any,
               max_usd: float | None, out_root: Path | None, workers: int,
               tracer: Tracer | None = None, trace_ref: dict[str, str] | None = None) -> PipelineResult:
    started = datetime.now(UTC)
    timer = _Timer(tracer)

    log_before = len(llm.costs.records()) if llm is not None and hasattr(llm, "costs") else 0
    # the folder name is the slugged id, so the run folder always stays inside out_root
    run_dir = (out_root / slug_visit_id(visit.visit_id) / datetime.now().strftime("%Y%m%d-%H%M%S-%f")
               if out_root is not None else None)

    # 1 ingest: the item-topic map (and its product scopes) is built for this checklist, never read from the example
    def ingest():
        ing = create_store(visit)  # copilot.ingest.store
        recordings = _ingest_recordings(visit, ing.store.context, None if mode == "offline" else llm, run_dir,
                                        cache_only=max_usd == 0)
        return ing.items, ing.item_map, ing.map_report, ing.store, recordings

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
        # 5b the date of birth, read by code (the model never sees personal-data topics); needs the speaker roles
        timer.stages[-1]["personalData"] = personal.run(store).summary()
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
        slotmod.flag_unreadable_readings(slot_results, report)  # 1.8.0 photos nobody can read are asked again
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
        "warnings": (visit.warnings + slot_warnings + [f"item-topic map: {p}" for p in map_report.problems]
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
        "contractErrors": contract_errors(filled) + fact_store_errors(store),
        **({"modelNamesMissing": missing} if (missing := missing_model_names(llm)) else {}),
        **({"trace": trace_ref} if trace_ref else {}),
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


MODEL_NAME_SETTINGS = {"COPILOT_VISION_MODEL": "copilot_vision_model", "COPILOT_TEXT_MODEL": "copilot_text_model",
                       "COPILOT_STT_MODEL": "copilot_stt_model"}


def missing_model_names(llm: Any) -> list[str]:
    """The model-name settings that are empty for this run's LLM. Without one, every call of that kind fails before the
    cache is read (the cache key contains the model name), whatever maxUsd is: cost_safety names them as the cause."""
    cfg = getattr(llm, "cfg", None)
    if cfg is None:
        return []
    return [env for env, attr in MODEL_NAME_SETTINGS.items() if hasattr(cfg, attr) and not getattr(cfg, attr)]


def photo_counts(analyses: list[PhotoAnalysis]) -> dict[str, Any]:
    return {"total": len(analyses), "good": _count(analyses, "good"), "degraded": _count(analyses, "degraded"),
            "unusable": _count(analyses, "unusable"),
            "escalated": sum(bool(a.triaged_by.escalations) for a in analyses),
            "needsHuman": [a.file for a in analyses if a.triaged_by.needs_human],
            "modelFailed": [a.file for a in analyses if any("triage model failed" in n for n in a.quality.notes)]}


def _schema_errors(data: Any, schema_path: Path) -> list[str]:
    import jsonschema

    schema = json.loads(schema_path.read_text(encoding="utf-8"))
    validator = jsonschema.Draft202012Validator(schema)
    return [f"{'/'.join(map(str, e.absolute_path))}: {e.message}"[:300] for e in validator.iter_errors(data)]


def contract_errors(filled: dict) -> list[str]:
    """Validation errors of the FilledChecklist against contracts/filled_checklist.schema.json (empty = valid)."""
    return _schema_errors(filled, SCHEMA_PATH)


def fact_store_errors(store: FactStore) -> list[str]:
    """Validation errors of the store snapshot (fact_store.json) against contracts/fact_store.schema.json, each
    prefixed "fact_store: ", for run.json `contractErrors`. Never raises: a failing check is reported as an error."""
    try:
        return [f"fact_store: {e}"[:300] for e in _schema_errors(store.snapshot(), FACT_STORE_SCHEMA_PATH)]
    except Exception as exc:  # noqa: BLE001 - the check must never crash a run
        return [f"fact_store: snapshot could not be validated ({type(exc).__name__}: {exc})"[:300]]


def merge_same_text(entries: list[dict], key: str) -> list[dict]:
    """One entry per exact text: two items with the same title (c-002's two "Photo of meter 1.8.0" items) give one
    flag or question that names both items, not the same line twice. Order, ids and the first entry's other fields
    stay; item ids and evidence are joined."""
    out: dict[str, dict] = {}
    for e in entries:
        first = out.get(e.get(key) or "")
        if first is None or not e.get(key):
            out[e.get(key) or f"\0{len(out)}"] = e
            continue
        first["itemIds"] = list(dict.fromkeys([*(first.get("itemIds") or []), *(e.get("itemIds") or [])]))
        if "evidence" in first:
            first["evidence"] = first["evidence"] + [x for x in e.get("evidence") or [] if x not in first["evidence"]]
    return list(out.values())


GENERIC_CONFIRM_TAILS = tuple(t.split("{label}", 1)[1] for t in flag_rules.QUESTION_WORDING.values()
                              if t.startswith("Please confirm the {label}"))
"""The Fact Store's generic wordings ("...: the evidence is weak ..."): dropped when the same item already has a
"Please confirm the <label>:" question, which names the unsure value."""


def dedupe_followups(followups: list[dict]) -> list[dict]:
    """Same question text once; and the Fact Store's generic "Please confirm the <label>: the evidence is weak"
    is dropped when an earlier question already asks to confirm that label on the same items (c-002 asked for the
    build year twice). Specific questions are all kept: an item about two meters asks once per meter."""
    asked: set[tuple] = set()
    kept = []
    for q in followups:
        text = q.get("question") or ""
        if text.startswith("Please confirm the ") and ":" in text:
            head, tail = text.split(":", 1)
            key = (tuple(sorted(q.get("itemIds") or [])), head)
            if key in asked and any(tail == t.split(":", 1)[-1] for t in GENERIC_CONFIRM_TAILS):
                continue
            asked.add(key)
        kept.append(q)
    return merge_same_text(kept, "question")


def slot_dump(results: list[slotmod.SlotResult]) -> list[dict]:
    return [{"partId": r.slot.part_id, "itemId": r.slot.item_id, "slot": r.slot.label, "required": r.slot.required,
             "status": r.status, "checked": r.checked, "notes": r.notes,
             "unusable": [{"file": f, "problems": why} for f, why in r.unusable],
             "placements": [{"file": p.file, "reason": p.reason, "primary": p.primary, "usable": p.usable,
                             "confirmedBy": p.confirmed_by, "retake": p.retake, "retakeBy": p.retake_by if p.retake else None}
                            for p in r.placements]}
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
    ap.add_argument("--max-usd", type=max_usd_arg, default=0.0, help="new spend allowed; 0 = cached answers only")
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
    visit.raw_voice_notes = [*visit.raw_voice_notes, *args.voice_note]  # a visit.json may list recordings too
    visit.voice_languages = tuple(args.language) or visit.voice_languages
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
