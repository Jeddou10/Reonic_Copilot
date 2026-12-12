"""Pick a small number of meeting windows to revisit, without another retrieval service."""
from __future__ import annotations

import re

from copilot.fusion.models import OpenQuestion
from copilot.transcript.sources import WINDOW_CHARS, Turn, windows

MAX_SEARCH_WINDOWS = 2
_IGNORED = {"customer", "property", "existing", "current", "present", "needed", "wants", "main", "location"}
_WORDS = re.compile(r"[^\W\d_]+")


def search_windows(meeting: list[Turn], questions: list[OpenQuestion], roles: dict[str, str]):
    """Rank windows by cited segment first, then distinctive words in the topic key.

    Keyword matches only decide what gets another read; they never license an answer.
    Generic words such as ``location`` do not count. A topic with no distinctive matching words needs a cited
    segment hint to be selected.
    """
    if not questions:
        return
    hints = [(q, set(q.candidate_segments or ()),
              {w for w in _WORDS.findall(q.topic.lower()) if len(w) >= 3 and w not in _IGNORED})
             for q in questions]
    ranked = []
    # Use the same window limits as the first read; never use evidence from unmapped speakers as a retrieval hit.
    for window in windows([t for t in meeting if len(t.text) <= WINDOW_CHARS]):
        known = [t for t in window if roles.get(t.speaker) in {"consultant", "homeowner", "other_present"}]
        indices = {t.index for t in known}
        words = {w for t in known for w in _WORDS.findall(t.text.lower())}
        matches = {(q.entity, q.topic): (len(indices & segments), len(words & terms))
                   for q, segments, terms in hints if indices & segments or words & terms}
        if matches:
            rank = max(matches.values())
            ranked.append((rank, len(matches), window, set(matches)))
    ranked.sort(key=lambda row: (row[0], row[1]), reverse=True)
    for _, _, window, targets in ranked[:MAX_SEARCH_WINDOWS]:
        yield window, targets
