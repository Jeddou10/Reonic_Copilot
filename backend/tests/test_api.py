"""A5 API (copilot.api): create a visit from uploads or a test case, run it on one worker thread, poll its status, get
the FilledChecklist with a cost-safety block, serve its photos, rebuild it after a restart. Offline: the app runs in
mode "offline" or with an injected fake run function, so no test ever makes an LLM object or a network call."""
from __future__ import annotations

import io
import json
import threading
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest
from fastapi.testclient import TestClient
from PIL import Image

from copilot import api as api_mod
from copilot import pipeline
from copilot.api import create_app
from copilot.config import REPO_ROOT
from copilot.ingest import load as load_mod

RAW_CHECKLIST = REPO_ROOT / "data" / "raw" / "checklist" / "checklist.example.en.json"
C001 = REPO_ROOT / "data" / "testcases" / "c-001-hoffmann-heatpump" / "visit.json"
needs_raw = pytest.mark.skipif(not RAW_CHECKLIST.exists() or not (REPO_ROOT / "data" / "raw" / "images").is_dir(),
                               reason="run scripts/setup_data.py first")

SEGMENTS = {"segments": [{"timeSeconds": 0.0, "speaker": "Consultant", "text": "Hello."},
                         {"timeSeconds": 4.5, "speaker": "Homeowner", "text": "The roof is tiled."}]}
CHECKLIST = {"type": "h360Offer", "blocks": [{"name": "B", "segments": [{"name": "S", "items": [
    {"id": "t1", "type": "Title", "title": "Roof"},
    {"id": "r1", "type": "Radio", "title": "Roof type", "parts": [{"id": "p1", "text": "Tile"},
                                                                {"id": "p2", "text": "Slate"}]},
    {"id": "i1", "type": "Image", "title": "Scaffolding area", "parts": [  # a title the slot map knows
        {"id": "ip1", "title": "Scaffolding area on every side of the house that needs it",
         "allowedAttachmentType": "Image", "maxAttachments": 3}]},
    {"id": "s1", "type": "Signature", "title": "Customer signature", "parts": [{"id": "sp1", "title": "Sign"}]},
]}]}]}


def jpeg(seed: int) -> bytes:
    """A small, valid, unique JPEG (noise, so two seeds never give byte-identical photos)."""
    rng = np.random.default_rng(seed)
    buf = io.BytesIO()
    Image.fromarray(rng.integers(60, 200, (120, 160, 3), dtype=np.uint8)).save(buf, format="JPEG")
    return buf.getvalue()


def as_json(data) -> bytes:
    return json.dumps(data).encode("utf-8")


@pytest.fixture(autouse=True)
def no_repo_out(tmp_path, monkeypatch):
    """Loader copies made outside the API's own folders land in tmp_path, never in the repo's out/; no model."""
    monkeypatch.setattr(load_mod, "OUT_VISITS", tmp_path / "ingest-visits")

    def no_llm(*_a, **_k):
        raise AssertionError("an API test tried to make an LLM client")

    monkeypatch.setattr(pipeline, "make_llm", no_llm)


@pytest.fixture
def default_checklist(tmp_path) -> Path:
    path = tmp_path / "default-checklist.json"
    path.write_text(json.dumps(CHECKLIST), encoding="utf-8")
    return path


def make(tmp_path: Path, default_checklist: Path | None = None, **kw) -> TestClient:
    kw.setdefault("mode", "offline")
    kw.setdefault("spend_allowed_usd", 0.0)
    return TestClient(create_app(out_root=tmp_path / "out", default_checklist=default_checklist, **kw))


def upload(client: TestClient, visit_id: str = "v1", *, photos=(1, 2), checklist=CHECKLIST, transcript=SEGMENTS,
           **extra):
    files = [("photos", (f"IMG_{i}.jpg", jpeg(i), "image/jpeg")) for i in photos]
    if checklist is not None:
        files.append(("checklist", ("checklist.json", as_json(checklist), "application/json")))
    if transcript is not None:
        files.append(("transcript", ("transcript.json", as_json(transcript), "application/json")))
    return client.post("/api/visits", data={"visitId": visit_id, **extra}, files=files)


class FakeRun:
    """Records every call; returns a minimal PipelineResult-like object; can block on an Event or raise."""

    def __init__(self, *, block: threading.Event | None = None, error: Exception | None = None):
        self.calls: list[dict] = []
        self.block, self.error = block, error
        self.started = threading.Event()

    def __call__(self, visit, *, mode, max_usd, out_root):
        self.calls.append({"visit": visit.visit_id, "mode": mode, "max_usd": max_usd, "out_root": out_root})
        self.started.set()
        if self.block is not None:
            self.block.wait(10)
        if self.error is not None:
            raise self.error
        run = {"maxUsd": max_usd, "mode": mode, "stages": [], "warnings": [], "voiceNotes": [],
               "answeredItems": 0, "checklistItems": 1, "photos": {"total": 0, "modelFailed": []},
               "llm": {"calls": 0, "cacheHits": 0, "newSpendUsd": 0.0}, "contractErrors": []}
        return SimpleNamespace(filled={"visitId": visit.visit_id, "items": {}, "flags": [], "followUps": [],
                                       "photos": [], "stats": {"durationS": 0.1}},
                               run=run, run_dir=None, visit=visit)


# ------------------------------------------------------------------------------------------------ health, create

def test_module_app_and_health(tmp_path):
    assert api_mod.app is not None
    r = make(tmp_path).get("/api/health")
    assert r.status_code == 200
    body = r.json()
    assert body["ok"] is True and body["spendAllowedUsd"] == 0 and body["pipelineVersion"] == pipeline.PIPELINE_VERSION


def test_create_visit_from_uploads(tmp_path):
    c = make(tmp_path)
    r = upload(c, "v1", meta=json.dumps({"homeowner": "Fictional Person"}))
    assert r.status_code == 201, r.text
    body = r.json()
    assert body["visitId"] == "v1" and body["status"] == "created"
    assert body["photos"] == ["IMG_1.jpg", "IMG_2.jpg"] and body["hasTranscript"] is True
    assert body["meta"] == {"homeowner": "Fictional Person"} and body["run"] is None
    manifest = json.loads((tmp_path / "out" / "visits" / "v1" / "visit.json").read_text(encoding="utf-8"))
    assert [Path(p).name for p in manifest["photos"]] == ["IMG_1.jpg", "IMG_2.jpg"]
    assert Path(manifest["checklist"]).is_file() and Path(manifest["transcript"]).is_file()
    assert manifest["latestRun"] is None
    listed = c.get("/api/visits").json()
    assert [v["visitId"] for v in listed] == ["v1"]
    assert c.get("/api/visits/v1").json()["status"] == "created"


def test_bad_uploads_give_422_with_every_problem(tmp_path):
    c = make(tmp_path)
    heic = b"\x00\x00\x00\x18ftypheic" + b"\x00" * 32
    files = [("photos", ("notes.jpg", b"this is text, not a photo", "image/jpeg")),
             ("photos", ("IMG_9.heic", heic, "image/heic")),
             ("transcript", ("t.json", as_json({"text": "free text"}), "application/json")),
             ("checklist", ("c.json", as_json(CHECKLIST), "application/json"))]
    r = c.post("/api/visits", data={"visitId": "Bad Visit"}, files=files)
    assert r.status_code == 422, r.text
    detail = r.json()["detail"]
    text = " | ".join(detail["problems"])
    assert "notes.jpg" in text and "HEIC" in text and "t.json" in text, text
    assert any("bad-visit" in w for w in detail["warnings"])
    assert not (tmp_path / "out" / "visits" / "bad-visit" / "visit.json").exists()
    assert c.get("/api/visits").json() == []


def test_missing_checklist_uses_the_default_with_a_warning(tmp_path, default_checklist):
    c = make(tmp_path, default_checklist)
    r = upload(c, "v2", checklist=None)
    assert r.status_code == 201, r.text
    assert any("default-checklist.json" in w for w in r.json()["warnings"])


def test_missing_checklist_without_a_default_is_422(tmp_path):
    r = upload(make(tmp_path, tmp_path / "nope.json"), "v3", checklist=None)
    assert r.status_code == 422 and "checklist" in " ".join(r.json()["detail"]["problems"])


def test_transcript_text_must_be_json(tmp_path):
    c = make(tmp_path)
    bad = upload(c, "v4", transcript=None, transcriptText="Consultant: hello. Homeowner: the roof is tiled.")
    assert bad.status_code == 422 and "transcript JSON" in " ".join(bad.json()["detail"]["problems"])
    ok = upload(c, "v5", transcript=None, transcriptText=json.dumps(SEGMENTS))
    assert ok.status_code == 201 and ok.json()["hasTranscript"] is True


def test_meta_must_be_a_json_object(tmp_path):
    r = upload(make(tmp_path), "v6", meta="[1, 2]")
    assert r.status_code == 422


