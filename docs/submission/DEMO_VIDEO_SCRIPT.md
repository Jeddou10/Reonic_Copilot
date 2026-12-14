# Demo video script (about 5:00)

The shooting script for the submission video. It is also the fallback if the live demo fails: play the video.

- Follows the four steps Reonic asked for (`docs/CHALLENGE.md` section 5), with a hook, business impact and a close.
- Two test visits, both fictional: **Brandl** (step 1: a new visit is uploaded, the true asbestos flag) and **Becker** (steps 2 to 4: a bigger checklist, evidence, flags, a planner fix, one false alarm).
- Narration: the lines under **Say**. Word count and timing: see "Timing" at the end.
- Every number comes from `docs/submission/eval_report.md` (main d542e24, cache only, $0) or from the cache-fill cost lines in `docs/STATUS.md`.
- Screenshots of every screen are in `docs/submission/img/` (named in brackets below), in case a shot has to be replaced by a still.

## Before recording

1. Terminal 1, the API (cache only, $0):
   `cd backend && uv run uvicorn copilot.api:app --host 127.0.0.1 --port 8000`
2. Terminal 2, the frontend:
   `cd frontend && npm start`, then open **http://localhost:3000** (use `localhost`, not `127.0.0.1`: the server listens on IPv6 localhost).
   Other ports if 3000 or 8000 are taken: `VISITLENS_PORT=3210 VISITLENS_API=http://127.0.0.1:8010 node server.mjs` (start the API with `--port 8010`).
3. Spending stays off: `COPILOT_API_MAX_USD` is 0 (the default), so every run replays from the LLM cache. Never type a budget into the UI.
4. "Run the copilot" took 5 to 29 s in the UI (OneDrive disk). Run Becker once before recording, or cut the wait in the edit.
5. Warm up: open **http://localhost:3000/api/health** once (the first call after a cold start once took 22 s), then on the board open **New visit** and check the button reads **Send to the copilot** (that means the page sees the API). Close the dialog.
6. A reload mid-demo is safe: progress, "Changes" and flags come back from the API. Still, show "Changes" right after the tile fix; it keeps the take short.
7. Have the 5 Brandl files ready in one folder: the photos listed in `data/testcases/s-002-brandl-farmhouse-pv-wallbox/visit.json` (`Gemini_Generated_Image_qonin4qonin4qoni.jpeg`, `..._n3dyrxn3dyrxn3dy.jpeg`, `..._j2dsl7j2dsl7j2ds.jpeg`, `..._qej4l7qej4l7qej4.jpeg`, `..._r6syotr6syotr6sy.jpeg`) and its `transcript.json`.
8. Do one dry run of the whole click path. Then open the board again, so the recording starts clean.
9. Browser: zoom 110 to 125% so text is readable in the video. Full screen (F11). Close every other tab and the bookmarks bar.
10. Nothing private on screen: no `.env`, no terminal showing keys, no email or chat notifications (turn on Do Not Disturb).
11. Have the deck open in a second tab (slides 6 and 7) for step 4 and the business impact.
12. Record at 1920x1080. Use a quiet room and a headset mic. Talk slower than feels natural.
13. Architecture clip for the edit: `docs/submission/architecture_video/architecture_workflow.mp4` (89 s, 1920x1080, no sound). It shows photos, conversation and voice notes going through every stage. Cut it in during step 4 ("how we know it works"), or play it sped up behind the hook. The narration for each step is on screen.
14. Automated product video: `docs/submission/demo_video/visitlens_demo.mp4` (2:53, laptop, phone, backend, music and effects, recorded sample data) is rebuilt by `demo_video/build.py` and can stand in for, or be cut into, the screen recording. See `demo_video/README.md`.

## The script

### 0:00 - 0:20 · Hook

**On screen:** deck slide 1 (title), then cut to the VisitLens board [01-board].

**Say:**
> An asbestos roof found on installation day stops the job. An old meter cabinet found too late means a second visit. Today the Reonic checklist is filled by hand after every visit, and these details slip through. Our copilot fills it, and shows where every answer comes from.

### 0:20 - 1:00 · Step 1: a visit happens (Brandl)

**On screen:**
- On the board, press **New visit** [08-new-visit-upload]. Type a name and address (fictional, e.g. "Brandl residence", "Hofweg 1, Musterdorf").
- Add the 5 Brandl photos. Hover over two file names (`Gemini_Generated_Image_...`) so the jury sees they mean nothing. Add `transcript.json`.
- Press **Send to the copilot**. The visit page opens and fills. Hold on the status line: "Complete: 26 model calls, 26 from the cache, new spend $0.00. 10 issues to resolve."
- Click **Flags** in the top navigation [09-brandl-asbestos-flags]. Point at the High Safety flag: "Possible asbestos roof (corrugated fibre cement) (not confirmed: ...) Do not drill or walk on it before an assessment.", with the roof photos.

