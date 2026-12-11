---
name: fast_check
description: Integration check across every component of the copilot (ingest, image treatment, text and voice treatment, fact store, item answering, grounding, checklist assembly, flags, refine, API, frontend, eval, LLM wrapper, contracts). Verifies that each producer's output matches its consumer's input, traces every data flow end to end, then opens the pull request and squash-merges it when there is no conflict with main and nothing blocks. Only runs when a human types /fast_check.
argument-hint: "[--no-merge] [--report-only]"
disable-model-invocation: true
---

# /fast_check: are the components compatible, and does the data flow?

You were invoked by a human. Your job has two parts:

1. **Check** that every component fits with the components around it, and that data circulates correctly through every flow. Be careful, not quick: read real code, not just docs.
2. **Ship**: open the pull request for the current branch and **squash-merge it automatically when there is no conflict with `main` and no blocker** (Part B). This is the one sanctioned exception to "agents never merge" in `AGENTS.md` section 7.

Arguments:
- `--report-only`: do Part A only. No commit, no push, no PR.
- `--no-merge`: do Part A, open or update the PR, but do not merge.

Never make uncached or paid LLM calls during this check. Never run tests marked `@pytest.mark.llm`.

---

## Part A: the compatibility check

### A0. Orient (2 minutes)

```bash
git status -sb && git branch --show-current
git fetch origin main && git log --oneline origin/main..HEAD
git diff --stat origin/main...HEAD
```

Read `docs/STATUS.md`, `docs/ARCHITECTURE.md`, `docs/OUTPUT_CONTRACT.md`, `docs/FACT_STORE.md`. Note which components this branch touches: they get the deepest look, but **every edge** in A2 is still checked.

### A1. Inventory every component

For each component below, find in code (not docs): its entry function (`run(input) -> output` per `backend/AGENTS.md`), its input type, its output type, what it imports from other components, and whether it is implemented or still a stub. A stub is a **gap**, not a conflict; list it, but do not invent its interface.

| # | Component | Where | Produces / consumes |
|---|---|---|---|
| 1 | Ingest | `backend/src/copilot/ingest/` | files -> `VisitInput` (photos, transcript segments, checklist, optional audio) |
| 2 | Image treatment: quality + triage | `backend/src/copilot/photos/` | photo -> `PhotoAnalysis` (quality issues, category, description) |
| 3 | Image treatment: slot assignment | `backend/src/copilot/photos/` | `PhotoAnalysis[]` + checklist Image parts -> slot -> files |
| 4 | Image treatment: photo facts | `backend/src/copilot/photos/` | photo + category -> facts via `record_fact` |
| 5 | Text and voice treatment | `backend/src/copilot/transcript/` | voice note -> speech-to-text -> same transcript format; segments -> speaker roles + facts via `record_fact` |
| 6 | Fact store | `backend/src/copilot/fusion/` (`gate`, `normalize`, `store`, `resolve`, `verify`, `topics`, `items`, `compare`, `context`) | facts -> claims, open questions; item-topic map |
| 7 | Item answering | stage 7 in ARCHITECTURE (find its module) | segment items + claims -> `ItemAnswer[]` |
| 8 | Grounding verifier | `backend/src/copilot/grounding/` | answers + sources -> answers with final status |
| 9 | Checklist engine + assembly | `backend/src/copilot/checklist/` | checklist JSON parsing, conditions, required logic -> `FilledChecklist` |
| 10 | Flags + follow-ups | `backend/src/copilot/flags/` | claims, answers, topic flag ids -> `flags[]`, `followUps[]` |
| 11 | Refine loop | `backend/src/copilot/refine/` | user edit -> `user` evidence, `history`, recompute affected items |
| 12 | LLM wrapper | `backend/src/copilot/llm/` | the only OpenAI caller: structured outputs, cache, cost log, budget |
| 13 | Orchestration | `backend/src/copilot/pipeline.py` | runs stages in order, writes `out/runs/<visit>/<timestamp>/` |
| 14 | API | `backend/src/copilot/api/` | FastAPI endpoints used by the frontend |
| 15 | Frontend | `frontend/src/` | upload, checklist pane, evidence pane, flags pane, refine |
| 16 | Eval | `eval/` | `FilledChecklist` + `data/testcases/*/expected.json` -> metrics |
| 17 | Contracts | `contracts/*.json`, `docs/OUTPUT_CONTRACT.md`, `docs/FACT_STORE.md` | the single source of truth for shapes |
| 18 | Config | `backend/src/copilot/config.py`, `.env.example` | model names, budget, paths |

