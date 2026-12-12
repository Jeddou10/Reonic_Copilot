"""Stage 1 ingest (A3, copilot.ingest): loaders collect problems instead of raising, normalise the transcript's form
(never its text), validate the checklist, slug the visit id, and build the visit's Fact Store. Offline, no model."""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from copilot import ingest, pipeline
from copilot.config import REPO_ROOT
from copilot.ingest import VisitInput, create_store, load_paths, load_visit_json, slug_visit_id
from copilot.ingest.checklist import check_checklist

CHECKLIST = REPO_ROOT / "data" / "raw" / "checklist" / "checklist.example.en.json"
needs_raw = pytest.mark.skipif(not CHECKLIST.exists(), reason="run scripts/setup_data.py first")
TESTCASES = sorted(p for p in (REPO_ROOT / "data" / "testcases").glob("*/visit.json") if p.parent.name != "_template")

SEGMENTS = [{"timeSeconds": 0.0, "speaker": "Consultant", "text": "Hello."},
            {"timeSeconds": 4.5, "speaker": "Homeowner", "text": "The roof is 40 degrees."}]


def small_checklist(**item) -> dict:
    return {"type": "h360Offer", "blocks": [{"name": "B", "segments": [{"name": "S", "items": [
        {"id": "t1", "type": "Title", "title": "Roof"},
        {"id": "r1", "type": "Radio", "title": "Roof type", "parts": [{"id": "p1", "text": "Tile"},
                                                                    {"id": "p2", "text": "Slate"}]},
        *([item] if item else []),
    ]}]}]}


def write(path: Path, data, *, encoding: str = "utf-8", bom: bool = False) -> Path:
    text = data if isinstance(data, str) else json.dumps(data, ensure_ascii=False)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes((b"\xef\xbb\xbf" if bom else b"") + text.encode(encoding))
    return path


def load(tmp_path: Path, transcript=None, checklist=None, **kw) -> VisitInput:
    """load_paths with the normalised-input folder inside tmp_path."""
    return load_paths("v1", checklist, [], transcript, inputs_dir=tmp_path / "inputs", **kw)


def problems_of(vin: VisitInput) -> str:
    return " | ".join(vin.problems())


# ------------------------------------------------------------------------------------------------ module seams

def test_visitinput_is_reexported():
    assert pipeline.VisitInput is ingest.VisitInput
    assert pipeline.PHOTO_SUFFIXES is ingest.PHOTO_SUFFIXES


def test_direct_keyword_construction_still_works(tmp_path):
    # refine and many tests build VisitInput directly; the new fields are defaulted and nothing is normalised there
    v = VisitInput("t1", {"type": "h360Offer", "blocks": []}, [], None)
    assert v.warnings == [] and v.photo_sources == {} and v.problems() == []


# ------------------------------------------------------------------------------------------------ transcript

def test_transcript_in_reonic_shape_is_used_in_place(tmp_path):
    t = write(tmp_path / "t.json", {"meetingName": "m", "segments": SEGMENTS})
    vin = load(tmp_path, t)
    assert vin.problems() == [] and vin.warnings == [] and vin.transcript == t
    assert not (tmp_path / "inputs").exists()  # nothing copied when nothing changed


def test_transcript_with_bom_is_accepted(tmp_path):  # T1
    t = write(tmp_path / "t.json", {"segments": SEGMENTS}, bom=True)
    vin = load(tmp_path, t)
    assert vin.problems() == []
    assert vin.transcript != t and vin.transcript.parent == tmp_path / "inputs"
    data = json.loads(vin.transcript.read_text(encoding="utf-8"))  # plain UTF-8 now: VisitContext can read it
    assert data["segments"] == SEGMENTS


def test_malformed_transcript_is_a_problem_with_line_and_column(tmp_path):  # T2
    t = write(tmp_path / "t.json", '{"segments": [}')
    vin = load(tmp_path, t)
    assert "t.json is not valid JSON (line 1, column 15)" in problems_of(vin)


def test_transcript_not_utf8_is_a_problem(tmp_path):  # T3
    t = write(tmp_path / "t.json", '{"segments": [{"text": "Käse"}]}', encoding="cp1252")
    assert "is not UTF-8" in problems_of(load(tmp_path, t))


def test_bare_segment_list_is_wrapped_with_a_warning(tmp_path):  # T4
    t = write(tmp_path / "t.json", SEGMENTS)
    vin = load(tmp_path, t)
    assert vin.problems() == []
    assert any("bare list" in w for w in vin.warnings)
    assert json.loads(vin.transcript.read_text(encoding="utf-8")) == {"segments": SEGMENTS}


