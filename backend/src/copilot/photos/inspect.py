"""Photo inspector (task B4, stage 4): read checklist facts from the photos into the Fact Store.

For every usable photo whose triage categories have photo topics (`CATEGORY_TOPICS`), the strong vision model is
asked ONLY those topics (`prompts/inspect.md`, structured output `InspectVLM`). Code then:
- turns each answer into a `FactIn` (kind `observed` / `absent_observed`, `estimated` for distances judged by eye),
  with the photo, the region and the photo quality as evidence, and writes it through `store.record_fact`;
- gives every digit read (meter number and readings, main fuse label, cabinet number) a second, independent read by
  the cheap model on a crop of the region (`prompts/digit_read.md`), recorded as `ocr` evidence. The resolver only
  trusts photo digits when the two reads agree (docs/FACT_STORE.md section 7);
- infers `meter_cabinet.replacement_needed` from the condition signs (topics.json: "inferred by code");
- closes the inspector's open questions that a photo said it cannot answer ("cover closed"): they become consultant
  follow-ups instead of a guess.

Model and effort (escalation, `rungs_for`): sol at low effort first; sol at xhigh effort is the stronger step.
Photos with printed digits and degraded photos in required slots go to xhigh directly; other photos in required slots
go to xhigh when the low answer is unsure, the model saw blur, darkness or glare on the subject, or the call failed.
After an escalation xhigh wins on every topic it answered; the low answer is kept on topics xhigh left open. When
xhigh fails, the low answer (if any) is used.

A failed or refused call never fails the visit: the photo is listed in the report and gives no facts.
Which model and why: docs/DECISIONS.md (2026-12-11, vision models; 2026-12-12, photo inspector; 2026-12-12, xhigh).
"""
from __future__ import annotations

import hashlib
from collections.abc import Mapping
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Literal

from PIL import Image, ImageOps
from pydantic import BaseModel, Field

from copilot.config import settings
from copilot.fusion import FactStore
from copilot.fusion.models import PhotoIssue
from copilot.fusion.topics import Topic, TopicCatalog
from copilot.llm import BudgetExceeded, LLMConfigError, Prompt, Rung, Step, context_map, load_prompt, run_cascade
from copilot.photos.models import Confidence, PhotoAnalysis
from copilot.photos.panels import PanelChecker, PanelVerdict, panel_checker

STAGE = "photo_inspector"
PROMPTS = Path(__file__).parent / "prompts"

# Which topics a photo of each category can answer. Vocabulary only (topics.json x photo_categories.json), no
# checklist ids. A photo is asked the union over its primary and secondary categories.
CATEGORY_TOPICS: dict[str, list[str]] = {
    "roof_overview": ["roof.tile_type", "roof.obstacle", "roof.asbestos_suspect", "pv_existing.present",
                      "solar_thermal.present", "property.type"],
    "roof_tile_closeup": ["roof.tile_type", "roof.asbestos_suspect"],
    "solar_thermal": ["solar_thermal.present", "solar_thermal.collector_count", "pv_existing.present"],
    "existing_pv": ["pv_existing.present", "solar_thermal.present"],
    "meter_cabinet_open": ["meter_cabinet.condition_sign", "meter_cabinet.number", "meter.number"],
    "meter_reading": ["meter.number", "meter.reading_1_8_0", "meter.reading_2_8_0"],
    "service_connection_box": ["scb.main_fuse_rating", "scb.cover_closed", "scb.pv_sticker_visible"],
    "heating_system": ["heating.type", "hot_water.system"],
    "heating_nameplate": ["heating.type", "heating.brand_model", "heating.power_kw", "heating.install_year"],
    "hot_water_heater": ["hot_water.system", "hot_water.tank_volume_l"],
    "hp_indoor_location": ["hp_indoor.note"],
    "hp_outdoor_location": ["hp_outdoor.note", "hp_outdoor.distance_to_neighbour_m"],
    "scaffolding_area": ["property.scaffolding_possible", "property.scaffolding_note"],
    "wallbox": ["wallbox_existing.present"],
}

# Judged by eye from a photo: never `observed` (which would outrank a tape measure's neighbour)
ESTIMATED_TOPICS = {"hp_outdoor.distance_to_neighbour_m"}

