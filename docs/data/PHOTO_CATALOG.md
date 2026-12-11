# Photo catalog (site-visit images)

These labels were written by hand by an AI reviewer that looked at each of the 48 AI-generated images in `data/raw/images/`. They are best-effort descriptions, not verified ground truth. **A human must double-check them before they are used as ground truth** (for example for evaluation). File names do not describe content. Distances, tile types and fuel types are visual estimates.

Machine-readable version: `data/catalog/photos.json`.

## Images per category

| Category | Count |
|---|---|
| roof_overview | 9 |
| meter_cabinet_open | 8 |
| heating_system | 4 |
| hp_outdoor_location | 4 |
| meter_reading | 4 |
| roof_tile_closeup | 4 |
| hp_indoor_location | 3 |
| scaffolding_area | 3 |
| service_connection_box | 3 |
| solar_thermal | 2 |
| hot_water_heater | 1 |
| other | 1 |
| wall_penetration_inside | 1 |
| wall_penetration_outside | 1 |
| **Total** | **48** |

## All images

File names are shortened: drop the `Gemini_Generated_Image_` prefix and the `.jpeg` suffix.

| File | Category | Description | Slot(s) | Quality issues | Red flags |
|---|---|---|---|---|---|
| 2lwd9u2lwd9u2lwd | heating_system | Old floor-standing (oil?) boiler with burner, tanks behind wall | Current heating | none | Old boiler; Oil tanks present (removal/disposal to plan) |
| lzqddulzqddulzqd | heating_system | Old wall-hung gas boiler + rusty hot-water cylinder | Current heating | none | Old, heavily corroded hot-water cylinder |
| xue694xue694xue6 | heating_system | Wall-hung gas boiler + hot-water cylinder + gas meter | Current heating | none | none |
| y6e1xey6e1xey6e1 | heating_system | Modern wall-hung boiler in kitchen cabinet; label blurred | Current heating | blur, partial_view | Model label deliberately blurred (no nameplate data); Boiler in kitchen cabinet: limited space |
| vytndzvytndzvytn | hot_water_heater | Electric instantaneous water heater under washbasin | Current heating | none | No hot-water storage tank (instantaneous heater) |
| 3pcwxa3pcwxa3pcw | hp_indoor_location | Basement room with free tiled floor, boiler partly visible at edge | HP indoor location | dark, partial_view | none |
| b30evsb30evsb30e | hp_indoor_location | Basement with old boiler and free tiled floor area; boot in frame | HP indoor location, Current heating | obstructed | No hot-water storage tank visible |
| dp3avydp3avydp3a | hp_indoor_location | Cluttered basement with wall-hung boiler; little free space | HP indoor location, Current heating | dark, obstructed | Cluttered / narrow installation room; No hot-water storage tank visible |
| 5cq8xi5cq8xi5cq8 | hp_outdoor_location | Side lawn along house wall, fence, neighbours behind | HP outdoor location, Scaffolding | none | none |
| nae5z2nae5z2nae5 | hp_outdoor_location | Terrace corner, object hidden under tarp, chairs, pot | HP outdoor location | obstructed | Object hidden under tarpaulin (unknown: could be equipment); Location cluttered with furniture |
| o3qo1so3qo1so3qo | hp_outdoor_location | Very narrow passage between houses, bin, wall holes | HP outdoor location, Scaffolding, Wall pen. outside | none | Narrow passage (access, scaffolding, HP noise distance); Heat pump distance to neighbour <5m; Existing unsealed wall openings |
| qodve7qodve7qodv | hp_outdoor_location | Side lawn with stakes marking planned HP spot near fence | HP outdoor location | none | Planned HP spot close to property boundary (distance rules) |
| 1l7ird1l7ird1l7i | meter_cabinet_open | Old steel cabinet, wooden board, Ferraris meter, 4 screw fuses | Open meter cabinet | none | Outdated meter cabinet (wooden board, screw fuses); Messy / unsecured wiring |
| 299wuk299wuk299w | meter_cabinet_open | Beige plastic cabinet, Ferraris meter + MCBs, messy wiring | Open meter cabinet | reflection | Messy / unsecured wiring |
| dick59dick59dick | meter_cabinet_open | Modern cabinet, electronic meter, MCBs; lower section covered | Open meter cabinet | partial_view | Lower section covered: main fuse rating hidden behind cover; No visible free meter space |
| hsizg1hsizg1hsiz | meter_cabinet_open | Very old cabinet: wooden board, round Ferraris meter, screw fuses | Open meter cabinet | dark | Outdated meter cabinet (wooden board, screw fuses); Deteriorated / frayed wiring (safety) |
| jjtt1yjjtt1yjjtt | meter_cabinet_open | Old cabinet, wooden board, 8 screw fuses, Ferraris + electronic meter | Open meter cabinet | obstructed, reflection | Outdated meter cabinet (wooden board, screw fuses); Mixed old/new installation |
| qej4l7qej4l7qej4 | meter_cabinet_open | Modern cabinet, full view, lower section covered | Open meter cabinet | partial_view | Lower section covered: main fuse rating hidden behind cover; No visible free meter space |
| rmd9u5rmd9u5rmd9 | meter_cabinet_open | Small hallway cabinet, one e-meter, lower part closed, coats | Open meter cabinet | obstructed, partial_view | Lower compartment closed: main fuse / connection area hidden; Cabinet partly blocked by coats |
| sevd9xsevd9xsevd | meter_cabinet_open | New cabinet with free meter slot; boots in frame | Open meter cabinet | obstructed | none |
| 7fn4l17fn4l17fn4 | meter_reading | Electronic meter LCD: 1.8.0 = 48312.7 kWh | Meter 1.8.0 (PV), Meter 1.8.0 (HP) | reflection | none |
| a7y88la7y88la7y8 | meter_reading | Ferraris meter close-up: 27519.4 kWh, 5(60)A | Meter 1.8.0 (PV), Meter 1.8.0 (HP) | blur | Old Ferraris meter with screw fuses |
| dojgfxdojgfxdojg | meter_reading | eBZ electronic meter, display unreadable due to glare | Meter 1.8.0 (PV), Meter 1.8.0 (HP) | reflection, obstructed | Meter reading not legible (glare) |
| r6syotr6syotr6sy | meter_reading | Electronic meter LCD: 1.8.0 = 48312.7 kWh (clean) | Meter 1.8.0 (PV), Meter 1.8.0 (HP) | none | none |
| lqvh9llqvh9llqvh | wallbox | Garage with installed EV wallbox and car | none | none | none |
| 1q04fs1q04fs1q04 | roof_overview | House with 8 PV-looking modules on concrete-tile roof, chimney | Roof to cover, Roof not to cover | none | Existing PV array on roof (reduces free area; check meter/registration); Chimney on roof |
| 2ev91n2ev91n2ev9 | roof_overview | House front, roof heavily shaded/obstructed by large tree, dormer | Roof not to cover, Scaffolding | obstructed, partial_view | Heavy shading from large tree; Dormer on roof; Roof largely hidden by tree |
| 6rqpx36rqpx36rqp | roof_overview | Street view, dark tiled roof, chimney, 2 skylights | Roof to cover, Roof not to cover, Scaffolding | none | Chimney on roof; Two roof windows (skylights) |
| 89lk0k89lk0k89lk | roof_overview | Gravel flat roof from ladder top, vent pipe, roof hatch | Roof to cover, Roof not to cover | partial_view | Flat roof: needs different mounting (ballast/static check); Roof obstacles: vent pipe and roof hatch |
| fyapcnfyapcnfyap | roof_overview | Finger + blur + sun flare over old house roof | none | finger, blur, overexposed | Unusable photo: retake required |
| g965f0g965f0g965 | roof_overview | Rear view, red clay roof, dormer, satellite dish | Roof to cover, Roof not to cover, Scaffolding | none | Satellite dish on roof; Dormer on roof |
| j2dsl7j2dsl7j2ds | roof_overview | Corrugated fibre-cement roof (asbestos suspect) | Roof not to cover, Tile close-up | none | Corrugated fibre-cement roof: possible asbestos (do not drill/walk; needs assessment); Vent pipe on roof |
| lvx4omlvx4omlvx4 | roof_overview | Street view, chimney, 3 skylights, balcony | Roof to cover, Roof not to cover, Scaffolding | none | Chimney on roof; Three roof windows (skylights) |
| qonin4qonin4qoni | roof_overview | Half-timbered house, old clay roof, overhead line roof mast | Roof to cover, Roof not to cover | blur, partial_view | Overhead service connection via roof mast (roof stand); Half-timbered building: possible heritage protection; Old roof with moss |
| n3dyrxn3dyrxn3dy | roof_tile_closeup | Beaver-tail clay tiles, cracked tiles, moss | Tile close-up | none | Cracked / broken tiles; Brittle old tiles (breakage risk during mounting) |
| qsucfrqsucfrqsuc | roof_tile_closeup | Beaver-tail tile close-up, one cracked tile | Tile close-up | none | Cracked tile; Brittle old tiles |
| ud0zlwud0zlwud0z | roof_tile_closeup | Concrete pan tile close-up at eaves | Tile close-up | none | none |
| x5hsetx5hsetx5hs | roof_tile_closeup | Concrete pan tile close-up, worker's hand in frame | Tile close-up | obstructed | none |
| 63anpk63anpk63an | scaffolding_area | House side with conservatory on overgrown slope: hard scaffold access | Scaffolding | none | Difficult scaffolding access (slope, vegetation, rubble); Conservatory under eaves (scaffold/roof work over glass roof); Roof window on roof |
| boe3nlboe3nlboe3 | scaffolding_area | House side with wide paved path: easy scaffold access | Scaffolding, HP outdoor location | none | Roof window on roof |
| pg4729pg4729pg47 | scaffolding_area | House side with paved path and hedge | Scaffolding, HP outdoor location | none | Cracked render on facade |
| g9h527g9h527g9h5 | service_connection_box | Open service connection box with 3 NH fuses | none | partial_view | Service connection box open (sealed area exposed); Fuse ratings not legible; Rough wall breach around incoming cable |
| jqbxgmjqbxgmjqbx | service_connection_box | Open service connection box, label '3 x 35 A' | none | reflection | Service connection box open (sealed area exposed) |
| z587n9z587n9z587 | service_connection_box | Closed service connection box in dark basement; no PV sticker | Service conn. box closed | dark, obstructed | No PV sticker visible on service connection box; Main fuse rating not visible (box closed) |
| 7y7qae7y7qae7y7q | solar_thermal | House with 2 solar thermal collectors + copper pipes, chimney | Solar thermal, Roof to cover, Roof not to cover | none | Existing solar thermal system on roof (keep or dismantle? reduces free area); Chimney on roof |
| n1y805n1y805n1y8 | solar_thermal | 2 solar thermal collectors, exposed copper pipes | Solar thermal | none | Existing solar thermal system on roof; Damaged pipe insulation |
| ts3bdcts3bdcts3b | wall_penetration_inside | Inside wall with pencil cross for wall penetration | Wall pen. inside | none | none |
| djus69djus69djus | wall_penetration_outside | Exterior wall with chalk cross for core drill + existing pipe hole | Wall pen. outside | none | Rough unsealed existing wall penetration |

