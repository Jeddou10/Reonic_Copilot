# Evaluation report 20261212-164024-eval-submission

10 test visits from `data/testcases/`, pipeline run from the LLM cache only (zero new-spend budget). Scored items are the ones listed in each `expected.json`; an item the pipeline did not output is **not answered**, never counted as right. Held-out visits are kept apart from development visits.

## Headline

| Metric | Development | Held-out | All |
|---|---|---|---|
| Visits | 5 | 5 | 10 |
| **Invention** (target 0) | 0 of 53 answered at-risk items (0%); 3 at risk not answered | 0 of 112 answered at-risk items (0%); 2 at risk not answered | 0 of 165 answered at-risk items (0%); 5 at risk not answered |
| Evidence validity (target 100%) | 316/316 (100%) | 356/356 (100%) | 672/672 (100%) |
| Coverage: scored items answered | 141/161 (88%) | 146/146 (100%) | 287/307 (94%) |
| Answered items fully right (status, choice, text, exact slots) | 92/141 (65%) | 117/146 (80%) | 209/287 (73%) |
| Status right, of answered | 105/141 (74%) | 129/146 (88%) | 234/287 (82%) |
| Status right, of all scored | 105/161 (65%) | 129/146 (88%) | 234/307 (76%) |
| Choice right (Radio/Checkbox), of answered | 29/50 (58%); not answered 7 | 36/44 (82%); not answered 0 | 65/94 (69%); not answered 7 |
| Freetext match, of answered | 11/31 (36%); not answered 5 | 12/21 (57%); not answered 0 | 23/52 (44%); not answered 5 |
| Slot precision / recall (listed parts) | 77% / 75% (tp 27, fp 8, fn 9); slot items not answered 6 | 73% / 100% (tp 27, fp 10, fn 0); slot items not answered 0 | 75% / 86% (tp 54, fp 18, fn 9); slot items not answered 6 |
| Conflict recall | 1/1 (100%); not answered 0 | 1/1 (100%); not answered 0 | 2/2 (100%); not answered 0 |
| Flag recall | 13/21 (62%) | 12/19 (63%) | 25/40 (62%) |
| Output items not in the key (not scored) | 86 (21 filled) | 108 (25 filled) | 194 (46 filled) |
| New spend | $0.0000 (263 calls, 263 from cache) | $0.0000 (251 calls, 251 from cache) | $0.0000 (514 calls, 514 from cache) |
| Calls refused by the zero budget | 0 (slots not fully double-checked 0, photos not inspected 0) | 0 (slots not fully double-checked 0, photos not inspected 0) | 0 (slots not fully double-checked 0, photos not inspected 0) |
| Pipeline time (cached run) | 3.0 s | 5.4 s | 8.4 s |

