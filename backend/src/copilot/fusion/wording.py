"""Match another checklist's wording to a known title by its content words (docs/FACT_STORE.md, "Any checklist").

The item-topic hints and the photo slot map are written in the example checklist's words. Another checklist asks the
same things in its own words ("Electricity meter number" for "Meter number", "Core hole, inside wall" for "Wall
penetration, inside"). Exact and close title matching come first; this is the fallback for what they leave unmatched.

Rule: a known title matches when most of its content words occur in the new wording, at least two of them, and no
other known title scores as high. Words are compared by a short stem ("neighbouring" = "neighbour", "merged" =
"merging"), with a small product vocabulary of synonyms ("swap" = "change", "where" = "location", "type plate" =
"nameplate"). Opposite sides never match ("inside" vs "outside", "indoor" vs "outdoor"), and register numbers must be
the same ("1.8.0" never matches "2.8.0"). Callers still validate the result (types, options, topic catalog).
"""
from __future__ import annotations

import re
from collections.abc import Callable, Hashable, Iterable, Sequence
from typing import TypeVar

T = TypeVar("T")

MIN_SHARED = 2
MIN_COVERAGE = 0.5
"""Share of the known title's content words found in the new wording."""

STOPWORDS = {
    "a", "an", "the", "of", "to", "is", "are", "be", "been", "for", "on", "in", "at", "from", "by", "with", "and", "or",
    "if", "only", "how", "what", "which", "who", "does", "do", "did", "should", "shall", "will", "would", "can", "could",
    "there", "any", "have", "has", "had", "more", "information", "about", "note", "notes", "photo", "photos", "picture",
    "pictures", "it", "its", "this", "that", "these", "those", "x", "s", "incl", "included", "including", "e", "g",
    "please", "seen", "view", "showing", "some", "new", "planned", "current", "existing", "else", "anything",
}
SYNONYMS = {
    "where": "location", "located": "location", "situated": "location", "place": "location", "spot": "location",
    "position": "location",
    "swap": "change", "swapped": "change", "swapping": "change", "exchange": "change", "exchanged": "change",
    "far": "distance", "type plate": "nameplate", "rating plate": "nameplate", "name plate": "nameplate",
    "core hole": "penetration", "wall opening": "penetration", "neighboring": "neighbouring",
}
OPPOSITES = [("insi", "outs"), ("indo", "outd")]
STEM = 4


def words(text: str) -> set[str]:
    """Content-word stems of a title; register numbers ("1.8.0") stay whole."""
    t = re.sub(r"<[^>]+>", " ", text or "").lower().replace("'s", " ")
    for phrase, to in SYNONYMS.items():
        if " " in phrase:
            t = t.replace(phrase, to)
    out = set()
    for w in re.findall(r"\d+(?:[.,]\d+)*|[^\W\d_]+", t):
        w = SYNONYMS.get(w, w)
        if w in STOPWORDS:
            continue
        out.add(w if w[0].isdigit() else w[:STEM])
    return out


def _numbers(ws: Iterable[str]) -> set[str]:
    return {w for w in ws if w[0].isdigit()}


def score(new: set[str], known: set[str]) -> tuple[float, int]:
    """(share of the known title's words in the new wording, words shared); (0, 0) when they cannot be the same
    thing. More shared words break a tie ("Both meter numbers, if merged" is the merge item, not "Meter number")."""
    shared = new & known
    if len(shared) < MIN_SHARED or not known or _numbers(new) != _numbers(known):
        return 0.0, 0
    for a, b in OPPOSITES:
        for one, other in ((a, b), (b, a)):
            if one in new and other in known and one not in known:
                return 0.0, 0
    cover = len(shared) / len(known)
    return (cover, len(shared)) if cover >= MIN_COVERAGE else (0.0, 0)


def best_match(new_text: str, candidates: Sequence[tuple[str, T]], same: Callable[[T], Hashable] = id,
               reverse: bool = False) -> T | None:
    """The one candidate (known title, value) whose title the new wording matches best; None when nothing matches or
    two different values tie (a guess would answer the item from the wrong topic). `same` says when two candidates
    are the same answer (equal duplicates do not tie). `reverse`: `new_text` is the known wording and the candidates
    are the new checklist's (an option label of a hint looked up among another checklist's options)."""
    new = words(new_text)
    scored = sorted((((score(words(title), new) if reverse else score(new, words(title))), n)
                     for n, (title, _) in enumerate(candidates)), reverse=True)
    if not scored or scored[0][0][0] == 0.0:
        return None
    top = scored[0][0]
    winners = {same(candidates[n][1]): candidates[n][1] for s, n in scored if s == top}
    return next(iter(winners.values())) if len(winners) == 1 else None
