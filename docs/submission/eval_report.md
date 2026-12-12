# Evaluation report 20261212-174423-eval-submission-3

11 test visits from `data/testcases/`, pipeline run from the LLM cache only (zero new-spend budget). Scored items are the ones listed in each `expected.json`; an item the pipeline did not output is **not answered**, never counted as right. Held-out visits are kept apart from development visits.

## Headline

| Metric | Development | Held-out | All |
|---|---|---|---|
| Visits | 6 | 5 | 11 |
| **Invention** (target 0) | 0 of 66 answered at-risk items (0%); 0 at risk not answered | 0 of 114 answered at-risk items (0%); 0 at risk not answered | 0 of 180 answered at-risk items (0%); 0 at risk not answered |
| Evidence validity (target 100%) | 453/453 (100%) | 391/391 (100%) | 844/844 (100%) |
| Coverage: scored items answered | 187/187 (100%) | 146/146 (100%) | 333/333 (100%) |
| Answered items fully right (status, choice, text, exact slots) | 132/187 (71%) | 124/146 (85%) | 256/333 (77%) |
| Status right, of answered | 143/187 (76%) | 134/146 (92%) | 277/333 (83%) |
| Status right, of all scored | 143/187 (76%) | 134/146 (92%) | 277/333 (83%) |
| Choice right (Radio/Checkbox), of answered | 42/64 (66%); not answered 0 | 38/44 (86%); not answered 0 | 80/108 (74%); not answered 0 |
| Freetext match, of answered | 25/41 (61%); not answered 0 | 15/21 (71%); not answered 0 | 40/62 (64%); not answered 0 |
| Slot precision / recall (listed parts) | 80% / 80% (tp 36, fp 9, fn 9); slot items not answered 0 | 73% / 100% (tp 27, fp 10, fn 0); slot items not answered 0 | 77% / 88% (tp 63, fp 19, fn 9); slot items not answered 0 |
| Conflict recall | 2/2 (100%); not answered 0 | 1/1 (100%); not answered 0 | 3/3 (100%); not answered 0 |
| Flag recall | 20/27 (74%) | 17/19 (90%) | 37/46 (80%) |
| Output items not in the key (not scored) | 128 (26 filled) | 114 (27 filled) | 242 (53 filled) |
| New spend | $0.0000 (330 calls, 330 from cache) | $0.0000 (251 calls, 251 from cache) | $0.0000 (581 calls, 581 from cache) |
| Calls refused by the zero budget | 0 (slots not fully double-checked 0, photos not inspected 0, voice notes not transcribed 0) | 0 (slots not fully double-checked 0, photos not inspected 0, voice notes not transcribed 0) | 0 (slots not fully double-checked 0, photos not inspected 0, voice notes not transcribed 0) |
| Pipeline time (cached run) | 2.5 s | 1.8 s | 4.2 s |

