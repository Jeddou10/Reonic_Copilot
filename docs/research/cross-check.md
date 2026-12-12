# Research: stage 6, Cross-Check (photo vs. talk)

Skill: `seek-for-best`. Date: Sat 12 Dec 2026, about 12:15 to 13:30. Research only: nothing here is implemented.
Spike scripts lived in the session scratchpad (not in the repo). They used code only: no model calls, $0.

## 1. Target

**One sentence.** After photo facts (stage 4) and transcript facts (stage 5) are in the Fact Store, Cross-Check
resolves every entity and topic into **fused claims**. It lists every photo-vs-talk **conflict with both sides**
(values, fact ids, evidence, which side is preselected and why), closes or routes the open questions, and hands this
to the Item Answerer (stage 7). It also writes `cross_check.json`.

- Pipeline place: `docs/ARCHITECTURE.md` stage 6 ("fusion & cross-check"), between `transcript_facts` and
  `item_answering` in `run_visit` (`backend/src/copilot/pipeline.py`).
- Tasks: C3 (resolver; done, owner of the Fact Store), C4 (Item Answerer, sibling agent), C5 (flag rules, done), A4b
  (draft PR #59, evidence graph). The new stage has no row yet; proposed id **C3c** (see section 9).
- Contracts touched: `contracts/topics.json` (one optional, additive topic attribute in step 2). No change to
  `filled_checklist.schema.json`: its `alternatives` already carry the other side of a conflict.

**Success criteria**

| Criterion | Target | How to check |
|---|---|---|
| Conflicts expected by the keys (p-001 tile, s-002 tile) | item status `conflict`, both sides as evidence | `eval/run_eval.py` conflict recall 2/2 once C4 answers items |
| No false conflict from evidence that agrees | c-001 and x-001 "distance to neighbours" `filled` (measured 3.60 m beats the guess) | unit test + eval |
| Photo vs talk on a topic no item asks (c-001, p-002: 2 collectors seen, 3 said) | flag that names both sides | eval flag keyword "collector" |
| "Not on this photo" is not "does not exist" (c-003, p-003: balcony PV kit) | `pv_existing` filled Yes, the photos listed as not showing it | unit test + eval |
| Invention | stays 0 | eval |
| Cost and latency | $0, code only, < 50 ms per visit | run.json stage timing |
| Offline | yes | `--mode offline` run writes `cross_check.json` |

Constraints: about 2-3 hours of agent work before the 20:00 feature freeze. The shared budget is spent on photos
already. Windows, CPU. Trust rules 1, 3, 6 and 7 of `AGENTS.md`.

## 2. What already exists (the real gap)

Most of stage 6 already exists as the Fact Store (`backend/src/copilot/fusion/`):

| Piece | Where | State |
|---|---|---|
| Compare methods, precedence, correction chains, clusters, `crossSourceDisagreement`, ties -> `conflict`, multi-valued union with "sources share no value" | `fusion/resolve.py`, `fusion/compare.py` | done, well tested |
| Open questions with targets inspector / transcript / consultant / planner, round cap 2, escalation to consultant | `fusion/store.py` (`ask`, `answer_question`, `mark_unanswerable`, `_escalate`) | done |
| Item drafts: disputed claim -> `conflict` with `suggested`, `alternatives`; tie -> `conflict` with no suggestion | `fusion/items.py` (`draft_for_item`, `alternatives_for`) | done |
| Generic conflict flag + topic rules | `flags/rules.py` (stage 9) | done, but only for topics an item links |
| Inspector questions a photo said it cannot answer -> consultant | `photos/inspect.py` `close_unanswerable` | done (inside stage 4) |
| Optional `text_judge` hook for `text` topics | `fusion/compare.py` `TextJudge` | hook only, never passed |
| Stage 5 transcript facts (PR #61, merged as 746b0bf) using `LLM.text_json` | `transcript/analyst.py` | merged; **no stage-5 answers in the LLM cache yet** (`cost_log.jsonl` has only triage, inspect, slot_check, panel_check, digit_read) |

**What is missing:**
1. There is no explicit stage 6. `run_visit` never resolves after stage 5. Claims are computed lazily by whoever asks
   first (flag rules). No artefact shows the fused claims and the conflicts, and stage 7 gets no defined input.
2. **Three resolver and flag rules give wrong results on our data.** The spike in section 6 found them.
3. Questions with target `transcript` stay `open` forever after stage 5 has read the whole transcript.

## 3. How it fails on our data (examples)

The spike loaded the cached photo facts of the latest runs and added hand-written transcript facts with the real
verbatim quotes. Results:

| # | Visit | Sources | Today | Key expects | Cause |
|---|---|---|---|---|---|
| F1 | c-001 (also x-001) | consultant **measured** 3.60 m (#169); homeowner **estimated** "Six metres at least, I'd say." (#167); photo `qodve7` estimated 3 m | `crossSourceDisagreement=True` -> item **conflict** | `filled` "< 5 m" | `resolve.py` sets cross-source when *any* source in the winning cluster differs from *any* source in a losing cluster. The photo agrees with the winner, the talk guess loses to talk's own measurement, so it counts as "photo vs talk". **Agreeing evidence creates a conflict.** |
| F2 | c-001, p-002 | photos `7y7qae` and `n1y805`: 2 collectors; homeowner "Three. Flat collectors." (#183) | claim disputed (photo 2 wins), but **no flag** | flag "collector" | `solar_thermal.collector_count` is linked to no checklist item, and `flags.rules.run` drops disputed claims on unlinked topics (`claim.topic not in ctx.in_scope_topics`). The conflict is silent, against AGENTS rule 3. |
| F3 | c-003 (also p-003) | roof photos `7y7qae` and `n1y805`: PV `absent_observed`; Speaker 2 "Jonas has that plug-in thing on his balcony." (#83), Speaker 3 "Right, yes, I forgot about that." (#84) | photo "no PV" outranks the statement -> **conflict, "No" preselected** | `filled` Yes | `absent_observed` ranks as `observed`. A roof photo only shows the roof; the balcony kit is out of frame. Already a documented weak spot (eval/README "One photo of one house face resolves presence topics to False", a-001; c-002 solar thermal). |
| F4 | p-001, c-002 | tile close-up `ud0zlw` read as `corrugated_fibre_cement` + asbestos True (0.85); `6rqpx3` frankfurt_pan (0.45) | photo-vs-photo **tie** -> conflict, no suggestion; also a false high asbestos flag | p-001 conflict (status right, preselection missing); c-002 filled | **Stage 4 misread**, not Cross-Check. The key says `ud0zlw` shows concrete Frankfurt pan tiles. Reported, not planned here. |
| F5 | s-002 | photo beaver_tail; homeowner hedge "Frankfurter Pfannen, I think." (#35) | conflict, beaver_tail preselected, both sides | conflict | **works today** |
| F6 | c-001 hot water | talk "tank, three hundred litres" (#80) + "a small instantaneous heater" (#143); photo `vytndz` read as storage tank | union, both values, filled | filled with both | works (the photo misread is hidden by the union, eval weak spot) |

Other failure modes checked:
- **Hedges and corrections:** handled by the gate, the verifier caps and the correction chains (C2/C3).
- **Spelled numbers, units:** handled by `normalize.py`.
- **Media and other properties:** never eligible.
- **"at least 6", "ten, twelve metres":** in every case on our data the measurement wins by precedence anyway; see the rejection of ranges in section 7.

Cost of an error: a false `conflict` (F1) costs a planner click and erodes trust. A silent conflict (F2) breaks rule 3
in front of the jury. A wrong preselection (F3) suggests a wrong "No". A false `filled` would be worst; none of the
proposed rules can create one, because they only move a value between disputed and settled when sources agree, or
when the only opposition is "not in frame".

## 4. Search: open source and proven approaches

| Candidate | What it does | Reported accuracy (source) | License | Maintained | Windows/CPU | Weight | Fit for us |
|---|---|---|---|---|---|---|---|
| `truthdiscovery` (PyPI) | TruthFinder, Sums, Investment etc.: estimates source trust from many (source, object, value) triples | benchmarks in the library docs; not checked on our data | not checked | last listed 1.0.4 | yes | light | **No.** It needs many objects per source to learn trust. We have 2-4 sources and about 10 overlapping topics per visit, and our trust order is a domain decision (`topics.json` precedence), not something to learn. |
| TruthFinder by hand (Meltwater blog) | Same idea, about 100 lines | none for our domain | n/a | n/a | yes | none | No, same reason |
| Multimodal fact checking (MultiCheck / Factify-2, M3D, question-based LLM checking) | Image-text claim consistency with neural models | dataset-level numbers only (news images); not verified | mixed | research code | GPU mostly | heavy | **No.** Our photo side is already structured facts from stage 4. Comparing two typed values is code. Re-asking a model about an image with the homeowner's claim in the prompt would bias it towards confirmation. |
| Our resolver (`fusion/resolve.py`) | Typed compare + precedence + clusters + questions | 600 passing unit tests; this spike | ours | today | yes | none | **Yes**, with three rule fixes |

Conclusion: the literature's "truth discovery" solves a problem we do not have (unknown source reliability across
many objects). Our sources have a known domain precedence. The gap is three rule bugs and the missing stage wiring,
not a missing algorithm.

## 5. Model-call gate

| Proposed call | Decision | Why |
|---|---|---|
| Text judge (`fs.textjudge`) via `text_json` | **Rejected for the demo; keep the hook** | The photo+talk `text` topics are `scaffolding_note`, `hot_water.note`, `hp_indoor.note`, `hp_outdoor.note` (all multi-valued: unioned, never compared) and `heating.brand_model` (single). No run has a photo brand fact (nameplates are unreadable in c-001/c-002), so the judge would be called **0 times** on our 10 visits. "Vaillant" vs "Vaillant ecoTEC" already agrees by whole-word containment. Cost if wired: about 1 small text call per ambiguous pair, under $0.001 each. It is not worth an untested code path before the freeze. |
| Targeted re-inspection for `inspector` questions | **Rejected** | The open inspector questions left after stage 4 on our runs are `low_quality` on photos that are too dark or blurred (`z587n9`, `qonin4`; the a-001 key wants `needs_human`), or `missing` with **no candidate photo**. Stage 4 already asked every photo of a matching category, with xhigh escalation for degraded photos in required slots. A re-ask repeats a cached question, or adds a biased one. It would flip 0 scored items and risks inventions on a-001. Cost would be about $0.02-0.05 per strong call (inspect calls averaged $0.021: $2.758 for 131). |
| Targeted transcript search for `transcript` questions | **Rejected** (code close instead) | Stage 5 already reads every window with every talk topic (`analyst._topics`). A second pass per question would cost one `text_json` call per question (8 open per visit today) to find what the first pass missed. Recall cannot be measured without a paid stage-5 cache fill. Instead, after a **complete** stage 5, code marks them unanswerable ("stage 5 read the whole transcript") and they escalate to the consultant. |
| LLM "conflict explainer" | Rejected | Template text from the claim's `rule` and the sides is exact and grounded |

**What the "Reasoning" box is:** the dashed "Reasoning" input is the deterministic cross-check reasoning: per conflict, the `rule` (precedence keys of both sides), the code-written `explanation`, and the domain rules from section 7. These are "compare each source's strongest statement" and "a photo shows only its frame". The optional `text_judge` remains the one place a model may plug in later. **Model calls of stage 6: none. Cost: $0 per visit and per eval run.**

## 6. Spike (code only, $0)

Method: `FactStore.load` on the latest cached `fact_store.json` of c-001, c-002, c-003, p-001 and s-002 (photo
facts from stage 4). Context from the visit's real transcript. Hand-written talk facts with verbatim quotes, recorded
through `record_fact` (all passed the gate and verifier). Then `store.claims()`, `ItemTopicMap.draft` for every
linked item, `flags.rules.run`, and a comparison with `expected.json`. The second run monkeypatched the three
candidate rules.

| Item / flag | Today | With A+B+C | Key |
|---|---|---|---|
| c-001 distance `a2aa5384` | conflict (suggested <5) | **filled <5 m** | filled |
| c-001 collector flag | none | **"Sources disagree on the collector count: 2 vs 3."** | keyword "collector" |
| c-003 existing PV `0c08e347` | conflict, "No" preselected | **filled Yes** | filled Yes |
| s-002 tile `d9a11fbf` | conflict, beaver_tail suggested, both sides | unchanged | conflict |
| p-001 tile `d9a11fbf` | conflict (photo tie) | unchanged | conflict |
| c-002 tile | conflict (photo misread F4) | unchanged | filled (stage-4 issue) |
| c-001/c-002/p-001/s-002 PV, hot water, solar thermal | right | unchanged | right |

The full test suite with the patches applied gave 600 passed and 5 failed:
- 1 fails on `main` too (needs `data/raw`).
- 1 was a spike artefact: the patch dropped the `aggregate: min` points rule, and a real implementation keeps it.
- 3 show policy to decide:
  1. `test_recording_pipeline::test_voice_supporting_a_measurement_still_conflicts_with_opposing_meeting_statement`. It encodes F1 (an agreeing voice note turns a settled talk-vs-talk case into a conflict). It must be rewritten under rule A.
  2. `test_photo_panels::test_unclear_panel_photo_is_not_outvoted...` and
  3. `test_flag_rules::test_a_safety_signal_on_one_side...`. Both broke only because the spike applied rule B to every presence topic and to photo-vs-photo cases. The scoped design (B applies only to topics marked `absenceIsLocal` and only when a non-photo source says True) leaves both untouched.

Confidence: high for A and C (pure logic, reproduced on cached facts). Medium for the end-to-end eval effect, because
the real stage-5 output (kinds such as `stated` vs `hedged`, and whether #84 is extracted) is not cached yet.

## 7. Design

| Option | Rung | Expected accuracy (evidence) | Cost/visit | Effort | Determinism | Risks |
|---|---|---|---|---|---|---|
| **1. Code stage + three rule fixes** (chosen) | code | fixes F1, F2, F3 in the spike; F5/F6 unchanged | $0 | about 2.5 h | full | rewrites one C6 test; B touches 2 held-out items |
| 2. Option 1 + text judge + re-inspection + transcript search loop | code + OpenAI | no scored item changes (section 5) | about $0.10-0.40 | +2 h | lower | invention risk on a-001, untested paths at freeze |
| 3. Truth-discovery library | OSS | not applicable to 2-4 sources | $0 | 2 h | yes | learns trust from too little data |

### The three rules

- **A. Compare each source's strongest statement** (`fusion/resolve.py`, single-valued topics). A source is the
  coarse source of `_disagreement_source`: `photo`, `talk`, `voice_note:<file>`, `user`, `document`. For each source,
  take its strongest eligible fact (same sort as the ranking). `crossSourceDisagreement` is True only when some
  source's strongest fact lies in an opposed cluster, and the winner is not a planner edit. The existing
  `aggregate: min` points rule is kept as is.
  Effect: evidence that agrees with the winner can never create a conflict, and a source's weaker statement that lost
  to its own stronger one is not "photo vs talk".
- **B. Absence is local** (topic attribute, additive). The attribute `"absenceIsLocal": true` goes on
  `pv_existing.present`, `solar_thermal.present` and `wallbox_existing.present` in `topics.json`, and the `Topic` model
  loads it. When such a topic has a non-photo fact with value True (`stated`, `measured`, user), the photo
  `absent_observed` facts rank just below `stated:other_present` (key `absent_observed:frame`). They also do not set
  `crossSourceDisagreement` against a True winner. They stay in `opposing`, and the explanation says
  "Not seen on <files>: a photo shows only its frame."
  - Not applied to `roof.asbestos_suspect` (a tile close-up does show the material), and not to photo-only cases, so
    the unclear-panel test stays.
  - A photo that *observes* the system while someone says "no" is still a conflict.
  - In `flags/rules.py` `undocumented_system`, "a photo shows it" must mean a photo fact with value True. Today the
    opposing absent facts suppress the "mentioned but no photo shows it" flag.
- **C. Show disputes on topics no item asks** (`flags/rules.py`, generic conflict loop). A claim with
  `crossSourceDisagreement` (photo vs talk, not photo-vs-photo ties) on a topic no item links is still flagged. It is
  linked to the items that ask about a topic of the **same entity type** (`solar_thermal.collector_count` -> the
  "Solar thermal" item), with both sides as evidence. The same helper gives `Conflict.itemIds` in the report.

Rejected rule ideas:
- **Ranges and lower bounds (`fs.ranges`):** "Six metres at least" and "ten, twelve metres" always lose to a
  measurement on our data. As a lower bound, "at least 2 collectors seen" would *remove* the collector conflict the
  c-001 key wants shown.
- **Active-checklist bands (`fs.bands`):** x-001's distance item uses the same `< 5 m` edge. No case on our data
  changes.
- **Tie-break by number of supporting sources:** it would only change the preselection inside a photo-vs-photo tie
  (c-002), while the status stays `conflict`.
- **A "measured beats photo estimate" exemption:** not needed once A is in, and it hides a real sanity check (p-002).

### Data flow and module

```text
stage 4 photo facts ─┐
stage 5 talk facts ──┼─> [#59 verify_facts, if merged] ─> stage 6 copilot.fusion.crosscheck.run(store, item_map, items,
                     │                                       talk_complete=...)
                     │       1. store.resolve()                       (all claims, A and B inside the resolver)
                     │       2. close `transcript` questions when stage 5 completed every window
                     │       3. collect conflicts: status conflict, or resolved with crossSourceDisagreement,
                     │          or multi-valued with disjoint sources; group facts into sides
                     │       4. item ids per conflict (linked items, else same entity type)
                     └────> CrossCheckReport ─> stage 7 Item Answerer;  cross_check.json;  run.json stage entry
```

- New module: `backend/src/copilot/fusion/crosscheck.py` (code only, no `copilot.llm` import).
- `pipeline.run_visit`: a `cross_check` stage right after `transcript_facts`. `PipelineResult.cross_check` holds the
  report. `_save` writes `cross_check.json`. `refine` reruns `crosscheck.run` before `answer_and_check`, since edits
  add user facts.
- Facts: Cross-Check writes no facts. It only resolves, reads, and closes questions (`mark_unanswerable`).
- Unsure output: a tie gives `suggested: null` and every side `role: "tied"`. A disputed claim gives the stronger side
  as a suggestion and the item stays `conflict` (rule 3). Nothing is ever settled silently.

### PR #59 (draft, A4b evidence graph)

It does not overlap; the two are ordered:
- #59 `verify_facts` rejects physically impossible facts (`reject_fact`) and raises **cross-topic** findings (solar
  thermal absent but collectors counted). It skips disputed claims.
- Cross-Check is **same-topic, cross-source**.
- If #59 lands, call `verify_facts` immediately before `crosscheck.run`, so rejected facts never reach a claim. Its
  findings stay its own flags, and `cross_check.json` does not repeat them.
- #59 is stale against `main`: it indexes the removed `NOT_IMPLEMENTED` entries, so it needs a rebase.

## 8. Interface to stage 7 (Item Answerer)

The Item Answerer receives **the resolved `FactStore`, the `ItemTopicMap`, and a `CrossCheckReport`**:

```python
# backend/src/copilot/fusion/crosscheck.py
@dataclass
class Side:
    value: Any                 # topic value (enum key, number, bool, list for multi), as in the facts
    source: str                # "photo" | "talk" | "user" | "document"  (filled_checklist alternatives.source enum)
    source_detail: str         # "photo" | "talk" | "voice_note:<file>" | ... (_disagreement_source)
    role: str                  # "suggested" | "alternative" | "tied"
    kinds: list[str]           # e.g. ["observed"], ["hedged"]
    rank_key: str              # precedence key of its strongest fact, e.g. "observed", "stated:homeowner"
    fact_ids: list[str]
    evidence: list[dict]       # Evidence dumps of those facts, ocr -> photo (claim_evidence style), no duplicates
    confidence: float          # max fact confidence on this side

@dataclass
class Conflict:
    entity: str                # "solar_thermal:main"
    topic: str                 # "solar_thermal.collector_count"
    kind: str                  # "disputed" (precedence decided, crossSourceDisagreement) | "tie" | "multi_disjoint"
    claim_status: str          # resolved | conflict
    suggested: Any | None      # winner value for "disputed"; None for "tie"; union for "multi_disjoint"
    sides: list[Side]
    rule: str                  # claim.rule, e.g. "number:observed>stated:homeowner"
    explanation: str           # claim.explanation, code-written; ends with "A photo usually beats a spoken guess: confirm." when photo wins
    item_ids: list[str]        # items linking the topic, else items asking about a topic of the same entity type
    question_ids: list[str]    # open questions on this entity+topic

@dataclass
class CrossCheckReport:
    claims: list[Claim]        # store.claims() after the final resolve: the fused facts
    conflicts: list[Conflict]
    questions: list[OpenQuestion]          # still open after stage 6, sorted by target
    closed: list[dict]                     # [{question, topic, entity, note}] closed by stage 6
    talk_complete: bool
    def conflict_for(self, entity: str, topic: str) -> Conflict | None: ...
    def conflicts_for_item(self, item_id: str) -> list[Conflict]: ...
    def dump(self) -> dict: ...            # cross_check.json (camelCase keys of the fields above + "summary")
```

How stage 7 uses it (contract `filled_checklist.schema.json`, `OUTPUT_CONTRACT.md` "Alternatives"):
1. Per item, `draft = item_map.draft(store, item_id)`. The draft already has the status, the `part_ids` of the
   stronger side, `suggested` and `alternatives` (rules A and B are inside the claims).
2. If `draft.status == "conflict"`, take `report.conflicts_for_item(item_id)`:
   - `value.partIds` = `draft.part_ids` when `draft.suggested`, else `null`;
   - `alternatives[]` = the sides with role `alternative` (or every side for `tie`), each as
     `{source, value: labels, partIds (via the link's value map), evidence: side.evidence}`;
   - `evidence` = evidence of the suggested side plus every alternative's evidence (both sides, rule 3);
   - `note` = `conflict.explanation`.
3. Never turn a `conflict` draft into `filled`. Only a planner edit (stage 10, `user` fact) settles it.
4. Do not call `store.resolve()` again; the store is final for this run (refine reruns stage 6 itself).

`cross_check.json` example (abbreviated, c-001 after A+C):

```json
{"summary": {"claims": 31, "conflicts": 1, "disputed": 1, "ties": 0, "openQuestions": {"consultant": 3, "inspector": 1},
             "closed": 8, "talkComplete": true},
 "conflicts": [{"entity": "solar_thermal:main", "topic": "solar_thermal.collector_count", "kind": "disputed",
   "claimStatus": "resolved", "suggested": 2, "rule": "number:observed>stated:homeowner",
   "explanation": "2 from observed wins over 3 (stated:homeowner). A photo usually beats a spoken guess: confirm.",
   "itemIds": ["1de0a7b5-..."],
   "sides": [{"value": 2, "source": "photo", "role": "suggested", "rankKey": "observed", "factIds": ["f_..","f_.."],
              "evidence": [{"type": "photo", "file": "Gemini_Generated_Image_7y7qae....jpeg"}], "confidence": 0.85},
             {"value": 3, "source": "talk", "role": "alternative", "rankKey": "stated:homeowner", "factIds": ["f_.."],
              "evidence": [{"type": "transcript", "segments": [183], "quote": "Three. Flat collectors."}], "confidence": 0.7}]}],
 "questions": [...], "closed": [...]}
```

## 9. Implementation plan (each step = one small PR)

### Step 1: `fix/C3-cross-source-by-strongest` (rule A), about 40 min
- Files: `backend/src/copilot/fusion/resolve.py`, `backend/tests/test_fact_store_rules.py`,
  `backend/tests/test_recording_pipeline.py` (rewrite one test), `docs/FACT_STORE.md` section 5 (one sentence),
  `docs/DECISIONS.md`.
- Tests first:
  1. consultant measured 3.6 + homeowner estimated 6 + photo estimated 3 -> resolved 3.6, `crossSourceDisagreement` False, the draft is `filled`;
  2. photo observed frankfurt_pan vs homeowner hedged beaver_tail -> True (s-002/p-001 pattern);
  3. two photos say 2 vs homeowner stated 3 -> True;
  4. photo 2, talk stated 3, talk hedged 2 -> True (talk's strongest lost);
  5. meeting measured 40 + voice note 40 vs homeowner 30 -> False (replaces the old assertion), and voice note 30 vs meeting measured 40 -> True;
  6. a planner edit never disputed (existing);
  7. the `aggregate: min` points tests are unchanged.
- Done when: `cd backend && uv run pytest -m "not llm"` passes (apart from the data/raw-only test). Test 1 drafts the "distance to neighbours" item as `filled` with the `<5` part.

### Step 2: `fix/C3-absence-is-local` (rule B), about 40 min. **Cut first if short on time**
- Files: `contracts/topics.json` (3 topics), `backend/src/copilot/fusion/topics.py` (`absence_is_local: bool = False`,
  alias `absenceIsLocal`), `backend/src/copilot/fusion/resolve.py`, `backend/src/copilot/flags/rules.py`
  (`undocumented_system`: only photo facts with value True count as "a photo shows it"),
  `backend/tests/test_fact_store_rules.py`, `backend/tests/test_flag_rules.py`, `docs/FACT_STORE.md` section 5,
  `docs/OUTPUT_CONTRACT.md` (topics attribute line), `docs/DECISIONS.md`.
- Tests first:
  1. two roof photos `absent_observed` PV + homeowner stated True -> resolved True, `crossSourceDisagreement` False, the photo facts in `opposing`, explanation names the files;
  2. photo observed PV True vs homeowner stated False -> still disputed;
  3. photo absent + hedged True -> True does not win (hedge stays below), not `filled`;
  4. `roof.asbestos_suspect` (no attribute) unchanged: `test_a_safety_signal...` passes untouched;
  5. photos only (unclear panel) unchanged: `test_unclear_panel_photo...` passes untouched;
  6. `undocumented_system` fires for test 1.
- Done when: the tests pass, and `TopicCatalog` loads the attribute and refuses it on non-presence topics.

### Step 3: `feat/C3c-cross-check-stage` (stage 6 + interface), about 60 min
- Files: new `backend/src/copilot/fusion/crosscheck.py`; `backend/src/copilot/pipeline.py` (stage after
  `transcript_facts`, `PipelineResult.cross_check`, `_save` -> `cross_check.json`, run.json `crossCheck` summary);
  `backend/src/copilot/refine/__init__.py` (rerun `crosscheck.run` before `answer_and_check`); new
  `backend/tests/test_cross_check.py`; `backend/tests/test_pipeline.py`; `docs/OUTPUT_CONTRACT.md` ("Stage 6 output");
  `docs/ARCHITECTURE.md` stage 6 row; `docs/project_map/map.json`.
- Tests first (plain fact lists, no files from data/raw):
  1. photo vs talk dispute -> one `Conflict(kind="disputed")` with a suggested photo side, a talk alternative, fact ids and evidence for both, and item ids from the map;
  2. photo-vs-photo tie -> `kind="tie"`, `suggested=None`, every side `tied`;
  3. multi-valued sources sharing no value -> `multi_disjoint`;
  4. a disputed unlinked topic (collector count, checklist links only `solar_thermal.present`) -> `item_ids` = that item;
  5. `talk_complete=True` closes `transcript` questions (escalated to consultant, reason kept) and records them in `closed`; `talk_complete=False` (stage 5 skipped or partial) leaves them open;
  6. no model client is imported or called (a fake LLM that raises on use);
  7. `dump()` is JSON-serializable with camelCase keys;
  8. an offline `run_visit` on a tiny visit writes `cross_check.json` and a `cross_check` stage entry.
- Done when: the tests pass, and a cache-only run of p-001 (`uv run python -m copilot.pipeline
  ../data/testcases/p-001-becker-tile-uncorrected/visit.json`) writes `cross_check.json` with the `roof.tile_type`
  tie and both photo sides (`ud0zlw`, `6rqpx3`), $0.

### Step 4: `fix/C5-flag-unlinked-disputes` (rule C), about 20 min
- Files: `backend/src/copilot/flags/rules.py` (generic conflict loop uses the same-entity-type item helper from
  `crosscheck`, or a shared helper in `fusion/items.py` if step 3 is not merged yet), `backend/tests/test_flag_rules.py`.
- Tests first:
  1. collector count photo 2 vs talk 3, only `solar_thermal.present` linked -> flag "Sources disagree on the collector count ... 2 vs 3", with `itemIds` of the solar thermal item and both sides' evidence;
  2. a photo-vs-photo tie on an unlinked topic -> no flag;
  3. a topic whose entity type no item asks -> no flag.
- Done when: the tests pass, and the generic flags of the existing tests are unchanged.

### Step 5: measurement (no PR, or an eval/README line)
Run it after C4 merges. A stage-5 cache fill is needed first: that is a **paid** run, so ask the owner with a cost estimate.
Then run `cd backend && uv run python ../eval/run_eval.py --label after-cross-check`. Targets:
- conflict recall 2/2 by status;
- c-001 and x-001 distance items filled;
- the flag keyword "collector" found in c-001 and p-002;
- c-003 and p-003 existing PV filled Yes;
- inventions 0.

Order and parallelism: steps 1, 2 and 4 are independent C3/C5 PRs. Step 3 can go in parallel and imports nothing from them.
Total: about 2.5 h.
**Dependencies:** none (no `uv add`, no system install).

## 10. Risks and mitigations

| Risk | Mitigation |
|---|---|
| Rule A rewrites a test the C6 author wrote on purpose (an agreeing voice note causing a conflict) | DECISIONS entry. The rule is monotonic (agreeing evidence never creates a conflict), and a voice note that *disagrees* is still a conflict (test 5) |
| Rule B was checked against held-out keys (c-003, p-003) | It was motivated by a weak spot already documented on a-001/c-002, and its scope is a declared topic attribute, not item ids. Report it as such in eval/README. Cut it first if in doubt |
| The spike used hand-written talk facts; real stage-5 kinds may differ (e.g. #183 as `hedged`, #84 not extracted) | A and C hold for any talk kind. B needs #84 or another True statement from the customer side. Measure after the stage-5 cache fill |
| Stage-4 misreads (`ud0zlw` read as corrugated fibre cement + asbestos True at 0.85) cause photo-vs-photo ties and a false high asbestos flag in c-002/p-001 | Outside Cross-Check. Report it to the tester as an observed failure; do not patch it here |
| Stale report after a planner edit | Step 3 makes refine rerun `crosscheck.run` (code, milliseconds) |
| PR #59 lands later | Insert `verify_facts` right before `crosscheck.run`; nothing else overlaps |
| Stage 7 builds against a moving shape | The dataclasses in section 8 are the contract. Step 3 lands them first; stage 7 may stub them until then |

Open questions for the team:
1. Confirm rule A's change to the voice-note test (C6 owner).
2. Keep rule B for the demo or cut it?
3. Who fills the stage-5 cache, and with what budget?

## 11. Proposed log entries (not written)

**DECISIONS.md:** "2026-12-12 — Cross-Check (stage 6): code only; a source disputes a claim only when its strongest
statement lost; absence on a photo is local for system-presence topics; disputes on unlinked topics are flagged on the
same entity's items. Rejected: text judge, re-inspection and transcript-search loops (0 scored items change on our
data; cost and invention risk), ranges and lower bounds, truth-discovery libraries (need many objects per source)."

**TASKS.md:**
- New row "C3c | Cross-Check stage 6: `fusion/crosscheck.py`, `cross_check.json`, rules A-C, interface to C4 | todo".
- C3 row: "text_judge deferred (no photo brand facts on our data)".

## Sources

- truthdiscovery (PyPI): https://pypi.org/project/truthdiscovery/ ; docs: https://truthdiscovery.readthedocs.io/en/latest/
- Li et al., "A Survey on Truth Discovery": https://arxiv.org/pdf/1505.02463
- TruthFinder in practice (Meltwater): https://underthehood.meltwater.com/blog/2020/01/20/truth-discovery-in-practice-aggregating-conflicting-datasources/
- MultiCheck, unified visual/textual fact checking (Factify-2): https://arxiv.org/html/2508.05097v2
- Asking relevant questions for multimodal fact checking: https://arxiv.org/pdf/2410.04616
- M3D fine-grained multimodal claim relations (EMNLP 2024): https://aclanthology.org/2024.emnlp-main.1243.pdf
- Repo: `docs/FACT_STORE.md` sections 5, 6, 10, 12; `backend/src/copilot/fusion/resolve.py`; `fusion/items.py`;
  `flags/rules.py`; `photos/inspect.py`; `eval/README.md` known weak spots; `data/testcases/*/expected.json`;
  PR #59 diff; PR #61 (merged 746b0bf).

## 12. Decisions after peer review (supervisor, final)

These override sections 7 to 9 where they differ.

- **D1.** C4 reads only the Fact Store: `draft_for_item` plus one shared helper, `sides_for(store, claim)` in
  `fusion/items.py`, added by the C4 builder. Stage 6 is **not** an input to C4. The `CrossCheckReport` dataclasses and
  `cross_check.json` (section 8) are cut. Stage 6 returns only a small summary for `run.json`.
- **D2.** Rule A is adjusted. A source disputes a claim only when its strongest fact lost. A winning `measured` fact
  against losing facts that are only `estimated` or `hedged` is **not** a dispute. The loser stays in `opposing`, and
  the explanation says so. p-002 (measured 6.20 m vs a photo estimate of 3 m) resolves to filled 5-10 m.
- **D3.** Hedge retraction: when a speaker later hedges the opposite value of their own earlier `stated` fact, the
  claim becomes `needs_human`. Case: a-001, "No, we don't have panels." (#59), then a hedge (#60); the key says
  mustNotFill.
- **D4.** Rule B (`absenceIsLocal`) applies only to `stated` or stronger non-photo True facts, never to hedged or
  estimated ones. The photo "not seen" facts stay in `opposing`.
- PRs, in order:
  - X1 `fix/C3-cross-check-rules`: A with D2, D3, B with D4.
  - X2 `fix/C5-flag-unlinked-disputes`: rule C.
  - X3 `feat/C3c-cross-check-stage`: minimal stage 6 in `run_visit`; resolve, close `transcript` questions after a
    complete stage 5, summary in `run.json`.
