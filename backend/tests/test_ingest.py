"""Stage 1 ingest (A3, copilot.ingest): loaders collect problems instead of raising, normalise the transcript's form
(never its text), validate the checklist, slug the visit id, check photos by content and give every photo a unique
safe evidence name, and build the visit's Fact Store. Offline, no model."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path

import numpy as np
import pytest
from PIL import Image

from copilot import ingest, pipeline
from copilot.config import REPO_ROOT
from copilot.ingest import (
    VisitInput,
    create_store,
    from_uploads,
    load_folder,
    load_paths,
    load_visit_json,
    slug_visit_id,
)
from copilot.ingest import load as load_mod
from copilot.ingest import photos as photos_mod
from copilot.ingest.checklist import check_checklist
from copilot.ingest.photos import evidence_names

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


@pytest.fixture(autouse=True)
def visits_dir(tmp_path, monkeypatch) -> Path:
    """Copies made by the loaders land in tmp_path, never in the repo's out/."""
    monkeypatch.setattr(load_mod, "OUT_VISITS", tmp_path / "visits")
    return tmp_path / "visits"


# ------------------------------------------------------------------------------------------------ module seams

def test_visitinput_is_reexported():
    assert pipeline.VisitInput is ingest.VisitInput
    assert pipeline.PHOTO_SUFFIXES is ingest.PHOTO_SUFFIXES


def test_direct_keyword_construction_still_works(tmp_path):
    # refine and many tests build VisitInput directly; the new fields are defaulted and nothing is normalised there
    v = VisitInput("t1", {"type": "h360Offer", "blocks": []}, [], Path(__file__))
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
    vin = load(tmp_path, write(tmp_path / "t.json", {"segments": SEGMENTS}),
               write(tmp_path / "c.json", small_checklist(), bom=True))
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
    assert new.photo_sources == {}  # every test-case photo keeps its name and is used in place, no copy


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


# ------------------------------------------------------------------------------------------------ PR 2: any photos

def img(path: Path, mode: str = "RGB", fmt: str | None = None, seed: int = 0, size=(64, 48)) -> Path:
    """A small noisy image (noise makes different seeds give different bytes)."""
    rng = np.random.default_rng(seed)
    arr = rng.integers(0, 255, (size[1], size[0], 4 if mode in ("RGBA", "CMYK") else 3), dtype=np.uint8)
    im = Image.fromarray(arr[..., :3]).convert(mode) if mode != "RGBA" else Image.fromarray(arr, "RGBA")
    path.parent.mkdir(parents=True, exist_ok=True)
    im.save(path, format=fmt or {".png": "PNG", ".webp": "WEBP"}.get(path.suffix.lower(), "JPEG"))
    return path


HEIC_BYTES = b"\x00\x00\x00\x18ftypheic\x00\x00\x00\x00mif1heic" + b"\x00" * 64


def names(vin: VisitInput) -> list[str]:
    return [p.name for p in vin.photos]


def photos_only(tmp_path: Path, sources: list[Path], visit_id: str = "v1") -> VisitInput:
    return load_paths(visit_id, None, sources, None)


def test_same_name_in_two_folders_is_renamed_and_copied_byte_for_byte(tmp_path, visits_dir):  # P1
    a = img(tmp_path / "dayA" / "IMG_0001.jpeg", seed=1)
    b = img(tmp_path / "dayB" / "IMG_0001.jpeg", seed=2)
    vin = photos_only(tmp_path, [tmp_path / "dayA", tmp_path / "dayB"])
    assert vin.problems() == [] and names(vin) == ["IMG_0001.jpeg", "IMG_0001_2.jpeg"]
    assert vin.photos[0] == a  # a name that is already fine is used in place
    copy = vin.photos[1]
    assert copy.is_relative_to(visits_dir / "v1" / "inputs") and copy.read_bytes() == b.read_bytes()
    assert vin.photo_sources == {"IMG_0001_2.jpeg": str(b)}
    assert any("dayB/IMG_0001.jpeg" in w and "IMG_0001_2.jpeg" in w for w in vin.warnings)


def test_same_path_twice_gives_one_photo(tmp_path):  # P2
    a = img(tmp_path / "f" / "a.jpg")
    vin = photos_only(tmp_path, [a, a, tmp_path / "f"])
    assert vin.problems() == [] and vin.photos == [a]
    assert any("listed twice" in w for w in vin.warnings)


def test_byte_identical_copy_is_dropped_with_a_warning(tmp_path):  # P3
    a = img(tmp_path / "a.jpeg", seed=3)
    b = tmp_path / "b.jpeg"
    b.write_bytes(a.read_bytes())
    vin = photos_only(tmp_path, [a, b])
    assert vin.photos == [a] and any("b.jpeg is an exact copy of" in w and "a.jpeg" in w for w in vin.warnings)


