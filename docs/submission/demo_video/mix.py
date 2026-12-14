"""The soundtrack of the demo video, made in code: music, sound effects and narration, timed by events.json.

    uv run --no-project --with numpy --with scipy python mix.py <take_dir>

Reads <take_dir>/frames.json and events.json (from record.py) and audio/narration/<key>.wav (from narration.py,
optional), writes <take_dir>/soundtrack.wav (48 kHz stereo). The music is synthesized here (no samples, no licences):
a four-chord pad, a plucked arpeggio with echo and light drums that come in with the app scenes. It ducks under the
narration. Effects: a click per mouse click, a soft tap on the phone, a whoosh per scene change, a chime when an
issue is resolved, a blip per agent step and key ticks while text is typed.
"""
from __future__ import annotations

import json
import sys
import wave
from pathlib import Path

import numpy as np
from scipy.signal import lfilter

HERE = Path(__file__).resolve().parent
SR = 48000
BEAT = 60 / 96  # 96 bpm
RNG = np.random.default_rng(7)  # fixed seed: the same take always sounds the same

# Fmaj7 - G6 - Em7 - Am7, two bars each (MIDI notes; the first is the bass).
CHORDS = [[41, 53, 57, 60, 64], [43, 55, 59, 62, 64], [40, 52, 55, 59, 62], [45, 57, 60, 64, 67]]
CHORD_SECONDS = 8 * BEAT


def hz(midi: float) -> float:
    return 440.0 * 2 ** ((midi - 69) / 12)


def tone(freq: float, seconds: float, harmonics: int = 4, detune_cents: float = 0.0) -> np.ndarray:
    t = np.arange(int(seconds * SR)) / SR
    f = freq * 2 ** (detune_cents / 1200)
    return sum(np.sin(2 * np.pi * f * h * t) / h ** 1.6 for h in range(1, harmonics + 1))


def lowpass(x: np.ndarray, alpha: float) -> np.ndarray:
    """One-pole low-pass along the time axis (alpha near 0 = darker)."""
    return lfilter([alpha], [1, alpha - 1], x, axis=0)


def add(track: np.ndarray, sound: np.ndarray, at: float, gain: float = 1.0, pan: float = 0.0) -> None:
    """Mix a mono or stereo sound into the stereo track at a time in seconds (pan -1 left .. 1 right)."""
    start = int(at * SR)
    if start >= len(track) or start < 0:
        return
    if sound.ndim == 1:
        sound = np.stack([sound * (1 - max(pan, 0)), sound * (1 + min(pan, 0))], axis=1)
    end = min(len(track), start + len(sound))
    track[start:end] += sound[: end - start] * gain


# ---------- music ----------

def pad(seconds: float) -> np.ndarray:
    out = np.zeros((int(seconds * SR) + SR * 3, 2))
    n_chords = int(seconds / CHORD_SECONDS) + 1
    for k in range(n_chords):
        chord = CHORDS[k % len(CHORDS)]
        length = CHORD_SECONDS + 1.6
        t = np.arange(int(length * SR)) / SR
        env = np.minimum(1, t / 1.2) * np.clip((length - t) / 1.6, 0, 1)
        left = sum(tone(hz(n), length, 4, -5) for n in chord[1:]) * env
        right = sum(tone(hz(n), length, 4, +5) for n in chord[1:]) * env
        bass = tone(hz(chord[0]), length, 2) * env * 0.9
        add(out, np.stack([left + bass, right + bass], axis=1), k * CHORD_SECONDS)
    out = lowpass(out, 0.08)
    return out / np.abs(out).max()


