"""Offline synthetic smoke benchmark, not a held-out accuracy estimate.

Run from backend: uv run python ../eval/benchmark_grounding.py
"""
from __future__ import annotations

import json
from time import perf_counter
from math import ceil

from copilot.fusion import FactStore, VisitContext
from copilot.fusion.items import ItemTopicMap
from copilot.fusion.models import ItemTopicLink
from copilot.grounding import LiveVerifier


def metrics(rows: list[tuple[tuple, tuple]], latency_ms: list[float], api_cost_usd: float) -> dict:
    """Compare status AND value, not just whether a field was filled."""
    tp = sum(expected == actual and expected[0] == "filled" for expected, actual in rows)
    accepted = sum(actual[0] == "filled" for _, actual in rows)
    supported = sum(expected[0] == "filled" for expected, _ in rows)
    conflicts = sum(expected[0] == "conflict" for expected, _ in rows)
    detected = sum(expected[0] == actual[0] == "conflict" for expected, actual in rows)
    samples = sorted(latency_ms)
    return {
        "verificationPrecision": tp / accepted if accepted else None,
        "verificationRecall": tp / supported if supported else None,
        "conflictRecall": detected / conflicts if conflicts else None,
        "p95UpdateLatencyMs": round(samples[ceil(.95 * len(samples)) - 1], 3) if samples else None,
        "apiCostUsdPerVisit": api_cost_usd,
    }


def run() -> dict:
    ctx = VisitContext.from_transcript_json({"segments": [
        {"text": "There is no solar thermal system.", "speaker": "A", "timeSeconds": 1},
        {"text": "The roof pitch is thirty-five degrees.", "speaker": "A", "timeSeconds": 2},
    ]}, photos=["solar.jpg"])
    store = FactStore(ctx)
    store.set_speaker("A", "homeowner")
    items = [
        {"id": "solar", "type": "Radio", "parts": [{"id": "yes", "text": "Yes"}, {"id": "no", "text": "No"}]},
        {"id": "count", "type": "Freetext", "parts": []},
        {"id": "pitch", "type": "Freetext", "parts": []},
    ]
    mapping = ItemTopicMap([
        ItemTopicLink(item_id="solar", item_type="Radio", topics=["solar_thermal.present"],
                      value_map={"true": "yes", "false": "no"}),
        ItemTopicLink(item_id="count", item_type="Freetext", topics=["solar_thermal.collector_count"]),
        ItemTopicLink(item_id="pitch", item_type="Freetext", topics=["roof.pitch_deg"]),
    ])
    live = LiveVerifier(store, mapping, items)
    rows, durations = [], []

    def step(action, expected):
        start = perf_counter()
        action()
        durations.append((perf_counter() - start) * 1000)
        actual = live.snapshot()["items"]
        for item, label in expected.items():
            answer = actual[item]
            value = answer["value"] or {}
            observed = tuple(value["partIds"]) if "partIds" in value else value.get("text")
            rows.append((label, (answer["status"], observed)))

    def fact(topic, value, kind, evidence):
        return live.submit_fact({"topic": topic, "value": value, "kind": kind, "evidence": [evidence],
                                 "confidence": .95, "extractedBy": {"stage": "benchmark"}})

    step(lambda: fact("solar_thermal.present", False, "stated",
                      {"type": "transcript", "segments": [0], "quote": "There is no solar thermal system."}),
         {"solar": ("filled", ("no",))})
    step(lambda: fact("solar_thermal.collector_count", 2, "observed", {"type": "photo", "file": "solar.jpg"}),
         {"solar": ("conflict", None), "count": ("conflict", None)})
    step(lambda: live.submit_correction("solar_thermal.present", True, author="planner"),
         {"solar": ("filled", ("yes",)), "count": ("filled", "solar_thermal.collector_count: 2")})
    step(lambda: fact("roof.pitch_deg", 40, "stated",
                      {"type": "transcript", "segments": [1], "quote": "The roof pitch is thirty-five degrees."}),
         {"pitch": ("missing", None)})
    step(lambda: fact("roof.pitch_deg", 35, "stated",
                      {"type": "transcript", "segments": [1], "quote": "The roof pitch is thirty-five degrees."}),
         {"pitch": ("filled", "roof.pitch_deg: 35")})
    return {"scope": "synthetic smoke benchmark; no model, not production accuracy",
            "labelledDecisions": len(rows), "updateSamples": len(durations),
            "metrics": metrics(rows, durations, api_cost_usd=0.0)}


if __name__ == "__main__":
    print(json.dumps(run(), indent=2))
