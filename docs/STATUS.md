# STATUS — the team's shared memory

**Every agent and every teammate reads this first and updates it last** (see `.claude/skills/session-handoff/SKILL.md`).
Keep it short. Replace stale lines instead of appending forever. Times are Munich time.

## Now

- Phase: **setup done, build not started** (Fri 11 Dec, evening).
- Next milestone: **M1 walking skeleton** — one test visit goes through every stage end to end, even with naive stages.
- Submission: **Sat 12 Dec 23:59** per kickoff deck (CONTEXT.md says Sunday). **Confirm with Reonic on site, then fix this line.**

## Milestones

| Id | Target time | Definition of done | State |
|---|---|---|---|
| M0 | Fri 19:00 | Repo, docs, data catalogs, skills ready | done |
| M1 | Fri 23:59 | Walking skeleton end to end on one composed test visit; UI shows the checklist | todo |
| M2 | Sat 12:00 | Minimum requirements: filled checklist, evidence, flags, refine loop | todo |
| M3 | Sat 18:00 | Eval numbers on all test visits; photo quality check; voice note | todo |
| Freeze | Sat 20:00 | Feature freeze: only fixes, numbers, video, deck | todo |
| Submit | Sat 23:59 | Video, repo with README, deck submitted | todo |

## Owners (fill in names)

| Workstream | Owner | Scope |
|---|---|---|
| A. Core platform | _name_ | LLM wrapper, checklist engine, pipeline orchestration, grounding verifier, API, eval runner |
| B. Photos | _name_ | Quality metrics, classification, slot assignment, photo facts |
| C. Conversation | _name_ | Speaker roles, transcript facts, fusion and conflicts, flags, voice notes |
| D. Product | _name_ | Frontend, refine loop UX, test visits, demo video and deck |

## Blockers and open questions

- Models: **vision decided** (luna for routine work, sol for critical decisions, see DECISIONS.md 2026-12-11). Text and speech-to-text models still open.
- Confirm the submission deadline and channel with Reonic.
- Ask Reonic: is there a preferred output format for importing into Reonic? Any real-world flag list they care most about?

## Handoff log (newest first, keep at most 10 lines)

- Fri 11 Dec — B3 slot assignment (`feat/B3-slot-assignment`, stacked on B2): `copilot.photos.slots.run(analyses, checklist_items, photo_dir, check=strong_checker())` → `SlotResult`s; `image_answers()` gives Image `ItemAnswer`s (`value.slots`), `flags_and_followups()` the missing-photo and quality flags. Part → categories map: `uv run python scripts/build_slot_category_map.py` (`data/catalog/slot_category_map.json`). Secondary-only or `verify` slots are `needs_human`. Free eval on cached triage: `cd backend && uv run python ../eval/slots_eval.py` (pair recall 0.91). The sol double-check (`--check`, paid) is not run yet. Next: B4 inspector.

