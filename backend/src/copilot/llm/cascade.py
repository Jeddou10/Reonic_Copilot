"""Escalation cascade: ask the cheap model first and go up a rung only when code says the answer is not good enough.

A rung is one way to ask: default or strong model, a reasoning effort, an image size. After every rung a `judge`
(plain code, written by the stage) looks at all answers so far and returns either None ("accept the last answer")
or the reason to escalate. When every rung is used up and the judge is still not satisfied, the result has no
accepted step: the stage must then say `needs_human`, never pick an answer (AGENTS.md: flag, never invent).

Why not the model's own confidence alone: on the 48 catalog photos luna said "high" for 44 photos, including 7 of
its 9 wrong first choices. Disagreement between two cheap reads is the better signal (docs/DECISIONS.md).
"""
from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any, Literal

from copilot.llm.client import LLMConfigError, LLMResult
from copilot.llm.cost import BudgetExceeded
from copilot.llm.images import DEFAULT_LONG_SIDE


@dataclass(frozen=True)
class Rung:
    name: str
    strong: bool = False
    effort: str | None = None
    """None = the tier's reasoning effort from .env."""
    long_side: int = DEFAULT_LONG_SIDE
    detail: Literal["low", "high", "auto"] = "auto"


@dataclass
class Step:
    rung: Rung
    result: LLMResult | None
    error: str | None = None
    escalated_because: str | None = None
    """Set when this answer was not accepted and the next rung was asked."""

    @property
    def parsed(self) -> Any:
        return self.result.parsed if self.result is not None else None

    def summary(self) -> dict[str, Any]:
        r = self.result
        return {"rung": self.rung.name, "model": r.model if r else None, "effort": self.rung.effort,
                "longSide": self.rung.long_side, "cacheHit": r.cache_hit if r else None,
                "usd": round(r.usd, 6) if r else 0.0, "originalUsd": round(r.original_usd, 6) if r else 0.0,
                "error": self.error, "escalatedBecause": self.escalated_because}


@dataclass
class CascadeResult:
    steps: list[Step] = field(default_factory=list)
    accepted: Step | None = None
    """None: no rung satisfied the judge -> the stage reports needs_human."""

    @property
    def last_answer(self) -> Step | None:
        """The strongest rung that answered (for showing what was seen, never as a silent final answer)."""
        return next((s for s in reversed(self.steps) if s.result is not None), None)

    @property
    def usd(self) -> float:
        return sum(s.result.usd for s in self.steps if s.result is not None)

    @property
    def original_usd(self) -> float:
        return sum(s.result.original_usd for s in self.steps if s.result is not None)

    @property
    def escalations(self) -> list[str]:
        return [f"{s.rung.name}: {s.escalated_because}" for s in self.steps if s.escalated_because]


Call = Callable[[Rung], LLMResult]
Judge = Callable[[list[Step]], str | None]


def run_cascade(rungs: list[Rung], call: Call, judge: Judge) -> CascadeResult:
    """Ask rung by rung until `judge` accepts. A failed call escalates; budget and config errors stop everything."""
    out = CascadeResult()
    for rung in rungs:
        try:
            step = Step(rung, call(rung))
        except (BudgetExceeded, LLMConfigError):
            raise
        except Exception as exc:  # noqa: BLE001 - a failed rung is a reason to try the next one
            step = Step(rung, None, error=f"{type(exc).__name__}: {exc}"[:300])
        out.steps.append(step)
        reason = f"call failed ({step.error})" if step.result is None else judge(out.steps)
        if reason is None:
            out.accepted = step
            return out
        step.escalated_because = reason
    return out
