"""The only code that talks to OpenAI. Skill: llm-calls.

`LLM.vision_json` sends one downscaled image and a prompt, and returns a Pydantic object (structured output).
Every call goes: cache -> budget guard -> OpenAI (with retries) -> cost log -> cache, and each call (cache hits
included) is also sent to Langfuse when tracing is configured (copilot.llm.tracing).
"""
from __future__ import annotations

import json
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Generic, Literal, TypeVar

from pydantic import BaseModel

from copilot.config import Settings
from copilot.config import settings as default_settings
from copilot.llm.cache import DiskCache, request_key
from copilot.llm.cost import CostLog, estimate_usd
from copilot.llm.images import DEFAULT_JPEG_QUALITY, DEFAULT_LONG_SIDE, data_url, downscale_jpeg, file_sha256
from copilot.llm.prompts import Prompt
from copilot.llm.tracing import Tracer

T = TypeVar("T", bound=BaseModel)

RETRIES = 3
REASONING_EFFORTS = ("none", "minimal", "low", "medium", "high", "xhigh")
BACKOFF_S = 2.0


class LLMConfigError(RuntimeError):
    """Missing key, model name or price in .env."""


@dataclass
class LLMResult(Generic[T]):
    parsed: T
    cache_hit: bool
    usd: float
    model: str
    input_tokens: int = 0
    output_tokens: int = 0
    reasoning_tokens: int = 0
    original_usd: float = 0.0
    """What the call cost when it was first made (also on cache hits), for cost-per-visit reports."""
    latency_s: float = 0.0


