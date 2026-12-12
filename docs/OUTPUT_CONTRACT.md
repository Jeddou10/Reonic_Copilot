# Output contract (v0)

The machine-readable version is `contracts/filled_checklist.schema.json`. Backend, frontend and eval all depend on it.
**Change both files in the same commit and announce it in `docs/STATUS.md`.**

## Final output: `FilledChecklist`

```json
{
  "visitId": "tc-001",
  "checklistType": "h360Offer",
  "pipelineVersion": "0.1.0",
  "generatedAt": "2026-12-12T10:00:00Z",
  "items": {
    "<item id>": {
      "itemId": "d9a11fbf-48f0-41ce-a06a-4ff3ad12a64b",
      "type": "Radio",
      "status": "filled",
      "value": { "partIds": ["60547455-9b00-432e-81f4-38548958e783"], "labels": ["Frankfurt pan tile"] },
      "confidence": 0.9,
      "evidence": [
        { "type": "photo", "file": "Gemini_Generated_Image_xxx.jpeg", "note": "Close-up of tile, double wave profile" },
        { "type": "transcript", "segments": [112], "time": 812.4, "quote": "the tiles are the usual Frankfurt ones" }
      ],
      "note": null,
      "history": []
    }
  },
  "flags": [
    {
      "id": "flag-1",
      "level": "high",
      "category": "overlooked",
      "text": "Old meter cabinet with screw-in fuses: replacement likely needed.",
      "itemIds": ["9e18fc3f-02f8-4064-bc94-9179ee9393de"],
      "evidence": [{ "type": "photo", "file": "Gemini_Generated_Image_yyy.jpeg" }],
      "suggestedAction": "Plan a meter cabinet replacement in the offer; confirm with an electrician."
    }
  ],
  "followUps": [
    { "itemIds": ["2dd18f63-5bfd-474b-81d0-f7a8f4ebc287"], "audience": "homeowner", "question": "Could you send a photo of the closed service connection box with the sticker visible?" }
  ],
  "photos": [ { "file": "...", "category": "roof_tile_closeup", "quality": { "issues": [] }, "slots": ["a21f5534-..."] } ],
  "stats": { "costUsd": 0.42, "durationS": 61.0, "llmCalls": 23 }
}
```

## Value shape per item type

| Item type | `value` |
|---|---|
| `Radio` | `{ "partIds": [one id], "labels": [text] }` |
| `Checkbox` | `{ "partIds": [ids], "labels": [texts] }` |
| `Freetext` | `{ "text": "short answer, Markdown allowed" }` |
| `Image` | `{ "slots": { "<part id>": ["file", ...] } }` |
| `Signature` | always `null`, status `needs_human` |
| `Title`, `Description`, `PlannedLayout`, `Datasheets`, `ComponentList`, `CircuitPlan` | not included |

## Status rules

| Status | When |
|---|---|
| `filled` | Value present, evidence verified, no unresolved disagreement |
| `missing` | No evidence found; for required items this also creates a follow-up |
| `conflict` | Sources disagree; evidence from both sides is listed; `note` explains. When one side is stronger (a photo over a spoken guess), `value` holds that side as a **suggestion** and `alternatives` holds the other side; when they are equally strong, `value` is `null`. A user correction turns it into `filled` |
| `needs_human` | Can't be decided from data by design: signatures, personal data, hidden details (e.g. fuse behind a cover), low-quality evidence |
| `not_applicable` | Hidden by a `conditionalAction`, or marked not applicable by the user. Also **suggested** when the customer clearly declines or postpones a product ("The PV, I want to wait and see"): every item of that product's sections gets `not_applicable`, `value: null`, the customer's quote as evidence and a `note` asking the planner to confirm. A planner edit overrides it |

## Alternatives (conflicts only)

`alternatives` lists the side that did not win, grouped by source, so the UI can show both sides next to each other: Inside the pipeline, `draft_for_item` gives each alternative as `{topic, entity, source, factIds, value}`; item answering (C4) turns `factIds` into `evidence` and the values into `partIds` before output.

