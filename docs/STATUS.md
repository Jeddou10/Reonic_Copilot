# STATUS — the team's shared memory

**Every agent and every teammate reads this first and updates it last** (see `.claude/skills/session-handoff/SKILL.md`).
Keep it short. Replace stale lines instead of appending forever. Times are Munich time.

## Now

- Phase: **building** (Sat 12 Dec, 00:30). On `main`: Fact Store, LLM wrapper (two vision tiers) + Langfuse tracing, photo quality gates, B2 photo triage, B3 slot assignment. **No open PRs.** Still stubs: ingest, transcript, grounding, checklist assembly, flags, refine, API, orchestration, frontend.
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

- Models: **vision decided** (luna for routine work, sol for critical decisions, see DECISIONS.md 2026-12-11). Text model open; C6 uses `gpt-transcribe` for completed voice notes, pending real audio quality check.
- Confirm the submission deadline and channel with Reonic.
- Ask Reonic: is there a preferred output format for importing into Reonic? Any real-world flag list they care most about?

## Handoff log (newest first, keep at most 10 lines)

- Sat 12 Dec — /fast_check on main df7df3d: **PASS WITH GAPS, 0 blockers**. Major: declined products (talk-only scope topics) never reach photo slots because stage 3 runs before stage 5 (`pipeline.py:315` vs `:340`): run stage 5 first or re-apply out_of_scope after it (A3/C2). Gaps: C4, A5, D1. Fixed: `xhigh` effort allowed in config.
- Sat 12 Dec — Stage 10 Refine backend (`feat/D3-refine-stage`): `copilot.refine.refine(result, edits, new_photos)` applies planner edits (checked against the checklist, rejected with a reason when wrong) as `user` answers with history, writes them to the Fact Store when they name one topic value (flags follow), adds photos (triage and photo facts on the new ones only) and reruns only the stages that changed; saved as `<time>-refine/` with `refine.json`. Demo: `cd backend && uv run python -m copilot.refine ../data/testcases/c-001-hoffmann-heatpump/visit.json --edits edits.json` (cache only, $0). **A5/D3:** the API endpoints `patch item` and `add photo` call `refine`; keep the returned `PipelineResult` per visit.
- Sat 12 Dec — C2 grounding audit (PR #61): hedged statements labelled `stated` become `hedged` (needs a human), consultant suggestions are refused, other-property cues are multilingual and checked in the context turn, and a number corrected later in the same turn is refused. 649 tests. Follow-ups listed on #61.
- Sat 12 Dec — C2 review fixes (PR #61): English "4,500 kWh" is recorded as 4500 (separators checked only in comma-decimal turns; a 4.5 misread is refused); "non-return valve" no longer blocks stage 8 for English quotes; text calls use `COPILOT_TEXT_MAX_OUTPUT_TOKENS` (default 16000) and log cut-offs. `main` merged in again (C5 flag rules now run after stage 5, so they see transcript facts). 590 tests.
- Sat 12 Dec — A2 checklist assembly (`feat/A2-checklist-assembly`): the last stage of `run_visit` applies the checklist's `conditionalAction` (block, segment, item; decided only from final answers, otherwise undecided), sets hidden items to `not_applicable` and drops their flags, outputs every Signature item as `needs_human`, adds follow-ups for required `missing` items, and writes required-task progress per segment to run.json `checklist`. **C4 authors:** answers go in before assembly; a Radio you answer can now hide items. Cache-only eval: 66/66 signatures right, scored items answered 62 -> 128 of 307, inventions 0.
- Sat 12 Dec — C5 flag rules (`feat/C5-flag-rules`): stage 9 turns Fact Store claims into planner flags (asbestos, meter cabinet, main fuse, no tank, passage, neighbour, listed building, undocumented PV/solar thermal, generic conflicts) and follow-ups; scope-aware (declined products raise nothing). Cache-only eval: flag recall 15/40 -> 25/40, inventions 0, evidence 100%. Missing flags now mostly need transcript facts (C2): collector count, light well, ceiling, balcony.
- Sat 12 Dec — C6/C2: preserve scripts and optional detected-language metadata, verify common written German units/decimals and correction cues without changing quotes; offline regressions only. `docs/TESTAUFNAHMEN_DE.md` has two longer German-only recordings with answer keys. Next: evaluate live, especially spoken number words and the two-speaker reference.
- Sat 12 Dec — C6/C2: `copilot.pipeline --voice-note` can run without a checklist or manifest, saves STT sidecars, and resolves facts from the memo and optional meeting together. Recording disagreements retain opposing evidence. Offline regressions passed; next: fictional mixed-language phone recordings, no live run yet.
- Sat 12 Dec — C1/C2 (`feat/C2-transcript-analyst`): stage 5 now reads meeting and memo sidecars, writes grounded candidates to the Fact Store, and records `transcript_analysis.json`. Regression tests cover role/source isolation, evidence and corrections; no paid model results. Next: measure on a held-out gold set before relying on the claims in C4; multilingual numeric coverage and long-range follow-up search remain open.
- Sat 12 Dec — C6 (`feat/C6-voice-note-transcript`): `copilot.transcript.voice_notes` writes the existing Reonic JSON sidecar from a completed installer memo; use `voiceNotes` alongside `transcript`. Offline tests cover mixed-language text preservation, separate citations and replay. No paid audio run or C2 work; next: listen-check recognized digits, corrections and language switches on a fictional phone memo.
