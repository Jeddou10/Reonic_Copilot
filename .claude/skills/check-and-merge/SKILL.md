---
name: check-and-merge
description: Merge all of the human's open pull requests, one after another. For each PR (oldest first, stacked PRs after their base), bring it up to date with main, solve merge conflicts, run the tests and checks, then squash-merge it. Works in a separate git worktree so it never disturbs other sessions in the shared folder. Only runs when a human types /check-and-merge.
argument-hint: "[PR numbers to limit to, e.g. 10 12] [--dry-run]"
disable-model-invocation: true
---

# /check-and-merge: solve conflicts, then squash-merge every open PR

A human typed this command. That makes it the second sanctioned exception to "agents never merge" in `AGENTS.md` section 7 (the first is `/fast_check`). It covers only **open PRs authored by the human who typed it** (`--author @me`). The Claude sessions on this machine open PRs under the same GitHub account, so their PRs count as the human's.

Arguments:
- PR numbers (`/check-and-merge 10 12`): handle only these.
- `--dry-run`: do steps 1 to 5 for every PR and report. No push, no merge.

Never run tests marked `@pytest.mark.llm` and never make paid model calls.

## Hard rules

- **Never touch the shared working folder.** Other sessions work there and switch branches. Do every checkout, merge and test in your own worktree under the scratchpad. Never run `git switch`, `git checkout`, `git reset` or `git stash` in the shared folder.
- **Never force-push.** Bring a branch up to date by *merging* `main` into it, never by rebasing. That way the push is always a fast-forward. The squash-merge hides those merge commits anyway.
- **Never merge with `--admin`**, never bypass branch protection, never merge a PR by someone else, never merge a draft.
- **Never drop someone's change to make a conflict go away.** If both sides cannot be kept with confidence, stop that PR and continue with the next one.
- Run `gh pr merge` with `-R <owner/repo>` from outside the shared folder. Otherwise `gh` may switch the shared folder's branch.

## Steps

### 1. List and order the PRs

```bash
REPO=$(gh repo view --json nameWithOwner -q .nameWithOwner)
gh pr list -R "$REPO" --author "@me" --state open \
  --json number,title,headRefName,baseRefName,isDraft,createdAt,url
git worktree list            # which branches are checked out by other sessions
```

