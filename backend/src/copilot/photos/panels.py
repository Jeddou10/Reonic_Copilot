"""PV modules or solar thermal collectors? Decided by code from visible cues (DECISIONS 2026-12-12).

Asked "what is this?", the strong model called an array of PV modules (visible cell grid, no pipes) "solar thermal"
at high certainty, in the slot double-check and in the inspector. So the model is never asked for the kind: it
reports three cues it can see (`prompts/panel_check.md`), and `decide` turns them into a kind:

- cell grid, and no pipes or glass tubes -> `pv`
- pipes or glass tubes, and no cell grid -> `solar_thermal`
- a cell grid AND pipes or tubes -> `both` (two systems, or a mix-up: shown, never resolved to one)
- no panels -> `none`
- anything else (cues unclear) -> `unclear`, which goes to a human

When the cues are unclear and the model gave a box around the panels, it looks once more at a zoomed crop of that
box (enlarged by plain resampling, no sharpening; reasoning medium). The catalog photos are 1408 px wide, so a
"full-resolution" retry would send the same pixels: only a crop makes the cells bigger. Still unclear -> a human.

Used by the slot assigner (photos in a PV or solar thermal slot) and by the inspector (photos where it saw panels).
Both call the same prompt on the same image, so the second use is a cache hit.
"""
from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

from PIL import Image, ImageOps
from pydantic import BaseModel, Field

from copilot.config import settings
from copilot.llm import load_prompt
from copilot.llm.images import file_sha256

PANEL_CATEGORIES = {"existing_pv": "pv", "solar_thermal": "solar_thermal"}
"""Photo categories this check guards, and the kind each one means."""

Cue = Literal["yes", "no", "unclear"]
PanelKind = Literal["pv", "solar_thermal", "both", "none", "unclear"]


class PanelBox(BaseModel):
    x: float
    y: float
    w: float
    h: float


class PanelCuesVLM(BaseModel):
    panels_visible: Cue
    cell_grid: Cue
    pipes: Cue
    glass_tubes: Cue
    note: str = Field(description="One short factual sentence, at most 200 characters")
    panels_box: PanelBox | None = Field(description="Box around all panels as fractions of the image; null if none")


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


ZOOM_LONG_SIDE = 1536
ZOOM_MARGIN = 0.10


def zoom_crop(path: Path, box: PanelBox, out_dir: Path) -> Path | None:
    """PNG crop of the panel box (10 % margin), enlarged to ZOOM_LONG_SIDE by Lanczos resampling (no sharpening).
    Deterministic, so the vision cache key is stable. None when the box is degenerate."""
    x0, y0 = max(0.0, box.x - ZOOM_MARGIN * box.w), max(0.0, box.y - ZOOM_MARGIN * box.h)
    x1, y1 = min(1.0, box.x + box.w * (1 + ZOOM_MARGIN)), min(1.0, box.y + box.h * (1 + ZOOM_MARGIN))
    if x1 - x0 < 0.02 or y1 - y0 < 0.02:
        return None
    out_dir.mkdir(parents=True, exist_ok=True)
    out = out_dir / f"{file_sha256(path)[:16]}_panels_{x0:.3f}_{y0:.3f}_{x1:.3f}_{y1:.3f}.png"
    if out.is_file():
        return out
    with Image.open(path) as im:
        im = ImageOps.exif_transpose(im).convert("RGB")
        W, H = im.size
        im = im.crop((round(x0 * W), round(y0 * H), round(x1 * W), round(y1 * H)))
        scale = ZOOM_LONG_SIDE / max(im.size)
        if scale > 1:
            im = im.resize((round(im.width * scale), round(im.height * scale)), Image.Resampling.LANCZOS)
        im.save(out, format="PNG")
    return out


def panel_checker(llm, crop_dir: Path | None = None) -> PanelChecker:
    """The strong model at 1536 px, detail high (a cell grid is fine detail), one call per photo (cached); a zoomed
    crop of the panels with more reasoning when the cues are unclear."""
    prompt = load_prompt(Path(__file__).parent / "prompts" / "panel_check.md")
    crop_dir = crop_dir or settings.copilot_cache_dir.parent / "crops"

    def ask(image: Path, effort: str | None = None) -> PanelCuesVLM:
        return llm.vision_json(stage="panel_check", prompt=prompt, image_path=image, schema=PanelCuesVLM, strong=True,
                               long_side=ZOOM_LONG_SIDE, detail="high", max_output_tokens=3000, effort=effort).parsed

    def check(path: Path) -> PanelVerdict:
        first = ask(path)
        v = decide(first)
        if v.kind != "unclear" or first.panels_box is None:
            return v
        zoomed = zoom_crop(path, first.panels_box, crop_dir)
        if zoomed is None:
            return v
        z = decide(ask(zoomed, effort="medium"))
        if z.kind == "unclear":
            return PanelVerdict("unclear", f"{v.why}; also on a zoomed crop", z.note)
        return PanelVerdict(z.kind, f"{z.why}, on a zoomed crop of the panels", z.note)

    return check
