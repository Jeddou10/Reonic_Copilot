"""Photo inspector (B4): model answers -> facts, second digit reads, inferred cabinet replacement, unanswerable
questions. Fake model, no network."""
from __future__ import annotations

from pathlib import Path

import numpy as np
import pytest
from PIL import Image

from copilot.fusion import FactStore, VisitContext
from copilot.fusion.topics import default_catalog, photo_category_keys
from copilot.llm import BudgetExceeded, LLMResult
from copilot.photos import inspect as I
from copilot.photos.models import PhotoAnalysis, PhotoQuality


def make_photos(tmp_path: Path, names: list[str]) -> dict[str, Path]:
    rng = np.random.default_rng(3)
    out = {}
    for n in names:
        p = tmp_path / n
        Image.fromarray(rng.integers(60, 200, (600, 800, 3), dtype=np.uint8)).save(p)
        out[n] = p
    return out


def analysis(file: str, cats: list[str], usable: str = "good", issues=()) -> PhotoAnalysis:
    return PhotoAnalysis(file=file, sha256=f"{abs(hash(file)):016x}" * 4, category=cats[0], categories=cats,
                         quality=PhotoQuality(blur_score=200, brightness=120, issues=list(issues), usable=usable),
                         confidence="high")


def fact(topic, value, seen="present", certainty="high", region=None):
    return I.InspectFact(topic=topic, value=value, seen=seen, certainty=certainty,
                         region=I.InspectRegion(**region) if region else None, what_shows_it="seen")


class FakeLLM:
    """`inspect` answers per photo file; `digits` answers per topic (found from the prompt text)."""

    def __init__(self, inspect: dict[str, I.InspectVLM], digits: dict[str, I.DigitRead] | None = None,
                 fail: set[str] = frozenset()):
        self.inspect, self.digits, self.fail = inspect, digits or {}, fail
        self.calls: list[tuple[str, str, bool]] = []

    def vision_json(self, *, stage, prompt, image_path, schema, strong=False, **kw):
        name = Path(image_path).name
        self.calls.append((stage, name, strong))
        if name in self.fail:
            raise BudgetExceeded("budget reached")
        if schema is I.InspectVLM:
            return LLMResult(parsed=self.inspect[name], cache_hit=False, usd=0.02, model="strong")
        topic = next(t for t, what in I.DIGIT_WHAT.items() if what in prompt.text)
        return LLMResult(parsed=self.digits[topic], cache_hit=False, usd=0.001, model="cheap")


def store_for(paths: dict[str, Path], required=()) -> FactStore:
    return FactStore(VisitContext.from_files(None, list(paths.values()), visit_id="t"), required_topics=required)


def vlm(facts=(), nd=(), issues=()) -> I.InspectVLM:
    return I.InspectVLM(facts=list(facts), not_determinable=[I.NotDeterminable(topic=t, reason=r) for t, r in nd],
                        subject_issues=list(issues))


# ---------------------------------------------------------------------------------- vocabulary

def test_category_topics_use_known_photo_topics_and_categories():
    cat = default_catalog()
    cats = set(photo_category_keys())
    for c, topics in I.CATEGORY_TOPICS.items():
        assert c in cats, c
        for t in topics:
            assert cat.get(t) is not None and "photo" in cat.get(t).sources, t
    digit_topics = {t for ts in I.CATEGORY_TOPICS.values() for t in ts if cat.get(t).compare == "exact_id"}
    assert digit_topics == set(I.DIGIT_WHAT)


def test_topics_for_unions_categories_and_skips_unusable():
    a = analysis("x.jpg", ["roof_tile_closeup", "roof_overview"])
    ts = I.topics_for(a)
    assert ts[:2] == ["roof.tile_type", "roof.asbestos_suspect"] and len(ts) == len(set(ts))
    assert "pv_existing.present" in ts
    assert I.topics_for(analysis("y.jpg", ["roof_overview"], usable="unusable")) == []
    assert I.topics_for(analysis("z.jpg", ["document"])) == []