class LLM:
    def __init__(self, cfg: Settings | None = None, client: Any = None, tracer: Tracer | None = None):
        self.cfg = cfg or default_settings
        self._client = client  # injected in tests; created lazily otherwise
        self.cache = DiskCache(self.cfg.copilot_cache_dir)
        self.costs = CostLog(self.cfg.copilot_cache_dir / "cost_log.jsonl")
        self.tracer = tracer or Tracer(self.cfg)

    # ------------------------------------------------------------------ public

    def vision_json(
        self,
        *,
        stage: str,
        prompt: Prompt,
        image_path: Path,
        schema: type[T],
        detail: Literal["low", "high", "auto"] = "auto",
        long_side: int = DEFAULT_LONG_SIDE,
        max_output_tokens: int = 2000,
        no_cache: bool = False,
        strong: bool = False,
        effort: str | None = None,
    ) -> LLMResult[T]:
        """`strong=True` uses COPILOT_VISION_STRONG_* for critical decisions (inspector, missing-photo double-check,
        retake confirmation); the default model does routine work such as triage. See docs/DECISIONS.md.
        `effort` overrides the tier's reasoning effort for this call (escalation cascade, `copilot.llm.cascade`)."""
        model, price_in, price_out, tier_effort, env = self._vision_tier(strong)
        if effort is not None and effort not in REASONING_EFFORTS:
            raise LLMConfigError(f"unknown reasoning effort {effort!r}; use one of {REASONING_EFFORTS}")
        effort = effort or tier_effort
        image_path = Path(image_path)
        key = request_key(
            kind="vision_json", model=model, prompt_name=prompt.name, prompt_version=prompt.version,
            prompt_text=prompt.text, image_sha256=file_sha256(image_path), long_side=long_side,
            jpeg_quality=DEFAULT_JPEG_QUALITY, detail=detail, schema=schema.model_json_schema(),
            temperature=self.cfg.copilot_temperature, reasoning_effort=effort,
        )
        log = {"stage": stage, "tier": "strong" if strong else "default", "model": model, "reasoningEffort": effort, "prompt": f"{prompt.name}@{prompt.version}",
               "input": image_path.name}
        trace = {"name": f"{stage}:{prompt.name}", "model": model, "version": prompt.version,
                 "metadata": {**log, "schema": schema.__name__},
                 "model_parameters": {"detail": detail, "long_side": long_side, "max_output_tokens": max_output_tokens,
                                      "temperature": self.cfg.copilot_temperature, "reasoning_effort": effort}}

        if not no_cache and (hit := self.cache.get(key)) is not None:
            self.costs.append({**log, "cacheHit": True, "usd": 0.0, "inputTokens": 0, "outputTokens": 0, "latencyS": 0})
            with self.tracer.generation(**trace, input={"prompt": prompt.text, "image": image_path.name}) as gen:
                gen.record(output=hit["parsed"], cacheHit=True)
            return LLMResult(schema.model_validate(hit["parsed"]), True, 0.0, model,
                             int(hit.get("inputTokens", 0)), int(hit.get("outputTokens", 0)),
                             int(hit.get("reasoningTokens", 0)), float(hit.get("usd", 0.0)), float(hit.get("latencyS", 0.0)))

        if price_in <= 0 or price_out <= 0:
            raise LLMConfigError(f"Set {env}_PRICE_IN_PER_M and _OUT_PER_M in .env so the budget guard works")
        self.costs.check_budget(min(self.cfg.copilot_budget_usd, self.cfg.copilot_machine_budget_usd))

        content = [
            {"type": "input_text", "text": prompt.text},
            {"type": "input_image", "image_url": data_url(downscale_jpeg(image_path, long_side)), "detail": detail},
        ]
        kwargs: dict[str, Any] = {
            "model": model, "input": [{"role": "user", "content": content}],
            "text_format": schema, "max_output_tokens": max_output_tokens,
        }
        if self.cfg.copilot_temperature is not None:
            kwargs["temperature"] = self.cfg.copilot_temperature
        if effort:
            kwargs["reasoning"] = {"effort": effort}

        # The photo goes to Langfuse as a data URL (uploaded as media) unless COPILOT_TRACE_IMAGES=0.
        trace_input = (kwargs["input"] if self.cfg.copilot_trace_images
                       else {"prompt": prompt.text, "image": image_path.name})
        with self.tracer.generation(**trace, input=trace_input) as gen:  # an exception marks it ERROR
            t0 = time.perf_counter()
            resp = self._call_with_retries(kwargs)
            latency = round(time.perf_counter() - t0, 2)

            parsed = getattr(resp, "output_parsed", None)
            usage = getattr(resp, "usage", None)
            tin, tout = int(getattr(usage, "input_tokens", 0) or 0), int(getattr(usage, "output_tokens", 0) or 0)
            details = getattr(usage, "output_tokens_details", None)
            treason = int(getattr(details, "reasoning_tokens", 0) or 0)  # already counted (and billed) in output_tokens
            usd = estimate_usd(tin, tout, price_in, price_out)
            self.costs.append({**log, "cacheHit": False, "usd": round(usd, 6), "inputTokens": tin, "outputTokens": tout,
                               "reasoningTokens": treason, "latencyS": latency, "ok": parsed is not None})
            gen.record(output=json.loads(parsed.model_dump_json()) if parsed is not None else None,
                       input_tokens=tin, output_tokens=tout, usd=usd, cacheHit=False, latencyS=latency)
            if parsed is None:
                raise RuntimeError(f"{stage}: model returned no parseable output for {image_path.name}")
        self.cache.put(key, {"parsed": json.loads(parsed.model_dump_json()), "model": model, "reasoningEffort": effort,
                             "inputTokens": tin, "outputTokens": tout, "reasoningTokens": treason,
                             "usd": round(usd, 6), "latencyS": latency})
        return LLMResult(parsed, False, usd, model, tin, tout, treason, usd, latency)

    # ------------------------------------------------------------------ internals

    def _vision_tier(self, strong: bool) -> tuple[str, float, float, str | None, str]:
        c = self.cfg
        if strong:
            t = (c.copilot_vision_strong_model, c.copilot_vision_strong_price_in_per_m,
                 c.copilot_vision_strong_price_out_per_m, c.copilot_vision_strong_reasoning_effort,
                 "COPILOT_VISION_STRONG")
        else:
            t = (c.copilot_vision_model, c.copilot_vision_price_in_per_m, c.copilot_vision_price_out_per_m,
                 c.copilot_vision_reasoning_effort, "COPILOT_VISION")
        if not t[0]:
            raise LLMConfigError(f"{t[4]}_MODEL is empty in .env")
        return t

    @property
    def client(self) -> Any:
        if self._client is None:
            if not self.cfg.openai_api_key:
                raise LLMConfigError("OPENAI_API_KEY is empty in .env")
            from openai import OpenAI  # imported here so tests and offline runs never need a key

            self._client = OpenAI(api_key=self.cfg.openai_api_key, max_retries=0)
        return self._client

    def _call_with_retries(self, kwargs: dict[str, Any]) -> Any:
        import openai

        transient = (openai.APIConnectionError, openai.APITimeoutError, openai.RateLimitError,
                     openai.InternalServerError)
        for attempt in range(RETRIES):
            try:
                return self.client.responses.parse(**kwargs)
            except transient:
                if attempt == RETRIES - 1:
                    raise
                time.sleep(BACKOFF_S * (2 ** attempt))
        raise AssertionError("unreachable")
