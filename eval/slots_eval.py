"""Stage check for slot assignment (B3): compare slots with the catalog's `best_slot_part_ids`.

Input is a saved triage run (triage.json), so the code-only part is FREE. `--check` adds the strong-model
double-check for empty required slots, which is PAID (about 4 strong calls per empty required slot): ask first.

Run from backend/:
  uv run python ../eval/slots_eval.py                                   # latest triage run, free
  uv run python ../eval/slots_eval.py --triage ../eval/results/<run>/triage.json
  uv run python ../eval/slots_eval.py --check --max-usd 0.30            # PAID

Two modes:
- full visit: all 48 photos, every slot (precision/recall of photo -> slot pairs).
- leave-one-out: for each required slot, drop the photos the catalog puts there and see whether any other photo
  is wrongly assigned (the "missing photo" case the double-check guards against).
"""
from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime
from pathlib import Path

from copilot.config import REPO_ROOT, lowered, settings
from copilot.llm.cost import max_usd_arg
from copilot.photos import slots as slotmod
from copilot.photos.models import PhotoAnalysis

RESULTS = REPO_ROOT / "eval" / "results"


def latest_triage() -> Path:
    runs = sorted(p for p in RESULTS.glob("*/triage.json") if "offline" not in p.parent.name)
    if not runs:
        sys.exit("No triage run found in eval/results. Run eval/triage_eval.py first.")
    return runs[-1]