def test_duplicate_visit_id_is_409(tmp_path):
    c = make(tmp_path)
    assert upload(c, "v1").status_code == 201
    assert upload(c, "V1").status_code == 409  # the same slug


def test_too_large_file_and_body_are_413(tmp_path):
    small = make(tmp_path, max_file_mb=0.001)  # about 1 kB per file
    r = upload(small, "big")
    assert r.status_code == 413 and "IMG_1.jpg" in r.json()["detail"]
    tiny = make(tmp_path, max_upload_mb=0.001)
    assert upload(tiny, "big2").status_code == 413


# ------------------------------------------------------------------------------------------------ run, result

def test_run_wait_gives_a_contract_valid_result_with_cost_safety(tmp_path):
    c = make(tmp_path)
    upload(c, "v1")
    r = c.post("/api/visits/v1/run?wait=true", json={})
    assert r.status_code == 200, r.text
    summary = r.json()
    assert summary["status"] == "done" and summary["error"] is None
    assert summary["run"]["contractErrors"] == [] and summary["run"]["costSafety"]["maxUsd"] == 0
    res = c.get("/api/visits/v1/result")
    assert res.status_code == 200
    body = res.json()
    assert pipeline.contract_errors(body["filled"]) == []
    cs = body["costSafety"]
    assert {"newSpendUsd", "calls", "cacheHits", "refused", "complete", "message", "budget"} <= set(cs)
    assert cs["newSpendUsd"] == 0 and cs["complete"] is False and "offline" in cs["message"].lower()
    manifest = json.loads((tmp_path / "out" / "visits" / "v1" / "visit.json").read_text(encoding="utf-8"))
    assert manifest["latestRun"]["runDir"]


def test_run_without_wait_is_202_then_done(tmp_path):
    fake = FakeRun()
    c = make(tmp_path, run_fn=fake)
    upload(c, "v1")
    r = c.post("/api/visits/v1/run")
    assert r.status_code == 202 and r.json()["status"] in ("queued", "running", "done")
    app_state = c.app.state.visits
    app_state.wait("v1", timeout=10)
    assert c.get("/api/visits/v1").json()["status"] == "done"
    assert fake.calls[0]["max_usd"] == 0 and fake.calls[0]["mode"] == "offline"


def test_second_run_while_running_is_409_and_runs_never_overlap(tmp_path):
    gate = threading.Event()
    fake = FakeRun(block=gate)
    c = make(tmp_path, run_fn=fake)
    upload(c, "v1")
    upload(c, "v2", photos=(3,))
    assert c.post("/api/visits/v1/run").status_code == 202
    assert fake.started.wait(5)
    assert c.get("/api/visits/v1").json()["status"] == "running"
    assert c.post("/api/visits/v1/run").status_code == 409
    assert c.post("/api/visits/v2/run").status_code == 202
    assert c.get("/api/visits/v2").json()["status"] == "queued"  # one worker: v2 waits for v1
    assert c.get("/api/visits/v1/result").status_code == 409
    gate.set()
    c.app.state.visits.wait("v2", timeout=10)
    assert [call["visit"] for call in fake.calls] == ["v1", "v2"]
    assert c.get("/api/visits/v1").json()["status"] == "done"


def test_spend_switch(tmp_path):
    fake = FakeRun()
    off = make(tmp_path, run_fn=fake)
    upload(off, "v1")
    r = off.post("/api/visits/v1/run?wait=true", json={"maxUsd": 1})
    assert r.status_code == 403 and "COPILOT_API_MAX_USD" in r.json()["detail"]
    assert off.post("/api/visits/v1/run?wait=true", json={"maxUsd": -1}).status_code == 422
    assert fake.calls == []

    on = make(tmp_path, run_fn=fake, spend_allowed_usd=2.0)  # same out/: the visit is rebuilt from disk
    assert on.post("/api/visits/v1/run?wait=true", json={"maxUsd": 3}).status_code == 422
    r = on.post("/api/visits/v1/run?wait=true", json={"maxUsd": 1})
    assert r.status_code == 200, r.text
    assert fake.calls[-1]["max_usd"] == 1
    assert on.get("/api/health").json()["spendAllowedUsd"] == 2.0


def test_failed_run_is_failed_not_running(tmp_path):
    c = make(tmp_path, run_fn=FakeRun(error=RuntimeError("boom")))
    upload(c, "v1")
    r = c.post("/api/visits/v1/run?wait=true")
    assert r.status_code == 200
    body = r.json()
    assert body["status"] == "failed" and "RuntimeError: boom" in body["error"]
    res = c.get("/api/visits/v1/result")
    assert res.status_code == 409 and res.json()["detail"]["status"] == "failed"


def test_unknown_visit_is_404_and_result_before_run_is_409(tmp_path):
    c = make(tmp_path)
    for method, path in [("get", "/api/visits/nope"), ("post", "/api/visits/nope/run"),
                         ("get", "/api/visits/nope/result"), ("get", "/api/visits/nope/photos/IMG_1.jpg")]:
        assert getattr(c, method)(path).status_code == 404, path
    upload(c, "v1")
    r = c.get("/api/visits/v1/result")
    assert r.status_code == 409 and r.json()["detail"]["status"] == "created"


# ------------------------------------------------------------------------------------------------ photos, restart

def test_photo_bytes_only_for_visit_photos(tmp_path):
    c = make(tmp_path)
    upload(c, "v1")
    r = c.get("/api/visits/v1/photos/IMG_1.jpg")
    assert r.status_code == 200 and r.content == jpeg(1)
    assert r.headers["content-type"] == "image/jpeg" and r.headers["x-content-type-options"] == "nosniff"
    assert c.get("/api/visits/v1/photos/IMG_7.jpg").status_code == 404
    assert c.get("/api/visits/v1/photos/..%5C..%5Cvisit.json").status_code == 404
    assert c.get("/api/visits/v1/photos/..%2Fvisit.json").status_code == 404


def test_restart_rebuilds_the_result_from_disk(tmp_path):
    first = make(tmp_path)
    upload(first, "v1")
    upload(first, "v2", photos=(3,))
    before = first.post("/api/visits/v1/run?wait=true").json()
    assert before["status"] == "done"
    items = first.get("/api/visits/v1/result").json()["filled"]["items"]

    second = make(tmp_path)  # a new process on the same out/
    listed = {v["visitId"]: v["status"] for v in second.get("/api/visits").json()}
    assert listed == {"v1": "stored", "v2": "stored"}
    assert second.get("/api/visits/v1").json()["status"] in ("queued", "running", "done")  # touching it rebuilds
    second.app.state.visits.wait("v1", timeout=20)
    after = second.get("/api/visits/v1").json()
    assert after["status"] == "done" and after["run"]["rebuilt"] is True
    assert after["run"]["runDir"] == before["run"]["runDir"]  # a rebuild saves no new run folder
    assert second.get("/api/visits/v1/result").json()["filled"]["items"] == items
    assert second.get("/api/visits/v2").json()["status"] == "created"  # never run: nothing to rebuild
    assert second.get("/api/visits/v1/photos/IMG_1.jpg").status_code == 200
    assert upload(second, "v1").status_code == 409


def test_restart_with_missing_files_is_failed_with_the_reason(tmp_path):
    first = make(tmp_path)
    upload(first, "v1")
    for p in json.loads((tmp_path / "out" / "visits" / "v1" / "visit.json").read_text(encoding="utf-8"))["photos"]:
        Path(p).unlink()
    second = make(tmp_path)
    body = second.get("/api/visits/v1").json()
    assert body["status"] == "failed" and "IMG_1.jpg" in body["error"]


# ------------------------------------------------------------------------------------------------ test cases

def test_from_testcase_unknown_is_404(tmp_path):
    c = make(tmp_path)
    assert c.post("/api/visits/from-testcase/nope").status_code == 404
    assert c.post("/api/visits/from-testcase/_template").status_code == 404
    assert c.post("/api/visits/from-testcase/..%5C..%5Cdata").status_code == 404


@needs_raw
def test_from_testcase_runs_offline(tmp_path):
    c = make(tmp_path)
    r = c.post("/api/visits/from-testcase/c-001-hoffmann-heatpump?visitId=hoffmann")
    assert r.status_code == 201, r.text
    body = r.json()
    assert body["visitId"] == "hoffmann" and len(body["photos"]) == 12 and body["source"] == "testcase:c-001-hoffmann-heatpump"
    done = c.post("/api/visits/hoffmann/run?wait=true").json()
    assert done["status"] == "done" and done["run"]["contractErrors"] == []
    assert c.post("/api/visits/from-testcase/c-001-hoffmann-heatpump?visitId=hoffmann").status_code == 409


