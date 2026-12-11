# Photo pipeline research: triage, slot assignment, photo inspector

Skill: `seek-for-best`, 2026-12-11. Status: **triage (B0–B2) built and measured**; slot assignment (B3) and the
photo inspector (B4) are designed here and still need their own deep dive and eval.
Decisions taken from this report: `docs/DECISIONS.md` (2026-12-11 entries on categories, triage design, vision models).

## 1. The whole idea

```text
photos ─▶ [2 TRIAGE] ─▶ PhotoAnalysis[] ─▶ [3 SLOT ASSIGNER] ─▶ Image item values (slots → files)
             │ default (cheap) model            │ code over ALL categories; strong-model double-check
             │ category, quality, description   │ before a required slot is reported missing
             └─▶ ctx.photo_categories       [4 PHOTO INSPECTOR] ─▶ facts via FactStore.record_fact
                 (announced-photo check)      strong model; default model as 2nd digit reading
```

| Component | Question | Model | Output |
|---|---|---|---|
| Triage (B1+B2) | What is this photo, is it good enough? | code gates + default model (`gpt-5.6-luna`, low) | `PhotoAnalysis`, `ctx.photo_categories` |
| Slot assigner (B3) | Which photos go into which Image part? | code; strong model only to confirm "missing" | Image values, `missing` + follow-up, reasons |
| Photo inspector (B4) | Which facts does the photo prove? | strong model (`gpt-5.6-sol`, low); default model as second reading for digits | `FactIn` → `record_fact` with photo evidence, region, `photoQuality` |

"Critical" = it becomes an answer, a flag or a follow-up. Critical decisions get the strong model.

## 2. Triage target and success criteria

Input: one photo. Output: `PhotoAnalysis` (`docs/OUTPUT_CONTRACT.md`): primary + up to two secondary categories
from `contracts/photo_categories.json`, description, quality (metrics, issues, `usable` good|degraded|unusable),
confidence, model and prompt version.

| Criterion | Target | Result (luna, low) |
|---|---|---|
| Catalog category among triage categories | ≥ 95 % | **96 % (46/48)** |
| Category first choice (reported, not the gate; see §5) | – | 81 % (39/48) |
| Unusable recall / good photos wrongly unusable | 100 % / 0 | **100 % / 0** |
| Issue recall (dark, reflection, obstructed, partial view) | ≥ 70 % | **20–50 % (missed)**: see §6 |
| Cost per 48 photos | < $0.20 | **$0.024** (first run), $0 cached |
| Latency | < 2 min per visit | ~2 s per photo, 4 in parallel |

## 3. Problems on our data (seen by eye)

- `fyapcn`: finger + global blur + sun flare → must be unusable.
- `qonin4`, `y6e1xe`: composited frames, sharp centre, blurred thirds; `y6e1xe` has a deliberately blurred label.
- `dojgfx`: glare blob right on the meter display; privacy-blurred serial.
- `z587n9`: dim basement, boot in frame, a **water meter** in frame (trap for `meter_reading`).
- Photos with two honest subjects: boiler + free floor space, house side + roof, roof + solar collectors.
- `ts3bdc`: a marked block wall; inside vs outside is unclear even to a human.
- All photos are 1408×768 or 768×1376: resolution checks are useless.

## 4. Code-only spike (all 48 photos, $0)

| Signal | Finding | Verdict |
|---|---|---|
| Laplacian variance | `fyapcn` 16; next lowest 74; sharp LCD close-up `r6syot` 76 < motion-blurred `a7y88l` 175 | Gate < 40 → unusable only |
| FFT high-frequency energy | Same ordering as Laplacian | Dropped |
| 4×4 tile Laplacian minimum | Partial-blur photos 5–7, but flat-sky tiles in sharp roofs also 5–7 | Dropped → model |
| Mean brightness | `z587n9` 68; dim but readable rooms 80–110 | Gate < 75 → dark |
| Largest saturated blob | flare 11.5 %; small blobs on lamps and bright walls | Gate > 8 % → overexposed + unusable |
| Skin-colour blob at border | Fires on wood boards and clay tiles (0.6–0.7); finger photo 0.07 | Dropped → model |

Guard test: only `fyapcn` is unusable by code (`backend/tests/test_photo_quality.py`).

## 5. Candidates and model measurements

