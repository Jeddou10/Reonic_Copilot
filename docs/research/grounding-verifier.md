# Grounding verifier (A4): research and design

## 1. Target
Stage 8 (`docs/ARCHITECTURE.md`). **Input:** `ItemAnswer`s and flags from stages 3 and 7, the checklist items, and the visit's sources (`VisitContext`: transcript segments, voice-note segments, photo files). **Output:** the same answers with only verified evidence, valid values and their final status, plus a report of every change. Contract: `contracts/filled_checklist.schema.json` (unchanged).

Success criteria:
- evidence validity 100% on the eval (`eval/run_eval.py` checks quotes on its own, case-sensitive, contiguous segments);
- invention rate stays 0;
- no model call, $0, under 10 ms per visit;
- runs offline.

## 2. What the repo already has
- `copilot.fusion.normalize.quote_in`: a whole-word, normalized verbatim check, used for facts on entry (`fusion/verify.py`).
- `VisitContext`: segments, voice notes and photos, with lookups (`segment`, `voice_segment`, `has_photo`).
- The eval's own check (`eval/run_eval.py: check_evidence`) is stricter than `quote_in`: it is case-sensitive and requires contiguous segments. A verifier that only said "yes" with `quote_in` could pass quotes that the eval then counts invalid.
- Today only stage 3 answers (Image items) reach the output. Stage 7 (C4) is not built, so the verifier must not depend on its internals: it checks the contract shape only.

## 3. How it can fail on our data
- **Paraphrased quotes.** The model rewrites what was said ("we want about 8 kWp" for "I'd say about eight kilowatt peak"). Such a quote must be dropped, never "fixed".
- **Case and typography.** Transcript text has curly apostrophes (`I’d`) and double spaces; models output straight quotes and different case. These must still match, but the output must be the source text.
- **Short quotes.** "no" matches inside "know". Whole words only.
- **Wrong or invented segment indices**, or a quote spread over segments that are not next to each other.
- **Option ids** that are not parts of the item, or two options on a Radio item.
- **Signatures and personal data.** Date of birth and power of attorney exist in the example checklist (`04111cdb`, `6e3005da`, `c53e0089`, `ddae4772`). These must never be guessed.
- **A conflict whose other side has no evidence left**, which would look settled.

Error cost: a wrong `filled` is the worst outcome. A dropped quote turns into `missing` or `needs_human`, which a planner can recover from.

## 4. Search
| Candidate | What it does | Fit |
|---|---|---|
| Plain code, normalized exact match (already `quote_in`) | Deterministic span match after whitespace, case and typography normalization | Exactly the rule in `AGENTS.md`; free; testable |
| [rapidfuzz](https://github.com/rapidfuzz/RapidFuzz) `partial_ratio_alignment` (MIT) | Best fuzzy alignment of a short string inside a long one | Would accept paraphrases. Its docs show short strings scoring 100 against near matches. Against the "verbatim" rule |
| [citefact](https://pypi.org/project/citefact/), [groundguard](https://pypi.org/project/groundguard/0.1.0/), [verbatimeter](https://pypi.org/project/verbatimeter/) | Normalized plus fuzzy quote checks, some with an LLM judge for paraphrase | Young packages with no benchmark. They solve paraphrase support, which we deliberately refuse |

Citation-verification write-ups describe the same first rung: exact match, then exact match under controlled normalization. Fuzzy or LLM matching is only for paraphrase, which our rules reject.

## 5. Model-call gate
Rung 1, plain code, meets every criterion. No model call.

## 6. Design (chosen)
`backend/src/copilot/grounding/verifier.py`, `verify(answers, items, ctx, flags) -> (answers, flags, GroundingReport)`. It runs in `run_visit` after the answers and flags are built and before assembly.

- **Quote:** find the quote's span in the cited segments (regex built from the quote: `\s+` for spaces, character classes for curly quotes and dashes, case-insensitive, whole words). If found, the evidence `quote` becomes the **exact source span** and `time` the first segment's time. The output therefore passes the eval's strict check by construction (a test runs the eval's own function on it).
- **Other evidence:**
  - photo: the file must be in the visit; a bad `region` is dropped;
  - voice note: the note must be in the visit, then the same quote check;
  - user correction: needs an author;
  - email: dropped, since no email source is loaded yet.
- **Values:**
  - option ids must be parts of the item, and labels are rebuilt from the checklist;
  - Image slots keep only parts of the item and files of the visit;
  - Freetext needs text.
- **Status rules,** in order:
  1. Signature → `needs_human`, null.
  2. `filled` or `conflict` with no evidence → `missing`.
  3. Personal data without an explicit source → `needs_human`.
  4. Broken value → `needs_human`.
  5. One-sided conflict → `needs_human`.
  6. `filled` below 0.5 confidence → `needs_human`.
- **Report:** `run.json` `grounding` summary, and `grounding.json` with each dropped entry and status change.

Rejected:
- fuzzy matching, because it accepts paraphrases;
- an LLM judge, which costs money and is not verbatim;
- repairing quotes by searching other segments, which would mean guessing the source.

## 7. Plan and measurement
One PR: the module, pipeline wiring, 49 unit tests (including one per finding of an independent audit), and the docs.

Measured with the cache-only eval ($0): evidence validity stays 100%, invention stays 0, and no status changes on today's Image answers. The verifier earns its keep once C4 adds transcript answers.

Open for C4: answers must cite segments and a quote taken from the segment text. Anything else is dropped here.