@needs_raw
def test_real_upload_of_c001_matches_the_offline_pipeline(tmp_path):
    from copilot.pipeline import VisitInput, run_visit

    manifest = json.loads(C001.read_text(encoding="utf-8"))
    files = [("photos", (Path(p).name, (REPO_ROOT / p).read_bytes(), "image/jpeg")) for p in manifest["photos"]]
    files.append(("transcript", ("transcript-3.json", (REPO_ROOT / manifest["transcript"]).read_bytes(),
                                 "application/json")))
    c = make(tmp_path, RAW_CHECKLIST)
    r = c.post("/api/visits", data={"visitId": "c-001-hoffmann-heatpump"}, files=files)
    assert r.status_code == 201, r.text
    assert c.post("/api/visits/c-001-hoffmann-heatpump/run?wait=true").json()["status"] == "done"
    got = c.get("/api/visits/c-001-hoffmann-heatpump/result").json()["filled"]["items"]
    want = run_visit(VisitInput.from_visit_json(C001), mode="offline", out_root=None).filled["items"]
    assert {k: (v["status"], v.get("value")) for k, v in got.items()} == \
           {k: (v["status"], v.get("value")) for k, v in want.items()}


def test_result_names_the_speaker_roles_from_the_fact_store():
    roles = {"Speaker 1": SimpleNamespace(role="consultant"), "Speaker 2": SimpleNamespace(role="homeowner")}
    assert api_mod.speaker_roles(SimpleNamespace(store=SimpleNamespace(speakers=roles))) == \
        {"Speaker 1": "consultant", "Speaker 2": "homeowner"}
    assert api_mod.speaker_roles(SimpleNamespace(filled={})) == {}  # a fake run without a store


def test_result_carries_a_speakers_map(tmp_path):
    c = make(tmp_path)
    upload(c, "v1")
    assert c.post("/api/visits/v1/run?wait=true", json={}).json()["status"] == "done"
    speakers = c.get("/api/visits/v1/result").json()["speakers"]
    assert isinstance(speakers, dict)
    assert set(speakers.values()) <= {"consultant", "homeowner", "other_present", "media", "unknown"}


# ------------------------------------------------------------------------------------------------ PR 2: refine

class GatedRun:
    """The real offline pipeline; once `gate` is cleared every later run waits for it (a run in progress)."""

    def __init__(self):
        self.gate = threading.Event()
        self.gate.set()
        self.started = threading.Event()

    def __call__(self, visit, *, mode, max_usd, out_root):
        self.started.set()
        self.gate.wait(10)
        return pipeline.run_visit(visit, mode=mode, max_usd=max_usd, out_root=out_root)


class SpyRefine:
    """The real refine, recording max_usd and mode of every call."""

    def __init__(self):
        self.calls: list[dict] = []

    def __call__(self, prev, edits, photos, *, mode, max_usd, out_root):
        from copilot.refine import refine

        self.calls.append({"edits": len(edits), "photos": [p.name for p in photos], "mode": mode, "max_usd": max_usd})
        return refine(prev, edits, photos, mode=mode, max_usd=max_usd, out_root=out_root)


def ran(tmp_path: Path, visit_id: str = "v1", **kw) -> TestClient:
    """An app with one visit that has an offline result."""
    c = make(tmp_path, **kw)
    assert upload(c, visit_id).status_code == 201
    assert c.post(f"/api/visits/{visit_id}/run?wait=true").json()["status"] == "done"
    return c


def edits_log(tmp_path: Path, visit_id: str = "v1") -> list[dict]:
    path = tmp_path / "out" / "visits" / visit_id / "edits.jsonl"
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()] if path.exists() else []


def test_patch_radio_item(tmp_path):
    spy = SpyRefine()
    c = ran(tmp_path, refine_fn=spy)
    r = c.patch("/api/visits/v1/items/r1", json={"author": "Planner", "value": {"partIds": ["p2"]}, "note": "seen"})
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["item"]["status"] == "filled" and body["item"]["value"]["partIds"] == ["p2"]
    assert body["item"]["evidence"][0]["type"] == "user" and body["item"]["evidence"][0]["author"] == "Planner"
    assert body["refine"]["summary"]["edits"] == 1 and body["costSafety"]["newSpendUsd"] == 0
    assert pipeline.contract_errors(body["filled"]) == []
    assert c.get("/api/visits/v1/result").json()["filled"]["items"]["r1"]["value"]["partIds"] == ["p2"]
    assert spy.calls[-1]["max_usd"] == 0 and spy.calls[-1]["mode"] == "offline"
    assert [e["edits"][0]["itemId"] for e in edits_log(tmp_path)] == ["r1"]
    second = c.patch("/api/visits/v1/items/r1", json={"author": "Planner", "value": {"partIds": ["p1"]}})
    item = second.json()["item"]
    assert item["value"]["partIds"] == ["p1"] and item["history"][-1]["value"]["partIds"] == ["p2"]


def test_patch_not_applicable_and_freetext_shape(tmp_path):
    c = ran(tmp_path)
    r = c.patch("/api/visits/v1/items/i1", json={"author": "Planner", "status": "not_applicable"})
    assert r.status_code == 200 and r.json()["item"]["status"] == "not_applicable"


@pytest.mark.parametrize("body, reason", [
    ({"author": "Planner", "value": {"partIds": ["nope"]}}, "option ids not in this item"),
    ({"author": "Planner", "value": {"partIds": ["p1", "p2"]}}, "exactly one option"),
    ({"value": {"partIds": ["p1"]}}, "author"),
])
def test_bad_edit_is_422_and_changes_nothing(tmp_path, body, reason):
    c = ran(tmp_path)
    before = c.get("/api/visits/v1/result").json()["filled"]["items"]
    r = c.patch("/api/visits/v1/items/r1", json=body)
    assert r.status_code == 422, r.text
    assert reason in r.json()["detail"]["rejected"][0]["reason"]
    assert c.get("/api/visits/v1/result").json()["filled"]["items"] == before
    assert edits_log(tmp_path) == []


def test_signature_edit_is_422(tmp_path):
    r = ran(tmp_path).patch("/api/visits/v1/items/s1", json={"author": "Planner", "value": {"text": "x"}})
    assert r.status_code == 422 and "signed on the device" in r.json()["detail"]["rejected"][0]["reason"]


def test_patch_unknown_visit_item_no_result_and_unknown_field(tmp_path):
    c = make(tmp_path)
    edit = {"author": "Planner", "value": {"partIds": ["p1"]}}
    assert c.patch("/api/visits/nope/items/r1", json=edit).status_code == 404
    upload(c, "v1")
    r = c.patch("/api/visits/v1/items/r1", json=edit)
    assert r.status_code == 409 and r.json()["detail"]["status"] == "created"
    c.post("/api/visits/v1/run?wait=true")
    assert c.patch("/api/visits/v1/items/nope", json=edit).status_code == 404
    assert c.patch("/api/visits/v1/items/r1", json={**edit, "partIds": ["p1"]}).status_code == 422  # typo'd shape


def test_edits_and_photos_are_409_while_a_run_is_in_progress(tmp_path):
    gated = GatedRun()
    c = ran(tmp_path, run_fn=gated)
    gated.gate.clear()
    gated.started.clear()
    assert c.post("/api/visits/v1/run").status_code == 202
    assert gated.started.wait(5)
    r = c.patch("/api/visits/v1/items/r1", json={"author": "Planner", "value": {"partIds": ["p1"]}})
    assert r.status_code == 409
    assert c.post("/api/visits/v1/photos", files=[("photos", ("new.jpg", jpeg(50), "image/jpeg"))]).status_code == 409
    gated.gate.set()
    c.app.state.visits.wait("v1", timeout=10)
    assert c.patch("/api/visits/v1/items/r1", json={"author": "Planner", "value": {"partIds": ["p1"]}}).status_code == 200


def test_refine_spend_switch(tmp_path):
    spy = SpyRefine()
    c = ran(tmp_path, refine_fn=spy)
    edit = {"author": "Planner", "value": {"partIds": ["p1"]}}
    assert c.patch("/api/visits/v1/items/r1", json={**edit, "maxUsd": 1}).status_code == 403
    assert c.post("/api/visits/v1/photos", data={"maxUsd": "1"},
                  files=[("photos", ("new.jpg", jpeg(50), "image/jpeg"))]).status_code == 403
    assert spy.calls == []
    on = make(tmp_path, refine_fn=spy, spend_allowed_usd=2.0)
    on.get("/api/visits/v1")  # touching it rebuilds the result after the "restart"
    on.app.state.visits.wait("v1", timeout=10)
    assert on.patch("/api/visits/v1/items/r1", json={**edit, "maxUsd": 3}).status_code == 422
    assert on.patch("/api/visits/v1/items/r1", json={**edit, "maxUsd": 1}).status_code == 200
    assert spy.calls[-1]["max_usd"] == 1