| Candidate | Evidence | License / weight | Verdict |
|---|---|---|---|
| OpenCV metrics | Spike above | Apache-2.0, installed | **Used** for hard gates |
| pyiqa BRISQUE/NIQE | Trained on natural distortions; needs PyTorch (~2 GB) | various / heavy | Rejected |
| CLIP / SigLIP 2 zero-shot | No benchmark on site photos; ISARC 2024: CLIP finds construction images but not the right category | Apache-2.0 / torch ~2 GB | Rejected |
| OpenAI vision models | Measured below | API | **Used** |

All runs: prompt v1.0 (frozen before the first run), structured output `TriageVLM`, image long side 1024 px,
detail `auto`, ~2,000 input tokens per photo. Prices from the official OpenAI pricing page on 2026-12-11.

| Model | Reasoning | First choice | Among categories | Cost / 48 photos | Price in / out per 1M | Avg latency |
|---|---|---|---|---|---|---|
| gpt-5.6-sol | low | **45/48 (94 %)** | **100 %** | $0.62 | $5 / $30 | 2.5 s |
| gpt-5.6-terra | low | 39/48 (81 %) | 98 % | $0.23 | $2 / $12 | 1.9 s |
| gpt-5.6-luna | low | 39/48 (81 %) | 96 % | $0.024 | $0.20 / $1.20 | 2.1 s |
| gpt-5.6-luna | medium | 38/48 | 98 % | $0.028 | | 2.8 s |
| gpt-5.6-luna | none | 38/48 | 96 % | $0.023 | | 2.0 s |
| gpt-5.4-mini | low | 36/48 (75 %) | 98 % | $0.095 | $0.75 / $4.50 | 1.9 s |
| gpt-5.4-nano | low | 33/48 (69 %) | 75 % | $0.025 | $0.20 / $1.25 | 1.9 s |

Total spent on measurements: **$1.05** (336 calls). Re-runs are cached and free.

**Why "among categories" is the main metric:** 7 of luna's 9 first-choice misses are photos with two honest
subjects (e.g. `b30evs` boiler + free floor: catalog `hp_indoor_location`, luna `heating_system, hp_indoor_location`).
The slot assigner uses all categories. Luna's two real misses: `ts3bdc` (inside vs outside, ambiguous) and `nae5z2`
(terrace with a tarp → `other`). Sol's 3 first-choice misses are all two-subject photos.

**Hybrid tested on cached results (free):** luna first, sol when luna is unsure.

| Escalation rule | Escalated | First choice | Cost / 48 |
|---|---|---|---|
| luna confidence ≠ high | 4 | 41/48 | $0.075 |
| luna not (good and high) | 9 | 42/48 | $0.14 |
| confidence ≠ high or any secondary | 36 | 44/48 | $0.49 |

Luna is confidently wrong on exactly the two-subject photos, so confidence-based escalation gains little. Hence
the chosen split by consequence (§7), not by confidence.

## 6. Quality issues (all models)

Issue recall against the catalog is low for every model (blur, dark, reflection: 0.25 / 0.25 / 0.2; obstructed
0.2–0.5; partial view 0.1–0.2). Many catalog issues are minor ("dim but recognisable", "digits readable").
What matters is caught:

| Photo | Needed | luna | sol |
|---|---|---|---|
| `fyapcn` finger + flare | unusable | ✓ | ✓ |
| `dojgfx` glare on display | degraded, reflection | ✓ | ✓ |
| `z587n9` dark basement | dark | ✓ (degraded) | ✓ |
| `dick59`, `rmd9u5` main fuse behind cover | partial view | ✗ "good" | ✓ |
| `y6e1xe` blurred label | text artifact / blur | ✗ | ✓ (ai_text_artifact) |
| `qonin4` composited blur | blur | ✗ | ✗ |

This is why the inspector (which decides "main fuse hidden", "nameplate unreadable") uses the strong model.

## 7. Chosen design

- **Triage** (`backend/src/copilot/photos/`): `quality.py` (metrics, gates, merge rules), `models.py`
  (`TriageVLM`, `PhotoAnalysis`), `vision.py` (`model_classifier`, prompt `prompts/triage.md` v1.0 with the
  category list inserted at runtime), `triage.py` (`run`, `apply_to_context`, offline mode without a classifier).
