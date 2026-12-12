# Sending pipeline results to the VisitLens page

The page draws everything (overview cards, detail panels, header counts, 3D hotspots) from one
set of checklist fields. The pipeline changes those fields by sending **updates**: small JSON
messages, one per pipeline step. The page applies each update the moment it arrives.

## Try it in two minutes

```sh
node server.mjs                          # serves the visits board on http://localhost:3000
# open http://localhost:3000/visits/becker?live   # the visit page starts empty and listens
node simulate.mjs                        # posts a recorded run, one step every 2.5 s
```

`?live` starts the page empty and fills it from the server. Without `?live`, the page shows
the recorded sample visit, and "Simulate visit" plays the same run inside the page. No server
calls are needed for that.

## Show a pipeline run

`load-run.mjs` turns the pipeline's `filled_checklist.json` (contract:
`contracts/filled_checklist.schema.json`) into these updates and posts them:

```sh
npm start                                            # the server
npm run load-run -- ../out/runs/<visit>              # newest run of that visit; or a run folder or a JSON file
# it prints the page to open, e.g. http://localhost:3000/visits/becker?live
```

`--dry-run` prints the updates instead of posting them. Mapping: `run-adapter.js` (statuses
`filled`/`missing`/`conflict`/`needs_human`/`not_applicable` → no status/`Missing`/`Conflicting`/
`Needs review`/`Not applicable`; `alternatives` → `options`; flags and follow-ups go into the
notes of the items they name; signatures are never sent).

## Endpoints

| Method | Path | What it does |
|---|---|---|
| `POST` | `/api/updates` | Send one update, or a list of them. `Content-Type: application/json`, at most 2 MB. Replies `202 {"accepted": n, "seq": [...]}`. |
| `GET` | `/api/updates` | Every update since the last `reset`, in order. |
| `GET` | `/api/stream` | Server-sent events for the page. A page that connects late is sent the updates it missed. |

The server keeps updates in memory only and listens on `localhost`. Run the pipeline on the
same machine, or put a proxy in front.

`/api/health`, `/api/visits` and `/api/visits/*` are not handled here: `server.mjs` forwards them unchanged to the
copilot API (`VISITLENS_API`, default `http://127.0.0.1:8000`; endpoint table in `backend/src/copilot/api/__init__.py`)
and answers 502 with one sentence when it is not running. The visit page uses them for "Run the copilot", edits and
added photos; these live updates stay for `simulate.mjs`, `load-run.mjs` and `?live`.

## The update

```json
{
  "type": "update",
  "stage": "Photo Inspector",
  "area": "roof",
  "message": "Read the roof photos: tile type and pitch.",
  "fields": [
    { "item": "d9a11fbf", "value": "Frankfurt pan tile", "excerpts": [212] },
    { "item": "1aa2942f", "slot": 0, "value": "Main roof",
      "photo": { "src": "/photos/Gemini_Generated_Image_g965f0g965f0g965.jpeg", "alt": "Cream house with a red tiled roof" },
      "excerpts": [207] },
    { "item": "1aa2942f", "slot": 1, "status": "Missing", "note": "Add a photo of the garage roof." },
    { "item": "faf31360", "status": "Conflicting", "value": "28° by drone",
      "note": "The drone measured 28°. The installer first estimated about 25°.",
      "excerpts": [208, 210],
      "options": [ { "value": "28° by drone", "excerpts": [210] }, { "value": "About 25°", "excerpts": [208] } ] }
  ]
}
```

| Key | Required | Meaning |
|---|---|---|
| `type` | yes | `reset` clears every field (start of a visit). `update` changes the fields listed. `complete` says the pipeline is done: from then on, a required question nobody answered shows as **Missing** instead of "Waiting for data". |
| `stage` | no | The pipeline step that produced it, shown on the page: `Photo Triage`, `Photo Inspector`, `Transcript Analyst`, `Cross-Check`, `Grounding Verifier`, `Flags & Follow-up`, `Refine`, … |
| `message` | no | One sentence for the installer about what happened. |
| `area` | no | Moves the 3D camera there: `roof`, `meter`, `heating` or `fan` (heat pump location). |
| `fields` | for `update` | The fields that changed, as below. |

### A field

Each entry **replaces** that field completely, so send its whole current state, not a diff.

| Key | Meaning |
|---|---|
| `item` | The checklist item id: the full UUID, as in the pipeline's output, or its first 8 characters (`d9a11fbf`). |
| `slot` | Only for photo items with more than one photo part (such as `1aa2942f`, `1c1070c9`): which part, from 0. |
| `value` | The answer. Text, or a list of texts for checkbox items. For Radio items use one of the item's part texts exactly (`"Yes"`, `"10-15 kWp"`). For photos, a short caption. |
| `status` | Leave it out when the answer is verified. Otherwise `Missing`, `Needs review`, `Conflicting` or `Not applicable`. |
| `note` | Why the field needs attention, written for the installer. |
| `photo` | `{ "src": "...", "alt": "..." }`, or just the URL. Must be a URL the browser can load. |
| `excerpts` | Transcript segment numbers (0-based positions in `transcript.segments`) that support the answer. The page shows them as quotes with timestamps. |
| `options` | For `Conflicting`: the candidate values, each with its own `excerpts`. The installer picks one with a single tap. |
| `confidence` | Optional, 0 to 1. Without it the page judges by the evidence: a photo and a quote, or two quotes, count as high. |

Signature items are never filled by the pipeline. The page leaves them for the consultant.

## What the page checks

An update is ignored, with a warning in the browser console, when its `type` is unknown, when
an `item` is not in the checklist, when a photo item with several parts has no valid `slot`,
or when a `status` is not one of the values above. The server itself only checks `type`.

## The Grounding Verifier rule

Send a field without `status` only when its answer is backed by `excerpts` or a `photo`. The
page counts a field without status as filled and verified, so that is the promise the
pipeline makes to the installer.

## Tests

`node test-simulation.mjs` checks the recorded run in `simulation.js`: every update passes the
page checks, and the run ends at exactly the answers in `visit-data.js`. Add your own recorded
runs the same way.