**Say:**
> This is one of our test visits: a farmhouse from 1894. The family wants PV, a battery and a wallbox. The consultant uploads what they have: five photos in any order, with meaningless file names, and the meeting transcript. Nobody sorts anything. The transcript only says Speaker 1 and Speaker 2, so the copilot works out who is who. It replays from our cache, so it costs nothing. And the first flag: possible asbestos roof. The old stable really has a fibre cement roof.

### 1:00 - 1:55 · Step 2: the checklist fills itself (Becker)

**On screen:**
- Back to the board. Open **Becker residence**, press **Run the copilot**. Status: "Complete: 53 model calls, 53 from the cache, new spend $0.00. 18 issues to resolve". Progress: **27 of 45 answered · 18 to resolve** [02-checklist-filled].
- **Evidence click 1, a transcript quote.** Meter cabinet card → **See all details** → row **Meter cabinet replacement** = **Yes**. Point at the quote "Honestly, this whole cabinet has to go…" (Installer 13:12) [03-evidence-quote]. Click the quote: the conversation opens with that line highlighted [03b-evidence-quote-transcript]. Hold 3 seconds, close it.
- **Evidence click 2, photos in their slots.** Same panel, scroll to **Photos (4)**. The captions are the slots: Photos of the meter cabinet, Meter cabinet replacement, Photo of meter 1.8.0, Photo of the service connection box [04-evidence-photo]. Hold 3 seconds.
- Scroll to **Signatures**: "Consultant's signature · Not signed".

**Say:**
> Now a bigger visit: the Becker house, PV and a heat pump. Twenty-seven of forty-five items are answered from the visit alone. Every item gets a status; every answer shows its evidence. Take the meter cabinet. Replacement: yes. Why? Here is the consultant's own sentence: "Honestly, this whole cabinet has to go." Click it, and the conversation opens at that line. Our code checks every quote word for word against the transcript. A quote that does not match is thrown out. Now the photos. The copilot sorted them into their slots from the pixels alone. And the signatures stay empty. Always.

### 1:55 - 3:15 · Step 3: gaps and conflicts, and the planner fixes one (Becker)

**On screen:**
- Click **Flags** in the top navigation: "10 flags (2 high, 5 medium, 3 low) · 15 follow-up questions" [05-flags].
- Point at **High · Overlooked**: "Meter cabinet replacement likely: din rail breakers, ferraris meter, screw fuses, wooden board."
- Point at **Medium · Missing**: "Main fuse rating unknown: the service connection box is closed. It decides whether a heat pump or wallbox fits the grid connection."
- Point at **Medium · Conflict** on the tile type: Homeowner 19:29 "They're beaver tails, I think" vs. Installer 19:34 "…These are concrete, Frankfurt pan tiles", plus the photos [06b-conflict-flag].
- **The fix.** Click **Checklist**. Roof card → row **Tile type** (Conflicting) [06-conflict] → click **Frankfurt pan tile**. The row says "Frankfurt pan tile · Entered by the installer". The Roof header goes from "1 to resolve" to "All settled". Progress goes from 27/45 · 18 to **28/45 · 17**. The status line says "1 answer changed · 1 flag resolved".
- Roof card → **See all details** → scroll to **Changes**: the old AI draft struck through → Frankfurt pan tile, Installer [07-planner-edit].
- Click **Flags**: 9 flags now (2 high, 4 medium, 3 low) [07b-flags-after-edit].
- No "Add photo" in the video: the photo set has no nameplate photo, and adding an unrelated cached photo (e.g. the oil boiler) creates a new, confusing "heating type: gas vs oil" conflict.

**Say:**
> Now the flags: ten for this visit. High: the meter cabinet likely needs replacement. Screw fuses, a Ferraris meter, a wooden board. That is exactly the surprise you don't want on installation day. Medium: the main fuse rating is unknown, because the box is closed. The copilot does not guess. It asks for a photo. And here is a conflict. The homeowner said beaver tails. The consultant said Frankfurt pan. The photo reading disagrees with both. The copilot does not pick one silently. It shows every side with its evidence. The planner decides: Frankfurt pan tile. The roof is settled, progress moves to twenty-eight, the conflict flag is gone. And the history keeps the old draft and who changed it.