- **LLM wrapper** (`backend/src/copilot/llm/`): `vision_json(..., strong=False)`; default tier
  `COPILOT_VISION_*` = luna low, strong tier `COPILOT_VISION_STRONG_*` = sol low.
- **Merge rules:** code gates can only make things worse; any doubt from the model (degraded, partial subject,
  low confidence, issue on the subject) → `degraded`; no model → never `good`; a model failure degrades the photo.
- **Fact Store:** triage writes no facts; it sets `ctx.photo_categories`; B4 copies `quality.issues` into each
  photo fact's `photoQuality`.

## 8. Next steps (B3, B4)

1. **B3 slot assigner** (code): `scripts/build_slot_category_map.py` → `data/catalog/slot_category_map.json`
   (Image part → categories, from part titles at runtime, validated). Assign by all triage categories; unusable
   never assigned; degraded assigned + flagged; respect `maxAttachments` and `allowedAttachmentType`.
   Before a required slot is reported `missing`, ask the strong model about the plausible candidates (photos with
   `other`, degraded photos, photos of neighbouring categories). Eval: slot precision/recall against
   `best_slot_part_ids` in the catalog.
2. **B4 inspector** (strong model): category → photo topics map from `contracts/topics.json`; one narrow prompt per
   category with "unknown" allowed and a region box; digits re-read on a crop by the default model as the second
   independent reading; answers `store.open_questions("inspector")`. Needs its own `/seek-for-best` deep dive and eval.
3. **Fresh test photos** (D4): synthetic and perturbed photos, so prompt changes can be measured on unseen data.

**Risks:** catalog labels are AI-made (disagreements reviewed by eye, two confirmed by hand earlier); generated
photos are cleaner than real ones; one prompt measured on the same 48 photos it may later be tuned on; the
per-machine budget guard sees only local spend.

## Sources

- Laplacian blur: https://pyimagesearch.com/2015/09/07/blur-detection-with-opencv/ ; FFT blur: https://pyimagesearch.com/2020/06/15/opencv-fast-fourier-transform-fft-for-blur-detection-in-images-and-video-streams
- Sharpness comparison: https://ceur-ws.org/Vol-3664/paper18.pdf ; Laplacian noise caveat: https://medium.com/data-science-at-microsoft/techniques-for-enhancing-ocr-accuracy-by-assessing-image-sharpness-10b6cea60e8f
- pyiqa: https://github.com/chaofengc/IQA-PyTorch ; pyteenybrisque: https://pypi.org/project/pyteenybrisque/
- SigLIP 2: https://arxiv.org/abs/2502.14786 ; CPU throughput: https://huggingface.co/AMD-PAVS-AI/siglip
- CLIP on construction images: https://www.iaarc.org/publications/fulltext/145_ISARC_2024_Paper_243.pdf
- VLMs on site photos: https://arxiv.org/pdf/2504.09083 , https://arxiv.org/pdf/2601.10835 , https://arxiv.org/html/2508.11011v1
- Glare: https://arxiv.org/pdf/2110.06006 ; specular highlights: https://www.ncbi.nlm.nih.gov/pmc/articles/PMC9460179/
- Partial blur maps: https://arxiv.org/abs/1612.01227 , https://ar5iv.labs.arxiv.org/html/1703.07478
- Perceptual hashing: https://github.com/JohannesBuchner/imagehash ; https://arxiv.org/pdf/2304.02296
- Meter OCR (Tesseract weak on seven-segment): https://community.element14.com/challenges-projects/design-challenges/sci-pi-design-challenge/b/blog/posts/any-measurement-to-pi---blog-6-finding-best-orc-technique-for-raspberry-pi-part-2
- OpenAI prices and model capabilities (fetched 2026-12-11): https://developers.openai.com/api/docs/pricing , https://developers.openai.com/api/docs/models/gpt-5.6-luna , https://developers.openai.com/api/docs/models/gpt-5.6-sol , https://developers.openai.com/api/docs/models/gpt-5.6-terra , https://developers.openai.com/api/docs/models/gpt-5.5 , https://developers.openai.com/api/docs/models/gpt-5.4 , https://openai.com/index/introducing-gpt-5-4-mini-and-nano/
- Eval outputs (local, gitignored): `eval/results/<timestamp>-full-<model>-<effort>/triage_report.md`
