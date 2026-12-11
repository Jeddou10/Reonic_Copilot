---
name: code-chart
description: Keep the project map up to date and show it. The map (docs/project_map/map.json, rendered to docs/project_map/index.html) lists every area, component and small point of the project, green when done and red when not started. Use when the user types /code-chart, asks where the project stands or what is left, or after any change that adds, finishes or breaks a feature. The Stop hook asks for this after big code changes.
argument-hint: "[optional: what changed, e.g. \"B1 photo quality done\"]"
---

# Code chart: the project map

The project map is the one picture of the whole project. Every feature, down to small points like "blur score" or "signatures always empty", has a coloured row:

| Status | Colour | Meaning |
|---|---|---|
| `done` | green | Built, and its tests or check pass |
| `partial` | amber | Some of it works. Say what is missing in `detail` |
| `doing` | blue | Someone is working on it right now |
| `todo` | red | Not started |
| `blocked` | purple | Cannot go on. Say why in `detail` |
| `stretch` | grey | Nice to have, not needed for the demo. Does not count in the progress |

Files:
- `docs/project_map/map.json`: the source of truth. You edit this file.
- `docs/project_map/index.html`: generated and gitignored, never edit it by hand.
- `scripts/build_project_map.py`: checks the map against the code and renders the page.

## When to run it

- A human types `/code-chart` (with or without a note on what changed).
- You added, finished, changed or removed a feature, a stage, a skill, a script, a test file or a task.
- The Stop hook told you "Project map check". The hook rebuilds the page after every turn. When code changed by 15 lines or more and `map.json` did not, it asks you once to run this skill.
- Before opening a pull request (the PR template has a box for it).

If nothing on the map is affected (a typo, a pure refactor), say so in one line and stop. Do not invent points.

## Steps

1. **See what changed.** Run `git status`, then `git diff --stat main...HEAD` and `git diff --stat`. Read `docs/TASKS.md` and the newest lines of `docs/STATUS.md`.
2. **Find the component.** Open `docs/project_map/map.json` and find the component whose `paths` cover the changed files. If no component fits, add one: a new stage, module, skill group or deliverable.
3. **Update the points, in detail.** One point is one thing a reviewer can check in a minute. Split a feature into its small parts. For example, photo quality becomes blur, darkness, glare and calibration, not one row.
   - Set `status` honestly. Use `done` only when tests or a check back it up (AGENTS.md: tests before claims).
   - Set `updated` to today's date (`YYYY-MM-DD`).
   - Fill `files`, `tests`, `task` (the TASKS.md id) and `pr` (the URL) when known.
   - Add a `detect` rule to every `done` or `partial` point, so the build can prove it (see below).
   - Write what is missing in `detail` for `partial` and `blocked`.
   - New work you plan but have not started goes in as `todo`. The map shows what is left, not only what is finished.
4. **Build and fix.** Run `python scripts/build_project_map.py` (or `uv run python ...`). Fix every `[error]`:
   - "marked done, but the check failed": the code is not there, or the detect rule is wrong. Fix whichever is false. Never loosen a rule only to make a claim pass.
   - "not on the map": a backend package, skill folder or TASKS id exists with no component or point. Add it.
   `[info]` lines are hints: code found for a `todo` point (maybe it is done now), or TASKS says done while points are still open.
5. **Keep the boards in step.** If a point's task changed state, update its row in `docs/TASKS.md` too.
6. **Show it.** When a human asked for the map, run `python scripts/build_project_map.py --open`. That opens the page in the browser. Then reply in a few lines:
   - the overall percentage, and how it changed if you know;
   - which points moved, for example "red to green: triage.blur, triage.dark";
   - the 3 most important red points left on the critical path.

## Map schema

```jsonc
{
  "project": "...", "tagline": "...",
  "deadline": "2026-12-12T23:59:00+01:00", "deadlineLabel": "...",
  "areas": [{
    "id": "pipeline", "title": "Pipeline (backend)", "icon": "⚙️", "description": "...",
    "components": [{
      "id": "triage", "title": "Photo triage", "stage": 2,  // stage: optional, puts the card on the pipeline strip
      "tasks": ["B1", "B2"],                               // TASKS.md ids this component covers
      "description": "...",
      "paths": ["backend/src/copilot/photos"],             // code that belongs here; used to find unmapped code
      "points": [{
        "id": "triage.blur",                                // unique, <component>.<short-name>
        "title": "Blur score (Laplacian variance)",
        "status": "done",
        "detail": "Threshold 80, calibrated on 6 bad photos",
        "task": "B1",
        "files": ["backend/src/copilot/photos/quality.py"],
        "tests": ["backend/tests/test_photo_quality.py"],
        "detect": {"grep": "def blur_score", "path": "backend/src/copilot/photos/*.py"},
        "pr": "https://github.com/Jeddou10/Reonic_Copilot/pull/7",
        "updated": "2026-12-12"
      }]
    }]
  }]
}
```

## Detect rules

Each rule has one main key. Paths are relative to the repo root. Globs may use `**`.

| Rule | Passes when |
|---|---|
| `{"file": "path"}` or `{"file": ["a", "b"]}` | every file exists |
| `{"glob": "eval/**/*.py", "min": 1}` | at least `min` files match |
| `{"grep": "regex", "path": "glob"}` | the regex matches in at least one file |
| `{"module": "backend/src/copilot/photos", "min": 15}` | the module has at least `min` code lines outside docstrings and comments, so it is not a stub |
| `{"tests": "backend/tests/test_x*.py", "min": 5}` | at least `min` `def test_` functions |

Prefer a `grep` for the function or class that does the work, plus a `tests` rule on the point that covers the test file.

## Rules

- The map follows the code, never the reverse. Do not mark a point green to look good in the demo.
- Keep ids stable. Rename a point's title freely, but keep its `id`.
- Only the agent that did the work, or `/code-chart`, edits `map.json`. On a merge conflict, keep both sides' points, then rebuild.
- `index.html` is generated and gitignored (it changes on every build). Everyone builds it locally: `python scripts/build_project_map.py --open`. Commit only `map.json`.
