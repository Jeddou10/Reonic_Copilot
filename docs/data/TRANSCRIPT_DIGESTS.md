# Transcript digests (site-visit meetings)

## What these are

Three English transcripts of first-appointment site visits by a solar / heat-pump consultant at a customer's home, in `data/raw/transcripts/`:

| File | meetingName | Segments | Speakers |
|---|---|---|---|
| transcript-1.json | First appointment - heat pump and PV | 324 | 3 |
| transcript-2.json | First appointment - PV, battery and heat pump | 334 | 4 (one is a recorded video) |
| transcript-3.json | First appointment - replacing oil heating with a heat pump | 292 | 2 |

Format: `{"meetingName": str, "segments": [{"timeSeconds": float, "speaker": "Speaker N", "text": str}]}`. Speakers are unnamed labels. Below, segments are cited as `#index` (0-based position in `segments`) and sometimes `@timeSeconds`. Every recording runs from kitchen-table small talk, through a walk-through (boiler room, meter cabinet, outside, roof/drone), back to the numbers and price.

> **Warning:** These digests are one AI reviewer's reading of the transcripts. They are NOT ground truth. Spot-check every row against the JSON (index + verbatim quote are given for that purpose) before using any of it as evaluation labels. Confidence values are subjective. Checklist buckets (e.g. 10-15 kWp) are the reviewer's mapping of what was said, not something the speakers chose.

Confidence scale: **high** = stated explicitly and not contradicted later; **medium** = stated but hedged, inferred from context, or only the final value of a correction; **low** = indirect inference.

---

## Transcript 1 - "First appointment - heat pump and PV" (Becker household)

### (a) Summary
A consultant (team lead) visits a detached 1950s house, a former three-family house turned single-family home, currently heated by an undersized 2004 Vaillant gas boiler (24 kW, ~46,000 kWh gas/yr). He sizes a 19 kW heat pump (17.8 kW estimate), plus 10.8 kWp east-west PV with a 10 kWh battery with backup and an energy manager. The boiler room has a low ceiling (2.02 m), which means a special low tank, and the old meter cabinet must be fully replaced. Two active meters (main + forgotten attic meter) are to be merged. The wife arrives late, there is pushback on price (~62k after subsidy, they hoped for 40k), and the husband says no decision today and realistic installation only early next year.

### (b) Speakers
| Label | Probably | Evidence |
|---|---|---|
| Speaker 1 | Consultant / area team lead | #13 "I'm the team lead for this area"; does all measuring, photos and pricing |
| Speaker 2 | Homeowner (husband), addressed as Mr. Becker, first name Peter | #1 serves coffee; #175 "The rhubarb is my wife's."; #298 consultant "Okay, Mr. Becker."; #284 Speaker 3 says "Peter, does that matter right now?" and Speaker 2 answers #285 |
| Speaker 3 | Wife, joins at #242 (~23 min in) | #242 "Hello! Sorry, I'm late."; #244 "Somebody has to work when the husband has a day off."; #314 "The electricity contract is in my name." |