def test_prompt_lists_only_the_asked_topics():
    a = analysis("x.jpg", ["service_connection_box"])
    p = I.inspect_prompt(a, I.topics_for(a), default_catalog())
    assert "scb.main_fuse_rating" in p.text and "roof.tile_type" not in p.text and "{topics}" not in p.text


# ---------------------------------------------------------------------------------- answers -> facts

def test_observed_absent_and_estimated_kinds(tmp_path):
    paths = make_photos(tmp_path, ["roof.jpg", "garden.jpg"])
    llm = FakeLLM({
        "roof.jpg": vlm([fact("roof.tile_type", "frankfurt_pan"), fact("solar_thermal.present", "false", "absent"),
                         fact("heating.type", "gas")]),  # heating was not asked for a roof photo
        "garden.jpg": vlm([fact("hp_outdoor.distance_to_neighbour_m", "8", certainty="medium")]),
    })
    store = store_for(paths)
    rep = I.run([analysis("roof.jpg", ["roof_tile_closeup", "roof_overview"]),
                 analysis("garden.jpg", ["hp_outdoor_location"])], store, paths, llm, workers=1)
    assert store.claim("roof:main", "roof.tile_type").value == "frankfurt_pan"
    st = store.claim("solar_thermal:main", "solar_thermal.present")
    assert st.value is False and st.status == "resolved"
    dist = store.facts_for("hp_outdoor_site:main", "hp_outdoor.distance_to_neighbour_m")
    assert [f.kind for f in dist] == ["estimated"]
    roof = next(p for p in rep.photos if p.file == "roof.jpg")
    assert any("heating.type" in r and "not asked" in r for r in roof.refused)
    assert all(strong for stage, _, strong in llm.calls if stage == "inspect")


def test_subject_issues_reach_the_fact_and_lower_trust(tmp_path):
    paths = make_photos(tmp_path, ["tile.jpg"])
    llm = FakeLLM({"tile.jpg": vlm([fact("roof.tile_type", "pantile")], issues=["blur"])})
    store = store_for(paths)
    I.run([analysis("tile.jpg", ["roof_tile_closeup"])], store, paths, llm)
    (f,) = store.facts_for("roof:main", "roof.tile_type")
    assert f.photo_quality == ["blur"]
    assert store.claim("roof:main", "roof.tile_type").status == "needs_human"  # only low-quality evidence


def test_absent_number_gives_no_fact():
    t = default_catalog().get("meter.reading_2_8_0")
    assert I.to_fact_in(fact("meter.reading_2_8_0", "0", "absent"), t, "m.jpg", [], "m", "1") is None


# ---------------------------------------------------------------------------------- digits: two independent reads

REGION = {"x": 0.3, "y": 0.4, "w": 0.2, "h": 0.1}


@pytest.mark.parametrize(("second", "status"), [
    (I.DigitRead(readable=True, value="48312.7", certainty="high"), "resolved"),
    (I.DigitRead(readable=True, value="48812.7", certainty="high"), "conflict"),  # reads disagree: both shown
    (I.DigitRead(readable=False, value="", certainty="low"), "needs_human"),  # not confirmed
])
def test_meter_reading_needs_an_agreeing_second_read(tmp_path, second, status):
    paths = make_photos(tmp_path, ["meter.jpg"])
    llm = FakeLLM({"meter.jpg": vlm([fact("meter.reading_1_8_0", "48312.7", region=REGION)])},
                  digits={"meter.reading_1_8_0": second})
    store = store_for(paths)
    rep = I.run([analysis("meter.jpg", ["meter_reading"])], store, paths, llm, crop_dir=tmp_path / "crops")
    claim = store.claim("meter:main", "meter.reading_1_8_0")
    assert claim.status == status
    (sr,) = rep.photos[0].second_reads
    assert sr["firstRead"] == "48312.7" and sr["region"] == REGION
    digit_calls = [c for c in llm.calls if c[0] == "inspect_digits"]
    assert len(digit_calls) == 1 and digit_calls[0][2] is False  # the cheap model, on a crop
    assert digit_calls[0][1].endswith(".png")