def test_case_only_collision_gets_a_suffix(tmp_path):  # P4
    img(tmp_path / "x" / "img_7.jpg", seed=1)
    img(tmp_path / "y" / "IMG_7.JPG", seed=2)
    assert names(photos_only(tmp_path, [tmp_path / "x", tmp_path / "y"])) == ["img_7.jpg", "IMG_7_2.JPG"]


def test_two_pass_naming_keeps_a_name_that_is_already_free():
    got = evidence_names([("IMG_0001.jpeg", "jpeg"), ("IMG_0001.jpeg", "jpeg"), ("img_0001.jpeg", "jpeg"),
                          ("IMG_0001_2.jpeg", "jpeg")])
    assert got[0] == "IMG_0001.jpeg" and got[3] == "IMG_0001_2.jpeg"
    assert len({n.casefold() for n in got}) == 4


@pytest.mark.parametrize("name, fmt, want", [
    ("photo.jpe", "jpeg", "photo.jpg"), ("photo.jfif", "jpeg", "photo.jpg"), ("x.heic", "jpeg", "x.jpg"),
    ("Küche Foto 1.jpeg", "jpeg", "Kuche Foto 1.jpeg"), ("Za\u0308hler.jpeg", "jpeg", "Zahler.jpeg"),
    ("IMG_0002.JPG", "jpeg", "IMG_0002.JPG"), ("a.png", "jpeg", "a.jpg"), ("_x?.webp", "webp", "x_.webp"),
    ("", "png", "photo.png"), ("..jpg", "jpeg", "jpg.jpg")])
def test_safe_names(name, fmt, want):  # P5, P6, P14, P20
    assert evidence_names([(name, fmt)]) == [want]