def test_add_photo_into_a_slot(tmp_path):
    spy = SpyRefine()
    c = ran(tmp_path, refine_fn=spy)
    r = c.post("/api/visits/v1/photos", data={"itemId": "i1", "partId": "ip1", "author": "Planner"},
               files=[("photos", ("scaffold.jpg", jpeg(50), "image/jpeg"))])
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["files"] == ["scaffold.jpg"] and body["refine"]["newPhotos"] == ["scaffold.jpg"]
    assert body["item"]["value"]["slots"]["ip1"] == ["scaffold.jpg"] and body["item"]["status"] == "filled"
    assert spy.calls[-1]["max_usd"] == 0
    assert c.get("/api/visits/v1/photos/scaffold.jpg").content == jpeg(50)
    assert "scaffold.jpg" in c.get("/api/visits/v1").json()["photos"]
    # a second photo is appended to the slot's current files
    r2 = c.post("/api/visits/v1/photos", data={"itemId": "i1", "partId": "ip1", "author": "Planner"},
                files=[("photos", ("scaffold2.jpg", jpeg(51), "image/jpeg"))])
    assert r2.json()["item"]["value"]["slots"]["ip1"] == ["scaffold.jpg", "scaffold2.jpg"]
    assert len(edits_log(tmp_path)) == 2


def test_add_photo_without_a_slot_and_name_collision(tmp_path):
    c = ran(tmp_path)
    r = c.post("/api/visits/v1/photos", files=[("photos", ("IMG_1.jpg", jpeg(60), "image/jpeg")),
                                               ("photos", ("extra.png", jpeg(61), "image/png"))])
    assert r.status_code == 200, r.text
    assert r.json()["files"] == ["IMG_1_2.jpg", "extra.jpg"]  # renamed: taken name; suffix fits the content
    assert r.json()["item"] is None


def test_add_photo_refusals(tmp_path):
    c = ran(tmp_path)
    same = c.post("/api/visits/v1/photos", files=[("photos", ("copy.jpg", jpeg(2), "image/jpeg"))])
    assert same.status_code == 409 and "IMG_2.jpg" in same.json()["detail"]
    bad = c.post("/api/visits/v1/photos", files=[("photos", ("notes.jpg", b"plain text", "image/jpeg"))])
    assert bad.status_code == 422 and "notes.jpg" in " ".join(bad.json()["detail"]["problems"])
    assert c.post("/api/visits/v1/photos").status_code == 422  # no photo
    half = c.post("/api/visits/v1/photos", data={"itemId": "i1"}, files=[("photos", ("a.jpg", jpeg(70), "image/jpeg"))])
    assert half.status_code == 422
    unknown = c.post("/api/visits/v1/photos", data={"itemId": "zz", "partId": "ip1"},
                     files=[("photos", ("a.jpg", jpeg(70), "image/jpeg"))])
    assert unknown.status_code == 404
    wrong_slot = c.post("/api/visits/v1/photos", data={"itemId": "i1", "partId": "nope"},
                        files=[("photos", ("a.jpg", jpeg(70), "image/jpeg"))])
    assert wrong_slot.status_code == 422 and "not a part of this item" in wrong_slot.json()["detail"]["rejected"][0]["reason"]
    assert c.get("/api/visits/v1/photos/a.jpg").status_code == 404  # a refused upload leaves nothing behind
    assert edits_log(tmp_path) == []


def test_checklist_and_transcript_gets(tmp_path):
    c = make(tmp_path)
    upload(c, "v1")
    assert c.get("/api/visits/v1/checklist").json() == CHECKLIST
    assert c.get("/api/visits/v1/transcript").json() == SEGMENTS
    upload(c, "v2", transcript=None)
    assert c.get("/api/visits/v2/transcript").status_code == 404
    assert c.get("/api/visits/nope/checklist").status_code == 404


def test_rerun_and_restart_replay_edits_and_photos(tmp_path):
    c = ran(tmp_path)
    c.patch("/api/visits/v1/items/r1", json={"author": "Planner", "value": {"partIds": ["p2"]}})
    c.post("/api/visits/v1/photos", data={"itemId": "i1", "partId": "ip1", "author": "Planner"},
           files=[("photos", ("scaffold.jpg", jpeg(50), "image/jpeg"))])
    items = c.get("/api/visits/v1/result").json()["filled"]["items"]
    assert c.post("/api/visits/v1/run?wait=true").json()["status"] == "done"  # a new run keeps the planner's edits
    again = c.get("/api/visits/v1/result").json()["filled"]["items"]
    assert {k: (v["status"], v.get("value")) for k, v in again.items()} == \
           {k: (v["status"], v.get("value")) for k, v in items.items()}

    second = make(tmp_path)
    assert second.get("/api/visits").json()[0]["edits"] == 2
    second.get("/api/visits/v1")
    second.app.state.visits.wait("v1", timeout=20)
    rebuilt = second.get("/api/visits/v1/result").json()
    assert {k: (v["status"], v.get("value")) for k, v in rebuilt["filled"]["items"].items()} == \
           {k: (v["status"], v.get("value")) for k, v in items.items()}
    assert second.get("/api/visits/v1/photos/scaffold.jpg").status_code == 200
    assert rebuilt["run"]["warnings"] == [w for w in rebuilt["run"]["warnings"] if "replay" not in w]


def test_cost_safety_reports_refused_photos_and_keeps_the_transcript_state():
    from copilot.api.schemas import cost_safety

    run = {"mode": "cascade", "maxUsd": 0.0, "llm": {"calls": 3, "cacheHits": 1, "newSpendUsd": 0.0},
           "photos": {"modelFailed": ["new.jpg"]}, "photoFacts": {"failed": ["new.jpg"]},
           "stages": [{"stage": "transcript_facts", "status": "reused"}],
           "baseTranscriptStage": {"stage": "transcript_facts", "status": "partial", "errors": 2}, "voiceNotes": []}
    cs = cost_safety(run)
    assert cs["complete"] is False and cs["refused"]["photos"] == ["new.jpg"] and cs["refused"]["transcript"]
    assert "spending is off" in cs["message"] and "1 photo" in cs["message"]


def test_cost_safety_names_missing_model_settings_instead_of_spending():
    from copilot.api.schemas import cost_safety

    run = {"mode": "cascade", "maxUsd": 0.0, "llm": {"calls": 0, "cacheHits": 0, "newSpendUsd": 0.0},
           "photos": {"modelFailed": ["a.jpg", "b.jpg"]}, "photoFacts": None, "voiceNotes": [],
           "stages": [{"stage": "transcript_facts", "status": "partial", "errors": 4}],
           "modelNamesMissing": ["COPILOT_VISION_MODEL", "COPILOT_TEXT_MODEL"]}
    cs = cost_safety(run)
    assert cs["complete"] is False
    assert "COPILOT_VISION_MODEL, COPILOT_TEXT_MODEL empty in .env" in cs["message"]
    assert "spending is off" not in cs["message"] and "2 photo(s), the transcript" in cs["message"]


def test_missing_model_names_reads_the_run_llm_settings():
    cfg = SimpleNamespace(copilot_vision_model="", copilot_text_model="m-text", copilot_stt_model=None)
    assert pipeline.missing_model_names(SimpleNamespace(cfg=cfg)) == ["COPILOT_VISION_MODEL", "COPILOT_STT_MODEL"]
    assert pipeline.missing_model_names(None) == []  # offline: no LLM, nothing to report
    assert pipeline.missing_model_names(SimpleNamespace()) == []  # a test fake without settings


@needs_raw
def test_c001_listed_building_edit_adds_a_flag(tmp_path):
    c = make(tmp_path)
    c.post("/api/visits/from-testcase/c-001-hoffmann-heatpump")
    c.post("/api/visits/c-001-hoffmann-heatpump/run?wait=true")
    checklist = c.get("/api/visits/c-001-hoffmann-heatpump/checklist").json()
    item = next(i for b in checklist["blocks"] for s in b["segments"] for i in s["items"]
                if i.get("title", "").startswith("Is the building listed") and i["type"] == "Radio")
    yes = next(p["id"] for p in item["parts"] if p["text"].strip().lower() == "yes")
    r = c.patch(f"/api/visits/c-001-hoffmann-heatpump/items/{item['id']}",
                json={"author": "Planner", "value": {"partIds": [yes]}})
    assert r.status_code == 200, r.text
    assert r.json()["refine"]["flagsAdded"] and r.json()["refine"]["summary"]["storeCorrections"] == 1
# ------------------------------------------------------------------ review of PR 1 (minor findings)


def test_ids_without_letters_or_digits_get_unique_ids(tmp_path):
    client = make(tmp_path)
    a, b = upload(client, "!!!"), upload(client, "???", photos=(3,))
    assert a.status_code == b.status_code == 201
    assert a.json()["visitId"] != b.json()["visitId"] and a.json()["visitId"].startswith("visit-")


