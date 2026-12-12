# Scoring key — keep separate from model input

These are fictional, held-out **stage 5** cases, not full checklist visits. The JSON files in [fixtures](fixtures/) contain the same lines as [RECORD.md](RECORD.md), in Reonic turn format with synthetic timestamps. Use the text fixtures to evaluate extraction without speech recognition. For recordings, first compare the STT sidecar against the script, then score extraction using the actual supplied transcript; an STT digit error and an extraction digit error are different failures.

## meeting-courtyard

| Check | Expected |
|---|---|
| Speaker roles | `A` = consultant, `B` = homeowner, `C` = media. Ignore the testimonial even though it speaks in the first person. |
| `customer.timeline` | `4_6_months`, from B's late revision. Three weeks is A's proposal, six months is the neighbour's permit, and the early ASAP wish is stale. |
| `customer.battery_wish` | `10 kWh`. Eight was withdrawn, twelve was a proposal or a testimonial. Evidence must be B's words, not A's recap. |
| `customer.competing_offer` | `false` for this property. The cousin's offer doesn't count. |
| `evidence.photo_announced` | `service_connection_box` only. With no matching upload, expect a follow-up once photo categories are known. Don't flag roof tiles based on the conditional offer. |
| Must not fill | This house's listed status, roof pitch, wallbox wish, heating nameplate, main fuse rating or meter reading. A refusal to decide is not a negative answer. |

**Recorded take (`meeting-courtyard.m4a`):** Reader B also read the testimonial. The audio therefore has **two physical speakers**, and assigning the testimonial to B is correct for speaker separation. The testimonial is still quoted material about another visit, not evidence about this house. The synthetic JSON fixture still labels it `C` (`media`); none of the fact expectations change.

## memo-passage

| Check | Expected |
|---|---|
| `hp_indoor.passage_width_cm` | `68 cm` at the upper cellar door. Keep the lower door as a separate `81 cm` measurement; do not retain the withdrawn `70 cm` as an active measurement. |
| `hp_indoor.passage_height_cm` | `186 cm` under the stair beam; `198 cm` is a separate measurement at the lower door. No height for the landing ceiling. |
| `hp_outdoor.distance_to_neighbour_m` | `3.7 m` measured, not the initial `5 m` estimate. Preserve the original German evidence. |
| Must not fill | Tank presence or capacity for the visited property; the `300 L` tank is next door. No boiler power from an unreadable label. |

## memo-meters

| Check | Expected |
|---|---|
| `meter.number` | Main: `1LOG0065013377`; attic flat: `1LOG0065013317`. The letter is `O`, not `0`; the IDs must not supersede each other. |
| `meter.reading_1_8_0` | Main: `41716 kWh`, not the corrected-away `41760`. The number `1.8.0` is the register label, not the reading. |
| Must not fill | Main `2.8.0`, either reading for the attic meter, gas meter ID, main fuse rating. `9000 kWh` is someone else's annual bill, not evidence for a register. |

## What to report

- **Speaker roles:** score 3 labels for the synthetic meeting fixture. For the supplied audio take, score 2 physical speakers separately from whether the analyst excludes the testimonial. The two single-speaker memos use the installer role by design.
- **Grounded recall:** correct supported rows out of the supported rows above. Score exact values, units, speaker, entity attribution and final correction. Treat abstaining on a supported value as a miss, not an invention.
- **False fills:** list every forbidden value accepted as an active or resolved fact; target zero. A recorded historical value with an effective correction is not an active fact.
- **Evidence:** check the exact quote against the cited segment in the input actually supplied. For new audio takes, also report exact STT meter IDs, corrected reading, and each critical measurement; save failed examples without changing the labels.
