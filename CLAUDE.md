# CLAUDE.md

@AGENTS.md

## Claude Code specifics

- Skills in `.claude/skills/` load automatically when relevant; still read the matching one before starting a task.
- Reviewer subagents live in `.claude/agents/`: use `grounding-auditor` before marking pipeline work done, and `contract-keeper` after changing any data shape.
- On Windows, prefer `uv run python ...` so the project interpreter is used.
- Keep `docs/STATUS.md` current; it is the shared memory between all agents and teammates.
- Never commit on `main`. Create a task branch first, push it, and open a pull request with `gh pr create` (skill `branch-and-pr`). Never merge your own PR, except through `/fast_check` when a human typed it and its merge gate passes.
