"""Stage check for photo triage (B2): compare triage with the catalog labels in data/catalog/photos.json.

The catalog labels are AI-made and need a human spot-check, so every disagreement is listed for review.

Run from backend/ (uses the project interpreter). PAID when uncached, so ask first:
  uv run python ../eval/triage_eval.py --model gpt-5.4-nano --effort low --price-in 0.20 --price-out 1.25 --max-usd 0.3
  uv run python ../eval/triage_eval.py --offline            # code gates only, free

Writes eval/results/<timestamp>-<label>/triage_report.md, triage_metrics.json and triage.json.
"""
from __future__ import annotations

import argparse
import json
import sys
from collections import Counter, defaultdict
from datetime import datetime
from pathlib import Path

from copilot.config import REPO_ROOT, lowered, settings
from copilot.llm.cost import max_usd_arg
from copilot.photos import triage
from copilot.photos.models import PhotoAnalysis

# Catalog labels that differ only in naming from our categories.
ACCEPT = {"other": {"other", "wallbox"}}
ISSUES = ["blur", "dark", "reflection", "finger", "obstructed", "partial_view", "overexposed", "ai_text_artifact"]


def expected(entry: dict) -> dict:
    flags = " ".join(entry.get("red_flags", [])).lower()
    return {
        "category": entry["category"],
        "issues": {i for i in entry.get("quality_issues", []) if i != "none"},
        "unusable": "unusable" in flags or "retake" in flags,
    }


