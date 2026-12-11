# Data — what we have and its traps

Raw organizer data is unpacked into `data/raw/` by `scripts/setup_data.py` and is **not committed**.

## Inventory

| What | Where | Count / size | Notes |
|---|---|---|---|
| Checklist types | `data/raw/checklist/checklist.types.ts` | 1 file | TypeScript types of a Reonic checklist template. CONTEXT.md calls this `schema.json`; it is the same thing |
| Example checklist | `data/raw/checklist/checklist.example.en.json` | 76 items | An **empty template**, type `h360Offer`. Not a filled answer key |
| Transcripts | `data/raw/transcripts/transcript-{1,2,3}.json` | 324 / 334 / 292 segments, about 29 min each | Fictional consultant-homeowner meetings |
| Photos | `data/raw/images/*.jpeg` | 48 files, about 40 MB | AI-generated (Gemini). Not linked to the transcripts |
| Organizer docs | `docs/reference/` | | CONTEXT.md, brief, one-pager, kickoff deck (+ text extracts) |

Derived, committed views:

| File | Made by | What |
|---|---|---|
| `docs/data/CHECKLIST_MAP.md` | `scripts/build_checklist_map.py` | Every fillable item with id, options, required flag and likely source |
| `data/catalog/checklist_items.json` | same script | Same as JSON, for code |
| `docs/data/PHOTO_CATALOG.md`, `data/catalog/photos.json` | AI reviewer, **needs human spot-check** | What each photo shows, best slot, quality issues, red flags |
| `docs/data/TRANSCRIPT_DIGESTS.md` | AI reviewer, **needs human spot-check** | Facts per transcript with segment indices, gaps, tricky spots |

## Transcript format

```json
{ "meetingName": "First appointment - heat pump and PV",
  "segments": [ { "timeSeconds": 3.2, "speaker": "Speaker 1", "text": "..." } ] }
```

- Speakers are **unnamed** ("Speaker 1" .. "Speaker 4"); roles must be inferred.
- Refer to segments by **0-based index** in the array plus `timeSeconds`.
- Meeting names: transcript-1 heat pump and PV; transcript-2 PV, battery and heat pump (4 speakers); transcript-3 replacing oil heating with a heat pump.

## Checklist structure (example)

- Tree: Checklist -> Block -> Segment -> Item; Checkbox, Radio and Image items have `parts` with their own ids.
- Item counts: Radio 20, Freetext 16, Image 16, Title 12, Signature 7, Checkbox 3, Description 2.
- Blocks: `PV`, `Heat pump`, and **two blocks with the same name** "Step 1 - Grid operator registration" (one PV system, one Heat pump). Always key by id, never by name.
- The example has **no `conditionalAction`**, but the types support show/hide conditions on blocks, segments and items. Our code must handle them anyway (stretch goal "any checklist"; test with a generated checklist that has conditions).
- Required logic differs by type: Radio and Freetext have `required` on the item; Checkbox and Image have `required` per part.
- Some descriptions contain HTML/Markdown such as `<mark>`; strip for prompts, keep for display.
- The `§` character in "§ 14a EnWG" is UTF-8; always read files with `encoding="utf-8"`.
- `Both` as `allowedAttachmentType` means images and PDFs (legacy).

## Traps found while reading the data

1. **Photo file names do not describe content.** CONTEXT.md says they do, but all files are `Gemini_Generated_Image_<random>.jpeg`. Classification must come from the pixels. For tests we keep our own labels in `data/catalog/photos.json`.
2. **48 photos**, not "~40" as CONTEXT.md says.
3. **No answer key exists.** Photos and transcripts are not from the same visits and the checklist is empty. We must build complete test visits ourselves (`docs/EVALUATION.md`).
4. **Duplicate questions across blocks** (meter number, date of birth, §14a module, control box connection, meter 1.8.0 photo, power of attorney, photo quality check appear in both grid operator blocks). Answer them consistently from the same facts.
5. **Two Signature items in "HP: Indoor technical feasibility"**. All signatures stay empty.
6. **Personal data fields** (date of birth, power of attorney with IBAN): only from explicit sources, otherwise `needs_human`.

## Images in prompts

Originals are about 0.6 to 1.2 MB. Downscale (e.g. long side 1024 to 1536 px, JPEG quality 85) before sending to a vision model, and cache by file hash. Keep originals for display.

## Our own data

- `data/testcases/<id>/` — complete test visits with an answer key (see `data/testcases/README.md`).
- `data/generated/` — synthetic photos, transcripts and audio. Media files are gitignored; their generation prompts and specs are committed so anyone can recreate them.

## Highlights from the reviewed catalogs (spot-check before trusting)

Full details: `docs/data/PHOTO_CATALOG.md` and `docs/data/TRANSCRIPT_DIGESTS.md`. Two catalog labels were checked by eye and are correct (asbestos roof `j2dsl7`, old cabinet `hsizg1`).

**Photos** (short ids are the random part of the file name):
- Categories: roof overview 9, open meter cabinet 8, meter reading 4, roof tile close-up 4, heating system 4, heat pump outdoor location 4, heat pump indoor location 3, scaffolding area 3, service connection box 3, solar thermal 2, wall penetration inside 1 and outside 1, hot water heater 1, wallbox 1. The category names are fixed in `contracts/photo_categories.json`.
- Demo-grade red flags: asbestos-suspect corrugated fibre cement roof `j2dsl7`; old meter cabinets `hsizg1`, `1l7ird`, `jjtt1y`; main fuse hidden behind a closed cover `dick59`, `qej4l7`, `rmd9u5`, `z587n9`; narrow passage and outdoor unit under 5 m from neighbour `o3qo1s`; instantaneous heater, no tank `vytndz`; heavy tree shading `2ev91n`.
- Deliberately bad photos: `fyapcn` (finger, blur, flare), `dojgfx` (glare on meter display), `z587n9` (very dark).
- **Slots no provided photo can fill:** heating nameplate (none legible), meter 2.8.0, power of attorney, and service connection box with PV sticker visible. Good "missing" cases.
- The two readable 1.8.0 meter photos show the same reading, so they cannot tell the PV block from the HP block.

**Transcripts:**
- Speaker roles vary: in transcript-2, Speaker 4 is a testimonial video played during the visit, not a person present. In transcript-1 the wife (Speaker 3) only joins late, and the date of birth given is hers because the contract is in her name.
- Many **self-corrections** and **guess vs. measurement** pairs: tile type corrected by the consultant, timeline changes, PV size growing, neighbour distance guessed vs. measured, electricity use corrected.
- **Customer wish vs. consultant proposal** differ (e.g. battery size); the checklist asks for the customer's wish.
- Numbers and meter ids spoken in words; facts about neighbours' houses leak into the talk.
- Each transcript leaves several checklist questions unanswered: these are natural `missing` cases.
