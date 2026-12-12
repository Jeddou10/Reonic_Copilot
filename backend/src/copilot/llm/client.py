"""The only code that talks to OpenAI. Skill: llm-calls.

`LLM.vision_json` reads an image; `LLM.transcribe_audio` converts a recording to original-language text.
Every call goes: cache -> budget guard -> OpenAI (with retries) -> cost log -> cache. Every call (also a cache hit)
is traced to Langfuse when configured (copilot.llm.tracing): model, prompt version, tokens, cost, latency, and the
content. Content switches: COPILOT_TRACE_IMAGES (vision: the photo or only its name) and COPILOT_TRACE_TEXT
(`text_json`: the transcript payload and the parsed output; `transcribe_audio`: the transcript). Both default to on
because all test data is fictional; set COPILOT_TRACE_TEXT=0 for real customer data. The recording and its file
name are never traced.
"""
from __future__ import annotations

import json
import time
from collections.abc import Callable
from dataclasses import dataclass
from hashlib import sha256
from math import isfinite
from pathlib import Path
from typing import Any, Generic, Literal, TypeVar

from pydantic import BaseModel, ValidationError

from copilot.config import Settings
from copilot.config import settings as default_settings
from copilot.llm.audio import AudioText, TranscriptionError, audio_duration_s, read_audio
from copilot.llm.cache import DiskCache, request_key
from copilot.llm.cost import BudgetExceeded, CostLog, estimate_usd
from copilot.llm.images import DEFAULT_JPEG_QUALITY, DEFAULT_LONG_SIDE, data_url, downscale_jpeg, file_sha256
from copilot.llm.prompts import Prompt
from copilot.llm.tracing import Tracer

T = TypeVar("T", bound=BaseModel)
ResponseT = TypeVar("ResponseT")

RETRIES = 3
REASONING_EFFORTS = ("none", "minimal", "low", "medium", "high", "xhigh")
BACKOFF_S = 2.0


def redacted(value: Any) -> dict[str, Any]:
    """What a trace shows instead of transcript text when COPILOT_TRACE_TEXT=0: sizes, never the text."""
    if isinstance(value, str):
        return {"redacted": True, "characters": len(value)}
    if isinstance(value, dict):
        return {"redacted": True, **{k: len(v) for k, v in value.items() if isinstance(v, list | dict | str)}}
    return {"redacted": True}


class LLMConfigError(RuntimeError):
    """Missing key, model name or price in .env."""


