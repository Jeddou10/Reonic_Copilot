"""run.json `contractErrors` also covers the Fact Store snapshot (fact_store.json vs contracts/fact_store.schema.json).

Offline runs on generated photos, no model calls.
"""
from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pytest
from PIL import Image

from copilot import pipeline
from copilot.config import REPO_ROOT
from copilot.fusion import FactStore
from copilot.pipeline import VisitInput, fact_store_errors, run_visit
from copilot.refine import refine

CHECKLIST = REPO_ROOT / "data" / "raw" / "checklist" / "checklist.example.en.json"
pytestmark = pytest.mark.skipif(not CHECKLIST.exists(), reason="run scripts/setup_data.py first")

# a fact without the required `kind` and with an evidence type outside the enum
BAD_FACT = {"id": "f-bad", "entity": "house:main", "topic": "roof.tile_type", "value": "slate",
            "evidence": [{"type": "fax"}], "confidence": 0.9, "status": "active", "extractedBy": "test"}


def visit(tmp_path: Path) -> VisitInput:
    rng = np.random.default_rng(1)
    files = []
    for name in ("a.jpg", "b.jpg"):
        Image.fromarray(rng.integers(60, 200, (240, 320, 3), dtype=np.uint8)).save(tmp_path / name)
        files.append(tmp_path / name)
    return VisitInput(visit_id="fs1", checklist=json.loads(CHECKLIST.read_text(encoding="utf-8")), photos=files)


@pytest.fixture
def broken_snapshot(monkeypatch):
    original = FactStore.snapshot

    def snapshot(self, *args, **kwargs):
        snap = original(self, *args, **kwargs)
        return {**snap, "facts": [*snap["facts"], BAD_FACT]}

    monkeypatch.setattr(FactStore, "snapshot", snapshot)


def fs_errors(run: dict) -> list[str]:
    return [e for e in run["contractErrors"] if e.startswith("fact_store: ")]


def test_valid_snapshot_has_no_errors(tmp_path):
    res = run_visit(visit(tmp_path), mode="offline", out_root=tmp_path / "runs")
    assert fact_store_errors(res.store) == [] and res.run["contractErrors"] == []


def test_broken_snapshot_is_reported_and_the_run_completes(tmp_path, broken_snapshot):
    res = run_visit(visit(tmp_path), mode="offline", out_root=tmp_path / "runs")
    errors = fs_errors(res.run)
    assert any(e.startswith("fact_store: facts/") and "'kind' is a required property" in e for e in errors)
    assert any("evidence/0/type" in e and "'fax'" in e for e in errors)
    assert pipeline.contract_errors(res.filled) == []  # the FilledChecklist itself is still valid
    saved = json.loads((res.run_dir / "run.json").read_text(encoding="utf-8"))
    assert saved["contractErrors"] == res.run["contractErrors"] and (res.run_dir / "fact_store.json").is_file()


def test_refine_reports_a_broken_snapshot(tmp_path, monkeypatch):
    first = run_visit(visit(tmp_path), mode="offline", out_root=None)
    assert first.run["contractErrors"] == []
    original = FactStore.snapshot
    monkeypatch.setattr(FactStore, "snapshot", lambda self, *a, **k: {**original(self, *a, **k), "facts": [BAD_FACT]})
    new, _ = refine(first, [], mode="offline", out_root=tmp_path / "runs")
    assert any(e.startswith("fact_store: facts/0") for e in fs_errors(new.run))
    assert new.run_dir.name.endswith("-refine")


def test_a_failing_check_never_crashes_the_run(tmp_path, monkeypatch):
    monkeypatch.setattr(pipeline, "FACT_STORE_SCHEMA_PATH", tmp_path / "missing.schema.json")
    res = run_visit(visit(tmp_path), mode="offline", out_root=None)
    assert len(fs_errors(res.run)) == 1 and "could not be validated" in fs_errors(res.run)[0]
