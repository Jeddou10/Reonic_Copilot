"""Voice-note sentences get approximate start times from pauses in the audio. No network."""
from __future__ import annotations

import wave

import numpy as np
import pytest
from test_voice_notes import make_llm

from copilot.transcript import voice_notes, voice_timing

RATE = 8000
NOTE = "Die Tür ist 70, nein, 68 cm breit. I couldn't see the main fuse. Der Zähler lautet 1ESY0078."


def bursts(spans, *, total, amplitude=0.5, rate=RATE):
    """A tone during each (start, end) span in seconds, silence elsewhere."""
    samples = np.zeros(int(total * rate), dtype=np.float32)
    for start, end in spans:
        t = np.arange(int(start * rate), int(end * rate))
        samples[t] = amplitude * np.sin(2 * np.pi * 220 * t / rate)
    return samples


SPANS = [(0.6, 2.1), (2.6, 4.4), (5.0, 6.5)]
STARTS = [start for start, _ in SPANS]


def fractions(text):
    return [offset / len(text) for offset, _ in voice_notes.split_sentences(text)]


def test_sentences_are_exact_substrings_and_corrections_stay_attached():
    text = "Die Kellertür: 70 cm. Nein, elle fait 68 centimètres.  The roof is 40 degrees! Wait, 45. Ok?"
    pieces = voice_notes.split_sentences(text)
    assert [piece for _, piece in pieces] == [
        "Die Kellertür: 70 cm. Nein, elle fait 68 centimètres.", "The roof is 40 degrees! Wait, 45.", "Ok?",
    ]
    assert all(text[offset:offset + len(piece)] == piece for offset, piece in pieces)
    assert " ".join(piece for _, piece in pieces).split() == text.split()


@pytest.mark.parametrize("text", ["", "One sentence only.", "No stop at the end", "  Padded.  "])
def test_empty_or_single_sentence_is_one_segment(text):
    (offset, piece), = voice_notes.split_sentences(text)
    assert piece == text.strip() and text[offset:offset + len(piece)] == piece


def test_sentence_starts_snap_to_the_pauses_in_the_audio():
    samples = bursts(SPANS, total=7.0)
    times = voice_timing.sentence_starts(samples, RATE, fractions(NOTE))
    assert times == sorted(times) and len(times) == 3
    assert times == pytest.approx(STARTS, abs=0.15)
    assert all(t == round(t, 1) for t in times)


def test_quiet_recordings_use_their_own_speech_level():
    samples = bursts(SPANS, total=7.0, amplitude=0.002)
    assert voice_timing.sentence_starts(samples, RATE, fractions(NOTE)) == pytest.approx(STARTS, abs=0.15)


def test_without_pauses_times_follow_the_text_and_stay_in_bounds():
    samples = bursts([(0.0, 2.0)], total=2.0)
    times = voice_timing.sentence_starts(samples, RATE, [0.0, 0.5, 0.99])
    assert times == [0.0, 1.0, 2.0]


@pytest.mark.parametrize("samples, rate", [
    (np.zeros(RATE * 2, dtype=np.float32), RATE),  # silence only
    (np.array([], dtype=np.float32), RATE),  # nothing decoded
    (np.full(RATE, np.nan, dtype=np.float32), RATE),  # broken samples
    (bursts(SPANS, total=7.0), 0),  # impossible rate
])
def test_odd_audio_falls_back_to_time_zero(samples, rate):
    assert voice_timing.sentence_starts(samples, rate, [0.0, 0.4, 0.8]) == [0.0, 0.0, 0.0]


def test_undecodable_file_falls_back_to_time_zero(tmp_path):
    broken = tmp_path / "broken.m4a"
    broken.write_bytes(b"not audio")
    assert voice_timing.audio_sentence_starts(broken, [0.0, 0.5]) == [0.0, 0.0]


def test_voice_note_segments_get_increasing_times_from_the_recording(tmp_path):
    audio = tmp_path / "memo.wav"
    pcm = (bursts(SPANS, total=7.0, rate=16000) * 32767).astype("<i2")
    with wave.open(str(audio), "wb") as output:
        output.setparams((1, 2, 16000, 0, "NONE", "not compressed"))
        output.writeframes(pcm.tobytes())
    llm, calls = make_llm(tmp_path)
    result = voice_notes.transcribe_voice_note(audio, llm=llm)
    assert len(calls) == 1
    assert [s.text for s in result.segments] == [
        "Die Tür ist 70, nein, 68 cm breit.", "I couldn't see the main fuse.", "Der Zähler lautet 1ESY0078.",
    ]
    assert {s.speaker for s in result.segments} == {"Consultant"}
    times = [s.time_seconds for s in result.segments]
    assert times[0] < times[1] < times[2]
    assert times == pytest.approx(STARTS, abs=0.15)


def test_voice_facts_keep_sentence_order_when_times_tie():
    """Timing fell back to 0.0 for every sentence: the later sentence (a correction) must still count as later."""
    from copilot.fusion.context import VisitContext
    from copilot.fusion.models import Evidence, Fact
    from copilot.fusion.verify import fact_time

    ctx = VisitContext(visit_id="v")
    ctx.add_voice_note("memo.m4a", {"segments": [{"text": "The door is 80 wide.", "timeSeconds": 0.0},
                                                 {"text": "Correction, it is 71.", "timeSeconds": 0.0}]})

    def fact(segment: int, quote: str) -> Fact:
        return Fact(id=f"f{segment}", entity="hp_indoor", topic="hp_indoor.passage_width_cm", kind="stated",
                    evidence=[Evidence(type="voice_note", file="memo.m4a", segments=[segment], quote=quote)],
                    confidence=0.9, extracted_by={"stage": "transcript"})

    assert fact_time(fact(0, "The door is 80 wide."), ctx) < fact_time(fact(1, "Correction, it is 71."), ctx)
