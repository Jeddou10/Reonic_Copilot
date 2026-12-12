# AGENTS.md — Reonic Site Visit Copilot

This file is the entry point for every AI coding agent (Codex, Claude Code, Cursor, others) and for every human on the team.
Read it fully before touching anything. It is short on purpose; the details live in `docs/`.

## 1. Mission in two sentences

We build a copilot for solar, battery and heat pump installers. It takes the **unsorted photos** and the **conversation transcript or voice note** from a home visit, fills out the installer's **Reonic checklist**, shows **evidence for every answer**, and **flags** what is missing, contradictory or easy to overlook.

Event: CSEE x OpenAI Hackathon, Munich, 11 to 13 December 2026. Team of 4. Goal: win the Reonic track, get noticed, build something genuinely good.

## 2. Read before you work

1. `docs/STATUS.md` — what is happening right now, who owns what, what is broken. **Always read first.**
   `docs/project_map/` — the project map: every component and small point, green done, red not started. Open the page (`python scripts/build_project_map.py --open`) to see where the whole project stands.
2. `docs/CHALLENGE.md` — the full problem, judging criteria, demo story, deliverables, deadlines.
3. `docs/ARCHITECTURE.md` — the pipeline we agreed on and the module boundaries.
4. `docs/OUTPUT_CONTRACT.md` — the JSON every stage produces and the final output format.
   `docs/FACT_STORE.md` — the shared memory of a visit: facts, claims, open questions, verifier invariants. Read it before touching extraction, fusion or grounding.
5. The skill that matches your task, listed in section 8.

Organizer originals are in `docs/reference/` (CONTEXT.md, brief, one-pager, kickoff deck). When our docs and the originals disagree, the originals win; note the conflict in `docs/STATUS.md`.

## 3. Non-negotiable rules

These come straight from the judging criteria. Breaking one loses points in front of the jury.

1. **Flag, never invent.** If the evidence does not support an answer, the item stays empty with status `missing` or `needs_human`. A wrong confident answer is worse than an empty one.
2. **Evidence for every filled answer.** Each value points to a photo file or to transcript segment indices. Transcript quotes must be **verbatim** and are verified by code, not trusted from the model.
3. **Show conflicts, don't resolve them silently.** When the homeowner says one thing and a photo shows another, status is `conflict` with both pieces of evidence. A photo usually beats a spoken guess, but say so.
4. **Signatures stay empty. Always.** Never fill a `Signature` item.
5. **Personal data is never guessed.** Date of birth, IBAN, power of attorney and similar fields are only filled from an explicit source, otherwise `needs_human`.
6. **A pipeline, not one giant prompt.** Separate stages for photo triage, slot assignment, fact extraction, cross-checking and grounding. Each stage has typed input and output and can be tested on its own.
7. **Everything known goes through the Fact Store.** Extractors write facts only via `FactStore.record_fact` (`backend/src/copilot/fusion/`); only code turns facts into claims; checklist items are answered from claims (`draft_for_item`), never from raw model output. Skill: `fact-store`.
8. **Work for any checklist built from the same blocks.** Never hardcode item ids, option texts or answers from the example checklist or the three example transcripts in pipeline logic. Read them from the checklist JSON at runtime. Hardcoding to pass a demo is forbidden.
9. **All LLM calls go through `backend/src/copilot/llm/`.** That wrapper owns structured outputs, the disk cache, retries, token and cost logging, and the budget guard. Model names come from `.env`, never from code.
10. **Budget.** The team has 75 USD of OpenAI credit. Cache everything, downscale images before sending, run the full evaluation only when needed. Check spend with the cost log.
11. **Data hygiene.** Never commit `data/raw/` or `.env`. Use only fictional data. Public images may only be used if their license allows it, and must be listed in the README.
12. **Every team member must be able to explain every line.** Prefer simple, readable code over clever code.

## 4. Repository map

