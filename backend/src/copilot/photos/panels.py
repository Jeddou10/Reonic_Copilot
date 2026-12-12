"""PV modules or solar thermal collectors? Decided by code from visible cues (DECISIONS 2026-12-12).

Asked "what is this?", the strong model called an array of PV modules (visible cell grid, no pipes) "solar thermal"
at high certainty, in the slot double-check and in the inspector. So the model is never asked for the kind: it
reports three cues it can see (`prompts/panel_check.md`), and `decide` turns them into a kind:

- cell grid, and no pipes or glass tubes -> `pv`
- pipes or glass tubes, and no cell grid -> `solar_thermal`
- a cell grid AND pipes or tubes -> `both` (two systems, or a mix-up: shown, never resolved to one)
- no panels -> `none`
- anything else (cues unclear) -> `unclear`, which goes to a human

Used by the slot assigner (photos in a PV or solar thermal slot) and by the inspector (photos where it saw panels).
Both call the same prompt on the same image, so the second use is a cache hit.
"""
from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, Field

from copilot.llm import load_prompt

PANEL_CATEGORIES = {"existing_pv": "pv", "solar_thermal": "solar_thermal"}
"""Photo categories this check guards, and the kind each one means."""

Cue = Literal["yes", "no", "unclear"]
PanelKind = Literal["pv", "solar_thermal", "both", "none", "unclear"]


class PanelCuesVLM(BaseModel):
    panels_visible: Cue
    cell_grid: Cue
    pipes: Cue
    glass_tubes: Cue
    note: str = Field(description="One short factual sentence, at most 200 characters")


@dataclass(frozen=True)
class PanelVerdict:
    kind: PanelKind
    why: str
    note: str = ""

    def text(self) -> str:
        return f"panel check: {self.kind} ({self.why})"


def decide(c: PanelCuesVLM) -> PanelVerdict:
    """Pure code: the kind from the cues. Unclear cues never become a kind."""
    thermal = [n for n, v in (("pipes", c.pipes), ("glass tubes", c.glass_tubes)) if v == "yes"]
    if c.panels_visible == "no":
        return PanelVerdict("none", "no panels visible", c.note)
    if c.cell_grid == "yes" and thermal:
        return PanelVerdict("both", f"cell grid and {' and '.join(thermal)} visible", c.note)
    if c.cell_grid == "yes" and c.pipes == "no" and c.glass_tubes != "yes":
        return PanelVerdict("pv", "cell grid visible, no pipes", c.note)
    if thermal and c.cell_grid == "no":
        return PanelVerdict("solar_thermal", f"{' and '.join(thermal)} visible, no cell grid", c.note)
    cues = f"cell grid {c.cell_grid}, pipes {c.pipes}, glass tubes {c.glass_tubes}"
    return PanelVerdict("unclear", f"cues not decisive: {cues}", c.note)


PanelChecker = Callable[[Path], PanelVerdict]


def panel_checker(llm) -> PanelChecker:
    """The strong model at 1536 px, detail high (a cell grid is fine detail), one call per photo (cached)."""
    prompt = load_prompt(Path(__file__).parent / "prompts" / "panel_check.md")

    def check(path: Path) -> PanelVerdict:
        r = llm.vision_json(stage="panel_check", prompt=prompt, image_path=path, schema=PanelCuesVLM, strong=True,
                            long_side=1536, detail="high", max_output_tokens=3000)
        return decide(r.parsed)

    return check
