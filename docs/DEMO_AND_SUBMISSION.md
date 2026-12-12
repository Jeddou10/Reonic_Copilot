# Demo and submission

## Deliverables checklist

- [x] Working demo that runs end to end (tested live at $0: New visit upload of s-002 Brandl, Run the copilot on Becker, evidence, flags, planner edit through refine, add photo; screenshots in `docs/submission/img/`)
- [ ] Demo video, about 5 minutes, also as fallback for live failures (deck: submission Saturday 23:59). **Shooting script ready: `docs/submission/DEMO_VIDEO_SCRIPT.md`; record it, then put the link in README (`<!-- VIDEO_LINK -->`).**
- [x] GitHub repository with README: setup, pipeline design, test approach and results, known limitations, public images used (`README.md`, developer details in `docs/DEVELOPER.md`)
- [x] Short pitch deck: problem, solution, how we tested it, value for installers (`docs/submission/pitch_deck.pdf`, source `pitch_deck.html`)
- [ ] Confirm the exact deadline and submission channel with Reonic on site; write it into `docs/STATUS.md`

## 5-minute demo script (first draft; the final shooting script is `docs/submission/DEMO_VIDEO_SCRIPT.md`)

| Time | Step | What the jury sees | Must be visibly right |
|---|---|---|---|
| 0:00 | Hook | One sentence: an asbestos roof missed on paper costs a project; installers lose hours on paperwork | |
| 0:20 | 1. A visit happens | Drop unsorted photos and a transcript (or record a voice note live) | Photos really unsorted, random names |
| 1:00 | 2. Checklist fills itself | Items turn green one segment at a time; click one: photo or transcript quote with timestamp highlighted | Photos in correct slots; tile type; meter cabinet replacement |
| 2:00 | 3. Gaps and conflicts | Flags panel: asbestos, old meter cabinet, hidden main fuse, missing nameplate photo, homeowner says X but photo shows Y | Each flag links to evidence |
| 2:45 | 3b. User fixes it | Correct a field or drop in the missing photo; affected items and flags update instantly | The update is visible, the history shows the old value |
| 3:30 | 4. How we know it works | Eval table: invention rate 0, evidence validity 100%, accuracy per item type, a failure we know about | Real numbers from `eval/results` |
| 4:15 | Business impact | Minutes saved per visit, second visits avoided, new consultants guided | Simple, defensible estimate |
| 4:45 | Close | What's next: voice-first on site, asking the homeowner automatically | |

## Pitch deck outline (6 to 8 slides)

1. Problem: installer capacity is the bottleneck; checklists by hand are slow and miss things.
2. Demo screenshot: filled checklist with evidence.
3. Pipeline: stages, not one giant prompt.
4. Trust: evidence, flags, conflicts, flag-don't-invent.
5. How we tested: test visit kinds and the numbers.
6. Business impact for installers and Reonic.
7. Known limits and next steps.
8. Team.

## Video tips

- Record the final run from cached results so it is fast and repeatable; say so honestly if asked.
- Show the evidence click at least twice; it is the core of "user fit".
- Keep one deliberate failure on screen; it builds trust with this jury.