```
AGENTS.md                  you are here (CLAUDE.md imports it)
README.md                  human quick start, later the submission README
docs/
  STATUS.md                live board: current state, owners, blockers, handoff notes
  TASKS.md                 work breakdown by workstream with status
  CHALLENGE.md             full problem statement, judging, demo, deliverables, timeline
  ARCHITECTURE.md          pipeline stages and module boundaries
  OUTPUT_CONTRACT.md       data shapes between stages and the final output
  FACT_STORE.md            fact store design: topics, kinds, resolution, verifier invariants
  DATA.md                  what data we have, its quirks and traps
  DOMAIN.md                solar / heat pump / meter cabinet knowledge for the pipeline
  EVALUATION.md            how we test: synthetic visits, perturbations, metrics
  DEMO_AND_SUBMISSION.md   5-minute demo script and submission checklist
  DECISIONS.md             decision log, one entry per decision
  project_map/             map.json: every component and point with its status (skill code-chart); index.html is generated
  data/                    generated and reviewed views of the data (checklist map, photo catalog, transcript digests)
  reference/               organizer originals, do not edit
contracts/                 JSON Schemas and the topic catalog (topics.json) shared by backend, frontend and eval
                           data/catalog/item_topic_map.json links checklist items to topics (generated)
data/
  raw/                     organizer data, gitignored, created by scripts/setup_data.py
  catalog/                 derived metadata: photos.json, checklist_items.json
  testcases/               our hand-built test visits with expected answers
  generated/               synthetic photos, transcripts, voice notes (media gitignored)
backend/                   Python pipeline + FastAPI service (see backend/AGENTS.md)
frontend/                  VisitLens UI, plain ES-module pages and a small Node server (see frontend/AGENTS.md)
eval/                      evaluation runner, metrics, reports (see eval/AGENTS.md)
scripts/                   setup and maintenance scripts
.claude/skills/            task playbooks, readable by any agent as plain Markdown
.claude/agents/            reviewer subagents for Claude Code
```

## 5. The pipeline at a glance

`ingest -> transcript facts -> photo triage (quality + category) -> slot assignment -> photo facts -> fusion & cross-check -> item answering -> flag rules -> grounding verifier -> checklist assembly (conditions, required) -> UI with evidence -> user correction (refine) -> incremental recompute`

Details, owners and interfaces: `docs/ARCHITECTURE.md`.

## 6. Commands

```bash
# one-time setup
cp .env.example .env                                 # then add OPENAI_API_KEY and model names
uv run python scripts/setup_data.py                  # unpack organizer zips into data/raw/
uv run python scripts/check_setup.py                 # verify the machine is ready
cd backend && uv sync                                # Python dependencies

# daily
cd backend && uv run pytest                          # unit tests, no network, no LLM calls
uv run python scripts/build_checklist_map.py         # regenerate docs/data/CHECKLIST_MAP.md
uv run python scripts/build_item_topic_map.py        # regenerate + validate data/catalog/item_topic_map.json
python scripts/build_project_map.py --open           # rebuild the project map page, check it against the code, open it
cd backend && uv run python -m copilot.pipeline ../data/testcases/<id>/visit.json   # run one visit (cached answers only; --max-usd to allow spend)
cd backend && uv run python ../eval/run_eval.py     # score all test visits from the LLM cache ($0) -> eval/results/<time>-eval/report.md
cd backend && uv run uvicorn copilot.api:app --host 127.0.0.1 --port 8000   # API for the frontend (one process, no --workers; spending open unless COPILOT_API_MAX_USD caps it; 0 = cache only)
# app commands are added to this list as soon as they exist
```

## 7. How we work together

- **Start of a session:** read `docs/STATUS.md`, pick or confirm your task in `docs/TASKS.md`.
- **Small steps.** Keep each change runnable. `main` must always run.
- **Contracts first.** If you change a data shape, update `contracts/` and `docs/OUTPUT_CONTRACT.md` in the same change and tell the others in STATUS.md.
- **Decisions get logged.** Anything a teammate could disagree with goes in `docs/DECISIONS.md` with the alternatives you rejected.
- **End of a session:** follow `.claude/skills/session-handoff/SKILL.md`: update STATUS.md and TASKS.md so the next agent knows exactly where things stand.
- **Tests before claims.** Do not mark a task done until its tests or its eval numbers back it up.
- **Keep the project map true.** When you add, finish, change or remove a feature, update its points in `docs/project_map/map.json` in the same branch, in detail (skill `code-chart`), and run `python scripts/build_project_map.py` until it shows no `[error]`. A Claude Code Stop hook rebuilds the page after every turn and reminds you once when code changed but the map did not.
- **Commits:** small, descriptive, English. Never commit secrets or raw data.

### Git workflow: always branches and pull requests