# What the second read is told to look for (no value from the first read: the reads must be independent)
DIGIT_WHAT = {
    "meter.number": "the meter's serial number printed on its front plate",
    "meter.reading_1_8_0": "the meter reading in kWh for register 1.8.0 (energy drawn from the grid)",
    "meter.reading_2_8_0": "the meter reading in kWh for register 2.8.0 (energy fed into the grid)",
    "scb.main_fuse_rating": "the main fuse rating on the service connection box, for example 3 x 35 A",
    "meter_cabinet.number": "the meter cabinet's number or label",
}

# Below 0.5 (ResolveSettings.min_confidence) a claim is needs_human: a lone medium read goes to a human (decided with
# the user, DECISIONS 2026-12-12); two independent sources that agree (two photos, or a photo and the talk) combine
# above 0.5 and can fill.
CERTAINTY_CONFIDENCE = {"high": 0.85, "medium": 0.45, "low": 0.2}  # two low reads (0.36) still do not fill

# Domain rule (docs/DOMAIN.md, meter cabinet): old signs mean replacement is likely
OLD_CABINET_SIGNS = {"wooden_board", "screw_fuses", "no_free_meter_space", "ferraris_meter", "no_rcd", "damaged_wiring"}
MODERN_CABINET_SIGNS = {"din_rail_breakers", "free_meter_space", "touch_protection"}

# Panel facts are corrected by the panel check (copilot.photos.panels): topic -> the kind it means
PANEL_TOPICS = {"pv_existing.present": "pv", "solar_thermal.present": "solar_thermal"}
PANEL_DETAIL_TOPICS = {"solar_thermal.collector_count": "solar_thermal"}

CROP_PAD = 0.15  # extra margin around a region before the second read
CROP_MIN_PX = 256

# Escalation (decided with the user, DECISIONS 2026-12-12). Measured on the 46 catalog photos: xhigh read 3/3 meter
# readings (low: 2 + 1 caught by the second read) at about 3x the cost; gpt-5.5-pro was no better at 25x.
XHIGH = "xhigh"
OUTPUT_TOKENS = {None: 6000, XHIGH: 16000}  # xhigh reasoning truncated one answer at 6000
# Subject problems that more reasoning can help with. Not partial_view or obstructed: on whole-roof photos they are
# normal and escalated 28 of 46 photos in the dry run.
ESCALATE_ISSUES = {"blur", "dark", "reflection", "overexposed", "finger"}


# ---------------------------------------------------------------------------------- what the model returns
# No defaults: structured outputs need every field present.

class InspectRegion(BaseModel):
    x: float
    y: float
    w: float
    h: float


class InspectFact(BaseModel):
    topic: str = Field(description="One topic key from the list")
    value: str = Field(description="true/false, one listed value, a number, or the characters as printed")
    seen: Literal["present", "absent"]
    certainty: Confidence
    region: InspectRegion | None
    what_shows_it: str = Field(description="One short factual sentence, at most 160 characters")


class NotDeterminable(BaseModel):
    topic: str
    reason: str = Field(description="Why the photo cannot answer it, at most 100 characters")


class InspectVLM(BaseModel):
    facts: list[InspectFact]
    not_determinable: list[NotDeterminable]
    subject_issues: list[PhotoIssue]


class DigitRead(BaseModel):
    readable: bool
    value: str
    certainty: Confidence


# ---------------------------------------------------------------------------------- report

@dataclass
class PhotoReport:
    file: str
    topics: list[str]
    recorded: list[str] = field(default_factory=list)
    """Fact ids written (vision and second-read facts)."""
    refused: list[str] = field(default_factory=list)
    """Answers the write gate refused or code dropped, with the reason."""
    not_determinable: list[dict[str, str]] = field(default_factory=list)
    second_reads: list[dict[str, Any]] = field(default_factory=list)
    error: str | None = None
    steps: list[dict[str, Any]] = field(default_factory=list)
    """One entry per model call of the escalation (rung, effort, cost, why it escalated)."""
    panel_check: str | None = None
    """The panel check's verdict when the photo claimed PV modules or solar collectors."""
    usd: float = 0.0
    cache_hit: bool = False

    def dump(self) -> dict[str, Any]:
        return {"file": self.file, "topics": self.topics, "recorded": self.recorded, "refused": self.refused,
                "notDeterminable": self.not_determinable, "secondReads": self.second_reads, "error": self.error,
                "panelCheck": self.panel_check, "steps": self.steps,
                "usd": round(self.usd, 5), "cacheHit": self.cache_hit}


