"""Narration for the demo video: one WAV per line of narration.json, made with OpenAI text-to-speech.

    uv run --no-project --with openai python narration.py

Settings come from the repo's .env, like every model name in this project:
    OPENAI_API_KEY=...
    COPILOT_TTS_MODEL=...            e.g. a current OpenAI TTS model
    COPILOT_TTS_VOICE=...            e.g. a voice that model offers
    COPILOT_TTS_INSTRUCTIONS=...     optional speaking style, for models that accept it

Each line is generated once and kept in audio/narration/ with the text and settings it was made from
(manifest.json); a line is made again only when its text or a setting changes. The whole script is about 1,700
characters, a few cents. Without OPENAI_API_KEY this does nothing and the video is built without a voice.

This is not a pipeline call, so it does not go through backend/src/copilot/llm/ (see docs/DECISIONS.md).
"""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
OUT = HERE / "audio" / "narration"


def settings() -> dict[str, str]:
    """The .env values (environment variables win), without printing any of them."""
    values: dict[str, str] = {}
    env = ROOT / ".env"
    if env.exists():
        for line in env.read_text(encoding="utf-8").splitlines():
            if "=" in line and not line.lstrip().startswith("#"):
                key, value = line.split("=", 1)
                values[key.strip()] = value.strip().strip('"').strip("'")
    for key in ("OPENAI_API_KEY", "COPILOT_TTS_MODEL", "COPILOT_TTS_VOICE", "COPILOT_TTS_INSTRUCTIONS"):
        if os.environ.get(key):
            values[key] = os.environ[key]
    return values


def make_all() -> None:
    cfg = settings()
    if not cfg.get("OPENAI_API_KEY"):
        print("narration: no OPENAI_API_KEY in .env, building without a voice")
        return
    model, voice = cfg.get("COPILOT_TTS_MODEL"), cfg.get("COPILOT_TTS_VOICE")
    if not model or not voice:
        raise SystemExit("narration: set COPILOT_TTS_MODEL and COPILOT_TTS_VOICE in .env (see narration.py)")
    instructions = cfg.get("COPILOT_TTS_INSTRUCTIONS", "")

    from openai import OpenAI  # only needed when there is something to make

    client = OpenAI(api_key=cfg["OPENAI_API_KEY"])
    lines = {k: v for k, v in json.loads((HERE / "narration.json").read_text(encoding="utf-8")).items() if not k.startswith("_")}
    OUT.mkdir(parents=True, exist_ok=True)
    manifest_path = OUT / "manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8")) if manifest_path.exists() else {}
    made = chars = 0
    for key, text in lines.items():
        fingerprint = hashlib.sha256(json.dumps([model, voice, instructions, text]).encode()).hexdigest()[:16]
        path = OUT / f"{key}.wav"
        if path.exists() and manifest.get(key) == fingerprint:
            continue
        extra = {"instructions": instructions} if instructions else {}
        audio = client.audio.speech.create(model=model, voice=voice, input=text, response_format="wav", **extra)
        path.write_bytes(audio.content)
        manifest[key] = fingerprint
        made += 1
        chars += len(text)
    manifest_path.write_text(json.dumps(manifest, indent=1), encoding="utf-8")
    print(f"narration: {made} line(s) made ({chars} characters), {len(lines) - made} from the cache")


if __name__ == "__main__":
    make_all()
