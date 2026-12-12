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

- Models: **vision decided** (luna for routine work, sol for critical decisions, see DECISIONS.md 2026-12-11). Text and speech-to-text models still open.
- Confirm the submission deadline and channel with Reonic.
- Ask Reonic: is there a preferred output format for importing into Reonic? Any real-world flag list they care most about?

## Handoff log (newest first, keep at most 10 lines)

- Sat 12 Dec — Perturbed visits (`data/D-perturbed-visits`): p-001 (T1 without the tile correction: expected `conflict`), p-002 (T3 distance 3.60 -> 6.20 m, held out), p-003 (T2 without the meter walk-through: 23 must-not-fill items, held out). Held-out set now c-003, p-002, p-003. From the cache ($0): photo items right, nothing invented. Their transcript checks wait for C2/C4/C5.
- Sat 12 Dec — Composed visits done (`data/D-composed-visits-2-3`): `c-002-becker-hp-pv` (transcript 1) and `c-003-fischer-pv-battery-hp` (transcript 2, **held out**). From the cache ($0): every scored photo item right except c-002 heating (key aligned: no nameplate visible -> `missing`), nothing invented in all three visits. Weak spot: c-002 gets "Required photo missing: solar thermal" at a house without one (needs C2/C4). Transcript items wait for C2/C4.
- Sat 12 Dec — First test visit `data/testcases/c-001-hoffmann-heatpump` (composed: transcript 3 + 12 catalog photos that fit the house; traps: 2 collectors on the photo vs 3 said, no nameplate photo, one unusable photo). Pipeline from the cache ($0): 6 of 6 photo items right, nothing invented, nameplate and unusable flags raised; 19 transcript items, signatures and 2 flags wait for C2/C4/C5. Weak spots in `eval/README.md`. Slot double-check run ($0.033): the nameplate is on the boiler photos but unreadable, so the heating photo item is `needs_human` with a retake (answer key corrected from `missing`).
- Sat 12 Dec — Full pipeline run on the 48 photos + transcript 1 (cache only, $0, 190 calls, 0 contract errors): 16 of 62 items answered (photo items only; stages 5-8 not built), 14 resolved claims, 7 conflicts (photos from several houses). Found and fixed (`fix/B4-unclear-pv-blocks-absent`): the unclear PV roof was outvoted into a confident "no PV"; an unclear panel photo now gives a conflict / needs_human instead. No real test visit exists yet in `data/testcases/`.
- Sat 12 Dec — Inspector fallback to sol at xhigh effort (`feat/B4-xhigh-fallback`): digit photos go to xhigh first; photos in required slots go there when degraded, unsure, blurry/dark/glare, or when the low call fails; xhigh wins per topic, low fills the topics xhigh left open. Eval: 29 agree, 0 wrong, readings 3/3, $3.81 per 46 photos uncached (was $1.21). gpt-5.5-pro rejected (no gain at 25x). `inspect.json` photos have `steps[]`. 323 tests pass.
- Sat 12 Dec — PV vs solar thermal (branch `fix/B4-pv-vs-solar-thermal`): `copilot.photos.panels`. Sol reports the cues (cell grid, pipes, glass tubes), and code decides the kind; used by the slots and the inspector. The real collectors are confirmed. The PV roof stays `unclear` even on a zoomed crop; the image is ambiguous, so it goes to a human. Inspector eval complete: 28 agree, 0 wrong. Note: #24's topics.json wording invalidated 6+ cached inspector prompts (hot water, outdoor unit). Do a `--max-usd 0` dry run before any paid eval.
- Sat 12 Dec — Fact Store: #24, #28-#31, #33 and #36 are on `main`. #36 fixed #33's open items: fillers/brackets/"point" after a length or power unit ("a metre, uh, twenty" was 20 m) are refused; "Seventy from the meter box" with `unit: cm` is read again (the noun "meter" no longer hides the declared unit); a kWp wish in watts and a label before digits ("kWh 48213") are read. Branch `fix/C3-roundtrip-own-unit` (#39): a number said with its own unit verifies only through that unit (8000 for a kWp wish no longer passes against "Eight thousand watts", nor 70 m against "seventy centimetres"). Nothing open from #33 after this.
- Sat 12 Dec — Fact Store second review (`fix/C3-fact-store-rules`): 8 rule fixes + 1 crash fix, all reproduced on `main` first. **Extractor authors:** the gate now refuses a kind that does not fit its evidence (`observed` needs a photo/OCR, `stated`/`hedged`/`wish`/... need talk); `supersedes` only within one speaker's talk; `hedged` confidence is capped at 0.45 (a lone hedge -> `needs_human`), `estimated` at 0.6; a consultant's `wish` ranks below the customer's. Unit words inside a value are read ("seventy centimetres" -> 0.7 m); entity merges move earlier facts; **on multi-valued topics mark a replacement with `supersedes`** (the resolver keeps both values otherwise). Topic notes no longer quote the example transcripts. Still open: `docs/FACT_STORE.md` section 12. 237 tests pass.
- Sat 12 Dec — B4 photo inspector on branch `feat/B4-photo-inspector`: `copilot.photos.inspect` (sol per photo on its category topics, luna second read of digits on a crop, cabinet replacement inferred, unanswerable questions closed) wired as pipeline stage 4 (`inspect.json`, `run.json.photoFacts`). 236 tests pass. Eval ($1.21, 48 photos): 39 of 51 clear hints agree, 3 wrong, a lost decimal point caught by the second read (conflict). Decided: a lone medium-certainty read goes to a human (29 agree, 1 wrong, 1 overconfident from cache). Open: PV/solar-thermal confusion on one roof.
- Sat 12 Dec — `/fast_check` on PR #23 (A3 pipeline skeleton): **PASS WITH GAPS**, 0 blockers, 0 majors, 2 minors: (1) transcript facts (C2) must run before slot assignment, because declined-product scope is read there, then `store.set_required_topics(item_map.required_topics(items, store))`; (2) a not-applicable Image item gives empty `slots` and no evidence, while OUTPUT_CONTRACT says `value: null` with the customer's quote. Offline run: FilledChecklist and Fact Store snapshot valid. 222 tests pass.
- Sat 12 Dec — Pipeline wired for the photo stages (`feat/A3-pipeline-photos`): `copilot.pipeline.run_visit(VisitInput)` = ingest (item-topic map + scopes built for the given checklist) -> triage cascade -> slots (+ sol double-check) -> partial FilledChecklist (Image items, photos, flags, follow-ups), contract-validated, saved under `out/runs/<visit>/<time>/`. CLI: `cd backend && uv run python -m copilot.pipeline <visit.json>` or `--photos <dir> --transcript <file>`; `--max-usd` defaults to 0 (cache only). Stages 4-8 are listed as not_implemented in run.json: plug B4, C2, C4, A4, C5 into `run_visit` as they land.
- Sat 12 Dec — Vision escalation cascade (`feat/B2-vision-cascade`, stacked on #21): `copilot.llm.run_cascade` + `photos.vision.cascade_classifier()` (luna, second luna read, sol, sol-max, human). Triage on 48 photos: 43/48 first choice, 48/48 among answers, $0.20/run; `PhotoAnalysis.triagedBy.escalations` / `needsHuman` (contract doc updated). Slot check climbs sol -> full-resolution -> sol-max; retake flags replace false missing-photo flags. Eval: `uv run python ../eval/triage_eval.py --cascade`, `../eval/slots_eval.py --check --skip-loo`. Slot-check ladder measured on the unreadable nameplate: full-resolution rung, then needs_human + retake request ($0.044).
- Sat 12 Dec 00:30 — Merge state: **all PRs merged, none open.** `main` = #18 Langfuse tracing (`6b3761d`) → #16 B2 triage (`f1a95cc`) → #19 B3 slots (`13b9664`). Checked on `main`: the B2/B3 merge kept the tracing calls next to the two vision tiers (`reasoning_effort` is sent to Langfuse); 187 tests pass, ruff clean. Lesson: a stacked PR must be retargeted to `main` before its base is squash-merged, or it lands on a dead branch (happened to #11).