def test_crop_is_deterministic_padded_and_reused(tmp_path):
    (p,) = make_photos(tmp_path, ["m.jpg"]).values()
    a = I.crop(p, REGION, tmp_path / "c", "ab" * 32)
    b = I.crop(p, REGION, tmp_path / "c", "ab" * 32)
    assert a == b
    with Image.open(a) as im:
        assert min(im.size) >= 120 and im.size[0] <= 800 and im.size[1] <= 600
    full = I.crop(p, None, tmp_path / "c", "ab" * 32)
    with Image.open(full) as im:
        assert im.size == (800, 600)


# ---------------------------------------------------------------------------------- rules and questions

def test_old_cabinet_signs_infer_replacement_yes(tmp_path):
    paths = make_photos(tmp_path, ["cab.jpg"])
    llm = FakeLLM({"cab.jpg": vlm([fact("meter_cabinet.condition_sign", "wooden_board"),
                                    fact("meter_cabinet.condition_sign", "screw_fuses")])})
    store = store_for(paths)
    rep = I.run([analysis("cab.jpg", ["meter_cabinet_open"])], store, paths, llm)
    assert len(rep.inferred) == 1
    c = store.claim("meter_cabinet:main", "meter_cabinet.replacement_needed")
    assert c.value == "yes" and store.fact(rep.inferred[0]).kind == "inferred"


def test_one_modern_sign_infers_nothing(tmp_path):
    paths = make_photos(tmp_path, ["cab.jpg"])
    llm = FakeLLM({"cab.jpg": vlm([fact("meter_cabinet.condition_sign", "din_rail_breakers")])})
    store = store_for(paths)
    assert I.run([analysis("cab.jpg", ["meter_cabinet_open"])], store, paths, llm).inferred == []


def test_closed_cover_makes_the_main_fuse_question_unanswerable(tmp_path):
    paths = make_photos(tmp_path, ["hak.jpg"])
    llm = FakeLLM({"hak.jpg": vlm([fact("scb.cover_closed", "true")],
                                  nd=[("scb.main_fuse_rating", "cover closed")])})
    store = store_for(paths, required=["scb.main_fuse_rating"])
    rep = I.run([analysis("hak.jpg", ["service_connection_box"])], store, paths, llm)
    assert [u["topic"] for u in rep.unanswerable] == ["scb.main_fuse_rating"]
    assert "cover closed" in rep.unanswerable[0]["note"]
    follow = [q for q in store.open_questions("consultant") if q.topic == "scb.main_fuse_rating"]
    assert follow and "cover closed" in follow[0].question
    assert store.claim("service_connection_box:main", "scb.main_fuse_rating").status == "unknown"  # never guessed


def test_failing_photo_is_reported_and_others_continue(tmp_path):
    paths = make_photos(tmp_path, ["a.jpg", "b.jpg", "bad.jpg", "doc.jpg"])
    llm = FakeLLM({"a.jpg": vlm([fact("roof.tile_type", "slate")])}, fail={"b.jpg"})
    store = store_for(paths)
    rep = I.run([analysis("a.jpg", ["roof_tile_closeup"]), analysis("b.jpg", ["roof_tile_closeup"]),
                 analysis("bad.jpg", ["roof_tile_closeup"], usable="unusable"), analysis("doc.jpg", ["document"])],
                store, paths, llm)
    s = rep.summary()
    assert s["inspected"] == 2 and s["failed"] == ["b.jpg"] and s["skipped"] == 2 and s["facts"] == 1
    assert "not inspected" in next(p for p in rep.photos if p.file == "b.jpg").error
    assert not any(name in {"bad.jpg", "doc.jpg"} for _, name, _ in llm.calls)