If the repo is large, fan out the inventory to up to four `Explore` subagents in parallel, one per group: **images** (1-4), **text and voice** (5), **fact store to output** (6-11, 13), **edges of the system** (12, 14-18). Ask each for exact type names, field lists, enums and `file:line`. Do the edge checks in A2 yourself, so one mind sees both sides of every edge.

### A2. Check every edge

An edge is "producer output -> consumer input". For each edge, open **both sides** and compare:

- **Field names and casing** (`itemId` vs `item_id`; Pydantic aliases vs JSON schema vs TypeScript).
- **Types and optionality**: required on one side, optional on the other; `null` vs missing; list vs single value.
- **Enums** must be the same set everywhere: item statuses (`filled`, `missing`, `conflict`, `needs_human`, `not_applicable`), claim statuses, evidence types (`photo`, `transcript`, `user`), flag levels and categories, fact kinds, speaker roles, open-question targets, photo quality issues, photo categories.
- **Identifiers mean the same thing** on both sides:
  - photo `file`: the same name the ingest produced, existing in the visit;
  - transcript `segments`: 0-based indices into the same segment list, `time` in seconds;
  - checklist `itemId` / `partIds`: read from the checklist at runtime, never hardcoded;
  - topic ids exist in `contracts/topics.json`; entity ids follow `type:name`;
  - flag ids in `topics.json` have a rule in `flags/` and a row in `docs/DOMAIN.md`.
- **Units and normalized values**: metres vs centimetres, kWh, amperes; normalized enum values as `topics.json` defines them.
- **Value shape per item type** (`docs/OUTPUT_CONTRACT.md`): Radio one part id, Checkbox many, Freetext `text`, Image `slots` within `maxAttachments`, Signature always `null`.

Edges to check, at minimum:

| Edge | What must agree |
|---|---|
| Ingest -> photos | photo paths/names, image loading, visit id |
| Ingest -> transcript | segment list format, speaker labels, timestamps; voice-note STT output in the same format |
| Photos triage -> slot assignment | categories match what slot assignment expects; checklist Image parts read at runtime |
| Photo facts -> fact store | `FactIn` fields, topic ids, `kind` in topic's `eligibleKinds`, photo evidence `file`, `photoQuality` values |
| Transcript facts -> fact store | quote verbatim, segment indices, speaker role set via `set_speaker` before facts reference it |
| Fact store -> item answering | item-topic map built from the checklist; claim statuses mapped to item statuses |
| Item answering -> grounding | evidence shape, option ids, `unknown` allowed |
| Grounding -> assembly | final statuses; signature and personal-data rules preserved |
| Assembly -> flags | items and claims available; flag `itemIds` exist in the checklist |
| Pipeline output -> `contracts/filled_checklist.schema.json` | the real output validates |
| API -> frontend | endpoint paths, request and response bodies, TS types in `frontend/src/types/` mirror the schema |
| Frontend refine -> API -> refine | edit payload shape; `user` evidence; `history`; only affected items recomputed |
| Pipeline output -> eval | eval reads the same field names and statuses; expected files validate against `contracts/expected_answers.schema.json` |
| Every model call -> LLM wrapper | no `openai` import outside `copilot/llm/`; model names only from config |
| Fact store snapshot -> `contracts/fact_store.schema.json` | `out/runs/.../fact_store.json` validates |

### A3. Trace every flow end to end

Pick one concrete datum and follow it through every hop, naming the function and `file:line` at each hop. Stop at the first hop where it is lost, renamed, reshaped or silently dropped.

