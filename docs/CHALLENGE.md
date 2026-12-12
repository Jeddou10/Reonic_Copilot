# The challenge — everything in one place

Consolidated from the organizer material in `docs/reference/` (CONTEXT.md, brief, one-pager, kickoff deck). If anything here disagrees with those files, they win.

## 1. Who and why

- **Reonic** is "the AI operating system for installers" of solar PV, batteries, heat pumps and wallboxes: CRM, quotes, 3D planning, installation management, invoicing, plus AI agents. About 4,000 installer companies, 10k+ users, 10+ markets. Their pitch: today only about 30% of an installer's day is the actual job; the rest is back office.
- **The bottleneck of the energy transition is installer capacity, not demand.** Every hour of paperwork or every second site visit is an hour not spent installing.
- **Missed details are expensive.** An outdated meter cabinet or an asbestos roof found on installation day means extra cost, delays and an unhappy customer.
- **Expert knowledge doesn't scale.** Experienced consultants know what to photograph; new ones don't.
- Reonic's product principle from the kickoff: understand the customer inside out, make it as easy as possible, **be voice-based**.

## 2. The people

| Role | Who | What they need from us |
|---|---|---|
| Consultant | Visits the home, sales rep or technician | Less typing after the visit, a reminder of what's missing while still on site |
| Planner | Designs the system in the office | Trustworthy answers with evidence, clear flags, no surprises |
| Homeowner | End customer | Not being asked the same things twice; quick follow-ups for gaps |
| Installer company | Reonic's customer, pays | Time saved per visit, fewer second visits, fewer installation-day surprises |

## 3. The task

**Input per site visit:** unsorted photos (any angle, any quality), a meeting transcript and/or an on-site voice note, and the checklist to fill.

**Output:** the filled checklist. For every item: value (option(s), text or assigned photos), status (`filled`, `missing`, `conflict`, `needs_human`), evidence (photo file or transcript segment), confidence (recommended). Plus a short list of flags for the planner, e.g. "meter cabinet likely needs replacement", "possible asbestos roof".

### Minimum requirements
1. Fill out the example checklist from photos and a transcript: choice fields, free text, and photos sorted into the right image slots. **Signatures stay empty.**
2. Show the evidence for every answer.
3. Flag gaps and conflicts: missing photos, missing information, photo vs. conversation disagreements, easily overlooked issues (outdated meter cabinet, asbestos).
4. Let the user refine: correct a field or add a photo, and the checklist updates.

### Stretch goals
- Photo quality check: blur, reflections, fingers in the frame, darkness. The checklist even has an item for this.
- Voice notes on site with speech-to-text (turn the transcripts into audio with TTS or record our own).
- More sources such as emails with the homeowner (generate our own; none provided).
- Ask the homeowner for what's missing (message or call).
- Any checklist: work for other checklists built from the same blocks, not just the example.

## 4. How we are judged

There is **no hidden test set. They judge what they see.**

| Criterion | What they look at |
|---|---|
| **Technical depth** | A thought-through pipeline (separate steps for sorting photos, extracting facts, cross-checking sources, grounding answers in evidence) beats one giant prompt. How we tested it, e.g. with our own generated test cases. |
| **User fit** | Does it work for the consultant and the planner? Can they see where answers come from, correct them, and trust the result? |
| **Business impact** | Clear value: time saved per visit, fewer second visits, fewer surprises on installation day. |
| **Execution and demo** | Works end to end; results are visibly right, e.g. it spots the asbestos roof and the old meter cabinet. |

The organizers state: "Teams that [generate their own test cases] well will stand out."

## 5. The 5-minute demo they want

1. **A visit happens:** photos and a transcript or voice note go in.
2. **The checklist fills itself:** answers with evidence, photos in the right slots.
3. **Gaps and conflicts:** something is missing or contradictory, the system flags it, the user fixes it, the checklist updates.
4. **How you know it works:** your own test cases, edge cases, and where it still fails.

Our video script: `docs/submission/DEMO_VIDEO_SCRIPT.md` (plan and checklist: `docs/DEMO_AND_SUBMISSION.md`).

## 6. Deliverables

1. A working demo that runs end to end, ideally with a short recording as fallback. The deck calls it the **demo video**.
2. Code (GitHub link) with a README: setup, pipeline design, known limitations, and any public images used.
3. A short pitch deck: problem, solution, how we tested it, value for installers.

## 7. Timeline

| When | What |
|---|---|
| Fri 11 Dec | Kickoff, build starts |
| **Sat 12 Dec 23:59** | **Submission** per kickoff deck (demo video). CONTEXT.md says Sunday 13 Dec; confirm with Reonic on site |
| Sun 13 Dec | Finalist pitches in the afternoon; track winner picked with the jury |

## 8. Rules

- Use the provided data only for this hackathon.
- Any approach is fine: own models, APIs, open-source tools.
- Don't over-invest in infrastructure. A simple solution that runs beats a complex one that doesn't.
- Generating our own photos and transcripts is explicitly encouraged.
- Public images only if allowed; mention them in the README.
- No real personal data (GDPR).
- Stuck on the domain: ask the Reonic experts on site, or message them on the organizer platform.

## 9. Why it's hard — the traps we must beat

| Trap | Why it bites | Our answer |
|---|---|---|
| Messy photos | Dark basements, odd angles, fingers, reflections | Quality triage stage; low-quality photos lower confidence and raise a flag |
| Photo file names are meaningless | CONTEXT.md promises descriptive names, the real files are `Gemini_Generated_Image_*.jpeg` | Classification must come from pixels; see `docs/DATA.md` |
| One photo, many slots; one slot, many photos | Slot assignment is many-to-many | Assignment stage with per-slot reasons |
| Unnamed speakers and small talk | Transcripts say "Speaker 1..4" | Speaker-role inference stage; facts carry the speaker role |
| Self-corrections | Homeowners correct themselves later | Fact extraction keeps all mentions; fusion takes the latest, and shows earlier ones |
| Invented evidence | Models paraphrase quotes | Grounding verifier checks quotes verbatim against the segment text |
| Models fill every blank | Brief punishes invention | Explicit `unknown` in every structured output; validator rejects answers without evidence |
| Hidden details | Main fuse behind a closed cover | Status `needs_human` plus a specific follow-up request |
| Photo vs. statement | "Small heater under the sink" vs. a tank in the photo | Cross-check stage creates `conflict` with both sides |
| Corrections ripple | Changing one answer affects flags and conditional items | Item dependency graph, recompute only what changed |
| No answer key | Example checklist is an empty template, photos and transcripts are unlinked | Build our own test visits with expected answers: `docs/EVALUATION.md` |
| Crowded track | Many teams will pick Reonic | Win on visible correctness, evidence UX, and honest measured evaluation |
