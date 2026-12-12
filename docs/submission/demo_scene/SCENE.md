# Demo scene: the Kraus visit (theatre + screen recording)

A short, fictional site visit for the submission video. Three people act it, one person films and screen-records. The meeting text goes into the copilot as [transcript.json](transcript.json) (Reonic format, generated from the script below, so actors and file say the same words). The photos are 10 catalog photos; a consultant voice memo and one live photo are added after the visit.

Everything is fictional: the Kraus family, Ahornweg 7 in Musterstadt, the company "Sonnenwerk", the THERMOVA boiler. No real names, addresses, faces of non-team members, number plates or meter numbers in any shot.

## What the scene shows

Expected results, from how the pipeline behaves on our test visits. **Confirm every row on the dry run** before you narrate it.

| Challenge point | In the scene | Expected in the app |
|---|---|---|
| Fill choices and free text | Petra: own detached house, 1968, not listed, no PV, battery about 10 kWh, in 4 to 5 months, no other offer, smart energy management yes | Those items filled, each with Petra's quote as evidence |
| Photos into slots | 10 photos with meaningless names | Heating, indoor unit spot, both core-hole crosses, meter cabinet, connection box, outdoor spot, roof tiles, garage roof, scaffolding |
| Evidence | Jonas: "Honestly, this cabinet has to be replaced." | Meter cabinet replacement = Yes, with that quote and the cabinet photo |
| Overlooked issue (photo) | Garage roof photo; **nobody says asbestos** | High · Safety: possible asbestos roof (not confirmed) on the garage photo |
| Overlooked issue (photo + talk) | Old cabinet: screw fuses, wooden board | High · Overlooked: meter cabinet replacement likely |
| Missing information | "I can't see the main fuse rating." | Medium · Missing: main fuse rating unknown |
| Missing photo | Jonas announces the nameplate photo; it is **not uploaded** | Follow-up: "A photo of the heating nameplate was announced but is not in the upload: could you add it?" |
| Photo vs conversation | Petra: "Frankfurt pan tiles, I think." The close-up shows clay beaver tails | Medium · Conflict on Tile type, both sides with evidence |
| Measurement rule | "I measured it with the laser: six metres" | Medium · Overlooked: outdoor unit close to neighbours, about 6 m, noise limits |
| Refine: correct a field | Planner clicks "Beaver tail" on Tile type | Roof settled, conflict flag gone, the change is listed under "Changes" |
| Refine: add a photo | Planner photographs the printed nameplate prop | The missing-photo question closes |
| Voice note (stretch goal) | Jonas's memo after the visit: roof pitch 42 degrees | Roof pitch filled from the memo, with the memo quote |

Roof pitch and PV size are deliberately not said in the meeting: the pitch comes from the memo, the PV size stays a gap with a follow-up question.

## Cast and crew (4 people)

| Role | Speaker in transcript.json | Does |
|---|---|---|
| Jonas, energy consultant | Speaker 2 | Asks, measures, announces every photo with the phone held up |
| Petra Kraus, homeowner | Speaker 1 | Opens the door; gives every wish and answer about the house |
| Max Kraus, her husband | Speaker 3 | Heating, the stakes in the garden, the garage question |
| Camera and screen | none | Films the scene (phone, landscape), then screen-records the app |

Speak the lines **exactly** as written. Small slips are fine on camera, but do not change facts or numbers: the copilot reads transcript.json, not the audio.

## Props and locations

- A door (scene 1), a table, any basement or storage room (scenes 2 and 3), a cupboard door for the "meter cabinet", a patch of lawn or a fence (scene 4), any window (scene 5).
- Pencil: draw a small cross on paper taped to a wall (scene 2). Chalk or white tape: a cross outside (scene 4). Two sticks as "stakes".
- A laser measure, or a tape measure.
- The nameplate prop: print [nameplate_prop.html](nameplate_prop.html) in colour (browser, Print, A4) and glue it to cardboard. It reads THERMOVA, 24 kW, 2004, matching the dialogue.
- A phone for Jonas: he holds it up for each photo. The uploaded photos are the catalog photos below, not what the phone sees; say so if asked ("the photos stand in for the house").

## Photos to upload (in this order, from `data/raw/images/`)