All work, by humans and agents alike, goes through a branch and a pull request. Nobody commits or pushes to `main` directly. Full playbook: `.claude/skills/branch-and-pr/SKILL.md`.

1. **One task, one branch.** Start from an up-to-date `main` and name the branch `<type>/<task-id>-<short-name>`, e.g. `feat/C0-fact-store`, `fix/A4-quote-check`, `docs/fact-store-design`. Types: `feat`, `fix`, `test`, `docs`, `data`, `eval`, `chore`.
2. **Keep branches short-lived.** Aim to open the PR within a few hours. Sync with `main` often (`git pull --rebase origin main` on your own branch) so conflicts stay small.
3. **Open a PR when the task is done or needs eyes.** Agents may push their own branch and open the PR with `gh pr create`. Use the template in `.github/pull_request_template.md`: what changed, which task, how it was tested, contract or eval impact. Open a draft PR early if others depend on your work.
4. **Before opening:** tests pass (`cd backend && uv run pytest`), contracts and docs updated in the same PR, your task row in `docs/TASKS.md`, your points in `docs/project_map/map.json` and one handoff line in `docs/STATUS.md` updated.
5. **Review, then merge.** A human teammate reviews and **squash-merges**. An agent never merges its own PR, and never approves one. **One exception:** when a human types `/fast_check`, the agent runs the integration check and squash-merges the PR itself if it has no conflict with `main`, no blocker findings and passing tests (`.claude/skills/fast_check/SKILL.md`). **Second exception:** when a human types `/check-and-merge`, the agent takes that human's open PRs one by one, solves merge conflicts (keeping both sides), runs the tests, and squash-merges each one that passes (`.claude/skills/check-and-merge/SKILL.md`). Use the `grounding-auditor` and `contract-keeper` reviewers on pipeline and contract PRs and paste their findings into the PR.
6. **Never** push to `main`, force-push to `main`, or force-push a branch someone else is working on. On your own branch, only `git push --force-with-lease`, and only after a rebase.
7. **Conflicts in `docs/STATUS.md` and `docs/TASKS.md`:** keep both sides; these files are shared logs, not code.
8. **After merge:** switch back to `main`, pull, and delete only the **local** branch (`git branch -D <branch>` once the PR shows `MERGED`; git does not see squash merges as merged). **Keep the branch on GitHub** so every merged PR stays traceable: never `gh pr merge --delete-branch`, never `git push origin --delete`.

## 8. Skills (task playbooks)

Read the matching file before starting that kind of work. They live in `.claude/skills/<name>/SKILL.md`.

| Skill | Use when |
|---|---|
| `seek-for-best` | Before building a component: deep research for the best tool, design and plan (open source first, model calls only when needed) |
| `reonic-domain` | You need to understand a checklist question, a photo, or what a planner cares about |
| `checklist-schema` | You parse, fill, validate or render a checklist, or handle conditions and required fields |
| `fact-store` | You write extractor output, read claims to answer items or raise flags, verify evidence, or change topics |
| `evidence-grounding` | You produce or verify evidence, quotes, conflicts, confidence or flags |
| `llm-calls` | You add or change any OpenAI call: vision, text, speech-to-text, structured outputs |
| `build-test-case` | You create a synthetic site visit with known expected answers |
| `run-eval` | You measure quality, compare runs, or report numbers |
| `demo-prep` | You work on the demo flow, the video, the deck or the README for submission |
| `branch-and-pr` | You start a task, commit, push, open, update or review a pull request |
| `session-handoff` | You finish a work session or hand work to someone else |
| `code-chart` | `/code-chart`, "where are we?", or after any change that adds, finishes or breaks a feature: update and open the project map |
| `fast_check` | Only when a human types `/fast_check`: check every component edge and data flow, open the PR, squash-merge it if clean |
| `check-and-merge` | Only when a human types `/check-and-merge`: for each of their open PRs, solve conflicts with `main`, run the tests, squash-merge |

## 9. Deadlines

- Organizer deck: **submission Saturday 12 December 2026, 23:59** (demo video, code, deck). CONTEXT.md says Sunday; plan for **Saturday 23:59** until an organizer confirms otherwise.
- Track winner picked Sunday 13 December with the jury; finalist pitches Sunday afternoon.
- Internal: feature freeze Saturday 20:00, then only fixes, eval numbers, video and deck.
