"""The vision-model half of photo triage (task B2): one structured call per photo through `copilot.llm`.

Use: `triage.run(photos, classify=model_classifier())`. The category list in the prompt is read from
contracts/photo_categories.json at runtime, so it is part of the prompt text and of the cache key.
"""
from __future__ import annotations

from pathlib import Path
from typing import Literal

from copilot.llm import LLM, Prompt, load_prompt
from copilot.photos.models import TriageVLM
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
