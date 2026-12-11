# data/

| Folder | Committed | What |
|---|---|---|
| `raw/` | no | Organizer data, recreated with `uv run python scripts/setup_data.py` |
| `catalog/` | yes | Derived metadata: `photos.json` (AI-reviewed photo labels, spot-check before trusting), `checklist_items.json` (generated) |
| `testcases/` | yes | Our test visits with answer keys |
| `generated/` | specs only | Synthetic photos, transcripts and audio; media files are gitignored, prompts and fact sheets are committed |

Details and data traps: `docs/DATA.md`.