1. **Photo flow**: one tile photo -> triage category -> slot -> `roof.tile_type` fact -> claim -> item answer -> grounded -> FilledChecklist -> API -> evidence pane shows the photo in the right slot.
2. **Transcript flow**: one homeowner statement -> segment index -> fact with verbatim quote -> verifier accepts it -> item answer evidence -> evidence pane highlights the quote at the right timestamp.
3. **Voice flow**: audio -> speech-to-text -> segments in the transcript format -> flow 2 unchanged.
4. **Conflict flow**: photo says X, homeowner says Y -> both facts kept -> claim `conflict` or resolved with `opposing` -> item status `conflict` -> conflict flag -> UI shows both sides.
5. **Gap flow**: no evidence -> claim `unknown` -> open question -> item `missing` (never a default "No") -> follow-up question.
6. **Correction flow**: user edits an item in the UI -> API -> `user` evidence beats everything -> old value in `history` -> dependent items (conditions, shared facts) recomputed, others untouched.
7. **Condition flow**: a Radio answer hides a later item -> that item `not_applicable` -> its parts count as unfilled -> cascade evaluated in document order.
8. **Inspector flow**: open question target `inspector` -> new fact through `record_fact` -> only that entity and topic re-resolved; loop capped.
9. **Trust rules survive every hop**: signatures stay `null`; personal data only from `stated`; `media` speakers and `other_property` entities never reach a claim; dropped quotes turn the item `missing`.
10. **Eval flow**: a test visit -> pipeline -> FilledChecklist -> metrics; the numbers in the report come from the real output.

Where a flow cannot run yet because a stage is a stub, trace up to the stub and record the gap with the interface the next stage expects.

### A4. Run the deterministic checks

Run what exists; skip what does not, and say so.

```bash
cd backend && uv run pytest -m "not llm" -q && uv run ruff check . ; cd ..
# contract validation of any real output and of the test cases
uv run --with jsonschema python -c "import json,glob,jsonschema; s=json.load(open('contracts/expected_answers.schema.json',encoding='utf-8')); [jsonschema.validate(json.load(open(f,encoding='utf-8')),s) for f in glob.glob('data/testcases/*/expected.json')]; print('expected.json files valid')"
# model calls only through the wrapper
grep -rnE "^\s*(import openai|from openai)" backend/src --include=*.py | grep -v "copilot/llm/"
# hardcoded checklist ids in pipeline logic (UUIDs outside tests and test data)
grep -rnE "[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}" backend/src frontend/src 2>/dev/null
# JSON read without utf-8
grep -rnE "open\([^)]*\.json[^)]*\)" backend/src eval scripts --include=*.py | grep -v "encoding"
# frontend types compile
[ -f frontend/package.json ] && (cd frontend && npx tsc --noEmit)
```

If a cached end-to-end run is possible without new paid calls, run the pipeline on one test visit and validate its output against `contracts/filled_checklist.schema.json` and its fact store snapshot against `contracts/fact_store.schema.json`.

When pipeline or contract code changed, also run the `contract-keeper` and `grounding-auditor` reviewers (`.claude/agents/`) and merge their findings into yours.

### A5. Classify findings

- **Blocker**: data is lost, misread or rejected at an edge; a contract mismatch between producer and consumer; a trust rule broken (invented value, unverified quote, filled signature, guessed personal data); tests fail; a model call bypasses the wrapper.
- **Major**: a flow works only for the example checklist (hardcoded ids or texts); an enum value missing on one side; a schema that the real output does not validate against.
- **Minor**: naming drift, stale docs, a stub whose expected interface is undocumented.
- **Gap**: a component not built yet. Not a failure; list it with the interface its neighbours expect.

Only report what you verified in code. Every finding has `file:line` for both sides of the edge, what breaks, and the smallest fix. Do not fix code during the check unless the fix is a one-line contract or doc alignment; propose the rest.

### A6. Report

Write the report in this shape. It goes into your final message and into the PR body (Part B).

```markdown
## Fast check — <branch> — <date time>

**Verdict:** PASS | PASS WITH GAPS | BLOCKED (<n> blockers)

### Components
| Component | State | Notes |
|---|---|---|
| Image treatment | implemented / partial / stub | ... |

### Edges
| Edge | Result | Evidence |
|---|---|---|
| Photo facts -> fact store | OK / MISMATCH / GAP | file:line ↔ file:line |

### Flows
| Flow | Reaches | Breaks at |
|---|---|---|
| Transcript flow | evidence pane | — |

### Findings
1. **Blocker** — <what breaks>. Producer `file:line`, consumer `file:line`. Fix: <smallest fix>.

### Checks run
pytest, ruff, schema validation, wrapper grep, hardcoded-id grep, tsc: result of each, or "skipped: not present".
```

