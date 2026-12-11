---
name: branch-and-pr
description: The team's git workflow. Every change goes through a task branch and a pull request; nobody commits to main. Use when starting a task, committing, pushing, opening or updating a pull request, syncing with main, or reviewing a PR.
---

# Branches and pull requests

Rules are in `AGENTS.md` section 7 ("Git workflow"). This is the step-by-step.

## Start a task

```bash
git switch main && git pull
git switch -c feat/C0-fact-store          # <type>/<task-id>-<short-name>
```

Claim the task in `docs/TASKS.md` (`doing (name)`), on this branch.

## While working

```bash
git add -p                                 # stage deliberately; never .env or data/raw/
git commit -m "Add record_fact gate with topic and evidence checks"
git pull --rebase origin main              # sync often; resolve conflicts now, not at the end
```

- Small commits with messages that say what and why.
- `docs/STATUS.md` / `docs/TASKS.md` conflicts: keep both sides.
- Code conflicts in someone else's area: ask the owner in STATUS.md instead of guessing.

## Open the pull request

Before opening, run the tests and update docs and contracts in the same branch.

```bash
cd backend && uv run pytest && cd ..
git push -u origin HEAD
gh pr create --base main --title "[C0] Fact store core" --body-file .github/pull_request_template.md
```

Then edit the body: fill every section of the template, delete what does not apply. Use `--draft` if the work is not finished but others depend on it.

- Title: `[<task-id>] <what it does>`.
- One task per PR. Split if it grows beyond a few hundred lines of real code.
- Pipeline or grounding changes: run the `grounding-auditor` reviewer and paste its findings. Data shape changes: run `contract-keeper`.
- Add the PR link to your handoff line in `docs/STATUS.md`.
- Update your points in `docs/project_map/map.json` (status, files, tests, `pr` link) and run `python scripts/build_project_map.py --check` (skill `code-chart`).

## Update after review

```bash
git commit -m "Address review: verify quotes against all cited segments"
git push                                   # after a rebase only: git push --force-with-lease
```

## Merge

- A human teammate reviews and **squash-merges**. Agents never merge or approve their own PR.
- Exception: a human types `/fast_check`. The agent then checks every component edge and flow and squash-merges the PR itself only if there is no conflict with `main`, no blocker and tests pass (`.claude/skills/fast_check/SKILL.md`).
- Exception: a human types `/check-and-merge`. The agent then takes all of that human's open PRs, solves conflicts with `main` in a separate worktree (merging `main` in, never force-pushing), runs the tests and squash-merges each PR that passes (`.claude/skills/check-and-merge/SKILL.md`).
- Under time pressure, reviews should take minutes, not hours: keep PRs small and say exactly how to test.
- After merge, delete only the **local** branch and keep the one on GitHub, so every merged PR stays traceable:

```bash
git switch main && git pull && git branch -D feat/C0-fact-store   # local only
```

  Git does not see a squash merge as merged, so `-d` refuses; use `-D`, but only once `gh pr view <number> --json state` says `MERGED`. Never `gh pr merge --delete-branch` and never `git push origin --delete <branch>`.

## Never

- Commit or push to `main`.
- Force-push `main`, or force-push a branch someone else works on.
- Delete a branch on GitHub, merged or not.
- Merge with failing tests, or with a contract change that frontend or eval do not know about.
- Commit `.env`, keys, or anything under `data/raw/`.
