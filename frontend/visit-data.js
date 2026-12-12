function photo(file, alt) {
  return { src: `/photos/Gemini_Generated_Image_${file}.jpeg`, alt };
}

const roof = photo('g965f0g965f0g965', 'Cream house with a red tiled roof');
const meter = photo('jjtt1yjjtt1yjjtt', 'Open older meter cabinet with exposed fuse panels');
const heating = photo('xue694xue694xue6', 'Wall-mounted boiler and pipework in the utility room');
const outdoor = photo('5cq8xi5cq8xi5cq8', 'Garden strip beside the house and basement window');
const wall = photo('djus69djus69djus', 'Outside wall below the boiler room window');

// 3D placement: `point` anchors the hotspot on the exterior model, `indoorPoint` inside the
// house (section view, or when selected and the walls around it fade), `facing` dims the
// hotspot when it is on the far side, `view: 'exterior'` leaves the section view, and
// `camera` frames the area when it is selected.
export const visitAreas = [
  {
    name: 'Roof',
    icon: 'roof',
    section: 'PV: Roof planning',
    finding: 'Frankfurt pan tile',
    evidenceField: 'd9a11fbf',
    photo: roof,
    point: [-1.2, 6.85, 1.4],
    facing: [0, 0.74, 0.67],
    view: 'exterior',
    camera: { yaw: 0.3, pitch: 0.5, distance: 24, target: [0.6, 4.0, 0.3] },
  },
  {
    name: 'Meter cabinet',
    icon: 'meter',
    section: 'PV: Meter cabinet',
    finding: 'Replacement recommended',
    evidenceField: '9e18fc3f',
    photo: meter,
    point: [3.95, 2.6, 2.8],
    indoorPoint: [3.9, 1.4, 0.85],
    facing: [0, 0, 1],
    camera: { yaw: 0.95, pitch: 0.82, distance: 21, target: [4.2, 0.9, 0.4] },
  },
  {
    name: 'Existing heating system',
    icon: 'heating',
    targetSlot: 1,
    section: 'HP: Indoor technical feasibility',
    finding: 'Vaillant boiler from 2004',
    evidenceField: '1c1070c9',
    evidenceSlot: 0,
    photo: heating,
    point: [6.3, 2.6, 2.8],
    indoorPoint: [5.0, 1.8, -0.6],
    facing: [0, 0, 1],
    camera: { yaw: 0.45, pitch: 0.86, distance: 21, target: [4.6, 0.9, 0.2] },
  },
  {
    name: 'Proposed heat pump location',
    icon: 'fan',
    section: 'HP: Outdoor technical feasibility',
    finding: 'Garden placement unconfirmed',
    evidenceField: 'ba7ef50f',
    photo: outdoor,
    point: [8.45, 1.3, 0.4],
    camera: { yaw: 1.15, pitch: 0.45, distance: 22, target: [6.2, 1.2, 0.3] },
  },
];

const answer = (value, ...excerpts) => ({ value, excerpts });
const missing = (note) => ({ status: 'Missing', note });
const review = (value, note, ...excerpts) => ({ value, note, excerpts, status: 'Needs review' });
const conflict = (value, note, ...excerpts) => ({ value, note, excerpts, status: 'Conflicting' });
const attachment = (image, value, ...excerpts) => ({ image, value, excerpts });
const notApplicable = { status: 'Not applicable' };