```json
"alternatives": [
  { "source": "talk", "value": ["Instantaneous water heater"], "partIds": ["<part id>"],
    "evidence": [{ "type": "transcript", "segments": [14], "time": 812.4, "quote": "we just have a small heater under the sink" }] }
]
```

## Evidence

| `type` | Fields |
|---|---|
| `photo` | `file`, optional `region` `{x,y,w,h}` in 0..1, `note` |
| `transcript` | `segments` (0-based indices), `time` (seconds of the first segment), `quote` (verbatim substring, verified by code) |
| `voice_note` | `file` (the audio), `segments` (0-based indices into its speech-to-text), `time`, `quote` (verbatim, verified by code) |
| `email` | `file`, `quote` |
| `user` | `author`, `at`, `note` — a manual correction, highest priority |

The C6 voice-note tool writes a sidecar in the existing meeting transcript format: `meetingName` and an ordered
`segments` array with `timeSeconds`, `speaker` and `text`. A short installer memo is one `Consultant` segment at
`timeSeconds: 0`, which means playback from the start of the file, not the precise time of a quoted phrase. Register
the audio and sidecar with `voiceNotes: [{audio, transcript}]` alongside the meeting transcript. Do not renumber
either source or translate the evidence quote.

Generated sidecars may include `detectedLanguages` (language codes reported by the recognizer). This optional
metadata is not a speaker assignment, a per-segment language label, or a fact; missing or older sidecars work unchanged.

## Intermediate shapes

- `run.json.voiceNotes[]` records raw-audio ingest results: `file` (the evidence basename), `audioPath` (local
  absolute input path), `status` (`ready` | `failed` | `skipped`), optional `sidecar` (path relative to the run folder),
  and `reason` on failure or skip. Generated sidecars are Reonic transcript JSON. The original audio is not copied.
- Stage 5 (`transcript_facts`) also reports `partial` when some text requests complete and others fail, or `skipped`
  when no windows can be processed. `transcript_analysis.json`, when attempted, contains `sources`, `rolesMapped`,
  `windows`, `completedWindows`, `facts`, `refused`, `errors`, `roles` (meeting label → role), `recorded` (Fact Store
  IDs), `refusals` (reason → count), and `failures` (`step`, optional `file` and `start` index, `reason`). Facts keep
  the existing transcript or voice-note evidence shape; internal excerpt references are not evidence indices.

