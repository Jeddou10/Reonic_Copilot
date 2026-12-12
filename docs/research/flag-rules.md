# Flag rules (C5): research and design

**Target.** Stage 9: Fact Store claims, the item-topic map and the slot placements go in. Planner flags and follow-ups come out (`Flag`, `FollowUp` in `contracts/filled_checklist.schema.json`). Success means a higher flag recall on the eval, 0 inventions, 100% valid evidence, no model call, and $0.

**What we have.** The DOMAIN flag table. Topics already carry flag ids in `contracts/topics.json` (`asbestos`, `meter_cabinet_replacement`, `main_fuse_unknown`, `no_hot_water_tank`, `access_too_narrow`, `outdoor_unit_close_to_neighbour`). From photo facts alone, cached runs already hold:
- the meter cabinet replacement inferred from condition signs (c-001, c-002, s-001);
- a closed service connection box (s-001, a-001, c-002);
- distances to the neighbour (c-001 3 m, s-001 2.5 m);
- an asbestos conflict (c-002);
- a tile type conflict (c-002).

The answer keys list 40 expected flags; 15 were raised before this stage.

**Failure modes.**
- Stating an unsure reading as fact. A single photo read of a fuse rating is `needs_human`, so the flag says "not confirmed".
- Firing for a product the customer declined.
- A flag the planner can't trace. Every flag cites the facts behind it, and grounding checks them.
- Linking only to transcript items when the evidence is a photo. The flag is also linked to the photo items that hold its evidence photos.

**Model-call gate.** Rung 1, plain code. Each rule is a small decision over a typed claim, and nothing needs judgement.

**Thresholds.** Tower indoor units are about 60 cm wide, 62–68 cm deep and 1.7–2.0 m tall ([Clivet Hydro-Split Tower](https://www.clivet.com/products/home-solutions/heat-pump/hydro-split-tower), [Ecoforest ecoAIR data sheet](https://ecoforest.com/academy/wp-content/uploads/2024/08/DS_Ecoforest_ecoAIR_EN_v2024_01.pdf)). That gives a passage limit of under 70 cm wide or 180 cm high; this is a guess to confirm with a Reonic installer. The neighbour limit is under 10 m, from the checklist buckets "<5" and "5-10".

**Review.** An independent audit found 9 defects, all fixed with a regression test each:
- a silent rule hid a dispute on its topic;
- wording stated disputed values as fact;
- the wallbox scope topic was wrong;
- missing-evidence questions became follow-ups before transcript facts exist;
- resolver notes were shown as questions.

**Result (cache-only eval, $0).** Flag recall went from 15/40 to 25/40, with 0 inventions and evidence at 100%. The remaining misses mostly need transcript facts (C2): collector count, light well, ceiling, balcony, solar thermal. Others are known limits: x-001's reworded titles, and s-002's roof read as beaver tail instead of fibre cement.
