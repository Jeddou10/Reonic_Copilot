"""Cost log (one JSON line per call) and the budget guard that reads it.

The eval reports cost per visit from this log. The guard sums uncached spend on this machine only.
"""
from __future__ import annotations

import json
import threading
from pathlib import Path
from typing import Any


class BudgetExceeded(RuntimeError):
    """Raised before an uncached call once the spend limit is reached."""


def estimate_usd(input_tokens: int, output_tokens: int, price_in_per_m: float, price_out_per_m: float) -> float:
    return (input_tokens * price_in_per_m + output_tokens * price_out_per_m) / 1_000_000


class CostLog:
    def __init__(self, path: Path):
        self.path = Path(path)
        self._lock = threading.Lock()

    def append(self, record: dict[str, Any]) -> None:
        with self._lock:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            with self.path.open("a", encoding="utf-8") as f:
                f.write(json.dumps(record, ensure_ascii=False) + "\n")

    def records(self) -> list[dict[str, Any]]:
        if not self.path.exists():
            return []
        out = []
        for line in self.path.read_text(encoding="utf-8").splitlines():
            if line.strip():
                try:
                    out.append(json.loads(line))
                except json.JSONDecodeError:
                    continue
        return out

    def total_usd(self) -> float:
        return sum(float(r.get("usd", 0.0)) for r in self.records() if not r.get("cacheHit"))

    def check_budget(self, limit_usd: float, *, estimated_usd: float = 0.0) -> None:
        spent = self.total_usd()
        if spent >= limit_usd or spent + estimated_usd > limit_usd:
            raise BudgetExceeded(
                f"LLM spend on this machine is {spent:.4f} USD, next call estimated at {estimated_usd:.4f} USD, "
                f"limit {limit_usd:.4f} USD "
                "(min of COPILOT_BUDGET_USD and COPILOT_MACHINE_BUDGET_USD). Cached calls still work."
            )