### (c) Checklist answers found
| Checklist question | Answer | Seg | Verbatim short quote | Conf. |
|---|---|---|---|---|
| PV desired system size | 10-15 kWp (planned 10.8 kWp: 24 x 450 W, east-west) | #222, #225 | "that's ten point eight kilowatt peak"; "Ten, eleven is plenty for us." | high (bucket edge: "ten" alone sits on the 7-10/10-15 border) |
| Smart energy management | Yes (energy manager included; customer agrees). Dynamic tariff explicitly rejected | #236, #237 | "And the energy manager is included."; "That, yes. That makes sense. Just not the stock exchange tariff." | high |
| Timeline | 4-6 months (corrects earlier "as soon as possible") | #12, #294, #295 | "Realistically, beginning of next year. So four, five, six months from now. Not before." | medium-high (final value; see Tricky spots) |
| Competing offer | Not yet; customer will collect other offers. Brother has a 25k offer (other house) | #290, #268 | "I'm getting more offers."; "My brother had an offer made. He's at twenty-five thousand." | medium |
| Other customer wishes | Battery yes; backup power important; no dynamic tariff; keep gas cooker; no EV / wallbox now; does not need whole roof covered; wanted offer + 2-month special offer with profitability calc and charts | #233, #235, #41, #124, #239-241, #225, #301 | "Yes. Definitely."; "That's important to me."; "The cooker we'd like to keep."; "No. Then you'd have to run a cable over to the garage. Not now." | high |
| Ownership | Owner & primary residence (bought it, lives there) | #81, #143, #145 | "We did that when we bought the place"; "Yes. Just us." | medium (owner explicit, primary residence implied) |
| Scaffolding possible | Yes: hedge side 1.50 m between wall and hedge; other side terrace paving | #189, #192 | "Between wall and hedge, one fifty. That's enough."; "They can stand on that, no problem." | high |
| More building info | Detached; built 1958/59; 250 m2 living + ~100 m2 unheated basement; 3 floors + basement; measured ceiling 2.54 m; walls not insulated; roof insulated 14-16 cm on rafters; basement ceiling 12 cm; wooden double-glazed windows; radiators only; wood tiled stove; attic barely heated | #61-85, #77 | "Fifties, I think. Fifty-eight, fifty-nine."; "Two hundred fifty square metres."; "Two fifty-four. Okay."; "No, the walls aren't insulated." | high (year medium) |
| Roof pitch | 28 degrees (drone); earlier guess ~25 | #208, #210 | "The drone says twenty-eight degrees." | high |
| Tile type | Frankfurt pan tile (concrete). Homeowner wrongly said beaver tail | #211, #212 | "These are concrete, Frankfurt pan tiles." | high |
| Meter cabinet replacement | Yes (old fuses, no space, 3,500 EUR) | #156, #158 | "Honestly, this whole cabinet has to go." | high |
| Hot water supply | Storage tank (160 L, boiler-heated) AND instantaneous heater (attic shower room) | #114, #116 | "That's a hundred and sixty litres, I think."; "Instantaneous heater." | high |
| Solar thermal | No (customer wanted it, consultant dissuaded; nothing on roof) | #23-25, #229 | "No, nothing here. Only at the company." | medium (no existing solar thermal is inferred) |
| More hot water info | 160 L sometimes runs out with visitors; attic instantaneous heater used only for guests; new hybrid tank planned | #118, #120, #121 | "When there are visitors it runs out sometimes." | high |
| Narrowest passage to boiler room | Stairs ~85 cm wide; door 72 cm wide x 1.92 m high (tight spot); room ceiling 2.02 m | #99, #100, #103 | "Seventy-two wide, and, um, one ninety-two high at the frame." | high |
| Noticeable in boiler room | Low ceiling 2.02 m means special low tank (+715 EUR); Vaillant 2004 24 kW undersized; gas connection stays for cooker; core hole ~15 cm above window to garden; ~7 m pipe run | #105, #107, #112, #125, #130-133 | "A normal buffer tank needs about two ten to stand up"; "Vaillant, two thousand four, twenty-four kilowatts." | high |
| Distance outdoor unit to neighbours | 10-20 m (paced ~14 m) | #180 | "About fourteen metres to their house." | high |
| More info outdoor area | Garden side behind boiler room; ground-mounted where the rhubarb is (preferred over wall bracket for noise); level ground, small foundation; light well nearby | #172-174, #183, #186 | "Where the rhubarb is."; "Ground is level, that's good." | high |
| Customer date of birth | 17 March 1966, of the WIFE (electricity contract holder), not the husband | #314-317 | "Seventeenth of March, nineteen sixty-six." | high |
| §14a EnWG module | Module 1 | #166, #167 | "Then module one." | high |
| Existing PV / balcony solar | No at this house. (Customer has 17 kWp and 83 kWp systems at his company, not relevant to this site) | #228, #229, #231 | "No, nothing here. Only at the company." | high |
| Meter number(s) | Main: 1ESY1161204937 (spelled out), reading 1.8.0 = 37,906, no 2.8.0. Attic: 1EMH0015882306 | #151, #153, #155 | "One E S Y, one one six one, two zero four nine three seven."; "One E M H, zero zero one five, eight eight two three zero six." | high (transcription of spelled characters, verify against photo) |
| Meter location | Hallway, under the basement stairs | #136 | "Out here in the hallway. Under the basement stairs." | high |
| Merged meters numbers / meters need merging | Yes, merge main + attic meter (customer first said only one active) | #147, #149, #150 | "Okay, so two active meters. Then we'd merge those into one." | high |
| Property type | Single-family (detached), formerly three-family | #78, #143, #144 | "So it's a single-family house now." | high |
| Meter change needed | Yes (grid operator installs two-way meter once PV is on) | #158 | "the grid operator swaps the meter for a two-way meter anyway" | high |
| Apply for a meter | No (module 1, no separate heat pump meter) | #166, #167 | "Then no separate meter for the heat pump. Noted." | high |

