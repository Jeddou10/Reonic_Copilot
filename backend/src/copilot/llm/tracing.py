"""Langfuse tracing for the pipeline's own model calls. Off unless both Langfuse keys are set in .env.

Claude Code agent sessions are traced by the per-machine `langfuse-observability` plugin (not in this repo).
This module covers the other half: every `copilot.llm` call becomes a Langfuse *generation* with prompt, photo,
parsed output, tokens, our USD estimate and latency. Wrap one visit in `tracer.run(...)` to see all its calls as
one trace, grouped by session (the visit id). What content is sent is decided by the callers (copilot.llm.client,
copilot.pipeline) from COPILOT_TRACE_IMAGES and COPILOT_TRACE_TEXT; set COPILOT_TRACE_TEXT=0 for real customer data.

    llm = LLM()
    with llm.tracer.run("visit", session_id=visit_id):
        with llm.tracer.span("triage"):
            ...stages call llm.vision_json(...)

`copilot.pipeline.run_visit` does this for every visit: one trace per visit, one span per stage. Worker threads
do not inherit the caller's context, so stages that call the model from a thread pool use `context_map`.

Tracing must never break or slow the pipeline: when the SDK is missing, keys are absent or Langfuse fails, every
method turns into a no-op and the first error is logged once.
"""
from __future__ import annotations

import contextvars
import logging
from collections.abc import Callable, Iterable, Iterator
from concurrent.futures import Executor
from contextlib import ExitStack, contextmanager
from typing import Any, TypeVar

from copilot.config import Settings

log = logging.getLogger(__name__)
T = TypeVar("T")
R = TypeVar("R")


class Observation:
    """Handle yielded by `Tracer.generation` and `Tracer.run`. Safe to use when tracing is off."""

    def __init__(self, obs: Any, tracer: Tracer):
        self._obs = obs
        self._tracer = tracer

    def update(self, **kwargs: Any) -> None:
        if self._obs is None:
            return
        try:
            self._obs.update(**kwargs)
        except Exception as e:  # noqa: BLE001 - tracing never breaks a pipeline run
            self._tracer._warn(e)

    def record(self, *, output: Any, input_tokens: int = 0, output_tokens: int = 0, usd: float = 0.0,
               **metadata: Any) -> None:
        """Finish a generation: output, token usage, our cost estimate (overrides Langfuse's price table)."""
        self.update(output=output, usage_details={"input": input_tokens, "output": output_tokens},
                    cost_details={"total": usd}, metadata=metadata or None)