@pytest.mark.parametrize("seg", [{"speaker": "A"}, {"speaker": "A", "text": None}, {"speaker": "A", "text": "  "}])
def test_segment_without_text_is_a_problem_naming_it(tmp_path, seg):  # T5, T6
    t = write(tmp_path / "t.json", {"segments": [SEGMENTS[0], seg]})
    assert "segment 1 has no text" in problems_of(load(tmp_path, t))


def test_start_and_clock_times_become_time_seconds(tmp_path):  # T7, T8
    t = write(tmp_path / "t.json", {"segments": [{"start": 1.5, "end": 3.0, "text": "Hello."},
                                                 {"timeSeconds": "00:01:05", "speaker": "A", "text": "Roof."},
                                                 {"timeSeconds": "2:03", "speaker": "B", "text": "Yes."}]})
    vin = load(tmp_path, t)
    assert vin.problems() == []
    segs = json.loads(vin.transcript.read_text(encoding="utf-8"))["segments"]
    assert [s["timeSeconds"] for s in segs] == [1.5, 65.0, 123.0]
    assert [s["text"] for s in segs] == ["Hello.", "Roof.", "Yes."]  # the text never changes
    assert any("start" in w for w in vin.warnings) and any("hh:mm:ss" in w for w in vin.warnings)


def test_unreadable_time_is_a_problem(tmp_path):
    t = write(tmp_path / "t.json", {"segments": [{"timeSeconds": "soon", "text": "Hi."}]})
    assert "segment 0 has an unreadable time" in problems_of(load(tmp_path, t))


def test_text_only_or_checklist_as_transcript_is_a_problem(tmp_path):  # T9, T10
    t = write(tmp_path / "t.json", {"text": "We talked about the roof."})
    assert 'no "segments" list' in problems_of(load(tmp_path, t))
    c = write(tmp_path / "c.json", small_checklist())
    assert "looks like a checklist" in problems_of(load(tmp_path, c))


def test_empty_segments_is_a_warning(tmp_path):  # T11
    vin = load(tmp_path, write(tmp_path / "t.json", {"segments": []}))
    assert vin.problems() == [] and any("no segments" in w for w in vin.warnings)


def test_missing_transcript_is_reported_once(tmp_path):  # T12
    vin = load(tmp_path, tmp_path / "nope.json")
    assert [p for p in vin.problems() if "transcript not found" in p] == [f"transcript not found: {tmp_path / 'nope.json'}"]


# ------------------------------------------------------------------------------------------------ checklist

def test_checklist_none_keeps_the_transcript_only_placeholder(tmp_path):
    vin = load(tmp_path, write(tmp_path / "t.json", {"segments": SEGMENTS}), None)
    assert vin.checklist == {"type": "transcript-only", "blocks": []} and vin.problems() == []


def test_valid_checklist_loads(tmp_path):
    vin = load(tmp_path, None, write(tmp_path / "c.json", small_checklist(), bom=True))
    assert vin.problems() == [] and vin.checklist == small_checklist()


def test_visit_json_without_checklist_key_is_a_problem(tmp_path):  # C1
    v = write(tmp_path / "visit.json", {"visitId": "v1", "photos": []})
    vin = load_visit_json(v, inputs_dir=tmp_path / "inputs")
    assert "visit.json names no checklist" in problems_of(vin)


def test_missing_checklist_file_is_a_problem(tmp_path):  # C2
    vin = load(tmp_path, None, tmp_path / "nope.json")
    assert f"checklist not found: {tmp_path / 'nope.json'}" in vin.problems()


@pytest.mark.parametrize("data", [[], "\"x\"", {"type": "h360Offer"}, {"blocks": {}}])
def test_not_a_checklist_is_a_problem(tmp_path, data):  # C3, C5 (no blocks)
    vin = load(tmp_path, None, write(tmp_path / "c.json", data))
    assert 'is not a Reonic checklist (no "blocks" list)' in problems_of(vin)


def test_item_without_id_or_type_is_a_problem_with_its_path(tmp_path):  # C4
    assert check_checklist(small_checklist(type="Radio", title="x"), "c.json") == [
        "c.json: block 0 > segment 0 > item 2 has no id"]
    assert check_checklist(small_checklist(id="x"), "c.json") == ["c.json: block 0 > segment 0 > item 2 has no type"]


def test_duplicate_item_and_part_ids_are_problems(tmp_path):  # C6
    dup_item = check_checklist(small_checklist(id="r1", type="Freetext"), "c.json")
    assert dup_item == ["c.json: item id r1 is used more than once"]
    dup_part = check_checklist(small_checklist(id="r2", type="Radio", parts=[{"id": "p1", "text": "x"}]), "c.json")
    assert dup_part == ["c.json: part id p1 is used more than once"]


def test_checklist_without_fillable_items_is_a_problem(tmp_path):  # C5
    data = {"type": "h360Offer", "blocks": [{"segments": [{"items": [{"id": "t", "type": "Title"}]}]}]}
    assert "has no items to fill" in " ".join(check_checklist(data, "c.json"))
    assert "has no items to fill" in " ".join(check_checklist({"type": "x", "blocks": []}, "c.json"))


