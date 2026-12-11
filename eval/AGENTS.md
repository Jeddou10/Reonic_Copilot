# eval/AGENTS.md

Evaluation runner and reports (task A6). Read `docs/EVALUATION.md` and `.claude/skills/run-eval/SKILL.md` first.

- Input: every folder in `data/testcases/` with `visit.json` and `expected.json`.
- Output: `eval/results/<timestamp>/report.md` and `metrics.json` (gitignored except summaries we choose to keep).
- Metrics: invention rate, evidence validity, choice accuracy, freetext match, slot precision and recall, status accuracy, conflict recall, flag recall, cost and latency.
- Uses cached LLM results by default; never changes expected answers.
- Git: work on a task branch and open a pull request; never commit to `main` (root `AGENTS.md`, section 7).