@dataclass
class InspectReport:
    photos: list[PhotoReport]
    skipped: list[dict[str, str]]
    inferred: list[str]
    unanswerable: list[dict[str, str]]

    def dump(self) -> dict[str, Any]:
        return {"photos": [p.dump() for p in self.photos], "skipped": self.skipped, "inferred": self.inferred,
                "unanswerable": self.unanswerable, "summary": self.summary()}

    def summary(self) -> dict[str, Any]:
        return {"inspected": len(self.photos), "skipped": len(self.skipped),
                "facts": sum(len(p.recorded) for p in self.photos),
                "refused": sum(len(p.refused) for p in self.photos),
                "secondReads": sum(len(p.second_reads) for p in self.photos),
                "failed": [p.file for p in self.photos if p.error],
                "escalated": [p.file for p in self.photos if any(s.get("escalatedBecause") for s in p.steps)],
                "xhigh": sum(any(s.get("effort") == XHIGH for s in p.steps) for p in self.photos),
                "unanswerable": len(self.unanswerable), "usd": round(sum(p.usd for p in self.photos), 4)}


# ---------------------------------------------------------------------------------- planning (code only)

def topics_for(analysis: PhotoAnalysis) -> list[str]:
    """Topics to ask for one photo: union over its categories, in a stable order. Unusable photos get none."""
    if analysis.quality.usable == "unusable":
        return []
    out: list[str] = []
    for cat in analysis.categories or [analysis.category]:
        for t in CATEGORY_TOPICS.get(cat, []):
            if t not in out:
                out.append(t)
    return out


def topic_table(topics: list[str], catalog: TopicCatalog) -> str:
    rows = []
    for key in topics:
        t = catalog.get(key)
        if t is None:
            continue
        allowed = ", ".join(t.values) if t.values else (t.unit or "")
        kind = "yes/no" if t.value_type == "bool" else t.value_type
        if t.multi and t.value_type == "enum":
            kind += " (several values possible)"
        rows.append(f"- {t.key} | {kind} | {allowed} | {t.notes or ''}".rstrip(" |"))
    return "\n".join(rows)


def inspect_prompt(analysis: PhotoAnalysis, topics: list[str], catalog: TopicCatalog) -> Prompt:
    base = load_prompt(PROMPTS / "inspect.md")
    text = base.text.replace("{categories}", ", ".join(analysis.categories or [analysis.category]))
    return Prompt(base.name, base.version, text.replace("{topics}", topic_table(topics, catalog)))


def digit_prompt(topic: str) -> Prompt:
    base = load_prompt(PROMPTS / "digit_read.md")
    return Prompt(base.name, base.version, base.text.replace("{what}", DIGIT_WHAT.get(topic, f"the value of {topic}")))


# ---------------------------------------------------------------------------------- answers -> facts (code only)

def photo_quality(analysis: PhotoAnalysis, vlm: InspectVLM) -> list[str]:
    """Issues that spoil this photo's facts: what the strong model saw on the subject, plus the code gates' dark and
    overexposed (measured, not judged). Triage issues the model did not confirm are not copied: luna's quality
    recall and precision are low (DECISIONS 2026-12-11)."""
    out = list(dict.fromkeys(vlm.subject_issues))
    out += [i for i in analysis.quality.issues if i in {"dark", "overexposed"} and i not in out]
    return out