def test_loaders_never_raise_on_garbage(tmp_path):
    bad = write(tmp_path / "visit.json", "not json")
    assert "visit.json is not valid JSON" in problems_of(load_visit_json(bad, inputs_dir=tmp_path / "i"))
    assert "visit.json not found" in problems_of(load_visit_json(tmp_path / "missing" / "visit.json"))
    weird = write(tmp_path / "w" / "visit.json", {"checklist": 3, "photos": "a.jpg", "voiceNotes": {"a": 1},
                                                  "transcript": 5})
    p = problems_of(load_visit_json(weird, inputs_dir=tmp_path / "i"))
    assert "photos" in p and "voiceNotes" in p and "checklist" in p and "transcript" in p


# ------------------------------------------------------------------------------------------------ voice notes

def test_voice_notes_in_visit_json(tmp_path):  # V1, V2, V4
    checklist = write(tmp_path / "c.json", small_checklist())
    good = write(tmp_path / "good.json", {"segments": [{"timeSeconds": 0, "text": "Roof is slate."}]})
    bad = write(tmp_path / "bad.json", {"segments": [{"timeSeconds": 0}]})
    for name in ("a.wav", "b.m4a", "c.mp3", "d.wav"):
        (tmp_path / name).write_bytes(b"RIFF")
    v = write(tmp_path / "visit.json", {"visitId": "v1", "checklist": str(checklist), "photos": [], "voiceNotes": [
        {"audio": str(tmp_path / "a.wav"), "transcript": str(good)},
        {"audio": str(tmp_path / "b.m4a")},
        str(tmp_path / "c.mp3"),
        {"audio": str(tmp_path / "d.wav"), "transcript": str(bad)},
    ]})
    vin = load_visit_json(v, inputs_dir=tmp_path / "inputs")
    assert vin.voice_notes[tmp_path / "a.wav"] == good
    assert vin.raw_voice_notes == [tmp_path / "b.m4a", tmp_path / "c.mp3"]
    assert "bad.json: segment 0 has no text" in problems_of(vin)


def test_unsupported_audio_format_is_a_problem(tmp_path):  # V3
    (tmp_path / "memo.aac").write_bytes(b"x")
    vin = load(tmp_path, None, None)
    vin.raw_voice_notes = [tmp_path / "memo.aac"]  # the CLI sets them after loading
    assert "memo.aac has an unsupported audio format" in problems_of(vin)


# ------------------------------------------------------------------------------------------------ visit id

@pytest.mark.parametrize("raw, slug", [("../evil", "evil"), ("a:b?", "a-b"), ("Küche Visit_1", "kuche-visit-1"),
                                       ("", "visit"), ("...", "visit"), ("c-001-hoffmann-heatpump",
                                                                         "c-001-hoffmann-heatpump")])
def test_slug_visit_id(raw, slug):  # I1, I2
    assert slug_visit_id(raw) == slug


def test_unsafe_visit_id_is_slugged_with_a_warning(tmp_path):
    vin = load_paths("../evil", None, [], write(tmp_path / "t.json", {"segments": SEGMENTS}),
                     inputs_dir=tmp_path / "inputs")
    assert vin.visit_id == "evil" and any("../evil" in w for w in vin.warnings)
    assert load_paths("adhoc", None, [], None).warnings == []


def test_run_dir_stays_inside_out_root(tmp_path):
    t = write(tmp_path / "t.json", {"segments": SEGMENTS})
    for vid in ("../evil", "a:b?"):
        vin = VisitInput(visit_id=vid, checklist={"type": "transcript-only", "blocks": []}, photos=[], transcript=t)
        res = pipeline.run_visit(vin, mode="offline", out_root=tmp_path / "runs")
        assert res.run_dir.resolve().is_relative_to((tmp_path / "runs").resolve())
        assert (res.run_dir / "run.json").is_file()


# ------------------------------------------------------------------------------------------------ run_visit

def test_run_visit_refuses_all_problems_before_work(tmp_path):
    t = write(tmp_path / "t.json", {"segments": [{"speaker": "A"}]})
    vin = load_paths("v1", tmp_path / "nope.json", [tmp_path / "x.jpg"], t, inputs_dir=tmp_path / "inputs")
    with pytest.raises(ValueError) as err:
        pipeline.run_visit(vin, mode="offline", out_root=tmp_path / "runs")
    msg = str(err.value)
    assert "checklist not found" in msg and "photo not found" in msg and "segment 0 has no text" in msg
    assert not (tmp_path / "runs").exists()


