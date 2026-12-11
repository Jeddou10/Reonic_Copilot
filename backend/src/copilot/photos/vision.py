"""The vision-model half of photo triage (task B2): one structured call per photo through `copilot.llm`.

Use: `triage.run(photos, classify=model_classifier())`. The category list in the prompt is read from
contracts/photo_categories.json at runtime, so it is part of the prompt text and of the cache key.
"""
from __future__ import annotations

from pathlib import Path
from typing import Literal

from copilot.llm import LLM, CascadeResult, Prompt, Rung, Step, load_prompt, run_cascade
from copilot.photos.models import TriageVLM
from copilot.photos.quality import DARK_MAX_MEAN_BRIGHTNESS, QualityMetrics, code_gates, compute_metrics
from copilot.photos.taxonomy import prompt_table
from copilot.photos.triage import Classification, Classifier

PROMPT_PATH = Path(__file__).parent / "prompts" / "triage.md"


def triage_prompt() -> Prompt:
    base = load_prompt(PROMPT_PATH)
    return Prompt(base.name, base.version, base.text.replace("{categories}", prompt_table()))


def model_classifier(llm: LLM | None = None, detail: Literal["low", "high", "auto"] = "auto") -> Classifier:
    llm = llm or LLM()
    prompt = triage_prompt()

    def classify(path: Path) -> Classification:
        r = llm.vision_json(stage="triage", prompt=prompt, image_path=path, schema=TriageVLM, detail=detail,
                            max_output_tokens=4000)
        return Classification(vlm=r.parsed, model=r.model, prompt_version=prompt.version,
                              meta={"cacheHit": r.cache_hit, "usd": r.usd, "originalUsd": r.original_usd,
                                    "inputTokens": r.input_tokens, "outputTokens": r.output_tokens,
                                    "reasoningTokens": r.reasoning_tokens, "latencyS": r.latency_s})

    return classify


# ---------------------------------------------------------------------------------- escalation cascade
# luna -> second luna read -> sol -> sol with more reasoning and a bigger image -> human (docs/DECISIONS.md).

TRIAGE_RUNGS = [
    Rung("luna"),
    Rung("luna-second-read", effort="medium"),
    Rung("sol", strong=True),
    Rung("sol-max", strong=True, effort="medium", long_side=1536, detail="high"),
]


SECOND_READ = "second cheap read (always) to check agreement"


def _doubt(reads: list[TriageVLM], metrics: QualityMetrics) -> str | None:
    """Why two cheap reads of one photo cannot be trusted, or None. Plain rules, unit-tested."""
    if len(reads) < 2:
        return "only one cheap read answered"
    a, b = reads[0], reads[1]
    _, code_unusable, _ = code_gates(metrics)
    reasons = []
    if a.primary_category != b.primary_category:
        reasons.append(f"luna reads disagree ({a.primary_category} vs {b.primary_category})")
    if a.confidence != "high" or b.confidence != "high":
        reasons.append(f"luna not sure (confidence {a.confidence}/{b.confidence})")
    if not code_unusable:  # code is certain about its unusable gates; no model needed for quality then
        if a.usable != b.usable:
            reasons.append(f"quality reads disagree ({a.usable} vs {b.usable})")
        if "unusable" in (a.usable, b.usable):
            reasons.append("a retake would be asked: confirm with the strong model")
        if metrics.brightness_mean < DARK_MAX_MEAN_BRIGHTNESS and "good" in (a.usable, b.usable):
            reasons.append("code measures dark, model says good")
    return "; ".join(reasons) or None


def triage_judge(metrics: QualityMetrics):
    def judge(steps: list[Step]) -> str | None:
        last = steps[-1]
        cheap = [s.parsed for s in steps if not s.rung.strong and s.parsed is not None]
        if not last.rung.strong:
            if sum(not s.rung.strong for s in steps) == 1:
                return SECOND_READ
            return _doubt(cheap, metrics)
        v: TriageVLM = last.parsed
        return None if v.confidence == "high" else f"strong model not sure (confidence {v.confidence})"
    return judge


def _final_vlm(res: CascadeResult) -> tuple[TriageVLM, bool]:
    """The answer triage keeps, and whether a human must check it. Cheap primaries the strong model did not choose
    stay as secondary categories, so the slot assigner still sees them."""
    cheap = [s.parsed for s in res.steps if not s.rung.strong and s.parsed is not None]
    accepted = res.accepted
    if accepted is not None and not accepted.rung.strong:
        first = cheap[0]
        extra = [c for r in cheap[1:] for c in r.secondary_categories]
        return first.model_copy(update={"secondary_categories": _dedupe(first.secondary_categories + extra,
                                                                          first.primary_category)}), False
    shown = (accepted or res.last_answer).parsed
    extra = [r.primary_category for r in cheap]
    vlm = shown.model_copy(update={"secondary_categories": _dedupe(shown.secondary_categories + extra,
                                                                     shown.primary_category)})
    if accepted is None:
        vlm = vlm.model_copy(update={"confidence": "low"})
    return vlm, accepted is None


def _dedupe(cats: list[str], primary: str) -> list[str]:
    out: list[str] = []
    for c in cats:
        if c != primary and c not in out:
            out.append(c)
    return out[:2]


def cascade_classifier(llm: LLM | None = None, rungs: list[Rung] | None = None) -> Classifier:
    """Triage with the escalation cascade. Most photos stop after the two cheap reads."""
    llm = llm or LLM()
    prompt = triage_prompt()
    rungs = rungs or TRIAGE_RUNGS

    def classify(path: Path) -> Classification:
        metrics = compute_metrics(path)

        def call(r: Rung):
            return llm.vision_json(stage="triage", prompt=prompt, image_path=path, schema=TriageVLM, detail=r.detail,
                                   long_side=r.long_side, max_output_tokens=4000, strong=r.strong, effort=r.effort)

        res = run_cascade(rungs, call, triage_judge(metrics))
        if res.last_answer is None:
            raise RuntimeError("every rung failed: " + "; ".join(s.error or "" for s in res.steps))
        vlm, needs_human = _final_vlm(res)
        final = res.accepted or res.last_answer
        escalations = [f"after {s.rung.name}: {s.escalated_because}" for s in res.steps
                       if s.escalated_because and s.escalated_because != SECOND_READ]
        notes = [f"cascade {e}" for e in escalations]
        if needs_human:
            notes.append("needs human: no model was sure about this photo, category and quality are only shown")
        meta = {"cacheHit": all(s.result is None or s.result.cache_hit for s in res.steps), "usd": res.usd,
                "originalUsd": res.original_usd, "steps": [s.summary() for s in res.steps],
                "acceptedRung": res.accepted.rung.name if res.accepted else None,
                "inputTokens": sum(s.result.input_tokens for s in res.steps if s.result),
                "outputTokens": sum(s.result.output_tokens for s in res.steps if s.result),
                "reasoningTokens": sum(s.result.reasoning_tokens for s in res.steps if s.result),
                "latencyS": sum(s.result.latency_s for s in res.steps if s.result)}
        return Classification(vlm=vlm, model=final.result.model, prompt_version=prompt.version, meta=meta,
                              notes=notes, escalations=escalations, needs_human=needs_human)

    return classify
