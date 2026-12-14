"""Build the VisitLens demo video end to end: narration -> recording -> soundtrack -> MP4.

From this folder, with the frontend running (cd frontend && npm start):

    uv run --no-project --with playwright --with numpy --with scipy --with imageio-ffmpeg --with openai python build.py
    ... python build.py --skip-record     # re-mix and re-encode the last take only

Steps:
1. narration.py: one audio file per line of narration.json (OpenAI TTS). Skipped when .env has no OPENAI_API_KEY;
   the video then has music, effects and captions only.
2. record.py: real clicks in the real app, framed as laptop and phone, into build/frames/.
3. mix.py: music, effects and narration timed by build/events.json, into build/soundtrack.wav.
4. ffmpeg: the timestamped frames at a steady 30 fps plus the soundtrack, into visitlens_demo.mp4.
"""
from __future__ import annotations

import argparse
import asyncio
import json
import subprocess
from pathlib import Path

import imageio_ffmpeg

import mix
import narration
import record

HERE = Path(__file__).resolve().parent


def encode(take: Path, soundtrack: Path, out: Path) -> None:
    """Frames arrive whenever the picture changed; each one is shown until the next one, then resampled to 30 fps."""
    frames = json.loads((take / "frames.json").read_text())
    events = json.loads((take / "events.json").read_text())
    end = events[-1]["t"]
    lines = ["ffconcat version 1.0"]
    for (t, name), (t_next, _) in zip(frames, frames[1:] + [[end, None]]):
        lines.append(f"file 'frames/{name}'")
        lines.append(f"duration {max(t_next - t, 0.001):.4f}")
    lines.append(f"file 'frames/{frames[-1][1]}'")  # ffconcat needs the last file twice for its duration to count
    (take / "frames.ffconcat").write_text("\n".join(lines), encoding="utf-8")

    ffmpeg = imageio_ffmpeg.get_ffmpeg_exe()
    subprocess.run([
        ffmpeg, "-y", "-loglevel", "error", "-f", "concat", "-safe", "0", "-i", str(take / "frames.ffconcat"),
        "-i", str(soundtrack), "-vf", "fps=30,format=yuv420p", "-c:v", "libx264", "-preset", "slow", "-crf", "22",
        "-tune", "animation", "-c:a", "aac", "-b:a", "192k", "-shortest", "-movflags", "+faststart", str(out),
    ], check=True)
    print(f"video -> {out} ({out.stat().st_size / 1e6:.1f} MB)")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--take", type=Path, default=HERE / "build", help="folder for frames and events (gitignored)")
    parser.add_argument("--out", type=Path, default=HERE / "visitlens_demo.mp4")
    parser.add_argument("--skip-record", action="store_true", help="reuse the frames of the last take")
    args = parser.parse_args()

    narration.make_all()
    if not args.skip_record:
        asyncio.run(record.record(args.take))
    soundtrack = mix.mix(args.take)
    encode(args.take, soundtrack, args.out)


if __name__ == "__main__":
    main()