def to_fact_in(f: InspectFact, topic: Topic, file: str, quality: list[str], model: str, version: str) -> dict | None:
    """One model answer as a FactIn dict, or None when it carries no fact (an 'absent' number or text)."""
    absent = f.seen == "absent"
    if absent and topic.value_type in {"number", "text", "id"}:
        return None  # "looked and not there" means nothing for a reading or a note
    if topic.key in ESTIMATED_TOPICS:
        kind = "estimated"
    else:
        kind = "absent_observed" if absent else "observed"
    value: Any = f.value.strip()
    if topic.value_type == "bool" and absent:
        value = False
    region = None
    if f.region is not None:
        r = f.region
        # clamp both corners, so a box that pokes out of the image keeps its far edge
        x0, y0 = max(0.0, min(r.x, 1.0)), max(0.0, min(r.y, 1.0))
        x1, y1 = max(0.0, min(r.x + r.w, 1.0)), max(0.0, min(r.y + r.h, 1.0))
        x, y, w, h = x0, y0, x1 - x0, y1 - y0
        if w > 0.005 and h > 0.005:
            region = {"x": round(x, 4), "y": round(y, 4), "w": round(w, 4), "h": round(h, 4)}
    ev: dict[str, Any] = {"type": "photo", "file": file, "note": f.what_shows_it[:200]}
    if region:
        ev["region"] = region
    return {"topic": topic.key, "value": value, "kind": kind, "evidence": [ev], "photoQuality": quality,
            "confidence": CERTAINTY_CONFIDENCE[f.certainty],
            "extractedBy": {"stage": STAGE, "promptVersion": version, "model": model}}


def crop(path: Path, region: dict | None, out_dir: Path, sha: str) -> Path:
    """PNG crop of `region` (fractions) with a margin, at least CROP_MIN_PX on the short side when the photo
    allows. Lossless and deterministic, so the vision cache key stays stable. No region: the whole photo."""
    out_dir.mkdir(parents=True, exist_ok=True)
    tag = "full" if region is None else "_".join(f"{region[k]:.4f}" for k in "xywh")
    out = out_dir / f"{sha[:16]}_{hashlib.sha1(tag.encode()).hexdigest()[:10]}.png"
    if out.is_file():
        return out
    with Image.open(path) as im:
        im = ImageOps.exif_transpose(im).convert("RGB")
        if region is not None:
            W, H = im.size
            x0, y0 = (region["x"] - CROP_PAD * region["w"]) * W, (region["y"] - CROP_PAD * region["h"]) * H
            x1 = (region["x"] + region["w"] * (1 + CROP_PAD)) * W
            y1 = (region["y"] + region["h"] * (1 + CROP_PAD)) * H
            cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
            half_w, half_h = max((x1 - x0) / 2, CROP_MIN_PX / 2), max((y1 - y0) / 2, CROP_MIN_PX / 2)
            box = (max(0, round(cx - half_w)), max(0, round(cy - half_h)), min(W, round(cx + half_w)),
                   min(H, round(cy + half_h)))
            im = im.crop(box)
        im.save(out, format="PNG", optimize=False)
    return out


def adjust_for_panels(facts: list[InspectFact], v: PanelVerdict, asked: set[str]) -> tuple[list[InspectFact], list[str]]:
    """Pure code: correct the PV / solar thermal facts of one photo with the panel check's verdict.

    - The verdict's kind (or both kinds): its presence fact is kept or added, an 'absent' fact on it is dropped.
    - The other kind, or no panels: a 'present' fact on that topic (and its collector count) is dropped.
    - Unclear: the photo shows panels of an unknown kind. Its 'absent' facts on both kinds are dropped, and both kinds
      get a 'present' fact at low certainty (present facts and counts are lowered). A low 'present' still conflicts
      with other photos' 'absent' (topics.json, presence), so an unclear photo can never be outvoted into a
      confident "no PV"; alone it is below min_confidence and goes to a human.
    Returns the facts to record and the reasons for what was dropped."""
    shown = {"pv", "solar_thermal"} if v.kind == "both" else {v.kind}
    out, dropped = [], []
    for f in facts:
        kind = PANEL_TOPICS.get(f.topic) or PANEL_DETAIL_TOPICS.get(f.topic)
        if kind is None:
            out.append(f)
        elif v.kind == "unclear":
            if f.seen == "absent":
                dropped.append(f"{f.topic}=absent: panels of unclear kind are visible ({v.text()})")
            else:
                out.append(f.model_copy(update={"certainty": "low",
                                                "what_shows_it": f"{f.what_shows_it} ({v.text()})"[:200]}))
        elif kind in shown:
            if f.topic in PANEL_TOPICS and f.seen == "absent":
                dropped.append(f"{f.topic}=absent: {v.text()}")
            else:
                out.append(f)
        elif f.seen == "present":
            dropped.append(f"{f.topic}={f.value}: {v.text()}")
        else:
            out.append(f)
    unclear = v.kind == "unclear"
    for topic, kind in PANEL_TOPICS.items():
        if (unclear or kind in shown) and topic in asked and not any(f.topic == topic and f.seen == "present"
                                                                     for f in out):
            out.append(InspectFact(topic=topic, value="true", seen="present", certainty="low" if unclear else "high",
                                   region=None, what_shows_it=v.text()[:200]))
    return out, dropped


