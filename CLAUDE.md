# CLAUDE.md

@AGENTS.md

## Claude Code specifics

- Skills in `.claude/skills/` load automatically when relevant; still read the matching one before starting a task.
- Reviewer subagents live in `.claude/agents/`: use `grounding-auditor` before marking pipeline work done, and `contract-keeper` after changing any data shape.
- On Windows, prefer `uv run python ...` so the project interpreter is used.
- Keep `docs/STATUS.md` current; it is the shared memory between all agents and teammates.