def arpeggio(seconds: float, start: float, stop: float) -> np.ndarray:
    out = np.zeros((int(seconds * SR) + SR * 3, 2))
    pattern = [1, 2, 3, 4, 3, 2, 4, 3]
    step = BEAT / 2
    t = np.arange(int(0.9 * SR)) / SR
    pluck_env = np.exp(-t / 0.22)
    i = int(start / step)
    while i * step < stop:
        at = i * step
        chord = CHORDS[int(at / CHORD_SECONDS) % len(CHORDS)]
        note = chord[pattern[i % len(pattern)]] + 12
        pluck = (np.sin(2 * np.pi * hz(note) * t) + 0.25 * np.sin(4 * np.pi * hz(note) * t)) * pluck_env
        add(out, pluck, at, 0.5, pan=0.35 * np.sin(i * 0.7))
        i += 1
    echo = np.zeros_like(out)
    delay = int(3 * step * SR)
    for repeat, gain in enumerate([0.35, 0.18, 0.09], start=1):
        echo[delay * repeat:] += out[: len(out) - delay * repeat][:, ::-1] * gain  # ping-pong
    return out + echo


def drums(seconds: float, start: float, stop: float) -> np.ndarray:
    out = np.zeros((int(seconds * SR) + SR, 2))
    t = np.arange(int(0.35 * SR)) / SR
    kick = np.sin(2 * np.pi * (50 * t + 70 * 0.04 * (1 - np.exp(-t / 0.04)))) * np.exp(-t / 0.14)
    th = np.arange(int(0.04 * SR)) / SR
    noise = RNG.standard_normal(len(th))
    hat = np.diff(noise, prepend=0) * np.exp(-th / 0.008)
    beat = int(np.ceil(start / BEAT))
    while beat * BEAT < stop:
        at = beat * BEAT
        fade = min(1.0, (at - start) / 4, (stop - at) / 3)  # drums ease in and out
        if beat % 2 == 0:
            add(out, kick, at, 0.55 * fade)
        add(out, hat, at + BEAT / 2, 0.10 * fade, pan=0.3)
        beat += 1
    return out


# ---------- effects ----------

def fx_click() -> np.ndarray:
    t = np.arange(int(0.05 * SR)) / SR
    return RNG.standard_normal(len(t)) * np.exp(-t / 0.003) * 0.5 + np.sin(2 * np.pi * 2300 * t) * np.exp(-t / 0.012) * 0.5


def fx_tap() -> np.ndarray:
    t = np.arange(int(0.12 * SR)) / SR
    freq = 900 * np.exp(-t / 0.05) + 350
    return np.sin(2 * np.pi * np.cumsum(freq) / SR) * np.exp(-t / 0.035)


def fx_whoosh() -> np.ndarray:
    n = int(1.1 * SR)
    t = np.arange(n) / SR
    noise = RNG.standard_normal(n)
    cutoff = 0.02 + 0.25 * np.sin(np.pi * t / t[-1]) ** 2  # opens and closes
    y = np.empty(n)
    acc = 0.0
    for i in range(n):
        acc += cutoff[i] * (noise[i] - acc)
        y[i] = acc
    env = np.sin(np.pi * t / t[-1]) ** 2
    pan = np.linspace(-0.8, 0.8, n)  # left to right, like the wipe
    return np.stack([y * env * (1 - np.maximum(pan, 0)), y * env * (1 + np.minimum(pan, 0))], axis=1)


def fx_chime() -> np.ndarray:
    t = np.arange(int(1.2 * SR)) / SR
    out = np.zeros(len(t))
    for delay, f in [(0.0, 1318.5), (0.09, 1975.5)]:
        k = t >= delay
        tt = t[k] - delay
        out[k] += (np.sin(2 * np.pi * f * tt) + 0.2 * np.sin(4 * np.pi * f * tt)) * np.exp(-tt / 0.35)
    return out


def fx_blip() -> np.ndarray:
    t = np.arange(int(0.15 * SR)) / SR
    return np.sin(2 * np.pi * 1046.5 * t) * np.exp(-t / 0.05)


