---
name: session-handoff
description: End-of-session routine so the next agent or teammate knows exactly where things stand. Use when finishing a work session, pausing, or handing a task to someone else.
---

# Session handoff

Before you stop:

1. **Run the tests** of the area you touched (`cd backend && uv run pytest`, plus eval if pipeline quality changed).
2. **Update `docs/TASKS.md`:** set your task to `done`, `doing (name)` or `blocked (why)`; add new tasks you discovered.
3. **Update `docs/STATUS.md`:** adjust "Now" and milestones if they changed; add one line at the top of the handoff log: time, what changed, what is next, anything broken. Remove the oldest line if there are more than 10.
4. **Log decisions** in `docs/DECISIONS.md` if you chose between alternatives.
4b. **Update the project map** (skill `code-chart`): your points in `docs/project_map/map.json` match what you built, and `python scripts/build_project_map.py` shows no `[error]`.
5. **Contracts:** if you changed a data shape, confirm `contracts/` and `docs/OUTPUT_CONTRACT.md` match.
6. **Commit on your task branch, never on `main`**, then push the branch and open or update its pull request (skill `branch-and-pr`). Never commit `.env` or `data/raw/`. Put the PR link in your STATUS.md handoff line.
7. In your final message, tell the human in two or three sentences what is done, what is not, and what to do next.