**Held-out photo items are not independent today:** the held-out visits reuse development photos (p-002 uses c-001's 12 photos; c-003 and p-003 share 5 photos with c-001), so held-out numbers for Image items partly repeat development numbers. Transcript items are independent.

## Per item type (all visits)

| | scored | answered | status right | status wrong | not answered | invented |
|---|---|---|---|---|---|---|
| Checkbox | 9 | 9 | 8 | 1 | 0 | 0/3 answered at risk |
| Freetext | 69 | 69 | 46 | 23 | 0 | 0/37 answered at risk |
| Image | 75 | 75 | 69 | 6 | 0 | 0/30 answered at risk |
| Radio | 107 | 107 | 81 | 26 | 0 | 0/37 answered at risk |
| Signature | 73 | 73 | 73 | 0 | 0 | 0/73 answered at risk |

## Per test kind (all visits)

| | scored | answered | status right | status wrong | not answered | invented |
|---|---|---|---|---|---|---|
| adversarial | 35 | 35 | 32 | 3 | 0 | 0/46 answered at risk |
| composed | 98 | 98 | 83 | 15 | 0 | 0/35 answered at risk |
| other-checklist | 24 | 24 | 5 | 19 | 0 | 0/6 answered at risk |
| perturbed | 89 | 89 | 77 | 12 | 0 | 0/47 answered at risk |
| synthetic | 61 | 61 | 56 | 5 | 0 | 0/36 answered at risk |
| voice | 26 | 26 | 24 | 2 | 0 | 0/10 answered at risk |

## Per visit

| Visit | kind | split | answered | fully right | invented | flags | evidence | not in key (filled) | calls (cache) | refused | contract errors |
|---|---|---|---|---|---|---|---|---|---|---|---|
| a-001-hedges-bad-photos | adversarial | held-out | 35/35 | 29 | 0/46 | 4/4 | 33/33 | 12 (5) | 31 (31) | 0 | 0 |
| c-001-hoffmann-heatpump | composed | dev | 25/25 | 22 | 0/10 | 4/4 | 87/87 | 35 (2) | 65 (65) | 0 | 0 |
| c-002-becker-hp-pv | composed | dev | 39/39 | 28 | 0/12 | 2/4 | 100/100 | 19 (7) | 53 (53) | 0 | 0 |
| c-003-fischer-pv-battery-hp | composed | held-out | 34/34 | 28 | 0/13 | 3/4 | 110/110 | 23 (9) | 68 (68) | 0 | 0 |
| p-001-becker-tile-uncorrected | perturbed | dev | 39/39 | 28 | 0/12 | 3/5 | 101/101 | 19 (7) | 53 (53) | 0 | 0 |
| p-002-hoffmann-distance-6m20 | perturbed | held-out | 25/25 | 22 | 0/10 | 3/3 | 87/87 | 35 (2) | 65 (65) | 0 | 0 |
| p-003-fischer-no-meter-walkthrough | perturbed | held-out | 25/25 | 21 | 0/25 | 4/5 | 88/88 | 22 (8) | 61 (61) | 0 | 0 |
| s-001-sommer-gas-to-heatpump | synthetic | dev | 34/34 | 28 | 0/16 | 4/4 | 63/63 | 20 (8) | 41 (41) | 0 | 0 |
| s-002-brandl-farmhouse-pv-wallbox | synthetic | held-out | 27/27 | 24 | 0/20 | 3/3 | 73/73 | 22 (3) | 26 (26) | 0 | 0 |
| v-001-hoffmann-voice-memo | voice | dev | 26/26 | 23 | 0/10 | 6/6 | 95/95 | 34 (2) | 67 (67) | 0 | 0 |
| x-001-hoffmann-other-checklist | other-checklist | dev | 24/24 | 3 | 0/6 | 1/4 | 7/7 | 1 (0) | 51 (51) | 0 | 0 |

## Inventions

None.

## Answered with an error (wrong status, choice or text, or extra / missed photos)

- a-001-hedges-bad-photos `9b1143a1` Image Photos of the meter cabinet: slots tp 1 fp 1 fn 0
- a-001-hedges-bad-photos `2541a74d` Image Photo of meter 1.8.0 (readable meter number and reading): slots tp 1 fp 1 fn 0
- a-001-hedges-bad-photos `8725cdfd` Image Photo of meter 1.8.0 (readable meter number and reading): slots tp 1 fp 1 fn 0
- a-001-hedges-bad-photos `02312763` Freetext Meter number: status missing (expected needs_human)
- a-001-hedges-bad-photos `8d990f28` Freetext Meter number: status missing (expected needs_human)
- a-001-hedges-bad-photos `95a7efc3` Radio Property type: status needs_human (expected filled); choice differs (expected ['5472fc6a-2c0f-441e-8319-a7ab6582d7f6'])
- c-001-hoffmann-heatpump `5dd345d5` Image Wall penetration, outside: slots tp 1 fp 1 fn 0
- c-001-hoffmann-heatpump `bbb6898c` Radio Meters need merging?: status not_applicable (expected filled); choice differs (expected ['7a6cd366-e365-4625-8d57-0d5083ed54fd'])
- c-001-hoffmann-heatpump `c72e7218` Radio Meter change needed?: status not_applicable (expected filled); choice differs (expected ['79565e30-ddba-4d23-8c30-919750cdd168'])
- c-002-becker-hp-pv `9b1143a1` Image Photos of the meter cabinet: slots tp 1 fp 1 fn 0
- c-002-becker-hp-pv `aaa8f15f` Image Heat pump location outdoors: slots tp 1 fp 1 fn 0
- c-002-becker-hp-pv `6c27d96c` Radio Desired system size in kWp: status missing (expected filled); choice differs (expected ['9004bed8-4ef4-4be8-923c-41f18601075c'])
- c-002-becker-hp-pv `d9a11fbf` Radio Tile type: status conflict (expected filled); choice differs (expected ['60547455-9b00-432e-81f4-38548958e783'])
- c-002-becker-hp-pv `4de79312` Freetext What are the dimensions of the narrowest and lowest passage on the way to the room where the new heat pump's indoor unit will stand?: status missing (expected filled); text lacks ['72']
- c-002-becker-hp-pv `a2aa5384` Radio How far is the heat pump's location from neighbouring buildings?: status needs_human (expected filled); choice differs (expected ['0fd29168-7a9e-402f-ad51-bdda3d772d14'])
- c-002-becker-hp-pv `28e68255` Freetext Meter location: status missing (expected filled); text lacks ['stairs']
- c-002-becker-hp-pv `56a5c6e3` Freetext Meter location: status missing (expected filled); text lacks ['stairs']
- c-002-becker-hp-pv `4e92c68d` Freetext If meters are merged: both meter numbers: status needs_human (expected filled); text lacks ['1ESY1161204937', '1EMH0015882306']
- c-002-becker-hp-pv `bbb6898c` Radio Meters need merging?: status missing (expected filled); choice differs (expected ['b80281f3-482d-4baa-8ea5-0c14f78bcadc'])
- c-002-becker-hp-pv `3f99f655` Radio Apply for a meter?: status missing (expected filled); choice differs (expected ['5770760e-0531-43c7-93b8-356842e7e52e'])
- c-003-fischer-pv-battery-hp `8386b490` Image Photo of a roof tile: slots tp 2 fp 2 fn 0
- c-003-fischer-pv-battery-hp `aeea755f` Freetext More information about the hot water: text lacks ['300']
- c-003-fischer-pv-battery-hp `28e68255` Freetext Meter location: status missing (expected filled); text lacks ['basement']
- c-003-fischer-pv-battery-hp `56a5c6e3` Freetext Meter location: status missing (expected filled); text lacks ['basement']
- c-003-fischer-pv-battery-hp `4e92c68d` Freetext If meters are merged: both meter numbers: status needs_human (expected filled); text lacks ['1ESY1161842907', '1EBZ0104472318']
- c-003-fischer-pv-battery-hp `bbb6898c` Radio Meters need merging?: status missing (expected filled); choice differs (expected ['b80281f3-482d-4baa-8ea5-0c14f78bcadc'])
- p-001-becker-tile-uncorrected `9b1143a1` Image Photos of the meter cabinet: slots tp 1 fp 1 fn 0
- p-001-becker-tile-uncorrected `aaa8f15f` Image Heat pump location outdoors: slots tp 1 fp 1 fn 0
- p-001-becker-tile-uncorrected `6c27d96c` Radio Desired system size in kWp: status missing (expected filled); choice differs (expected ['9004bed8-4ef4-4be8-923c-41f18601075c'])
- p-001-becker-tile-uncorrected `d9a11fbf` Radio Tile type: choice differs (expected ['60547455-9b00-432e-81f4-38548958e783'])
- p-001-becker-tile-uncorrected `4de79312` Freetext What are the dimensions of the narrowest and lowest passage on the way to the room where the new heat pump's indoor unit will stand?: status missing (expected filled); text lacks ['72']
- p-001-becker-tile-uncorrected `a2aa5384` Radio How far is the heat pump's location from neighbouring buildings?: status needs_human (expected filled); choice differs (expected ['0fd29168-7a9e-402f-ad51-bdda3d772d14'])
- p-001-becker-tile-uncorrected `28e68255` Freetext Meter location: status missing (expected filled); text lacks ['stairs']
- p-001-becker-tile-uncorrected `56a5c6e3` Freetext Meter location: status missing (expected filled); text lacks ['stairs']
- p-001-becker-tile-uncorrected `4e92c68d` Freetext If meters are merged: both meter numbers: status needs_human (expected filled); text lacks ['1ESY1161204937', '1EMH0015882306']
- p-001-becker-tile-uncorrected `bbb6898c` Radio Meters need merging?: status missing (expected filled); choice differs (expected ['b80281f3-482d-4baa-8ea5-0c14f78bcadc'])
- p-001-becker-tile-uncorrected `3f99f655` Radio Apply for a meter?: status missing (expected filled); choice differs (expected ['5770760e-0531-43c7-93b8-356842e7e52e'])
- p-002-hoffmann-distance-6m20 `5dd345d5` Image Wall penetration, outside: slots tp 1 fp 1 fn 0
- p-002-hoffmann-distance-6m20 `bbb6898c` Radio Meters need merging?: status not_applicable (expected filled); choice differs (expected ['7a6cd366-e365-4625-8d57-0d5083ed54fd'])
- p-002-hoffmann-distance-6m20 `c72e7218` Radio Meter change needed?: status not_applicable (expected filled); choice differs (expected ['79565e30-ddba-4d23-8c30-919750cdd168'])
- p-003-fischer-no-meter-walkthrough `8386b490` Image Photo of a roof tile: slots tp 2 fp 2 fn 0
- p-003-fischer-no-meter-walkthrough `aeea755f` Freetext More information about the hot water: text lacks ['300']
- p-003-fischer-no-meter-walkthrough `4de79312` Freetext What are the dimensions of the narrowest and lowest passage on the way to the room where the new heat pump's indoor unit will stand?: status missing (expected filled); text lacks ['76']
- p-003-fischer-no-meter-walkthrough `0c08e347` Radio Existing PV system (incl. balcony solar): status needs_human (expected filled); choice differs (expected ['3ce3e0ff-d955-4e79-ab40-d9734e8a7678'])
- s-001-sommer-gas-to-heatpump `9b1143a1` Image Photos of the meter cabinet: slots tp 1 fp 1 fn 0
- s-001-sommer-gas-to-heatpump `5dd345d5` Image Wall penetration, outside: slots tp 1 fp 1 fn 0
- s-001-sommer-gas-to-heatpump `4de79312` Freetext What are the dimensions of the narrowest and lowest passage on the way to the room where the new heat pump's indoor unit will stand?: status missing (expected filled); text lacks ['68']
- s-001-sommer-gas-to-heatpump `56a5c6e3` Freetext Meter location: status missing (expected filled); text lacks ['laundry']
- s-001-sommer-gas-to-heatpump `28e68255` Freetext Meter location: status missing (expected filled); text lacks ['laundry']
- s-001-sommer-gas-to-heatpump `bbb6898c` Radio Meters need merging?: status missing (expected filled); choice differs (expected ['7a6cd366-e365-4625-8d57-0d5083ed54fd'])
- s-002-brandl-farmhouse-pv-wallbox `8386b490` Image Photo of a roof tile: slots tp 1 fp 1 fn 0
- s-002-brandl-farmhouse-pv-wallbox `9b1143a1` Image Photos of the meter cabinet: slots tp 1 fp 1 fn 0
- s-002-brandl-farmhouse-pv-wallbox `f2e029d6` Radio Ownership: status missing (expected filled); choice differs (expected ['bb8e651a-8ac4-492d-8c14-71aaee98c515'])
- v-001-hoffmann-voice-memo `5dd345d5` Image Wall penetration, outside: slots tp 1 fp 1 fn 0
- v-001-hoffmann-voice-memo `bbb6898c` Radio Meters need merging?: status not_applicable (expected filled); choice differs (expected ['7a6cd366-e365-4625-8d57-0d5083ed54fd'])
- v-001-hoffmann-voice-memo `c72e7218` Radio Meter change needed?: status not_applicable (expected filled); choice differs (expected ['79565e30-ddba-4d23-8c30-919750cdd168'])
- x-001-hoffmann-other-checklist `af9e00d9` Image Where will the outdoor unit stand?: status needs_human (expected filled); slots tp 0 fp 0 fn 1
- x-001-hoffmann-other-checklist `96c51017` Radio Distance from the outdoor unit to the nearest neighbouring building: status needs_human (expected filled); choice differs (expected ['f65fcab2-c920-4dfe-839e-25339a3d4519'])
- x-001-hoffmann-other-checklist `19647019` Image Core hole, outside wall: status needs_human (expected filled); slots tp 0 fp 0 fn 1
- x-001-hoffmann-other-checklist `ba56b078` Radio Solar thermal collectors on the roof?: status needs_human (expected filled); choice differs (expected ['ef34a657-d806-4a24-bf08-ab77c00e5bba'])
- x-001-hoffmann-other-checklist `03175e88` Image Solar thermal collectors, photos: status needs_human (expected filled); slots tp 0 fp 0 fn 2
- x-001-hoffmann-other-checklist `bff35e47` Checkbox Where does the hot water come from?: status needs_human (expected filled); choice differs (expected ['010b4f11-86a0-417b-a6b1-e1e376deded4', '056a77b3-cdd4-49ab-afab-e73df53d4dc2'])
- x-001-hoffmann-other-checklist `11c1337e` Freetext Notes on the hot water: status needs_human (expected filled); text lacks ['300']
- x-001-hoffmann-other-checklist `b1f70dc7` Freetext Narrowest and lowest point on the way to the boiler room (width x height): status needs_human (expected filled); text lacks ['71']
- x-001-hoffmann-other-checklist `a503f389` Image Existing heating: slots tp 0 fp 0 fn 3
- x-001-hoffmann-other-checklist `97c893bb` Image Indoor unit spot: status needs_human (expected filled); slots tp 0 fp 0 fn 1
- x-001-hoffmann-other-checklist `2c31767e` Image Core hole, inside wall: status needs_human (expected filled); slots tp 0 fp 0 fn 1
- x-001-hoffmann-other-checklist `c4a9466a` Freetext Where is the electricity meter?: status needs_human (expected filled); text lacks ['hall']
- x-001-hoffmann-other-checklist `af9ae778` Freetext Electricity meter number: status needs_human (expected filled); text lacks ['1ITR0057214869']
- x-001-hoffmann-other-checklist `5296be0e` Image Meter cabinet, door open: slots tp 1 fp 1 fn 0
- x-001-hoffmann-other-checklist `702beed0` Radio Does the meter have to be swapped?: status needs_human (expected filled); choice differs (expected ['472c0bfd-f114-4c2e-8abf-85298446c563'])
- x-001-hoffmann-other-checklist `1da6d84a` Radio Do several meters need to be merged?: status needs_human (expected filled); choice differs (expected ['c090dce3-4b97-4499-a7f5-75fe4e0af101'])
- x-001-hoffmann-other-checklist `1e78ed2e` Freetext Both meter numbers (only if meters are merged): status needs_human (expected not_applicable)
- x-001-hoffmann-other-checklist `a536dc50` Image Feed-in meter photo (2.8.0): status needs_human (expected not_applicable)
- x-001-hoffmann-other-checklist `eb6ce525` Radio How does the heat pump connect to the control box?: status needs_human (expected filled); choice differs (expected ['4c044463-2546-4b93-9549-33b99f012520'])
- x-001-hoffmann-other-checklist `1ff53ebe` Radio Should a second meter be applied for?: status needs_human (expected filled); choice differs (expected ['e986c027-6f95-40fd-963a-738908fe1e9d'])
- x-001-hoffmann-other-checklist `8042518b` Freetext Date of birth of the contract holder: status needs_human (expected filled); text lacks ['1946']

## Missed flags

- c-002-becker-hp-pv: light well
- c-002-becker-hp-pv: ceiling
- c-003-fischer-pv-battery-hp: passage
- p-001-becker-tile-uncorrected: light well
- p-001-becker-tile-uncorrected: ceiling
- p-003-fischer-no-meter-walkthrough: balcony
- x-001-hoffmann-other-checklist: nameplate
- x-001-hoffmann-other-checklist: collector
- x-001-hoffmann-other-checklist: neighbour

## Not answered

None.

## Output items not in the key (not scored)

- a-001-hedges-bad-photos: `1aa2942f` Photos of the roof surfaces (filled), `1de0a7b5` Is there a solar thermal system? (needs_human), `3a610b58` Other customer wishes (filled), `9e18fc3f` Meter cabinet replacement (missing), `aeea755f` More information about the hot water (needs_human), `b3d365c5` Scaffolding area (filled), `ba7ef50f` More information about the outdoor area (missing), `bbb6898c` Meters need merging? (missing), `c492d8da` More information about the building (needs_human), `c72e7218` Meter change needed? (missing), `f2e029d6` Ownership (filled), `f2efc498` Anything else noticeable (filled)
- c-001-hoffmann-heatpump: `02312763` Meter number (not_applicable), `025b3032` Photo quality check (needs_human), `04111cdb` Customer's date of birth (not_applicable), `05b94107` Photo of meter 2.8.0 (readable meter number and reading) (not_applicable), `0c08e347` Existing PV system (incl. balcony solar) (not_applicable), `148134d0` Photo quality check (not_applicable), `1aa2942f` Photos of the roof surfaces (not_applicable), `2541a74d` Photo of meter 1.8.0 (readable meter number and reading) (not_applicable), `28e68255` Meter location (not_applicable), `2dd18f63` Photo of the service connection box (not_applicable), `3a610b58` Other customer wishes (not_applicable), `493519fa` Option for reduced grid fees (§ 14a EnWG) (missing), `5b22bc4f` Option for reduced grid fees (§ 14a EnWG) (not_applicable), `6c27d96c` Desired system size in kWp (not_applicable), `8386b490` Photo of a roof tile (not_applicable), `8725cdfd` Photo of meter 1.8.0 (readable meter number and reading) (needs_human), `95a7efc3` Property type (not_applicable), `9b1143a1` Photos of the meter cabinet (not_applicable), `9e18fc3f` Meter cabinet replacement (not_applicable), `9e6950c6` When should the project be carried out? (not_applicable), `b3d365c5` Scaffolding area (not_applicable), `b5e75f13` Does the customer want smart energy management? (not_applicable), `b9ff8b42` Competing offer received? (not_applicable), `ba7ef50f` More information about the outdoor area (filled), `bd6aa2b7` Can scaffolding be put up? (not_applicable), `c492d8da` More information about the building (not_applicable), `c53e0089` Photo or file of the power of attorney (not_applicable), `d9a11fbf` Tile type (not_applicable), `ddae4772` Photo or file of the power of attorney (needs_human), `e38f2040` Is the building listed (heritage protection)? (not_applicable), `f2e029d6` Ownership (not_applicable), `f2efc498` Anything else noticeable (filled), `f44ea8c2` Connection to the control box (not_applicable), `f730f804` Details of the existing system (kWp, inverter type, year installed) (not_applicable), `faf31360` Roof pitch (not_applicable)
- c-002-becker-hp-pv: `025b3032` Photo quality check (needs_human), `05b94107` Photo of meter 2.8.0 (readable meter number and reading) (missing), `148134d0` Photo quality check (needs_human), `1aa2942f` Photos of the roof surfaces (filled), `1de0a7b5` Is there a solar thermal system? (needs_human), `2541a74d` Photo of meter 1.8.0 (readable meter number and reading) (needs_human), `2dd18f63` Photo of the service connection box (needs_human), `3a610b58` Other customer wishes (filled), `4a8e978c` Photos of the solar thermal system (missing), `8725cdfd` Photo of meter 1.8.0 (readable meter number and reading) (needs_human), `b9ff8b42` Competing offer received? (filled), `ba7ef50f` More information about the outdoor area (filled), `c492d8da` More information about the building (filled), `c53e0089` Photo or file of the power of attorney (needs_human), `ddae4772` Photo or file of the power of attorney (needs_human), `f2e029d6` Ownership (missing), `f2efc498` Anything else noticeable (filled), `f730f804` Details of the existing system (kWp, inverter type, year installed) (missing), `faf31360` Roof pitch (filled)
- c-003-fischer-pv-battery-hp: `025b3032` Photo quality check (needs_human), `05b94107` Photo of meter 2.8.0 (readable meter number and reading) (missing), `148134d0` Photo quality check (needs_human), `1aa2942f` Photos of the roof surfaces (filled), `2541a74d` Photo of meter 1.8.0 (readable meter number and reading) (needs_human), `2dd18f63` Photo of the service connection box (needs_human), `3a610b58` Other customer wishes (filled), `3f99f655` Apply for a meter? (missing), `5dd345d5` Wall penetration, outside (missing), `7715652d` Location of the new heat pump's indoor unit (filled), `8725cdfd` Photo of meter 1.8.0 (readable meter number and reading) (needs_human), `95a7efc3` Property type (filled), `aaa8f15f` Heat pump location outdoors (filled), `b9ff8b42` Competing offer received? (missing), `ba7ef50f` More information about the outdoor area (filled), `c492d8da` More information about the building (filled), `c53e0089` Photo or file of the power of attorney (needs_human), `d9a11fbf` Tile type (conflict), `ddae4772` Photo or file of the power of attorney (needs_human), `f2e029d6` Ownership (missing), `f2efc498` Anything else noticeable (filled), `f730f804` Details of the existing system (kWp, inverter type, year installed) (filled), `faf31360` Roof pitch (missing)
- p-001-becker-tile-uncorrected: `025b3032` Photo quality check (needs_human), `05b94107` Photo of meter 2.8.0 (readable meter number and reading) (missing), `148134d0` Photo quality check (needs_human), `1aa2942f` Photos of the roof surfaces (filled), `1de0a7b5` Is there a solar thermal system? (needs_human), `2541a74d` Photo of meter 1.8.0 (readable meter number and reading) (needs_human), `2dd18f63` Photo of the service connection box (needs_human), `3a610b58` Other customer wishes (filled), `4a8e978c` Photos of the solar thermal system (missing), `8725cdfd` Photo of meter 1.8.0 (readable meter number and reading) (needs_human), `b9ff8b42` Competing offer received? (filled), `ba7ef50f` More information about the outdoor area (filled), `c492d8da` More information about the building (filled), `c53e0089` Photo or file of the power of attorney (needs_human), `ddae4772` Photo or file of the power of attorney (needs_human), `f2e029d6` Ownership (missing), `f2efc498` Anything else noticeable (filled), `f730f804` Details of the existing system (kWp, inverter type, year installed) (missing), `faf31360` Roof pitch (filled)
- p-002-hoffmann-distance-6m20: `02312763` Meter number (not_applicable), `025b3032` Photo quality check (needs_human), `04111cdb` Customer's date of birth (not_applicable), `05b94107` Photo of meter 2.8.0 (readable meter number and reading) (not_applicable), `0c08e347` Existing PV system (incl. balcony solar) (not_applicable), `148134d0` Photo quality check (not_applicable), `1aa2942f` Photos of the roof surfaces (not_applicable), `2541a74d` Photo of meter 1.8.0 (readable meter number and reading) (not_applicable), `28e68255` Meter location (not_applicable), `2dd18f63` Photo of the service connection box (not_applicable), `3a610b58` Other customer wishes (not_applicable), `493519fa` Option for reduced grid fees (§ 14a EnWG) (missing), `5b22bc4f` Option for reduced grid fees (§ 14a EnWG) (not_applicable), `6c27d96c` Desired system size in kWp (not_applicable), `8386b490` Photo of a roof tile (not_applicable), `8725cdfd` Photo of meter 1.8.0 (readable meter number and reading) (needs_human), `95a7efc3` Property type (not_applicable), `9b1143a1` Photos of the meter cabinet (not_applicable), `9e18fc3f` Meter cabinet replacement (not_applicable), `9e6950c6` When should the project be carried out? (not_applicable), `b3d365c5` Scaffolding area (not_applicable), `b5e75f13` Does the customer want smart energy management? (not_applicable), `b9ff8b42` Competing offer received? (not_applicable), `ba7ef50f` More information about the outdoor area (filled), `bd6aa2b7` Can scaffolding be put up? (not_applicable), `c492d8da` More information about the building (not_applicable), `c53e0089` Photo or file of the power of attorney (not_applicable), `d9a11fbf` Tile type (not_applicable), `ddae4772` Photo or file of the power of attorney (needs_human), `e38f2040` Is the building listed (heritage protection)? (not_applicable), `f2e029d6` Ownership (not_applicable), `f2efc498` Anything else noticeable (filled), `f44ea8c2` Connection to the control box (not_applicable), `f730f804` Details of the existing system (kWp, inverter type, year installed) (not_applicable), `faf31360` Roof pitch (not_applicable)
- p-003-fischer-no-meter-walkthrough: `025b3032` Photo quality check (needs_human), `05b94107` Photo of meter 2.8.0 (readable meter number and reading) (missing), `148134d0` Photo quality check (needs_human), `1aa2942f` Photos of the roof surfaces (filled), `2541a74d` Photo of meter 1.8.0 (readable meter number and reading) (missing), `2dd18f63` Photo of the service connection box (missing), `3a610b58` Other customer wishes (filled), `5dd345d5` Wall penetration, outside (missing), `7715652d` Location of the new heat pump's indoor unit (filled), `8725cdfd` Photo of meter 1.8.0 (readable meter number and reading) (missing), `95a7efc3` Property type (filled), `aaa8f15f` Heat pump location outdoors (filled), `b9ff8b42` Competing offer received? (missing), `ba7ef50f` More information about the outdoor area (filled), `c492d8da` More information about the building (filled), `c53e0089` Photo or file of the power of attorney (needs_human), `d9a11fbf` Tile type (conflict), `ddae4772` Photo or file of the power of attorney (needs_human), `f2e029d6` Ownership (missing), `f2efc498` Anything else noticeable (filled), `f730f804` Details of the existing system (kWp, inverter type, year installed) (missing), `faf31360` Roof pitch (missing)
- s-001-sommer-gas-to-heatpump: `025b3032` Photo quality check (needs_human), `148134d0` Photo quality check (needs_human), `1aa2942f` Photos of the roof surfaces (missing), `2541a74d` Photo of meter 1.8.0 (readable meter number and reading) (needs_human), `2dd18f63` Photo of the service connection box (needs_human), `3a610b58` Other customer wishes (filled), `4a8e978c` Photos of the solar thermal system (not_applicable), `5b22bc4f` Option for reduced grid fees (§ 14a EnWG) (filled), `6c27d96c` Desired system size in kWp (missing), `8386b490` Photo of a roof tile (missing), `8725cdfd` Photo of meter 1.8.0 (readable meter number and reading) (needs_human), `b3d365c5` Scaffolding area (filled), `b5e75f13` Does the customer want smart energy management? (missing), `ba7ef50f` More information about the outdoor area (filled), `bd6aa2b7` Can scaffolding be put up? (filled), `c492d8da` More information about the building (filled), `d9a11fbf` Tile type (missing), `f2efc498` Anything else noticeable (filled), `f44ea8c2` Connection to the control box (filled), `faf31360` Roof pitch (missing)
- s-002-brandl-farmhouse-pv-wallbox: `025b3032` Photo quality check (not_applicable), `148134d0` Photo quality check (needs_human), `1aa2942f` Photos of the roof surfaces (filled), `1c1070c9` Photos of the current heating system (not_applicable), `1de0a7b5` Is there a solar thermal system? (not_applicable), `2541a74d` Photo of meter 1.8.0 (readable meter number and reading) (needs_human), `2dd18f63` Photo of the service connection box (missing), `409f7ad8` Wall penetration, inside (not_applicable), `4a8e978c` Photos of the solar thermal system (not_applicable), `56a5c6e3` Meter location (not_applicable), `5dd345d5` Wall penetration, outside (not_applicable), `7715652d` Location of the new heat pump's indoor unit (not_applicable), `8725cdfd` Photo of meter 1.8.0 (readable meter number and reading) (not_applicable), `8d990f28` Meter number (not_applicable), `aaa8f15f` Heat pump location outdoors (not_applicable), `aeea755f` More information about the hot water (not_applicable), `b3d365c5` Scaffolding area (filled), `b4da743f` How is hot water supplied? (not_applicable), `ba7ef50f` More information about the outdoor area (not_applicable), `c492d8da` More information about the building (filled), `c72e7218` Meter change needed? (missing), `f2efc498` Anything else noticeable (not_applicable)
- v-001-hoffmann-voice-memo: `02312763` Meter number (not_applicable), `025b3032` Photo quality check (needs_human), `04111cdb` Customer's date of birth (not_applicable), `05b94107` Photo of meter 2.8.0 (readable meter number and reading) (not_applicable), `0c08e347` Existing PV system (incl. balcony solar) (not_applicable), `148134d0` Photo quality check (not_applicable), `1aa2942f` Photos of the roof surfaces (not_applicable), `2541a74d` Photo of meter 1.8.0 (readable meter number and reading) (not_applicable), `28e68255` Meter location (not_applicable), `2dd18f63` Photo of the service connection box (not_applicable), `3a610b58` Other customer wishes (not_applicable), `5b22bc4f` Option for reduced grid fees (§ 14a EnWG) (not_applicable), `6c27d96c` Desired system size in kWp (not_applicable), `8386b490` Photo of a roof tile (not_applicable), `8725cdfd` Photo of meter 1.8.0 (readable meter number and reading) (needs_human), `95a7efc3` Property type (not_applicable), `9b1143a1` Photos of the meter cabinet (not_applicable), `9e18fc3f` Meter cabinet replacement (not_applicable), `9e6950c6` When should the project be carried out? (not_applicable), `b3d365c5` Scaffolding area (not_applicable), `b5e75f13` Does the customer want smart energy management? (not_applicable), `b9ff8b42` Competing offer received? (not_applicable), `ba7ef50f` More information about the outdoor area (filled), `bd6aa2b7` Can scaffolding be put up? (not_applicable), `c492d8da` More information about the building (not_applicable), `c53e0089` Photo or file of the power of attorney (not_applicable), `d9a11fbf` Tile type (not_applicable), `ddae4772` Photo or file of the power of attorney (needs_human), `e38f2040` Is the building listed (heritage protection)? (not_applicable), `f2e029d6` Ownership (not_applicable), `f2efc498` Anything else noticeable (filled), `f44ea8c2` Connection to the control box (not_applicable), `f730f804` Details of the existing system (kWp, inverter type, year installed) (not_applicable), `faf31360` Roof pitch (not_applicable)
- x-001-hoffmann-other-checklist: `01765b6a` Existing PV system (balcony solar included)? (needs_human)

## Invalid evidence

None.
