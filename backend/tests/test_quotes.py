"""One verbatim quote check (copilot.fusion.quotes) for the Fact Store gate and for grounding: a quote accepted when a
fact is written is never rejected later in grounding (before #106 the two matchers differed; with #106 a flag whose
quote was dropped in grounding would disappear). Synthetic segments, no model calls."""
from __future__ import annotations

import pytest

from copilot.fusion import FactStore, Segment, VisitContext
from copilot.fusion.quotes import check_quote, find_verbatim
from copilot.grounding import check_evidence

LINES = [
    "They're beaver tails, I think.",                 # 0
    "The fuse says sixty-three amps.",                # 1
    "About 6,5 kWp, and the old one was 5 kWp.",      # 2
    "The roof is twenty-eight degrees.",         # 3 non-breaking space
    "The ﬁrst cabinet is full…",                      # 4 ligature and ellipsis
    "It is a Café roof tile.",                  # 5 decomposed accent
    "Yes, “the meter” – the white one.",              # 6 curly quotes and dash
]


def ctx() -> VisitContext:
    c = VisitContext(visit_id="q", segments=[Segment(i, 10.0 * i, "Speaker 1", t) for i, t in enumerate(LINES)],
                     photos=set())
    c.add_voice_note("note.m4a", {"segments": [{"timeSeconds": 1.0, "text": "Screw fuses in the cabinet."},
                                               {"timeSeconds": 4.0, "text": "And a second one."}]})
    return c


CASES = [  # (quote, segments, voice file, should hold)
    ("beaver tails", [0], None, True),
    ("They’re BEAVER tails", [0], None, True),                   # curly apostrophe, case
    ("I think. The fuse says", [0, 1], None, True),               # spans two contiguous segments
    ("I think. The fuse says", [0, 2], None, False),              # not contiguous: never bridges a gap
    ("beaver tails", [0, 1], None, True),                         # inside a contiguous run
    ("beaver tails", [0, 2], None, False),                        # gap: was accepted at fact time, dropped in grounding
    ("beaver tails", [0, 99], None, False),                       # a cited segment does not exist
    ("beaver tails", [], None, False),
    ("5 kWp", [2], None, True),                                   # the second figure, a whole number
    ("About 6", [2], None, False),                                # cut-off number (6,5)
    ("5 kWp, and", [2], None, False),                             # "5 kWp" inside "6,5 kWp" only
    ("twenty-eight degrees", [3], None, True),                    # non-breaking space in the source
    ("roof is twenty-eight", [3], None, True),
    ("The first cabinet is full...", [4], None, True),            # ligature, ellipsis (NFKC)
    ("a Café roof tile", [5], None, True),                        # precomposed quote, decomposed source
    ("a Cafe roof tile", [5], None, False),                       # a missing accent is another word
    ('"the meter" - the white one', [6], None, True),             # straight quotes and hyphen
    ("no", [0], None, False),                                     # too short
    ("tails, I", [0], None, True),
    ("ails", [0], None, False),                                   # partial word
    ("Screw fuses", [0], "note.m4a", True),                       # voice note
    ("fuses in the cabinet. And a second", [0, 1], "note.m4a", True),
    ("Screw fuses", [0], "other.m4a", False),                     # voice note not in this visit
]


@pytest.mark.parametrize("quote,segments,file,holds", CASES)
def test_fact_gate_and_grounding_agree(quote, segments, file, holds):
    c = ctx()
    kind = "voice_note" if file else "transcript"
    exact, _, why = check_quote(c, kind, quote, segments, file)
    assert (exact is not None) is holds, why

    # grounding, on an evidence entry as it reaches the output
    ev = {"type": kind, "segments": segments, "time": 0.0, "quote": quote, **({"file": file} if file else {})}
    grounded, reason = check_evidence(ev, c)
    assert (grounded is not None) is holds, reason

    # the Fact Store gate, on a fact citing the same evidence
    store = FactStore(c)
    store.set_speaker("Speaker 1", "homeowner")  # one speaker: only the quote rule can fail
    res = store.record_fact({"topic": "property.scaffolding_note", "value": "x", "kind": "stated",
                             "extractedBy": {"stage": "transcript_analyst"}, "evidence": [ev]})
    if holds:
        assert not [r for r in res.reasons if "quote" in r], res.reasons
    else:  # rejected, by the quote rule or earlier by the gate's own evidence check
        assert not res.ok and res.reasons
    if holds:  # what grounding returns is the exact text of the source
        assert grounded["quote"] == exact and exact in " ".join(
            (c.voice_notes[file] if file else c.segments)[i].text for i in sorted(set(segments)))


def test_exact_span_keeps_the_source_characters():
    assert find_verbatim("roof is twenty-eight", LINES[3]) == "roof is twenty-eight"
    assert find_verbatim("first cabinet", LINES[4]) == "ﬁrst cabinet"
    assert find_verbatim("a Café roof", LINES[5]) == "a Café roof"
    assert find_verbatim("Café", LINES[5]) == "Café"  # the accent of the last letter stays in the span
    assert find_verbatim('"the meter" - the', LINES[6]) == "the meter” – the"  # edge quote marks are dropped


def test_equal_text_always_matches_and_never_inside_one_character():
    """Review: the quote is normalised like the source (Greek final sigma), and a match never splits one source
    character's NFKC expansion (½ -> 1⁄2, ² -> 2)."""
    assert find_verbatim("ΟΔΟΣ", "ΟΔΟΣ") == "ΟΔΟΣ"
    assert find_verbatim("is 1", "It is ½ full") is None and find_verbatim("is ½", "It is ½ full") == "is ½"
    assert find_verbatim("102 m", "about 10² m") is None
    for line in LINES:  # every whole-word piece of a source line is found, as itself
        words = line.split()
        for i in range(len(words)):
            for j in range(i + 1, len(words) + 1):
                piece = " ".join(words[i:j])
                if len(piece.strip(" .,!?;:\"'“”…–-")) >= 2:
                    assert find_verbatim(piece, line) is not None, piece


def test_segment_indices_must_be_a_list():
    assert check_quote(ctx(), "transcript", "beaver tails", 0)[2] == "no segment indices"
