---
name: checklist-schema
description: How Reonic checklists are structured (blocks, segments, items, parts, conditionalAction, required rules) and how our filled output must look. Use when parsing, filling, validating, rendering or testing a checklist, or when touching contracts/.
---

# Checklist schema

## Sources of truth
- Types: `data/raw/checklist/checklist.types.ts` (organizer file).
- Example: `data/raw/checklist/checklist.example.en.json` (empty template, `h360Offer`).
- Our output: `docs/OUTPUT_CONTRACT.md` and `contracts/filled_checklist.schema.json`.
- Generated index: `docs/data/CHECKLIST_MAP.md`, `data/catalog/checklist_items.json` (regenerate with `scripts/build_checklist_map.py`).

## Rules
1. **Key everything by id.** Two blocks share the name "Step 1 - Grid operator registration".
2. **Fillable types:** Radio (one part id), Checkbox (many part ids), Freetext (text), Image (files per part id). Signature is never filled. Title, Description and the h360Installation-only types (PlannedLayout, Datasheets, ComponentList, CircuitPlan) are display only.
3. **Required:** item-level for Radio and Freetext; part-level for Checkbox and Image. Required and empty means status `missing` and a follow-up.
4. **Conditions:** `conditionalAction` with `show`/`hide` and a `partFilled` condition on an earlier Radio or Checkbox part. Hidden elements are not filled (`not_applicable`); a hidden item's parts count as not filled, which can cascade. Evaluate in document order.
5. **Image parts** have `maxAttachments` (1 to 50) and `allowedAttachmentType`; never exceed the max.
6. **Never hardcode** ids, titles or option texts from the example in pipeline logic. Prompts receive item titles, descriptions and options from the checklist at runtime. Hardcoded ids are only allowed in test answer keys.
7. Strip HTML such as `<mark>` from descriptions before prompting; keep it for display.
8. Read JSON with `encoding="utf-8"` (the `§` sign).

## Contract changes
Change `contracts/*.schema.json` and `docs/OUTPUT_CONTRACT.md` together, bump the version note, and announce it in `docs/STATUS.md`. Frontend and eval depend on it.
