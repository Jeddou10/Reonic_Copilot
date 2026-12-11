## What

<!-- One or two sentences: what this PR changes. -->

## Task

<!-- Task id from docs/TASKS.md, e.g. C0. -->

## How it was tested

<!-- Commands you ran and their results. Eval numbers if pipeline quality changed. -->

```text
cd backend && uv run pytest
```

## Contracts and docs

- [ ] No data shape changed, **or** `contracts/` and `docs/OUTPUT_CONTRACT.md` / `docs/FACT_STORE.md` updated in this PR
- [ ] `docs/TASKS.md` row and `docs/STATUS.md` handoff line updated
- [ ] Project map points updated in `docs/project_map/map.json`, and `python scripts/build_project_map.py --check` passes (skill `code-chart`)
- [ ] Decision logged in `docs/DECISIONS.md` if alternatives were weighed

## Trust checks (pipeline PRs)

- [ ] No hardcoded checklist ids, option texts or example answers in pipeline logic
- [ ] All model calls go through `copilot.llm`
- [ ] `grounding-auditor` / `contract-keeper` findings addressed or listed below

## Hygiene

- [ ] No `.env`, keys or `data/raw/` files
- [ ] Branch is up to date with `main`

## Notes for the reviewer

<!-- What to look at first, known limitations, screenshots for UI changes. -->