## Interesting test material

### Old vs new pairs / variants

- Meter cabinets, old to new: `hsizg1` (very old, wooden board, round Ferraris meter, screw fuses), `1l7ird` (old, wooden board, screw fuses), `jjtt1y` (half-modernised: wooden board + screw fuses + added electronic meter and breakers), `299wuk` (mid-age plastic cabinet, Ferraris meter + breakers), `dick59` / `qej4l7` (modern, same cabinet, two framings), `rmd9u5` (modern meter, small hallway cabinet), `sevd9x` (new, with free meter slot).
- Same house, PV vs solar thermal: `1q04fs` (8 PV-looking modules) vs `7y7qae` (2 solar thermal collectors). `n1y805` is a closer solar thermal view.
- Meter readings: `r6syot` (clean) and `7fn4l1` (slight glare) both show 1.8.0 = 48312.7 kWh; `a7y88l` is an old Ferraris counter (27519.4 kWh); `dojgfx` is unreadable (glare).
- Heating systems, old to newer: `2lwd9u` (old floor-standing, probably oil, with tanks), `b30evs` (old floor-standing boiler, free floor space), `lzqddu` / `xue694` (wall-hung gas boiler + hot-water cylinder), `y6e1xe` (modern wall-hung boiler in kitchen cabinet), `vytndz` (electric instantaneous water heater, no tank).
- Roof tile close-ups: beaver tail `n3dyrx` / `qsucfr` vs concrete pan tile `ud0zlw` / `x5hset` vs corrugated fibre-cement `j2dsl7`.
- Scaffolding/outdoor access, easy vs hard: `boe3nl`, `pg4729` (paved path) vs `63anpk` (overgrown slope + conservatory), `o3qo1s` (very narrow passage).
- Wall penetration: `djus69` (outside, chalk cross) and `ts3bdc` (inside, pencil cross).

