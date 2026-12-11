---
name: reonic-domain
description: Domain knowledge for the Reonic site visit checklist (PV roof, tile types, asbestos, meter cabinet, meters 1.8.0/2.8.0, §14a EnWG, service connection box, heating, hot water, heat pump placement). Use when interpreting a checklist question, a site photo or a homeowner statement, or when writing flag rules or prompts.
---

# Reonic domain

1. Read `docs/DOMAIN.md` fully. It holds the rules of thumb and the flag table.
2. For a specific checklist item, look it up in `docs/data/CHECKLIST_MAP.md` (id, options, required, likely source).
3. For what the real data looks like, read `docs/data/PHOTO_CATALOG.md` and `docs/data/TRANSCRIPT_DIGESTS.md`.

## Rules that must survive into code and prompts

- Old corrugated fibre cement roof: always flag possible asbestos, level high.
- Old meter cabinet signs (wooden board, screw-in fuses, no free meter space, rotating-disc meter): replacement likely, level high.
- Main fuse behind a closed cover: `needs_human` plus a follow-up, never a guessed rating.
- No hot water tank with a heat pump planned: flag that a tank is needed.
- A photo usually beats a spoken guess, but show the conflict.
- Customer wish is not the consultant's proposal: the checklist asks for the customer's wish.
- Measured values beat estimates; later corrections beat earlier statements, and the earlier one goes into `history`.

## When unsure

Do not invent domain rules. Write the question into `docs/STATUS.md` under "Blockers and open questions" so a teammate can ask a Reonic expert on site, and record the answer in `docs/DOMAIN.md`.
