# Product demo video (automated)

`visitlens_demo.mp4` shows VisitLens being used: 2:53, 1920x1080, 30 fps, H.264 + AAC stereo. All of it is
recorded from the real app by a script, so it can be rebuilt after any UI change in about 6 minutes.

| Time | Scene | What happens on screen |
|---|---|---|
| 0:00 | Title | Logo, tagline |
| 0:09 | The problem | Unsorted photos, a long conversation, 46 checklist items by hand |
| 0:23 | Laptop · board | The visits board; the cursor opens the Becker visit |
| 0:35 | Laptop · replay | **Simulate visit**: 10 agent steps fill the checklist, the 3D house follows each area; captions name the agent and what it read |
| 1:10 | Laptop · evidence | Meter cabinet → **View evidence** (photo + the installer's verbatim quote, 13:12) → **Open in transcript** |
| 1:31 | Laptop · conflict | Roof pitch: drone 28° vs. installer 25°; the planner clicks **Use 28° by drone**, open issues go down |
| 1:45 | Laptop · details | Meter cabinet detail panel: answers with sources, photos in their slots |
| 1:57 | Phone | The same visit at 390 px: open items, **Resolve next issue** bottom sheet with a one-tap answer, a typed note through **Add site files** |
| 2:22 | Backend | Terminal: the real `pytest` result (1258 passed, 9 skipped) and the eval report headline; the 10 pipeline stages light up |
| 2:37 | Results | 0 of 180 invented, 837/837 evidence valid, 277/333 (83%) status right, 3/3 conflicts (from `../eval_report.md`) |
| 2:48 | Outro | "Flag, never invent." |

**Data shown.** The Becker visit is the frontend's **Recorded sample**: answers written by hand from transcript 1,
replayed by **Simulate visit**. The page says so on screen ("These answers are not copilot output"), and so does the
first replay caption. It was used because the machine that made the video had no LLM cache; with the cache, the same
scenes can be recorded on a real API run (see "Next" below). The note on the phone is processed by the frontend's
test stand-in, which labels its result "Simulated extraction · not copilot output". Every number on the results
card comes from `../eval_report.md`; the test count comes from a real `uv run pytest` on 14 Dec 2026.

**Sound.** Music and effects are synthesized in `mix.py` (numpy): a four-chord pad, a plucked arpeggio with echo,
light drums that come in with the app scenes, a click per mouse click, a tap on the phone, a whoosh per scene change,
a chime when an issue is resolved, a blip per agent step and key ticks while typing. No samples, so no licences.
The narration (one line per scene, `narration.json`) is OpenAI text-to-speech; the music ducks under it.
**The current MP4 has no voice yet**: see "Add the voice".

## Rebuild

Needs `data/raw/` (`scripts/setup_data.py`) and the frontend running:

```bash
cd frontend && npm start                       # http://localhost:3000; no API needed
cd docs/submission/demo_video
uv run --no-project --with playwright --with numpy --with scipy --with imageio-ffmpeg --with openai python build.py
```

`build.py` runs four steps: `narration.py` (voice, skipped without a key) → `record.py` (frames into `build/`,
gitignored) → `mix.py` (`build/soundtrack.wav`) → ffmpeg (`visitlens_demo.mp4`). `--skip-record` re-mixes and
re-encodes the last take only (30 s). `record.py` uses a Playwright Chromium already on the machine, or Playwright's
own (`uv run --with playwright playwright install chromium`).

## Add the voice

Add to the repo's `.env` (never committed):

```
OPENAI_API_KEY=...
COPILOT_TTS_MODEL=...          # a current OpenAI text-to-speech model
COPILOT_TTS_VOICE=...          # one of that model's voices
COPILOT_TTS_INSTRUCTIONS=Calm, confident product demo narrator. Clear, warm, not salesy.   # optional
```

Then run `build.py` again. Each line is made once (about 1,700 characters in all, a few cents) and kept in
`audio/narration/` with a fingerprint of its text and settings; record.py then holds every scene exactly as long as
its line, and mix.py lays the lines in at the logged times.

## How it works

- `stage.html` is a 1920x1080 page with a CSS laptop and phone. Each holds the real app in an iframe (1600x1000 at
  0.85; 390x844 at 1.08). It also draws the cursor, click ripples, finger taps, highlight rings, captions, the camera
  zoom and the title, problem, backend, results and outro cards. record.py serves it on the app's own origin through a
  Playwright route.
- `record.py` drives the app with real mouse clicks at stage coordinates, which land in the iframes. It scrolls each
  target into the visible screen first, reads the replay bar to caption each agent step, and saves Chrome's
  screencast frames with their timestamps (`frames.json`) and a log of clicks, taps, steps, scene changes and
  narration cues (`events.json`).
- `build.py` shows each frame until the next one arrived and resamples to a steady 30 fps, so the video plays at the
  speed it was recorded.

## Next

- With an LLM cache on the recording machine, record the board's **New visit** upload and **Run the copilot** on a
  real API run instead of the recorded sample (the selectors in `record.py` are the place to change).
- The architecture animation (`../architecture_video/`) can be cut in after the backend scene.