# ---------------------------------------------------------------------------------- escalation (code only)

def rungs_for(analysis: PhotoAnalysis, topics: list[str], required: bool) -> list[Rung]:
    """Which calls to make, in order. Printed digits need pixels; everything else is read at the triage size (about
    half the image tokens). The xhigh rung uses the same image as the low one: only the reasoning effort changes.

    - digits (meter, main fuse label): xhigh first, low only if xhigh fails;
    - required slot, photo degraded by triage (blur, dark, glare...): the same;
    - required slot otherwise: low first, xhigh when `doubts` finds a reason;
    - not in a required slot: low only."""
    digits = any(t in DIGIT_WHAT for t in topics)
    size: dict[str, Any] = {"long_side": 1536, "detail": "high"} if digits else {"long_side": 1024, "detail": "auto"}
    low, xhigh = Rung("sol-low", strong=True, **size), Rung("sol-xhigh", strong=True, effort=XHIGH, **size)
    if digits or (required and analysis.quality.usable == "degraded"):
        return [xhigh, low]
    return [low, xhigh] if required else [low]


def doubts(vlm: InspectVLM, asked: set[str]) -> str | None:
    """Why a low-effort answer is not good enough (None: accept it): an answer below high certainty, or blur,
    darkness or glare the model saw on the subject. A topic the photo cannot show ("cover closed") is no reason."""
    why = []
    unsure = sorted({f.topic for f in vlm.facts if f.topic in asked and f.certainty != "high"})
    if unsure:
        why.append("unsure about " + ", ".join(unsure))
    issues = [i for i in dict.fromkeys(vlm.subject_issues) if i in ESCALATE_ISSUES]
    if issues:
        why.append("subject " + ", ".join(issues))
    return "; ".join(why) or None


def merge_answers(low: InspectVLM, stronger: InspectVLM) -> InspectVLM:
    """xhigh wins on every topic it answered; low's facts stay on topics xhigh left open (xhigh abstains more often:
    on the catalog it kept 4 tile types where low had 7 right ones). Subject issues come from the stronger look."""
    answered = {f.topic for f in stronger.facts}
    facts = list(stronger.facts) + [f for f in low.facts if f.topic not in answered]
    known = {f.topic for f in facts}
    return InspectVLM(facts=facts, not_determinable=[n for n in stronger.not_determinable if n.topic not in known],
                      subject_issues=list(stronger.subject_issues))


def inspect_judge(rungs: list[Rung], asked: set[str]):
    """An xhigh answer, or the last rung's answer, is always accepted; a low answer only without doubts."""
    def judge(steps: list[Step]) -> str | None:
        if steps[-1].rung.effort == XHIGH or len(steps) == len(rungs):
            return None
        return doubts(steps[-1].parsed, asked)
    return judge


# ---------------------------------------------------------------------------------- run