| # | When Jonas says | File | Shows |
|---|---|---|---|
| 1 | "a photo of the boiler and the tank" | `Gemini_Generated_Image_xue694xue694xue6.jpeg` | Wall-hung gas boiler, storage cylinder |
| - | "a photo of the nameplate too" | **not uploaded** (the gap; the prop is photographed live at the end) | |
| 2 | "the place for the indoor unit" | `Gemini_Generated_Image_3pcwxa3pcwxa3pcw.jpeg` | Basement room next to the boiler |
| 3 | "the pencil cross" | `Gemini_Generated_Image_ts3bdcts3bdcts3b.jpeg` | Pencil cross on an inside wall |
| 4 | "the open meter cabinet" | `Gemini_Generated_Image_1l7ird1l7ird1l7i.jpeg` | Old cabinet, wooden board, Ferraris meter, screw fuses |
| 5 | "the closed connection box" | `Gemini_Generated_Image_z587n9z587n9z587.jpeg` | Dark, closed service connection box |
| 6 | "the spot for the outdoor unit" | `Gemini_Generated_Image_qodve7qodve7qodv.jpeg` | Lawn by a fence, stakes marking a spot |
| 7 | "the chalk cross" | `Gemini_Generated_Image_djus69djus69djus.jpeg` | Chalk cross on an outside wall |
| 8 | "a close-up of the roof tiles" | `Gemini_Generated_Image_qsucfrqsucfrqsuc.jpeg` | Clay beaver-tail tiles (contradicts "Frankfurt pan") |
| 9 | "a picture of the garage roof" | `Gemini_Generated_Image_j2dsl7j2dsl7j2ds.jpeg` | Corrugated fibre-cement garage roof |
| 10 | "the driveway side for the scaffolding" | `Gemini_Generated_Image_boe3nlboe3nlboe3.jpeg` | Side of the house, wide paved path |

These 10 photos are already in the LLM cache, so they cost $0. Copy them into one folder before recording (Git Bash, from the repo root):

```bash
mkdir -p ~/Desktop/kraus && for id in xue694 3pcwxa ts3bdc 1l7ird z587n9 qodve7 djus69 qsucfr j2dsl7 boe3nl; do cp data/raw/images/Gemini_Generated_Image_${id}*.jpeg ~/Desktop/kraus/; done && cp docs/submission/demo_scene/transcript.json ~/Desktop/kraus/
```

Want your own photos instead? Take them of the same subjects (a boiler, a pencil cross, a meter cabinet, a lawn spot, a roof) and keep the dialogue true to what they show. Two catches: every new photo is a paid call (about $0.09), and the flags in the table above need an old cabinet, a beaver-tail roof that contradicts "Frankfurt pan", and a fibre-cement roof. Without them, those flags will not appear.

## The script (about 4:30 with walking; act it in one take per scene)

**Scene 1 - front door and kitchen table**

| Time | Who | Line | Stage direction |
|---|---|---|---|
| 0:02 | Petra Kraus | Hello, you must be from Sonnenwerk. Come in, please. | *Petra opens the door.* |
| 0:06 | Jonas | Good afternoon, Mrs. Kraus. I'm Jonas, your energy consultant. Thank you for having me. | |
| 0:12 | Petra Kraus | This is my husband Max. We want solar panels and a heat pump. The gas bill is just too high. | |
| 0:21 | Jonas | Understood. Is this a single-family house, and do you own it? | |
| 0:26 | Petra Kraus | Yes, it's our own house. A detached single-family house, built in 1968. | |
| 0:31 | Jonas | Is the building listed? | |
| 0:34 | Petra Kraus | No, it's not a listed building. | |
| 0:37 | Jonas | Do you already have solar panels or solar thermal on the roof? | |
| 0:43 | Petra Kraus | No, nothing yet. | |
| 0:45 | Petra Kraus | And we would like a battery, about ten kilowatt hours. | |
| 0:49 | Jonas | When should the system be installed? | |
| 0:53 | Petra Kraus | Before next winter. So in about four to five months. | |
| 0:57 | Jonas | Do you already have an offer from another company? | |
| 1:02 | Petra Kraus | No, you're the first company we asked. | |
| 1:05 | Jonas | Would you like smart energy management, so the heat pump runs on your own solar power? | |
| 1:12 | Petra Kraus | Yes, we would like that. | |

**Scene 2 - basement: heating**

| Time | Who | Line | Stage direction |
|---|---|---|---|
| 1:27 | Max Kraus | Here is the heating. It's a gas boiler from 2004. | *Max leads the way. Jonas holds up his phone for every photo he announces.* |
| 1:32 | Max Kraus | The hot water comes from the tank next to it. | |
| 1:37 | Jonas | Let me take a photo of the boiler and the tank. | *Phone up: photo 1.* |
| 1:42 | Jonas | The nameplate says twenty-four kilowatts. I'll take a photo of the nameplate too. | *Phone up at the nameplate prop. This photo is deliberately NOT uploaded.* |
| 1:48 | Jonas | The indoor unit of the heat pump can go right here, next to the boiler. I'll take a photo of the place for the indoor unit. | *Photo 2.* |
| 1:59 | Jonas | The core hole goes through this wall, where I drew the pencil cross. I'll take a photo of the pencil cross. | *Photo 3.* |

**Scene 3 - basement: meter cabinet**

| Time | Who | Line | Stage direction |
|---|---|---|---|
| 2:20 | Petra Kraus | The meter cabinet is here in the basement, behind this door. | |
| 2:25 | Jonas | Oh. Screw fuses, an old Ferraris meter, everything on a wooden board. Honestly, this cabinet has to be replaced. | *Jonas opens the cabinet door (prop: any cupboard door).* |
| 2:33 | Jonas | I'll photograph the open meter cabinet. | *Photo 4.* |
| 2:36 | Jonas | And the house connection box is sealed, and it's too dark down here. I can't see the main fuse rating. I'll take a picture of the closed connection box. | *Photo 5.* |

