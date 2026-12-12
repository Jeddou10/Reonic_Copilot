"""The one verbatim quote check. Used when a fact is written (copilot.fusion.verify) and again in grounding
(copilot.grounding.verifier), so a quote accepted at one step is never rejected at the other.

A transcript or voice-note quote holds when:
- it cites segment indices that exist and are contiguous (a quote never bridges a gap between turns);
- it appears in the text of those segments, joined by spaces, ignoring case, whitespace, Unicode compatibility forms
  (NFKC: non-breaking spaces, ligatures, "…"; not superscripts or fractions), curly quotes, dash variants and the quote's edge punctuation;
- it is a whole match: no partial words ("no" never inside "know") and no partial numbers ("5 kWp" never inside
  "6,5 kWp", "6" never the start of "6,5").

`find_verbatim` returns the exact source span, so grounding can show the planner what was really said.
"""
from __future__ import annotations

import re
import unicodedata
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from copilot.fusion.context import Segment, VisitContext

TALK = ("transcript", "voice_note")
EDGE = " .,!?;:\"'"
"""Edge punctuation a quote may carry or drop (after normalising)."""
_SAME_CHAR = str.maketrans({"’": "'", "‘": "'", "‚": "'", "“": '"', "”": '"', "„": '"',
                            "–": "-", "—": "-", "‐": "-", "‑": "-", "−": "-"})


def _norm(s: str) -> str:
    """One character cluster, normalised. Superscripts and fractions (category No: ², ½) keep their form: NFKC would
    make "10²" read "102" and "½" read "1⁄2", a different number."""
    if unicodedata.category(s[0]) == "No":
        return s.lower()
    return unicodedata.normalize("NFKC", s).translate(_SAME_CHAR).lower()


def _normalised(text: str) -> tuple[str, list[int]]:
    """The text normalised cluster by cluster (a base character with its combining marks), and for every normalised
    character the index of the source character it came from, so a match maps back to the exact source span."""
    out: list[str] = []
    owner: list[int] = []
    i = 0
    while i < len(text):
        j = i + 1
        while j < len(text) and unicodedata.combining(text[j]):
            j += 1
        for ch in _norm(text[i:j]):
            out.append(ch)
            owner.append(i)
        i = j
    return "".join(out), owner


def find_verbatim(quote: Any, text: Any) -> str | None:
    """The span of `text` the quote stands for, or None (rules in the module docstring)."""
    if not isinstance(quote, str) or not isinstance(text, str):
        return None
    q = re.sub(r"\s+", " ", _normalised(quote)[0]).strip(EDGE)  # built like the source, so equal text always matches
    if len(q) < 2:
        return None
    body = "".join(r"\s+" if ch == " " else re.escape(ch) for ch in q)
    before = r"(?<!\w)" + (r"(?<!\d[.,])" if q[0].isdigit() else "")
    after = r"(?!\w)" + (r"(?![.,]\d)" if q[-1].isdigit() else "")
    norm, owner = _normalised(text)
    for m in re.finditer(before + body + after, norm):
        a, b = m.start(), m.end()
        # whole source characters only: "is 1" never matches "is ½" (NFKC 1⁄2), "102" never "10²"
        if (a > 0 and owner[a - 1] == owner[a]) or (b < len(norm) and owner[b] == owner[b - 1]):
            continue
        return _span(text, owner, a, b)
    return None


def _span(text: str, owner: list[int], a: int, b: int) -> str:
    end = owner[b - 1] + 1
    while end < len(text) and unicodedata.combining(text[end]):  # keep the marks of the last character
        end += 1
    return text[owner[a]:end]


def quote_in(quote: str, source: str) -> bool:
    """True if the quote is verbatim in the source text (see `find_verbatim`)."""
    return find_verbatim(quote, source) is not None


def cited_segments(ctx: VisitContext, kind: str, indices: Any, file: str | None = None
                   ) -> tuple[list[Segment] | None, str]:
    """(segments, '') or (None, reason): the cited indices must exist and be contiguous, in the meeting transcript
    or in the named voice note."""
    if not isinstance(indices, list | tuple) or not indices or any(not isinstance(i, int) or isinstance(i, bool) for i in indices):
        return None, "no segment indices"
    idx = sorted(set(indices))
    if idx != list(range(idx[0], idx[-1] + 1)):
        return None, f"segments {idx} are not contiguous"
    if kind == "transcript":
        segs = [ctx.segment(i) for i in idx]
    elif kind == "voice_note":
        if not file or file not in ctx.voice_notes:
            return None, f"voice note {file!r} is not in this visit"
        segs = [ctx.voice_segment(file, i) for i in idx]
    else:
        return None, f"{kind!r} evidence has no segments"
    if any(s is None for s in segs):
        return None, f"segments {idx} do not exist"
    return segs, ""  # type: ignore[return-value]


def check_quote(ctx: VisitContext, kind: str, quote: Any, indices: Any, file: str | None = None
                ) -> tuple[str | None, list[Segment], str]:
    """(exact source span, cited segments, '') when the quote holds, else (None, segments or [], reason)."""
    segs, why = cited_segments(ctx, kind, indices, file)
    if segs is None:
        return None, [], why
    exact = find_verbatim(quote, " ".join(s.text for s in segs))
    if exact is None:
        return None, segs, f"quote {quote!r} is not in segments {[s.index for s in segs]}"
    return exact, segs, ""