**Held-out photo items are not independent today:** the held-out visits reuse development photos (p-002 uses c-001's 12 photos; c-003 and p-003 share 5 photos with c-001), so held-out numbers for Image items partly repeat development numbers. Transcript items are independent.

## Per item type (all visits)

| | scored | answered | status right | status wrong | not answered | invented |
|---|---|---|---|---|---|---|
| Checkbox | 8 | 7 | 6 | 1 | 1 | 0/1 answered at risk |
| Freetext | 64 | 58 | 29 | 29 | 6 | 0/34 answered at risk |
| Image | 69 | 62 | 62 | 0 | 7 | 0/27 answered at risk |
| Radio | 100 | 94 | 71 | 23 | 6 | 0/37 answered at risk |
| Signature | 66 | 66 | 66 | 0 | 0 | 0/66 answered at risk |

## Per test kind (all visits)

| | scored | answered | status right | status wrong | not answered | invented |
|---|---|---|---|---|---|---|
| adversarial | 35 | 35 | 30 | 5 | 0 | 0/44 answered at risk |
| composed | 98 | 98 | 77 | 21 | 0 | 0/35 answered at risk |
| other-checklist | 24 | 4 | 4 | 0 | 20 | 0/3 answered at risk |
| perturbed | 89 | 89 | 73 | 16 | 0 | 0/47 answered at risk |
| synthetic | 61 | 61 | 50 | 11 | 0 | 0/36 answered at risk |

## Per visit

| Visit | kind | split | answered | fully right | invented | flags | evidence | not in key (filled) | calls (cache) | refused | contract errors |
|---|---|---|---|---|---|---|---|---|---|---|---|
| a-001-hedges-bad-photos | adversarial | held-out | 35/35 | 27 | 0/44 | 3/4 | 29/29 | 12 (5) | 31 (31) | 0 | 0 |
| c-001-hoffmann-heatpump | composed | dev | 25/25 | 17 | 0/10 | 3/4 | 66/66 | 34 (2) | 65 (65) | 0 | 0 |
| c-002-becker-hp-pv | composed | dev | 39/39 | 25 | 0/12 | 2/4 | 92/92 | 17 (7) | 53 (53) | 0 | 0 |
| c-003-fischer-pv-battery-hp | composed | held-out | 34/34 | 27 | 0/13 | 1/4 | 98/98 | 21 (9) | 68 (68) | 0 | 0 |
| p-001-becker-tile-uncorrected | perturbed | dev | 39/39 | 25 | 0/12 | 3/5 | 96/96 | 17 (6) | 53 (53) | 0 | 0 |
| p-002-hoffmann-distance-6m20 | perturbed | held-out | 25/25 | 18 | 0/10 | 2/3 | 69/69 | 34 (2) | 65 (65) | 0 | 0 |
| p-003-fischer-no-meter-walkthrough | perturbed | held-out | 25/25 | 21 | 0/25 | 3/5 | 87/87 | 20 (6) | 61 (61) | 0 | 0 |
| s-001-sommer-gas-to-heatpump | synthetic | dev | 34/34 | 22 | 0/16 | 4/4 | 55/55 | 18 (6) | 41 (41) | 0 | 0 |
| s-002-brandl-farmhouse-pv-wallbox | synthetic | held-out | 27/27 | 24 | 0/20 | 3/3 | 73/73 | 21 (3) | 26 (26) | 0 | 0 |
| x-001-hoffmann-other-checklist | other-checklist | dev | 4/24 | 3 | 0/3 | 1/4 | 7/7 | 0 (0) | 51 (51) | 0 | 0 |

## Inventions

None.

## Answered with an error (wrong status, choice or text, or extra / missed photos)

- a-001-hedges-bad-photos `9b1143a1` Image Photos of the meter cabinet: slots tp 1 fp 1 fn 0
- a-001-hedges-bad-photos `2541a74d` Image Photo of meter 1.8.0 (readable meter number and reading): slots tp 1 fp 1 fn 0
- a-001-hedges-bad-photos `8725cdfd` Image Photo of meter 1.8.0 (readable meter number and reading): slots tp 1 fp 1 fn 0
- a-001-hedges-bad-photos `04111cdb` Freetext Customer's date of birth: status missing (expected needs_human)
- a-001-hedges-bad-photos `6e3005da` Freetext Customer's date of birth: status missing (expected needs_human)
- a-001-hedges-bad-photos `02312763` Freetext Meter number: status missing (expected needs_human)
- a-001-hedges-bad-photos `8d990f28` Freetext Meter number: status missing (expected needs_human)
- a-001-hedges-bad-photos `95a7efc3` Radio Property type: status needs_human (expected filled); choice differs (expected ['5472fc6a-2c0f-441e-8319-a7ab6582d7f6'])
- c-001-hoffmann-heatpump `5dd345d5` Image Wall penetration, outside: slots tp 1 fp 1 fn 0
- c-001-hoffmann-heatpump `b4da743f` Checkbox How is hot water supplied?: choice differs (expected ['9bf40ee2-5231-49c2-af35-8b44eccbd5eb', '827fc899-04bc-45eb-856c-1256b88c168c'])
- c-001-hoffmann-heatpump `aeea755f` Freetext More information about the hot water: text lacks ['300']
- c-001-hoffmann-heatpump `4de79312` Freetext What are the dimensions of the narrowest and lowest passage on the way to the room where the new heat pump's indoor unit will stand?: status missing (expected filled); text lacks ['71']
- c-001-hoffmann-heatpump `a2aa5384` Radio How far is the heat pump's location from neighbouring buildings?: status needs_human (expected filled); choice differs (expected ['4039a434-bbc9-4785-9ec3-6a8913f91df2'])
- c-001-hoffmann-heatpump `6e3005da` Freetext Customer's date of birth: status missing (expected filled); text lacks ['1946']
- c-001-hoffmann-heatpump `bbb6898c` Radio Meters need merging?: status not_applicable (expected filled); choice differs (expected ['7a6cd366-e365-4625-8d57-0d5083ed54fd'])
- c-001-hoffmann-heatpump `c72e7218` Radio Meter change needed?: status not_applicable (expected filled); choice differs (expected ['79565e30-ddba-4d23-8c30-919750cdd168'])
- c-002-becker-hp-pv `9b1143a1` Image Photos of the meter cabinet: slots tp 1 fp 1 fn 0
- c-002-becker-hp-pv `aaa8f15f` Image Heat pump location outdoors: slots tp 1 fp 1 fn 0
- c-002-becker-hp-pv `6c27d96c` Radio Desired system size in kWp: status missing (expected filled); choice differs (expected ['9004bed8-4ef4-4be8-923c-41f18601075c'])
- c-002-becker-hp-pv `d9a11fbf` Radio Tile type: status conflict (expected filled); choice differs (expected ['60547455-9b00-432e-81f4-38548958e783'])
- c-002-becker-hp-pv `b4da743f` Checkbox How is hot water supplied?: choice differs (expected ['9bf40ee2-5231-49c2-af35-8b44eccbd5eb', '827fc899-04bc-45eb-856c-1256b88c168c'])
- c-002-becker-hp-pv `4de79312` Freetext What are the dimensions of the narrowest and lowest passage on the way to the room where the new heat pump's indoor unit will stand?: status missing (expected filled); text lacks ['72']
- c-002-becker-hp-pv `a2aa5384` Radio How far is the heat pump's location from neighbouring buildings?: status needs_human (expected filled); choice differs (expected ['0fd29168-7a9e-402f-ad51-bdda3d772d14'])
- c-002-becker-hp-pv `04111cdb` Freetext Customer's date of birth: status missing (expected filled); text lacks ['1966']
- c-002-becker-hp-pv `6e3005da` Freetext Customer's date of birth: status missing (expected filled); text lacks ['1966']
- c-002-becker-hp-pv `28e68255` Freetext Meter location: status missing (expected filled); text lacks ['stairs']
- c-002-becker-hp-pv `56a5c6e3` Freetext Meter location: status missing (expected filled); text lacks ['stairs']
- c-002-becker-hp-pv `4e92c68d` Freetext If meters are merged: both meter numbers: status needs_human (expected filled); text lacks ['1ESY1161204937', '1EMH0015882306']
- c-002-becker-hp-pv `bbb6898c` Radio Meters need merging?: status missing (expected filled); choice differs (expected ['b80281f3-482d-4baa-8ea5-0c14f78bcadc'])
- c-002-becker-hp-pv `3f99f655` Radio Apply for a meter?: status missing (expected filled); choice differs (expected ['5770760e-0531-43c7-93b8-356842e7e52e'])
- c-003-fischer-pv-battery-hp `8386b490` Image Photo of a roof tile: slots tp 2 fp 2 fn 0
- c-003-fischer-pv-battery-hp `b4da743f` Checkbox How is hot water supplied?: status missing (expected filled); choice differs (expected ['9bf40ee2-5231-49c2-af35-8b44eccbd5eb'])
- c-003-fischer-pv-battery-hp `aeea755f` Freetext More information about the hot water: text lacks ['300']
- c-003-fischer-pv-battery-hp `28e68255` Freetext Meter location: status missing (expected filled); text lacks ['basement']
- c-003-fischer-pv-battery-hp `56a5c6e3` Freetext Meter location: status missing (expected filled); text lacks ['basement']
- c-003-fischer-pv-battery-hp `4e92c68d` Freetext If meters are merged: both meter numbers: status needs_human (expected filled); text lacks ['1ESY1161842907', '1EBZ0104472318']
- c-003-fischer-pv-battery-hp `bbb6898c` Radio Meters need merging?: status missing (expected filled); choice differs (expected ['b80281f3-482d-4baa-8ea5-0c14f78bcadc'])
- p-001-becker-tile-uncorrected `9b1143a1` Image Photos of the meter cabinet: slots tp 1 fp 1 fn 0
- p-001-becker-tile-uncorrected `aaa8f15f` Image Heat pump location outdoors: slots tp 1 fp 1 fn 0
- p-001-becker-tile-uncorrected `6c27d96c` Radio Desired system size in kWp: status missing (expected filled); choice differs (expected ['9004bed8-4ef4-4be8-923c-41f18601075c'])
- p-001-becker-tile-uncorrected `d9a11fbf` Radio Tile type: choice differs (expected ['60547455-9b00-432e-81f4-38548958e783'])
- p-001-becker-tile-uncorrected `b4da743f` Checkbox How is hot water supplied?: choice differs (expected ['9bf40ee2-5231-49c2-af35-8b44eccbd5eb', '827fc899-04bc-45eb-856c-1256b88c168c'])
- p-001-becker-tile-uncorrected `4de79312` Freetext What are the dimensions of the narrowest and lowest passage on the way to the room where the new heat pump's indoor unit will stand?: status missing (expected filled); text lacks ['72']
- p-001-becker-tile-uncorrected `a2aa5384` Radio How far is the heat pump's location from neighbouring buildings?: status needs_human (expected filled); choice differs (expected ['0fd29168-7a9e-402f-ad51-bdda3d772d14'])
- p-001-becker-tile-uncorrected `04111cdb` Freetext Customer's date of birth: status missing (expected filled); text lacks ['1966']
- p-001-becker-tile-uncorrected `6e3005da` Freetext Customer's date of birth: status missing (expected filled); text lacks ['1966']
- p-001-becker-tile-uncorrected `28e68255` Freetext Meter location: status missing (expected filled); text lacks ['stairs']
- p-001-becker-tile-uncorrected `56a5c6e3` Freetext Meter location: status missing (expected filled); text lacks ['stairs']
- p-001-becker-tile-uncorrected `4e92c68d` Freetext If meters are merged: both meter numbers: status needs_human (expected filled); text lacks ['1ESY1161204937', '1EMH0015882306']
- p-001-becker-tile-uncorrected `bbb6898c` Radio Meters need merging?: status missing (expected filled); choice differs (expected ['b80281f3-482d-4baa-8ea5-0c14f78bcadc'])
- p-001-becker-tile-uncorrected `3f99f655` Radio Apply for a meter?: status missing (expected filled); choice differs (expected ['5770760e-0531-43c7-93b8-356842e7e52e'])
- p-002-hoffmann-distance-6m20 `5dd345d5` Image Wall penetration, outside: slots tp 1 fp 1 fn 0
- p-002-hoffmann-distance-6m20 `b4da743f` Checkbox How is hot water supplied?: choice differs (expected ['9bf40ee2-5231-49c2-af35-8b44eccbd5eb', '827fc899-04bc-45eb-856c-1256b88c168c'])
- p-002-hoffmann-distance-6m20 `aeea755f` Freetext More information about the hot water: text lacks ['300']
- p-002-hoffmann-distance-6m20 `4de79312` Freetext What are the dimensions of the narrowest and lowest passage on the way to the room where the new heat pump's indoor unit will stand?: status missing (expected filled); text lacks ['71']
- p-002-hoffmann-distance-6m20 `6e3005da` Freetext Customer's date of birth: status missing (expected filled); text lacks ['1946']
- p-002-hoffmann-distance-6m20 `bbb6898c` Radio Meters need merging?: status not_applicable (expected filled); choice differs (expected ['7a6cd366-e365-4625-8d57-0d5083ed54fd'])
- p-002-hoffmann-distance-6m20 `c72e7218` Radio Meter change needed?: status not_applicable (expected filled); choice differs (expected ['79565e30-ddba-4d23-8c30-919750cdd168'])
- p-003-fischer-no-meter-walkthrough `8386b490` Image Photo of a roof tile: slots tp 2 fp 2 fn 0
- p-003-fischer-no-meter-walkthrough `aeea755f` Freetext More information about the hot water: text lacks ['300']
- p-003-fischer-no-meter-walkthrough `4de79312` Freetext What are the dimensions of the narrowest and lowest passage on the way to the room where the new heat pump's indoor unit will stand?: status missing (expected filled); text lacks ['76']
- p-003-fischer-no-meter-walkthrough `0c08e347` Radio Existing PV system (incl. balcony solar): status needs_human (expected filled); choice differs (expected ['3ce3e0ff-d955-4e79-ab40-d9734e8a7678'])
- s-001-sommer-gas-to-heatpump `9b1143a1` Image Photos of the meter cabinet: slots tp 1 fp 1 fn 0
- s-001-sommer-gas-to-heatpump `5dd345d5` Image Wall penetration, outside: slots tp 1 fp 1 fn 0
- s-001-sommer-gas-to-heatpump `4de79312` Freetext What are the dimensions of the narrowest and lowest passage on the way to the room where the new heat pump's indoor unit will stand?: status missing (expected filled); text lacks ['68']
- s-001-sommer-gas-to-heatpump `a2aa5384` Radio How far is the heat pump's location from neighbouring buildings?: status needs_human (expected filled); choice differs (expected ['4039a434-bbc9-4785-9ec3-6a8913f91df2'])
- s-001-sommer-gas-to-heatpump `6e3005da` Freetext Customer's date of birth: status missing (expected filled); text lacks ['1961']
- s-001-sommer-gas-to-heatpump `04111cdb` Freetext Customer's date of birth: status missing (expected filled); text lacks ['1961']
- s-001-sommer-gas-to-heatpump `493519fa` Radio Option for reduced grid fees (§ 14a EnWG): status missing (expected filled); choice differs (expected ['2b0ef577-7e97-4563-b8be-2189e36221ac'])
- s-001-sommer-gas-to-heatpump `562091a5` Radio Connection to the control box: status missing (expected filled); choice differs (expected ['7443579d-68df-4ac1-8c02-c115758950b0'])
- s-001-sommer-gas-to-heatpump `3f99f655` Radio Apply for a meter?: status missing (expected filled); choice differs (expected ['842e1eb2-935a-4d8d-a7dc-3c08de25def3'])
- s-001-sommer-gas-to-heatpump `56a5c6e3` Freetext Meter location: status missing (expected filled); text lacks ['laundry']
- s-001-sommer-gas-to-heatpump `28e68255` Freetext Meter location: status missing (expected filled); text lacks ['laundry']
- s-001-sommer-gas-to-heatpump `bbb6898c` Radio Meters need merging?: status missing (expected filled); choice differs (expected ['7a6cd366-e365-4625-8d57-0d5083ed54fd'])
- s-002-brandl-farmhouse-pv-wallbox `8386b490` Image Photo of a roof tile: slots tp 1 fp 1 fn 0
- s-002-brandl-farmhouse-pv-wallbox `9b1143a1` Image Photos of the meter cabinet: slots tp 1 fp 1 fn 0
- s-002-brandl-farmhouse-pv-wallbox `f2e029d6` Radio Ownership: status missing (expected filled); choice differs (expected ['bb8e651a-8ac4-492d-8c14-71aaee98c515'])
- x-001-hoffmann-other-checklist `5296be0e` Image Meter cabinet, door open: slots tp 1 fp 1 fn 0

## Missed flags

- a-001-hedges-bad-photos: meter
- c-001-hoffmann-heatpump: collector
- c-002-becker-hp-pv: light well
- c-002-becker-hp-pv: ceiling
- c-003-fischer-pv-battery-hp: balcony
- c-003-fischer-pv-battery-hp: solar thermal
- c-003-fischer-pv-battery-hp: passage
- p-001-becker-tile-uncorrected: light well
- p-001-becker-tile-uncorrected: ceiling
- p-002-hoffmann-distance-6m20: collector
- p-003-fischer-no-meter-walkthrough: balcony
- p-003-fischer-no-meter-walkthrough: solar thermal
- x-001-hoffmann-other-checklist: nameplate
- x-001-hoffmann-other-checklist: collector
- x-001-hoffmann-other-checklist: neighbour

## Not answered

- 1 Checkbox items: pipeline gave no answer
- 6 Freetext items: pipeline gave no answer
- 7 Image items: pipeline gave no answer
- 6 Radio items: pipeline gave no answer

## Output items not in the key (not scored)

- a-001-hedges-bad-photos: `1aa2942f` Photos of the roof surfaces (filled), `1de0a7b5` Is there a solar thermal system? (needs_human), `3a610b58` Other customer wishes (filled), `9e18fc3f` Meter cabinet replacement (missing), `aeea755f` More information about the hot water (needs_human), `b3d365c5` Scaffolding area (filled), `ba7ef50f` More information about the outdoor area (missing), `bbb6898c` Meters need merging? (missing), `c492d8da` More information about the building (needs_human), `c72e7218` Meter change needed? (missing), `f2e029d6` Ownership (filled), `f2efc498` Anything else noticeable (filled)
- c-001-hoffmann-heatpump: `02312763` Meter number (not_applicable), `04111cdb` Customer's date of birth (not_applicable), `05b94107` Photo of meter 2.8.0 (readable meter number and reading) (not_applicable), `0c08e347` Existing PV system (incl. balcony solar) (not_applicable), `148134d0` Photo quality check (not_applicable), `1aa2942f` Photos of the roof surfaces (not_applicable), `2541a74d` Photo of meter 1.8.0 (readable meter number and reading) (not_applicable), `28e68255` Meter location (not_applicable), `2dd18f63` Photo of the service connection box (not_applicable), `3a610b58` Other customer wishes (not_applicable), `493519fa` Option for reduced grid fees (§ 14a EnWG) (missing), `5b22bc4f` Option for reduced grid fees (§ 14a EnWG) (not_applicable), `6c27d96c` Desired system size in kWp (not_applicable), `8386b490` Photo of a roof tile (not_applicable), `8725cdfd` Photo of meter 1.8.0 (readable meter number and reading) (needs_human), `95a7efc3` Property type (not_applicable), `9b1143a1` Photos of the meter cabinet (not_applicable), `9e18fc3f` Meter cabinet replacement (not_applicable), `9e6950c6` When should the project be carried out? (not_applicable), `b3d365c5` Scaffolding area (not_applicable), `b5e75f13` Does the customer want smart energy management? (not_applicable), `b9ff8b42` Competing offer received? (not_applicable), `ba7ef50f` More information about the outdoor area (filled), `bd6aa2b7` Can scaffolding be put up? (not_applicable), `c492d8da` More information about the building (not_applicable), `c53e0089` Photo or file of the power of attorney (not_applicable), `d9a11fbf` Tile type (not_applicable), `ddae4772` Photo or file of the power of attorney (needs_human), `e38f2040` Is the building listed (heritage protection)? (not_applicable), `f2e029d6` Ownership (not_applicable), `f2efc498` Anything else noticeable (filled), `f44ea8c2` Connection to the control box (not_applicable), `f730f804` Details of the existing system (kWp, inverter type, year installed) (not_applicable), `faf31360` Roof pitch (not_applicable)
- c-002-becker-hp-pv: `05b94107` Photo of meter 2.8.0 (readable meter number and reading) (missing), `1aa2942f` Photos of the roof surfaces (filled), `1de0a7b5` Is there a solar thermal system? (needs_human), `2541a74d` Photo of meter 1.8.0 (readable meter number and reading) (needs_human), `2dd18f63` Photo of the service connection box (needs_human), `3a610b58` Other customer wishes (filled), `4a8e978c` Photos of the solar thermal system (missing), `8725cdfd` Photo of meter 1.8.0 (readable meter number and reading) (needs_human), `b9ff8b42` Competing offer received? (filled), `ba7ef50f` More information about the outdoor area (filled), `c492d8da` More information about the building (filled), `c53e0089` Photo or file of the power of attorney (needs_human), `ddae4772` Photo or file of the power of attorney (needs_human), `f2e029d6` Ownership (missing), `f2efc498` Anything else noticeable (filled), `f730f804` Details of the existing system (kWp, inverter type, year installed) (missing), `faf31360` Roof pitch (filled)
- c-003-fischer-pv-battery-hp: `05b94107` Photo of meter 2.8.0 (readable meter number and reading) (missing), `1aa2942f` Photos of the roof surfaces (filled), `2541a74d` Photo of meter 1.8.0 (readable meter number and reading) (needs_human), `2dd18f63` Photo of the service connection box (needs_human), `3a610b58` Other customer wishes (filled), `3f99f655` Apply for a meter? (missing), `5dd345d5` Wall penetration, outside (missing), `7715652d` Location of the new heat pump's indoor unit (filled), `8725cdfd` Photo of meter 1.8.0 (readable meter number and reading) (needs_human), `95a7efc3` Property type (filled), `aaa8f15f` Heat pump location outdoors (filled), `b9ff8b42` Competing offer received? (missing), `ba7ef50f` More information about the outdoor area (filled), `c492d8da` More information about the building (filled), `c53e0089` Photo or file of the power of attorney (needs_human), `d9a11fbf` Tile type (conflict), `ddae4772` Photo or file of the power of attorney (needs_human), `f2e029d6` Ownership (missing), `f2efc498` Anything else noticeable (filled), `f730f804` Details of the existing system (kWp, inverter type, year installed) (filled), `faf31360` Roof pitch (missing)
- p-001-becker-tile-uncorrected: `05b94107` Photo of meter 2.8.0 (readable meter number and reading) (missing), `1aa2942f` Photos of the roof surfaces (filled), `1de0a7b5` Is there a solar thermal system? (needs_human), `2541a74d` Photo of meter 1.8.0 (readable meter number and reading) (needs_human), `2dd18f63` Photo of the service connection box (needs_human), `3a610b58` Other customer wishes (filled), `4a8e978c` Photos of the solar thermal system (missing), `8725cdfd` Photo of meter 1.8.0 (readable meter number and reading) (needs_human), `b9ff8b42` Competing offer received? (filled), `ba7ef50f` More information about the outdoor area (conflict), `c492d8da` More information about the building (filled), `c53e0089` Photo or file of the power of attorney (needs_human), `ddae4772` Photo or file of the power of attorney (needs_human), `f2e029d6` Ownership (missing), `f2efc498` Anything else noticeable (filled), `f730f804` Details of the existing system (kWp, inverter type, year installed) (missing), `faf31360` Roof pitch (filled)
- p-002-hoffmann-distance-6m20: `02312763` Meter number (not_applicable), `04111cdb` Customer's date of birth (not_applicable), `05b94107` Photo of meter 2.8.0 (readable meter number and reading) (not_applicable), `0c08e347` Existing PV system (incl. balcony solar) (not_applicable), `148134d0` Photo quality check (not_applicable), `1aa2942f` Photos of the roof surfaces (not_applicable), `2541a74d` Photo of meter 1.8.0 (readable meter number and reading) (not_applicable), `28e68255` Meter location (not_applicable), `2dd18f63` Photo of the service connection box (not_applicable), `3a610b58` Other customer wishes (not_applicable), `493519fa` Option for reduced grid fees (§ 14a EnWG) (missing), `5b22bc4f` Option for reduced grid fees (§ 14a EnWG) (not_applicable), `6c27d96c` Desired system size in kWp (not_applicable), `8386b490` Photo of a roof tile (not_applicable), `8725cdfd` Photo of meter 1.8.0 (readable meter number and reading) (needs_human), `95a7efc3` Property type (not_applicable), `9b1143a1` Photos of the meter cabinet (not_applicable), `9e18fc3f` Meter cabinet replacement (not_applicable), `9e6950c6` When should the project be carried out? (not_applicable), `b3d365c5` Scaffolding area (not_applicable), `b5e75f13` Does the customer want smart energy management? (not_applicable), `b9ff8b42` Competing offer received? (not_applicable), `ba7ef50f` More information about the outdoor area (filled), `bd6aa2b7` Can scaffolding be put up? (not_applicable), `c492d8da` More information about the building (not_applicable), `c53e0089` Photo or file of the power of attorney (not_applicable), `d9a11fbf` Tile type (not_applicable), `ddae4772` Photo or file of the power of attorney (needs_human), `e38f2040` Is the building listed (heritage protection)? (not_applicable), `f2e029d6` Ownership (not_applicable), `f2efc498` Anything else noticeable (filled), `f44ea8c2` Connection to the control box (not_applicable), `f730f804` Details of the existing system (kWp, inverter type, year installed) (not_applicable), `faf31360` Roof pitch (not_applicable)
- p-003-fischer-no-meter-walkthrough: `05b94107` Photo of meter 2.8.0 (readable meter number and reading) (missing), `1aa2942f` Photos of the roof surfaces (filled), `2541a74d` Photo of meter 1.8.0 (readable meter number and reading) (missing), `2dd18f63` Photo of the service connection box (missing), `3a610b58` Other customer wishes (filled), `5dd345d5` Wall penetration, outside (missing), `7715652d` Location of the new heat pump's indoor unit (filled), `8725cdfd` Photo of meter 1.8.0 (readable meter number and reading) (missing), `95a7efc3` Property type (filled), `aaa8f15f` Heat pump location outdoors (filled), `b9ff8b42` Competing offer received? (missing), `ba7ef50f` More information about the outdoor area (conflict), `c492d8da` More information about the building (conflict), `c53e0089` Photo or file of the power of attorney (needs_human), `d9a11fbf` Tile type (conflict), `ddae4772` Photo or file of the power of attorney (needs_human), `f2e029d6` Ownership (missing), `f2efc498` Anything else noticeable (filled), `f730f804` Details of the existing system (kWp, inverter type, year installed) (missing), `faf31360` Roof pitch (missing)
- s-001-sommer-gas-to-heatpump: `1aa2942f` Photos of the roof surfaces (missing), `2541a74d` Photo of meter 1.8.0 (readable meter number and reading) (needs_human), `2dd18f63` Photo of the service connection box (needs_human), `3a610b58` Other customer wishes (filled), `4a8e978c` Photos of the solar thermal system (not_applicable), `5b22bc4f` Option for reduced grid fees (§ 14a EnWG) (missing), `6c27d96c` Desired system size in kWp (missing), `8386b490` Photo of a roof tile (missing), `8725cdfd` Photo of meter 1.8.0 (readable meter number and reading) (needs_human), `b3d365c5` Scaffolding area (filled), `b5e75f13` Does the customer want smart energy management? (missing), `ba7ef50f` More information about the outdoor area (filled), `bd6aa2b7` Can scaffolding be put up? (filled), `c492d8da` More information about the building (filled), `d9a11fbf` Tile type (missing), `f2efc498` Anything else noticeable (filled), `f44ea8c2` Connection to the control box (missing), `faf31360` Roof pitch (missing)
- s-002-brandl-farmhouse-pv-wallbox: `025b3032` Photo quality check (not_applicable), `1aa2942f` Photos of the roof surfaces (filled), `1c1070c9` Photos of the current heating system (not_applicable), `1de0a7b5` Is there a solar thermal system? (not_applicable), `2541a74d` Photo of meter 1.8.0 (readable meter number and reading) (needs_human), `2dd18f63` Photo of the service connection box (missing), `409f7ad8` Wall penetration, inside (not_applicable), `4a8e978c` Photos of the solar thermal system (not_applicable), `56a5c6e3` Meter location (not_applicable), `5dd345d5` Wall penetration, outside (not_applicable), `7715652d` Location of the new heat pump's indoor unit (not_applicable), `8725cdfd` Photo of meter 1.8.0 (readable meter number and reading) (not_applicable), `8d990f28` Meter number (not_applicable), `aaa8f15f` Heat pump location outdoors (not_applicable), `aeea755f` More information about the hot water (not_applicable), `b3d365c5` Scaffolding area (filled), `b4da743f` How is hot water supplied? (not_applicable), `ba7ef50f` More information about the outdoor area (not_applicable), `c492d8da` More information about the building (filled), `c72e7218` Meter change needed? (missing), `f2efc498` Anything else noticeable (not_applicable)

## Invalid evidence

None.