Run `python scripts/build_project_map.py --check`. An `[error]` (a point marked done whose check fails, or code that is not on the map) is a **major** finding: fix the map in this branch (skill `code-chart`) before Part B.

Add one line to the `docs/STATUS.md` handoff log: the verdict and blocker count. It is committed with the branch in B1, so it reaches `main` with the squash-merge.

---

## Part B: open the PR, then squash-merge if clean

Skip Part B entirely with `--report-only`.

### B1. Prepare the branch

- If the current branch is `main`, **do not commit on it**. Create a branch first: `git switch -c <type>/<task-id>-<short-name>` (rules in `.claude/skills/branch-and-pr/SKILL.md`).
- If there are uncommitted changes, show `git status` and stage deliberately. Never stage `.env`, keys or anything under `data/raw/` or `out/`. Commit with a message that says what and why, ending with the attribution line the session requires.
- If the branch has no commits ahead of `origin/main`, there is nothing to ship: stop after the report.

### B2. Test for conflicts with main before opening

```bash
git fetch origin main
git merge-tree --write-tree --name-only origin/main HEAD
```

Exit code 0 means it merges cleanly. A non-zero exit lists the conflicting files.

If it conflicts, try once: `git pull --rebase origin main`. Resolve only conflicts in `docs/STATUS.md` and `docs/TASKS.md` (keep both sides) or in files this branch owns. Rerun the tests. If conflicts remain in someone else's code, abort the rebase (`git rebase --abort`), open the PR without merging, and list the conflicting files in it.

### B3. Push and open or reuse the PR

```bash
git push -u origin HEAD            # after a rebase of your own branch: git push --force-with-lease
gh pr view --json number,url,state 2>/dev/null || gh pr create --base main --title "[<task-id>] <what it does>" --body-file <filled template>
```

Fill every section of `.github/pull_request_template.md` and append the fast check report from A6. If the PR already exists, update its body with `gh pr edit --body-file` or add the report as a comment with `gh pr comment`.

### B4. Merge gate

Ask GitHub for mergeability. It can report `UNKNOWN` for a few seconds after a push; ask again, up to 5 times, about 10 seconds apart.

```bash
gh pr view --json number,mergeable,mergeStateStatus,statusCheckRollup,isDraft
```

**Squash-merge automatically only if all of these hold:**

1. `mergeable` is `MERGEABLE` (no conflict with `main`).
2. The fast check verdict is not `BLOCKED` (zero blockers). Majors, minors and gaps do not stop the merge; they are listed in the PR.
3. Tests passed in A4.
4. No required status check is failing or pending (`mergeStateStatus` is `CLEAN`, or `UNSTABLE` only because of non-required checks), and the PR is not a draft.
5. `--no-merge` was not given.

```bash
gh pr merge <number> --squash --delete-branch=false --subject "[<task-id>] <what it does> (#<number>)"
git switch main && git pull && git branch -D <branch>   # local only, after the merge is confirmed
```

**Keep the branch on GitHub** so every merged PR stays traceable: never `--delete-branch`, never `git push --delete`. Delete only the local branch. Git does not see a squash merge as merged, so `-d` refuses; use `-D`, but only once `gh pr view <number> --json state` says `MERGED`.

**If any condition fails, do not merge.** Leave the PR open and say exactly which condition failed:
- `CONFLICTING`: list the conflicting files from B2 and who owns them (`docs/STATUS.md` owners table).
- `BLOCKED` verdict: list the blockers; the human fixes them and runs `/fast_check` again.
- Failing or pending checks or branch protection: name them.

Never use `--admin`, never bypass branch protection, never force-push `main`, never merge someone else's PR, never delete a branch on GitHub.

### B5. Finish

Do not commit anything on `main` after the merge. Your final message to the human: the verdict, the blockers if any, the PR link, and whether it was merged or why not.