def test_messy_folder_runs_offline_end_to_end(tmp_path):  # P5-P12, P14, P15
    d = tmp_path / "export"
    img(d / "IMG_0002.JPG", seed=1)
    img(d / "alpha.png", mode="RGBA", seed=2)
    img(d / "cmyk.jpg", mode="CMYK", seed=3)
    img(d / "gray.jpg", mode="L", seed=4)
    img(d / "photo.webp", seed=5)
    img(d / "photo.jpe", seed=6, fmt="JPEG")
    img(d / "photo.jfif", seed=7, fmt="JPEG")
    img(d / "jpeg_named.heic", seed=8, fmt="JPEG")
    img(d / "day 2" / "Küche Foto 1.jpeg", seed=9)
    img(d / "._IMG_0002.JPG", seed=10)
    (d / "._IMG_0002.JPG").write_bytes(b"\x00\x05\x16\x07AppleDouble")
    (d / ".DS_Store").write_bytes(b"\0\0")
    (d / "Thumbs.db").write_bytes(b"\0\0")
    (d / ".hidden").mkdir()
    img(d / ".hidden" / "secret.jpg", seed=11)
    (d / "notes.txt").write_text("hello", encoding="utf-8")
    (d / "empty.jpg").write_bytes(b"")
    full = img(tmp_path / "big.jpg", seed=12, size=(400, 300)).read_bytes()
    (d / "truncated.jpg").write_bytes(full[: len(full) // 2])
    (d / "fake.heic").write_bytes(HEIC_BYTES)
    img(d / "photo.gif", fmt="GIF", seed=13)
    img(d / "photo.tif", fmt="TIFF", seed=14)

    vin = load_paths("messy", CHECKLIST if CHECKLIST.exists() else None, [d],
                     write(tmp_path / "t.json", {"segments": SEGMENTS}))
    assert vin.problems() == []
    assert sorted(names(vin)) == sorted(["IMG_0002.JPG", "alpha.png", "cmyk.jpg", "gray.jpg", "photo.webp",
                                         "photo.jpg", "photo_2.jpg", "jpeg_named.jpg", "Kuche Foto 1.jpeg"])
    text = " | ".join(vin.warnings)
    for skipped in ("notes.txt", "empty.jpg", "truncated.jpg", "fake.heic", "photo.gif", "photo.tif"):
        assert skipped in text
    assert "export it as JPEG" in text and "is empty" in text and "cut off" in text
    for quiet in ("._IMG_0002", ".DS_Store", "Thumbs.db", "secret.jpg"):
        assert quiet not in text
    res = pipeline.run_visit(vin, mode="offline", out_root=tmp_path / "runs")
    assert len(res.analyses) == 9 and set(names(vin)) == {a.file for a in res.analyses}
    assert any("Kuche Foto 1.jpeg" in w for w in res.run["warnings"])


def test_explicit_bad_files_are_problems(tmp_path):  # P7, P10
    heic = tmp_path / "IMG_1234.HEIC"
    heic.write_bytes(HEIC_BYTES)
    empty = tmp_path / "empty.jpg"
    empty.write_bytes(b"")
    text = tmp_path / "notes.jpg"
    text.write_text("not a photo", encoding="utf-8")
    vin = photos_only(tmp_path, [heic, empty, text, tmp_path / "gone.jpg"])
    p = problems_of(vin)
    assert "IMG_1234.HEIC is a HEIC photo; export it as JPEG" in p
    assert "empty.jpg is empty" in p and "notes.jpg is not a photo" in p
    assert f"photo not found: {tmp_path / 'gone.jpg'}" in p
    assert vin.photos == []


def test_zero_photos_is_a_warning_and_nothing_at_all_is_a_problem(tmp_path):  # P16, P17
    c = write(tmp_path / "c.json", small_checklist(id="i1", type="Image", title="Roof photo"))
    vin = load_paths("v1", c, [], write(tmp_path / "t.json", {"segments": SEGMENTS}))
    assert vin.problems() == [] and any("no photos" in w for w in vin.warnings)
    assert "nothing to analyse" in problems_of(load_paths("v1", c, [], None))


def test_too_many_photos_is_a_problem(tmp_path, monkeypatch):  # P18
    monkeypatch.setattr(photos_mod, "MAX_PHOTOS", 3)
    for i in range(4):
        img(tmp_path / "f" / f"p{i}.jpg", seed=i)
    assert "more than 3 photos; at most 3" in problems_of(photos_only(tmp_path, [tmp_path / "f"]))


def test_visit_json_may_list_a_folder(tmp_path):  # P19
    img(tmp_path / "pics" / "a.jpg", seed=1)
    img(tmp_path / "pics" / "b.jpg", seed=2)
    c = write(tmp_path / "c.json", small_checklist())
    v = write(tmp_path / "visit.json", {"visitId": "v1", "checklist": str(c), "photos": [str(tmp_path / "pics")]})
    vin = load_visit_json(v)
    assert vin.problems() == [] and names(vin) == ["a.jpg", "b.jpg"]


def test_two_loads_with_the_same_visit_id_never_share_copies(tmp_path, visits_dir):
    img(tmp_path / "A" / "x.jpg", seed=1)
    img(tmp_path / "B" / "x.jpg", seed=2)
    first = photos_only(tmp_path, [tmp_path / "A", tmp_path / "B"], "adhoc")
    img(tmp_path / "B" / "x.jpg", seed=3)  # the user changes the photo and loads again
    second = photos_only(tmp_path, [tmp_path / "A", tmp_path / "B"], "adhoc")
    assert first.photos[1] != second.photos[1]
    assert hashlib.sha256(first.photos[1].read_bytes()).digest() != hashlib.sha256(
        second.photos[1].read_bytes()).digest()


def test_from_uploads_writes_only_inside_dest_with_safe_names(tmp_path):  # P20
    dest = tmp_path / "dest"
    data = [img(tmp_path / f"src{i}.jpg", seed=i).read_bytes() for i in range(4)]
    vin = from_uploads("Visit 1", [("../../x.jpg", data[0]), ("C:\\Users\\me\\x.jpg", data[1]), ("", data[2]),
                                   ("Zähler.JPG", data[3])],
                       transcript=("t.json", json.dumps({"segments": SEGMENTS}).encode()),
                       checklist=("c.json", json.dumps(small_checklist()).encode()), dest=dest)
    assert vin.problems() == [] and vin.visit_id == "visit-1"
    assert names(vin) == ["x.jpg", "x_2.jpg", "photo.jpg", "Zahler.JPG"]
    written = [p for p in tmp_path.rglob("*") if p.is_file() and not p.name.startswith("src")]
    assert written and all(p.resolve().is_relative_to(dest.resolve()) for p in written)
    assert [p.read_bytes() for p in vin.photos] == data
    assert vin.transcript.is_relative_to(dest) and vin.checklist == small_checklist()


def test_from_uploads_refuses_a_bad_upload(tmp_path):
    vin = from_uploads("v1", [("a.heic", HEIC_BYTES), ("b.jpg", b"")], dest=tmp_path / "d")
    p = problems_of(vin)
    assert "a.heic is a HEIC photo" in p and "b.jpg is empty" in p


def test_load_folder_classifies_by_content(tmp_path):
    d = tmp_path / "Visit Müller"
    img(d / "roof" / "IMG_1.jpg", seed=1)
    img(d / "meter" / "IMG_1.jpg", seed=2)
    write(d / "my checklist.json", small_checklist())
    write(d / "talk.json", {"segments": SEGMENTS})
    (d / "memo.m4a").write_bytes(b"\0")
    write(d / "memo.m4a.json", {"segments": [{"timeSeconds": 0, "text": "Roof is slate."}]})
    (d / "voice2.wav").write_bytes(b"\0")
    (d / "readme.md").write_text("x", encoding="utf-8")
    vin = load_folder(d)
    assert vin.problems() == [] and vin.visit_id == "visit-muller"
    assert vin.checklist == small_checklist() and vin.transcript.name == "talk.json"
    assert sorted(names(vin)) == ["IMG_1.jpg", "IMG_1_2.jpg"]
    assert {a.name: s.name for a, s in vin.voice_notes.items()} == {"memo.m4a": "memo.m4a.json"}
    assert [p.name for p in vin.raw_voice_notes] == ["voice2.wav"]
    assert any("readme.md" in w for w in vin.warnings)


def test_load_folder_needs_one_checklist_and_at_most_one_transcript(tmp_path):
    d = tmp_path / "v"
    write(d / "a.json", {"segments": SEGMENTS})
    write(d / "b.json", {"segments": SEGMENTS})
    p = problems_of(load_folder(d))
    assert "two transcripts" in p and "a.json" in p and "b.json" in p and "no checklist" in p
    write(d / "c1.json", small_checklist())
    write(d / "c2.json", small_checklist())
    assert "two checklists" in problems_of(load_folder(d))
    ok = load_folder(d, checklist=d / "c1.json")
    assert "two checklists" not in problems_of(ok)


@needs_raw
def test_raw_photos_keep_their_names_and_are_not_copied(visits_dir):
    folder = REPO_ROOT / "data" / "raw" / "images"
    vin = load_paths("raw", None, [folder], None)
    assert vin.problems() == [] and len(vin.photos) == 48 and vin.warnings == []
    assert all(p.parent == folder for p in vin.photos) and vin.photo_sources == {}
    assert not visits_dir.exists()


# ------------------------------------------------------------------ review of PR 2 (minor findings)


def test_folder_of_only_heic_shows_the_export_hint_in_the_refusal(tmp_path):
    d = tmp_path / "iphone"
    d.mkdir()
    for i in range(2):
        (d / f"IMG_{i}.HEIC").write_bytes(HEIC_BYTES)
    p = problems_of(photos_only(tmp_path, [d]))
    assert "nothing to analyse" in p and "HEIC" in p


def test_photo_limit_stops_decoding_early(tmp_path, monkeypatch):
    monkeypatch.setattr(photos_mod, "MAX_PHOTOS", 2)
    for i in range(6):
        img(tmp_path / "f" / f"p{i}.jpg", seed=i)
    calls = []
    real = photos_mod.check_bytes
    monkeypatch.setattr(photos_mod, "check_bytes", lambda data, name: calls.append(name) or real(data, name))
    assert "more than 2 photos" in problems_of(photos_only(tmp_path, [tmp_path / "f"]))
    assert len(calls) == 3


def test_long_safe_upload_name_is_shortened_not_refused(tmp_path):
    data = img(tmp_path / "src.jpg").read_bytes()
    vin = from_uploads("v1", [("a" * 300 + ".jpg", data)], dest=tmp_path / "d")
    assert vin.problems() == [] and len(names(vin)[0]) <= photos_mod.MAX_NAME


def test_folder_loop_is_read_once(tmp_path):
    import os
    import subprocess

    d = tmp_path / "f"
    img(d / "real" / "a.jpg")
    link = d / "real" / "back"
    if os.name == "nt":
        made = subprocess.run(["cmd", "/c", "mklink", "/J", str(link), str(d)], capture_output=True, check=False).returncode == 0
    else:
        link.symlink_to(d, target_is_directory=True)
        made = True
    if not made:
        pytest.skip("cannot create a junction here")
    try:
        vin = photos_only(tmp_path, [d])
        assert names(vin) == ["a.jpg"] and vin.problems() == []
    finally:
        os.rmdir(link) if os.name == "nt" else link.unlink()


def test_decompression_bomb_sized_image_is_refused(tmp_path):
    big = tmp_path / "big.png"
    Image.new("1", (13000, 13000)).save(big)
    fmt, why = photos_mod.check_photo(big)
    assert fmt is None and "too large" in why


def test_videos_in_a_visit_folder_are_not_voice_notes(tmp_path):
    d = tmp_path / "visit"
    img(d / "a.jpg")
    write(d / "c.json", small_checklist())
    (d / "clip.mp4").write_bytes(b"\0" * 16)
    vin = load_folder(d, inputs_dir=tmp_path / "in")
    assert vin.raw_voice_notes == [] and any("clip.mp4 looks like a video" in w for w in vin.warnings)
