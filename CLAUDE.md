# CLAUDE.md

@AGENTS.md

## Claude Code specifics

- Skills in `.claude/skills/` load automatically when relevant; still read the matching one before starting a task.
- Reviewer subagents live in `.claude/agents/`: use `grounding-auditor` before marking pipeline work done, and `contract-keeper` after changing any data shape.
- On Windows, prefer `uv run python ...` so the project interpreter is used.
- Keep `docs/STATUS.md` current; it is the shared memory between all agents and teammates.
- A project Stop hook (`.claude/settings.json`) rebuilds the project map page after every turn. When it says "Project map check", follow the `code-chart` skill: update `docs/project_map/map.json` for what you built, or say in one line why nothing on the map changed.
- Never commit on `main`. Create a task branch first, push it, and open a pull request with `gh pr create` (skill `branch-and-pr`). Never merge your own PR, except through `/fast_check` or `/check-and-merge` when a human typed it and its merge gate passes. After a merge, delete only the local branch; never delete a branch on GitHub.
