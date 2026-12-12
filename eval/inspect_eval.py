"""Stage check for the photo inspector (B4): compare photo facts with the catalog's `answers_hints` and
`readable_values` (data/catalog/photos.json). The catalog labels are AI-made: read every disagreement by eye.

Input is a saved triage run (triage.json). The inspector calls the STRONG model once per usable photo with photo
topics, plus one cheap call per digit read: PAID when uncached (ask first). A second run is free (cache).

Run from backend/:
  uv run python ../eval/inspect_eval.py --max-usd 1.00             # PAID once, then cached
  uv run python ../eval/inspect_eval.py --max-usd 0                # cache only (free)
  uv run python ../eval/inspect_eval.py --only 7fn4l1,jqbxgm       # a few photos (substring of the file name)

Verdicts per (photo, hint):
- `agree`: a fact on that photo has an accepted value (confidence >= 0.5);
- `wrong`: the photo's facts name only other values;
- `abstained`: no fact or only low-confidence facts (fine when the catalog says "unclear", a miss otherwise);
- `overconfident`: the catalog says it cannot be told from this photo, the inspector stated a value anyway;
- `caught` (readings): the first read is wrong, but the independent second read disagrees, so the claim is a conflict.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from datetime import datetime
from pathlib import Path

from copilot.config import REPO_ROOT, lowered, settings
from copilot.fusion import FactStore, VisitContext
from copilot.fusion.normalize import norm_id
from copilot.llm.cost import max_usd_arg
from copilot.photos import inspect as inspector
from copilot.photos.models import PhotoAnalysis

RESULTS = REPO_ROOT / "eval" / "results"
UNCLEAR = ("unclear", "not determinable", "not sure")

TILE_WORDS = [("beaver", "beaver_tail"), ("frankfurt", "frankfurt_pan"), ("pantile", "pantile"),
              ("corrugated", "corrugated_fibre_cement"), ("slate", "slate"), ("metal", "metal"),
              ("bitumen", "bitumen"), ("flat roof", "other"), ("flat tile", "flat_tile")]
HEATING_WORDS = [("gas", "gas"), ("oil", "oil"), ("district", "district"), ("heat pump", "heat_pump"),
                 ("pellet", "pellet"), ("electric", "electric")]

# catalog hint key -> (topic, parser)
def _yes_no(text: str) -> set:
    t = text.lower()
    return {False} if t.startswith(("no", "probably no")) else {True} if re.match(r"(likely |probably )?yes", t) else set()


def _words(table):
    # whole words only: "oil" must not match "boiler"
    return lambda text: ({v for w, v in table if re.search(rf"\b{re.escape(w)}\b", text.lower())}
                         | ({"other"} if text.lower().startswith("other") else set()))


def _hot_water(text: str) -> set:
    t = text.lower()
    if "instantaneous" in t:
        return {"instantaneous_heater"}
    if t.startswith("storage tank"):
        return {"storage_tank"}
    if t.startswith("no ") and "cylinder" in t:
        return {"not:storage_tank"}
    return set()


def _bucket(text: str) -> set:
    t = text.replace(" ", "").lower()
    return {b for b in ("<5", "5-10", "10-20", "20-50", ">50") if b in t}


HINTS = {
    "tile_type": ("roof.tile_type", _words(TILE_WORDS)),
    "existing_pv_present": ("pv_existing.present", _yes_no),
    "solar_thermal_present": ("solar_thermal.present", _yes_no),
    "scaffolding_possible": ("property.scaffolding_possible", _yes_no),
    "existing_wallbox": ("wallbox_existing.present", _yes_no),
    "heating_type": ("heating.type", _words(HEATING_WORDS)),
    "hot_water": ("hot_water.system", _hot_water),
    "hp_distance_to_neighbours": ("hp_outdoor.distance_to_neighbour_m", _bucket),
    "main_fuse_rating": ("scb.main_fuse_rating", lambda t: {norm_id(t.split("(")[0])}),
    "meter_cabinet_replacement": ("meter_cabinet.replacement_needed", _yes_no),
}


def latest_triage() -> Path:
    runs = sorted(RESULTS.glob("*cascade*/triage.json")) or sorted(RESULTS.glob("*/triage.json"))
    if not runs:
        sys.exit("No triage run found in eval/results. Run eval/triage_eval.py first.")
    return runs[-1]


def photo_values(store: FactStore, file: str, topic: str, ocr: bool = False) -> list[tuple[object, float]]:
    """(value, confidence) of the vision facts (or the second-read facts) on one photo and topic. For multi-valued
    topics an `absent_observed` fact means "this value is NOT there", so it is not a value of the photo."""
    out = []
    multi = settings_topic(topic).multi
    for f in store.facts_for_photo(file):
        if f.topic != topic or f.status != "active" or (("ocr" in f.evidence_types) != ocr):
            continue
        if multi and f.kind == "absent_observed":
            continue
        out.append((f.value, f.confidence))
    return out


def cabinet_rule(values: list[tuple[object, float]]) -> list[tuple[object, float]]:
    """Per-photo version of `inspector.infer_cabinet_replacement` (the store infers per cabinet, not per photo)."""
    signs = {v for v, c in values if c >= 0.5}
    if signs & inspector.OLD_CABINET_SIGNS:
        return [("yes", 0.7)]
    if len(signs & inspector.MODERN_CABINET_SIGNS) >= 2:
        return [("no", 0.7)]
    return []


def verdict(expected: set, unclear: bool, got: list[tuple[object, float]], topic: str) -> str:
    sure = [v for v, c in got if c >= 0.5]
    if topic == "hp_outdoor.distance_to_neighbour_m":
        t = settings_topic(topic)
        sure = [t.bucket_of(v) for v in sure]
    if unclear:
        return "overconfident" if sure else "abstained"
    if not sure:
        return "abstained"
    if "not:storage_tank" in expected:
        return "wrong" if "storage_tank" in sure else "agree"
    if topic == "meter_cabinet.replacement_needed":
        expected = {"yes" if e is True else "no" if e is False else e for e in expected}
    return "agree" if set(map(_key, sure)) & set(map(_key, expected)) else "wrong"


def _key(v: object) -> object:
    return norm_id(v) if isinstance(v, str) else v


_TOPICS = {}


def settings_topic(key: str):
    if key not in _TOPICS:
        from copilot.fusion.topics import default_catalog
        _TOPICS[key] = default_catalog().get(key)
    return _TOPICS[key]


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--triage", type=Path, help="triage.json (default: latest cascade run)")
    ap.add_argument("--max-usd", type=max_usd_arg, default=0.0, help="hard cap on NEW spend (0 = cache only)")
    ap.add_argument("--only", default="", help="comma-separated substrings of file names")
    ap.add_argument("--label", default="")
    ap.add_argument("--workers", type=int, default=4, help="parallel calls; 1 keeps a --max-usd cap exact")
    args = ap.parse_args()

    tri_path = (args.triage or latest_triage()).resolve()
    analyses = [PhotoAnalysis.model_validate(p) for p in json.loads(tri_path.read_text(encoding="utf-8"))["photos"]]
    if args.only:
        keys = [k.strip() for k in args.only.split(",") if k.strip()]
        analyses = [a for a in analyses if any(k in a.file for k in keys)]
    catalog = {e["file"]: e for e in json.loads((settings.data_catalog / "photos.json").read_text(encoding="utf-8"))}
    photo_dir = settings.data_raw / "images"
    paths = {a.file: photo_dir / a.file for a in analyses}

    from copilot.llm import LLM, CostLog
    log = CostLog(settings.copilot_cache_dir / "cost_log.jsonl")
    spent = log.total_usd()
    cfg = settings.model_copy(update={"copilot_machine_budget_usd": lowered(settings.copilot_machine_budget_usd,
                                                                       spent + args.max_usd)})
    store = FactStore(VisitContext.from_files(None, list(paths.values()), visit_id="catalog"))
    report = inspector.run(analyses, store, paths, LLM(cfg), workers=args.workers)

    rows, counts = [], {}
    for a in analyses:
        entry = catalog.get(a.file, {})
        hints = dict(entry.get("answers_hints") or {})
        reading = (entry.get("readable_values") or {}).get("reading_kwh")
        for key, text in hints.items():
            if key not in HINTS:
                continue
            topic, parse = HINTS[key]
            expected, unclear = parse(text), text.lower().startswith(UNCLEAR)
            if not expected and not unclear:
                continue
            got = photo_values(store, a.file, topic)
            if key == "meter_cabinet_replacement":
                got = cabinet_rule(photo_values(store, a.file, "meter_cabinet.condition_sign"))
            v = verdict(expected, unclear, got, topic)
            counts.setdefault(key, {}).setdefault(v, 0)
            counts[key][v] += 1
            rows.append({"file": a.file, "hint": key, "catalog": text, "got": got, "verdict": v})
        if reading:
            m = re.search(r"\d+(?:\.\d+)?", reading)
            if m is None:  # e.g. "unclear": nothing to score
                continue
            want = float(m.group())
            first = photo_values(store, a.file, "meter.reading_1_8_0")
            second = photo_values(store, a.file, "meter.reading_1_8_0", ocr=True)
            v = ("agree" if any(abs(float(x) - want) < 1 for x, _ in first) else "wrong") if first else "abstained"
            if v == "wrong" and second and all(abs(float(x) - float(y)) >= 1 for x, _ in first for y, _ in second):
                v = "caught"  # the second read disagrees: the claim is a conflict, never a wrong filled value
            counts.setdefault("reading_kwh", {}).setdefault(v, 0)
            counts["reading_kwh"][v] += 1
            rows.append({"file": a.file, "hint": "reading_kwh", "catalog": reading, "got": first,
                         "secondRead": second, "verdict": v})

    claims = [c.dump() for c in store.claims() if c.status != "unknown"]
    s = report.summary()
    out_dir = RESULTS / (datetime.now().strftime("%Y%m%d-%H%M%S") + "-inspect" + (f"-{args.label}" if args.label else ""))
    out_dir.mkdir(parents=True, exist_ok=True)
    triage_name = str(tri_path.relative_to(REPO_ROOT)) if tri_path.is_relative_to(REPO_ROOT) else str(tri_path)
    metrics = {"triage": triage_name, "summary": s, "verdicts": counts,
               "claimStatus": {st: sum(c["status"] == st for c in claims) for st in ("resolved", "conflict",
                                                                                      "needs_human")}}
    (out_dir / "inspect_metrics.json").write_text(json.dumps(metrics, indent=1), encoding="utf-8")
    (out_dir / "inspect.json").write_text(json.dumps(report.dump(), indent=1, ensure_ascii=False), encoding="utf-8")
    (out_dir / "fact_store.json").write_text(json.dumps(store.snapshot(), indent=1, ensure_ascii=False),
                                             encoding="utf-8")
    lines = [f"# Photo inspector check ({out_dir.name})", "", f"Triage: `{metrics['triage']}`", "",
             (f"Inspected {s['inspected']} photos, skipped {s['skipped']}, facts {s['facts']}, refused {s['refused']}, "
             f"second reads {s['secondReads']}, failed {len(s['failed'])}, unanswerable questions "
             f"{s['unanswerable']}, new spend ${s['usd']}."), "", "| Hint | agree | wrong | caught | abstained | overconfident |",
             "|---|---|---|---|---|---|"]
    lines += [f"| {k} | {c.get('agree', 0)} | {c.get('wrong', 0)} | {c.get('caught', 0)} | {c.get('abstained', 0)} | {c.get('overconfident', 0)} |"
              for k, c in sorted(counts.items())]
    lines += ["", "## Disagreements to read by eye", "", "| Photo | Hint | Catalog | Inspector | Verdict |", "|---|---|---|---|---|"]
    lines += [f"| {r['file'][23:29]} | {r['hint']} | {r['catalog'][:70]} | {r['got']} {r.get('secondRead', '')} | {r['verdict']} |"
              for r in rows if r["verdict"] != "agree"]
    lines += ["", "## Claims (visit-level, all photos together)", ""]
    lines += [f"- `{c['topic']}` {c['entity']}: {c.get('value')!r} **{c['status']}** ({c.get('rule', '')})" for c in claims]
    (out_dir / "inspect_report.md").write_text("\n".join(lines) + "\n", encoding="utf-8")

    print(json.dumps(metrics, indent=1))
    print(f"report: {out_dir / 'inspect_report.md'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
