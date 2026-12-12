"""PV modules or solar thermal collectors (copilot.photos.panels): decided by code from visible cues, applied in the
slot assigner and the inspector. Fake model, no network."""
from __future__ import annotations

from pathlib import Path

import pytest

from copilot.fusion import FactStore, VisitContext
from copilot.llm import load_prompt
from copilot.photos import inspect as I
from copilot.photos import panels as P
from copilot.photos import slots as S
from copilot.photos.models import PhotoAnalysis, PhotoQuality


def cues(panels="yes", grid="no", pipes="no", tubes="no") -> P.PanelCuesVLM:
    return P.PanelCuesVLM(panels_visible=panels, cell_grid=grid, pipes=pipes, glass_tubes=tubes, note="n")


@pytest.mark.parametrize(("c", "kind"), [
    (cues(grid="yes"), "pv"),                       # the PV roof sol called solar thermal: cell grid, no pipes
    (cues(pipes="yes"), "solar_thermal"),           # flat-plate collectors with copper pipes
    (cues(tubes="yes"), "solar_thermal"),           # evacuated tubes
    (cues(grid="yes", pipes="yes"), "both"),        # two systems or a mix-up: shown, not resolved
    (cues(panels="no"), "none"),
    (cues(grid="yes", pipes="unclear"), "unclear"),  # pipes may be hidden: never guess PV
    (cues(grid="unclear", pipes="yes"), "unclear"),
    (cues(), "unclear"),                            # a plain dark surface: could be all-black PV or a collector
])
def test_decide_uses_only_decisive_cues(c, kind):
    assert P.decide(c).kind == kind


def test_panel_prompt_loads_with_a_version():
    p = load_prompt(Path(P.__file__).parent / "prompts" / "panel_check.md")
    assert p.version == "1.0" and "cell_grid" in p.text and "pipes" in p.text


# ---------------------------------------------------------------------------------- slot assigner

def analysis(file, cats, usable="good") -> PhotoAnalysis:
    return PhotoAnalysis(file=file, sha256="0" * 64, category=cats[0], categories=cats,
                         quality=PhotoQuality(blur_score=200, brightness=120, usable=usable), confidence="high")


THERMAL_SLOT = S.Slot(part_id="p1", item_id="i1", path="1.0.2", item_title="Photos of the solar thermal system",
                      item_description="", part_title="Solar thermal system, outside view", part_description="",
                      categories=("solar_thermal",), required=False, max_attachments=10)


def verdicts(by_file: dict[str, str]):
    def check(path: Path) -> P.PanelVerdict:
        kind = by_file[path.name]
        if kind == "boom":
            raise RuntimeError("model down")
        return P.PanelVerdict(kind, "test cues")
    return check


def test_pv_photo_is_removed_from_the_solar_thermal_slot(tmp_path):
    res = S.assign([analysis("pv.jpg", ["roof_overview", "existing_pv", "solar_thermal"]),
                    analysis("st.jpg", ["roof_overview", "solar_thermal"])], [THERMAL_SLOT])
    assert {p.file for p in res[0].placements} == {"pv.jpg", "st.jpg"} and res[0].status == "needs_human"
    S.check_panels(res, tmp_path, verdicts({"pv.jpg": "pv", "st.jpg": "solar_thermal"}))
    (p,) = res[0].placements
    assert p.file == "st.jpg" and p.confirmed_by == "strong_check" and "panel check" in p.reason
    assert res[0].status == "filled"  # a secondary match confirmed by the cues
    assert any("Removed pv.jpg" in n and "pv" in n for n in res[0].notes)


@pytest.mark.parametrize("kind", ["unclear", "both", "boom"])
def test_unclear_both_or_failed_check_keeps_the_photo_for_a_human(tmp_path, kind):
    res = S.assign([analysis("st.jpg", ["solar_thermal"])], [THERMAL_SLOT])
    assert res[0].status == "filled"
    S.check_panels(res, tmp_path, verdicts({"st.jpg": kind}))
    assert [p.file for p in res[0].placements] == ["st.jpg"]
    assert res[0].status == "needs_human" and res[0].doubts and res[0].doubts[0] in res[0].notes