def inspect_photo(analysis: PhotoAnalysis, path: Path, topics: list[str], store: FactStore, llm: Any,
                  crop_dir: Path, lock: Any, panel_check: PanelChecker | None = None,
                  required: bool = True) -> PhotoReport:
    rep = PhotoReport(file=analysis.file, topics=topics)
    prompt = inspect_prompt(analysis, topics, store.catalog)
    asked = set(topics)
    rungs = rungs_for(analysis, topics, required)

    def call(rung: Rung):
        try:
            return llm.vision_json(stage="inspect", prompt=prompt, image_path=path, schema=InspectVLM,
                                   strong=rung.strong, effort=rung.effort, long_side=rung.long_side,
                                   detail=rung.detail, max_output_tokens=OUTPUT_TOKENS[rung.effort])
        except BudgetExceeded as e:
            if rung is rungs[0]:
                raise
            raise RuntimeError(f"not asked: {e}") from e  # keep the answer we already have

    try:
        res = run_cascade(rungs, call, inspect_judge(rungs, asked))
    except (BudgetExceeded, LLMConfigError) as e:
        rep.error = f"not inspected: {e}"
        return rep
    rep.steps = [s.summary() for s in res.steps]
    rep.usd += res.usd
    step = res.accepted or res.last_answer
    if step is None or step.result is None:
        rep.error = "inspector call failed: " + "; ".join(s.error or "" for s in res.steps)[:300]
        return rep
    r = step.result
    rep.cache_hit = all(s.result.cache_hit for s in res.steps if s.result is not None)
    vlm: InspectVLM = r.parsed
    earlier = [s for s in res.steps if s is not step and s.result is not None]
    if step.rung.effort == XHIGH and earlier:
        vlm = merge_answers(earlier[0].parsed, vlm)
    quality = photo_quality(analysis, vlm)
    rep.not_determinable = [{"topic": n.topic, "reason": n.reason} for n in vlm.not_determinable if n.topic in asked]

    facts = list(vlm.facts)
    if panel_check is not None and any(f.topic in PANEL_TOPICS and f.topic in asked and f.seen == "present"
                                       for f in facts):
        try:
            verdict = panel_check(path)
        except Exception as e:  # noqa: BLE001 - an unchecked kind goes to a human, never trusted
            verdict = PanelVerdict("unclear", f"panel check failed: {type(e).__name__}")
        rep.panel_check = verdict.text()
        facts, dropped = adjust_for_panels(facts, verdict, asked)
        rep.refused += dropped

    for f in facts:
        topic = store.catalog.get(f.topic)
        if f.topic not in asked or topic is None:
            rep.refused.append(f"{f.topic}: not asked for this photo")
            continue
        fi = to_fact_in(f, topic, analysis.file, quality, r.model, prompt.version)
        if fi is None:
            continue
        with lock:
            res = store.record_fact(fi)
        if not res.ok:
            rep.refused.append(f"{f.topic}={f.value!r}: " + "; ".join(res.reasons))
            continue
        rep.recorded.append(res.fact_id)
        if topic.compare == "exact_id" and f.seen == "present":
            rep.second_reads.append(_second_read(analysis, path, fi, store, llm, crop_dir, lock, rep))
    return rep


def _second_read(analysis: PhotoAnalysis, path: Path, fi: dict, store: FactStore, llm: Any, crop_dir: Path,
                 lock: Any, rep: PhotoReport) -> dict[str, Any]:
    """Independent read of the same digits by the default model, on a crop. Recorded as `ocr` evidence only when
    the crop is fully legible; the resolver compares it with the vision read."""
    topic = fi["topic"]
    region = fi["evidence"][0].get("region")
    out: dict[str, Any] = {"topic": topic, "firstRead": fi["value"], "region": region}
    try:
        img = crop(path, region, crop_dir, analysis.sha256)
        prompt = digit_prompt(topic)
        r = llm.vision_json(stage="inspect_digits", prompt=prompt, image_path=img, schema=DigitRead,
                            long_side=1536, detail="high", max_output_tokens=2000)
    except Exception as e:  # noqa: BLE001 - an unconfirmed read stays needs_human
        out["error"] = f"{type(e).__name__}: {e}"[:200]
        return out
    rep.usd += r.usd
    rep.cache_hit = rep.cache_hit and r.cache_hit
    d: DigitRead = r.parsed
    out.update({"secondRead": d.value if d.readable else None, "certainty": d.certainty, "model": r.model})
    if not d.readable or not d.value.strip():
        out["result"] = "not legible on the crop: the digits stay unconfirmed (needs_human)"
        return out
    ev = {"type": "ocr", "file": analysis.file, "note": f"second read on a crop by {r.model}"}
    if region:
        ev["region"] = region
    ocr_in = {**fi, "value": d.value.strip(), "evidence": [ev], "confidence": CERTAINTY_CONFIDENCE[d.certainty],
              "extractedBy": {"stage": f"{STAGE}:second_read", "promptVersion": prompt.version, "model": r.model}}
    with lock:
        res = store.record_fact(ocr_in)
    if res.ok:
        rep.recorded.append(res.fact_id)
        out["factId"] = res.fact_id
    else:
        out["refused"] = "; ".join(res.reasons)
    return out


