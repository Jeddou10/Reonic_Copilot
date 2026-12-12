# VisitLens — Reonic Site Visit Copilot

**CSEE × OpenAI Hackathon 2026 | Reonic Track**

VisitLens transforms unsorted site photos, meeting transcripts, and voice notes into an evidence-backed installer checklist. It identifies missing information, conflicting observations, and overlooked technical risks before they become costly planning or installation errors.

## Agentic AI Architecture

Our architecture combines specialized AI perception components, shared memory, deterministic reasoning, and human oversight. Rather than generating an entire checklist with a single prompt, a deterministic orchestrator coordinates specialized stages with structured inputs and outputs, preserving evidence throughout the workflow.

![Reonic Copilot Architecture — perception, shared memory, reasoning, trust gate, and human-in-the-loop refinement](architecture.png)

### From perception to verified decisions

| Layer | Architecture and purpose |
| --- | --- |
| **Orchestration** | Coordinates stages, persists intermediate results, and selectively reruns processing after changes. |
| **Perception** | Vision components assess photo quality, classify and assign images, and extract technical facts. Speech-to-text and transcript analysis identify speakers, statements, uncertainty, and corrections. |
| **Shared memory** | A centralized Fact Store retains structured facts, source references, confidence, and correction history, separating knowledge extraction from checklist generation. |
| **Reasoning** | The deterministic Resolver groups facts by entity and topic, clusters agreeing values, applies domain-specific comparison rules, and prioritizes evidence: user corrections, measurements, observations, statements, and estimates. Supporting sources contribute to confidence; contradictions remain visible. |
| **Trust gate** | Checklist answers and flags are validated against the original evidence. Missing or insufficiently supported information is surfaced rather than invented, and signatures remain empty. |
| **Human-in-the-loop** | Planner corrections become evidence and, where unambiguously mapped, update the Fact Store. New photos and corrections trigger selective reprocessing, preserving the audit trail. |

### What makes the architecture different

- **Adaptive model routing:** rule-controlled escalation to stronger models and higher reasoning effort when visual evidence is uncertain; caching and budget guards limit unnecessary inference.
- **Evidence-first reasoning:** AI extracts information, while deterministic code resolves facts, generates checklist answers, and verifies source references. Decisions remain inspectable and reproducible for the same extracted facts.
- **Reusable knowledge:** the Fact Store is independent of checklist item IDs, supporting runtime mapping to checklist structures and reuse of evidence across answers and flags.

> The diagram illustrates the conceptual agentic workflow. In the implemented pipeline, Cross-Check, Item Answering, flag rules, and Refine are deterministic code; the Item Answerer does not make per-segment model calls. Targeted visual rechecks occur within the photo-processing cascade, not as an autonomous Cross-Check-to-Inspector loop.

## User Experience

The interactive VisitLens frontend brings the checklist, source evidence, conflicts, and actionable follow-up questions into a unified review workspace. Installers and planners can correct answers or add photos, with updated results and a traceable history.

## Evaluation

The documented cache-only evaluation covers **11 test visits and 333 scored checklist items**.

| Metric | Result |
| --- | ---: |
| Valid evidence references | 837 / 837 |
| Invented answers on at-risk items | 0 / 180 |
| Detected test conflicts | 3 / 3 |
| Flag recall | 37 / 46 (80%) |
| Fully correct checklist items | 256 / 333 (77%) |

Evidence validity measures source-reference checks, not semantic correctness. The test set is limited, and generalization to substantially reworded checklists remains an open challenge.

For technical details, see the [architecture documentation](https://github.com/Jeddou10/Reonic_Copilot/blob/main/docs/ARCHITECTURE.md) and [evaluation report](https://github.com/Jeddou10/Reonic_Copilot/blob/main/docs/submission/eval_report.md).

**AI for perception. Deterministic reasoning for decisions. Evidence for every answer.**
