# frontend/AGENTS.md

Not scaffolded yet (task D1). Read the root `AGENTS.md` first.

## Scaffold (task D1)

```bash
cd frontend
npm create vite@latest . -- --template react-ts
npm install
```

Then copy `data/raw/checklist/checklist.types.ts` to `src/types/checklist.types.ts` (the organizer types, unchanged) and write `src/types/output.ts` mirroring `contracts/filled_checklist.schema.json`.

## What the UI must do (judged as "user fit")

- **Upload**: drop unsorted photos, a transcript JSON, or record a voice note.
- **Checklist pane**: blocks, segments and items in checklist order; status chip per item (filled, missing, conflict, needs human, not applicable); confidence.
- **Evidence pane**: clicking an item shows its photo(s) with slot name, or the transcript snippet with timestamp and the quote highlighted. Conflicts show both sides side by side.
- **Flags pane**: flags by level, each linked to items and evidence; follow-up questions for the homeowner.
- **Refine**: edit any field, add a photo to a slot, mark not applicable; the result updates and keeps history.
- Signatures are visible but always empty.

## Rules

- Talk to the backend only through the API in `backend/src/copilot/api/`.
- Keep it simple and fast; polish the three panes rather than adding pages.
- Use fictional data only.
- Git: work on a task branch and open a pull request; never commit to `main` (root `AGENTS.md`, section 7).