def infer_cabinet_replacement(store: FactStore) -> list[str]:
    """`meter_cabinet.replacement_needed` from observed condition signs (docs/DOMAIN.md): any old sign -> yes; two
    or more modern signs and no old one -> no; otherwise nothing (not_sure is for a human, not a rule). Kind
    `inferred` ranks last, so the consultant's own statement always wins. Returns the fact ids written."""
    written = []
    for claim in store.claims("meter_cabinet.condition_sign"):
        if claim.status != "resolved" or not claim.value:
            continue
        signs = set(claim.value) if isinstance(claim.value, list) else {claim.value}
        old, modern = signs & OLD_CABINET_SIGNS, signs & MODERN_CABINET_SIGNS
        if old:
            value, why = "yes", f"old cabinet signs seen: {', '.join(sorted(old))}"
        elif len(modern) >= 2:
            value, why = "no", f"only modern cabinet signs seen: {', '.join(sorted(modern))}"
        else:
            continue
        files = sorted({e.file for fid in claim.fact_ids if (f := store.fact(fid)) for e in f.evidence if e.file})
        res = store.record_fact({
            "entity": claim.entity, "topic": "meter_cabinet.replacement_needed", "value": value, "kind": "inferred",
            "evidence": [{"type": "photo", "file": f, "note": why} for f in files], "confidence": 0.7,
            "extractedBy": {"stage": f"{STAGE}:rules", "promptVersion": "code"},
        })
        if res.ok:
            written.append(res.fact_id)
    return written


def close_unanswerable(store: FactStore, reports: list[PhotoReport]) -> list[dict[str, str]]:
    """Inspector questions that the photos said they cannot answer become consultant follow-ups, with the reason.

    A question is closed only when (1) it is about the entity the inspector writes to (`<type>:main`), (2) no photo
    gave a fact on that entity and topic (one photo saying "too small" never overrides another that shows it), and
    (3) every candidate photo the question names said it cannot answer (no candidates: any photo saying so is enough).
    """
    why: dict[str, list[str]] = {}
    said_no: dict[str, set[str]] = {}
    for rep in reports:
        for n in rep.not_determinable:
            why.setdefault(n["topic"], []).append(f"{rep.file}: {n['reason']}")
            said_no.setdefault(n["topic"], set()).add(rep.file)
    closed = []
    for q in store.open_questions("inspector"):
        topic = store.catalog.get(q.topic)
        if q.topic not in why or topic is None or q.entity != topic.default_entity():
            continue
        if any(f.source == "photo" and f.status == "active" for f in store.facts_for(q.entity, q.topic)):
            continue
        if q.candidate_photos and not set(q.candidate_photos) <= said_no[q.topic]:
            continue
        note = "; ".join(why[q.topic])[:400]
        store.mark_unanswerable(q.id, note)
        closed.append({"question": q.id, "topic": q.topic, "note": note})
    return closed


def run(analyses: list[PhotoAnalysis], store: FactStore, photo_paths: Mapping[str, Path], llm: Any, *,
        workers: int = 4, crop_dir: Path | None = None, panel_check: PanelChecker | None = None,
        required_files: set[str] | None = None) -> InspectReport:
    """Inspect every usable photo that has photo topics; write facts; infer; close unanswerable questions.

    `required_files`: photos placed in a required checklist slot (they may escalate to xhigh, see `rungs_for`).
    None treats every photo as required (the catalog eval has no checklist)."""
    import threading

    lock = threading.Lock()
    panel_check = panel_check or panel_checker(llm)
    crop_dir = crop_dir or settings.copilot_cache_dir.parent / "crops"
    todo, skipped = [], []
    for a in analyses:
        topics = topics_for(a)
        if a.quality.usable == "unusable":
            skipped.append({"file": a.file, "why": "unusable photo (a retake is flagged instead)"})
        elif not topics:
            skipped.append({"file": a.file, "why": f"no photo topics for categories {', '.join(a.categories or [a.category])}"})
        elif a.file not in photo_paths:
            skipped.append({"file": a.file, "why": "photo file not found"})
        else:
            todo.append((a, topics))
    with ThreadPoolExecutor(max_workers=max(1, workers)) as pool:
        reports = list(context_map(pool, lambda t: inspect_photo(t[0], Path(photo_paths[t[0].file]), t[1], store, llm,
                                                         crop_dir, lock, panel_check,
                                                         required_files is None or t[0].file in required_files),
                                    todo))
    inferred = infer_cabinet_replacement(store)
    unanswerable = close_unanswerable(store, reports)
    return InspectReport(reports, skipped, inferred, unanswerable)
