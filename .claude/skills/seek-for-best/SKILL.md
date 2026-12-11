---
name: seek-for-best
description: Deep research before building something. Reads the repo, the docs and the real data, searches the internet for the best open-source tools and proven approaches, tests the top candidates on our own data, then delivers the best strategy, design and implementation plan with known problems and risks. Prefers plain code, then open-source tools, and uses an OpenAI vision or LLM call only when it is clearly necessary. Use when the user types /seek-for-best <thing>, or asks for the best way to design, plan or build a component.
argument-hint: <what to design or build, e.g. "meter reading from photos">
---

# Seek for best

Target: **$ARGUMENTS**

Goal: find the most accurate, reliable way to build the target in this repo, with the least model spend, and hand back a plan a teammate or agent can implement right away. This skill researches, designs and plans. **It does not implement**: it ends by asking whether to implement.

Work through the steps in order. Do not skip the search, and do not recommend anything you have not checked.

## 1. Pin down the target

- Restate the target in one sentence: its input, its output, and where it sits in the pipeline (`docs/ARCHITECTURE.md`).
- Find its task id in `docs/TASKS.md` and the contracts it touches in `contracts/`.
- Write the **success criteria** as numbers where possible, for example: accuracy on our test cases, false "filled" rate (must stay near 0), latency per visit, cost per visit, and whether it runs offline.
- Note the constraints:
  - hackathon time;
  - the shared OpenAI budget (`COPILOT_BUDGET_USD`);
  - Windows laptops and CPU-first;
  - the trust rules in `AGENTS.md`: never invent, every answer is grounded in evidence.

## 2. Read everything relevant in the repo

Read whole files, not excerpts, for everything the target touches.

- `AGENTS.md`, then the docs that matter for the target: CHALLENGE, ARCHITECTURE, FACT_STORE, OUTPUT_CONTRACT, DOMAIN, DATA, EVALUATION, DECISIONS, STATUS, TASKS.
- The relevant contracts (`contracts/*.json`) and every module under `backend/src/copilot/` that the target will call or be called by. Include tests and `eval/`.
- **The real data.** Open the actual photos (`data/raw/`, `data/catalog/photos.json`), transcripts (`docs/data/TRANSCRIPT_DIGESTS.md` and the raw files) and checklist items (`data/catalog/checklist_items.json`, `docs/data/CHECKLIST_MAP.md`) that this target must handle. Look at several examples yourself.
- When the repo is large, run parallel `Explore` agents, one per area, and ask each for conclusions with file paths.

## 3. Know the problems before choosing a solution

List the concrete ways the target can fail on **our** data, with an example for each. Typical ones here:
- blurry, angled or partly covered photos;
- digits that OCR confuses (1/7, 0/8, decimal point and comma);
- spelled-out numbers in speech;
- hedges and corrections in the transcript ("about", "no wait, it's...");
- other speakers, including the testimonial video;
- facts about another property;
- missing evidence, conflicting sources, and German terms.

Also note what an error costs. A wrong "filled" answer is worse than "needs_human".

## 4. Search deeply: open source first

Search the internet broadly before designing anything. Send several searches in one turn, and use a `general-purpose` agent for wide sweeps when useful.

- **Look for existing open-source tools and libraries** that already solve the target or its hardest part, on GitHub, PyPI, Hugging Face and Papers with Code. Also look for comparisons and benchmarks ("X vs Y", "best library for ..."), and for proven approaches from blog posts, papers and issue threads.
- **Read the sources**, not just the snippets: the README, the docs, benchmark tables, the open issues for known failure modes, and the date of the last release.
- **Rate each candidate** in a table:

| Candidate | What it does | Reported accuracy (source) | License | Maintained (last release) | Runs on Windows/CPU | Install weight | Speed | Known problems |
|---|---|---|---|---|---|---|---|---|

- **Only keep a candidate with good accuracy and evidence for it.** A tool with no benchmark and no test on our data is not a recommendation.
- Prefer permissive licenses (MIT, Apache-2.0, BSD). Flag GPL, AGPL and non-commercial licenses.