def pairs_score(results: list[slotmod.SlotResult], expected: dict[str, set[str]]) -> dict:
    got = {(p.file, r.slot.part_id) for r in results for p in r.placements}
    exp = {(f, pid) for f, pids in expected.items() for pid in pids}
    tp, fp, fn = got & exp, got - exp, exp - got
    per_slot = []
    for r in results:
        g = {p.file for p in r.placements}
        e = {f for f, pids in expected.items() if r.slot.part_id in pids}
        per_slot.append({"slot": r.slot.label, "required": r.slot.required, "status": r.status, "got": len(g),
                         "expected": len(e), "tp": len(g & e), "extra": sorted(g - e), "missed": sorted(e - g)})
    return {"pairs": {"tp": len(tp), "fp": len(fp), "fn": len(fn),
                      "precision": round(len(tp) / len(got), 3) if got else None,
                      "recall": round(len(tp) / len(exp), 3) if exp else None},
            "requiredFilled": sum(r.status != "missing" for r in results if r.slot.required),
            "requiredSlots": sum(r.slot.required for r in results),
            "perSlot": per_slot}


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--triage", type=Path, help="triage.json (default: latest non-offline run)")
    ap.add_argument("--check", action="store_true", help="PAID: strong-model double-check of empty required slots")
    ap.add_argument("--max-usd", type=max_usd_arg, default=0.30, help="hard cap on NEW spend with --check")
    ap.add_argument("--label", default="")
    ap.add_argument("--panels", action="store_true",
                    help="PAID: PV vs solar thermal panel check on photos in those slots (one strong call per photo)")
    ap.add_argument("--skip-loo", action="store_true", help="skip leave-one-out (saves most of the --check cost)")
    args = ap.parse_args()

    tri_path = (args.triage or latest_triage()).resolve()
    analyses = [PhotoAnalysis.model_validate(p) for p in json.loads(tri_path.read_text(encoding="utf-8"))["photos"]]
    items = json.loads((settings.data_catalog / "checklist_items.json").read_text(encoding="utf-8"))
    catalog = json.loads((settings.data_catalog / "photos.json").read_text(encoding="utf-8"))
    expected = {e["file"]: set(e.get("best_slot_part_ids") or []) for e in catalog}
    photo_dir = settings.data_raw / "images"

    check, log, spent, panel_check = None, None, 0.0, None
    if args.check or args.panels:
        from copilot.llm import LLM, CostLog
        from copilot.photos.panels import panel_checker
        log = CostLog(settings.copilot_cache_dir / "cost_log.jsonl")
        spent = log.total_usd()
        cfg = settings.model_copy(update={"copilot_machine_budget_usd": lowered(settings.copilot_machine_budget_usd,
                                                                           spent + args.max_usd)})
        llm = LLM(cfg)
        check = slotmod.strong_checker(llm) if args.check else None
        panel_check = panel_checker(llm) if args.panels else None

    slots, warnings = slotmod.load_slots(items)
    full = slotmod.assign(analyses, slots)
    full_score = pairs_score(full, expected)
    panel_lines = []
    if panel_check is not None:
        slotmod.check_panels(full, photo_dir, panel_check)
        for r in full:
            if r.placements and any(c in ("existing_pv", "solar_thermal") for c in r.slot.categories) or \
                    any(n.startswith("Removed ") for n in r.notes):
                panel_lines.append(f"- {r.slot.label}: {r.status}")
                panel_lines += [f"  - {p.file[23:29]} ({p.confirmed_by}): {p.reason}" for p in r.placements]
                panel_lines += [f"  - note: {n}" for n in r.notes]
        full_score_panels = pairs_score(full, expected)
    else:
        full_score_panels = None

    # Full visit first (the real use), then leave-one-out: a budget cap then cuts the less important part.
    if check is not None:
        slotmod.double_check_missing(full, analyses, photo_dir, check)
        full_score_checked = pairs_score(full, expected)
    else:
        full_score_checked = None

    # Leave-one-out: remove the catalog's photos for one required slot at a time.
    loo = []
    for slot in (s for s in slots if s.required and not args.skip_loo):
        keep = [a for a in analyses if slot.part_id not in expected.get(a.file, set())]
        if len(keep) == len(analyses):
            continue
        res = slotmod.assign(keep, [slot])
        if check is not None:
            slotmod.double_check_missing(res, keep, photo_dir, check)
        r = res[0]
        loo.append({"slot": slot.label, "status": r.status,
                    "wronglyFilledWith": [p.file for p in r.placements],
                    "candidatesChecked": r.checked, "notes": r.notes})

    out = RESULTS / f"{datetime.now():%Y%m%d-%H%M%S}-slots{'-' + args.label if args.label else ''}"
    out.mkdir(parents=True, exist_ok=True)
    metrics = {"triage": str(tri_path.relative_to(REPO_ROOT)), "warnings": warnings, "full": full_score,
               "fullPanels": full_score_panels,
               "fullChecked": full_score_checked, "leaveOneOut": loo,
               "leaveOneOutFalseFill": sum(x["status"] == "filled" for x in loo),
               "leaveOneOutNeedsHuman": sum(x["status"] == "needs_human" for x in loo)}
    if log is not None:
        metrics["costUsd"] = round(log.total_usd() - spent, 4)
    (out / "slots_metrics.json").write_text(json.dumps(metrics, indent=1, ensure_ascii=False), encoding="utf-8")

    lines = [f"# Slot assignment eval ({tri_path.parent.name})", "",
             (f"Pairs: precision {full_score['pairs']['precision']}, recall {full_score['pairs']['recall']} "
             f"(tp {full_score['pairs']['tp']}, fp {full_score['pairs']['fp']}, fn {full_score['pairs']['fn']})"),
             f"Required slots filled: {full_score['requiredFilled']}/{full_score['requiredSlots']}", "",
             "| Slot | req | status | got | exp | tp | extra | missed |", "|---|---|---|---|---|---|---|---|"]
    for s in full_score["perSlot"]:
        lines.append(f"| {s['slot']} | {'y' if s['required'] else ''} | {s['status']} | {s['got']} | {s['expected']} "
                     f"| {s['tp']} | {', '.join(f[23:29] for f in s['extra'])} | {', '.join(f[23:29] for f in s['missed'])} |")
    if full_score_panels is not None:
        fp = full_score_panels["pairs"]
        lines += ["", "## After the PV / solar thermal panel check", "",
                  f"Pairs: precision {fp['precision']}, recall {fp['recall']} (tp {fp['tp']}, fp {fp['fp']}, fn {fp['fn']})", "",
                  *panel_lines]
    if full_score_checked is not None:
        fc = full_score_checked
        lines += ["", "## After the strong-model double-check", "",
                  (f"Pairs: precision {fc['pairs']['precision']}, recall {fc['pairs']['recall']}; "
                   f"required slots filled: {fc['requiredFilled']}/{fc['requiredSlots']}; cost ${metrics['costUsd']}"), ""]
        for r in (r for r in full if r.checked):
            lines.append(f"- {r.slot.label}: {r.status}")
            lines += [f"  - {p.file[23:29]} ({p.confirmed_by}): {p.reason}" for p in r.placements]
            lines += [f"  - note: {n}" for n in r.notes]
    lines += ["", (f"Leave-one-out (catalog photos removed): wrongly filled {metrics['leaveOneOutFalseFill']}/{len(loo)}, "
             f"needs_human {metrics['leaveOneOutNeedsHuman']}/{len(loo)}"), ""]
    for x in loo:
        lines.append(f"- {x['slot']}: {x['status']}"
                     + (f", filled with {', '.join(f[23:29] for f in x['wronglyFilledWith'])}" if x["wronglyFilledWith"] else ""))
    (out / "slots_report.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print("\n".join(lines))
    print(f"\nWrote {out.relative_to(REPO_ROOT)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
