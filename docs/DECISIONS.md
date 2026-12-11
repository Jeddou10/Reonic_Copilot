# Decision log

One entry per decision. Newest at the top. Format: date, decision, why, alternatives rejected, owner.

## 2026-12-11 — Setup decisions (initial, change freely with a new entry)

- **Python backend, React + TypeScript frontend.** Python is the fastest path for vision, image metrics and evaluation; React + TypeScript matches Reonic's own stack and lets us reuse `checklist.types.ts` directly. Rejected: all-TypeScript (weaker image and eval tooling), Streamlit (too limited for the evidence UI that "user fit" needs).
- **uv for Python, npm for the frontend.** Both are installed on the team machines. Rejected: conda, pnpm.
- **Facts as the intermediate layer** between sources and checklist items, so a different checklist only changes the final mapping step. Rejected: asking the model to fill the checklist directly from raw inputs (one giant prompt, explicitly penalized).
- **Deterministic grounding verifier in code.** Quotes must match the transcript verbatim. Rejected: trusting model-provided quotes.
- **Raw organizer data stays out of git**, recreated with `scripts/setup_data.py`. The repository may become public for submission; derived catalogs and our own test data are committed. Rejected: committing the 40 MB of images.
- **Plan for Saturday 23:59 submission** because the kickoff deck says so, although CONTEXT.md says Sunday. Confirm on site.
- **Model names live in `.env`**, chosen at kickoff by measuring quality and cost on two test visits. Record the choice here.
