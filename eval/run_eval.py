"""End-to-end evaluation runner (task A6): run the pipeline on every test visit in data/testcases/ and score the
FilledChecklist against each expected.json (docs/EVALUATION.md).

FREE: the pipeline runs with a zero new-spend budget, so only cached model answers are used. Every uncached call is
refused by the budget guard; the runner counts those refusals and reports them (it never raises the budget).

Run from backend/:
  uv run python ../eval/run_eval.py                      # all visits
  uv run python ../eval/run_eval.py --only c-001,p-002   # some visits (substring of the folder name)
  uv run python ../eval/run_eval.py --label after-c4     # name the result folder

Writes eval/results/<timestamp>-eval[-label]/report.md and metrics.json; the pipeline runs go to runs/ inside it.

How items are counted (docs/DECISIONS.md, "Eval runner: how answers are counted"):
- Only items listed in expected.json are scored. An item the pipeline did not output at all is "not answered": it is
  never counted as right, and it is reported apart from "wrong" (today stages C2/C4/C5 are not built, so most
  Radio/Checkbox/Freetext items are not answered).
- Invention: an item expected missing / needs_human / not_applicable that comes back `filled`, or a `mustNotFill`
  item that comes back `filled` or with any value (a non-empty choice, text or photo). The rate is over the at-risk
  items the pipeline answered; at-risk items it did not answer are shown next to it (they test nothing yet).
- Slot precision/recall: only for the parts listed in an item's expected `slots`. An Image item with expected slots
  that the pipeline did not answer counts all its expected files as missed (false negatives).
- Output items that are not in the key (neither listed nor mustNotFill) are counted and listed, never scored.
- Development and held-out visits (visit.json `heldOut`) are always reported in separate columns.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
import tempfile
from collections import defaultdict
from datetime import datetime
from pathlib import Path
from typing import Any

from copilot.config import REPO_ROOT, settings

RESULTS = REPO_ROOT / "eval" / "results"
TESTCASES = REPO_ROOT / "data" / "testcases"
NOT_FILLED = {"missing", "needs_human", "not_applicable"}


# --------------------------------------------------------------------------------------------- answer helpers

def has_value(answer: dict | None) -> bool:
    """True if the answer carries any real value: a chosen part, non-empty text or at least one placed photo."""
    value = (answer or {}).get("value") or {}
    if value.get("partIds"):
        return True
    if (value.get("text") or "").strip():
        return True
    return any(files for files in (value.get("slots") or {}).values())


def is_filled(answer: dict | None) -> bool:
    return answer is not None and answer.get("status") == "filled"


def predicted_parts(answer: dict) -> set[str]:
    return set((answer.get("value") or {}).get("partIds") or [])


def text_matches(answer: dict, needles: list[str]) -> bool:
    text = ((answer.get("value") or {}).get("text") or "").lower()
    return all(n.lower() in text for n in needles)


def slot_counts(answer: dict, expected_slots: dict[str, list[str]]) -> dict[str, int]:
    """True/false positives and false negatives over the parts listed in the expected slots only."""
    got_slots = (answer.get("value") or {}).get("slots") or {}
    tp = fp = fn = 0
    for part, files in expected_slots.items():
        got, exp = set(got_slots.get(part) or []), set(files)
        tp, fp, fn = tp + len(got & exp), fp + len(got - exp), fn + len(exp - got)
    return {"tp": tp, "fp": fp, "fn": fn}


# --------------------------------------------------------------------------------------------- item scoring

def score_items(filled: dict, expected: dict, item_types: dict[str, str]) -> list[dict]:
    """One record per scored item (every item of expected.json, plus mustNotFill items not listed there).

    `ok` fields are True (right), False (answered but wrong) or None (not answered, or not checked for this item)."""
    answers = filled.get("items") or {}
    must_not = set(expected.get("mustNotFill") or [])
    records = []
    for item_id in list(expected["items"]) + sorted(must_not - set(expected["items"])):
        exp = expected["items"].get(item_id)
        ans = answers.get(item_id)
        rec: dict[str, Any] = {
            "itemId": item_id, "type": item_types.get(item_id, "?"),
            "listed": exp is not None, "mustNotFill": item_id in must_not,
            "expectedStatus": exp["status"] if exp else None,
            "answered": ans is not None, "status": ans.get("status") if ans else None,
            "statusOk": None, "choiceOk": None, "textOk": None, "slots": None,
            # what the item is checked on, so a not-answered item counts in the right metric
            "expectsChoice": bool(exp) and "partIds" in exp, "expectsText": bool(exp and exp.get("textContains")),
            "expectsSlots": bool(exp and exp.get("slots")), "fullyRight": False,
        }
        if exp is not None and ans is not None:
            rec["statusOk"] = ans.get("status") == exp["status"]
            if "partIds" in exp:
                rec["choiceOk"] = predicted_parts(ans) == set(exp["partIds"])
            if exp.get("textContains"):
                rec["textOk"] = text_matches(ans, exp["textContains"])
            if exp.get("slots"):
                rec["slots"] = slot_counts(ans, exp["slots"])
            s = rec["slots"]
            rec["fullyRight"] = (rec["statusOk"] and rec["choiceOk"] is not False and rec["textOk"] is not False
                                 and not (s and (s["fp"] or s["fn"])))
        elif exp is not None and exp.get("slots"):
            # not answered: every expected photo is missed, so slot recall cannot look better than it is
            rec["slots"] = {"tp": 0, "fp": 0, "fn": sum(len(set(f)) for f in exp["slots"].values())}
        # invention: filled although it should not be, or any value on a must-not-fill item
        at_risk = (exp is not None and exp["status"] in NOT_FILLED) or rec["mustNotFill"]
        invented = (exp is not None and exp["status"] in NOT_FILLED and is_filled(ans)) or \
                   (rec["mustNotFill"] and (is_filled(ans) or has_value(ans)))
        rec["atRisk"], rec["invented"] = at_risk, bool(invented)
        rec["conflictExpected"] = exp is not None and exp["status"] == "conflict"
        rec["conflictFound"] = rec["conflictExpected"] and ans is not None and ans.get("status") == "conflict"
        records.append(rec)
    return records


# --------------------------------------------------------------------------------------------- flags

def flag_matches(expected_flag: dict, raised: dict) -> bool:
    """All keywords in the raised flag's text (case-insensitive); if the expected flag names items, the raised
    flag must name at least one of them."""
    text = (raised.get("text") or "").lower()
    if not all(k.lower() in text for k in expected_flag["keywords"]):
        return False
    want = set(expected_flag.get("itemIds") or [])
    return not want or bool(want & set(raised.get("itemIds") or []))


def score_flags(filled: dict, expected: dict) -> list[dict]:
    raised = filled.get("flags") or []
    out = []
    for f in expected.get("flags") or []:
        hits = [r["id"] for r in raised if flag_matches(f, r)]
        keyword_only = [r["id"] for r in raised if not hits and flag_matches({"keywords": f["keywords"]}, r)]
        out.append({"keywords": f["keywords"], "itemIds": f.get("itemIds") or [], "found": bool(hits),
                    "matchedBy": hits, "keywordOnly": keyword_only})
    return out


# --------------------------------------------------------------------------------------------- evidence

def norm(s: str) -> str:
    """Straight quotes and dashes, single spaces: the only liberties the quote check takes (case must match)."""
    s = s.replace("’", "'").replace("‘", "'").replace("“", '"').replace("”", '"')
    s = s.replace("–", "-").replace("—", "-")
    return re.sub(r"\s+", " ", s).strip()


def check_evidence(ev: dict, photo_names: set[str], segments: list[str],
                   voice_notes: dict[str, list[str]]) -> tuple[bool | None, str]:
    """(valid, reason). valid is None for evidence types the runner cannot check (email, user)."""
    kind = ev.get("type")
    if kind == "photo":
        ok = ev.get("file") in photo_names
        return ok, "" if ok else f"photo {ev.get('file')!r} is not in the visit"
    if kind in ("transcript", "voice_note"):
        source = segments if kind == "transcript" else voice_notes.get(ev.get("file") or "")
        if source is None:
            return False, f"voice note {ev.get('file')!r} is not in the visit"
        idx = ev.get("segments") or []
        if not idx or any(not isinstance(i, int) or not 0 <= i < len(source) for i in idx):
            return False, f"segments {idx} are not valid indices ({len(source)} segments)"
        if sorted(set(idx)) != list(range(min(idx), max(idx) + 1)):
            return False, f"segments {idx} are not contiguous"
        quote = norm(ev.get("quote") or "")
        if not quote:
            return False, "no quote"
        ok = quote in norm(" ".join(source[i] for i in sorted(set(idx))))
        return ok, "" if ok else f"quote {ev.get('quote')!r} is not verbatim in segments {idx}"
    return None, f"{kind} evidence is not checked"


def score_evidence(filled: dict, photo_names: set[str], segments: list[str],
                   voice_notes: dict[str, list[str]]) -> dict:
    """Every evidence entry of every output item and flag (not only scored items)."""
    entries = [(f"item {i}", ev) for i, a in (filled.get("items") or {}).items() for ev in a.get("evidence") or []]
    entries += [(f"flag {f.get('id')}", ev) for f in filled.get("flags") or [] for ev in f.get("evidence") or []]
    out = {"checked": 0, "valid": 0, "unchecked": 0, "invalid": []}
    for where, ev in entries:
        ok, why = check_evidence(ev, photo_names, segments, voice_notes)
        if ok is None:
            out["unchecked"] += 1
            continue
        out["checked"] += 1
        out["valid"] += ok
        if not ok:
            out["invalid"].append(f"{where}: {why}")
    return out


# --------------------------------------------------------------------------------------------- aggregation

def ratio(num: int, den: int) -> float | None:
    return round(num / den, 3) if den else None


def aggregate(records: list[dict]) -> dict:
    """Counts over item records. Every `...Right/...Wrong` pair counts answered items only; `notAnswered` the rest."""
    scored = [r for r in records if r["listed"]]
    answered = [r for r in scored if r["answered"]]
    slots = [r["slots"] for r in scored if r["slots"]]
    tp, fp, fn = (sum(s[k] for s in slots) for k in ("tp", "fp", "fn"))
    at_risk = [r for r in records if r["atRisk"]]
    at_risk_answered = [r for r in at_risk if r["answered"]]
    conflicts = [r for r in scored if r["conflictExpected"]]
    out = {
        "scored": len(scored), "answered": len(answered), "notAnswered": len(scored) - len(answered),
        "coverage": ratio(len(answered), len(scored)),
        "statusRight": sum(r["statusOk"] is True for r in scored),
        "statusWrong": sum(r["statusOk"] is False for r in scored),
        "atRisk": len(at_risk), "atRiskAnswered": len(at_risk_answered),
        "atRiskNotAnswered": len(at_risk) - len(at_risk_answered),
        "invented": sum(r["invented"] for r in at_risk),
        # over answered at-risk items only: an item the pipeline never answered cannot show an invention
        "inventionRate": ratio(sum(r["invented"] for r in at_risk), len(at_risk_answered)),
        "fullyRight": sum(bool(r["fullyRight"]) for r in answered),
        "choiceRight": sum(r["choiceOk"] is True for r in scored),
        "choiceWrong": sum(r["choiceOk"] is False for r in scored),
        "choiceNotAnswered": sum(r["expectsChoice"] and not r["answered"] for r in scored),
        "textRight": sum(r["textOk"] is True for r in scored),
        "textWrong": sum(r["textOk"] is False for r in scored),
        "textNotAnswered": sum(r["expectsText"] and not r["answered"] for r in scored),
        "slotTp": tp, "slotFp": fp, "slotFn": fn,
        "slotPrecision": ratio(tp, tp + fp), "slotRecall": ratio(tp, tp + fn),
        "slotItemsNotAnswered": sum(r["expectsSlots"] and not r["answered"] for r in scored),
        "conflictsExpected": len(conflicts), "conflictsFound": sum(r["conflictFound"] for r in conflicts),
        "conflictsNotAnswered": sum(not r["answered"] for r in conflicts),
    }
    out["statusAccuracyAnswered"] = ratio(out["statusRight"], out["answered"])
    out["statusAccuracyAll"] = ratio(out["statusRight"], out["scored"])
    out["choiceAccuracyAnswered"] = ratio(out["choiceRight"], out["choiceRight"] + out["choiceWrong"])
    out["textMatchAnswered"] = ratio(out["textRight"], out["textRight"] + out["textWrong"])
    out["conflictRecall"] = ratio(out["conflictsFound"], out["conflictsExpected"])
    return out


def sum_visits(visits: list[dict]) -> dict:
    """Item metrics plus flag, evidence, cost and refusal totals over a group of scored visits."""
    ok = [v for v in visits if "error" not in v]
    out = aggregate([r for v in ok for r in v["items"]])
    flags = [f for v in ok for f in v["flags"]]
    ev = [v["evidence"] for v in ok]
    out.update({
        "visits": len(visits), "visitsFailed": len(visits) - len(ok),
        "extraOutput": sum(len(v["extra"]) for v in ok),
        "extraOutputFilled": sum(sum(e["status"] == "filled" for e in v["extra"]) for v in ok),
        "flagsExpected": len(flags), "flagsFound": sum(f["found"] for f in flags),
        "flagRecall": ratio(sum(f["found"] for f in flags), len(flags)),
        "evidenceChecked": sum(e["checked"] for e in ev), "evidenceValid": sum(e["valid"] for e in ev),
        "evidenceValidity": ratio(sum(e["valid"] for e in ev), sum(e["checked"] for e in ev)),
        "llmCalls": sum(v["run"]["llmCalls"] for v in ok), "cacheHits": sum(v["run"]["cacheHits"] for v in ok),
        "newSpendUsd": round(sum(v["run"]["newSpendUsd"] for v in ok), 4),
        "refusedCalls": sum(v["run"]["refusedCalls"] for v in ok),
        "slotsNotDoubleChecked": sum(v["run"]["slotsNotDoubleChecked"] for v in ok),
        "photosNotInspected": sum(v["run"]["photosNotInspected"] for v in ok),
        "voiceNotesNotTranscribed": sum(v["run"].get("voiceNotesNotTranscribed", 0) for v in ok),
        "durationS": round(sum(v["run"]["durationS"] for v in ok), 1),
    })
    return out


# --------------------------------------------------------------------------------------------- running

def load_visit(folder: Path) -> tuple[dict, dict]:
    visit = json.loads((folder / "visit.json").read_text(encoding="utf-8"))
    expected = json.loads((folder / "expected.json").read_text(encoding="utf-8"))
    return visit, expected


def zero_spend_llm(cfg: Any = None, cost_dir: Path | None = None, client: Any = None):
    """The pipeline's LLM for the eval: cached answers only, every uncached call refused and counted.

    - The cost log is a throwaway file in `cost_dir` (a temp dir by default), so cache-hit lines of eval runs do not
      pile up in the machine's real `.cache/llm/cost_log.jsonl`; the budget guard never asks the real log either.
    - Tracing is off, so an eval run never sends Langfuse traces.
    Returns (llm, counter class with `.refused`)."""
    from copilot.llm import LLM, BudgetExceeded, CostLog

    class CountingCostLog(CostLog):
        refused = 0

        def check_budget(self, limit_usd: float, *, estimated_usd: float = 0.0) -> None:
            # zero new spend: the guard is only asked right before a paid call, so refuse every time
            CountingCostLog.refused += 1
            raise BudgetExceeded("eval runner: zero new-spend budget, uncached calls are refused (cached calls work)")

    cfg = (cfg or settings).model_copy(update={"copilot_machine_budget_usd": 0.0, "copilot_tracing": False})
    llm = LLM(cfg, client=client)
    cost_dir = Path(cost_dir) if cost_dir is not None else Path(tempfile.mkdtemp(prefix="eval-costs-"))
    llm.costs = CountingCostLog(cost_dir / "cost_log.jsonl")
    return llm, CountingCostLog


def extra_output(filled: dict, expected: dict) -> list[dict]:
    """Output items the key does not mention (neither listed nor mustNotFill): not scored, but shown."""
    known = set(expected["items"]) | set(expected.get("mustNotFill") or [])
    return [{"itemId": i, "status": a.get("status")} for i, a in sorted((filled.get("items") or {}).items())
            if i not in known]


def run_one(folder: Path, out_root: Path) -> tuple[dict, dict | None]:
    """(result, expected). One broken visit (bad JSON, pipeline crash, scoring crash) is reported, not raised."""
    from copilot.fusion.mapping import flatten_checklist
    from copilot.pipeline import VisitInput, run_visit

    info: dict[str, Any] = {"visit": folder.name, "kind": "?", "heldOut": False}
    expected = None
    try:
        visit, expected = load_visit(folder)
        info.update(kind=visit.get("kind", "?"), heldOut=bool(visit.get("heldOut")))
        vin = VisitInput.from_visit_json(folder / "visit.json")
        with tempfile.TemporaryDirectory(prefix="eval-costs-") as cost_dir:
            llm, counter = zero_spend_llm(cost_dir=Path(cost_dir))
            before = counter.refused
            res = run_visit(vin, mode="cascade", llm=llm, max_usd=0.0, out_root=out_root)

        items = flatten_checklist(vin.checklist)
        types = {i["id"]: i["type"] for i in items}
        titles = {i["id"]: i["title"] for i in items}
        records = score_items(res.filled, expected, types)
        item_answering_built = not any(s["stage"] == "item_answering" and s["status"] == "not_implemented"
                                       for s in res.run["stages"])
        for r in records:
            r["title"] = titles.get(r["itemId"], "?")
            if not r["answered"]:
                r["whyNotAnswered"] = ("stage not built (C2 transcript facts, C4 item answering)"
                                       if r["type"] != "Image" and not item_answering_built
                                       else "pipeline gave no answer")
        extra = extra_output(res.filled, expected)
        for e in extra:
            e["title"] = titles.get(e["itemId"], "?")

        transcript = json.loads(vin.transcript.read_text(encoding="utf-8")) if vin.transcript else {"segments": []}
        segments = [s["text"] for s in transcript.get("segments", [])]
        # every voice note the run registered: supplied sidecars and raw recordings transcribed in this run
        notes = {name: [s.text for s in segs] for name, segs in res.store.context.voice_notes.items()}
        run = res.run
        return {**info, "runDir": str(res.run_dir.relative_to(REPO_ROOT)) if res.run_dir else None,
                "items": records, "extra": extra, "flags": score_flags(res.filled, expected),
                "evidence": score_evidence(res.filled, {p.name for p in vin.photos}, segments, notes),
                "run": {"llmCalls": run["llm"]["calls"], "cacheHits": run["llm"]["cacheHits"],
                        "newSpendUsd": run["llm"]["newSpendUsd"], "refusedCalls": counter.refused - before,
                        # slots whose strong-model double-check did not run, fully or for some candidate photos
                        "slotsNotDoubleChecked": sum(any("not double-checked" in n or "failed: BudgetExceeded" in n
                                                         for n in s.notes) for s in res.slots),
                        "photosNotInspected": sum(bool(p.error) for p in res.inspect.photos) if res.inspect else 0,
                        # raw recordings not transcribed (an uncached speech-to-text call is refused by cache_only)
                        "voiceNotesNotTranscribed": sum(r.get("status") != "ready" for r in run.get("voiceNotes", [])),
                        "durationS": round(sum(s.get("durationS", 0) for s in run["stages"]), 2),
                        "stages": {s["stage"]: s["status"] for s in run["stages"]},
                        "contractErrors": run["contractErrors"]}}, expected
    except Exception as exc:  # noqa: BLE001 - one broken visit must not hide the others; it is reported
        return {**info, "error": f"{type(exc).__name__}: {exc}"}, expected


# --------------------------------------------------------------------------------------------- report

def pct(x: float | None) -> str:
    return "n/a" if x is None else f"{100 * x:.0f}%"


def frac(a: int, b: int) -> str:
    return f"{a}/{b} ({pct(ratio(a, b))})" if b else "n/a"


def headline_rows(g: dict) -> list[tuple[str, str]]:
    return [
        ("Visits", f"{g['visits']}" + (f" ({g['visitsFailed']} failed)" if g["visitsFailed"] else "")),
        ("**Invention** (target 0)",
         (f"{g['invented']} of {g['atRiskAnswered']} answered at-risk items ({pct(g['inventionRate'])}); "
          f"{g['atRiskNotAnswered']} at risk not answered")),
        ("Evidence validity (target 100%)", frac(g["evidenceValid"], g["evidenceChecked"])),
        ("Coverage: scored items answered", frac(g["answered"], g["scored"])),
        ("Answered items fully right (status, choice, text, exact slots)", frac(g["fullyRight"], g["answered"])),
        ("Status right, of answered", frac(g["statusRight"], g["answered"])),
        ("Status right, of all scored", frac(g["statusRight"], g["scored"])),
        ("Choice right (Radio/Checkbox), of answered",
         frac(g["choiceRight"], g["choiceRight"] + g["choiceWrong"]) + f"; not answered {g['choiceNotAnswered']}"),
        ("Freetext match, of answered",
         frac(g["textRight"], g["textRight"] + g["textWrong"]) + f"; not answered {g['textNotAnswered']}"),
        ("Slot precision / recall (listed parts)",
         (f"{pct(g['slotPrecision'])} / {pct(g['slotRecall'])} "
          f"(tp {g['slotTp']}, fp {g['slotFp']}, fn {g['slotFn']}); slot items not answered {g['slotItemsNotAnswered']}")),
        ("Conflict recall", frac(g["conflictsFound"], g["conflictsExpected"])
         + (f"; not answered {g['conflictsNotAnswered']}" if g["conflictsExpected"] else "")),
        ("Flag recall", frac(g["flagsFound"], g["flagsExpected"])),
        ("Output items not in the key (not scored)", f"{g['extraOutput']} ({g['extraOutputFilled']} filled)"),
        ("New spend", f"${g['newSpendUsd']:.4f} ({g['llmCalls']} calls, {g['cacheHits']} from cache)"),
        ("Calls refused by the zero budget", (f"{g['refusedCalls']} (slots not fully double-checked "
                                             f"{g['slotsNotDoubleChecked']}, photos not inspected "
                                             f"{g['photosNotInspected']}, voice notes not transcribed "
                                             f"{g['voiceNotesNotTranscribed']})")),
        ("Pipeline time (cached run)", f"{g['durationS']} s"),
    ]


def group_table(title: str, groups: dict[str, list[dict]]) -> list[str]:
    lines = [f"## {title}", "", "| | scored | answered | status right | status wrong | not answered | invented |",
             "|---|---|---|---|---|---|---|"]
    for name, recs in groups.items():
        a = aggregate(recs)
        lines.append(f"| {name} | {a['scored']} | {a['answered']} | {a['statusRight']} | {a['statusWrong']} "
                     f"| {a['notAnswered']} | {a['invented']}/{a['atRiskAnswered']} answered at risk |")
    return lines + [""]


def describe(rec: dict, expected: dict) -> str:
    exp = expected["items"].get(rec["itemId"]) or {}
    bits = []
    if rec["statusOk"] is False:
        bits.append(f"status {rec['status']} (expected {rec['expectedStatus']})")
    if rec["choiceOk"] is False:
        bits.append(f"choice differs (expected {exp.get('partIds')})")
    if rec["textOk"] is False:
        bits.append(f"text lacks {exp.get('textContains')}")
    s = rec["slots"]
    if s and (s["fp"] or s["fn"]):
        bits.append(f"slots tp {s['tp']} fp {s['fp']} fn {s['fn']}")
    return "; ".join(bits)


PER_VISIT_COLUMNS = ["Visit", "kind", "split", "answered", "fully right", "invented", "flags", "evidence",
                     "not in key (filled)", "calls (cache)", "refused", "contract errors"]

SHARED_PHOTOS_NOTE = ("**Held-out photo items are not independent today:** the held-out visits reuse development "
                      "photos (p-002 uses c-001's 12 photos; c-003 and p-003 share 5 photos with c-001), so held-out "
                      "numbers for Image items partly repeat development numbers. Transcript items are independent.")


def write_report(out: Path, visits: list[dict], expected_by_visit: dict[str, dict], label: str,
                 testcases: Path = TESTCASES) -> dict:
    splits = {"Development": [v for v in visits if not v["heldOut"]],
              "Held-out": [v for v in visits if v["heldOut"]], "All": visits}
    totals = {name: sum_visits(vs) for name, vs in splits.items()}
    ok = [v for v in visits if "error" not in v]
    recs = [r for v in ok for r in v["items"]]
    failed = len(visits) - len(ok)
    try:
        where = testcases.resolve().relative_to(REPO_ROOT.resolve()).as_posix()
    except ValueError:
        where = str(testcases)

    lines = [f"# Evaluation report {out.name}", "",
             (f"{len(visits)} test visits from `{where}/`, pipeline run from the LLM cache only (zero new-spend "
             "budget). Scored items are the ones listed in each `expected.json`; an item the pipeline did not output "
             "is **not answered**, never counted as right. Held-out visits are kept apart from development visits."),
             "", "## Headline", "", "| Metric | Development | Held-out | All |", "|---|---|---|---|"]
    rows = {name: headline_rows(t) for name, t in totals.items()}
    for i, (metric, _) in enumerate(rows["All"]):
        lines.append(f"| {metric} | {rows['Development'][i][1]} | {rows['Held-out'][i][1]} | {rows['All'][i][1]} |")
    lines.append("")
    if failed:
        lines += [f"**Metrics exclude {failed} failed visits** (see Per visit).", ""]
    lines += [SHARED_PHOTOS_NOTE, ""]

    by_type, by_kind = defaultdict(list), defaultdict(list)
    for v in ok:
        for r in v["items"]:
            by_type[r["type"]].append(r)
            by_kind[v["kind"]].append(r)
    lines += group_table("Per item type (all visits)", dict(sorted(by_type.items())))
    lines += group_table("Per test kind (all visits)", dict(sorted(by_kind.items())))

    lines += ["## Per visit", "", "| " + " | ".join(PER_VISIT_COLUMNS) + " |",
              "|" + "---|" * len(PER_VISIT_COLUMNS)]
    for v in visits:
        split = "held-out" if v["heldOut"] else "dev"
        if "error" in v:
            cells = [v["visit"], v["kind"], split, f"**failed: {v['error']}**"]
            lines.append("| " + " | ".join(cells + [""] * (len(PER_VISIT_COLUMNS) - len(cells))) + " |")
            continue
        a, run = aggregate(v["items"]), v["run"]
        fl = v["flags"]
        cells = [v["visit"], v["kind"], split, f"{a['answered']}/{a['scored']}", f"{a['fullyRight']}",
                 f"{a['invented']}/{a['atRiskAnswered']}", f"{sum(f['found'] for f in fl)}/{len(fl)}",
                 f"{v['evidence']['valid']}/{v['evidence']['checked']}",
                 f"{len(v['extra'])} ({sum(e['status'] == 'filled' for e in v['extra'])})",
                 f"{run['llmCalls']} ({run['cacheHits']})", f"{run['refusedCalls']}", f"{len(run['contractErrors'])}"]
        lines.append("| " + " | ".join(cells) + " |")
    lines.append("")

    lines += ["## Inventions", ""]
    inv = [(v, r) for v in ok for r in v["items"] if r["invented"]]
    lines += [f"- {v['visit']} `{r['itemId'][:8]}` {r['title']}: status {r['status']}"
              f"{' (must not fill)' if r['mustNotFill'] else ''}" for v, r in inv] or ["None."]
    lines += ["", "## Answered with an error (wrong status, choice or text, or extra / missed photos)", ""]
    wrong = [(v, r, describe(r, expected_by_visit[v["visit"]])) for v in ok for r in v["items"] if r["answered"]]
    lines += [f"- {v['visit']} `{r['itemId'][:8]}` {r['type']} {r['title']}: {d}" for v, r, d in wrong if d] or ["None."]
    lines += ["", "## Missed flags", ""]
    missed = [(v, f) for v in ok for f in v["flags"] if not f["found"]]
    lines += [f"- {v['visit']}: {', '.join(f['keywords'])}"
              + (f" (keyword found in {', '.join(f['keywordOnly'])}, but on other items)" if f["keywordOnly"] else "")
              for v, f in missed] or ["None."]
    lines += ["", "## Not answered", ""]
    why = defaultdict(int)
    for r in recs:
        if r["listed"] and not r["answered"]:
            why[(r["type"], r["whyNotAnswered"])] += 1
    lines += [f"- {n} {t} items: {w}" for (t, w), n in sorted(why.items())] or ["None."]
    lines += ["", "## Output items not in the key (not scored)", ""]
    lines += [f"- {v['visit']}: " + ", ".join(f"`{e['itemId'][:8]}` {e['title']} ({e['status']})" for e in v["extra"])
              for v in ok if v["extra"]] or ["None."]
    lines += ["", "## Invalid evidence", ""]
    lines += [f"- {v['visit']}: {x}" for v in ok for x in v["evidence"]["invalid"]] or ["None."]
    lines.append("")
    (out / "report.md").write_text("\n".join(lines), encoding="utf-8")

    metrics = {"label": label, "createdAt": datetime.now().isoformat(timespec="seconds"), "totals": totals,
               "visits": visits}
    (out / "metrics.json").write_text(json.dumps(metrics, indent=1, ensure_ascii=False), encoding="utf-8")
    return totals


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--only", default="", help="comma-separated substrings of visit folder names")
    ap.add_argument("--label", default="")
    ap.add_argument("--testcases", type=Path, default=TESTCASES)
    args = ap.parse_args(argv)

    folders = sorted(p for p in args.testcases.iterdir() if (p / "expected.json").is_file() and not p.name.startswith("_"))
    if args.only:
        wanted = [w.strip() for w in args.only.split(",") if w.strip()]
        folders = [p for p in folders if any(w in p.name for w in wanted)]
    if not folders:
        sys.exit("No test visits found.")
    out = RESULTS / f"{datetime.now():%Y%m%d-%H%M%S}-eval{'-' + args.label if args.label else ''}"
    out.mkdir(parents=True, exist_ok=True)

    visits, expected = [], {}
    for folder in folders:
        print(f"running {folder.name} ...", flush=True)
        result, exp = run_one(folder, out / "runs")
        visits.append(result)
        if exp is not None:
            expected[folder.name] = exp
    totals = write_report(out, visits, expected, args.label, args.testcases)
    print((out / "report.md").read_text(encoding="utf-8"))
    print(f"Wrote {out.relative_to(REPO_ROOT)}")
    return 1 if any(t["visitsFailed"] for t in totals.values()) else 0


if __name__ == "__main__":
    raise SystemExit(main())
