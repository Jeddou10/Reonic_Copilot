---
name: run-eval
description: How to run the evaluation over data/testcases, read the metrics, compare runs and report numbers honestly. Use when measuring quality, before claiming an improvement, and when preparing the "how we know it works" demo step.
---

# Run the evaluation

1. Make sure test visits exist in `data/testcases/` and the pipeline runs end to end.
2. Run the eval runner (command is added to `AGENTS.md` section 6 once `eval/` exists). It uses cached LLM calls by default.
3. Read `eval/results/<timestamp>/report.md`. Look first at **invention rate** (target 0) and **evidence validity** (target 100%), then accuracy per item type and per source, conflict recall, flag recall, cost and latency.
4. Compare with the previous run. An improvement only counts if held-out visits do not get worse.
5. Write real failures into "Known weak spots" in `eval/README.md`.
6. Put one line about the run in the `docs/STATUS.md` handoff log.

Never edit expected answers to make a run pass unless the expected answer was provably wrong; log that change in `docs/DECISIONS.md`.