Additional facts that are not checklist items but useful: electricity ~2,700 kWh/yr at 37 ct (#43-44); gas 46,000 kWh, of which ~5-7k for cooking (#47, #52); heat load ~17.8 kW, 19 kW unit (#87); battery 10 kWh with island mode (#234); prices: HP 52,560 to 49,266 special, cabinet 3,500, low tank 715, PV+battery+scaffold 22,500, subsidy 12,880, ~62k all in (#254-264); group installation end of August (#293).

### (d) Not covered
Listed building; meter cabinet number (only meter numbers are read out); control box connection EEBUS vs relay; existing solar thermal is never asked directly; the date-of-birth holder is the wife, so no DOB for the husband.

### (e) Tricky spots
- **Timeline self-correction:** #12 "Honestly, as soon as possible. The old boiler is really struggling." vs #294 "Realistically, beginning of next year. So four, five, six months from now." A naive first-mention extractor gives ASAP; correct answer is 4-6 months.
- **Active meters correction:** #147 "Just the one." then #149 "Forgot about that." (attic meter). Correct answer: 2 active meters, merge needed.
- **Tile type correction across speakers:** homeowner #211 "They're beaver tails, I think." is corrected by the consultant #212 "No, those aren't beaver tails." Photo of the spare tile (#216, #218) should confirm Frankfurt pan.
- **Roof pitch correction by consultant:** #208 "Earlier I said about twenty-five, didn't I?" then 28 degrees from the drone (#210). Note the earlier "twenty-five" is not actually in the transcript before #208, so it was said off-record.
- **Ceiling height:** consultant guesses #68 "Ceilings, two forty-five or so?", homeowner vague #69 "Hm, not that high. Not that low either.", then measured #71 "Two fifty-four. Okay." Do not confuse with boiler room ceiling "two oh two" (#103).
- **Numbers in words:** "Fifty-eight, fifty-nine" (year), "one ninety-two" (1.92 m), "two oh two" (2.02 m), "Seventeen and eighty-three kilowatt peak" (#231, means two systems of 17 and 83 kWp at the company, not 17.83 kWp and not at this house), meter IDs spelled letter by letter.
- **Misleading small talk / sales talk:** "Fifty kilos" of coffee (#6); "twelve financings fell through" (#17); feed-in "seven cents" (#28); brother's 25k offer is for a different, smaller house (#268-273); rented four-unit house with 30-year-old oil heating, 385 m2, 6-7k litres oil (#306-308): a separate potential project, must not leak into this checklist; consultant first planned PV on the neighbour's roof (#204 "I planned it on the neighbour's roof.").
- **DOB trap:** #312 asks the husband ("Yours?"), #313 "Mine is the" is cut off, #314-316 the wife gives hers. The DOB belongs to Speaker 3.
- **Speaker 3 appears only at #242**, and repeats things already answered (rhubarb, noise).
- **Hedged statements:** 160 L "I think" (#114); roof insulation "Fourteen or sixteen centimetres, something like that" (#81); basement ceiling "Twelve centimetres, I think" (#83); 37 ct "I think" (#43).
- **Photos announced (evidence should exist):** old boiler whole (#109), nameplate (#110-112), indoor unit spot (#126), core hole from inside (#130) and outside (#171), meter cabinet open, retaken due to glare (#139-140), main meter with number and reading (#153), main fuse box closed (#162), outdoor unit spot with surroundings (#176), hedge side for scaffolders (#189), terrace (#192), drone pictures of both roof sides (#207), tile close-up (#216, #218).
- **Photo could contradict:** homeowner says beaver tail (photo says Frankfurt pan); homeowner says one active meter (photo of cabinet shows two running); boiler-room ceiling and door frame; whether the light well is near the unit spot.

### (f) Overlooked-issue candidates
- Old meter cabinet with old fuses and three meter slots (ex three-family house); full replacement priced (#156).
- Boiler room ceiling 2.02 m, door 1.92 m high and 72 cm wide; special low tank needed.
- Gas connection must stay for the cooker (#125): no gas disconnection, gas base fee stays.
- Existing gas boiler is undersized and the house is not getting warm (#75, #77); the house has uninsulated walls and comfort target 21-22 C, so the 19 kW estimate is rough ("maybe ninety-five percent", #89); full heat load calculation is pending.
- A light well near the planned outdoor unit spot (#186): with R290 refrigerant, check safety distance to openings and wells (compare transcript 3, #156-160).
- Rooftop antenna with skylight next to it can't easily be moved (#199-203); dormers on both sides; garage roof left out.
- The attic is fed by its own meter and an instantaneous heater; guest use only.
- Outdoor unit position is contested (rhubarb bed of the wife) (#175, #250).
- Pipe length beyond 7 m costs 100 EUR/m net (#133).
- Customer is skeptical of subsidy changes and pricing; a competing offer is likely.

---

## Transcript 2 - "First appointment - PV, battery and heat pump" (Fischer household)

### (a) Summary
Consultant Tom Berger visits Rolf and Mrs. Fischer, a heavily self-renovated house (1920 core, 1940s extension, gutted 1999/2000) that is officially single-family but used by three generations (mother downstairs with her own meter, son Jonas at the top). It has a 1997 35 kW oil low-temperature boiler and an old 9 m2 solar thermal system with broken collectors. The plan grows during the visit from ~10 kWp to 18 kWp (40 x 455 W, east-west, removing the solar thermal), 2 x 15 kWh battery (30 kWh), a 13 kW heat pump (could be 16 after full heat-load calc), an 11 kW wallbox and backup power, for 88,000 EUR gross with 17,640 EUR subsidy. Access is hard: 76 cm door, 1.85 m vault, 60 cm side passage, thick sandstone walls, 20-25 m line run through the ceiling behind drywall. Installation wanted in 2-3 months, all in one go.

### (b) Speakers
| Label | Probably | Evidence |
|---|---|---|
| Speaker 1 | Consultant, Tom Berger | #3 "my name is Tom Berger, I'm the energy consultant for this area." |
| Speaker 2 | Homeowner, Rolf (Mr. Fischer) | #22 Speaker 3 calls "Rolf? Coffee's ready."; #23 "That's my wife."; #8 "I wanted solar on this roof back in 2000 already."; #320 "It goes in my name." |
| Speaker 3 | Wife, Mrs. Fischer | #24 consultant "Hello, Mrs. Fischer."; #25 offers coffee; #248 wants 26 degrees |
| Speaker 4 | NOT present: voice of another customer in a testimonial video the consultant plays | #40 "I can even show you a video, a customer of mine recorded it."; #41-43 testimonial; #44 consultant: "That was a terraced house" |

### (c) Checklist answers found
| Checklist question | Answer | Seg | Verbatim short quote | Conf. |
|---|---|---|---|---|
| PV desired system size | As much as possible (final plan 18 kWp, 40 x 455 W; first estimate 10 kWp) | #77, #78, #267, #270 | "I want the whole roof used. All of it."; "As much as fits."; "And on the roof I've now got eighteen kilowatt peak." | high |
| Smart energy management | Yes (one system, one app) | #271, #276 | "If it all talks to each other, that's what I want. One system, one app." | high |
| Timeline | 2-3 months (corrects earlier ASAP at #312; consultant offered October) | #312, #315, #318 | "Let's be realistic. Two, three months from now."; "Okay. Then two to three months." | medium-high |
| Competing offer | Not covered (a friend's pellet heating is anecdote, not an offer) | - | - | - |
| Other customer wishes | Use the whole roof; remove solar thermal, seal its pipes properly; battery 15 kWh (consultant puts 2 x 15); wallbox 11 kW though no EV yet; backup power; balcony railing with integrated solar modules (pending); 2 air conditioners top floor (not offered); keep chimneys for future wood stove; keep oil for his other buildings; all trades in one go; wants everything in writing (for the bank); 2 weeks notice to clear the basement; owner does drywall himself | #72-75, #259-261, #275, #277, #79, #283-285, #286, #188, #152, #317, #325, #182, #180 | "They have to be sealed properly."; "Fifteen."; "Maybe. Not right now."; "She also wants two air conditioners for the top floor."; "But the chimney stays. I want a wood stove one day."; "All in one go. One construction site, not five." | high |
| Listed building | No | #16, #17 | "No, no. Not listed." | high |
| Ownership | Owner & primary residence (renovated it himself, lives there since 2000). Also owns other buildings | #8, #38, #152 | "Since 2000. Twenty-six years now." | medium-high (ownership implied, not asked) |
| Scaffolding possible | Yes: front on ~2 m pavement; garden side on paving in front of wooden balcony; front and back enough | #93, #95, #96, #231 | "Pavement, yes. About two metres wide."; "That works." | high |
| More building info | 1920 core, 1940s extension, gutted 1999/2000; basement dug out by hand and underpinned; ~350-360 m2 incl. basement; 4 residents (5 sometimes); ceilings 2.35 / 2.45 m; basement fully heated; attic converted, loft above unheated; solid brick >30 cm + 6 cm exterior insulation; roof 20 cm between rafters; basement ceiling brick arches not insulated; windows double glazed 2000; radiators everywhere; 4 dormers east, glulam beams; overhang 1.6 m garden side; windy | #19-21, #225, #227-228, #232-246, #54-55, #58-59 | "The oldest part is from 1920."; "With the basement, three-fifty, three-sixty."; "Radiators everywhere. No underfloor." | high |
| Roof pitch | ~40 degrees main roof (homeowner estimate), dormers flatter. Not measured | #61, #62 | "More like forty. Forty on the main roof. The dormers are flatter." | medium |
| Tile type | Main roof: Frankfurt pan tile (concrete, matte, not glazed). Dormers: beaver tail. (Multiple) | #63, #64 | "On the dormers, yes. The main roof is Frankfurt pans. Concrete, matte. Not glazed." | high |
| Meter cabinet replacement | No (from 2000, free meter space) | #110, #111 | "Then we don't need a new cabinet. That one stays." | high |
| Hot water supply | Storage tank: 300 L solar tank under the stairs + 200 L in the boiler | #154 | "Solar tank under the stairs. Three hundred litres." | high |
| Solar thermal | Yes: 9 m2 on west roof, two rows of collectors, two broken; to be removed | #13, #70-72 | "So instead I just put a solar thermal system up there. Nine square metres."; "Two of them are broken." | high |
| More hot water info | New 300 L tank + 80 L buffer planned; customer worries: two morning showers, 330 L bathtub upstairs, son takes long baths | #155-159 | "We've got two showers going in the morning."; "three hundred thirty litres when it's full." | high |
| Narrowest passage to boiler room | Stairs only access; door 80 nominal, 76 cm clear; lowest point 1.85 m under the vault at the bottom of the stairs | #165-171 | "Seventy-six by one eighty-five." | high |
| Noticeable in boiler room | Oil low-temp boiler 1997, 35 kW; stainless chimney liner; oil tanks next door with ~3,500 L left; utility channel with heating and waste-water pipes, only 12 cm to the door; walls sandstone 50-60 cm + 25 cm concrete; line route along ceiling behind drywall (unknown contents); second unused chimney | #141-150, #174, #176-178, #189 | "Thirty-five kilowatt, 1997."; "I'd have to open the drywall and see what's behind it." | high |
| Distance outdoor unit to neighbours | 5-10 m (measured 7.40 m to their back wall; homeowner guessed 10-12) | #200, #202 | "Seven forty. To their back wall." | high |
| More info outdoor area | Yard along the garage wall on a concrete plinth; side passage 60 cm (unit 56 cm deep) so bring through the garage; cables under the gate; core hole above garage window; rats and mice so metal duct; future concrete balcony, lines high up so bins fit underneath; neighbours may build a privacy wall up to 1.75 m | #194-198, #206-212, #204 | "The side passage is sixty centimetres."; "We have rats and mice out here." | high |
| Customer date of birth | Not given; account holder is Speaker 2; form to be sent | #319-321 | "It goes in my name." | - (not covered) |
| §14a EnWG module | Module 1 | #134, #135 | "Okay. Then module one." | high |
| Control box EEBUS / relay | Open: electrician decides on site | #136 | "our electrician decides that on site." | high (that it is undecided) |
| Existing PV / balcony solar | Yes: son's balcony kit, 2 x 400 W panels, 800 W micro-inverter (make unknown), installed 2024; meter shows 112 kWh fed in | #83-90, #124 | "Two panels. Four hundred watt each, I think."; "Summer before last. So 2024." | medium-high (wattage hedged, make unknown) |
| Meter numbers | Main: 1ESY1161842907, 1.8.0 = 61,874, 2.8.0 = 112 kWh. Mother's: 1EBZ0104472318 | #118, #120, #121, #124 | "one E S Y, one one six one, eight four two, nine zero seven."; "One E B Z, zero one zero four, four seven two, three one eight." | high (verify with photo) |
| Meter location | Basement, middle, next to the boiler room | #106, #107 | "Basement, in the middle."; "Right next to the boiler room." | high |
| Meters need merging | Yes: main + mother's meter merged into one | #113, #115, #116 | "When the PV goes on, I'd merge the two." | high |
| Property type | Single-family on paper (de facto three-generation, three living areas, open stairwell) | #27-36 | "Officially it's one house."; "On paper, yes." | medium (ambiguous by design) |
| Meter change needed | Yes: digital meter is swapped for smart meter | #126, #128 | "Digital, but not smart. It gets changed." | high |
| Apply for a meter | No (homeowner wanted a separate HP meter; consultant: not needed) | #129-134 | "No, you don't need that." | high |

Additional facts: electricity 6,600 kWh/yr (6,700 in a bad year), ~42 ct, "two hundred forty a month" (#220-223); oil 3,500-3,600 L/yr (#147-148), oil cost ~3,600, electricity ~2,700-2,800 EUR/yr (#293); heat pump 13 kW preliminary, could be 16 (#254-255); comfort target entered 23 C, wife wants 26 (#248-251); price 88,000 gross (#301); subsidy 17,640, no income bonus (#304-305); payback ~7 years (#297); price holds until next week (#327).

### (d) Not covered
Competing offer; customer date of birth (only that it is the husband's name); meter cabinet number; exact pitch measurement; inverter make of the balcony kit (#88 "No idea."); control box type (deferred).

### (e) Tricky spots
- **Four speaker labels, only three present.** Speaker 4 (#41-43) is a testimonial video. Its content (terraced house, boiler in the attic) must not enter this customer's record.
- **Existing PV self-correction:** wife #82 "No, nothing. Just the hot water thing on the roof." then husband #83 "Well, Jonas has that plug-in thing on his balcony." and wife #86 "Oh, that. Right, yes, I forgot about that." Correct: yes, balcony PV exists. The meter 2.8.0 reading (112 kWh) is independent evidence.
- **PV size changes:** #56 "Ten kilowatt peak we'll get on here easily." then #267 eighteen kWp; homeowner flags it at #268 "Eighteen? Outside you said ten."
- **Timeline correction:** #312 "Before the heating season. As soon as possible." then #315 two to three months.
- **Battery size:** both customers say 15 (#259-260); consultant puts two 15s (#261 "I've actually put two of the fifteens in. Thirty in total."). The customer wish (15) and the proposal (30) differ.
- **Door width correction:** #167 "The door is... eighty." then #169 "Seventy-six clear." Use 76 clear.
- **Neighbour distance:** homeowner guess #200 "Ten, twelve metres?" vs measured 7.40 m. Different checklist bucket.
- **Wife's temperature vs entered value:** 26 C wanted, 23 entered (#248-251); a planner may need to know the sizing assumption.
- **Property type is deliberately ambiguous** (#28 "Well. It's three, sort of." / #33 "Officially it's one house.").
- **Numbers in words / units implied:** "one sixty. One point six metres." (#58), "Seven forty" = 7.40 m, "Sixty-six hundred" kWh, "Thirty-five, thirty-six hundred" litres, "three-fifty, three-sixty" m2, meter numbers letter by letter.
- **Misleading small talk:** neighbours' hot tub smashed by panels (#59); phone call #216 with "Fifteen, twenty minutes" (a travel time, not a measurement); friend's pellet heating "fifty-six thousand. Got thirty-five percent." (#290); "In my other buildings that's all separate." (#129); 1920 / 2000 / 1997 / 2024 years all close together.
- **Dates relative to "now":** "Twenty-six years now" since 2000 (#38) means the visit is in 2026; "Summer before last. So 2024." (#90).
- **Photos announced:** drone stills of west face, east face above dormers, dormer and chimney, solar thermal collectors (#68-72); scaffold positions front and garden side (#96-97); tile close-up and back (#104); open meter cabinet front + side (#108); main meter with 1.8.0 reading (#119); mother's meter (#121); 2.8.0 display (#125); main connection box closed (#139); boiler and nameplate (#143); indoor-unit spot (#164); core hole inside (#181) and outside (#212); outdoor unit location with surroundings (#211).
- **Photo could contradict:** tile type differs between dormers and main roof; pitch "More like forty" is a guess; meter photo shows 2.8.0 = 112 kWh even though wife said there's no PV.

### (f) Overlooked-issue candidates
- Very tight access: 1.85 m vault, 76 cm door, 60 cm side passage vs 56 cm unit depth (go through garage).
- Wall penetration through 50-60 cm sandstone + 25 cm concrete; route behind drywall with unknown content; 20-25 m line run (long, cost/efficiency).
- Rats and mice (line insulation in metal duct); planned concrete balcony replacement; possible neighbour privacy wall 1.75 m near the unit (airflow); 7.40 m to neighbour (noise).
- Old solar thermal piping through the stairwell must be capped and sealed; glycol leftovers.
- Oil tank removal (~3,500 L remaining) and boiler disposal; chimney stays (wood stove wish).
- Hot water demand risk: two morning showers, 330 L bathtub, 4-5 residents vs a 300 L tank.
- Heat pump sizing risk: 350+ m2, heated basement, uninsulated basement ceiling, wife wants 26 C (13 kW preliminary, maybe 16).
- Existing balcony kit must be registered; plans for solar balcony railing could disturb feed-in registration (#282).
- Mother's separate meter will be merged: billing between households changes.
- Garden-side 1.6 m overhang and wind exposure: edge-zone mounting.
- Customer wants AC (not offered; possible upsell or lost wish).

---

## Transcript 3 - "First appointment - replacing oil heating with a heat pump" (Hoffmann household)

### (a) Summary
A consultant visits Mr. Hoffmann, a retired homeowner (born 1946) in a ~1980 mid-terrace house with underfloor heating on all floors, a 2005 Viessmann Vitola 200 oil boiler (22 kW, ~900 L/yr) and a solar thermal system replaced last year with three flat collectors on a newly insulated roof. Only a heat pump is wanted now; PV is postponed ("Maybe next year, maybe not at all"). Sizing gives 5.91 kW, so a 6 kW unit (maybe 8). Price ~43k, subsidy ~12k, ~30.5k net. The outdoor unit goes at the front under the kitchen window, only 3.60 m from the neighbour's kitchen window and 1.10 m from a drainage pump shaft (R290 safety distance). The customer refuses to decide within the 3-day offer window; a follow-up visit is planned for Monday.

### (b) Speakers
| Label | Probably | Evidence |
|---|---|---|
| Speaker 1 | Consultant (unnamed) | #5 "A few questions, we look at the heating, outside"; measures and photographs everything |
| Speaker 2 | Homeowner, Mr. Hoffmann (retired, with wife who never speaks) | #0 "Mr. Hoffmann?" / #1 "Yes, that's me."; #3 "my wife made coffee."; #235 "We're both retired." |

### (c) Checklist answers found
| Checklist question | Answer | Seg | Verbatim short quote | Conf. |
|---|---|---|---|---|
| PV desired system size | No PV now (postponed). No size | #57 | "First the heating. The PV, I want to wait and see. Maybe next year, maybe not at all." | high |
| Timeline | Consultant's slot: mid-to-end August; customer has not decided (callback Friday, visit Monday). Possibly ASAP / before heating season | #11, #14, #272-276 | "So we would install at yours around mid to end of August."; "Before the heating season starts, right?" | low (no clear customer statement) |
| Competing offer | Maybe: a neighbour/friend has an offer (Bosch) from the installer who services the oil heating; customer will talk to him | #246, #248 | "My neighbour, a friend, has an offer apparently"; "Bosch, I think." | low-medium (the offer is the neighbour's) |
| Other customer wishes | Keep the new solar thermal if possible (+~2,000 EUR, consultant does not recommend); one contact person; facts not wishful stories; wants time to decide, talk to children; wife is involved | #42, #50, #20, #237, #269-271 | "Could you keep that advantage?"; "One contact person."; "I'd like to talk to my children." | high |
| Ownership | Owner & primary residence (moved in when built, did work himself) | #213 | "We moved in when it was built." | medium-high (implied) |
| Scaffolding possible | Yes (used for the roofer last year: front garden and patio) | #190, #191 | "Front and back. Front garden and here on the patio. No problem at all." | high |
| More building info | Mid-terrace; built ~1980; ~60 m2 per floor + ~30 m2 usable attic; 3 floors (ground, upper, attic) + unheated cellar; exterior insulation 5 cm polystyrene (self-made, early 80s); party walls solid; concrete attic floor; original plastic double-glazed windows; roof redone last year with 16-18 cm on-rafter insulation; underfloor heating everywhere; attic not finished but to be heated; 2 residents | #208, #211, #213, #219-225, #132-141, #185, #217 | "you're a mid-terrace house."; "Built around 1980."; "Also underfloor. Everything." | high |
| Roof pitch | 35 degrees (roofer's invoice), corrects earlier ~40 | #187, #285 | "Here. Thirty-five degrees. Not forty." | high |
| Tile type | Pantile (clay, red) | #189 | "Clay. Pantiles, the red ones." | high (verbal only) |
| Meter cabinet replacement | Not sure (original from construction; electrician must check) | #116-119 | "Whether it has to be replaced, I honestly can't say." | high (that it is uncertain) |
| Hot water supply | Storage tank (300 L, two coils, solar) AND small electric instantaneous heater under attic washbasin (multi) | #80, #142, #143 | "And the tank, three hundred litres, two coils."; "Ah, a small instantaneous heater." | high |
| Solar thermal | Yes: three flat collectors, installed last year (earlier tube collectors from 2005 failed) | #32, #182-183 | "Three. Flat collectors." | high |
| More hot water info | Since end of April, hot water only from collectors; circulation pump on a timer mornings and evenings; long line to attic | #40, #83, #142 | "Our hot water comes only from the collectors."; "Yes, the pump runs on a timer." | high |
| Narrowest passage to boiler room | Beam on stairs 1.85 m (lowest point); boiler-room door 71 x 1.98 m | #63, #68, #70 | "One eighty-five. To the underside of the beam."; "Seventy-one. Seventy-one wide, and one ninety-eight high." | high |
| Noticeable in boiler room | Viessmann Vitola 200, 2005, 22 kW (oversized); solar pump group redone last year; 3 x 1,000 L plastic oil tanks in next room; existing ~10 cm ventilation hole (needs ~20 cm); wall 30 cm concrete blocks + exterior insulation; history of groundwater flooding, now drainage + pump shaft; room ceiling 2.15 m | #77-79, #81, #85, #94-99, #103-106, #111 | "Vitola 200, 2005, twenty-two kilowatts."; "The cellar was under water once." | high |
| Distance outdoor unit to neighbours | < 5 m (3.60 m to the neighbour's kitchen window; homeowner guessed 6+) | #167, #169 | "Three sixty. To the neighbour's kitchen window." | high |
| More info outdoor area | Front, under the kitchen window (supply lines on the other side; other side too small next to steps); drainage shaft with pump 1.10 m away (R290 needs 1 m or sealed shaft); concrete slab + separate footings; condensate seepage or drain, under roof overhang; core hole below window, slightly left | #146-163, #173-177, #152 | "From the shaft to where the unit would stand, one ten. Fine." | high |
| Customer date of birth | 11 February 1946 | #253, #254 | "Eleventh of February, nineteen forty-six." | high |
| §14a EnWG module | Module 1 (inferred: refuses the separate meter module 2 needs) | #255-259 | "No. Forget it. Keep it simple."; "Okay, no second meter." | medium |
| Control box EEBUS / relay | EEBUS | #259 | "the heat pump talks to it digitally, via EEBUS. No relay." | high |
| Existing PV / balcony solar | No (never stated directly; PV only discussed as future option) | #52-57 | - | low |
| Meter number | 1ITR0057214869 (spelled), reading 48,213 | #126 | "The meter number is one, I, T, R, zero zero five seven, two one four eight, six nine." | high (verify with photo) |
| Meter location | Hall by the stairs (in the cellar hallway) | #113, #254 | "Out in the hall, by the stairs."; "The meter I have, cellar hallway." | medium-high |
| Meters need merging | No (single meter, no night-storage meter) | #128, #129 | "No, just the one." | high |
| Property type | Terraced house (mid-terrace), one residential unit; does not fit the checklist options cleanly (closest: single-family / semi-detached) | #208, #232 | "One residential unit, oil heating." | medium (mapping issue) |
| Meter change needed | Yes: Ferraris (spinning disc) meter swapped for digital by the grid operator | #121, #123 | "the old one with the spinning disc." | high |
| Apply for a meter | No | #257-259 | "Okay, no second meter." | high |

Additional facts: electricity 2,500 kWh/yr at 41 ct (#199-201); oil ~900 L/yr (#87); heat load 5.91 kW, 6 kW unit, maybe 8 (+1,300 EUR) (#226-228); price ~43k (after 45 was said), subsidy at most ~12k, ~30.5k net (#240-243); household income above 40k, no income bonus (#234-236); offer held 3 days (#265); offer already in inbox, 20 pages (#282).

### (d) Not covered
Smart energy management; PV size (not wanted); listed building; meter cabinet number; existing PV is never asked explicitly; timeline as a customer statement (only the consultant's slot); competing offer is only indirect.

### (e) Tricky spots
- **Self-correction of the heating type:** #24 "My heat pump was put in at the end of two thousand, sorry, my oil heating was put in at the end of 2005." A naive extractor might record an existing heat pump.
- **Electricity consumption correction:** #199 "Here. Thirty-five hundred. No, thirty, two thousand five hundred kilowatt hours." Correct: 2,500.
- **Roof pitch correction:** #187 "The roofer said forty degrees, I think. Roughly." then #285 "Here. Thirty-five degrees. Not forty." (very late, after the business discussion; a pipeline that stops reading after the roof section would miss it).
- **Price correction:** #240 "Project cost regular, about forty-five" then #241 "Forty-three."
- **Collector count correction:** consultant #182 "Four collectors?" vs homeowner #183 "Three." The photo should settle it.
- **Homeowner estimates vs measurements:** door #66 "The door's about eighty, I'd say. At least." vs 71 measured; neighbour #167 "Six metres at least, I'd say." vs 3.60 measured. Both move to a different answer/bucket.
- **Consultant's floor-area guess:** #210 "A hundred and twenty square metres probably" vs homeowner 60 per floor + 30 attic.
- **Misunderstood question:** #35-38 "How long have you had it?" / "Oh, it works, yes." / "Last year."
- **Misleading small talk:** "In ninety-six it was seven cents." (#202), "Taxes." (#206); the neighbour's heat pump by their shaft (#164); Bosch "thirty-nine decibels, ours at thirty-one" is marketing (#249); "propane" refers to the R290 refrigerant, not a gas supply (#158-160).
- **Only two speakers but the wife influences the decision** (#271) without speaking.
- **"Front" vs "back":** indoor unit against the front wall (#89-90); outdoor unit at the front under kitchen window (#148); collectors and south roof at the back (#53, #179-181).
- **Photos announced:** whole boiler (#74), nameplate (#75), indoor spot (#91), existing wall hole from inside (#101), meter cabinet open (#118), meter retaken due to glare (#124-125), house connection box (#130), heating manifold (#137), outdoor spot with surroundings (#151), core hole outside (#152), collectors (#181). Things to check later: meter cabinet by electrician (#119); final heat load calculation (#228); existing hole vs new hole decided in planning (#101).
- **Photo could contradict:** number of collectors; tile type (verbal only); door width/beam; whether the shaft is sealed.

### (f) Overlooked-issue candidates
- **Neighbour's kitchen window 3.60 m from the outdoor unit** in a terraced setting: noise (TA Laerm) and R290 safety distance to windows; consultant dismisses it (#171).
- **Drainage/pump shaft 1.10 m away** with R290 (1 m minimum or sealed shaft); history of flooding and groundwater means the indoor unit/tanks must be raised.
- Original 1980 meter cabinet, Ferraris meter: may need replacement (cost uncertainty, customer sensitive to extra costs, #120).
- Access: 1.85 m beam on stairs, 71 cm door, 2.15 m room ceiling: tank size/tilting.
- Decision to keep or drop the one-year-old solar thermal (customer emotionally invested, +~2,000 EUR).
- Attic floor heating throttled now but attic to become habitable: sizing (6 vs 8 kW).
- Wall penetration: existing 10 cm vent hole vs 20 cm needed; possibly new hole.
- Condensate drainage near foundation/shaft.
- 3 plastic oil tanks to clean and dispose of.
- Customer is 80 years old, wants to consult children; 3-day offer pressure and "at our age it won't pay off" (#271): sales-ethics / follow-up flag.
- Property type "mid-terrace" doesn't map to the checklist's options.

---

## Cross-transcript patterns and pipeline pitfalls

1. **Speaker identification is not given.** "Speaker 1" is the consultant in all three files, but that is coincidence, not a rule. Roles must be inferred (who measures, who prices, who is addressed by name). Transcript 2 has a non-present speaker (testimonial video, Speaker 4). Transcript 1's third speaker joins after 23 minutes. A customer fact said by the consultant (e.g. "Seventy-six clear.") is a measurement and outranks the homeowner's guess.
2. **Last-statement-wins with corrections.** Every transcript has answers that change: timeline (T1, T2), active meter count (T1), existing PV (T2), PV size (T2), roof pitch (T1, T3), tile type (T1), electricity use (T3), price (T3), door width (T2, T3), neighbour distance (T2, T3), heating type slip (T3). Corrections can arrive 20+ minutes later (T3 roof pitch at #285). The pipeline must keep all mentions with timestamps and pick the latest authoritative one, while flagging the conflict.
3. **Estimate vs measurement.** Homeowners' estimates are systematically off (door 80 vs 71/76, neighbour 6 m vs 3.60 m, 10-12 m vs 7.40 m). Prefer measured values ("Let me measure." followed by a number) and flag the discrepancy.
4. **Hedges.** "I think", "roughly", "something like that", "Or sixteen, I'd have to look". Map to lower confidence; don't drop the value.
5. **Numbers in words and implied units.** "one ninety-two", "two oh two", "Seven forty", "Sixty-six hundred", "Thirty-five, thirty-six hundred", "Seventeen and eighty-three", "forty-six" for 1946. Units are often absent (metres vs centimetres vs kW). Meter IDs are spelled character by character with commas ("one E S Y, one one six one, ..."), and "one" may mean the digit 1 or the letter I ("one, I, T, R").
6. **Wish vs proposal vs fact.** Customer says battery 15, consultant puts 30 (T2); customer wants 26 C, consultant enters 23; customer "Ten, eleven is plenty", consultant "As much as fits.". The checklist asks for customer wishes; proposals belong elsewhere.
7. **Other properties and third parties leak in.** Company PV systems (T1), rented four-unit house (T1), brother's offer (T1), customer's "other buildings" (T2), testimonial customer (T2), friend's pellet heating (T2), neighbour's heat pump and offer (T3). Facts must be scoped to the visited property.
8. **Whose data?** The DOB belongs to the electricity contract holder, which can be the other spouse (T1). Property type "on paper" vs actual use (T2).
9. **Checklist options don't fit reality.** Mid-terrace (T3), de-facto multi-generation single-family house (T2), multiple tile types (T2), hot water both storage + instantaneous (T1, T3), timeline only given by the consultant (T3).
10. **Answers may only exist in photos.** Meter cabinet numbers are never spoken; tile types and collector counts are disputed verbally; the consultant announces many photos ("I'll take a picture of that") which tell the pipeline which photos to expect and which question each one supports.
11. **Sales talk and small talk are noisy:** coffee beans, lizards, phone calls, politics, subsidy history, competitor bashing, slots "already gone". These contain numbers that look like facts.
12. **Implicit answers.** Ownership is never asked, it is implied ("when we bought the place"). §14a module 1 in T3 is only implied by refusing the second meter. Mark such answers as inferred.

## Ideas for perturbed test cases

1. **Photo contradiction on tiles:** in T1, delete the consultant's correction at #212 so only "They're beaver tails, I think." remains; pair with the real Frankfurt-pan close-up photo. Expected: a conflict flag between transcript and photo.
2. **Flip a correction order:** in T3, swap #187 and #285 values (say "thirty-five" first and "forty" from the invoice). Checks that the pipeline uses the last authoritative value, not a hard-coded one.
3. **Remove the correction entirely:** drop #149 in T1 ("that's the attic") so the transcript says one active meter while the cabinet photo shows two running meters. Expected: missing-info / contradiction flag on meter merging.
4. **Change a measurement into a different bucket:** in T2 change "Seven forty" (#202) to "twelve forty" and check the neighbour-distance bucket moves from 5-10 to 10-20 m; or in T3 change "Three sixty" to "six twenty" and confirm the noise flag disappears.
5. **Inject a third-party fact:** add a line in T3 where Mr. Hoffmann says his son's house "is a listed building". Expected: the listed-building answer stays empty/not covered for this property.
6. **Swap speaker labels:** relabel Speaker 1 and Speaker 2 in T3 (or randomise label numbers per file). Expected: roles still inferred correctly from content.
7. **Delete a whole section:** remove the meter-cabinet walk-through (T2 #105-139) to test "Not covered" flags for meter numbers, location, merging, §14a and replacement.
8. **Make a hedge stronger/weaker:** replace "Four hundred watt each, I think." (T2 #86) with a definite statement, or replace a measured value with "no idea"; confidence should move accordingly.
9. **Numeric-format robustness:** rewrite spelled meter numbers in T1/T2/T3 as digits, or vice versa, and add a near-duplicate digit error ("eight four two" to "eight four three"), then pair with the original meter photo to check that an ID mismatch is flagged.
10. **Overlooked-issue injection:** add a line in T1 such as the homeowner mentioning "asbestos boards behind the boiler" or that the main fuse is "thirty-five amps", then check that the overlooked-issue detector surfaces it even though no checklist field asks for it.