// Keys are the first eight characters of the stable item IDs in the supplied checklist.
// Excerpts refer to segment positions in the supplied fictional transcript 1.
// Supplied photos illustrate this sample and are paired with the visit for the demo.
export const recordedFields = {
  '6c27d96c': answer('10-15 kWp', 222, 225),
  'b5e75f13': answer('Yes', 236, 237),
  '9e6950c6': answer('In 4-6 months', 294),
  '3a610b58': answer('10 kWh battery with backup power. Avoid a dynamic tariff.', 233, 234, 235, 237),
  'f2e029d6': answer('Owner and primary residence', 143, 144, 145),
  'bd6aa2b7': answer('Yes', 187, 189, 192),
  'c492d8da': answer('Converted from three flats into one single-family house.', 143, 144, 145),

  '1aa2942f': {
    slots: [
      attachment(roof, 'Main roof', 207),
      missing('Add a photo of the garage roof and dormer faces.'),
    ],
  },
  'faf31360': {
    ...conflict('28° by drone', 'The drone measured 28°. The installer first estimated about 25°.', 208, 210),
    options: [
      { value: '28° by drone', excerpts: [210] },
      { value: 'About 25°', excerpts: [208] },
    ],
  },
  'd9a11fbf': answer('Frankfurt pan tile', 212),
  '8386b490': { slots: [missing('Attach the close-up of the spare roof tile.')] },

  '9b1143a1': { slots: [attachment(meter, 'Open cabinet', 139)] },
  '9e18fc3f': answer('Yes', 156),
  'adf45a2f': missing('Confirm the cabinet identifier on site.'),

  'b4da743f': answer(['Hot water storage tank', 'Instantaneous water heater'], 113, 114, 116),
  '1de0a7b5': missing('The visit discussed solar thermal as an option. Confirm whether a system is already installed.'),
  // Asked only once the visit confirms a solar thermal system (see checklistLayout.dependencies).
  '4a8e978c': { slots: [missing('Add a photo of the solar thermal system and its collectors.')] },
  'aeea755f': answer('Approx. 160 L tank for the main floors. The attic shower uses an instantaneous heater.', 114, 116, 119),
  '1c1070c9': {
    slots: [
      attachment(heating, 'Vaillant boiler · 2004 · 24 kW', 112),
      missing('The installer read the nameplate aloud. A readable photo is still needed.'),
    ],
  },
  '4de79312': answer('72 cm wide × 192 cm high at the basement door frame.', 100),
  '7715652d': { slots: [missing('Add a wider view of the proposed indoor location at the current boiler.')] },
  '409f7ad8': { slots: [missing('Add the inside view of the proposed wall penetration.')] },
  'f2efc498': answer('202 cm ceiling height. A lower buffer tank is needed.', 102, 103, 105),

  'aaa8f15f': { slots: [attachment(outdoor, 'Garden beside the boiler room', 172, 173, 174)] },
  '5dd345d5': { slots: [attachment(wall, 'Outside wall at the boiler room window', 169, 170, 171)] },
  'a2aa5384': answer('10-20 m', 180),
  'ba7ef50f': review('Ground-mounted beside the boiler room', 'Confirm the position with the homeowner before moving the rhubarb bed.', 174, 175, 183),

  '04111cdb': answer('17 March 1966', 314, 316, 317),
  '5b22bc4f': answer('Module 1', 165, 166),
  '0c08e347': answer('No', 228, 229),
  'f730f804': notApplicable,
  '02312763': answer('1ESY1161204937', 150, 151),
  '28e68255': answer('Hallway under the basement stairs', 135, 136),
  '4e92c68d': answer('1ESY1161204937 and 1EMH0015882306', 150, 151, 155),
  '95a7efc3': answer('Single-family house', 143, 144, 145),
  'bbb6898c': answer('Yes', 147, 149, 150),
  'c72e7218': answer('Yes', 158),
  '05b94107': { slots: [notApplicable] },
  'c53e0089': { slots: [missing('The installer will send the form to the homeowner.')] },

  '6e3005da': answer('17 March 1966', 314, 316, 317),
  '493519fa': answer('Module 1', 165, 166),
  '8d990f28': answer('1ESY1161204937', 150, 151),
  '56a5c6e3': answer('Hallway under the basement stairs', 135, 136),
  '3f99f655': answer('No', 166, 167),
  'ddae4772': { slots: [missing('The installer will send the form to the homeowner.')] },
};