### Deliberately bad photos

- `fyapcn`: finger in frame, out of focus, sun flare (unusable).
- `dojgfx`: meter display washed out by reflection (reading impossible).
- `z587n9`: very dark, boot in frame.
- `hsizg1`, `dp3avy`, `3pcwxa`: dark/dim basements (still recognisable).
- `a7y88l`: motion-blurred meter disc (digits readable).
- `qonin4`, `y6e1xe`: artificially blurred side thirds (composited frame); `y6e1xe` also has the model label blurred.
- Body parts/objects in frame: `b30evs`, `jjtt1y`, `sevd9x`, `z587n9` (boots), `x5hset` (worker's hand), `rmd9u5` (coats), `nae5z2` (tarp).
- Glare from bare bulbs: `299wuk`, `jjtt1y`, `jqbxgm` (minor), `7fn4l1` (minor on display).

### Asbestos candidates

- `j2dsl7`: corrugated fibre-cement roof sheets on an annex/garage. Always flag (possible asbestos).
- No other image shows fibre-cement sheets or slates that look like asbestos cement.

### Hidden or missing details

- Main fuse hidden behind a closed cover: `dick59`, `qej4l7` (lower section covered), `rmd9u5` (lower compartment closed and locked), `z587n9` (service connection box closed).
- Main fuse rating legible only in `jqbxgm` (label '3 x 35 A'). `g9h527` shows NH fuses but ratings are illegible.
- Service connection box closed but no PV sticker visible: `z587n9`.
- Object hidden under a tarpaulin at a possible HP spot: `nae5z2`.
- No hot-water tank: `vytndz` (instantaneous heater); no tank visible in `b30evs`, `dp3avy`, `y6e1xe`.
- Nameplates: no heating nameplate is legible in any image (`y6e1xe` label is blurred; other boiler stickers too small).
- Roof hidden by a tree: `2ev91n`.
- Overhead line with roof mast and half-timbered (possibly listed) building: `qonin4`.
- Meter serial numbers: never legible (blurred in `dojgfx`, not in frame elsewhere).

### Checklist slots with no matching photo

- **Nameplate of the current heating system** (`02baa8c8-cfca-40e3-a872-f7e2c1b1221e`): no photo.
- **Meter 2.8.0 reading** (`c7fb337b-54fe-4fa1-80a9-39bf2db2740b`): no photo.
- **Power of attorney document** (`e5d8e8bc-9bca-4106-be3b-8424e5bce0f4`): no photo.
- **Service connection box, closed, PV sticker visible** (`d9ccf6b2-9ec7-43bb-b41a-c7a26471bcd0`): only partly covered. `z587n9` shows a closed box but no PV sticker is visible.
- **Meter 1.8.0 reading (PV block / HP block)**: covered by `r6syot` / `7fn4l1` (same value), but there is no way to tell which meter belongs to which block.

### Slot coverage overview

| Slot | Part id | Candidate photos |
|---|---|---|
| Scaffolding area on every side of the house | `806a352f-7026-44bc-9101-d8dc8f9bd449` | 2ev91n2ev91n2ev9, 5cq8xi5cq8xi5cq8, 63anpk63anpk63an, 6rqpx36rqpx36rqp, boe3nlboe3nlboe3, g965f0g965f0g965, lvx4omlvx4omlvx4, o3qo1so3qo1so3qo, pg4729pg4729pg47 |
| Roof surfaces to cover | `842e9534-7f80-452a-b4af-4f8159b44e9a` | 1q04fs1q04fs1q04, 6rqpx36rqpx36rqp, 7y7qae7y7qae7y7q, 89lk0k89lk0k89lk, g965f0g965f0g965, lvx4omlvx4omlvx4, qonin4qonin4qoni |
| Roof surfaces not to cover | `c917b002-098d-4a22-bc66-b1846b33a641` | 1q04fs1q04fs1q04, 2ev91n2ev91n2ev9, 6rqpx36rqpx36rqp, 7y7qae7y7qae7y7q, 89lk0k89lk0k89lk, g965f0g965f0g965, j2dsl7j2dsl7j2ds, lvx4omlvx4omlvx4, qonin4qonin4qoni |
| Roof tile close-up | `a21f5534-2048-4635-9a47-4786677b58da` | j2dsl7j2dsl7j2ds, n3dyrxn3dyrxn3dy, qsucfrqsucfrqsuc, ud0zlwud0zlwud0z, x5hsetx5hsetx5hs |
| Open meter cabinet | `fc1b7bf0-dd6a-4ac6-9c5e-d78966699ce5` | 1l7ird1l7ird1l7i, 299wuk299wuk299w, dick59dick59dick, hsizg1hsizg1hsiz, jjtt1yjjtt1yjjtt, qej4l7qej4l7qej4, rmd9u5rmd9u5rmd9, sevd9xsevd9xsevd |
| Solar thermal system, outside view | `755742a1-44b7-4967-87e8-8d4a28a44bd9` | 7y7qae7y7qae7y7q, n1y805n1y805n1y8 |
| Current heating system | `a154952f-5a94-4b6b-b528-904b8e5683f7` | 2lwd9u2lwd9u2lwd, b30evsb30evsb30e, dp3avydp3avydp3a, lzqddulzqddulzqd, vytndzvytndzvytn, xue694xue694xue6, y6e1xey6e1xey6e1 |
| Nameplate of the current heating system | `02baa8c8-cfca-40e3-a872-f7e2c1b1221e` | none |
| Location of heat pump indoor unit | `30ec4aa4-f3d4-4958-adc6-c342358069c9` | 3pcwxa3pcwxa3pcw, b30evsb30evsb30e, dp3avydp3avydp3a |
| Wall penetration, inside | `7f133743-6191-4ac3-8edb-3cdb1310937b` | ts3bdcts3bdcts3b |
| Heat pump location outdoors with surroundings | `1d850399-40ad-4972-ac1e-cdada9ff973c` | 5cq8xi5cq8xi5cq8, boe3nlboe3nlboe3, nae5z2nae5z2nae5, o3qo1so3qo1so3qo, pg4729pg4729pg47, qodve7qodve7qodv |
| Wall penetration, outside | `401c890e-5d90-461d-98ee-d9b7073abbb9` | djus69djus69djus, o3qo1so3qo1so3qo |
| Meter 1.8.0 reading (PV block) | `99f5a523-c637-4204-a0f9-2b7cf5a1cb3f` | 7fn4l17fn4l17fn4, a7y88la7y88la7y8, dojgfxdojgfxdojg, r6syotr6syotr6sy |
| Meter 1.8.0 reading (HP block) | `c2cc9f8f-e808-45d9-aae5-762d7e284408` | 7fn4l17fn4l17fn4, a7y88la7y88la7y8, dojgfxdojgfxdojg, r6syotr6syotr6sy |
| Meter 2.8.0 reading | `c7fb337b-54fe-4fa1-80a9-39bf2db2740b` | none |
| Service connection box, closed, PV sticker visible | `d9ccf6b2-9ec7-43bb-b41a-c7a26471bcd0` | z587n9z587n9z587 |
| Power of attorney document | `e5d8e8bc-9bca-4106-be3b-8424e5bce0f4` | none |