### 3:15 - 4:20 · Step 4: how we know it works, and one failure on screen

**On screen:**
- Still on Becker's **Flags**: point at the High Safety flag "Possible asbestos roof (corrugated fibre cement) (not confirmed …)" [05-flags, still there in 07b-flags-after-edit]. It stays after the tile fix. This is a **false alarm**: a concrete Frankfurt pan close-up was read as fibre cement.
- Switch to deck slide 6. Point at: 0 inventions, 837/837, 277/333 (83%), 3/3, 37/46, then the red "Still fails" line.

**Say:**
> One failure we keep on screen: this asbestos flag on the Becker roof is a false alarm. The model read concrete tiles as fibre cement. The flag says "not confirmed", so a human checks it. How do we know the rest works? We built our own answer keys: eleven test visits of six kinds, including an adversarial visit with bad photos and a recorded voice memo. Five are held out: we never tuned prompts on them, but a few code fixes came from failures we saw there. Zero invented answers in a hundred and eighty items where inventing was possible. All eight hundred thirty-seven evidence pieces check out. Eighty-three percent of items have the right status. All three planted conflicts found, thirty-seven of forty-six flags. Still weak: free text, and a reworded checklist, where only five of twenty-four items come out right.

### 4:20 - 4:45 · Business impact

**On screen:** deck slide 7. Keep the "assumption" badge visible.

**Say:**
> What does this mean for an installer? A new visit costs about one and a half to two dollars in model calls, estimated from our measured cache fills. Our time estimate, for Reonic to confirm: twenty minutes saved per visit, and fewer second visits, because problems like the meter cabinet are flagged before the quote.

### 4:45 - 5:00 · Close

**On screen:** deck slide 8, then back to the filled Becker checklist.

**Say:**
> Next: the copilot on site, voice first. It tells the consultant what is missing before they leave, then asks the homeowner for the rest. Every answer has evidence, and in our tests it invented none. Thank you.

## Timing

| Beat | Time | Words | Talk at 135 wpm |
|---|---|---|---|
| Hook | 0:00 - 0:20 | 48 | 21 s |
| Step 1 (Brandl) | 0:20 - 1:00 | 84 | 37 s |
| Step 2 (Becker evidence) | 1:00 - 1:55 | 101 | 45 s |
| Step 3 (flags, conflict, fix) | 1:55 - 3:15 | 120 | 53 s |
| Step 4 (failure + eval) | 3:15 - 4:20 | 142 | 63 s |
| Business impact | 4:20 - 4:45 | 55 | 24 s |
| Close | 4:45 - 5:00 | 37 | 16 s |
| **Total** | **5:00** | **587** | **4:21 of talk, the rest is clicks and pauses** |

## If asked

- **"Was this live?"** The runs replay from our LLM cache: same photos, same transcript, same model answers, zero cost, seconds. A fresh, uncached visit calls the models for real. That costs about $1.5 to 2 per visit and takes longer. The figure is an estimate from measured cache fills: $3.12 for 35 unique photos (about $0.09 each) and $6.69 for the transcripts (about $0.7 to 1 each). We say this openly.
- **"Which models?"** OpenAI models, all called through one wrapper with a cache, a budget guard and a cost log; names live in configuration, not code. gpt-5.6-luna sorts photos; gpt-5.6-sol reads photo details and the transcripts; gpt-transcribe turns voice notes into text.
- **"Why is there an asbestos flag on Becker?"** A false alarm: a concrete tile close-up was read as fibre cement. The flag says "not confirmed" and asks for an assessment. Flag precision is not scored yet; flag recall is 37 of 46.
- **"Is the held-out set really independent?"** The transcripts are. Some held-out visits reuse development photos, so photo numbers on held-out visits partly repeat development numbers. We never tuned prompts on held-out visits, but a few code fixes came from failures we saw there. The report says so.
- **"How were the answer keys made?"** Written by hand. Two entries that contradicted themselves were fixed later.
- **"Voice notes?"** Yes: a voice note is transcribed with speech-to-text and goes through the same pipeline. Test visit v-001 adds a 38 s consultant memo to a meeting; it gets 24 of 26 statuses right, and the memo's narrower stair and its control-box correction win. At $0 a new recording is uploaded but not transcribed (a paid call).
- **"Other checklists?"** The pipeline reads item ids and options from the checklist JSON at runtime. With reworded titles every item gets a status, but only 5 of 24 are right. That is a known limit.
- **"Where do the numbers come from?"** `docs/submission/eval_report.md`: main d542e24, cache only, $0.
