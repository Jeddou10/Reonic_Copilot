---
name: llm-calls
description: Conventions for every OpenAI call in this repo (vision, text, speech-to-text, TTS for test data): the llm wrapper, structured outputs, caching, cost tracking, budget, image downscaling, prompt files. Use before adding or changing any model call.
---

# LLM calls

## Rules
1. **Only through `backend/src/copilot/llm/`.** No direct `openai` imports elsewhere.
2. **Model names from settings** (`COPILOT_VISION_MODEL`, `COPILOT_TEXT_MODEL`, `COPILOT_STT_MODEL` in `.env`). Check current OpenAI docs for model names and prices at kickoff; do not rely on memory.
3. **Structured outputs** with Pydantic models. Every schema allows "unknown" and carries evidence fields.
4. **Disk cache** keyed by a hash of model, prompt version, inputs and image hashes. Re-runs and evals must be free. A `--no-cache` flag exists for deliberate refreshes.
5. **Cost log**: one JSON line per call with stage, model, tokens, USD estimate, latency, cache hit. The eval reports cost per visit from it.
6. **Budget guard**: refuse new uncached calls once `COPILOT_BUDGET_USD` is reached. The team has 75 USD in total.
7. **Images**: downscale (long side about 1024 to 1536 px) and re-encode before sending; send several photos per call only when the task needs comparison.
8. **Prompts live in files** next to the stage (`prompts/<name>.md`) with a version string included in the cache key. Small, focused prompts per stage; never one giant prompt.
9. **Temperature low** for extraction; same inputs should give the same outputs.
10. **No real personal data** in prompts; all our data is fictional.
11. **Two vision tiers.** `vision_json(...)` uses the default model (`COPILOT_VISION_*`, cheap) for routine work such as triage. `vision_json(..., strong=True)` uses `COPILOT_VISION_STRONG_*` for critical decisions: anything that becomes an answer, a flag or a follow-up (inspector facts, missing-photo double-check, retake confirmation). Why and numbers: `docs/DECISIONS.md` 2026-12-11.
12. **Reasoning effort** comes from `.env` (`COPILOT_VISION_REASONING_EFFORT`, `..._STRONG_REASONING_EFFORT`); measured: more reasoning did not improve triage.
14. **Escalate with the cascade, not with the model's own confidence alone.** Use `copilot.llm.run_cascade(rungs, call, judge)`: cheap rung first, a plain-code judge decides whether to go up (two cheap reads disagree, confidence not high, code and model disagree), and when no rung is sure the stage says `needs_human`. `vision_json(..., effort=...)` overrides the reasoning effort per rung. Example: `photos/vision.py` `cascade_classifier`.
13. **Ask before paid runs.** Evals and `RUN_LLM_TESTS=1` cost money when uncached: say what runs and the expected cost first. `eval/triage_eval.py --max-usd` caps a run.

## Typical call budget per visit (target, measure it)
One triage call per photo, one fact call per relevant photo, a few transcript window calls, one item-answering call per checklist segment. Report the real numbers in the eval.