def fx_typing(seconds: float) -> np.ndarray:
    out = np.zeros(int((seconds + 0.2) * SR))
    t = np.arange(int(0.02 * SR)) / SR
    at = 0.0
    while at < seconds:
        tick = RNG.standard_normal(len(t)) * np.exp(-t / 0.002) + np.sin(2 * np.pi * RNG.uniform(1800, 2600) * t) * np.exp(-t / 0.004)
        i = int(at * SR)
        out[i:i + len(t)] += tick * RNG.uniform(0.5, 1.0)
        at += RNG.uniform(0.05, 0.12)
    return out


# ---------- narration ----------

def read_wav(path: Path) -> np.ndarray:
    with wave.open(str(path)) as w:
        rate, channels, width = w.getframerate(), w.getnchannels(), w.getsampwidth()
        data = np.frombuffer(w.readframes(w.getnframes()), dtype={2: np.int16, 4: np.int32}[width]).astype(np.float64)
    data = data.reshape(-1, channels).mean(axis=1) / (2 ** (8 * width - 1))
    if rate != SR:
        data = np.interp(np.arange(int(len(data) * SR / rate)) * rate / SR, np.arange(len(data)), data)
    return data


def smooth(gain: np.ndarray, seconds: float) -> np.ndarray:
    k = int(seconds * SR)
    return np.convolve(gain, np.ones(k) / k, mode="same")


def mix(take: Path) -> Path:
    frames = json.loads((take / "frames.json").read_text())
    events = json.loads((take / "events.json").read_text())
    t0 = frames[0][0]
    at = lambda e: e["t"] - t0  # noqa: E731 - seconds into the video
    length = at(events[-1]) + 0.5
    whooshes = [at(e) for e in events if e["kind"] == "whoosh"]

    n = int(length * SR)
    app_start, app_end = whooshes[1], whooshes[-1]  # the board scene .. the outro card
    music = pad(length)[:n] * 0.55
    music += arpeggio(length, whooshes[0], app_end + 2)[:n] * 0.22
    music += drums(length, app_start, whooshes[-2] + 4)[:n] * 0.8

    voice = np.zeros(len(music))
    speaking = np.zeros(len(music))
    for e in events:
        if e["kind"] != "narration":
            continue
        path = HERE / "audio" / "narration" / f"{e['key']}.wav"
        if not path.exists():
            continue
        line = read_wav(path)
        start = int(at(e) * SR)
        end = min(len(voice), start + len(line))
        voice[start:end] += line[: end - start]
        speaking[start:end] = 1
    has_voice = speaking.any()
    duck = 1 - 0.6 * np.clip(smooth(speaking, 0.4) * 1.3, 0, 1) if has_voice else np.ones(len(music))
    fade_in = np.clip(np.arange(len(music)) / (1.5 * SR), 0, 1)
    fade_out = np.clip((len(music) - np.arange(len(music))) / (3.5 * SR), 0, 1)
    track = music * (duck * fade_in * fade_out)[:, None] * (0.5 if has_voice else 0.62)

    sounds = {"click": (fx_click(), 0.45), "tap": (fx_tap(), 0.35), "resolved": (fx_chime(), 0.22), "step": (fx_blip(), 0.10)}
    whoosh = fx_whoosh()
    for e in events:
        if e["kind"] in sounds:
            sound, gain = sounds[e["kind"]]
            add(track, sound, at(e), gain)
        elif e["kind"] == "whoosh":
            add(track, whoosh, at(e) - 0.15, 0.5)
        elif e["kind"] == "typing":
            add(track, fx_typing(e["seconds"]), at(e), 0.12)
    track += voice[:, None] * 0.95

    track = np.tanh(track * 1.1) / np.tanh(1.1)  # gentle limiter
    out = take / "soundtrack.wav"
    with wave.open(str(out), "wb") as w:
        w.setnchannels(2)
        w.setsampwidth(2)
        w.setframerate(SR)
        w.writeframes((np.clip(track, -1, 1) * 32000).astype(np.int16).tobytes())
    print(f"soundtrack {length:.1f} s, narration {'yes' if has_voice else 'none yet'} -> {out}")
    return out


if __name__ == "__main__":
    mix(Path(sys.argv[1]))