def test_warnings_reach_run_json(tmp_path):
    vin = load(tmp_path, write(tmp_path / "t.json", SEGMENTS))
    res = pipeline.run_visit(vin, mode="offline", out_root=None)
    assert any("bare list" in w for w in res.run["warnings"])
    assert len(res.store.context.segments) == 2


# ------------------------------------------------------------------------------------------------ real data

def old_loader(path: Path) -> VisitInput:
    """The loader as it was in pipeline.py before the move (reference for the unchanged-behaviour test)."""
    v = json.loads(path.read_text(encoding="utf-8"))
    notes = {REPO_ROOT / n["audio"]: REPO_ROOT / n["transcript"] for n in v.get("voiceNotes", [])
             if isinstance(n, dict) and n.get("audio") and n.get("transcript")}
    return VisitInput(visit_id=v.get("visitId", path.parent.name),
                      checklist=json.loads((REPO_ROOT / v["checklist"]).read_text(encoding="utf-8")),
                      photos=[REPO_ROOT / p for p in v.get("photos", [])],
                      transcript=REPO_ROOT / v["transcript"] if v.get("transcript") else None, voice_notes=notes)


@needs_raw
@pytest.mark.parametrize("path", TESTCASES, ids=lambda p: p.parent.name)
def test_testcase_manifests_load_unchanged(path):
    new, old = VisitInput.from_visit_json(path), old_loader(path)
    assert new.problems() == [] and new.warnings == []
    assert (new.visit_id, new.checklist, new.photos, new.transcript, new.voice_notes) == (
        old.visit_id, old.checklist, old.photos, old.transcript, old.voice_notes)
    assert [p.name for p in new.photos] == [p.name for p in old.photos]


@needs_raw
def test_create_store_required_topics():
    vin = VisitInput.from_paths("v1", CHECKLIST, [REPO_ROOT / "data" / "raw" / "images"],
                                REPO_ROOT / "data" / "raw" / "transcripts" / "transcript-1.json")
    assert vin.problems() == []
    ing = create_store(vin)
    assert sum(i["type"] not in ("Title", "Description") for i in ing.items) == 62
    assert ing.store.required_topics == set(ing.item_map.required_topics(ing.items))
    assert ing.store.required_topics  # the example checklist has required items with topics
    assert all(ing.store.context.has_photo(p.name) for p in vin.photos) and len(vin.photos) == 48
    assert len(ing.store.context.segments) == 324


# ------------------------------------------------------------------ review of PR 1 (six minor findings)


def test_bom_removal_is_a_warning(tmp_path):
    t = write(tmp_path / "t.json", {"segments": SEGMENTS}, bom=True)
    assert any("byte order mark" in w for w in load(tmp_path, t).warnings)


def test_deeply_nested_json_is_a_problem_not_a_crash(tmp_path):
    t = write(tmp_path / "t.json", "[" * 100000 + "]" * 100000)
    assert any("nested too deeply" in p for p in load(tmp_path, t).problems())


@pytest.mark.parametrize("time", [-3, "-3"])
def test_negative_times_are_refused_both_ways(tmp_path, time):
    t = write(tmp_path / "t.json", {"segments": [{"timeSeconds": time, "speaker": "A", "text": "Hi."}]})
    vin = load(tmp_path, t)
    assert vin.problems() or any("time" in w for w in vin.warnings)
    assert ingest.transcript.parse_time(time) is None


def test_non_text_visit_id_gives_a_warning(tmp_path):
    t = write(tmp_path / "case" / "t.json", {"segments": SEGMENTS})
    c = write(tmp_path / "case" / "c.json", small_checklist())
    v = write(tmp_path / "case" / "visit.json", {"visitId": 12, "checklist": str(c), "transcript": str(t), "photos": []})
    vin = load_visit_json(v)
    assert vin.visit_id == "case" and any("visitId 12" in w for w in vin.warnings)


@pytest.mark.parametrize("bad", [{"name": 5}, {"conditionalAction": "x"}])
def test_checklist_fields_later_stages_read_are_checked(bad):
    data = small_checklist()
    data["blocks"][0].update(bad)
    assert check_checklist(data, "c.json")


def test_cli_keeps_voice_notes_listed_in_visit_json(tmp_path, monkeypatch):
    audio = tmp_path / "memo.m4a"
    audio.write_bytes(b"\0")
    c = write(tmp_path / "c.json", small_checklist())
    v = write(tmp_path / "visit.json", {"visitId": "v1", "checklist": str(c), "photos": [], "voiceNotes": [str(audio)]})
    seen = {}

    def fake_run(visit, **kw):
        seen["notes"] = list(visit.raw_voice_notes)
        raise SystemExit(0)

    monkeypatch.setattr(pipeline, "run_visit", fake_run)
    with pytest.raises(SystemExit):
        pipeline.main([str(v), "--mode", "offline"])
    assert [p.name for p in seen["notes"]] == ["memo.m4a"]