def score(rows: list[tuple[dict, PhotoAnalysis]]) -> dict:
    """rows: (expected, analysis). Pure function, tested in backend/tests/test_triage_eval.py."""
    n = len(rows)
    top1 = sum(a.category in ACCEPT.get(e["category"], {e["category"]}) for e, a in rows)
    anyk = sum(bool(set(a.categories) & ACCEPT.get(e["category"], {e["category"]})) for e, a in rows)
    confusion = Counter((e["category"], a.category) for e, a in rows
                        if a.category not in ACCEPT.get(e["category"], {e["category"]}))
    per_issue = {}
    for issue in ISSUES:
        tp = sum(issue in e["issues"] and issue in a.quality.issues for e, a in rows)
        fp = sum(issue not in e["issues"] and issue in a.quality.issues for e, a in rows)
        fn = sum(issue in e["issues"] and issue not in a.quality.issues for e, a in rows)
        if tp + fp + fn:
            per_issue[issue] = {"tp": tp, "fp": fp, "fn": fn,
                                "precision": round(tp / (tp + fp), 2) if tp + fp else None,
                                "recall": round(tp / (tp + fn), 2) if tp + fn else None}
    exp_unusable = [a.file for e, a in rows if e["unusable"]]
    got_unusable = [a.file for e, a in rows if a.quality.usable == "unusable"]
    return {
        "photos": n,
        "categoryTop1": round(top1 / n, 3) if n else None, "categoryTop1Count": top1,
        "categoryPrimaryOrSecondary": round(anyk / n, 3) if n else None,
        "confusions": [{"expected": e, "got": g, "count": c} for (e, g), c in confusion.most_common()],
        "issues": per_issue,
        "unusableRecall": (sum(f in got_unusable for f in exp_unusable) / len(exp_unusable)) if exp_unusable else None,
        "falseUnusable": sorted(set(got_unusable) - set(exp_unusable)),
        "usable": dict(Counter(a.quality.usable for _, a in rows)),
    }


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--offline", action="store_true", help="code gates only, no model call")
    ap.add_argument("--cascade", action="store_true",
                    help="escalation cascade: luna, second luna read, sol, sol-max (models from .env)")
    ap.add_argument("--model", help="vision model id (default: COPILOT_VISION_MODEL)")
    ap.add_argument("--effort", help="reasoning effort: none|minimal|low|medium|high (default: from .env)")
    ap.add_argument("--price-in", type=float, help="USD per 1M input tokens for --model")
    ap.add_argument("--price-out", type=float, help="USD per 1M output tokens for --model")
    ap.add_argument("--detail", default="auto", choices=["low", "high", "auto"])
    ap.add_argument("--max-usd", type=max_usd_arg, default=0.30, help="hard cap on NEW spend for this run")
    ap.add_argument("--only", nargs="*", help="short photo ids to run (e.g. fyapcn r6syot)")
    ap.add_argument("--label", default="")
    ap.add_argument("--workers", type=int, default=4)
    args = ap.parse_args()

    catalog = json.loads((settings.data_catalog / "photos.json").read_text(encoding="utf-8"))
    if args.only:
        catalog = [e for e in catalog if any(s in e["file"] for s in args.only)]
    images = settings.data_raw / "images"
    paths = [images / e["file"] for e in catalog]
    missing = [p.name for p in paths if not p.exists()]
    if missing:
        print(f"missing images (run scripts/setup_data.py): {missing[:3]}", file=sys.stderr)
        return 2

    classify, cfg, captured = None, None, {}
    if not args.offline:
        from copilot.llm import LLM, CostLog
        from copilot.photos.vision import cascade_classifier, model_classifier

        update = {k: v for k, v in {
            "copilot_vision_model": args.model, "copilot_vision_reasoning_effort": args.effort,
            "copilot_vision_price_in_per_m": args.price_in, "copilot_vision_price_out_per_m": args.price_out,
        }.items() if v is not None}
        cfg = settings.model_copy(update=update)
        spent = CostLog(cfg.copilot_cache_dir / "cost_log.jsonl").total_usd()
        cfg = cfg.model_copy(update={"copilot_machine_budget_usd": lowered(cfg.copilot_machine_budget_usd,
                                                                       spent + args.max_usd)})
        inner = cascade_classifier(LLM(cfg)) if args.cascade else model_classifier(LLM(cfg), detail=args.detail)

        def classify(path: Path):
            r = inner(path)
            captured[path.name] = r.meta
            return r

    started = datetime.now()
    analyses = triage.run(paths, classify=classify, workers=args.workers)
    rows = [(expected(e), a) for e, a in zip(catalog, analyses, strict=True)]
    metrics = score(rows)
    model = "offline" if args.offline else (
        f"cascade {cfg.copilot_vision_model} -> {cfg.copilot_vision_strong_model}" if args.cascade
        else cfg.copilot_vision_model)
    effort = None if args.offline else cfg.copilot_vision_reasoning_effort
    metas = list(captured.values())
    errors = [a.file for a in analyses if any("triage model failed" in n for n in a.quality.notes)]
    metrics.update({
        "model": model, "reasoningEffort": effort, "detail": args.detail,
        "promptVersion": next((a.triaged_by.prompt_version for a in analyses if a.triaged_by.prompt_version), None),
        "modelErrors": errors,
        "costUsdPerRun": round(sum(m.get("originalUsd", 0) for m in metas), 4),
        "newSpendUsd": round(sum(m.get("usd", 0) for m in metas), 4),
        "cacheHits": sum(bool(m.get("cacheHit")) for m in metas),
        "avgInputTokens": round(sum(m.get("inputTokens", 0) for m in metas) / len(metas)) if metas else 0,
        "avgOutputTokens": round(sum(m.get("outputTokens", 0) for m in metas) / len(metas)) if metas else 0,
        "avgReasoningTokens": round(sum(m.get("reasoningTokens", 0) for m in metas) / len(metas)) if metas else 0,
        "avgLatencyS": round(sum(m.get("latencyS", 0) for m in metas) / len(metas), 2) if metas else 0,
        "wallClockS": round((datetime.now() - started).total_seconds(), 1),
    })
    if args.cascade:
        steps = {f: m.get("steps", []) for f, m in captured.items()}
        by_rung: dict[str, dict] = defaultdict(lambda: {"calls": 0, "usd": 0.0})
        for st in steps.values():
            for x in st:
                by_rung[x["rung"]]["calls"] += 1
                by_rung[x["rung"]]["usd"] = round(by_rung[x["rung"]]["usd"] + x["originalUsd"], 4)
        metrics["cascade"] = {
            "acceptedAt": dict(Counter(m.get("acceptedRung") or "none (needs human)" for m in captured.values())),
            "escalatedToStrong": sorted(f[23:29] for f, st in steps.items() if any(x["rung"].startswith("sol") for x in st)),
            "needsHuman": sorted(a.file[23:29] for a in analyses if a.triaged_by.needs_human),
            "byRung": dict(by_rung),
            "reasons": {a.file[23:29]: a.triaged_by.escalations for a in analyses if a.triaged_by.escalations},
        }

    label = args.label or f"{model}-{effort or 'default'}"
    out = REPO_ROOT / "eval" / "results" / f"{started:%Y%m%d-%H%M%S}-{label}"
    out.mkdir(parents=True, exist_ok=True)
    triage.save(analyses, out)
    (out / "triage_metrics.json").write_text(json.dumps(metrics, indent=1), encoding="utf-8")
    (out / "triage_report.md").write_text(report(metrics, rows), encoding="utf-8")
    print(json.dumps({k: metrics[k] for k in ("model", "reasoningEffort", "categoryTop1", "categoryTop1Count",
                                               "categoryPrimaryOrSecondary", "unusableRecall", "falseUnusable",
                                               "costUsdPerRun", "newSpendUsd", "avgReasoningTokens",
                                               "avgLatencyS", "modelErrors")}, indent=1))
    if "cascade" in metrics:
        print(json.dumps(metrics["cascade"], indent=1))
    print(f"report: {out / 'triage_report.md'}")
    return 0