- Order: PRs whose base is `main` first, oldest number first. A **stacked** PR (its base is another open PR's branch) waits until that PR is merged.
- **Skip and report** these PRs, without touching them:
  - drafts;
  - PRs whose branch is checked out in another worktree that has uncommitted changes, or has commits not yet pushed (`git -C <path> status --short`, `git -C <path> log @{u}..`). Another session is still working on them.
  - PRs not authored by the human.

Show the plan as a table (number, title, base, action) before starting.

### 2. Make a clean worktree for the PR

```bash
git fetch origin --prune
WT=<scratchpad>/cam-<number>
git worktree add --detach "$WT" origin/<headRefName>
cd "$WT"
```

Use a detached worktree, because the branch may be checked out somewhere else. Tests that need the organizer data read it from the shared folder: `export DATA_RAW=<shared folder>/data/raw`.

### 3. Bring it up to date with main and solve conflicts

```bash
git merge --no-edit origin/main
```

If it merges cleanly, go to step 4. Otherwise run `git status`. Read **both sides' intent** before editing a single line: `git log --oneline origin/main...HEAD -- <file>` and `git diff $(git merge-base HEAD origin/main) origin/main -- <file>`, and the same for `HEAD`. Then solve by file kind:

| File | How to solve |
|---|---|
| `docs/STATUS.md`, `docs/DECISIONS.md` | Keep both sides. Logs stay newest first. |
| `docs/TASKS.md` | Keep both sides' rows. For the same task id, keep the more advanced status (`done` > `doing` > `todo`). |
| `docs/project_map/map.json` | Merge by point `id`: keep every point from both sides. For the same id, keep the side with the newer `updated`, otherwise the PR's side. Then run `python scripts/build_project_map.py --check`. |
| Generated files (`data/catalog/item_topic_map.json`, `docs/data/CHECKLIST_MAP.md`) | Do not hand-merge. Take either side, then rerun the script that makes them (`scripts/build_item_topic_map.py`, `scripts/build_checklist_map.py`). |
| `backend/uv.lock` | Take `main`'s, then `cd backend && uv lock`. |
| `contracts/*.json`, code | Keep both behaviours: union of new fields, enum values, functions, imports and tests. Where both sides changed the same logic differently, choose only if one side clearly includes the other. A contract change must stay in step with its Pydantic model and `docs/OUTPUT_CONTRACT.md` / `docs/FACT_STORE.md`. |

If you cannot keep both sides with confidence:
1. Run `git merge --abort`.
2. Comment on the PR with the conflicting files, what each side wants and a suggested resolution (`gh pr comment`).
3. Skip this PR and go on to the next one.

After solving, run `git commit --no-edit` and check that no conflict markers are left: `git grep -nE '^(<<<<<<<|=======|>>>>>>>)'`.

### 4. Check

Run these in the worktree:

```bash
cd backend && uv sync -q && uv run pytest -m "not llm" -q && uv run ruff check . ../scripts && cd ..
python scripts/build_project_map.py --check
grep -rnE "^\s*(import openai|from openai)" backend/src --include=*.py | grep -v "copilot/llm/"   # must print nothing
[ -f frontend/package.json ] && (cd frontend && npm ci --silent && npx tsc --noEmit)
```

- **Tests, ruff, tsc or the OpenAI grep fail**: if the failure comes from your conflict resolution, fix it. If it was already broken on the PR, do not merge it: comment the failure on the PR and skip it.
- **Map `[error]`**: fix it when the merge caused it (for example a point lost in the merge). Otherwise list it in the report; it does not stop the merge.

### 5. Push the update

Push only if step 3 created a merge commit:

```bash
git push origin HEAD:refs/heads/<headRefName>      # always a fast-forward, never --force
```

If the push is rejected, someone pushed to the PR meanwhile. Then fetch, repeat steps 3 to 5 once, and if it is rejected again, skip the PR.

### 6. Merge gate, then squash-merge

Ask GitHub about the PR. Right after a push it may answer `UNKNOWN`; ask again every 10 seconds, up to 6 times.

```bash
gh pr view <n> -R "$REPO" --json mergeable,mergeStateStatus,isDraft,statusCheckRollup,headRefOid
```

Merge only if all of these hold:
1. `mergeable` is `MERGEABLE`.
2. The PR is not a draft.
3. No required check is failing or pending (`mergeStateStatus` is `CLEAN`, or `UNSTABLE` only because of non-required checks).
4. `headRefOid` is the commit you tested.
5. Step 4 passed.
6. `--dry-run` was not given.

```bash
cd <scratchpad>                     # outside the shared folder
gh pr merge <n> -R "$REPO" --squash --delete-branch=false --subject "<PR title> (#<n>)"
```

Keep the branch on GitHub so every merged PR stays traceable: never `--delete-branch`, never `git push --delete`. This skill works in detached worktrees, so there is no local branch to delete.

### 7. Next PR

1. Remove the worktree: `git worktree remove "$WT"`. Use `--force` only for your own scratch worktree when only ignored files such as `.venv` are left.
2. Fetch `origin` so the next PR is checked against the new `main`.
3. If the merged PR was the base of a stacked PR, retarget that PR to `main`: `gh pr edit <n> -R "$REPO" --base main`. GitHub does not do it by itself, because the base branch is kept on GitHub. Then handle it like any other PR. It will often need step 3, because the squash made its old base commits look new.

## Final report

Reply to the human with a table, one row per PR:

| PR | Title | Result | Notes |
|---|---|---|---|
| #10 | ... | merged `abc1234` | clean |
| #12 | ... | merged `def5678` | stacked on #10, retargeted; conflict in `docs/STATUS.md` solved (kept both) |
| #13 | ... | skipped | conflict in `fusion/resolve.py`: both sides change precedence; comment posted |

Then:
- what is now on `main`;
- every conflict you solved and how;
- every PR you skipped and what the human needs to do.

If the project map changed through the merges, give the new percentage (`python scripts/build_project_map.py`, run in a worktree of `origin/main`).