# ---------------------------------------------------------------------------------- certainty policy

@pytest.mark.parametrize(("certainties", "status"), [
    (["high"], "resolved"),
    (["medium"], "needs_human"),          # a lone medium read goes to a human (decided 2026-12-12)
    (["medium", "medium"], "resolved"),   # two photos that agree combine above 0.5
    (["low", "low"], "needs_human"),
])
def test_medium_certainty_alone_goes_to_a_human(tmp_path, certainties, status):
    names = [f"tile{i}.jpg" for i in range(len(certainties))]
    paths = make_photos(tmp_path, names)
    llm = FakeLLM({n: vlm([fact("roof.tile_type", "pantile", certainty=c)]) for n, c in zip(names, certainties)})
    store = store_for(paths)
    I.run([analysis(n, ["roof_tile_closeup"]) for n in names], store, paths, llm)
    assert store.claim("roof:main", "roof.tile_type").status == status


# ---------------------------------------------------------------------------------- review regressions (PR #26)

def test_question_stays_open_when_another_photo_shows_the_value(tmp_path):
    paths = make_photos(tmp_path, ["a.jpg", "b.jpg"])
    llm = FakeLLM({"a.jpg": vlm([fact("scb.main_fuse_rating", "3 x 35 A", certainty="low")]),
                   "b.jpg": vlm(nd=[("scb.main_fuse_rating", "digits too small")])})
    store = store_for(paths)
    q = store.ask("service_connection_box:main", "scb.main_fuse_rating", "missing", "inspector", "Main fuse?",
                  asked_by="test")
    rep = I.run([analysis("a.jpg", ["service_connection_box"]), analysis("b.jpg", ["service_connection_box"])],
                store, paths, llm, crop_dir=tmp_path / "c")
    assert rep.unanswerable == [] and store.questions[q.id].status == "open"


def test_question_closed_only_when_every_candidate_photo_says_no(tmp_path):
    paths = make_photos(tmp_path, ["a.jpg", "b.jpg"])
    llm = FakeLLM({"a.jpg": vlm(nd=[("scb.main_fuse_rating", "cover closed")]), "b.jpg": vlm()})
    store = store_for(paths)
    q = store.ask("service_connection_box:main", "scb.main_fuse_rating", "missing", "inspector", "Main fuse?",
                  asked_by="test", candidate_photos=["a.jpg", "b.jpg"])
    I.run([analysis("a.jpg", ["service_connection_box"]), analysis("b.jpg", ["service_connection_box"])],
          store, paths, llm)
    assert store.questions[q.id].status == "open"  # b.jpg never said it cannot answer


def test_question_about_another_entity_is_not_closed(tmp_path):
    paths = make_photos(tmp_path, ["a.jpg"])
    llm = FakeLLM({"a.jpg": vlm(nd=[("meter.number", "too small")])})
    store = store_for(paths)
    q = store.ask("meter:attic", "meter.number", "missing", "inspector", "Attic meter number?", asked_by="test")
    I.run([analysis("a.jpg", ["meter_reading"])], store, paths, llm)
    assert store.questions[q.id].status == "open"


def test_region_poking_out_of_the_image_keeps_its_far_edge():
    t = default_catalog().get("roof.tile_type")
    fi = I.to_fact_in(fact("roof.tile_type", "slate", region={"x": -0.1, "y": 0.9, "w": 0.3, "h": 0.2}), t,
                      "r.jpg", [], "m", "1")
    assert fi["evidence"][0]["region"] == {"x": 0.0, "y": 0.9, "w": 0.2, "h": 0.1}


def test_failed_photo_is_not_reported_as_a_cache_hit(tmp_path):
    paths = make_photos(tmp_path, ["b.jpg"])
    rep = I.run([analysis("b.jpg", ["roof_tile_closeup"])], store_for(paths), paths, FakeLLM({}, fail={"b.jpg"}))
    assert rep.photos[0].error and rep.photos[0].cache_hit is False