def test_rebuild_uses_the_mode_of_the_original_run(tmp_path):
    seen: list[str] = []

    def fake_run(visit, *, mode, max_usd, out_root):
        seen.append(mode)
        return pipeline.run_visit(visit, mode="offline", max_usd=max_usd, out_root=out_root)

    first = make(tmp_path, mode="cascade", run_fn=fake_run)
    upload(first, "v1")
    assert first.post("/api/visits/v1/run?wait=true", json={"maxUsd": 0, "mode": "model"}).json()["status"] == "done"
    second = make(tmp_path, mode="cascade", run_fn=fake_run)
    second.get("/api/visits/v1")
    second.app.state.visits.wait("v1", timeout=20)
    assert seen == ["model", "model"]


# ------------------------------------------------------------------------------------------------ PR 2 review fixes

@pytest.mark.parametrize("value", ["nan", "NaN", "inf", "-inf", "-1"])
def test_non_finite_max_usd_is_refused_everywhere(tmp_path, value):
    spy = SpyRefine()
    c = ran(tmp_path, refine_fn=spy, spend_allowed_usd=2.0)
    r = c.post("/api/visits/v1/photos", data={"maxUsd": value}, files=[("photos", ("n.jpg", jpeg(80), "image/jpeg"))])
    assert r.status_code == 422, (value, r.text)
    js = {"nan": "NaN", "NaN": "NaN", "inf": "Infinity", "-inf": "-Infinity", "-1": "-1"}[value]
    patch = c.patch("/api/visits/v1/items/r1", content=f'{{"author": "P", "value": {{"partIds": ["p1"]}}, "maxUsd": {js}}}',
                    headers={"Content-Type": "application/json"})
    run = c.post("/api/visits/v1/run", content=f'{{"maxUsd": {js}}}', headers={"Content-Type": "application/json"})
    assert patch.status_code == 422 and run.status_code == 422
    assert patch.json()["detail"] and run.json()["detail"]  # the error echoes the value as text, no 500
    assert spy.calls == []


def test_spend_check_refuses_non_finite_values_itself():
    """The shared spend check (not only the request models) refuses NaN: NaN > 0 and NaN > cap are both False."""
    from fastapi import HTTPException

    from copilot.api import spend_check

    for bad, allowed in [(float("nan"), 0.0), (float("nan"), 2.0), (float("inf"), 2.0), (-1.0, 2.0)]:
        with pytest.raises(HTTPException) as err:
            spend_check(bad, allowed)
        assert err.value.status_code == 422
    with pytest.raises(HTTPException) as err:
        spend_check(1.0, 0.0)
    assert err.value.status_code == 403
    spend_check(0.0, 0.0)
    spend_check(1.0, 2.0)


class PaidRun:
    """The offline pipeline, reporting a paid run's llm block (5 calls, $0.50)."""

    def __call__(self, visit, *, mode, max_usd, out_root):
        res = pipeline.run_visit(visit, mode="offline", max_usd=max_usd, out_root=out_root)
        res.run = {**res.run, "mode": mode, "llm": {"calls": 5, "cacheHits": 3, "newSpendUsd": 0.5}}
        return res


class PaidRefine(SpyRefine):
    """The real refine (offline), reporting 2 calls and $0.25 per call."""

    def __call__(self, prev, edits, photos, *, mode, max_usd, out_root):
        new, report = super().__call__(prev, edits, photos, mode="offline", max_usd=max_usd, out_root=out_root)
        new.run = {**new.run, "llm": {"calls": 2, "cacheHits": 1, "newSpendUsd": 0.25}}
        return new, report


def test_rerun_counts_replay_calls_and_shares_the_budget(tmp_path):
    spy = PaidRefine()
    c = make(tmp_path, run_fn=PaidRun(), refine_fn=spy, spend_allowed_usd=2.0)
    upload(c, "v1")
    c.post("/api/visits/v1/run?wait=true")
    c.patch("/api/visits/v1/items/r1", json={"author": "Planner", "value": {"partIds": ["p2"]}})
    c.patch("/api/visits/v1/items/i1", json={"author": "Planner", "status": "not_applicable"})
    spy.calls.clear()
    s = c.post("/api/visits/v1/run?wait=true", json={"maxUsd": 1}).json()
    assert [call["max_usd"] for call in spy.calls] == [0.5, 0.25]  # what is left of maxUsd 1 after the run, then line 1
    assert s["run"]["llm"] == {"calls": 9, "cacheHits": 5, "newSpendUsd": 1.0}
    cs = c.get("/api/visits/v1/result").json()["costSafety"]
    assert cs["calls"] == 9 and cs["newSpendUsd"] == 1.0 and cs["maxUsd"] == 1


def test_corrupt_edit_log_line_is_skipped_not_fatal(tmp_path):
    c = ran(tmp_path)
    c.patch("/api/visits/v1/items/r1", json={"author": "Planner", "value": {"partIds": ["p2"]}})
    log_path = tmp_path / "out" / "visits" / "v1" / "edits.jsonl"
    with log_path.open("a", encoding="utf-8") as f:
        f.write('{"at": "cut off mid-wri')  # a crash while writing: no newline
    second = make(tmp_path)  # must not raise
    assert second.get("/api/visits").json()[0]["edits"] == 1
    second.get("/api/visits/v1")
    second.app.state.visits.wait("v1", timeout=20)
    res = second.get("/api/visits/v1/result").json()
    assert res["filled"]["items"]["r1"]["value"]["partIds"] == ["p2"]
    assert any("line 2 of edits.jsonl is unreadable" in w for w in res["run"]["warnings"])
    # the next accepted edit starts on its own line, so it is readable
    assert second.patch("/api/visits/v1/items/r1", json={"author": "Planner", "value": {"partIds": ["p1"]}}).status_code == 200
    assert [line["edits"][0]["value"]["partIds"] for line in second.app.state.visits.edit_log("v1")[0]] == [["p2"], ["p1"]]


def test_photo_slot_is_logged_as_an_append_and_resolved_on_the_current_result(tmp_path):
    from copilot.api.state import resolve_append

    c = ran(tmp_path)
    c.post("/api/visits/v1/photos", data={"itemId": "i1", "partId": "ip1", "author": "Planner"},
           files=[("photos", ("scaffold.jpg", jpeg(50), "image/jpeg"))])
    line = edits_log(tmp_path)[0]
    assert line["edits"] == [] and line["append"] == {"itemId": "i1", "partId": "ip1", "files": ["scaffold.jpg"]}
    assert line["author"] == "Planner"
    # resolved on whatever the current result has in that slot (e.g. a later run placed IMG_1.jpg there)
    later = SimpleNamespace(filled={"items": {"i1": {"value": {"slots": {"ip1": ["IMG_1.jpg"]}}}}})
    edit = resolve_append(later, line["append"], "Planner")
    assert edit["value"] == {"slots": {"ip1": ["IMG_1.jpg", "scaffold.jpg"]}} and edit["author"] == "Planner"
    empty = SimpleNamespace(filled={"items": {}})
    assert resolve_append(empty, line["append"], "P")["value"] == {"slots": {"ip1": ["scaffold.jpg"]}}


def test_edits_use_the_mode_of_the_latest_run(tmp_path):
    spy = SpyRefine()
    c = make(tmp_path, mode="cascade", refine_fn=spy)  # make_llm raises: only an offline run can work
    upload(c, "v1")
    assert c.post("/api/visits/v1/run?wait=true", json={"mode": "offline"}).json()["status"] == "done"
    assert c.patch("/api/visits/v1/items/r1", json={"author": "Planner", "value": {"partIds": ["p1"]}}).status_code == 200
    assert spy.calls[-1]["mode"] == "offline"


def test_author_and_note_have_length_limits(tmp_path):
    c = ran(tmp_path)
    assert c.patch("/api/visits/v1/items/r1", json={"author": "A" * 81, "value": {"partIds": ["p1"]}}).status_code == 422
    assert c.patch("/api/visits/v1/items/r1", json={"author": "A", "note": "n" * 2001,
                                                     "value": {"partIds": ["p1"]}}).status_code == 422
    r = c.post("/api/visits/v1/photos", data={"author": "A" * 81}, files=[("photos", ("x.jpg", jpeg(90), "image/jpeg"))])
    assert r.status_code == 422
    assert c.patch("/api/visits/v1/items/r1", json={"author": "A" * 80, "note": "n" * 2000,
                                                     "value": {"partIds": ["p1"]}}).status_code == 200


def test_edit_response_is_one_snapshot(tmp_path):
    c = ran(tmp_path)
    r = c.patch("/api/visits/v1/items/r1", json={"author": "Planner", "value": {"partIds": ["p2"]}}).json()
    res = c.get("/api/visits/v1/result").json()
    assert r["filled"] == res["filled"] and r["costSafety"] == r["run"]["costSafety"] and r["status"] == "done"


