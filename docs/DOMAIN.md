# Domain knowledge for the pipeline

Rules of thumb from Reonic's CONTEXT.md plus general background. When unsure, ask a Reonic expert on site and add the answer here.

## The visit

A consultant visits a home before an installer designs a PV, battery, heat pump or wallbox system. They talk to the homeowner and take photos. Afterwards they fill the checklist in Reonic; a planner in the office designs the system and the offer from it. Missing or wrong information causes second visits, change orders and installation-day surprises.

## Checklist areas and what matters

### Customer wishes (mostly from the conversation)
- Desired PV size in kWp, smart energy management, timeline, competing offers, other wishes (battery, wallbox, EV, backup power, aesthetics such as all-black modules).
- Homeowners speak loosely: "as big as possible", "maybe next spring". Map to options only when the statement supports it; otherwise leave empty and ask.

### Building and scaffolding
- **Listed building** (heritage protection) can block or restrict PV; never assume "no" without a statement.
- **Ownership**: owner and primary residence vs. owner only (e.g. rented out) vs. not the owner (needs the owner's consent).
- **Scaffolding**: needs space on the sides where work happens; obstacles are conservatories, steep slopes, neighbouring walls, garden structures.

### Roof
- **Tile type decides the mounting system and cost.** Options in the example: beaver tail (flat, rounded end, overlapping, often older or listed buildings), flat tile, pantile (S-shaped single wave), Frankfurt pan tile (common concrete tile with a double wave), other (slate, metal, bitumen, fibre cement...).
- **Old corrugated fibre cement roofs may contain asbestos. Always flag them.** In Germany asbestos was banned in 1993; corrugated cement sheets from before then are suspect. Do not drill or walk without assessment.
- **Obstacles** reduce usable area and cause shading: chimneys, skylights, dormers, vents, satellite dishes, trees.
- Roof pitch and orientation matter for yield; pitch is usually a spoken estimate or a measurement.
- Existing PV or solar thermal collectors on the roof change the plan.

### Meter cabinet (German: Zählerschrank)
- **Old cabinets often must be replaced before PV or a heat pump can be connected. One of the most expensive surprises.** Signs: wooden backboard, screw-in (Diazed / Neozed) fuses instead of circuit breakers, no free meter space, no residual current device, old rotating-disc (Ferraris) meters, cloth-insulated wiring, cramped or crumbling installation.
- Modern cabinets: DIN-rail breakers, residual current devices, free meter slots, touch protection covers.
- Meter number and meter cabinet number are read from photos; a blurry photo means `needs_human`, not a guess.

### Meters and grid registration
- **OBIS 1.8.0** = energy drawn from the grid (consumption); **2.8.0** = energy fed into the grid (only present with existing feed-in, e.g. existing PV).
- **Merging meters**: some homes have separate meters (e.g. heat pump tariff and household); merging needs both numbers.
- **§ 14a EnWG**: controllable consumers such as heat pumps and wallboxes get reduced grid fees in exchange for allowing the grid operator to throttle them. **Module 1** is a flat-rate reduction; **Module 2** is a percentage reduction of the energy price and needs a separate meter. The control box connects via **EEBUS** (digital) or a **relay contact**.
- **Service connection box** (German: Hausanschlusskasten, HAK): where the grid connection enters the house; holds the **main fuse**. Its rating matters for heat pump plus wallbox load. **It is often behind a sealed cover: flag the gap, don't guess the rating.**

### Heating and hot water (heat pump block)
- Current heating system: type (gas, oil, electric, district), age, nameplate (manufacturer, model, year, power). Old oil systems often come with a tank room that frees space.
- **Hot water**: storage tank vs. instantaneous (flow-through) heater, or a combi boiler. **Without a tank a heat pump usually needs a new hot water tank.**
- Solar thermal system: present or not; photos from outside.
- **Access**: the narrowest and lowest passage to the boiler room decides whether the indoor unit and tank can be carried in. Needs measurements, not impressions.
- Wall penetration (core hole) from boiler room to outside for the refrigerant or water lines; photos from inside and outside.

### Heat pump outdoor unit
- Needs space, a stable base, airflow, and **distance to neighbours because of noise**. The checklist asks for distance bands (> 50 m, 20 to 50, 10 to 20, 5 to 10, < 5 m). Close to a neighbour's bedroom window is a classic complaint.
- Photos should show the location with some surroundings.

### Photo quality
- The checklist has an explicit photo quality item: no reflections, correct brightness, no fingers or shadows, important areas from several angles.
- Bad photo plus important item = flag and a follow-up request for a new photo.

## Photo vs. conversation

- Homeowners' statements are often rough or wrong. **A photo usually beats a spoken guess**, but a photo can mislead or show only part of the scene.
- Never drop either side silently: status `conflict`, both pieces of evidence, a short note on which is more trustworthy and why.

## Typical flags a planner wants

| Flag | Level | Trigger |
|---|---|---|
| Possible asbestos roof | high | Corrugated fibre cement roof, especially older buildings |
| Meter cabinet replacement likely | high | Old cabinet signs listed above |
| Main fuse rating unknown | medium | Service connection box closed or not photographed while heat pump or wallbox is planned |
| No hot water tank | medium | Instantaneous heater or combi boiler with heat pump planned |
| Access too narrow | medium | Passage measurements missing or small |
| Outdoor unit close to neighbours | medium | Distance < 5 m or 5 to 10 m |
| Listed building | high | Any statement that the building is protected |
| Required photo missing | per slot | Required Image part without an assigned photo |
| Poor photo quality | low to medium | Blur, darkness, reflection, finger on an important photo |
| Existing PV / solar thermal not documented | medium | Mentioned but no details or photos |
| Existing solar thermal while PV is planned | medium | Solar thermal on the roof and PV in scope: decide removal (pipes capped and sealed) or keeping (less PV area) |