class LLMTextError(RuntimeError):
    """The text request failed or did not return a complete structured response."""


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
    def __init__(self, cfg: Settings | None = None, client: Any = None, tracer: Tracer | None = None, *,
                 reserve_text: bool = False):
        self.cfg = cfg or default_settings
        self._client = client  # injected in tests; created lazily otherwise
        self.cache = DiskCache(self.cfg.copilot_cache_dir)
        self.costs = CostLog(self.cfg.copilot_cache_dir / "cost_log.jsonl")
        self.tracer = tracer or Tracer(self.cfg)
        self.reserve_text = reserve_text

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

        if not all(isfinite(p) and p > 0 for p in (price_in, price_out)):  # NaN would make the cost NaN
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
            resp = self._call_with_retries(lambda: self.client.responses.parse(**kwargs))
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

    def text_json(
        self, *, stage: str, prompt: Prompt, payload: dict, schema: type[T], max_output_tokens: int | None = None,
        cache_only: bool = False,
    ) -> LLMResult[T]:
        """Run structured text extraction. Source text is untrusted input, not instructions or trace metadata."""

        model = self.cfg.copilot_text_model
        if not model:
            raise LLMConfigError("COPILOT_TEXT_MODEL is empty in .env")
        if max_output_tokens is None:
            max_output_tokens = self.cfg.copilot_text_max_output_tokens
        key = request_key(kind="text_json_v1", model=model, prompt=prompt.name, version=prompt.version,
                          instructions=prompt.text, payload=payload, schema=schema.model_json_schema(),
                          max_output_tokens=max_output_tokens)
        log = {"stage": stage, "model": model, "prompt": f"{prompt.name}@{prompt.version}"}
        # What the model read, as role-labelled messages (Langfuse renders them as a chat), never as metadata.
        # COPILOT_TRACE_TEXT=0: the payload (transcript text) is replaced by its size.
        user = json.dumps(payload, ensure_ascii=False, indent=1)
        if not self.cfg.copilot_trace_text:
            user = f"[redacted (COPILOT_TRACE_TEXT=0): {len(user)} characters, keys {sorted(payload)}]"
        trace = {"name": f"{stage}:{prompt.name}", "model": model, "version": prompt.version,
                 "input": [{"role": "system", "content": prompt.text}, {"role": "user", "content": user}],
                 "metadata": {**log, "schema": schema.__name__},
                 "model_parameters": {"max_output_tokens": max_output_tokens}}
        if (hit := self.cache.get(key)) is not None:
            result = schema.model_validate(hit["parsed"])
            self.costs.append({**log, "cacheHit": True, "usd": 0.0, "inputTokens": 0, "outputTokens": 0})
            with self.tracer.generation(**trace) as gen:
                gen.record(output=self._trace_text(hit["parsed"]), cacheHit=True)
            return LLMResult(result, True, 0.0, model, original_usd=hit["usd"])

        if cache_only:
            raise BudgetExceeded("No cached structured text result matches this request.")
        pin, pout = self.cfg.copilot_text_price_in_per_m, self.cfg.copilot_text_price_out_per_m
        if not all(isfinite(p) and p > 0 for p in (pin, pout)):
            raise LLMConfigError("Set COPILOT_TEXT_PRICE_IN_PER_M and COPILOT_TEXT_PRICE_OUT_PER_M in .env")
        reserve = 0.0
        if self.reserve_text:
            request = prompt.text + json.dumps(payload, ensure_ascii=False) + json.dumps(schema.model_json_schema())
            reserve = estimate_usd(len(request.encode()) + 2048, max_output_tokens, pin, pout)
        self.costs.check_budget(min(self.cfg.copilot_budget_usd, self.cfg.copilot_machine_budget_usd), estimated_usd=reserve)
        with self.tracer.generation(**trace) as gen:  # an exception marks it ERROR
            return self._text_call(gen, model, prompt, payload, schema, max_output_tokens, key, log, pin, pout,
                                   reserve=reserve)

    def _text_call(self, gen: Any, model: str, prompt: Prompt, payload: dict, schema: type[T],
                   max_output_tokens: int, key: str, log: dict, pin: float, pout: float,
                   *, reserve: float = 0.0) -> LLMResult[T]:
        from openai import APIConnectionError, InternalServerError, OpenAIError

        start = time.perf_counter()
        try:
            resp = self._call_with_retries(lambda: self.client.responses.parse(
                model=model, instructions=prompt.text, input=json.dumps(payload, ensure_ascii=False, sort_keys=True),
                text_format=schema, max_output_tokens=max_output_tokens, store=False,
            ), retry_ambiguous=not self.reserve_text)
        except (OpenAIError, ValidationError) as exc:
            if reserve and isinstance(exc, (APIConnectionError, InternalServerError, ValidationError)):
                self.costs.append({**log, "cacheHit": False, "ok": False, "usd": reserve, "chargeUncertain": True})
            raise LLMTextError(f"Structured text request failed ({type(exc).__name__}).") from exc
        latency = round(time.perf_counter() - start, 2)
        parsed = getattr(resp, "output_parsed", None)
        status = getattr(resp, "status", "completed")
        ok = status == "completed" and isinstance(parsed, schema)
        incomplete = getattr(getattr(resp, "incomplete_details", None), "reason", None)
        usage = getattr(resp, "usage", None)
        tin = int(getattr(usage, "input_tokens", 0) or 0)
        tout = int(getattr(usage, "output_tokens", 0) or 0)
        usd = estimate_usd(tin, tout, pin, pout)
        self.costs.append({**log, "cacheHit": False, "usd": usd, "inputTokens": tin, "outputTokens": tout,
                           "latencyS": latency, "ok": ok, "maxOutputTokens": max_output_tokens,
                           **({"incomplete": incomplete} if incomplete else {})})
        gen.record(output=self._trace_text(parsed.model_dump(mode="json")) if ok else None,
                   input_tokens=tin, output_tokens=tout,
                   usd=usd, cacheHit=False, latencyS=latency, **({"incomplete": incomplete} if incomplete else {}))
        if not ok:
            if incomplete == "max_output_tokens":
                raise LLMTextError(f"The answer was cut off at {max_output_tokens} output tokens; raise "
                                   "COPILOT_TEXT_MAX_OUTPUT_TOKENS or use smaller windows.")
            raise LLMTextError("The model refused or returned no complete structured result.")
        self.cache.put(key, {"parsed": parsed.model_dump(mode="json"), "usd": usd})
        return LLMResult(parsed, False, usd, model, tin, tout, original_usd=usd, latency_s=latency)

    def transcribe_audio(
        self, *, audio_path: Path, prompt: Prompt, languages: tuple[str, ...] = (), cache_only: bool = False,
    ) -> LLMResult[AudioText]:
        """Read one completed note with the GPT-Transcribe file protocol. No translation or text rewriting."""

        model = self.cfg.copilot_stt_model
        if not model:
            raise LLMConfigError("COPILOT_STT_MODEL is empty in .env")
        suffix, data = read_audio(Path(audio_path))
        key = request_key(kind="audio_text_v1", model=model, sha256=sha256(data).hexdigest(), suffix=suffix,
                          prompt_name=prompt.name, prompt_version=prompt.version, prompt_text=prompt.text,
                          languages=languages)
        log = {"stage": "voice_note", "model": model, "prompt": f"{prompt.name}@{prompt.version}"}
        # Only the audio's type and length go to Langfuse, not the recording or its original file name. The transcript
        # is the trace output unless COPILOT_TRACE_TEXT=0.
        trace = {"name": f"voice_note:{prompt.name}", "model": model, "version": prompt.version,
                 "input": {"audio": f"note{suffix}", "prompt": prompt.text, "languages": list(languages)},
                 "metadata": log}

        if (hit := self.cache.get(key)) is not None:
            self.costs.append({**log, "cacheHit": True, "usd": 0.0, "latencyS": 0,
                               "audioSeconds": hit["audioSeconds"]})
            with self.tracer.generation(**trace) as gen:
                gen.record(output=self._trace_text(hit["parsed"]), cacheHit=True, audioSeconds=hit["audioSeconds"])
            return LLMResult(AudioText.model_validate(hit["parsed"]), True, 0.0, model, original_usd=hit["usd"])

        if cache_only:
            raise BudgetExceeded("No cached transcript matches this audio and these settings; --cache-only is set.")
        price = self.cfg.copilot_stt_price_per_min
        if not isfinite(price) or price <= 0:
            raise LLMConfigError("Set COPILOT_STT_PRICE_PER_MIN in .env so the budget guard works")
        seconds = audio_duration_s(data)
        usd = seconds / 60 * price
        self.costs.check_budget(min(self.cfg.copilot_budget_usd, self.cfg.copilot_machine_budget_usd), estimated_usd=usd)

        # Bytes make the payload reusable on retry. The original filename stays local.
        kwargs: dict[str, Any] = {"file": (f"note{suffix}", data), "model": model, "response_format": "json",
                                  "prompt": prompt.text}
        if languages:
            kwargs["languages"] = list(languages)
        with self.tracer.generation(**trace) as gen:  # an exception marks it ERROR
            return self._audio_call(gen, kwargs, log, usd, seconds, model, key)

    def _audio_call(self, gen: Any, kwargs: dict[str, Any], log: dict, usd: float, seconds: float, model: str,
                    key: str) -> LLMResult[AudioText]:
        from openai import APIConnectionError, InternalServerError, OpenAIError

        start = time.perf_counter()
        try:
            resp = self._call_with_retries(
                lambda: self.client.audio.transcriptions.create(**kwargs), retry_ambiguous=False,
            )
        except OpenAIError as exc:
            # A timed-out request may have reached the model; do not automatically send the audio again.
            if isinstance(exc, (APIConnectionError, InternalServerError)):
                self.costs.append({**log, "cacheHit": False, "usd": usd, "audioSeconds": seconds,
                                   "latencyS": round(time.perf_counter() - start, 2), "ok": False,
                                   "chargeUncertain": True})
            raise TranscriptionError(f"Speech-to-text request failed ({type(exc).__name__}).") from exc
        latency = round(time.perf_counter() - start, 2)
        text = getattr(resp, "text", None)
        ok = isinstance(text, str) and bool(text.strip())
        self.costs.append({**log, "cacheHit": False, "usd": usd, "latencyS": latency, "audioSeconds": seconds,
                           "ok": ok})
        gen.record(output=self._trace_text(text) if ok else None, usd=usd, cacheHit=False, latencyS=latency, audioSeconds=seconds)
        if not isinstance(text, str) or not text.strip():
            raise TranscriptionError("No transcript was returned. Listen to the note or record it again.")
        codes = [getattr(language, "code", None) for language in (getattr(resp, "languages", None) or [])]
        parsed = AudioText(text=text, languages=list(dict.fromkeys(c for c in codes if isinstance(c, str) and c)))
        self.cache.put(key, {"parsed": parsed.model_dump(), "audioSeconds": seconds, "usd": usd})
        return LLMResult(parsed, False, usd, model, original_usd=usd, latency_s=latency)

    # ------------------------------------------------------------------ internals

    def _trace_text(self, output: Any) -> Any:
        """A text or audio call's output as the trace shows it: as is, or only its sizes when COPILOT_TRACE_TEXT=0."""
        return output if self.cfg.copilot_trace_text else redacted(output)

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

    def _call_with_retries(self, call: Callable[[], ResponseT], *, retry_ambiguous: bool = True) -> ResponseT:
        import openai

        transient: tuple[type[Exception], ...] = (openai.RateLimitError,)
        if retry_ambiguous:
            transient += (openai.APIConnectionError, openai.APITimeoutError, openai.InternalServerError)
        for attempt in range(RETRIES):
            try:
                return call()
            except transient:
                if attempt == RETRIES - 1:
                    raise
                time.sleep(BACKOFF_S * (2 ** attempt))
        raise AssertionError("unreachable")
