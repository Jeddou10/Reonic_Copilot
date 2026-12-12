// Presentation only: how the page regroups the Reonic checklist into components. Items are
// referenced by the first eight characters of their stable IDs, as in visit-data.js. A pair
// [a, b] names the same question in both grid operator forms; when both hold the same answer
// it is shown once, and an edit to it fills both forms. Any field not listed here still
// appears, under "Other fields". Each signature is shown with the component that holds the
// rest of its schema segment. `slug` is the component's name in the URL (?detail=roof), and
// `area` names the hotspot on the 3D house that "Resolve next issue" moves the camera to.

// The customer's battery and tariff wishes are free text in "Other wishes". These read them
// out of it: each returns the fact for its tile, the phrase for the summary sentence and the
// sentence it came from, or null when the answer does not mention it.
const sentencesOf = (text = '') => text.split(/(?<=[.!?])\s+/).map((part) => part.trim()).filter(Boolean);

function batteryFact(text) {
  const said = sentencesOf(text).find((part) => /batter|kwh/i.test(part));
  if (!said) return null;
  if (/\b(no|without|not)\b[^.]*batter/i.test(said)) return { value: 'Not wanted', phrase: 'no battery', sentence: said };
  const size = said.match(/(\d+(?:[.,]\d+)?)\s*kWh/i)?.[1];
  const backup = /backup|back-up|emergency power|island/i.test(said);
  return {
    value: size ? `${size} kWh` : 'Wanted',
    detail: backup ? 'with backup power' : 'no backup mentioned',
    phrase: `a ${size ? `${size} kWh ` : ''}${backup ? 'backup ' : ''}battery`,
    sentence: said,
  };
}

function tariffFact(text) {
  const said = sentencesOf(text).find((part) => /tariff/i.test(part));
  if (!said) return null;
  const dynamic = /dynamic|stock exchange|variable/i.test(said);
  const against = /\b(avoid|no|not|without|against)\b/i.test(said);
  if (dynamic && against) return { value: 'No dynamic tariff', phrase: 'without a dynamic tariff', sentence: said };
  if (dynamic) return { value: 'Dynamic tariff', phrase: 'with a dynamic tariff', sentence: said };
  return { value: said.replace(/\.$/, ''), phrase: null, sentence: said };
}

export const checklistLayout = {
  // The four key facts beside "What the customer wants". `pick` turns the item's answer into
  // the fact; `quotes` chooses the transcript lines behind it from the answer's excerpts
  // (all of them when left out).
  wishFacts: [
    { id: 'pv', label: 'PV system', item: '6c27d96c', pick: (value) => ({ value, phrase: `${value} PV system` }) },
    { id: 'battery', label: 'Battery', item: '3a610b58', pick: batteryFact, quotes: /kilowatt hour|kwh|batter|backup|island/i },
    { id: 'timing', label: 'Timing', item: '9e6950c6', pick: (value) => ({ value }) },
    { id: 'tariff', label: 'Tariff preference', item: '3a610b58', pick: tariffFact, quotes: /tariff|stock exchange/i },
  ],

  // What the customer wants: [item, short label].
  brief: [
    ['6c27d96c', 'System size'],
    ['b5e75f13', 'Energy management'],
    ['9e6950c6', 'Timing'],
    ['3a610b58', 'Other wishes'],
    ['b9ff8b42', 'Competing offer'],
    ['f2e029d6', 'Ownership'],
    ['95a7efc3', 'Property type'],
    ['c492d8da', 'About the building'],
  ],

  // Follow-up questions that only apply after a parent answer. The example template has no
  // conditions of its own, so these are ours, shaped like Reonic's "show when part filled".
  // Until the parent is answered the follow-up is hidden and not counted; when the parent has
  // another answer, the follow-up is shown as not needed.
  dependencies: {
    '4a8e978c': { parent: '1de0a7b5', when: 'Yes', reason: 'No solar thermal system is installed.' },
    'f730f804': { parent: '0c08e347', when: 'Yes', reason: 'There is no existing PV system.' },
    '05b94107': { parent: '0c08e347', when: 'Yes', reason: 'There is no existing PV system, so no feed-in meter.' },
    '4e92c68d': { parent: 'bbb6898c', when: 'Yes', reason: 'The meters are not being merged.' },
  },

  // Specific labels for the built-in actions, by item (or item-slot). Without one, a photo gets
  // "Add photo", a question "Answer", and a choice its option text.
  actions: {
    'b9ff8b42': { choices: { Yes: 'Has another offer', No: 'No other offer' } },
    'faf31360': { pick: (value) => `Use ${value.charAt(0).toLowerCase()}${value.slice(1)}` },
    '1aa2942f-1': { add: 'Add garage and dormer photo' },
    '8386b490': { add: 'Add roof tile photo' },
    'e38f2040': { choices: { Yes: 'Listed building', No: 'Not listed' } },
    'b3d365c5': { add: 'Add scaffolding area photo' },
    'adf45a2f': { answer: 'Enter cabinet number' },
    '1de0a7b5': { choices: { Yes: 'Has solar thermal', No: 'No solar thermal' } },
    '4a8e978c': { add: 'Add solar thermal photo' },
    '1c1070c9-1': { add: 'Add nameplate photo' },
    '7715652d': { add: 'Add indoor location photo' },
    '409f7ad8': { add: 'Add inside wall photo' },
    'ba7ef50f': { confirm: 'Garden spot is correct', change: 'Choose another spot' },
    'c53e0089': { add: 'Add power of attorney' },
    'f44ea8c2': { choices: { 'EEBUS (digital)': 'EEBUS', 'Relay contact': 'Relay contact' } },
  },

  sections: [
    { id: 'site-roof', slug: 'roof', name: 'Roof', icon: 'roof', area: 'roof', items: ['1aa2942f', 'faf31360', 'd9a11fbf', '8386b490'] },
    { id: 'site-building', slug: 'building', name: 'Building and scaffolding', icon: 'building', area: 'roof', items: ['e38f2040', 'bd6aa2b7', 'b3d365c5'] },
    {
      id: 'site-meter', slug: 'meter', name: 'Meter cabinet', icon: 'meter', area: 'meter',
      items: [
        '9b1143a1', '9e18fc3f', 'adf45a2f',
        ['02312763', '8d990f28'], ['28e68255', '56a5c6e3'], '4e92c68d', 'bbb6898c', 'c72e7218',
        ['2541a74d', '8725cdfd'], '05b94107', '2dd18f63',
      ],
    },
    {
      id: 'site-heating', slug: 'heating', name: 'Heating and hot water', icon: 'heating', area: 'heating',
      items: ['1c1070c9', 'b4da743f', 'aeea755f', '1de0a7b5', '4a8e978c', '4de79312', '7715652d', '409f7ad8', 'f2efc498'],
    },
    { id: 'site-outdoor', slug: 'heat-pump', name: 'Heat pump location', icon: 'fan', area: 'fan', items: ['aaa8f15f', '5dd345d5', 'a2aa5384', 'ba7ef50f'] },
    {
      id: 'registration', slug: 'registration', name: 'Grid registration', icon: 'doc', area: 'meter',
      items: [
        ['04111cdb', '6e3005da'], ['5b22bc4f', '493519fa'], ['f44ea8c2', '562091a5'],
        '0c08e347', 'f730f804', '3f99f655',
        ['c53e0089', 'ddae4772'], ['148134d0', '025b3032'],
      ],
    },
  ],
};