- Fri 11 Dec — B2 photo triage with the vision model (`feat/B2-photo-triage`): `triage.run(photos, classify=model_classifier())`; 7 model setups measured on 48 photos ($1.05 total); **decision: gpt-5.6-luna for triage, gpt-5.6-sol (`strong=True`) for inspector and missing-photo double-check.** Set in `.env`: `COPILOT_VISION_*` and the new `COPILOT_VISION_STRONG_*` (see `.env.example`). Eval: `cd backend && uv run python ../eval/triage_eval.py` (cached = free). Report: `docs/research/photo-pipeline.md`. Next: B3 slot assignment using all categories.
- Fri 11 Dec — `/fast_check` on `feat/A1-langfuse-tracing`: **PASS WITH GAPS**, 0 blockers, 0 majors. PR #11 had been merged into `feat/A1-llm-min` after #9 was already on `main`, so tracing never reached `main`; this branch, rebased on `main`, brings it in, plus the fix for blank `.env` values. Open PR #16 (B2) already conflicts with `main` in `llm/client.py` and `config.py`; when resolving it, keep the `tracer` lines. 162 tests.
- Fri 11 Dec — Langfuse tracing of pipeline model calls (branch `feat/A1-langfuse-tracing`): each `vision_json` call, including cache hits, becomes a Langfuse generation with the photo, output, tokens and cost. Wrap a visit in `llm.tracer.run("visit", session_id=...)` to see it as one trace. Off until you put `LANGFUSE_PUBLIC_KEY`/`LANGFUSE_SECRET_KEY` in `.env` (same project as the Claude Code plugin). 121 tests.
- Fri 11 Dec — Merged branches now stay on GitHub (branch `chore/D-keep-remote-branches`): after a merge delete only the local branch (`git branch -D`, git does not see squash merges as merged); never `--delete-branch` or `git push --delete`. `/fast_check`, `/check-and-merge`, `branch-and-pr`, AGENTS.md and CLAUDE.md updated. Seven deleted merged branches (#3 to #8, #10) and `fix/C3-gaps-5-to-8` (#13) were restored on GitHub from their PR heads.
- Fri 11 Dec — `/check-and-merge` skill added: a human types it, and the agent takes their open PRs one by one (stacked ones after their base), solves conflicts with `main` in a separate worktree, runs the tests and squash-merges each one that passes. Second merge exception in AGENTS.md section 7.
- Fri 11 Dec — B1 photo quality (`feat/B1-photo-quality`, stacked on B0): `copilot.photos.triage.run(photos, run_dir=...)` works **offline now** (code metrics, category `other`, usable `degraded`/`unusable`) so A3 can wire stage 2 into the M1 skeleton; `apply_to_context(ctx, analyses)` fills `photo_categories`. Code gates calibrated on all 48 photos: only `fyapcn` is unusable by code, `z587n9` dark. Next: B2 vision classification.
- Fri 11 Dec — **Contract change (B0, `feat/B0-photo-taxonomy`):** new `contracts/photo_categories.json` (19 photo categories after merging with #13: + `existing_pv`, `power_of_attorney`). `topics.json` 0.2.0: `evidence.photo_announced` value `roof` renamed to `roof_overview` so announced photos match triage categories (transcript extractors: use `roof_overview`). `PhotoSummary` gains `categories` and `quality.usable` (additive). `item_topic_map.json` regenerated.
- Fri 11 Dec — Review gaps 5-8 (branch `fix/C3-gaps-5-to-8`): declined products (`customer.wants_pv` / `wants_heat_pump` = false) give suggested `not_applicable` items and drop their gap questions; `copilot.fusion.mapping` builds the item-topic map for any checklist from title hints and option texts (a model proposer can plug in once `copilot.llm` has a text JSON call); one photo category vocabulary in `contracts/photo_categories.json` (triage B2 must use it via `ctx.set_photo_categories`); unmapped speakers no longer count; ARCHITECTURE stage 7 fixed. 128 tests.
- Fri 11 Dec — `/fast_check` on PR #8 (map update for #7): **PASS WITH GAPS**, 0 blockers, 0 majors, 1 minor: draft `alternatives` (`factIds`) must become contract `alternatives` (`evidence`, `partIds`) in C4; now documented in `docs/OUTPUT_CONTRACT.md` and on the map (`ans.alternatives`). 121 tests pass with #9 (A1) merged.
- Fri 11 Dec — A1 minimal slice (`feat/A1-llm-min`): `copilot.llm.LLM.vision_json(stage, prompt, image_path, schema)` with structured outputs, disk cache (`.cache/llm/responses`), cost log (`.cache/llm/cost_log.jsonl`), budget guard, downscale to 1024 px, retries. **New .env lines:** `COPILOT_VISION_PRICE_IN_PER_M` / `_OUT_PER_M` (calls refuse to run without prices), `COPILOT_MACHINE_BUDGET_USD=15` (guard sees only this laptop), `COPILOT_TEMPERATURE` (optional). `llm`-marked tests now skip unless `RUN_LLM_TESTS=1`. Next: B1/B2 photo triage (plan in `docs/research/photo-pipeline.md`, coming).
- Fri 11 Dec — Fact Store fixes from the architecture review (branch `fix/C3-fact-store-gaps`): photo-vs-talk disputes are `conflict` items with the stronger side preselected and `alternatives` (new optional field in the output contract); multi-valued topics flag sources that share no value (heater vs tank); planner edits settle disputes; voice-note quotes are verified; a later guess no longer erases an earlier measurement. 109 tests.
- Fri 11 Dec — `/fast_check` on PR #5 (D6 project map): **PASS WITH GAPS**, 0 blockers, 0 majors. Only the Fact Store is implemented; its edges to config, contracts and catalogs check out (96 tests, ruff, schema and map checks pass). 10 stub stages are gaps, not conflicts.
- Fri 11 Dec — Project map added (D6): `python scripts/build_project_map.py --open` shows every component and point, green done, red not started (193 points, ~38% done). Skill `code-chart` (`/code-chart`); a Stop hook in `.claude/settings.json` rebuilds it and reminds agents after big code changes. Update your points in `docs/project_map/map.json` with every feature. PR #5.
- Fri 11 Dec — `/fast_check` skill added: checks every component edge and data flow, then opens the PR and squash-merges it when there is no conflict with `main`, no blocker and tests pass. Merge exception noted in AGENTS.md section 7.
- Fri 11 Dec — Fact Store implemented (C0, C3, C3b) in `backend/src/copilot/fusion/`: write gate, normalizer, verifier, resolver, open questions, snapshots, item-topic map + `draft_for_item`. 96 tests incl. real-transcript checks and regressions for all 15 review findings (grounding + contract review). Next: C1/C2 and B4 write via `record_fact`; C4 uses `draft_for_item`; C5 reads `crossSourceDisagreement`. Skill: `fact-store`. Branch `feat/C0-fact-store` (stacked on PR #1).
- Fri 11 Dec — Fact Store designed: `docs/FACT_STORE.md`, `contracts/topics.json` (55 topics), `contracts/fact_store.schema.json`. Task C0 added; C3 rewritten as the resolver. Branch-and-PR workflow added (AGENTS.md section 7). PR: https://github.com/Jeddou10/Reonic_Copilot/pull/1