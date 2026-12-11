# Reonic Site Visit Copilot

CSEE x OpenAI Hackathon 2026, Reonic track. Turns the unsorted photos and the conversation from a home visit into a filled Reonic installer checklist, with evidence for every answer and flags for what is missing, contradictory or easy to overlook.

> This README is the team quick start. Before submission it becomes the public README: setup, pipeline design, how we tested, results, known limitations, public images used.

## Quick start

```bash
cp .env.example .env                        # add OPENAI_API_KEY and model names
uv run python scripts/setup_data.py         # unpack the organizer zips into data/raw/
cd backend && uv sync && uv run pytest      # install and run setup tests
cd .. && uv run python scripts/check_setup.py
```

`scripts/setup_data.py` looks for the organizer folder next to this repo; pass `--src <folder with data_reonic_.zip>` otherwise.

## Where to read

| You want | Read |
|---|---|
| What's happening now, who does what | `docs/STATUS.md`, `docs/TASKS.md` |
| The challenge and how it is judged | `docs/CHALLENGE.md` |
| The pipeline | `docs/ARCHITECTURE.md`, `docs/OUTPUT_CONTRACT.md` |
| The data and its traps | `docs/DATA.md`, `docs/data/` |
| Domain knowledge | `docs/DOMAIN.md` |
| How we test | `docs/EVALUATION.md` |
| The demo and submission | `docs/DEMO_AND_SUBMISSION.md` |
| Rules for AI coding agents | `AGENTS.md`, `.claude/skills/` |

## Data

Organizer data is used only for this hackathon and is not committed. Photos are AI-generated; transcripts are fictional. No real personal data is used anywhere in this repository.