def report(m: dict, rows: list[tuple[dict, PhotoAnalysis]]) -> str:
    lines = [f"# Triage eval: {m['model']} (reasoning {m['reasoningEffort']}, detail {m['detail']}, prompt {m['promptVersion']})",
             "", "Labels: data/catalog/photos.json (AI-made, needs human review of every disagreement).", "",
             "| Metric | Value |", "|---|---|",
             f"| Category top-1 | {m['categoryTop1Count']}/{m['photos']} ({m['categoryTop1']}) |",
             f"| Primary or secondary | {m['categoryPrimaryOrSecondary']} |",
             f"| Unusable recall | {m['unusableRecall']} |", f"| False unusable | {m['falseUnusable'] or 'none'} |",
             f"| Usable split | {m['usable']} |",
             f"| Cost per 48-photo run (first run) | ${m['costUsdPerRun']} |", f"| New spend this run | ${m['newSpendUsd']} |",
             f"| Avg tokens in / out / reasoning | {m['avgInputTokens']} / {m['avgOutputTokens']} / {m['avgReasoningTokens']} |",
             f"| Avg latency per call | {m['avgLatencyS']} s |", f"| Model errors | {m['modelErrors'] or 'none'} |",
             "", "## Issues (precision / recall vs catalog)", "", "| Issue | TP | FP | FN | Precision | Recall |",
             "|---|---|---|---|---|---|"]
    for k, v in m["issues"].items():
        lines.append(f"| {k} | {v['tp']} | {v['fp']} | {v['fn']} | {v['precision']} | {v['recall']} |")
    lines += ["", "## Category disagreements (review by eye)", "", "| Photo | Catalog | Triage | Description |",
              "|---|---|---|---|"]
    by = defaultdict(list)
    for e, a in rows:
        if a.category not in ACCEPT.get(e["category"], {e["category"]}):
            by[e["category"]].append(a)
            lines.append(f"| {a.file[23:29]} | {e['category']} | {', '.join(a.categories)} | {a.description} |")
    return "\n".join(lines) + "\n"


if __name__ == "__main__":
    raise SystemExit(main())
