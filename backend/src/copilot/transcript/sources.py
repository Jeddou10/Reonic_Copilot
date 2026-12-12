"""Address model excerpts without renumbering the original evidence."""
from __future__ import annotations

import re
from collections.abc import Iterator
from dataclasses import dataclass

from copilot.fusion.context import Segment
from copilot.transcript.models import Anchor

WINDOW_TURNS = 40
OVERLAP_TURNS = 10
WINDOW_CHARS = 12000
_SENTENCE_BREAK = re.compile(
    r"(?<=[.!?؟])\s+(?!\s|(?:no|not|sorry|correction|actually|i mean|wait|nein|nicht|moment|ich meine|eigentlich|"
    r"pardon|non|pas|ich korrigiere|je corrige|je veux dire|plutôt|"
    r"[أا]قصد|تصحيح|و?ليس|و?ليست|لا)\b)", re.IGNORECASE,
)


@dataclass(frozen=True)
class Turn:
    index: int
    start: int
    time: float
    speaker: str
    text: str

    @property
    def ref(self) -> str:
        return f"{self.index}:{self.start}"

    def as_input(self) -> dict:
        return {"turn": self.ref, "speaker": self.speaker, "text": self.text}


def turns(segments: list[Segment], *, split_sentences: bool = False) -> list[Turn]:
    out = []
    for seg in segments:
        breaks = list(_SENTENCE_BREAK.finditer(seg.text)) if split_sentences or len(seg.text) > WINDOW_CHARS else []
        starts = [0, *(m.end() for m in breaks)]
        ends = [*(m.start() for m in breaks), len(seg.text)]
        for start, end in zip(starts, ends, strict=True):
            excerpt = seg.text[start:end]
            text = excerpt.strip()
            if text:
                offset = start + len(excerpt) - len(excerpt.lstrip())
                out.append(Turn(seg.index, offset, seg.time, seg.speaker, text))
    return out


def windows(source: list[Turn]) -> Iterator[list[Turn]]:
    start = 0
    while start < len(source):
        end, size = start, 0
        while end < min(start + WINDOW_TURNS, len(source)):
            size += len(source[end].text)
            if end > start and size > WINDOW_CHARS:
                break
            end += 1
        yield source[start:end]
        if end == len(source):
            break
        start = max(start + 1, end - OVERLAP_TURNS)


def locate(anchor: Anchor, allowed: dict[str, Turn]) -> tuple[Turn, int] | None:
    turn = allowed.get(anchor.turn)
    if turn is None or not anchor.quote.strip() or len(anchor.quote.strip()) < 2:
        return None
    matches = list(re.finditer(r"(?<!\w)" + re.escape(anchor.quote) + r"(?!\w)", turn.text))
    return (turn, matches[0].start()) if len(matches) == 1 else None
