// A recorded run of the pipeline for the Becker visit, as the updates it would send.
// The page plays it with "Simulate visit"; simulate.mjs posts the same updates to the
// server, the way the real pipeline will. Steps 1-8 end at exactly the answers in
// visit-data.js (test-simulation.mjs checks this); step 9 is the installer adding a photo.

import { recordedFields } from './visit-data.js';
import { patchesFor } from './visit-updates.js';

const from = (...items) => items.flatMap((item) => patchesFor(item, recordedFields[item]));

export const visitSimulation = [
  {
    type: 'reset',
    stage: 'Orchestrator',
    message: 'New visit started. The photos and the conversation are being read.',
  },
  {
    type: 'update',
    stage: 'Transcript Analyst',
    message: "Read the customer's wishes from the conversation.",
    fields: from('6c27d96c', 'b5e75f13', '9e6950c6', '3a610b58', 'f2e029d6', '95a7efc3', 'c492d8da'),
  },
  {
    type: 'update',
    stage: 'Photo Inspector',
    area: 'roof',
    message: 'Read the roof photos: tile type, scaffolding access and the first pitch estimate.',
    fields: [
      ...from('1aa2942f', 'd9a11fbf', '8386b490', 'bd6aa2b7'),
      { item: 'faf31360', value: 'About 25°', excerpts: [208] },
    ],
  },
  {
    type: 'update',
    stage: 'Photo Inspector',
    area: 'meter',
    message: 'Read the meter cabinet photo and the meter numbers said aloud.',
    fields: from('9b1143a1', '9e18fc3f', 'adf45a2f', '02312763', '8d990f28', '28e68255', '56a5c6e3', '4e92c68d', 'bbb6898c', 'c72e7218', '05b94107'),
  },
  {
    type: 'update',
    stage: 'Photo Inspector',
    area: 'heating',
    message: 'Read the boiler room: boiler, hot water, door and ceiling sizes.',
    fields: from('b4da743f', '1de0a7b5', '4a8e978c', 'aeea755f', '1c1070c9', '4de79312', '7715652d', '409f7ad8', 'f2efc498'),
  },
  {
    type: 'update',
    stage: 'Photo Inspector',
    area: 'fan',
    message: 'Read the garden and outside wall photos for the heat pump location.',
    fields: from('aaa8f15f', '5dd345d5', 'a2aa5384', 'ba7ef50f'),
  },
  {
    type: 'update',
    stage: 'Transcript Analyst',
    message: 'Filled both grid registration forms from the conversation.',
    fields: from('04111cdb', '6e3005da', '5b22bc4f', '493519fa', '0c08e347', 'f730f804', '3f99f655', 'c53e0089', 'ddae4772'),
  },
  {
    type: 'update',
    stage: 'Cross-Check',
    area: 'roof',
    message: 'Roof pitch: the drone measured 28°, the installer first said about 25°.',
    fields: from('faf31360'),
  },
  {
    type: 'complete',
    stage: 'Flags & Follow-up',
    message: 'Checklist drafted. Questions nobody answered are marked missing.',
  },
  {
    type: 'update',
    stage: 'Refine',
    area: 'heating',
    message: 'The installer added a photo of the wall penetration. Only the boiler room was checked again.',
    fields: [{
      item: '409f7ad8',
      value: 'Boiler room wall, drill point marked',
      photo: { src: '/photos/Gemini_Generated_Image_ts3bdcts3bdcts3b.jpeg', alt: 'Inside wall of the boiler room with the drill point marked' },
    }],
  },
];