class Tracer:
    def __init__(self, cfg: Settings, client: Any = None):
        self.cfg = cfg
        self._lf = client  # a Langfuse client; injected in tests
        self._warned = False
        self.enabled = client is not None or self._configured()
        if self.enabled and self._lf is None:
            self._lf = self._make_client()
            self.enabled = self._lf is not None

    def _configured(self) -> bool:
        c = self.cfg
        return bool(c.copilot_tracing and c.langfuse_public_key and c.langfuse_secret_key)

    def _make_client(self) -> Any:
        try:
            from langfuse import Langfuse  # imported here so tests and runs without keys never load it
        except ImportError as e:
            self._warn(e)
            return None
        try:
            return Langfuse(public_key=self.cfg.langfuse_public_key, secret_key=self.cfg.langfuse_secret_key,
                            base_url=self.cfg.langfuse_base_url, environment=self.cfg.langfuse_environment or None)
        except Exception as e:  # noqa: BLE001
            self._warn(e)
            return None

    def _warn(self, e: BaseException) -> None:
        if not self._warned:
            self._warned = True
            log.warning("Langfuse tracing disabled or failing (%s: %s); the pipeline continues untraced.",
                        type(e).__name__, e)

    # ------------------------------------------------------------------ public

    @contextmanager
    def run(self, name: str, *, session_id: str | None = None, tags: list[str] | None = None,
            metadata: dict[str, str] | None = None, input: Any = None) -> Iterator[Observation]:
        """One trace for a pipeline run (e.g. one visit); every model call inside becomes a child."""
        trace = {"trace_name": name, "session_id": session_id, "tags": tags,
                 "metadata": {k: str(v) for k, v in metadata.items()} if metadata else None}
        with self._observe(trace, name=name, as_type="chain", input=input) as obs:
            yield obs

    @contextmanager
    def span(self, name: str, *, input: Any = None, metadata: dict[str, Any] | None = None) -> Iterator[Observation]:
        """One pipeline step (a stage) inside a run; model calls made inside become its children."""
        with self._observe({}, name=name, as_type="span", input=input, metadata=metadata) as obs:
            yield obs

    @contextmanager
    def generation(self, *, name: str, model: str, input: Any, version: str | None = None,
                   metadata: dict[str, Any] | None = None,
                   model_parameters: dict[str, Any] | None = None) -> Iterator[Observation]:
        """One model call. Call `.record(...)` on the handle; an exception marks the generation as ERROR."""
        params = {k: v for k, v in (model_parameters or {}).items() if v is not None}
        with self._observe({}, name=name, as_type="generation", model=model, input=input, version=version,
                           metadata=metadata, model_parameters=params or None) as obs:
            yield obs

    def trace_ref(self) -> dict[str, str] | None:
        """{"id", "url"} of the trace open in the current context (inside `run`), or None when tracing is off. Saved
        in run.json, so later steps (Refine) can score the visit's trace."""
        if not self.enabled:
            return None
        try:
            trace_id = self._lf.get_current_trace_id()
            if not trace_id:
                return None
            url = self._lf.get_trace_url(trace_id=trace_id)
            return {"id": trace_id, **({"url": url} if url else {})}
        except Exception as e:  # noqa: BLE001
            self._warn(e)
            return None

    def score(self, trace_id: str | None, name: str, value: float, *, data_type: str = "NUMERIC",
              comment: str | None = None, metadata: dict[str, Any] | None = None) -> None:
        """Attach a score (copilot.scores) to a trace. No-op when tracing is off or there is no trace id."""
        if not self.enabled or not trace_id:
            return
        try:
            self._lf.create_score(name=name, value=value, trace_id=trace_id, data_type=data_type, comment=comment,
                                  metadata=metadata or None)
        except Exception as e:  # noqa: BLE001
            self._warn(e)

    def flush(self) -> None:
        """Send buffered events now. The SDK also flushes at interpreter exit; call this in short scripts."""
        if self.enabled:
            try:
                self._lf.flush()
            except Exception as e:  # noqa: BLE001
                self._warn(e)

    # ------------------------------------------------------------------ internals

    @contextmanager
    def _observe(self, trace: dict[str, Any], **kwargs: Any) -> Iterator[Observation]:
        """Open an observation; `trace` holds trace-level attributes passed down to every child."""
        stack = ExitStack()
        obs = None
        if self.enabled:
            try:
                obs = stack.enter_context(self._lf.start_as_current_observation(**kwargs))
                attrs = {k: v for k, v in {**trace, "user_id": self.cfg.langfuse_user_id}.items() if v}
                if attrs:
                    from langfuse import propagate_attributes

                    stack.enter_context(propagate_attributes(**attrs))
            except Exception as e:  # noqa: BLE001
                self._warn(e)
                _close_quietly(stack, self)
                stack, obs = ExitStack(), None
        handle = Observation(obs, self)
        try:
            yield handle
        except BaseException as e:
            handle.update(level="ERROR", status_message=f"{type(e).__name__}: {e}")
            _close_quietly(stack, self)
            raise
        _close_quietly(stack, self)


def context_map(pool: Executor, fn: Callable[[T], R], items: Iterable[T]) -> Iterator[R]:
    """`pool.map(fn, items)` that runs each task in a copy of the caller's context, so model calls made in worker
    threads stay children of the current trace and stage span. One copy per task: a context cannot be entered by
    two threads at once."""
    items = list(items)
    contexts = [contextvars.copy_context() for _ in items]
    return pool.map(lambda pair: pair[0].run(fn, pair[1]), zip(contexts, items, strict=True))


def _close_quietly(stack: ExitStack, tracer: Tracer) -> None:
    try:
        stack.close()
    except Exception as e:  # noqa: BLE001
        tracer._warn(e)