def test_lost_added_photo_drops_out_and_is_reported_once(tmp_path):
    c = ran(tmp_path)
    r = c.post("/api/visits/v1/photos", data={"itemId": "i1", "partId": "ip1", "author": "Planner"},
               files=[("photos", ("scaffold.jpg", jpeg(50), "image/jpeg"))])
    assert r.status_code == 200
    Path(edits_log(tmp_path)[0]["photos"][0]).unlink()
    second = make(tmp_path)
    assert "scaffold.jpg" not in second.get("/api/visits/v1").json()["photos"]
    second.app.state.visits.wait("v1", timeout=20)
    warnings = [w for w in second.get("/api/visits/v1/result").json()["run"]["warnings"] if "scaffold.jpg" in w]
    assert len(warnings) == 1, warnings


def test_two_identical_photos_in_one_request(tmp_path):
    c = ran(tmp_path)
    r = c.post("/api/visits/v1/photos", files=[("photos", ("a.jpg", jpeg(95), "image/jpeg")),
                                               ("photos", ("b.jpg", jpeg(95), "image/jpeg"))])
    assert r.status_code == 422 and "a.jpg and b.jpg are the same photo" in r.json()["detail"]["problems"][0]


# ------------------------------------------------------------------------------------------------ inputs added later

class InputsRun(FakeRun):
    """FakeRun that also records which inputs each run saw."""

    def __call__(self, visit, *, mode, max_usd, out_root):
        out = super().__call__(visit, mode=mode, max_usd=max_usd, out_root=out_root)
        self.calls[-1].update(photos=[p.name for p in visit.photos],
                              transcript=visit.transcript.name if visit.transcript else None,
                              notes=[p.name for p in visit.raw_voice_notes])
        return out


def add(client: TestClient, visit_id: str = "v1", *, photos=(), transcript=None, notes=(), **data):
    files = [("photos", (f"IMG_{i}.jpg", jpeg(i), "image/jpeg")) for i in photos]
    if transcript is not None:
        files.append(("transcript", ("transcript.json", as_json(transcript), "application/json")))
    files += [("voiceNotes", (name, body, "audio/webm")) for name, body in notes]
    return client.post(f"/api/visits/{visit_id}/inputs", data=data, files=files or None)


def test_empty_visit_is_created_and_run_says_nothing_to_analyse(tmp_path, default_checklist):
    c = make(tmp_path, default_checklist, run_fn=InputsRun())
    r = c.post("/api/visits", data={"visitId": "e1"})
    assert r.status_code == 201, r.text
    body = r.json()
    assert body["status"] == "created"
    assert body["inputs"] == {"photos": [], "transcript": None, "voiceNotes": []}
    run = c.post("/api/visits/e1/run")
    assert run.status_code == 422
    assert run.json()["detail"] == {"problems": ["nothing to analyse yet: add photos, a transcript or a voice note"],
                                    "warnings": []}
    assert c.post("/api/visits", data={"visitId": "e2", "meta": "[1]"}).status_code == 422  # other checks stay
    restarted = make(tmp_path, default_checklist).get("/api/visits/e1").json()
    assert restarted["status"] == "created" and restarted["error"] is None  # an empty visit loads again


def test_inputs_added_later_rerun_on_everything(tmp_path, default_checklist):
    fake = InputsRun()
    c = make(tmp_path, default_checklist, run_fn=fake)
    assert c.post("/api/visits", data={"visitId": "e1"}).status_code == 201
    r = add(c, "e1", transcript=SEGMENTS)
    assert r.status_code == 202, r.text
    body = r.json()
    assert body["status"] == "queued" and body["visitId"] == "e1"
    assert body["added"] == {"photos": [], "transcript": "transcript.json", "voiceNotes": []}
    c.app.state.visits.wait("e1", timeout=10)
    assert c.get("/api/visits/e1").json()["status"] == "done"
    assert fake.calls[-1]["transcript"] == "transcript.json" and fake.calls[-1]["max_usd"] == 0

    r = add(c, "e1", photos=(1, 2), notes=[("memo.webm", b"\x1aE\xdf\xa3 fake webm")])
    assert r.status_code == 202, r.text
    assert r.json()["added"] == {"photos": ["IMG_1.jpg", "IMG_2.jpg"], "transcript": None, "voiceNotes": ["memo.webm"]}
    c.app.state.visits.wait("e1", timeout=10)
    last = fake.calls[-1]
    assert last["photos"] == ["IMG_1.jpg", "IMG_2.jpg"] and last["transcript"] == "transcript.json"
    assert last["notes"] == ["memo.webm"]
    summary = c.get("/api/visits/e1").json()
    assert summary["inputs"] == {"photos": ["IMG_1.jpg", "IMG_2.jpg"], "transcript": "transcript.json",
                                 "voiceNotes": ["memo.webm"]}
    assert summary["photos"] == ["IMG_1.jpg", "IMG_2.jpg"] and summary["hasTranscript"] is True
    assert c.get("/api/visits").json()[0]["inputs"] == summary["inputs"]
    assert c.get("/api/visits/e1/photos/IMG_1.jpg").content == jpeg(1)  # original bytes kept

    again = add(c, "e1", transcript=SEGMENTS)
    assert again.status_code == 409 and again.json()["detail"] == "this visit already has a transcript"

    dup = add(c, "e1", photos=(1, 3, 3))
    assert dup.status_code == 202, dup.text
    assert dup.json()["added"]["photos"] == ["IMG_3.jpg"]
    assert any("IMG_1.jpg is already in this visit as IMG_1.jpg" in w for w in dup.json()["warnings"])
    assert any("IMG_3.jpg is already in this visit" in w for w in dup.json()["warnings"])  # twice in one upload
    c.app.state.visits.wait("e1", timeout=10)

    second = make(tmp_path, default_checklist, run_fn=InputsRun())  # restart on the same out/
    after = second.get("/api/visits/e1").json()
    assert after["inputs"] == {"photos": ["IMG_1.jpg", "IMG_2.jpg", "IMG_3.jpg"], "transcript": "transcript.json",
                               "voiceNotes": ["memo.webm"]}
    second.app.state.visits.wait("e1", timeout=10)
    assert second.get("/api/visits/e1").json()["status"] == "done"


def test_inputs_refusals(tmp_path, default_checklist):
    c = make(tmp_path, default_checklist, run_fn=InputsRun())
    assert add(c, "nope", photos=(1,)).status_code == 404
    assert c.post("/api/visits", data={"visitId": "e1"}).status_code == 201
    empty = c.post("/api/visits/e1/inputs", data={"author": "Installer"})
    assert empty.status_code == 422
    assert empty.json()["detail"]["problems"] == ["nothing uploaded: add photos, a transcript or a voice note"]
    files = [("photos", ("notes.jpg", b"not a photo", "image/jpeg")),
             ("voiceNotes", ("memo.txt", b"text", "text/plain")),
             ("transcript", ("t.json", b"Consultant: hello", "application/json"))]
    bad = c.post("/api/visits/e1/inputs", files=files)
    assert bad.status_code == 422
    problems = " ".join(bad.json()["detail"]["problems"])
    assert "notes.jpg" in problems and "memo.txt" in problems and "t.json is not JSON" in problems
    assert c.get("/api/visits/e1").json()["inputs"]["photos"] == []  # a refused upload adds nothing
    small = make(tmp_path / "small", default_checklist, max_file_mb=1)
    assert small.post("/api/visits", data={"visitId": "s"}).status_code == 201
    too_large = small.post("/api/visits/s/inputs",
                           files=[("photos", ("big.jpg", b"x" * (2 * 1024 * 1024), "image/jpeg"))])
    assert too_large.status_code == 413


def test_inputs_are_409_while_a_run_is_in_progress(tmp_path):
    gate = threading.Event()
    fake = InputsRun(block=gate)
    c = make(tmp_path, run_fn=fake)
    upload(c, "v1")
    assert c.post("/api/visits/v1/run").status_code == 202
    assert fake.started.wait(5)
    r = add(c, "v1", photos=(5,))
    assert r.status_code == 409 and "add files when it is done" in r.json()["detail"]
    gate.set()
    c.app.state.visits.wait("v1", timeout=10)
    assert add(c, "v1", photos=(5,)).status_code == 202
    c.app.state.visits.wait("v1", timeout=10)
    assert fake.calls[-1]["photos"] == ["IMG_1.jpg", "IMG_2.jpg", "IMG_5.jpg"]


# ------------------------------------------------------------------------------------------------ spend: open by default

def test_spend_setting_unset_means_open():
    from copilot.config import Settings

    assert Settings.model_fields["copilot_api_max_usd"].default is None
    assert Settings(_env_file=None, copilot_api_max_usd="").copilot_api_max_usd is None  # `KEY=` as in .env.example
    assert Settings(_env_file=None, copilot_api_max_usd="0").copilot_api_max_usd == 0