## 5. Model-call gate: think twice

Choose the **lowest rung that meets the success criteria**:

1. **Plain code.** Rules, regex, parsing, schema logic, lookups, fuzzy matching, arithmetic, image processing with OpenCV. Deterministic, free and testable. If this is enough, stop here.
2. **Open-source tool or small specialised model.** Examples: OCR (Tesseract, PaddleOCR, EasyOCR), Whisper for speech, CLIP/SigLIP for image similarity, rapidfuzz, spaCy. Use one only if it has proven accuracy and runs locally.
3. **OpenAI API call (vision, text or speech).** Only when rungs 1 and 2 cannot reach the accuracy, for example for open-ended visual judgement, reading messy context, or understanding meaning in conversation. When a model is needed, **use OpenAI**, through `backend/src/copilot/llm/`, following the `llm-calls` skill: structured outputs, disk cache, cost tracking, prompt files.

For every proposed model call, write these down:
- **Why code or open source is not enough:** what you tried or checked, and why it fails.
- **What the model does exactly**, with the narrowest possible input and output schema. Call it on one cropped image or one transcript window, not on everything.
- **Cost per visit and per eval run**, checked against `COPILOT_BUDGET_USD`.
- **How its output is checked by code:** verbatim quotes, the grounding verifier, number round-trips.
- **A fallback** if the call fails or returns "unknown".

Hybrids are often best. Code narrows the problem, for example by finding and cropping the meter. Then an open-source tool or one small model call solves the hard part, and code validates the result.

## 6. Test the top candidates on our data (spike)

Before you recommend anything, run a quick test of the top one or two candidates on 3–10 real examples from `data/`.

- Write the spike scripts in the session scratchpad, never in the repo.
- Run Python with `-I` when reading downloaded files.
- Record what each candidate got right and wrong on each example.
- Spend money on OpenAI only if the user agrees: say the expected cost first.
- If a spike cannot run, for example because the install is too heavy or there is no key, say so and lower your confidence.

## 7. Design

Give 2–3 real options and compare them:

| Option | Rung (code / OSS / OpenAI) | Expected accuracy (evidence) | Cost per visit | Effort (hours) | Determinism | Risks |
|---|---|---|---|---|---|---|

Pick one and say why. For the chosen design, describe:
- the data flow and the components;
- where it lives in `backend/src/copilot/`;
- which contracts change, if any;
- how it records facts through the fact store (`docs/FACT_STORE.md`);
- how evidence is attached;
- what it outputs when it is unsure.

## 8. Implementation plan

Number the steps so each one can be one small pull request (`branch-and-pr` skill). For each step give:
- the files it touches;
- the tests to write first;
- the "done when" check.

Also include:
- **Measurement:** which eval cases and metrics prove it works (`run-eval` skill), and the target numbers.
- **Dependencies:** what to add to `backend/pyproject.toml` with `uv add`, plus any system install needed on Windows.
- **Risks and mitigations,** and the open questions for the team.
- **A time estimate,** and what to cut first if time runs short.

## 9. Deliver

1. Write the full report to `docs/research/<short-slug>.md`. It covers sections 1–8, the candidate table, the spike results and the **sources with links**.
2. In chat, give a short summary covering:
   - the recommendation;
   - whether it needs a model call, and why;
   - expected accuracy and cost;
   - the main risks;
   - the link to the report.
3. Propose, but do not write yourself, the matching entry for `docs/DECISIONS.md` and the change to `docs/TASKS.md`.
4. Ask whether to start implementing, on a new task branch.

## Rules

- **Evidence over opinion.** Every claim about accuracy cites a source or a spike result. Mark guesses as guesses.
- **Never use made-up results.** If you could not verify something, say so.
- **Never send** repo data, transcripts or photos to outside services other than the approved OpenAI wrapper. Search queries contain only generic technical terms.
- **Stay inside the trust rules** in `AGENTS.md`: never guess personal data, signatures stay empty, and uncertain answers become "needs_human".
