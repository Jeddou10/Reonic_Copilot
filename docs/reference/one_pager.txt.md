# One-pager, text extract (source: one_pager.pdf)

```text
                                                                                                                Reonic track · CSEE x OpenAI Hackathon 2026

Site Visit Copilot: from photos to a filled-out
checklist.

Build an AI copilot that takes the photos and the conversation from a home visit and fills out the installer's
checklist in Reonic: with the evidence for every answer, and flags for what's missing, contradictory or
easy to overlook.

The checklist, in one sentence: the form an installer fills out in Reonic after visiting a home: customer wishes, building
and scaffolding, roof, meter cabinet, heating, where a heat pump could go, data for the grid operator. Planners design the
solar, battery and heat pump system from it.

THE PROBLEM                                                   WHY IT'S HARD

Filling out the checklist by hand after a visit is slow, and  Messy evidence: dark basements, odd angles, small talk,
important things slip through: an outdated meter cabinet, an  unnamed speakers. Two sources that can disagree: the
asbestos roof, a photo nobody took.                           photo vs. what the homeowner says. And gaps must be
                                                              flagged, not invented.

WHAT YOU BUILD

In                                             Your copilot                          Out

   Unsorted site visit photos                  Reads the photos, understands         Filled checklist: options, text, photos
   Meeting transcript (or your
   own voice note)                             the conversation, cross-checks        in the right upload slots
   The checklist to fill                       both, fills the checklist.            Evidence per answer

                                               vision speech                         Flags: missing, conflicting, overlooked

                                               reasoning

Minimum result                                                Stretch goals

   Fill out the example checklist from photos and a              Photo quality check: blur, reflections, fingers.
   transcript, with evidence. Signatures stay empty.             Voice notes on site with speech-to-text.
   Flag missing photos and info, conflicts, and                  More sources such as emails; asking the homeowner
   overlooked issues.                                            for what's missing.

   Correct a field or add a photo, and the checklist
   updates.

THE 5-MIN UTE D EMO WE WANT TO S EE

 1                               2                             3                           4

A visit happens                 The checklist fills itself    Gaps and conflicts          How you know it works
Photos and a transcript         Answers with evidence,        Flagged, fixed by the       Your own test cases,
or voice note go in.            photos in the right slots.    user, checklist updates.    edge cases, failures.

WHAT YOU GET                                   HOW WE JUDGE                               TIMING

    checklist.types.ts + an example            Technical depth: a thought-through         Fri 11 Dec to
   checklist (JSON)                            pipeline, not one giant prompt, and        Sun 13 Dec
   3 anonymized meeting transcripts, ~30       how you tested it. Plus user fit,
   min each                                    business impact, and execution and         Submit a working demo, code
   AI-generated site visit photos              demo: are the results visibly right?       with README, and a short pitch
                                                                                          deck.
All in English. No real data (GDPR): generate
your own test cases.

Checklist format, transcripts and domain tips: CONTEXT.md                                 Stuck? Ask a Reonic expert.
```