def test_open_server_runs_and_edits_without_a_cap(tmp_path, default_checklist):
    fake, spy = InputsRun(), SpyRefine()
    c = make(tmp_path, default_checklist, run_fn=fake, refine_fn=spy, spend_allowed_usd=None)
    assert c.get("/api/health").json()["spendAllowedUsd"] is None
    upload(c, "v1")
    assert c.post("/api/visits/v1/run?wait=true", json={}).json()["status"] == "done"
    assert fake.calls[-1]["max_usd"] is None  # omitted maxUsd on an open server: no per-run cap
    assert c.post("/api/visits/v1/run?wait=true", json={"maxUsd": 5}).status_code == 200
    assert fake.calls[-1]["max_usd"] == 5  # an explicit maxUsd is the cap of that run
    assert c.post("/api/visits/v1/run", json={"maxUsd": -1}).status_code == 422
    assert add(c, "v1", photos=(7,)).status_code == 202
    c.app.state.visits.wait("v1", timeout=10)
    assert fake.calls[-1]["max_usd"] is None


def test_omitted_max_usd_gets_the_server_cap_or_zero(tmp_path):
    fake = FakeRun()
    capped = make(tmp_path, run_fn=fake, spend_allowed_usd=2.0)
    upload(capped, "v1")
    assert capped.post("/api/visits/v1/run?wait=true").status_code == 200
    assert fake.calls[-1]["max_usd"] == 2.0
    assert capped.post("/api/visits/v1/run", json={"maxUsd": 3}).status_code == 422
    off = make(tmp_path / "off", run_fn=fake, spend_allowed_usd=0)
    upload(off, "v1")
    assert off.post("/api/visits/v1/run?wait=true", json={}).status_code == 200
    assert fake.calls[-1]["max_usd"] == 0
    assert off.post("/api/visits/v1/run", json={"maxUsd": 1}).status_code == 403


def test_cost_safety_of_an_open_run():
    from copilot.api.schemas import cost_safety

    done = {"mode": "cascade", "maxUsd": None, "llm": {"calls": 12, "cacheHits": 9, "newSpendUsd": 0.04},
            "photos": {"modelFailed": []}, "stages": [], "voiceNotes": []}
    cs = cost_safety(done)
    assert cs["complete"] is True and cs["maxUsd"] is None
    assert cs["message"] == "Complete: 12 model calls, 9 from the cache, new spend $0.04."
    partial = cost_safety({**done, "photos": {"modelFailed": ["a.jpg"]}})
    assert partial["complete"] is False and "spending is off" not in partial["message"]


def test_cost_safety_says_the_budget_ran_out(monkeypatch):
    from copilot.api import schemas

    monkeypatch.setattr(schemas, "budget", lambda: {"spentUsd": 15.0, "limitUsd": 15.0})
    run = {"mode": "cascade", "maxUsd": None, "llm": {"calls": 3, "cacheHits": 1, "newSpendUsd": 0.0},
           "photos": {"modelFailed": ["a.jpg"]}, "stages": [], "voiceNotes": []}
    assert "the budget ran out ($15.00 of $15.00" in schemas.cost_safety(run)["message"]


# ------------------------------------------------------------------------------------------------ instant photo check

def png(pixels: np.ndarray) -> bytes:
    buf = io.BytesIO()
    Image.fromarray(pixels.astype(np.uint8)).save(buf, format="PNG")
    return buf.getvalue()


def blurred_photo() -> bytes:
    """A smooth gradient: no edges at all, so the Laplacian variance is far below the blur gate."""
    row = np.linspace(80, 200, 160)
    return png(np.repeat(np.tile(row, (120, 1))[:, :, None], 3, axis=2))


def dark_photo() -> bytes:
    """Sharp noise, but dark (mean brightness ~30)."""
    return png(np.random.default_rng(3).integers(0, 60, (120, 160, 3)))


class FakeClassifier:
    """Stands in for the triage classifier: a fixed model answer, or an error (spending off: BudgetExceeded)."""

    def __init__(self, *, error: Exception | None = None, subject: str = "full", issues=()):
        self.error, self.subject, self.issues = error, subject, issues
        self.factory_calls: list[tuple] = []
        self.paths: list[Path] = []

    def factory(self, mode, max_usd):
        self.factory_calls.append((mode, max_usd))
        return self

    def __call__(self, path):
        from copilot.photos.models import TriageVLM, VLMIssue
        from copilot.photos.triage import Classification

        self.paths.append(path)
        if self.error is not None:
            raise self.error
        vlm = TriageVLM(primary_category="meter_reading", secondary_categories=[], description="An electricity meter.",
                        subject_visible=self.subject, issues=[VLMIssue(type=i, affects_subject=True) for i in self.issues],
                        usable="degraded" if self.issues else "good", confidence="high")
        return Classification(vlm=vlm, model="fake", prompt_version="t", meta={"cacheHit": True, "usd": 0.0})


def check(client, visit_id="e1", files=(), mode=None):
    url = f"/api/visits/{visit_id}/photos/check" + (f"?mode={mode}" if mode else "")
    return client.post(url, files=[("photos", (n, b, "image/png")) for n, b in files])


def visit_files(tmp_path, visit_id="e1") -> list[str]:
    return sorted(str(p.relative_to(tmp_path)) for p in (tmp_path / "out" / "visits" / visit_id).rglob("*"))


def test_photo_check_code_mode_names_blur_and_dark(tmp_path, default_checklist):
    fake = FakeClassifier()
    c = make(tmp_path, default_checklist, photo_classifier=fake.factory)
    assert c.post("/api/visits", data={"visitId": "e1"}).status_code == 201  # no result yet: a check still works
    before = visit_files(tmp_path)
    r = check(c, files=[("blur.png", blurred_photo()), ("dark.png", dark_photo()), ("ok.jpg", jpeg(4))], mode="code")
    assert r.status_code == 200, r.text
    blur, dark, ok = r.json()["photos"]
    assert blur["name"] == "blur.png" and blur["usable"] == "unusable" and "blur" in blur["issues"]
    assert "The photo is blurred." in blur["problems"] and any("Hold the phone still" in t for t in blur["tips"])
    assert dark["usable"] == "degraded" and dark["issues"] == ["dark"] and dark["problems"] == ["The photo is too dark."]
    assert ok["usable"] == "good" and ok["problems"] == [] and ok["checkedBy"] == "code" and ok["costSafety"] is None
    assert fake.factory_calls == []  # code mode never builds a model client
    assert visit_files(tmp_path) == before  # nothing is written to the visit
    assert c.get("/api/visits/e1").json()["status"] == "created"  # no run started
    assert all(not p.exists() for p in fake.paths)


def test_photo_check_full_mode_uses_the_model_and_falls_back_to_code(tmp_path, default_checklist):
    fake = FakeClassifier(subject="partial", issues=["reflection"])
    c = make(tmp_path, default_checklist, photo_classifier=fake.factory, spend_allowed_usd=None)
    c.post("/api/visits", data={"visitId": "e1"})
    r = check(c, files=[("meter.jpg", jpeg(5))])
    assert r.status_code == 200, r.text
    (p,) = r.json()["photos"]
    assert p["checkedBy"] == "model" and p["shows"] and p["subjectVisible"] == "partial"
    assert p["usable"] == "degraded" and "reflection" in p["issues"]
    assert "Strong glare or reflection." in p["problems"] and "Part of the subject is cut off." in p["problems"]
    assert p["costSafety"] == {"maxUsd": None, "cacheHit": True, "newSpendUsd": 0.0}
    assert fake.factory_calls == [("offline", None)]  # the server's mode and spend allowance (open here)

    from copilot.llm import BudgetExceeded

    off = FakeClassifier(error=BudgetExceeded("No cached answer; spending is off"))
    c2 = make(tmp_path / "off", default_checklist, photo_classifier=off.factory, spend_allowed_usd=0)
    c2.post("/api/visits", data={"visitId": "e1"})
    (q,) = check(c2, files=[("blur.png", blurred_photo())]).json()["photos"]
    assert q["checkedBy"] == "code" and q["usable"] == "unusable" and "blur" in q["issues"]
    assert any("BudgetExceeded" in n for n in q["notes"]) and off.factory_calls == [("offline", 0)]


