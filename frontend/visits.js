// Every site visit the app knows, in one place: Reonic's three anonymized visits
// (transcripts 1-3). The board and the visit pages read this list; stage, counts and key
// figures are never stored here but worked out from each visit's checklist state
// (see checklist-model.js), so the two always agree.
//
//   pipeline   'done' (checklist drafted), 'running' (some answers in) or 'waiting' (not run yet)
//   fields     checklist field states in the recordedFields format, or null before the pipeline
//   testcase   the cached test case (data/testcases/<id>) with this visit's transcript and photos:
//              "Run the copilot" creates the API visit from it, at $0 (cached model answers)
//
// Only Becker is worked out; the pipeline has not run on the other two yet. Photos come from
// the supplied, unlabeled image set and are paired with visits for the demo. Addresses, dates
// and installers are invented, except names said in the transcripts.

import { recordedFields, visitAreas } from './visit-data.js';

const photo = (file, alt) => ({ src: `/photos/Gemini_Generated_Image_${file}.jpeg`, alt });

const pool = {
  houseCollectors: photo('7y7qae7y7qae7y7q', 'House with solar thermal collectors on the roof'),
  houseFront: photo('6rqpx36rqpx36rqp', 'Front of a detached house with a garden'),
};

export const visits = [
  {
    id: 'becker',
    name: 'Becker residence',
    address: 'Lindenweg 24, Munich',
    date: '2026-12-10',
    visitEnd: '2026-12-10T10:29',
    draftedAt: '2026-12-10T10:38',
    installer: 'Max Brandt',
    systems: ['PV', 'Battery', 'Heat pump'],
    cover: visitAreas[0].photo,
    source: 'reonic',
    transcript: 'transcript-1',
    testcase: 'c-002-becker-hp-pv',
    speakers: { 'Speaker 1': 'Installer', 'Speaker 2': 'Homeowner', 'Speaker 3': 'Spouse' },
    pipeline: 'done',
    fields: recordedFields,
    // Becker's hotspots, photos and findings live in visit-data.js.
    areas: null,
    simulation: true,
    // The answers were written by hand from the transcript to show the interface: they are
    // not copilot output, and the page and board say so.
    recorded: true,
  },
  {
    id: 'fischer',
    name: 'Fischer residence',
    address: 'Ahornstraße 7, Freising',
    date: '2026-12-11',
    visitEnd: '2026-12-11T15:02',
    installer: 'Tom Berger',
    systems: ['PV', 'Battery', 'Heat pump'],
    cover: pool.houseCollectors,
    source: 'reonic',
    transcript: 'transcript-2',
    testcase: 'c-003-fischer-pv-battery-hp',
    pipeline: 'waiting',
    fields: null,
  },
  {
    id: 'hoffmann',
    name: 'Hoffmann residence',
    address: 'Am Mühlbach 3, Dachau',
    date: '2026-12-12',
    visitEnd: '2026-12-12T09:40',
    installer: 'Lena Vogt',
    systems: ['Heat pump'],
    cover: pool.houseFront,
    source: 'reonic',
    transcript: 'transcript-3',
    testcase: 'c-001-hoffmann-heatpump',
    pipeline: 'waiting',
    fields: null,
  },
];
