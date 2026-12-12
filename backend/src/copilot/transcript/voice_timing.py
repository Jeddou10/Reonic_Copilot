"""Approximate sentence start times in a voice note from pauses in the audio.

The recognizer returns text without timestamps. Each sentence is placed by its share of the text across the
speech, then moved to the end of the nearest pause. Times are estimates for seeking, never recognizer output.
"""
from __future__ import annotations

from itertools import pairwise
from pathlib import Path

import numpy as np

DECODE_RATE = 8000  # enough to find pauses, small for long memos
FRAME_S = 0.025
MIN_PAUSE_S = 0.25
SNAP_S = 1.5
SILENCE_RATIO = 0.1  # 20 dB below the recording's own speech level


def sentence_starts(samples: np.ndarray, rate: int, fractions: list[float]) -> list[float]:
    """Start time per sentence, given where each sentence starts as a fraction of the text. 0.0 if unclear."""
    unknown = [0.0] * len(fractions)
    samples = np.asarray(samples, dtype=np.float32).ravel()
    frame = int(rate * FRAME_S) if rate > 0 else 0
    if frame < 1 or samples.size < frame or not np.isfinite(samples).all():
        return unknown
    count = samples.size // frame
    rms = np.sqrt(np.mean(np.square(samples[:count * frame].reshape(count, frame)), axis=1))
    level = np.percentile(rms, 90)
    if level <= 0:
        return unknown
    voiced = np.flatnonzero(rms >= level * SILENCE_RATIO)
    step, duration = frame / rate, samples.size / rate
    onset, end = voiced[0] * step, (voiced[-1] + 1) * step
    pause_ends = [i * step for before, i in pairwise(voiced) if (i - before - 1) * step >= MIN_PAUSE_S]
    candidates = [onset, *pause_ends]
    times, previous = [], -1.0
    for fraction in fractions:
        guess = max(onset + fraction * (end - onset), previous)
        near = [c for c in candidates if c > previous and abs(c - guess) <= SNAP_S]
        previous = min(near, key=lambda c: abs(c - guess)) if near else guess
        times.append(min(round(float(previous), 1), duration))
    return times


def audio_sentence_starts(path: Path, fractions: list[float]) -> list[float]:
    """Decode the note once (mono, float) and estimate sentence starts. Any decoding problem gives 0.0 times."""
    try:
        import av

        resampler = av.AudioResampler(format="flt", layout="mono", rate=DECODE_RATE)
        chunks = []
        with av.open(str(path)) as container:
            for frame in container.decode(audio=0):
                chunks += [out.to_ndarray().ravel() for out in resampler.resample(frame)]
        chunks += [out.to_ndarray().ravel() for out in resampler.resample(None)]
        samples = np.concatenate(chunks) if chunks else np.zeros(0, dtype=np.float32)
        return sentence_starts(samples, DECODE_RATE, fractions)
    except Exception:  # noqa: BLE001 - timing is optional; the transcript must never be lost over it
        return [0.0] * len(fractions)