def test_photo_check_refusals(tmp_path, default_checklist):
    c = make(tmp_path, default_checklist, photo_classifier=FakeClassifier().factory)
    assert check(c, "nope", files=[("a.jpg", jpeg(1))]).status_code == 404
    c.post("/api/visits", data={"visitId": "e1"})
    assert check(c, files=[]).status_code == 422
    bad = check(c, files=[("notes.jpg", b"text, not a photo")])
    assert bad.status_code == 422 and "notes.jpg" in " ".join(bad.json()["detail"]["problems"])
    assert check(c, files=[("a.jpg", jpeg(1))], mode="fast").status_code == 422
    small = make(tmp_path / "small", default_checklist, max_file_mb=1)
    small.post("/api/visits", data={"visitId": "s"})
    assert check(small, "s", files=[("big.jpg", b"x" * (2 * 1024 * 1024))]).status_code == 413


def test_every_photo_issue_has_a_plain_sentence_and_tip():
    from typing import get_args

    from copilot.api.photo_check import PROBLEMS
    from copilot.fusion.models import PhotoIssue

    assert set(get_args(PhotoIssue)) <= set(PROBLEMS)
    assert all(p and t and "_" not in p + t for p, t in PROBLEMS.values())


# ------------------------------------------------------------------------------------------------ review fixes

def restarted_with_result(tmp_path) -> TestClient:
    first = make(tmp_path)
    upload(first, "v1")
    assert first.post("/api/visits/v1/run?wait=true").json()["status"] == "done"
    return make(tmp_path)  # a new process on the same out/


def result_after_rebuild(c: TestClient, visit_id: str = "v1"):
    c.get(f"/api/visits/{visit_id}")  # touching it queues the $0 rebuild
    c.app.state.visits.wait(visit_id, timeout=20)
    return c.get(f"/api/visits/{visit_id}/result")


def test_photo_check_after_a_restart_keeps_the_rebuild_and_writes_nothing(tmp_path):
    c = restarted_with_result(tmp_path)
    inputs = tmp_path / "out" / "visits" / "v1" / "inputs"
    before = sorted(p.name for p in inputs.iterdir())
    assert check(c, "v1", files=[("a.jpg", jpeg(30))], mode="code").status_code == 200
    assert c.get("/api/visits").json()[0]["status"] == "stored"  # the check did not load the visit
    assert sorted(p.name for p in inputs.iterdir()) == before  # no restore-<stamp> copy
    r = result_after_rebuild(c)
    assert r.status_code == 200 and r.json()["run"]["rebuilt"] is True


@pytest.mark.parametrize("files", [
    [("photos", ("notes.jpg", b"not a photo", "image/jpeg"))],
    [("transcript", ("transcript.json", as_json(SEGMENTS), "application/json"))],  # a second transcript: 409
    [("photos", ("IMG_1.jpg", jpeg(1), "image/jpeg")), ("voiceNotes", ("memo.txt", b"x", "text/plain"))],
])
def test_refused_inputs_after_a_restart_keep_the_rebuild(tmp_path, files):
    c = restarted_with_result(tmp_path)
    assert c.post("/api/visits/v1/inputs", files=files).status_code in (409, 422)
    r = result_after_rebuild(c)
    assert r.status_code == 200 and r.json()["run"]["rebuilt"] is True


def test_a_restore_without_its_rebuild_is_rebuilt_on_the_next_get(tmp_path):
    c = restarted_with_result(tmp_path)
    visits = c.app.state.visits
    state = visits.get("v1", rebuild=False)  # e.g. an /inputs upload refused after the visit was loaded
    assert state.status == "created" and state.needs_rebuild is True
    r = result_after_rebuild(c)
    assert r.status_code == 200 and state.needs_rebuild is False


def test_inputs_name_taken_in_between_is_409(tmp_path):
    c = make(tmp_path, run_fn=InputsRun())
    upload(c, "v1")
    other = tmp_path / "elsewhere" / "IMG_1.jpg"
    other.parent.mkdir()
    other.write_bytes(jpeg(40))
    from copilot.api.state import NameTaken

    with pytest.raises(NameTaken):
        c.app.state.visits.add_inputs("v1", photos=[other], transcript=None, voice_notes=[], warnings=[], sources={},
                                      author="Installer", max_usd=0.0, mode="offline")
    assert c.get("/api/visits/v1").json()["inputs"]["photos"] == ["IMG_1.jpg", "IMG_2.jpg"]


def test_cost_safety_of_a_rebuild_does_not_blame_the_spend_switch():
    from copilot.api.schemas import cost_safety

    run = {"mode": "cascade", "maxUsd": 0.0, "llm": {"calls": 3, "cacheHits": 2, "newSpendUsd": 0.0},
           "photos": {"modelFailed": ["a.jpg"]}, "stages": [], "voiceNotes": []}
    msg = cost_safety(run, rebuilt=True)["message"]
    assert "cache-only rebuild after a restart" in msg and "spending is off" not in msg
    assert "spending is off" in cost_safety(run)["message"]


# ------------------------------------------------------------------------------------------------ delete

def test_delete_removes_the_visit_its_folder_and_its_run_folder(tmp_path):
    c = ran(tmp_path)
    assert upload(c, "v10", photos=(3,)).status_code == 201  # "v1" is a prefix of it: must stay
    out = tmp_path / "out"
    run_dir = Path(json.loads((out / "visits" / "v1" / "visit.json").read_text(encoding="utf-8"))["latestRun"]["runDir"])
    run_dir = run_dir if run_dir.is_absolute() else REPO_ROOT / run_dir
    assert run_dir.is_dir() and run_dir.parent == out / "runs" / "v1"
    r = c.delete("/api/visits/v1")
    assert r.status_code == 204 and r.content == b""
    assert [v["visitId"] for v in c.get("/api/visits").json()] == ["v10"]
    assert c.get("/api/visits/v1").status_code == 404 and c.get("/api/visits/v1/result").status_code == 404
    assert not (out / "visits" / "v1").exists() and not (out / "runs" / "v1").exists()
    assert (out / "visits" / "v10" / "visit.json").is_file()
    assert [v["visitId"] for v in make(tmp_path).get("/api/visits").json()] == ["v10"]  # also after a restart
    assert upload(c, "v1").status_code == 201  # the id is free again
    assert c.delete("/api/visits/v1").status_code == 204


def test_delete_unknown_or_unsafe_ids_is_404_and_touches_nothing(tmp_path):
    c = make(tmp_path)
    upload(c, "v1")
    for path in ["/api/visits/nope", "/api/visits/V1", "/api/visits/..", "/api/visits/..%5Cv1", "/api/visits/v1%2F..",
                 "/api/visits/.%2E%2Fvisits%2Fv1"]:
        assert c.delete(path).status_code in (404, 405), path
    assert (tmp_path / "out" / "visits" / "v1" / "visit.json").is_file()
    assert [v["visitId"] for v in c.get("/api/visits").json()] == ["v1"]


def test_delete_is_409_while_a_run_is_queued_or_running_or_an_edit_holds_the_visit(tmp_path):
    gate = threading.Event()
    fake = FakeRun(block=gate)
    c = make(tmp_path, run_fn=fake)
    upload(c, "v1")
    upload(c, "v2", photos=(3,))
    assert c.post("/api/visits/v1/run").status_code == 202
    assert fake.started.wait(5)
    assert c.post("/api/visits/v2/run").status_code == 202  # queued behind v1
    assert c.delete("/api/visits/v1").status_code == 409
    assert c.delete("/api/visits/v2").status_code == 409
    gate.set()
    c.app.state.visits.wait("v2", timeout=10)
    state = c.app.state.visits.peek("v1")
    with state.lock:  # an edit (refine) in progress
        assert c.delete("/api/visits/v1").status_code == 409
    state.active_note = "abc"  # a voice note job in progress
    assert c.delete("/api/visits/v1").status_code == 409
    state.active_note = None
    assert c.delete("/api/visits/v1").status_code == 204
    assert c.delete("/api/visits/v2").status_code == 204
    assert c.get("/api/visits").json() == []


def test_delete_never_removes_a_run_folder_outside_the_visits_own_runs(tmp_path):
    c = make(tmp_path, run_fn=FakeRun())
    upload(c, "v1")
    outside = tmp_path / "keep-me"
    (outside / "x").mkdir(parents=True)
    other = tmp_path / "out" / "runs" / "v2" / "20261212-000000-000000"
    other.mkdir(parents=True)
    for run_dir in (outside, other, tmp_path / "out" / "runs", tmp_path / "out" / "runs" / "v1" / ".." / "v2"):
        path = tmp_path / "out" / "visits" / "v1" / "visit.json"
        if not path.exists():
            upload(c, "v1")
        manifest = json.loads(path.read_text(encoding="utf-8"))
        manifest["latestRun"] = {"runDir": str(run_dir), "mode": "offline"}
        path.write_text(json.dumps(manifest), encoding="utf-8")
        restarted = make(tmp_path, run_fn=FakeRun())  # reads the tampered manifest (status stored)
        assert restarted.delete("/api/visits/v1").status_code == 204
        c = restarted
    assert (outside / "x").is_dir() and other.is_dir() and (tmp_path / "out" / "runs").is_dir()