def test_slots_without_panel_categories_are_not_checked(tmp_path):
    roof = S.Slot(part_id="p2", item_id="i2", path="0.2.1", item_title="Photos of the roof surfaces",
                  item_description="", part_title="Roof surfaces to cover", part_description="",
                  categories=("roof_overview",), required=True, max_attachments=10)
    res = S.assign([analysis("pv.jpg", ["roof_overview", "existing_pv"])], [roof])
    S.check_panels(res, tmp_path, verdicts({}))  # would raise KeyError if it were called
    assert res[0].status == "filled"


# ---------------------------------------------------------------------------------- inspector

def f(topic, value, seen="present", certainty="high"):
    return I.InspectFact(topic=topic, value=value, seen=seen, certainty=certainty, region=None, what_shows_it="x")


ASKED = {"pv_existing.present", "solar_thermal.present", "solar_thermal.collector_count", "roof.tile_type"}


def test_pv_verdict_replaces_the_solar_thermal_reading():
    facts = [f("solar_thermal.present", "true"), f("solar_thermal.collector_count", "8"),
             f("pv_existing.present", "false", "absent"), f("roof.tile_type", "frankfurt_pan")]
    out, dropped = I.adjust_for_panels(facts, P.PanelVerdict("pv", "cell grid visible, no pipes"), ASKED)
    assert {(x.topic, x.seen) for x in out} == {("roof.tile_type", "present"), ("pv_existing.present", "present")}
    assert len(dropped) == 3


def test_thermal_verdict_drops_a_pv_reading_and_keeps_the_count():
    facts = [f("pv_existing.present", "true"), f("solar_thermal.present", "true"), f("solar_thermal.collector_count", "2")]
    out, dropped = I.adjust_for_panels(facts, P.PanelVerdict("solar_thermal", "pipes"), ASKED)
    assert {x.topic for x in out} == {"solar_thermal.present", "solar_thermal.collector_count"} and len(dropped) == 1


def test_unclear_verdict_lowers_panel_facts_to_low_certainty():
    facts = [f("solar_thermal.present", "true"), f("roof.tile_type", "slate")]
    out, _ = I.adjust_for_panels(facts, P.PanelVerdict("unclear", "cues not decisive"), ASKED)
    assert [x.certainty for x in out] == ["low", "high"]


def test_inspector_runs_the_panel_check_only_when_panels_are_claimed(tmp_path):
    from test_photo_inspect import FakeLLM, make_photos, vlm

    paths = make_photos(tmp_path, ["pv.jpg", "plain.jpg"])
    llm = FakeLLM({"pv.jpg": vlm([f("solar_thermal.present", "true")]),
                   "plain.jpg": vlm([f("roof.tile_type", "slate"), f("solar_thermal.present", "false", "absent")])})
    seen: list[str] = []

    def check(path: Path) -> P.PanelVerdict:
        seen.append(path.name)
        return P.PanelVerdict("pv", "cell grid visible, no pipes")

    store = FactStore(VisitContext.from_files(None, list(paths.values()), visit_id="t"))
    rep = I.run([analysis("pv.jpg", ["roof_overview"]), analysis("plain.jpg", ["roof_overview"])], store, paths, llm,
                panel_check=check)
    assert seen == ["pv.jpg"]
    assert store.claim("pv_existing:main", "pv_existing.present").value is True
    assert not any(x.value is True for x in store.facts_for("solar_thermal:main", "solar_thermal.present"))
    pv = next(p for p in rep.photos if p.file == "pv.jpg")
    assert pv.panel_check.startswith("panel check: pv") and any("solar_thermal.present" in r for r in pv.refused)
