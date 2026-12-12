# Architecture animation (demo video)

`architecture_workflow.mp4` is 89 s long, 1920x1080, 30 fps, H.264 and has no sound. It is an animated diagram of the pipeline in `backend/src/copilot/pipeline.py`, built up step by step:

| Time | Step |
|---|---|
| 0:00 | Title |
| 0:05 | On site: photos, the meeting conversation, voice notes, the checklist, homeowner messages |
| 0:14 | 1 Ingest |
| 0:20 | Talk lane: speech-to-text for voice notes, 5 Transcript facts |
| 0:30 | Photo lane: 2 Triage, 3 Slots, 4 Photo facts |
| 0:41 | 6 Fact Store and cross-check (example: a tile type conflict, both sides kept) |
| 0:52 | Code decides: 7 Item answering, 9a Flag rules, 8 Grounding verifier, 9b Assembly |
| 1:02 | VisitLens: the filled checklist, flags and follow-ups; homeowner messages shown next to the visit |
| 1:11 | 10 Refine: a voice note and a photo at the same time; a clear "no" closes the photo item |
| 1:21 | Closing card with numbers from `eval/run_eval.py` (cache only, 11 test visits) |

**Data:** all example data is fictional, from the D5 demo scene (`docs/submission/demo_scene/`).

**Rebuild:** run this from this folder. It needs Windows (it uses the Segoe UI and Consolas fonts), takes about 3 minutes and makes no model calls.

```
uv run --no-project --with pillow --with imageio-ffmpeg python make_video.py architecture_workflow.mp4
uv run --no-project --with pillow --with imageio-ffmpeg python make_video.py --preview 27,48,78 previews
```