- Pipeline run record (`out/runs/<visit>/<time>/run.json`, `copilot.pipeline`): `visitId`, `pipelineVersion`, `mode` (`offline` | `model` | `cascade`), `stages[]` (`stage`, `status` `done` | `not_implemented` | `partial`, `durationS`), `warnings[]`, `answeredItems`, `checklistItems`, `photos {total, good, degraded, unusable, escalated, needsHuman[], modelFailed[]}`, `grounding` (stage 8: `{evidenceChecked, evidenceDropped, statusChanged, valuesRepaired, answersRemoved, flagsRemoved}`), `checklist` (assembly: `{hidden, undecided, segments, segmentsComplete, requiredTasks, requiredDone, segmentProgress[] {block, segment, requiredTasks, done, complete}, hiddenItems {itemId: reason}, undecidedItems {itemId: reason}}`; stage `assembly`), `photoFacts` (null when stage 4 is skipped, else `{inspected, skipped, facts, refused, secondReads, failed[], escalated[] (files that went from low to xhigh), xhigh (photos that used xhigh), unanswerable, usd}`), `crossCheck` (stage 6 `cross_check`, `copilot.fusion.crosscheck`: `{conflicts[] {entity, topic, kind `dispute` | `tie`, explanation, sides (how many different values the claim's facts give, `factIds` and `opposing`, grouped by the topic's compare method: a photo-vs-photo tie of 2 and 3 counts 2)}, openQuestions {target: count} (after the stage; a follow-up is closed once its claim resolves, e.g. by a planner edit), closedTranscriptQuestions}`; transcript questions are closed as consultant follow-ups only when stage 5 read every window; its `stages[]` entry, in run_visit and refine alike, adds `conflicts` (count) and `closedTranscriptQuestions`), `llm {calls, cacheHits, newSpendUsd}`, `contractErrors[]` (the FilledChecklist vs `contracts/filled_checklist.schema.json`, then the Fact Store snapshot (what `fact_store.json` holds) vs `contracts/fact_store.schema.json`, each snapshot error prefixed `fact_store: `; in run_visit and refine alike; empty = both valid). Stage status may also be `skipped`, or `reused` in a refine run. A refine run (stage 10, `copilot.refine`, folder `<time>-refine`) has the same files plus `refine.json` (`summary {edits, rejected, hiddenEdits, storeCorrections, newPhotos, reran[], reused[], changedItems, flagsAdded, flagsRemoved, followUpsBefore, followUpsAfter}`, `applied[] {itemId, status, value, author}`, `rejected[] {itemId, reason}`, `storeCorrections[] {itemId, topic, value, ok, reasons[]}`, `newPhotos[]`, `rejectedPhotos[] {file, reason}`, `hiddenEdits[] {itemId, reason}` (edits on items a condition hides: kept in the item's history), `changedItems[] {itemId, from {status, value}, to {status, value}}`, `flagsAdded[]`, `flagsRemoved[]`), and its run.json adds `refineOf` (the startedAt of the run it refines) and `refine` (that summary). A planner's answer has evidence `{type: user, author, at, note?}` (plus `{type: photo, file}` per photo for Image items), confidence 1 and the replaced answers in `history[] {status, value, evidence, note, replacedAt, alternatives?}` (`alternatives` only when the replaced answer was a conflict: its other sides, so the UI can show what the sources disagreed on after a reload). Next to it: `triage.json`, `slots.json`, `fact_store.json`, `filled_checklist.json`, `transcript_analysis.json` (stage 5, see above), `grounding.json` (stage 8: `summary`, `dropped[] {where, type, reason}`, `changes[] {itemId, from, to, reason}` or `{itemId, fix}`, `removedItems[] {itemId, reason}`, `removedFlags[] {flagId, reason}`: flags that had evidence and lost all of it are removed; a flag that never had evidence, e.g. a `missing` photo, stays), and `inspect.json` (stage 4: `photos[] {file, topics[], recorded[] fact ids, refused[], notDeterminable[] {topic, reason}, secondReads[] {topic, firstRead, secondRead, region, factId?}, error, panelCheck (verdict text or null), steps[] {rung `sol-low` | `sol-xhigh`, model, effort, longSide, cacheHit, usd, originalUsd, error, escalatedBecause} (one per model call of the escalation), usd, cacheHit}`, `skipped[] {file, why}`, `inferred[]` fact ids, `unanswerable[] {question, topic, note}`, `summary`).

- `PhotoAnalysis` (output of photo triage, stage 2): `file`, `sha256`, `category` (primary), `categories` (primary first, then up to two secondary), `description`, `quality {blurScore, brightness, metrics{}, issues[], usable}` where `usable` is `good` | `degraded` | `unusable` and `issues` use the values of `Fact.photoQuality` in `contracts/fact_store.schema.json` (`PhotoIssue` in `fusion/models.py`), `confidence` (`low` | `medium` | `high`), `triagedBy {stage, model, promptVersion, escalations[], needsHuman}` (`escalations`: why the escalation cascade asked a stronger rung; `needsHuman`: no rung was sure, category and quality are only shown). Category ids come from `contracts/photo_categories.json`. Readable values and observations are **not** triage output: they are photo facts (stage 4) written through the Fact Store. In the final output, `photos[]` (`PhotoSummary`) carries `category`, `categories`, `description`, `quality {blurScore, brightness, issues, usable}` and `slots`.
- Slot assignment (stage 3, `copilot.photos.slots`) emits standard `ItemAnswer`s for Image items (`value.slots`, one photo evidence entry per placed file whose `note` is the part title and the reason), `Flag`s (`missing` for an empty required part, `quality` when a part has only degraded photos) and consultant `FollowUp`s. `slots_by_file()` gives each `PhotoSummary.slots`. Its part → categories map is `data/catalog/slot_category_map.json` (generated; `links[]` of `partId`, `itemId`, `categories`, optional `verify` and `note`).
- `ItemTopicLink.onlyIf` (`{topic, equals}`, additive): a conditional item ("If meters are merged: both meter numbers") applies only when that topic's claim equals `equals`. Resolved to another value -> suggested `not_applicable` with the condition's evidence and a `note`; not settled -> never `filled`. `ItemTopicLink.partialFill` (boolean, additive): a catch-all Freetext item ("More information about the hot water") is `filled` from its settled parts while other parts are unsure; without it one `needs_human` part makes the item `needs_human`. Item drafts (`draft_for_item`, not a contract) then carry `unsure` (with `factIds`): the answer may mention such a value only as unconfirmed ("160 L, not confirmed") in `value.text` and `note`, must cite its facts in `evidence` like any other value, and adds a follow-up asking to confirm it; never as a settled fact.
- `Fact`, `Claim`, `OpenQuestion`, `Entity`, `SpeakerRole`, `ItemTopicLink`: defined in `contracts/fact_store.schema.json` and mirrored by `backend/src/copilot/fusion/models.py` (a parity test keeps them equal). Extractors hand a `FactIn` to `FactStore.record_fact`; the store sets id, status and verification. Planner edits use `FactStore.record_user_correction`. Fact evidence of type `ocr` is rendered as `photo` evidence in the FilledChecklist.
- `ItemAnswer`: one entry of `items` above.
- Item answering (stage 7, `copilot.answering`) adds Radio, Checkbox and Freetext `ItemAnswer`s and its follow-ups (one per "not confirmed" part); its run.json stage entry `item_answering` carries `answered`, a count per status, `leftOut` (items with no topic link, or whose sources this run did not analyse) and `slotsNotApplicable` (required photo slots the slot re-check made `not_applicable`: the slot's category names a presence topic, `presenceTopic` in `contracts/photo_categories.json`, and someone said there is no such system, (a) the planner or a clear statement (talk fact `stated`/`measured`/`observed`) says False, (b) every claim of the topic on every entity is resolved False, undisputed and with nothing in `opposing`, and (c) no talk fact on the topic waits for its speaker; the Image answer's evidence is the topic's facts; photos that saw nothing never count). Conflict `alternatives` come from `fusion.items.sides_for` (not a contract: `{source, value, factIds, kinds, role}` with role `suggested` | `alternative` | `tied`).

Fact, claim and open-question shapes are defined in `contracts/fact_store.schema.json`; topic names in `contracts/topics.json`. Topic attribute `absenceIsLocal` (boolean, additive, presence topics only): photos that did not see the system do not dispute a stated one (`docs/FACT_STORE.md` section 5). Design: `docs/FACT_STORE.md`. Keep topics generic, never tied to item ids.
### Post-run House voice notes (D8)

With an existing API result, `POST /api/visits/{id}/voice-notes` accepts one multipart `audio` file and optional `maxUsd` (defaults to 0). The byte digest identifies the note within that visit, so duplicate sends return the same note. `GET /api/visits/{id}/voice-notes` lists the notes; `GET .../voice-notes/{noteId}` polls one note; `POST .../voice-notes/{noteId}/retry` accepts `{maxUsd}` to retry a failed or unanalysed note. `GET .../voice-notes/{noteId}/audio` downloads that visit's registered recording. No filesystem paths are exposed by the note routes.

The status is `queued`, `transcribing`, `analysing`, `applied`, `not_analysed`, or `failed`. The response includes `visitId`, `noteId`, `file`, `createdAt`, `durationS`, `reason`, `newSpendUsd`, and, when applied, `resultRevision` and `delta` (`changedItemIds`, `addedFlagIds`, `removedFlagIds`). `GET /result` also provides `resultRevision`. An unanalysed note never changes the result. An applied note can have zero changes. The existing `voice_note` evidence format is unchanged; times are approximate and indices refer only to that file.

The House assistant also reads `GET .../voice-notes/{noteId}/transcript` for the server STT sidecar (`404` until available; `Cache-Control: private, no-store`). Note status exposes `hasTranscript`, even if fact extraction is still pending or refused. `/api/health.voiceNotes` advertises an effective `maxUsd` and an `analysisUnavailable` explanation when new paid analysis is unavailable. `COPILOT_API_VOICE_NOTE_MAX_USD` can explicitly permit only voice-note spending while keeping the rest of the API at $0. **Stop & send** submits the recording immediately, without displaying an audio player. Closing the panel while recording cancels it; hitting the recording limit keeps an unsent note. Sending a note, selecting a file under **Upload & send audio**, or retrying analysis uses the operator's voice-note cap when enabled. On-device live text is preview-only and is never submitted as evidence.

Voice notes are limited to 10 MB (or the lower server file limit), with a default 120-second duration (`COPILOT_VOICE_NOTE_MAX_SECONDS`). The browser sends no `maxUsd`: a note uses the server allowance (`voiceNotes.maxUsd`: `null` = no limit, the default since 12 Dec; a number = the cap from `COPILOT_API_VOICE_NOTE_MAX_USD` / `COPILOT_API_MAX_USD` or the budget guards' headroom; `0` = cached answers only). A request may send `maxUsd` to lower that; `0` means cached answers only. **Take photo** in the assistant opens the camera while a recording keeps running. Applied note replay uses saved transcript and Fact Store inputs, not a model call. The original visit's normal cache-only rebuild still needs its original cache.
`GET /api/visits/{id}/result` includes `noteTranscripts` (`file`, `text`) for the visit's applied voice notes. The House page keeps these available even when no checklist field maps to the information. Transcript text is not a checklist answer. `COPILOT_VOICE_NOTE_STT_MODEL` and `COPILOT_VOICE_NOTE_STT_PRICE_PER_MIN` can override STT for explicitly budgeted post-run notes without changing the initial pipeline's transcription model or the cache-only replay path.

## Visit submissions

`GET /api/input/visits/{page_id}/submissions` returns the chronological feed defined in
`contracts/site_submission.schema.json`. It includes the source channel, original note or private media URL,
transcript, analysis, follow-up, and processing state for each submission. The session cookie also authorizes
the media URL. WhatsApp sender IDs, message IDs and link tokens are internal.

`POST /api/input/session` initializes the site's browser session. `POST /api/input/visits/{page_id}/submissions`
accepts multipart with one `text` or `file` and returns `{id, status: "uploaded"}` once the original is saved.
`POST /api/input/visits/{page_id}/link` issues `{url, expires_at}` for a single-use WhatsApp link.
Intake analysis is displayed in the feed and does not create checklist answers.

**Email (D9).** The server reads a mailbox over IMAP (read-only) and stores each new email once, by Message-ID,
as submissions with `channel: "email"`: the subject and body as one `text` submission, then one per photo, audio
or `.txt` attachment. Email submissions have no browser session: every session sees them on their visit's page.
An email goes to a visit only when exactly one visit's family name or street appears in it. By default any other
email is ignored: not stored and never sent to a model, so a normal inbox can be read. With
`EMAIL_REVIEW_UNMATCHED=true`, the text model may name a visit with quotes that code finds in the email and that
name that visit; otherwise the email waits for a person. `EMAIL_SUBJECT_FILTER` (for example `Reonic inquiry`)
limits all of this to emails whose subject contains that text; Gmail filters, so other emails are never downloaded:

- `POST /api/input/visits/{page_id}/profile` with `{name, address}` tells the server a visit exists (the website
  sends it for every visit it lists) and returns `204`. Matching only knows visits sent this way.
- `GET /api/input/email/unassigned` returns `{enabled, emails: [{id, sender, subject, received_at, reason, parts:
  [{type, text, filename}]}]}`, newest first. `reason` says why the email was not matched.
- `POST /api/input/email/{id}/assign` with `{page}` moves every part of that email to the visit and returns
  `{moved, page}`; `404` when it is no longer waiting.
