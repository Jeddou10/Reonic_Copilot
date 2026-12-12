---
name: evidence-grounding
description: Rules for evidence, verbatim quotes, statuses, conflicts, confidence, flags and the "flag, don't invent" principle. Use whenever a stage produces answers, evidence or flags, and before marking any pipeline task done.
---

# Evidence and grounding

This is what the jury checks first: can a planner see where each answer comes from and trust it?

## Evidence
- Every `filled` or `conflict` answer has at least one evidence entry (shape in `docs/OUTPUT_CONTRACT.md`).
- Transcript evidence: 0-based `segments`, `time`, and a **verbatim** `quote`. The grounding verifier checks the quote against the cited segments with the same rule the Fact Store uses when the fact is written (`copilot.fusion.quotes`: contiguous existing segments; case, whitespace, Unicode compatibility forms (NFKC), curly quotes and dash variants ignored; whole words and whole numbers only ("5 kWp" never inside "6,5 kWp")). A quote that fails is dropped; if no evidence remains the status becomes `missing`.
- Photo evidence: `file` must exist in the visit; add a short `note` on what in the photo supports the answer, and optionally a `region`.
- User corrections are evidence of type `user` and beat everything; the previous value moves to `history`.

## Status decision (in code, not left to the model)
1. Signature -> `needs_human`, value `null`. Always.
2. Hidden by a condition -> `not_applicable`.
3. Personal data (date of birth, bank details, power of attorney) without explicit source -> `needs_human`.
4. Sources disagree -> `conflict`, keep both sides, note which is more trustworthy and why.
5. Evidence only from a low-quality photo or a hedged statement -> lower confidence; below threshold -> `needs_human`.
6. No evidence -> `missing` (never a default option such as "No").
7. Otherwise -> `filled`.

## Prompts
- Every structured output schema must allow an explicit `unknown` / `null` answer and require evidence fields.
- Tell the model that leaving a field empty is correct when the sources are silent.
- Ask for segment indices, not paraphrases; code builds the quote from the segment text when possible.

## Flags
Each flag has level, category, text, linked item ids, evidence and a suggested action. Categories: missing, conflict, overlooked, quality, safety. Domain triggers: `docs/DOMAIN.md`.

## Before you call it done
Run the `grounding-auditor` reviewer (Claude Code) or check by hand: invention rate 0 and evidence validity 100% on the test visits.