**Scene 4 - garden**

| Time | Who | Line | Stage direction |
|---|---|---|---|
| 3:00 | Jonas | Where would you like the outdoor unit? | |
| 3:04 | Max Kraus | Here on the lawn, by the fence. I put stakes where it could go. | |
| 3:10 | Jonas | I measured it with the laser: six metres to the neighbours' house. I'll take a photo of the spot for the outdoor unit. | *Jonas points a laser measure (or a tape) at the neighbour's wall. Photo 6.* |
| 3:20 | Jonas | The core hole comes out here, at the chalk cross. I'll take a photo of the chalk cross. | *Photo 7.* |

**Scene 5 - attic window and driveway**

| Time | Who | Line | Stage direction |
|---|---|---|---|
| 3:40 | Jonas | What kind of roof tiles do you have? | |
| 3:44 | Petra Kraus | Frankfurt pan tiles, I think. The roofer said so years ago. | *Petra is unsure. The photo will show clay beaver tails: this is the planted conflict.* |
| 3:49 | Jonas | I'll take a close-up of the roof tiles from the attic window. | *Photo 8.* |
| 3:54 | Max Kraus | The garage is from 1975. Could panels go there too? | |
| 3:59 | Jonas | Let's plan the main roof first. I'll take a picture of the garage roof as well. | *Photo 9. Nobody says asbestos: the copilot should find it on the photo.* |
| 4:06 | Jonas | Can the scaffolding go up here on the driveway side? | |
| 4:11 | Petra Kraus | Yes, the driveway is free, the scaffold can go there. | |
| 4:15 | Jonas | I'll take a photo of the driveway side for the scaffolding. | *Photo 10.* |
| 4:21 | Jonas | That's everything for today. I'll send you the offer and the power of attorney form by email. | |
| 4:28 | Petra Kraus | Thank you, see you soon. | |

## After the visit: Jonas's voice memo (about 15 s)

Record it with the phone's voice recorder app (saves an .m4a you can reuse), outside, alone:

> Voice note for the Kraus visit, Ahornweg 7. I measured the roof pitch with the inclinometer app: forty-two degrees. The main roof faces south. That's all from me.

## Running it in the app (screen recording)

**Cost first.** Only the transcript, the memo and the live nameplate photo are new to the copilot. Estimate: about $1 to 3 for the first run, all of it once. This machine has about $4 left under its $22 guard (`COPILOT_MACHINE_BUDGET_USD`). **Get the project owner's OK before the first run.**

1. Start the API **with a cap** for the first (paid) run. Spending is open by default since 12 Dec, so set it explicitly:
   `cd backend && COPILOT_API_MAX_USD=3 uv run uvicorn copilot.api:app --host 127.0.0.1 --port 8000`
   Then the frontend: `cd frontend && npm start`, and open http://localhost:3000.
2. Board → **New visit**. Name "Kraus residence", address "Ahornweg 7, Musterstadt". Drop the 10 photos and `transcript.json`. Press **Send to the copilot**.
3. When it is done, walk the table above: checklist, the meter cabinet quote, **Flags**.
4. Voice memo: on the visit page, **Add to this visit** → **Voice note** (Record or choose audio) → choose the memo .m4a.
5. Refine 1: Checklist → Roof → **Tile type** (Conflicting) → click **Beaver tail**. Show "Changes".
6. Refine 2: **Add to this visit** → **Take photo** → photograph the nameplate prop. Save the photo too: use the same file in any later take.
7. Note every row of "What the scene shows" that did not appear. Cut it from the narration; do not stage it.

**Later takes cost $0.** Restart the API with `COPILOT_API_MAX_USD=0`, delete the Kraus visit (card menu → Delete) and create it again with the **same files** (the same photos, transcript.json, memo .m4a and the saved nameplate photo). Same bytes, same model answers, all from the cache. A new recording or a new camera shot is new bytes and is refused at 0.

## Fitting it into the 5:00 video

Replace step 1 (Brandl, 0:20 to 1:00 in [DEMO_VIDEO_SCRIPT.md](../DEMO_VIDEO_SCRIPT.md)) and, if the dry run confirms the flags, step 3:

- 0:20 to 0:45, theatre cuts (about 5 s each): the door; "I'll take a photo of the nameplate too"; "Honestly, this cabinet has to be replaced"; "Frankfurt pan tiles, I think"; Jonas pointing the laser.
- 0:45 to 1:05, screen: New visit with the 10 meaningless file names and transcript.json → Send → the checklist fills.
- Step 3, screen: the Flags list (asbestos found on a photo nobody talked about, old cabinet, main fuse unknown, 6 m to the neighbours, the missing nameplate photo), then the two fixes: Beaver tail, and the live nameplate photo closing its question.
- Keep Becker for step 2 (evidence) and step 4 (the eval) unless the Kraus run gives equally clean evidence clicks.

Say once, plainly: "The meeting is acted; the copilot reads its transcript. The photos are from our catalog." It is a theatre scene, and the jury should know what is real.
