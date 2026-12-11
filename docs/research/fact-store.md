# Research note: Fact Store implementation

Target: implement the Fact Store of `docs/FACT_STORE.md` (tasks C0, C3) so every stage can write facts and read claims, deterministically and with evidence. Result: `backend/src/copilot/fusion/`, 96 tests (incl. regressions for an independent grounding and contract review).

## Success criteria

- Invented quotes and numbers not derivable from the quote never reach a claim (verifier, tested).
- Every worked example in `docs/FACT_STORE.md` section 9 gives the expected claim (tested).
- Same input -> same snapshot and ids (tested).
- No model call inside the store; zero cost per visit.

## Candidates checked

| Need | Candidate | Evidence | Verdict |
|---|---|---|---|
| Numbers in words | [text2num](https://github.com/allo-media/text2num) (`alpha2digit`, Rust core, MIT) | Spike on 16 phrases from our transcripts: plain cardinals right ("Sixty-six hundred" -> 6600), colloquial pairs split ("Seven forty" -> "7 40", "one ninety-two" -> "1 92"), "two oh two" unchanged, spelled ids wrong ("two zero four nine" -> "2 04 9") | Rejected: we would still need our own pairing and id logic |
| Numbers in words | [word2number](https://pypi.org/project/word2number/) | Cardinals only, no running text; serious errors on long numbers reported in the [NeMo ITN paper](https://arxiv.org/pdf/2104.05055) | Rejected |
| Numbers in words | [text2digits](https://pypi.org/project/text2digits) | README examples only, no accuracy numbers | Not tested; same gap on spelled ids |
| Conflict resolution | [truthdiscovery](https://truthdiscovery.readthedocs.io) (TruthFinder, Sums, Investment) | Learns source trust iteratively; designed for many sources per variable | Rejected: 1-3 sources per topic, known trust order, and the jury needs a readable rule |

## Model-call gate

Everything in the store is plain code: rung 1 of the `seek-for-best` ladder. The only place a model may help is judging whether two free texts agree (`text` topics), passed in as an optional `text_judge`; without it, texts agree when one contains the other.

## Known problems found on real data (and fixed)

- "And the attic **one**. One E M H ..." produced `11EMH...`: spelled-id runs now stop at sentence punctuation.
- "And your mother**'s**. One E B Z ..." produced `S1EBZ...`: the possessive is removed before reading letters.
- A quote that covers only part of a spelled id is rejected by the round-trip check, which is intended: extractors must quote the whole id.

## Remaining risks

- Ambiguous number readings depend on the unit; an extractor that writes the wrong unit gets a wrong value. Mitigation: the round-trip check and the per-topic unit in `topics.json`.
- Precedence ties between two photos give `conflict`; fine for the demo, but many photos of the same object could raise noise. Mitigation: OCR facts and the Inspector's targeted questions.
