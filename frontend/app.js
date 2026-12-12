import { visitAreas as beckerAreas } from './visit-data.js';
import { addVisit, findVisit, isDeleted, saveApi, saveFields, savePipeline, saveUploads, saveWarnings } from './visit-store.js';
import { buildModel as buildChecklist, needsAttention, actionOrder, openIssues, checklistStats as countChecklist, itemSlots as slotsOf, describeField as describe } from './checklist-model.js';
import { checklistLayout } from './checklist-layout.js';
import { mountHouse } from './house-model.js';
import { applyUpdate, checkUpdate, fieldState } from './visit-updates.js';
import { componentSummary } from './component-summaries.js';
import { simulateExtraction } from './fake-extract.js';
import { changedKeys, dedupeItems, evidenceCounts, fieldsFromRun, flagsView, installerEdits, previewFollowUps, updatesFromRun, voiceNotesOf } from './run-adapter.js';
import { audioExtension, captureName, clock as timerText, downscale, isAudioFile, pickAudioMime } from './upload-files.js';
import {
  ApiError, addedText, apiVisitRecord, checkJsonFile, createClient, editBody, freshApiId, hasFiles, hasInputs, inputsOf, mergeInputs,
  nothingToAnalyse, photoSrcFor, problemList, refineSummaryText, slotFilesBody, slotTarget,
  cameraToast, checkUnavailable, includeByDefault, photoCheckState, sendPhotosLabel,
} from './api-client.js';
import { mountAssistant } from './site-assistant.js';
import { checklistOverview } from './checklist-overview.js';
import { createSiteInputs } from './site-inputs.js';
import { mountChannelInbox } from './channel-inbox.js';
import { cleanText } from './text-summary.js';
import { summaryText } from './summary-disclosure.js';

const icons = {
  'chevron-down': '<path d="m6 9 6 6 6-6"/>',
  'chevron-right': '<path d="m9 6 6 6-6 6"/>',
  plus: '<path d="M12 5v14M5 12h14"/>',
  minus: '<path d="M5 12h14"/>',
  reset: '<path d="M3 4v6h6M3 10a9 9 0 1 1 2 8"/>',
  roof: '<path d="m2 12 10-9 10 9M5 10v10h14V10"/>',
  meter: '<path d="M13 2 4 14h7l-1 8 10-13h-8z"/>',
  heating: '<path d="M12 22c5 0 8-3 8-8 0-3-2-6-4-7 0 3-1 4-2 4 1-4-1-7-5-9 1 5-5 7-5 12 0 5 3 8 8 8Z"/>',
  fan: '<circle cx="12" cy="12" r="2"/><path d="M10 12C3 8 10 2 12 4c1 1-1 4 0 6m2 2c5-5 11 2 8 4-2 1-4-2-8-2m-3 0c2 6-5 9-7 5-1-2 3-2 6-6"/>',
  expand: '<path d="M4 10V4h6m4 0h6v6m0 4v6h-6m-4 0H4v-6"/>',
  arrow: '<path d="M12 4v16m-6-6 6 6 6-6"/>',
  close: '<path d="m6 6 12 12M18 6 6 18"/>',
  user: '<circle cx="12" cy="8" r="4"/><path d="M4 21c0-4 3.6-6.5 8-6.5s8 2.5 8 6.5"/>',
  camera: '<path d="M4 8h3.2l1.8-2.6h6l1.8 2.6H20v11H4z"/><circle cx="12" cy="13" r="3.4"/>',
  quote: '<path d="M4 5h16v11h-9l-5 4v-4H4z"/>',
  alert: '<path d="M12 3.5 2.5 20h19zM12 10v4.5M12 17.2v.3"/>',
  help: '<circle cx="12" cy="12" r="9"/><path d="M9.6 9.3a2.5 2.5 0 1 1 3.6 2.2c-.7.4-1.2 1-1.2 1.8M12 16.8v.3"/>',
  check: '<path d="m5 12.5 4.5 4.5L19 7.5"/>',
  building: '<path d="M4 21V6l8-3 8 3v15M9 21v-5h6v5M8.5 9h.01M12 9h.01M15.5 9h.01M8.5 12.5h.01M12 12.5h.01M15.5 12.5h.01"/>',
  doc: '<path d="M6 2.5h8.5L19 7v14.5H6zM14 2.5V7h5M9 12h7M9 16h7"/>',
  download: '<path d="M12 4v11m-5-5 5 5 5-5M5 20h14"/>',
  pen: '<path d="M4 20h4L19 9l-4-4L4 16zM13.5 6.5l4 4"/>',
  list: '<path d="M9 6h11M9 12h11M9 18h11"/><path d="m3.5 6 1 1 2-2M3.5 12l1 1 2-2M3.5 18l1 1 2-2"/>',
  pencil: '<path d="M4 20h4L19 9l-4-4L4 16z"/>',
  play: '<path d="M7 4.5v15l12-7.5z"/>',
  pause: '<path d="M8 5v14M16 5v14"/>',
  upload: '<path d="M12 20V9m-5 5 5-5 5 5M5 4h14"/>',
  voice: '<rect x="9" y="3" width="6" height="11" rx="3"/><path d="M5.5 11a6.5 6.5 0 0 0 13 0M12 17.5V21"/>',
  image: '<rect x="3.5" y="4.5" width="17" height="15" rx="2"/><circle cx="9" cy="10" r="1.7"/><path d="m20.5 15.5-4.5-4.5-9.5 8.5"/>',
  transcript: '<path d="M6 2.5h8.5L19 7v14.5H6zM14 2.5V7h5"/><path d="M9 11.5h7M9 15h4.5"/><path d="M9 18.5h2"/>',
  'switch-camera': '<path d="M4 8h3.2l1.8-2.6h6l1.8 2.6H20v11H4z"/><path d="M9.2 12.6a3 3 0 0 1 5.3-1.2M14.8 14.4a3 3 0 0 1-5.3 1.2"/><path d="M14.8 9.6v1.9h-1.9M9.2 17.4v-1.9h1.9"/>',
  stop: '<rect x="6.5" y="6.5" width="11" height="11" rx="2.2"/>',
};

const reducedMotion = window.matchMedia('(prefers-reduced-motion: reduce)');

function icon(name) {
  const node = document.createElement('span');
  node.className = 'icon';
  node.setAttribute('aria-hidden', 'true');
  node.innerHTML = `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round">${icons[name]}</svg>`;
  return node;
}

function element(tag, className, ...children) {
  const node = document.createElement(tag);
  if (className) node.className = className;
  node.append(...children.filter((child) => child !== null && child !== undefined && child !== false));
  return node;
}

function button(className, onClick, ...children) {
  const node = element('button', className, ...children);
  node.type = 'button';
  node.addEventListener('click', onClick);
  return node;
}

function image(source, loading = 'eager') {
  const picture = element('img');
  picture.src = source.src;
  picture.alt = source.alt;
  picture.loading = loading;
  picture.decoding = 'async';
  return picture;
}

const stage = document.querySelector('#house-stage');
const areaList = document.querySelector('#area-list');
const areaDetail = document.querySelector('#area-detail');
const overview = document.querySelector('#overview');
const checklist = document.querySelector('#checklist');
const navigation = document.querySelector('.navigation');
const topbar = document.querySelector('.topbar');
const checklistContent = document.querySelector('#checklist-content');
const filterButtons = [...document.querySelectorAll('.filter-button')];
const dialog = document.querySelector('#evidence-dialog');
const detailPanel = document.querySelector('#detail-panel');
const announcer = document.querySelector('#announcer');

/* ---------- which visit ---------- */

// /visits/<id> shows that visit; the old address (/index.html) still shows Becker.
const visitId = location.pathname.match(/^\/visits\/([a-z0-9-]+)/)?.[1] ?? 'becker';
const visit = findVisit(visitId) ?? await visitFromApi(visitId);

// A visit made with "New visit" in another tab (or before this tab): the copilot API still knows it.
async function visitFromApi(id) {
  try {
    const summary = await createClient().summary(id);
    if (summary?.source !== 'upload') return undefined;
    addVisit(apiVisitRecord(summary));
    return findVisit(id) ?? apiVisitRecord(summary);
  } catch {
    return undefined;
  }
}
const dateFormat = new Intl.DateTimeFormat('en-GB', { day: 'numeric', month: 'short', year: 'numeric' });

// The hotspots sit on the same 3D house for every visit; the photo and finding are the visit's.
const visitAreas = beckerAreas.map((area, index) => {
  if (!visit || !visit.areas && visit.id === 'becker') return area;
  const own = visit.areas?.[area.icon];
  return { ...area, photo: own?.photo ?? visit.photos?.[index] ?? null, finding: own?.finding ?? 'Photo received' };
});

/* ---------- the copilot API (through server.mjs, see api-client.js) ---------- */

const client = createClient();
// up: /api/health answered on load. id: the API visit behind this page (a fresh one per run).
// filled, costSafety: its latest result, the truth the page swaps in after every edit.
// ?live follows the pipeline's own updates, so it never edits a stored API visit from this tab.
const api = { up: false, id: new URLSearchParams(location.search).has('live') ? null : visit?.apiId ?? null, filled: null, costSafety: null, busy: false, inputs: null, spendAllowed: undefined };
// /api/health spendAllowedUsd: 0 means this server never spends (cached model answers only, $0);
// null (open) or a cap above 0 means new files are analysed by the models. The page never sends maxUsd.
const cacheOnly = () => api.spendAllowed === 0;
const cacheNote = (text) => (cacheOnly() ? text : '');
// Not kept on reload: the page re-reads the API result, which has no per-photo "not needed".
// Page-only changes the API cannot take (one photo of several marked not needed), by row key.
const localOnly = new Map();
const apiPhotoSrc = () => photoSrcFor(api.id);
const API_STEP = 450;

const pins = [];
const options = [];
let house;
let activeArea = visitAreas.findIndex((area) => area.icon === 'meter');
let hoveredArea = null;
let attentionOnly = false;
let model;
let transcript;
let template;

/* ---------- state ---------- */

// The field states the page shows, keyed like recordedFields. The sample page starts with
// the recorded visit; with ?live it starts empty and fills from the pipeline's updates.
// Everything on the page (overview, detail panel, header, 3D hotspots) is drawn from it.
const liveMode = new URLSearchParams(location.search).has('live');
const fields = {};
// Until the pipeline says it is done, a question without an answer is still being worked
// on rather than missing.
let finalized = true;
// Checklist item id (8 characters) → number of photo slots, or 0. Filled once loaded.
const itemSlots = new Map();
// What the AI drafted for each field, and what the installer changed since.
const aiDrafts = new Map();
const changeLog = [];

function loadSample() {
  for (const key of Object.keys(fields)) delete fields[key];
  for (const [key, value] of Object.entries(visit.fields ?? {})) {
    fields[key] = value.slots ? { slots: [...value.slots] } : { ...value };
  }
  finalized = visit.pipeline === 'done';
}

// The heading, tab title and notes for this visit.
function showVisit() {
  document.title = `VisitLens · ${visit.name}`;
  document.querySelector('#property-name').textContent = visit.name;
  document.querySelector('.topbar-context-name').textContent = visit.name;
  document.querySelector('.visit-address').textContent = visit.address;
  const time = document.querySelector('.visit-meta time');
  time.dateTime = visit.date;
  time.textContent = dateFormat.format(new Date(`${visit.date}T12:00`));
  document.querySelector('.visit-installer').textContent = visit.installer;
  const note = document.querySelector('.visit-note');
  const notes = [];
  if (api.id) {
    if (api.filled) {
      if (cacheOnly()) notes.push('Copilot answers, made from cached model answers only ($0).');
      if (visit.warnings?.length) notes.push(`Upload notes: ${visit.warnings.join('; ')}.`);
      if (api.costSafety && !api.costSafety.complete && api.costSafety.message) notes.push(`Note: ${api.costSafety.message}`);
    } else if (!api.up) {
      notes.push('Not connected to the copilot API: these are the answers saved in this tab, and edits are not saved to the copilot.');
    }
  } else {
    if (visit.recorded && !liveMode) notes.push('Recorded sample: these answers were written by hand from the transcript to show the interface. They are not copilot output.');
    if (visit.source === 'reonic' && visit.pipeline !== 'done') {
      notes.push('The copilot has not run on this visit yet. Reonic’s transcript is loaded, and answers appear once the pipeline runs.');
      if (visit.testcase) notes.push(api.up ? 'Press “Run the copilot” to run it on this visit’s photos and conversation.' : 'The copilot API is not running, so it cannot be run from this page.');
    }
  }
  const uploaded = api.id ? 0 : visit.uploads?.files?.length ?? 0;
  if (uploaded) notes.push(`Includes ${uploaded} added ${uploaded === 1 ? 'file' : 'files'} read by a stand-in for testing: answers marked “Simulated” are not copilot output.`);
  if (visit.source === 'upload' && !api.id && !liveMode) notes.push('Processing. Open the live view to follow the copilot’s draft.');
  note.replaceChildren(...(notes.length ? [summaryText(notes, { key: `visit-note:${notes.join(' ')}`, max: 110 })] : []));
  note.hidden = !notes.length;
}

// A transcript typed or pasted in "New visit": one line per paragraph.
function typedTranscript(text = '') {
  return { segments: text.split(/\n+/).map((line) => line.trim()).filter(Boolean).map((line) => ({ timeSeconds: 0, speaker: 'Transcript', text: line })) };
}

// Installer edits are kept for this tab, so the visits board shows the same counts.
function keepFields() {
  saveFields(visit.id, fieldsForStorage());
}

// API memo quotes are loaded from the visit, not copied into browser session storage.
function fieldsForStorage() {
  return JSON.parse(JSON.stringify(fields, (key, value) => key === 'voiceNotes' ? undefined : value));
}

// "Fischer 03:12", or just "Note · notes.txt" for lines that have no time (added notes).
const spokenAt = (segment) => [speakerName(segment.speaker), timestamp(segment.timeSeconds)].filter(Boolean).join(' ');
const atTime = (seconds) => (Number.isFinite(seconds) ? ` at ${timestamp(seconds)}` : '');

function timestamp(seconds) {
  if (!Number.isFinite(seconds)) return '';
  const minutes = String(Math.floor(seconds / 60)).padStart(2, '0');
  const remainder = String(Math.floor(seconds % 60)).padStart(2, '0');
  return `${minutes}:${remainder}`;
}

const clock = (date) => date.toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' });

// Who said a line. An API visit uses the roles the copilot found in the transcript (Speaker 2 is not always
// the homeowner); a recorded sample uses its own list, or the usual installer/homeowner pair.
const ROLE_NAMES = { consultant: 'Installer', homeowner: 'Homeowner', other_present: 'Other person', media: 'Video' };
let apiSpeakers = null;

function speakerName(speaker) {
  if (apiSpeakers) return ROLE_NAMES[apiSpeakers[speaker]] ?? speaker;
  return (visit?.speakers ?? { 'Speaker 1': 'Installer', 'Speaker 2': 'Homeowner' })[speaker] ?? speaker;
}

function announce(text) {
  announcer.textContent = '';
  requestAnimationFrame(() => { announcer.textContent = text; });
}

function excerptFigure(index, className = 'excerpt') {
  const { timeSeconds, speaker, text } = transcript.segments[index] ?? { speaker: '', text: '(line not available)' };
  return element('figure', className,
    element('blockquote', '', text),
    element('figcaption', '', speakerName(speaker), element('span', 'timestamp', timestamp(timeSeconds))));
}

/* ---------- evidence and transcript dialog ---------- */

function memoFigure(note, className = '') {
  return element('figure', className, element('blockquote', '', note.quote),
    element('figcaption', '', 'Installer voice note', Number.isFinite(note.time) && note.time > 0
      ? element('span', 'timestamp', `approx. ${timestamp(note.time)}`) : null));
}

function openEvidence(title, field) {
  const content = document.querySelector('#evidence-content');
  document.querySelector('#evidence-title').textContent = title;
  content.replaceChildren();
  if (field.image) content.append(element('figure', 'evidence-photo', image(field.image)));
  if (field.excerpts?.length) {
    content.append(element('h3', 'evidence-section-title', 'From the visit conversation'));
    for (const index of field.excerpts) {
      const figure = excerptFigure(index);
      content.append(figure);
      figure.append(button('transcript-jump', () => openTranscript(index), 'Open in transcript'));
    }
  }
  if (field.voiceNotes?.length) content.append(element('h3', 'evidence-section-title', 'From installer voice notes'),
    ...field.voiceNotes.map((note) => memoFigure(note)));
  dialog.showModal();
  dialog.scrollTop = 0;
}

// The whole visit conversation, scrolled to one segment.
function openTranscript(index) {
  const content = document.querySelector('#evidence-content');
  document.querySelector('#evidence-title').textContent = 'Visit conversation';
  const list = element('ol', 'transcript', ...transcript.segments.map((segment, i) => {
    const item = element('li', `transcript-line${i === index ? ' is-target' : ''}`,
      element('span', 'transcript-meta', speakerName(segment.speaker), element('span', 'timestamp', timestamp(segment.timeSeconds))),
      element('p', '', segment.text));
    if (i === index) item.tabIndex = -1;
    return item;
  }));
  content.replaceChildren(list);
  if (!dialog.open) dialog.showModal();
  const target = list.children[index];
  target?.scrollIntoView({ block: 'center' });
  target?.focus({ preventScroll: true });
}

/* ---------- areas: hotspots, list and panel ---------- */

function areaEntry(area, slot) {
  return model?.entries.filter((entry) => entry.id8 === area.evidenceField)[slot ?? 0];
}

// The checklist field an area's hotspot reports on, and the one holding its evidence.
function areaTarget(area) {
  return areaEntry(area, area.targetSlot ?? area.evidenceSlot)?.field ?? {};
}

function areaEvidence(area) {
  return areaEntry(area, area.evidenceSlot)?.field ?? {};
}

// An area's photo is shown once an update has delivered it.
function areaPhoto(area) {
  const own = areaEvidence(area).image;
  if (own) return own;
  if (area.photo && model?.entries.some(({ field }) => field.image?.src === area.photo.src)) return area.photo;
  return null;
}

const areaPhotoArrived = (area) => Boolean(areaPhoto(area));

function areaFinding(area) {
  const evidence = areaEvidence(area);
  return evidence.value || evidence.image ? area.finding : 'Waiting for data';
}

function areaComponent(area) {
  return model.components.find((component) => component.entries.some((entry) => entry.id8 === area.evidenceField));
}

function statusLabel(field) {
  const status = field.status ?? 'Filled';
  return element('span', `status status-${status.toLowerCase().replace(/[^a-z]+/g, '-')}`, status);
}

// The headings already on screen for an entry: stripped from the start of its notes.
function namesOf(entry, ...more) {
  return [entry?.label, entry?.short, entry?.item?.title, ...more].filter(Boolean);
}

function renderAreas() {
  visitAreas.forEach((area, index) => {
    const pin = element('button', 'pin', icon(area.icon), element('span', 'pin-label', area.name));
    pin.type = 'button';
    pin.hidden = true;
    pin.setAttribute('aria-label', area.name);
    pin.setAttribute('aria-controls', 'area-detail');
    pin.addEventListener('click', () => selectArea(index));
    pin.style.setProperty('--i', index);
    stage.append(pin);
    pins.push(pin);

    const option = button('area-option', () => selectArea(index));
    option.setAttribute('aria-controls', 'area-detail');
    areaList.append(option);
    options.push(option);

    for (const control of [pin, option]) {
      control.addEventListener('pointerenter', () => hoverArea(index));
      control.addEventListener('pointerleave', () => hoverArea(null));
      control.addEventListener('focus', () => hoverArea(index));
      control.addEventListener('blur', () => hoverArea(null));
    }
  });
  house = mountHouse({
    stage,
    areas: visitAreas,
    pins,
    onPick: (index) => selectArea(index),
    onHover: (index) => hoverArea(index),
  });
}

// Hotspot glow, area list and the open area panel follow the field states.
function updateAreas() {
  const attention = visitAreas.map((area) => needsAttention(areaTarget(area)));
  visitAreas.forEach((area, index) => {
    pins[index].toggleAttribute('data-attention', attention[index]);
    const target = areaTarget(area);
    options[index].replaceChildren(
      areaPhotoArrived(area) ? image(areaPhoto(area)) : element('span', 'area-option-placeholder', icon(area.icon)),
      element('span', 'area-option-text',
        element('span', 'area-option-name', area.name),
        attention[index] ? statusLabel(target) : element('span', 'area-option-finding', areaFinding(area))));
  });
  house?.setAttention(attention);
  if (areaDetail.dataset.mode === 'area' && activeArea >= 0) renderPanel(activeArea);
}

function hoverArea(index) {
  if (hoveredArea === index) return;
  hoveredArea = index;
  house?.setHovered(index);
  pins.forEach((pin, i) => pin.classList.toggle('is-hovered', i === index));
  options.forEach((option, i) => option.classList.toggle('is-hovered', i === index));
}

function renderPanel(index) {
  const area = visitAreas[index];
  const target = areaTarget(area);
  const evidence = areaEvidence(area);
  const arrived = areaPhotoArrived(area);

  let photo;
  if (arrived) {
    photo = button('panel-photo', () => openEvidence(area.name, { image: areaPhoto(area) }), image(areaPhoto(area)), element('span', 'enlarge', icon('expand')));
    photo.setAttribute('aria-label', `Enlarge ${area.name} photo`);
  } else {
    photo = element('div', 'panel-photo panel-photo-missing', icon('camera'), element('span', '', 'No photo yet'));
  }

  const targetEntry = areaEntry(area, area.targetSlot ?? area.evidenceSlot);
  const attention = needsAttention(target)
    ? element('div', 'panel-attention', statusLabel(target),
      summaryText(target.note, { names: namesOf(targetEntry, area.name), key: `area:${targetEntry?.key}:${target.note}` }))
    : null;
  const quote = evidence.excerpts?.length ? excerptFigure(evidence.excerpts[0], 'panel-quote')
    : evidence.voiceNotes?.length ? memoFigure(evidence.voiceNotes[0], 'panel-quote') : null;
  const component = areaComponent(area);
  const details = component ? detailLink(component, 'button button-quiet', 'See all details', targetEntry?.key) : null;

  const body = element('div', 'panel-body',
    element('h2', 'panel-title', area.name),
    element('p', 'panel-finding', areaFinding(area)),
    attention,
    quote,
    element('div', 'panel-actions',
      details,
      arrived || evidence.excerpts?.length || evidence.voiceNotes?.length
        ? button('button button-quiet', () => openEvidence(area.name, { ...evidence, image: arrived ? areaPhoto(area) : undefined }), 'View evidence')
        : null));
  const back = button('panel-back', showChecklistGlance, icon('list'), element('span', '', 'Overview'));
  back.setAttribute('aria-label', 'Back to the checklist overview');
  areaDetail.replaceChildren(photo, body, back);
  areaDetail.dataset.area = area.icon;
  areaDetail.dataset.mode = 'area';
  areaDetail.setAttribute('aria-live', 'polite');
  areaDetail.setAttribute('aria-label', 'Selected area');

  pins.forEach((pin, i) => pin.setAttribute('aria-pressed', String(i === index)));
  options.forEach((option, i) => option.setAttribute('aria-pressed', String(i === index)));
}

function selectArea(index) {
  const changed = index !== activeArea;
  activeArea = index;
  house?.focus(index);
  if (changed || areaDetail.dataset.mode !== 'area') renderPanel(index);
  assistant.render();
}

/* ---------- checklist overview: the side panel while no area is picked ---------- */

let glanceSignature = '';

// Progress, open issues and one clickable row per component; a row opens that component's details.
function renderChecklistGlance({ force = false } = {}) {
  if (!model || areaDetail.dataset.mode === 'area') return;
  const data = checklistOverview(model);
  const signature = JSON.stringify([data, finalized]);
  if (!force && signature === glanceSignature && areaDetail.dataset.mode === 'overview') return;
  glanceSignature = signature;
  const had = areaDetail.contains(document.activeElement) ? document.activeElement.dataset.slug : null;

  const ring = element('span', 'glance-ring', element('span', 'glance-ring-value', `${data.percent}%`));
  ring.style.setProperty('--p', data.percent);
  ring.setAttribute('aria-hidden', 'true');
  const title = element('h2', 'glance-title', 'Checklist overview');
  title.id = 'glance-title';
  title.tabIndex = -1;
  const head = element('header', 'glance-head', ring,
    element('div', 'glance-head-text', title,
      element('p', 'glance-sub', `${data.filled} of ${data.total} answered`, finalized ? null : ' · still drafting')));
  const stat = (name, tone, text) => element('li', `glance-stat glance-stat-${tone}`, icon(name), element('span', '', text));
  const stats = element('ul', 'glance-stats',
    data.open ? stat('alert', 'open', `${data.open} to resolve`) : stat('check', 'done', finalized ? 'Nothing to resolve' : 'No issues yet'),
    data.missingPhotos ? stat('camera', 'open', `${data.missingPhotos} ${data.missingPhotos === 1 ? 'photo' : 'photos'} missing`) : null,
    data.conflicts ? stat('swap', 'conflict', `${data.conflicts} ${data.conflicts === 1 ? 'conflict' : 'conflicts'}`) : null);
  stats.setAttribute('aria-label', 'Checklist status');

  const marks = (row) => {
    if (row.status === 'sign') return [element('span', 'glance-note', 'To sign')];
    if (row.status === 'settled') return [element('span', 'glance-note glance-note-done', icon('check'), 'Done')];
    if (row.status === 'waiting') return [element('span', 'glance-note', 'Waiting')];
    return [
      row.conflicts ? element('span', 'glance-mark glance-mark-conflict', icon('swap'), String(row.conflicts)) : null,
      row.missing + row.review ? element('span', 'glance-mark glance-mark-open', icon('help'), String(row.missing + row.review)) : null,
      row.photos ? element('span', 'glance-mark glance-mark-open', icon('camera'), String(row.photos)) : null,
    ];
  };
  const rows = data.rows.map((row) => {
    const bar = element('span', 'glance-bar', element('span', 'glance-bar-done'), element('span', 'glance-bar-open'));
    bar.style.setProperty('--answered', row.size ? row.answered / row.size : 0);
    bar.style.setProperty('--open', row.size ? row.open / row.size : 0);
    const marksNode = element('span', 'glance-marks', ...marks(row));
    const control = button(`glance-row glance-row-${row.status}`, () => openDetail(row.slug),
      element('span', 'section-icon', icon(row.icon)),
      element('span', 'glance-row-main',
        element('span', 'glance-row-top', element('span', 'glance-row-name', row.name),
          element('span', 'glance-row-count', row.status === 'sign' ? String(row.size) : `${row.answered}/${row.size}`)),
        element('span', 'glance-row-bottom', bar, marksNode)),
      icon('chevron-right'));
    control.dataset.slug = row.slug;
    control.setAttribute('aria-label', `${row.label} Open details.`);
    return element('li', '', control);
  });
  const list = element('ul', 'glance-list', ...rows);
  list.setAttribute('aria-labelledby', 'glance-title');
  areaDetail.replaceChildren(element('div', 'glance', head, stats, list,
    element('p', 'glance-tip', 'Pick a spot on the house for its photo and evidence.')));
  areaDetail.dataset.mode = 'overview';
  delete areaDetail.dataset.area;
  // Redrawn after every edit and run: not read out each time; the rows say their own state.
  areaDetail.setAttribute('aria-live', 'off');
  areaDetail.setAttribute('aria-label', 'Checklist overview');
  if (had) areaDetail.querySelector(`.glance-row[data-slug="${CSS.escape(had)}"]`)?.focus();
}

function showChecklistGlance() {
  activeArea = -1;
  house?.overview();
  pins.forEach((pin) => pin.setAttribute('aria-pressed', 'false'));
  options.forEach((option) => option.setAttribute('aria-pressed', 'false'));
  areaDetail.dataset.mode = '';
  renderChecklistGlance({ force: true });
  areaDetail.querySelector('.glance-title')?.focus({ preventScroll: true });
  assistant.render();
}

/* ---------- shared pieces ---------- */

function formatValue(value) {
  return Array.isArray(value) ? value.join(', ') : value;
}

function statusPill(field) {
  if (!needsAttention(field)) return null;
  return element('span', `pill pill-${field.status.toLowerCase().replace(/[^a-z]+/g, '-')}`, field.status);
}

function preferredExcerpt(field) {
  if (!field.excerpts?.length) return undefined;
  return field.excerpts.find((index) => transcript.segments[index]?.speaker !== 'Speaker 1') ?? field.excerpts[0];
}

// Where an answer came from, such as "Photo · Homeowner 19:12" (also used by the PDF).
function sourceText(field) {
  const parts = [];
  if (field.image) parts.push('Photo');
  const index = preferredExcerpt(field);
  if (index !== undefined) {
    const segment = transcript.segments[index];
    parts.push(spokenAt(segment));
  }
  if (field.by === 'installer') parts.push('Installer');
  if (field.voiceNotes?.length) parts.push('Installer voice note');
  return parts.join(' · ').trim();
}

// How sure the draft is. The pipeline may send a number; otherwise it is judged by the
// evidence behind the answer: a photo and a quote, or two quotes, count as high.
function confidence(field) {
  if (field.by === 'installer') return null;
  if (field.status && !['Conflicting', 'Needs review'].includes(field.status)) return null;
  if (typeof field.confidence === 'number') return field.confidence >= 0.8 ? 'High' : field.confidence >= 0.5 ? 'Medium' : 'Low';
  if (field.status === 'Conflicting') return 'Low';
  if (field.status === 'Needs review') return 'Medium';
  const sources = (field.image ? 1 : 0) + (field.excerpts?.length ?? 0);
  return sources >= 2 ? 'High' : sources === 1 ? 'Medium' : 'Low';
}

function emptyText(entry) {
  const { status } = entry.field;
  if (status === 'Waiting') return 'Waiting for data';
  if (status === 'Not applicable' || status === 'Not recorded') return status;
  return entry.kind === 'photo' ? 'No photo' : 'No answer';
}

function verifiedAnswer(id8) {
  const entry = model.entries.find((candidate) => candidate.id8 === id8 && !candidate.field.status && (candidate.field.value || candidate.field.image));
  if (!entry) return undefined;
  return formatValue(entry.field.value) || entry.field.image?.alt;
}

// The summary as pieces: plain text, or { id, text } for a phrase backed by a checklist item.
function summaryFor(component) {
  if (component.isSignatures) {
    const count = component.signatures.length;
    return [`${count} signature ${count === 1 ? 'field is' : 'fields are'} left blank. The consultant signs after reviewing the checklist.`];
  }
  const { entries } = component;
  if (entries.length && entries.every(({ field }) => field.status === 'Waiting')) return ['Waiting for data from the visit.'];
  const photos = entries.filter((entry) => entry.kind === 'photo' && entry.field.status !== 'Not applicable');
  const pieces = componentSummary(component.slug, verifiedAnswer, {
    photos: { total: photos.length, taken: photos.filter(({ field }) => field.image).length },
  });
  if (pieces.length) return pieces;
  const applicable = entries.filter(({ field }) => field.status !== 'Not applicable');
  return [`${applicable.filter(({ field }) => !field.status).length} of ${applicable.length} answers filled.`];
}

function summaryNode(component, className) {
  const node = element('p', className);
  for (const piece of summaryFor(component)) node.append(typeof piece === 'string' ? piece : evidencePhrase(piece));
  return node;
}

// An answer phrase in a summary: underlined; hover shows its source, click opens it.
function evidencePhrase({ id, text }) {
  const entry = model.entries.find((candidate) => candidate.id8 === id && !candidate.field.status && (candidate.field.value || candidate.field.image));
  const field = entry?.field;
  if (!field?.image && !field?.excerpts?.length) return text;
  const index = preferredExcerpt(field);
  // A span, not a <button>: buttons cannot wrap across lines inside a sentence.
  const phrase = element('span', 'evidence-phrase', text);
  phrase.tabIndex = 0;
  phrase.setAttribute('role', 'button');
  const open = () => {
    hideEvidencePop();
    if (field.image) openEvidence(entry.short ?? entry.label, field);
    else openTranscript(index);
  };
  phrase.addEventListener('click', open);
  phrase.addEventListener('keydown', (event) => {
    if (event.key !== 'Enter' && event.key !== ' ') return;
    event.preventDefault();
    open();
  });
  phrase.setAttribute('aria-label', `${text}. Source: ${sourceText(field)}. Open it.`);
  phrase.addEventListener('pointerenter', (event) => { if (event.pointerType === 'mouse') showEvidencePop(phrase, entry); });
  phrase.addEventListener('pointerleave', hideEvidencePop);
  phrase.addEventListener('focus', () => showEvidencePop(phrase, entry));
  phrase.addEventListener('blur', hideEvidencePop);
  return phrase;
}

let evidencePop;
function showEvidencePop(anchor, entry) {
  hideEvidencePop();
  const { field } = entry;
  const index = preferredExcerpt(field);
  const segment = index !== undefined ? transcript.segments[index] : null;
  evidencePop = element('div', 'evidence-pop',
    field.image ? image(field.image) : null,
    segment && !field.image ? element('p', 'evidence-pop-quote', `“${segment.text}”`) : null,
    element('p', 'evidence-pop-source', icon(field.image ? 'camera' : 'quote'), sourceText(field)));
  evidencePop.setAttribute('aria-hidden', 'true');
  // Inside the detail panel the preview must sit in the same top layer.
  (anchor.closest('dialog') ?? document.body).append(evidencePop);
  const box = anchor.getBoundingClientRect();
  const width = evidencePop.offsetWidth;
  const height = evidencePop.offsetHeight;
  const left = Math.min(Math.max(8, box.left), window.innerWidth - width - 8);
  const below = box.bottom + 8 + height < window.innerHeight;
  evidencePop.style.left = `${left}px`;
  evidencePop.style.top = `${below ? box.bottom + 8 : box.top - height - 8}px`;
}

function hideEvidencePop() {
  evidencePop?.remove();
  evidencePop = undefined;
}
window.addEventListener('scroll', hideEvidencePop, { passive: true, capture: true });

function componentStatus(component) {
  if (component.isSignatures) return { text: 'Not signed yet', tone: 'quiet' };
  const open = openIssues(component).length;
  if (open) return { text: `${open} to resolve`, tone: 'open' };
  const waiting = component.entries.filter(({ field }) => field.status === 'Waiting').length;
  if (waiting === component.entries.length) return { text: 'Waiting for data', tone: 'quiet' };
  if (waiting) return { text: 'In progress', tone: 'quiet' };
  return { text: 'All settled', tone: 'settled' };
}

function statusBadge(component) {
  const { text, tone } = componentStatus(component);
  return element('span', `card-status card-status-${tone}`, tone === 'settled' ? icon('check') : null, text);
}

function detailHref(slug, field) {
  const url = new URL(location.href);
  url.searchParams.set('detail', slug);
  if (field) url.searchParams.set('field', field);
  else url.searchParams.delete('field');
  url.hash = '';
  return `${url.pathname}${url.search}`;
}

function detailLink(component, className, text, field) {
  const link = element('a', className, text);
  link.href = detailHref(component.slug, field);
  link.dataset.detail = component.slug;
  if (field) link.dataset.field = field;
  return link;
}

/* ---------- actions on an open issue ---------- */

const photoInput = Object.assign(document.createElement('input'), { type: 'file', accept: 'image/*', hidden: true });
let photoTarget;
photoInput.addEventListener('change', () => {
  const file = photoInput.files[0];
  photoInput.value = '';
  if (!file || !photoTarget || !file.type.startsWith('image/')) return;
  const entry = photoTarget;
  photoTarget = undefined;
  // The thumbnail shows at once; on an API visit the original file (never a re-encoded copy,
  // which would miss the model cache) goes to the copilot for this slot.
  commitEdit(entry, {
    photo: { src: URL.createObjectURL(file), alt: `${entry.label}, photo added by the installer` },
    value: 'Added by the installer',
  }, { file });
});

function pickPhoto(entry) {
  photoTarget = entry;
  // Inside an open modal the rest of the page is inert, so the picker goes with it.
  (detailPanel.open ? detailPanel : document.body).append(photoInput);
  photoInput.click();
}

function editAnswer(entry, place) {
  if (place === 'card') {
    openDetail(entry.component, { field: entry.key, edit: true });
    return;
  }
  detailState.editing = entry.key;
  renderDetail({ keepScroll: true });
  detailPanel.querySelector(`#detail-${CSS.escape(entry.key)} .field-editor :is(button, textarea)`)?.focus();
}

function actionButton(text, onClick, { iconName, label, kind = 'quiet' } = {}) {
  const node = button(`action action-${kind}`, onClick, iconName ? icon(iconName) : null, element('span', '', text));
  if (label) node.setAttribute('aria-label', label);
  return node;
}

// The built-in action for an issue: pick a value, add a photo or answer.
function issueActions(entry, place) {
  const { field, item } = entry;
  const name = entry.short ?? entry.label;
  const labels = checklistLayout.actions?.[entry.key] ?? checklistLayout.actions?.[entry.id8] ?? {};
  if (field.status === 'Conflicting' && field.options?.length) {
    return field.options.map((option) => {
      const text = labels.pick?.(formatValue(option.value)) ?? formatValue(option.value);
      return actionButton(text, () => commitEdit(entry, { value: option.value, excerpts: option.excerpts }),
        { kind: 'choice', label: `${name}: ${text}` });
    });
  }
  if (entry.kind === 'photo') {
    const text = labels.add ?? 'Add photo';
    const list = [actionButton(text, () => pickPhoto(entry), { iconName: 'camera', kind: 'primary', label: `${name}: ${text}` })];
    if (field.status === 'Needs review') {
      list.push(actionButton('Not needed', () => commitEdit(entry, { status: 'Not applicable' }), { label: `${name}: not needed` }));
    }
    return list;
  }
  if (field.status === 'Needs review' && field.value) {
    const confirm = labels.confirm ?? 'Confirm';
    const change = labels.change ?? 'Change';
    return [
      actionButton(confirm, () => commitEdit(entry, { value: field.value, excerpts: field.excerpts, photo: field.image }), { kind: 'primary', iconName: 'check', label: `${name}: ${confirm}` }),
      actionButton(change, () => editAnswer(entry, place), { label: `${name}: ${change}` }),
    ];
  }
  if (item.type === 'Radio' && item.parts.length <= 3) {
    return item.parts.map((part) => {
      const text = labels.choices?.[part.text] ?? part.text;
      return actionButton(text, () => commitEdit(entry, { value: part.text }), { kind: 'choice', label: `${name}: ${text}` });
    });
  }
  const answer = labels.answer ?? 'Answer';
  return [actionButton(answer, () => editAnswer(entry, place), { kind: 'primary', iconName: 'pencil', label: `${name}: ${answer}` })];
}

/* ---------- main page: one card per component ---------- */

function keyPoint(entry) {
  const { field } = entry;
  const photoNeeded = entry.kind === 'photo';
  const iconName = field.status === 'Conflicting' ? 'alert' : photoNeeded ? 'camera' : field.status === 'Needs review' ? 'help' : 'pencil';
  return element('li', `key-point key-point-${field.status.toLowerCase().replace(/[^a-z]+/g, '-')}`,
    icon(iconName),
    element('div', 'key-point-text',
      element('p', 'key-point-label', entry.short ?? entry.label),
      summaryText(field.note ?? (photoNeeded ? 'Photo needed.' : 'No answer recorded yet.'),
        { className: 'key-point-note', names: namesOf(entry), key: `card:${entry.key}:${field.note}` })),
    element('div', 'key-point-actions', ...issueActions(entry, 'card')));
}

function componentCard(component) {
  const open = component.isSignatures ? [] : openIssues(component);
  const card = element('article', `component-card component-${component.slug} ${open.length ? 'has-issues' : 'is-settled'}`);
  card.id = `card-${component.slug}`;
  card.tabIndex = -1;
  const title = element('h3', 'card-title', component.name);
  title.id = `card-${component.slug}-title`;
  card.setAttribute('aria-labelledby', title.id);
  card.append(
    element('header', 'card-header', element('span', 'section-icon', icon(component.icon)), title, statusBadge(component)),
    summaryNode(component, 'card-summary'));
  if (open.length) card.append(element('ul', 'key-points', ...open.slice(0, 2).map(keyPoint)));
  const more = open.length > 2 ? element('span', 'card-more', `${open.length - 2} more in the details`) : null;
  const link = detailLink(component, 'card-link', 'See all details →');
  link.setAttribute('aria-label', `See all details: ${component.name}`);
  card.append(element('footer', 'card-footer', more, link));
  return card;
}

/* ---------- "What the customer wants": the hero above the components ---------- */

// The transcript lines behind a fact: the excerpts that mention it, each followed by the
// reply to it when the reply is an excerpt too ("That's important to me").
function factQuotes(field, pattern) {
  const excerpts = field.excerpts ?? [];
  if (!pattern) return [...excerpts].sort((a, b) => (transcript.segments[a]?.speaker === 'Speaker 1') - (transcript.segments[b]?.speaker === 'Speaker 1')).slice(0, 2);
  const picked = [];
  for (const index of excerpts) {
    if (!pattern.test(transcript.segments[index]?.text ?? '')) continue;
    picked.push(index);
    const reply = index + 1;
    if (excerpts.includes(reply) && transcript.segments[reply].speaker !== transcript.segments[index].speaker) picked.push(reply);
  }
  return [...new Set(picked)].slice(0, 2);
}

function wishFacts(component) {
  return checklistLayout.wishFacts.map((rule) => {
    const entry = component.entries.find((candidate) => candidate.id8 === rule.item);
    const field = entry?.field;
    const settled = field && !field.status && field.value;
    const fact = settled ? rule.pick(formatValue(field.value)) : null;
    return { rule, entry, field, fact, quotes: fact ? factQuotes(field, rule.quotes) : [] };
  });
}

function showFactPop(anchor, quotes) {
  hideEvidencePop();
  evidencePop = element('div', 'evidence-pop evidence-pop-quotes', ...quotes.map((index) => {
    const segment = transcript.segments[index];
    return element('div', 'evidence-pop-line',
      element('p', 'evidence-pop-quote', `“${segment.text}”`),
      element('p', 'evidence-pop-source', icon('quote'), spokenAt(segment)));
  }));
  evidencePop.setAttribute('aria-hidden', 'true');
  document.body.append(evidencePop);
  const box = anchor.getBoundingClientRect();
  const left = Math.min(Math.max(8, box.left), window.innerWidth - evidencePop.offsetWidth - 8);
  const below = box.bottom + 8 + evidencePop.offsetHeight < window.innerHeight;
  evidencePop.style.left = `${left}px`;
  evidencePop.style.top = `${below ? box.bottom + 8 : box.top - evidencePop.offsetHeight - 8}px`;
}

function factTile({ rule, field, fact, quotes }) {
  const label = element('span', 'fact-label', rule.label);
  if (!fact) {
    const waiting = !field || field.status === 'Waiting';
    const text = waiting ? 'Waiting for data' : needsAttention(field) ? 'To resolve' : 'Not mentioned';
    return element('div', `fact-tile is-empty${!waiting && needsAttention(field) ? ' is-open' : ''}`, label, element('span', 'fact-value', text));
  }
  const children = [label, element('span', 'fact-value', fact.value), fact.detail ? element('span', 'fact-detail', fact.detail) : null];
  if (!quotes.length) return element('div', 'fact-tile', ...children);
  const homeowner = quotes.find((index) => transcript.segments[index].speaker !== 'Speaker 1') ?? quotes[0];
  const segment = transcript.segments[homeowner];
  const tile = button('fact-tile has-evidence', () => {
    hideEvidencePop();
    openTranscript(homeowner);
  }, ...children, element('span', 'fact-source', icon('quote'), spokenAt(segment)));
  tile.setAttribute('aria-label', `${rule.label}: ${fact.value}${fact.detail ? `, ${fact.detail}` : ''}. Source: ${speakerName(segment.speaker)}${atTime(segment.timeSeconds)}, “${segment.text}”. Open in the transcript.`);
  tile.addEventListener('pointerenter', (event) => { if (event.pointerType === 'mouse') showFactPop(tile, quotes); });
  tile.addEventListener('pointerleave', hideEvidencePop);
  tile.addEventListener('focus', () => showFactPop(tile, quotes));
  tile.addEventListener('blur', hideEvidencePop);
  return tile;
}

// An open issue on the hero: one slim row with its actions, not a full box.
function issueRow(entry) {
  const { field } = entry;
  const iconName = field.status === 'Conflicting' ? 'alert' : entry.kind === 'photo' ? 'camera' : field.status === 'Needs review' ? 'help' : 'pencil';
  return element('li', `issue-row issue-row-${field.status.toLowerCase().replace(/[^a-z]+/g, '-')}`,
    icon(iconName),
    summaryText(field.note || (entry.kind === 'photo' ? 'Photo needed.' : 'No answer recorded yet.'), {
      className: 'issue-row-text', names: namesOf(entry), key: `hero:${entry.key}:${field.note}`,
      prefix: [element('strong', '', entry.short ?? entry.label)] }),
    element('div', 'issue-row-actions', ...issueActions(entry, 'card')));
}

function wishesHero(component) {
  const open = openIssues(component);
  const card = element('article', `component-card wishes-hero ${open.length ? 'has-issues' : 'is-settled'}`);
  card.id = `card-${component.slug}`;
  card.tabIndex = -1;
  const title = element('h3', 'card-title', component.name);
  title.id = `card-${component.slug}-title`;
  card.setAttribute('aria-labelledby', title.id);
  const link = detailLink(component, 'card-link', 'See all details →');
  link.setAttribute('aria-label', `See all details: ${component.name}`);
  const facts = element('div', 'fact-tiles', ...wishFacts(component).map(factTile));
  facts.setAttribute('role', 'group');
  facts.setAttribute('aria-label', 'Key facts');
  card.append(
    element('header', 'card-header', element('span', 'section-icon', icon(component.icon)), title, statusBadge(component), link),
    element('div', 'hero-body', summaryNode(component, 'hero-summary'), facts));
  if (open.length) {
    card.append(element('ul', 'issue-rows', ...open.slice(0, 2).map(issueRow)));
    if (open.length > 2) card.append(element('p', 'card-more', `${open.length - 2} more in the details`));
  }
  return card;
}

function renderOverview() {
  const shown = (component) => !attentionOnly || (!component.isSignatures && openIssues(component).length);
  const [wishes, ...rest] = model.components;
  const cards = rest.filter(shown).map(componentCard);
  const hero = shown(wishes) ? wishesHero(wishes) : null;
  checklistContent.replaceChildren(...(hero || cards.length
    ? [hero, cards.length ? element('div', 'component-grid', ...cards) : null].filter(Boolean)
    : [element('p', 'section-empty', icon('check'), element('span', '', 'Nothing on this checklist needs attention.'))]));
}

/* ---------- flags and follow-up questions (from the copilot's result) ---------- */

const flagsSection = document.querySelector('#flags');
const flagsContent = document.querySelector('#flags-content');
const flagsFilter = flagsSection.querySelector('.flags-filter');
const flagsNav = navigation.querySelector('a[href="#flags"]');
const LEVEL_NAMES = { high: 'High', medium: 'Medium', low: 'Low' };
const CATEGORY_NAMES = { missing: 'Missing', conflict: 'Conflict', overlooked: 'Overlooked', quality: 'Photo quality', safety: 'Safety' };
const CATEGORY_ICONS = { missing: 'help', conflict: 'swap', overlooked: 'eye', quality: 'camera', safety: 'alert' };
Object.assign(icons, {
  swap: '<path d="M7 4 3 8l4 4M3 8h14M17 12l4 4-4 4M21 16H7"/>',
  eye: '<path d="M2.5 12S6 5.5 12 5.5 21.5 12 21.5 12 18 18.5 12 18.5 2.5 12 2.5 12Z"/><circle cx="12" cy="12" r="2.8"/>',
  'arrow-right': '<path d="M4 12h15m-5-5 5 5-5 5"/>',
  copy: '<rect x="8.5" y="8.5" width="11" height="11" rx="2"/><path d="M15.5 8.5V6A1.5 1.5 0 0 0 14 4.5H6A1.5 1.5 0 0 0 4.5 6v8A1.5 1.5 0 0 0 6 15.5h2.5"/>',
});
// Page-only state: the level filter, the low flags shown, the rows opened, the questions ticked as asked.
const flagsState = { view: null, filter: 'all', lowOpen: false, open: new Set(), questionsOpen: null, questionsAll: false, openQuestions: new Set(), asked: new Set() };
const countOf = (n, word) => `${n} ${word}${n === 1 ? '' : 's'}`;

// The checklist rows a flag or question names: a link that opens the row in the detail panel.
// The same title named twice (one linkable, one not) shows once.
function itemLinks(items) {
  const entries = items.map((target) => {
    const entry = [...model.answers, ...model.signatures].find((candidate) => candidate.id8 === target.id8);
    return { entry, title: target.title ?? entry?.label ?? `Item ${target.id8}`, linked: Boolean(entry), key: entry?.key };
  });
  return dedupeItems(entries).map(({ entry, title }) => (entry
    ? detailLink({ slug: entry.component }, 'flag-item', title, entry.key)
    : element('span', 'flag-item is-plain', title)));
}

// Up to 3 photos and one quote on one row; the rest behind "+N".
function flagEvidence(flag) {
  const photo = (file) => {
    const source = { src: apiPhotoSrc()(file), alt: `Photo for the flag: ${flag.headline}` };
    const open = button('flag-photo', () => openEvidence(CATEGORY_NAMES[flag.category] ?? 'Flag', { image: source }), image(source, 'lazy'));
    open.setAttribute('aria-label', `Enlarge photo ${file}`);
    return open;
  };
  const quote = (index) => {
    const segment = transcript.segments[index];
    const link = button('quote-link', () => openTranscript(index),
      icon('quote'), element('span', 'quote-text', segment.text), element('span', 'quote-meta', spokenAt(segment)));
    link.setAttribute('aria-label', `Open the transcript${atTime(segment.timeSeconds)}: ${speakerName(segment.speaker)}, “${segment.text}”`);
    return link;
  };
  const segments = flag.segments.filter((index) => transcript.segments[index]);
  const memos = (flag.voiceNotes ?? []).map((note) => memoFigure(note, 'flag-memo'));
  const shown = [...flag.photos.slice(0, 3).map(photo), ...segments.slice(0, 1).map(quote)];
  if (!shown.length && !memos.length) return null;
  const extra = Math.max(0, flag.photos.length - 3) + Math.max(0, segments.length - 1);
  const more = extra ? button('flag-more', () => {
    const rest = [...flag.photos.slice(3).map(photo), ...segments.slice(1).map(quote)];
    more.replaceWith(...rest);
    rest[0]?.focus();
  }, `+${extra}`) : null;
  more?.setAttribute('aria-label', `Show ${extra} more ${extra === 1 ? 'photo or quote' : 'photos and quotes'}`);
  return element('div', 'flag-evidence', ...shown, more, ...memos);
}

// Progressive disclosure: one compact row per flag (icon, one-line headline, evidence counts,
// level, chevron); a click or Enter opens the rest in place. Open rows survive re-renders.
let disclosureId = 0;
function disclosureRow(className, key, openSet, rowChildren, panelChildren, label) {
  const isOpen = openSet.has(key);
  const row = element('li', `${className}${isOpen ? ' is-open' : ''}`);
  const panel = element('div', 'disclosure-panel', element('div', 'disclosure-inner', ...panelChildren));
  panel.id = `disclosure-${++disclosureId}`;
  const toggle = button('disclosure-toggle', () => {
    const open = !openSet.has(key);
    if (open) openSet.add(key);
    else openSet.delete(key);
    toggle.setAttribute('aria-expanded', String(open));
    row.classList.toggle('is-open', open);
  }, ...rowChildren, element('span', 'disclosure-chevron', icon('chevron-down')));
  toggle.setAttribute('aria-expanded', String(isOpen));
  toggle.setAttribute('aria-controls', panel.id);
  if (label) toggle.setAttribute('aria-label', label);
  row.append(toggle, panel);
  return row;
}

function flagIcon(category, iconName = CATEGORY_ICONS[category] ?? 'alert') {
  const name = CATEGORY_NAMES[category] ?? category ?? 'Flag';
  const node = element('span', `flag-icon flag-icon-${category}`, icon(iconName), element('span', 'visually-hidden', `${name}: `));
  node.title = name;
  return node;
}

// Icons with counts (camera 2, quote 1, voice 1) and the level chip, right of the headline.
function flagMeta(level, counts = {}) {
  const count = (name, n, word) => {
    if (!n) return null;
    const node = element('span', 'flag-count', icon(name), String(n), element('span', 'visually-hidden', ` ${n === 1 ? word : `${word}s`}`));
    node.title = countOf(n, word);
    return node;
  };
  return element('span', 'flag-meta',
    count('camera', counts.photos, 'photo'), count('quote', counts.quotes, 'quote'), count('voice', counts.voiceNotes, 'voice note'),
    element('span', `flag-level flag-level-${level}`, LEVEL_NAMES[level]));
}

function flagHeadline(text, more) {
  const node = element('span', 'flag-headline', element('span', 'flag-headline-text', text), more ? element('span', 'flag-headline-more', more) : null);
  node.title = more ? `${text}: ${more}` : text;
  return node;
}

function flagNext(action) {
  return action ? element('p', 'flag-next', icon('arrow-right'), element('span', '', element('span', 'visually-hidden', 'Next step: '), action)) : null;
}

function flagRow(flag) {
  const links = itemLinks(flag.items);
  const sides = flag.sides.flatMap((side, i) => [i ? element('span', 'flag-vs', 'vs') : null, element('span', 'flag-side', side)]);
  const counts = evidenceCounts(flag, (index) => Boolean(transcript.segments[index]));
  return disclosureRow(`flag flag-${flag.level}`, flag.id ?? flag.text, flagsState.open, [
    flagIcon(flag.category),
    flagHeadline(flag.headline),
    flagMeta(flag.level, counts),
  ], [
    element('p', 'flag-kind', CATEGORY_NAMES[flag.category] ?? 'Flag'),
    sides.length ? element('p', 'flag-sides', ...sides) : flag.detail ? element('p', 'flag-detail', cleanText(flag.detail)) : null,
    flagNext(flag.action && cleanText(flag.action)),
    links.length ? element('div', 'flag-items', element('span', 'flag-items-label', 'Checklist'), ...links) : null,
    flagEvidence(flag),
  ]);
}

// Two or more "Required photo missing" flags of one level as one row; opening it lists the photos.
function missingPhotosRow(card) {
  const actions = [...new Set(card.flags.map((flag) => flag.action).filter(Boolean))];
  const checked = card.flags.every((flag) => flag.photo.doubleChecked);
  const item = (flag) => {
    const entry = flag.items.length === 1 ? [...model.answers, ...model.signatures].find((candidate) => candidate.id8 === flag.items[0].id8) : null;
    const name = entry ? detailLink({ slug: entry.component }, 'missing-photo-name flag-item', flag.photo.item, entry.key) : element('span', 'missing-photo-name', flag.photo.item);
    const links = flag.items.length > 1 ? itemLinks(flag.items) : [];
    return element('li', 'missing-photo',
      icon('camera'),
      element('span', 'missing-photo-text', name, flag.photo.section ? element('span', 'missing-photo-section', flag.photo.section) : null,
        links.length ? element('span', 'flag-items', ...links) : null,
        actions.length > 1 && flag.action ? element('span', 'missing-photo-section', cleanText(flag.action)) : null),
      flagEvidence(flag));
  };
  return disclosureRow(`flag flag-${card.level} flag-missing-photos`, `missing-photos-${card.level}`, flagsState.open, [
    flagIcon('missing', 'camera'),
    flagHeadline(`Missing photos (${card.flags.length})`, card.flags.map((flag) => flag.photo.item).join(' · ')),
    flagMeta(card.level),
  ], [
    checked ? element('p', 'flag-detail', 'Required photos not found; double-checked.') : null,
    element('ul', 'missing-photo-list', ...card.flags.map(item)),
    actions.length === 1 ? flagNext(cleanText(actions[0])) : null,
  ]);
}

function renderFlagList() {
  const { view, filter } = flagsState;
  const main = flagsContent.querySelector('.flags-main');
  if (!view || !main) return;
  const levels = view.levels.filter((group) => filter === 'all' || group.level === filter);
  const collapseLow = filter === 'all' && !flagsState.lowOpen && view.levels.some((group) => group.level !== 'low');
  main.replaceChildren(...(levels.length ? levels.map((group) => {
    const title = element('h3', 'flag-group-title', element('span', `flag-dot flag-dot-${group.level}`), LEVEL_NAMES[group.level], element('span', 'flag-group-count', String(group.flags.length)));
    if (group.level === 'low' && collapseLow) {
      const toggle = button('flags-low-toggle', () => {
        flagsState.lowOpen = true;
        renderFlagList();
        main.querySelector('.flag-group-low .disclosure-toggle')?.focus();
      }, icon('chevron-down'), `Show ${countOf(group.flags.length, 'low flag')}`);
      toggle.setAttribute('aria-expanded', 'false');
      return element('section', 'flag-group flag-group-low', title, toggle);
    }
    return element('section', `flag-group flag-group-${group.level}`, title,
      element('ul', 'flag-list', ...group.cards.map((card) => (card.kind === 'missing-photos' ? missingPhotosRow(card) : flagRow(card.flag)))));
  }) : [element('p', 'section-empty', icon('check'), element('span', '', 'The copilot raised no flags.'))]));
}

function renderFlagFilter(counts) {
  if (counts[flagsState.filter] === 0) flagsState.filter = 'all';
  flagsFilter.hidden = counts.all === 0;
  flagsFilter.replaceChildren(...['all', 'high', 'medium', 'low'].filter((level) => level === 'all' || counts[level]).map((level) => {
    const chip = button(`flags-chip flags-chip-${level}`, () => {
      flagsState.filter = level;
      for (const other of flagsFilter.children) other.setAttribute('aria-pressed', String(other === chip));
      renderFlagList();
    }, level === 'all' ? null : element('span', `flag-dot flag-dot-${level}`), level === 'all' ? 'All' : LEVEL_NAMES[level], element('span', 'flags-chip-count', String(counts[level])));
    chip.setAttribute('aria-pressed', String(flagsState.filter === level));
    return chip;
  }));
}

async function copyText(text) {
  try {
    await navigator.clipboard.writeText(text);
    return true;
  } catch {
    const area = Object.assign(document.createElement('textarea'), { value: text });
    area.style.cssText = 'position:fixed;opacity:0';
    document.body.append(area);
    area.select();
    const done = document.execCommand('copy');
    area.remove();
    return done;
  }
}

// Follow-up questions by audience: a compact list (checkbox + question on up to 2 lines); a click
// opens the full text and its checklist items. The first few show, the rest behind "Show all".
const QUESTION_PREVIEW = 6;
function followUpGroups(view, status) {
  const canFold = view.followUpCount > QUESTION_PREVIEW + 2;
  const preview = canFold && !flagsState.questionsAll;
  const { groups, hidden } = previewFollowUps(view.followUps, preview ? QUESTION_PREVIEW : Infinity);
  const sections = groups.map((group) => {
    const copy = button('follow-up-copy', async () => {
      const open = group.questions.filter((question) => !flagsState.asked.has(question.question));
      const list = (open.length ? open : group.questions).map((question, i) => `${i + 1}. ${question.question}`).join('\n');
      const done = await copyText(`Questions for the ${group.audience}:\n${list}`);
      copy.replaceChildren(icon(done ? 'check' : 'close'), done ? 'Copied' : 'Copy failed');
      status.textContent = done ? `${countOf(open.length || group.questions.length, 'question')} for the ${group.audience} copied.` : 'Copying failed.';
      setTimeout(() => copy.replaceChildren(icon('copy'), 'Copy questions'), 2000);
    }, icon('copy'), 'Copy questions');
    copy.setAttribute('aria-label', `Copy the open questions for the ${group.audience}`);
    return element('section', 'follow-up-group',
      element('div', 'follow-up-head', element('h4', 'follow-up-audience', `Ask the ${group.audience}`, element('span', 'flag-group-count', String(group.questions.length))), copy),
      element('ul', 'follow-up-list', ...group.shown.map((question) => {
        const links = itemLinks(question.items);
        const row = disclosureRow('follow-up', question.question, flagsState.openQuestions,
          [element('span', 'follow-up-text', cleanText(question.question))],
          [links.length ? element('div', 'flag-items', ...links) : element('p', 'follow-up-none', 'Not linked to a checklist item.')]);
        const box = Object.assign(document.createElement('input'), { type: 'checkbox', checked: flagsState.asked.has(question.question) });
        row.classList.toggle('is-asked', box.checked);
        box.addEventListener('change', () => {
          if (box.checked) flagsState.asked.add(question.question);
          else flagsState.asked.delete(question.question);
          row.classList.toggle('is-asked', box.checked);
        });
        box.setAttribute('aria-label', `Asked: ${question.question}`);
        row.prepend(box);
        return row;
      })));
  });
  const shownCount = groups.reduce((sum, group) => sum + group.shown.length, 0);
  const more = canFold ? button('follow-up-more', () => {
    flagsState.questionsAll = !flagsState.questionsAll;
    const body = more.closest('.flags-questions-body');
    body.replaceChildren(...followUpGroups(view, status), status);
    const toggles = body.querySelectorAll('.follow-up .disclosure-toggle');
    (flagsState.questionsAll ? toggles[shownCount] : body.querySelector('.follow-up-more'))?.focus();
  }, icon('chevron-down'), hidden ? `Show all ${view.followUpCount} questions` : 'Show fewer') : null;
  more?.setAttribute('aria-expanded', String(!hidden));
  return [...sections, more].filter(Boolean);
}

function followUpPanel(view) {
  const status = element('p', 'visually-hidden', '');
  status.setAttribute('role', 'status');
  const panel = element('details', 'flags-questions',
    element('summary', '', element('h3', 'flag-group-title', 'Follow-up questions', element('span', 'flag-group-count', String(view.followUpCount))), icon('chevron-down')),
    element('div', 'flags-questions-body', ...followUpGroups(view, status), status));
  panel.open = flagsState.questionsOpen ?? window.matchMedia('(min-width: 1100px)').matches;
  panel.addEventListener('toggle', () => { flagsState.questionsOpen = panel.open; });
  return panel;
}

// Drawn from the copilot's latest result; hidden on pages without one (recorded sample, ?live).
function renderFlags() {
  const view = api.filled ? flagsView(api.filled, template) : null;
  flagsState.view = view;
  flagsSection.hidden = !view;
  flagsNav.hidden = !view;
  if (!view) return;
  const high = view.counts.high ? ` · ${view.counts.high} high, start there` : '';
  flagsSection.querySelector('.flags-summary').textContent = `${countOf(view.count, 'flag')} to review${high} · ${countOf(view.followUpCount, 'follow-up question')}`;
  renderFlagFilter(view.counts);
  if (!view.count && !view.followUps.length) {
    flagsContent.className = '';
    flagsContent.replaceChildren(element('p', 'section-empty', icon('check'), element('span', '', 'The copilot raised no flags and no follow-up questions.')));
    return;
  }
  flagsContent.className = view.followUps.length ? 'has-questions' : '';
  flagsContent.replaceChildren(element('div', 'flags-main'), view.followUps.length ? followUpPanel(view) : null);
  renderFlagList();
}

/* ---------- detail panel: everything about one component ---------- */

let detailState = null;
let highlightTimer;

function photoReason(value, entry) {
  const clean = cleanText(value, { names: namesOf(entry) });
  return clean && clean.replace(/\.$/, '') !== value.replace(/\.$/, '') ? clean : value;
}

function answerBlock(entry) {
  const { field } = entry;
  // A photo's value is the reason it was picked: the same cleanup as the notes.
  const value = entry.kind === 'photo' && typeof field.value === 'string' ? photoReason(field.value, entry) : formatValue(field.value);
  const text = element('div', 'field-text');
  if (value) text.append(element('p', 'field-value', value));
  if (field.note) text.append(summaryText(field.note, { className: 'field-note', names: namesOf(entry), key: `detail:${entry.key}:${field.note}` }));
  if (!value && !field.note) text.append(element('p', 'field-empty', emptyText(entry)));
  let media = null;
  if (entry.kind === 'photo' && field.image) {
    media = button('photo-thumb', () => openEvidence(entry.label, field), image(field.image, 'lazy'));
    media.setAttribute('aria-label', `Enlarge photo: ${entry.label}`);
  } else if (entry.kind === 'photo' && needsAttention(field)) {
    media = element('span', 'photo-slot', icon('camera'));
  }
  return element('div', 'field-answer', media, text);
}

function evidenceLine(entry) {
  const { field } = entry;
  const parts = [];
  const index = preferredExcerpt(field);
  if (index !== undefined) {
    const segment = transcript.segments[index];
    const quote = button('quote-link', () => openTranscript(index),
      icon('quote'),
      element('span', 'quote-text', segment.text),
      element('span', 'quote-meta', spokenAt(segment)));
    quote.setAttribute('aria-label', `Open the transcript${atTime(segment.timeSeconds)}: ${speakerName(segment.speaker)}, “${segment.text}”`);
    parts.push(quote);
    if (field.excerpts.length > 1) {
      parts.push(button('more-quotes', () => openEvidence(entry.short ?? entry.label, field), `+${field.excerpts.length - 1} more`));
    }
  }
  if (field.by === 'installer') parts.push(element('span', 'evidence-tag', icon('user'), 'Entered by the installer'));
  if (field.voiceNotes?.length) parts.push(button('quote-link', () => openEvidence(entry.label, field),
    icon('voice'), element('span', 'quote-text', field.voiceNotes[0].quote), element('span', 'quote-meta', 'Installer voice note')));
  for (const option of field.options ?? []) if (option.voiceNotes?.length) {
    parts.push(button('more-quotes', () => openEvidence(`${entry.label}: ${formatValue(option.value)}`, option),
      `Voice evidence for ${formatValue(option.value)}`));
  }
  const level = confidence(field);
  if (level) parts.push(element('span', `confidence confidence-${level.toLowerCase()}`, `Confidence: ${level}`));
  return parts.length ? element('div', 'field-evidence', ...parts) : null;
}

function editor(entry) {
  const { item, field } = entry;
  const cancel = actionButton('Cancel', () => {
    detailState.editing = null;
    renderDetail({ keepScroll: true });
  });
  if (item.type === 'Radio') {
    const choices = item.parts.map((part) => {
      const choice = actionButton(part.text, () => commitEdit(entry, { value: part.text }), { kind: 'choice' });
      choice.setAttribute('aria-pressed', String(field.value === part.text && !field.status));
      return choice;
    });
    const group = element('div', 'field-editor', element('div', 'choice-list', ...choices), cancel);
    group.setAttribute('role', 'group');
    group.setAttribute('aria-label', `Answer: ${entry.label}`);
    return group;
  }
  if (item.type === 'Checkbox') {
    const picked = new Set(Array.isArray(field.value) ? field.value : field.value ? [field.value] : []);
    const choices = item.parts.map((part) => {
      const choice = actionButton(part.text, () => {
        if (picked.has(part.text)) picked.delete(part.text);
        else picked.add(part.text);
        choice.setAttribute('aria-pressed', String(picked.has(part.text)));
      }, { kind: 'choice' });
      choice.setAttribute('aria-pressed', String(picked.has(part.text)));
      return choice;
    });
    const save = actionButton('Save', () => commitEdit(entry, { value: item.parts.map((part) => part.text).filter((text) => picked.has(text)) }), { kind: 'primary' });
    const group = element('div', 'field-editor', element('div', 'choice-list', ...choices), element('div', 'editor-buttons', save, cancel));
    group.setAttribute('role', 'group');
    group.setAttribute('aria-label', `Answer: ${entry.label}`);
    return group;
  }
  const input = element('textarea', 'editor-text');
  input.rows = 3;
  input.value = formatValue(field.value) ?? '';
  input.setAttribute('aria-label', `Answer: ${entry.label}`);
  const hint = element('p', 'editor-hint', '');
  const save = actionButton('Save', () => {
    const text = input.value.trim();
    if (!text) {
      hint.textContent = 'Type an answer first, or cancel.';
      input.focus();
      return;
    }
    commitEdit(entry, { value: text });
  }, { kind: 'primary' });
  input.addEventListener('keydown', (event) => {
    if (event.key === 'Enter' && (event.ctrlKey || event.metaKey)) save.click();
  });
  return element('div', 'field-editor', input, hint, element('div', 'editor-buttons', save, cancel));
}

function rowActions(entry) {
  const { field } = entry;
  const name = entry.short ?? entry.label;
  if (detailState?.editing === entry.key) return [];
  if (needsAttention(field)) {
    const list = issueActions(entry, 'panel');
    if (field.status === 'Conflicting' && entry.kind !== 'photo') list.push(actionButton('Other value', () => editAnswer(entry, 'panel'), { label: `Enter another value for ${name}` }));
    return list;
  }
  if (field.status === 'Waiting') return [];
  // Not needed because of a parent answer: change the parent instead.
  if (entry.dependsOn && field.status === 'Not applicable') return [];
  if (entry.kind === 'photo') {
    return [actionButton(field.image ? 'Replace photo' : 'Add photo', () => pickPhoto(entry), { iconName: 'camera', label: `${field.image ? 'Replace' : 'Add'} photo: ${name}` })];
  }
  return [actionButton('Edit', () => editAnswer(entry, 'panel'), { iconName: 'pencil', label: `Edit ${name}` })];
}

function detailRow(entry) {
  const { field } = entry;
  const actions = rowActions(entry);
  const row = element('li', `detail-field${needsAttention(field) ? ' needs-attention' : ''}`,
    element('div', 'detail-field-head', element('p', 'detail-field-label', entry.label), statusPill(field)),
    answerBlock(entry),
    entry.twins?.length ? element('p', 'detail-field-twin', 'Same answer in both registration forms.') : null,
    evidenceLine(entry),
    actions.length ? element('div', 'detail-field-actions', ...actions) : null,
    detailState.editing === entry.key ? editor(entry) : null);
  row.id = `detail-${entry.key}`;
  row.tabIndex = -1;
  return row;
}

function signatureRow(entry) {
  const row = element('li', 'detail-field is-signature',
    element('div', 'detail-field-head', element('p', 'detail-field-label', entry.label), element('span', 'signature-state', icon('pen'), 'Not signed')),
    element('p', 'field-note', 'Signed by the consultant after review. VisitLens never fills in a signature.'));
  row.id = `detail-${entry.key}`;
  row.tabIndex = -1;
  return row;
}

function groupedRows(entries, rowFor) {
  const groups = new Map();
  for (const entry of [...entries].sort((a, b) => a.order - b.order)) {
    groups.set(entry.group, [...(groups.get(entry.group) ?? []), entry]);
  }
  return [...groups]
    .sort(([a], [b]) => model.groupOrder.indexOf(a) - model.groupOrder.indexOf(b))
    .map(([group, list]) => element('section', 'detail-group',
      element('h4', 'detail-group-title', group),
      element('ul', 'detail-fields', ...list.map(rowFor))));
}

function detailSection(title, ...children) {
  return element('section', 'detail-section', element('h3', 'detail-section-title', title), ...children);
}

function gallery(component) {
  const photos = component.entries.filter(({ field }) => field.image);
  if (!photos.length) return null;
  return detailSection(`Photos (${photos.length})`, element('ul', 'photo-gallery', ...photos.map((entry) => {
    const open = button('gallery-photo', () => openEvidence(entry.label, entry.field), image(entry.field.image, 'lazy'));
    open.setAttribute('aria-label', `Enlarge photo: ${entry.label}`);
    return element('li', '', open, element('p', 'gallery-caption', entry.label));
  })));
}

function quotes(component) {
  const indexes = new Set();
  for (const { field } of component.entries) {
    for (const index of field.excerpts ?? []) indexes.add(index);
    for (const option of field.options ?? []) for (const index of option.excerpts ?? []) indexes.add(index);
  }
  if (!indexes.size) return null;
  const sorted = [...indexes].sort((a, b) => a - b);
  return detailSection(`From the conversation (${sorted.length})`, element('ol', 'quote-list', ...sorted.map((index) => {
    const segment = transcript.segments[index];
    const open = button('quote-row', () => openTranscript(index),
      element('span', 'quote-row-meta', element('span', 'timestamp', timestamp(segment.timeSeconds)), speakerName(segment.speaker)),
      element('span', 'quote-row-text', segment.text));
    open.setAttribute('aria-label', `Open the transcript${atTime(segment.timeSeconds)}: ${speakerName(segment.speaker)}, “${segment.text}”`);
    return element('li', '', open);
  })));
}

function changes(component) {
  const keys = new Set([...component.entries, ...component.signatures].map((entry) => entry.key));
  const edits = changeLog.filter((change) => keys.has(change.key)).reverse();
  const editList = edits.length
    ? element('ol', 'change-list', ...edits.map((change) => element('li', 'change',
      element('p', 'change-title', change.label, element('span', 'change-time', `Installer · ${clock(change.time)}`)),
      element('p', 'change-diff',
        element('span', 'change-before', `AI draft: ${change.draft}`),
        icon('chevron-right'),
        element('span', 'change-after', change.after)))))
    : element('p', 'field-note', 'No changes by the installer yet.');

  const drafts = component.entries.filter((entry) => aiDrafts.has(entry.key));
  let draftList = null;
  if (drafts.length) {
    const times = drafts.map((entry) => aiDrafts.get(entry.key).time);
    const latest = new Date(Math.max(...times));
    draftList = element('details', 'draft-list',
      element('summary', '', `What the AI drafted (${drafts.length} fields, ${clock(latest)})`),
      element('ul', '', ...drafts.map((entry) => element('li', '',
        element('span', 'draft-label', entry.label), element('span', 'draft-value', aiDrafts.get(entry.key).text)))));
  }
  return detailSection('Changes', editList, draftList);
}

function renderDetail({ keepScroll = false } = {}) {
  const component = model.components.find((candidate) => candidate.slug === detailState?.slug);
  if (!component) {
    hidePanel();
    return;
  }
  const previous = detailPanel.querySelector('.detail-inner');
  const top = previous?.scrollTop ?? 0;
  const issues = model.actionable.length;

  const title = element('h2', 'detail-title', component.name);
  title.id = 'detail-title';
  title.tabIndex = -1;
  const header = element('header', 'detail-header',
    element('span', 'section-icon', icon(component.icon)),
    element('div', 'detail-heading', title, statusBadge(component)),
    issues ? actionButton('Next issue', nextIssue, { iconName: 'chevron-right', label: `Next open issue (${issues} open)` }) : null,
    button('close-button', closeDetail, icon('close')));
  header.lastChild.setAttribute('aria-label', 'Close details');

  const body = element('div', 'detail-body', summaryNode(component, 'detail-summary'));
  if (component.isSignatures) {
    body.append(detailSection('Signature fields', ...groupedRows(component.signatures, signatureRow)));
  } else {
    body.append(
      detailSection('Checklist fields', ...groupedRows(component.entries, detailRow)),
      gallery(component) ?? '',
      quotes(component) ?? '');
    if (component.signatures.length) body.append(detailSection('Signatures', element('ul', 'detail-fields', ...component.signatures.map(signatureRow))));
    body.append(changes(component));
  }
  const inner = element('div', 'detail-inner', header, body);
  detailPanel.replaceChildren(inner);
  if (photoInput.parentNode === null) detailPanel.append(photoInput);
  if (keepScroll) inner.scrollTop = top;
}

function highlightRow(key, { focus = false } = {}) {
  const row = key && detailPanel.querySelector(`#detail-${CSS.escape(key)}`);
  if (!row) return;
  clearTimeout(highlightTimer);
  detailPanel.querySelector('.highlighted')?.classList.remove('highlighted');
  row.classList.add('highlighted');
  highlightTimer = setTimeout(() => row.classList.remove('highlighted'), 2600);
  row.scrollIntoView({ block: 'center', behavior: reducedMotion.matches ? 'auto' : 'smooth' });
  if (focus) row.focus({ preventScroll: true });
}

// Open the panel for one component, optionally scrolled to one field (and editing it).
function openDetail(slug, { field = null, edit = false, push = true } = {}) {
  if (!model.components.some((component) => component.slug === slug)) return;
  const wasOpen = detailPanel.open;
  detailState = { slug, editing: edit ? field : null };
  renderDetail();
  if (!wasOpen) detailPanel.showModal();
  if (push) {
    const url = detailHref(slug, field);
    // A first open adds a history entry, so Back closes the panel; moving within it does not.
    if (wasOpen) history.replaceState(history.state, '', url);
    else history.pushState({ detail: slug }, '', url);
  }
  if (field) {
    highlightRow(field, { focus: !edit });
    if (edit) detailPanel.querySelector(`#detail-${CSS.escape(field)} .field-editor :is(button, textarea)`)?.focus();
  } else {
    detailPanel.querySelector('.detail-inner').scrollTop = 0;
    detailPanel.querySelector('#detail-title').focus();
  }
}

function hidePanel() {
  if (detailPanel.open) detailPanel.close();
  detailState = null;
}

function closeDetail() {
  if (!detailPanel.open) return;
  if (history.state?.detail) {
    history.back();
    return;
  }
  const url = new URL(location.href);
  url.searchParams.delete('detail');
  url.searchParams.delete('field');
  history.replaceState(history.state, '', `${url.pathname}${url.search}${url.hash}`);
  hidePanel();
}

function syncDetailFromUrl() {
  const params = new URLSearchParams(location.search);
  const slug = params.get('detail');
  if (slug && model) openDetail(slug, { field: params.get('field'), push: false });
  else hidePanel();
}

detailPanel.addEventListener('cancel', (event) => {
  event.preventDefault();
  if (detailState?.editing) {
    const key = detailState.editing;
    detailState.editing = null;
    renderDetail({ keepScroll: true });
    detailPanel.querySelector(`#detail-${CSS.escape(key)}`)?.focus({ preventScroll: true });
    return;
  }
  closeDetail();
});
// A click on the backdrop lands on the dialog itself; the sheet's content fills it.
detailPanel.addEventListener('click', (event) => {
  if (event.target === detailPanel) closeDetail();
});
window.addEventListener('popstate', syncDetailFromUrl);

/* ---------- changes: installer edits and pipeline updates ---------- */

// Apply one update (from the pipeline, the simulation or an installer edit) and redraw.
function receive(update, { by = 'pipeline' } = {}) {
  // Quotes can only point at lines this visit's transcript has.
  for (const patch of update.fields ?? []) {
    if (patch.excerpts) patch.excerpts = patch.excerpts.filter((index) => transcript.segments[index]);
    for (const option of patch.options ?? []) if (option.excerpts) option.excerpts = option.excerpts.filter((index) => transcript.segments[index]);
  }
  const problems = checkUpdate(update, itemSlots);
  if (problems.length) {
    console.warn('VisitLens ignored an update:', problems, update);
    return null;
  }
  if (update.type === 'reset') {
    finalized = false;
    aiDrafts.clear();
    changeLog.length = 0;
  }
  const changed = applyUpdate(fields, update, itemSlots);
  if (update.type === 'complete') finalized = true;
  rebuild(changed);
  if (by === 'installer') keepFields();
  else if (by === 'pipeline' && liveMode && visit.source === 'upload') {
    // A visit created on the board: keep the run's progress so its card follows along.
    savePipeline(visit.id, JSON.parse(JSON.stringify(fields)), finalized ? 'done' : 'running', finalized ? new Date().toISOString() : null);
  }
  if (by !== 'installer') {
    const now = new Date();
    for (const entry of model.entries) {
      if (entry.kind === 'signature') continue;
      if (changed.has(entry.key) || (update.type === 'complete' && !aiDrafts.has(entry.key))) {
        aiDrafts.set(entry.key, { time: now, text: describe(entry.field) });
      }
    }
  }
  return changed;
}

// An installer edit: shown at once (with its line in "Changes"); on an API visit it then goes to
// the copilot, and the page swaps in the copilot's whole result (see sendEdit).
function commitEdit(entry, patch, { file } = {}) {
  const name = entry.short ?? entry.label;
  if (api.busy) {
    say(`${name}: the copilot is still running. Edit when it is done.`);
    return;
  }
  const targets = [entry, ...(entry.twins ?? [])];
  const snapshot = JSON.parse(JSON.stringify(fields));
  const logged = targets.map((target) => ({
    time: new Date(),
    key: target.key,
    label: name,
    draft: aiDrafts.get(target.key)?.text ?? describe(target.field),
    after: describe(fieldState(patch)),
  }));
  changeLog.push(...logged);
  if (detailState) detailState.editing = null;
  const patches = targets.map((target) => ({ item: target.id8, ...(target.slot === undefined ? {} : { slot: target.slot }), ...patch, by: 'installer' }));
  const changed = receive({ type: 'update', stage: 'Installer', fields: patches }, { by: 'installer' });
  if (!changed) return;
  if (api.id) sendEdit({ entry, targets, patch, patches, file, snapshot, logged });
  else announce(`${name} updated. ${model.actionable.length} issues left to resolve.`);
  if (detailPanel.open) {
    detailPanel.querySelector(`#detail-${CSS.escape(entry.key)}`)?.focus({ preventScroll: true });
  } else {
    document.querySelector(`#card-${CSS.escape(entry.component)}`)?.focus({ preventScroll: true });
  }
}

// One line in the replay bar and for screen readers.
function say(text) {
  if (!replay.hidden) replayMessage.replaceChildren(summaryText(text, { key: `replay:${text}` }) ?? '');
  announce(text);
}

// Quotes can only point at lines this visit's transcript has.
function knownExcerpts(state) {
  if (!state) return;
  if (state.excerpts) {
    state.excerpts = state.excerpts.filter((index) => transcript.segments[index]);
    if (!state.excerpts.length) delete state.excerpts;
  }
  for (const option of state.options ?? []) if (option.excerpts) option.excerpts = option.excerpts.filter((index) => transcript.segments[index]);
}

// Swap in an API result ({filled, costSafety}) without a reset, so the installer's history
// ("Changes" and the AI drafts) stays. Returns the row keys that changed.
function showResult(result) {
  if (result.speakers && Object.keys(result.speakers).length) apiSpeakers = result.speakers;
  api.filled = result.filled;
  if (result.noteTranscripts !== undefined) {
    api.noteTranscripts = result.noteTranscripts;
    const panel = document.querySelector('#house-note-observations');
    panel.hidden = !api.noteTranscripts.length;
    panel.querySelector('ul').replaceChildren(...api.noteTranscripts.map((note) =>
      element('li', '', element('q', '', note.text))));
  }
  api.costSafety = result.costSafety ?? result.run?.costSafety ?? null;
  api.revision = result.resultRevision ?? result.filled.generatedAt ?? api.revision;
  const next = fieldsFromRun(result.filled, template, { photoSrc: apiPhotoSrc() });
  if (localOnly.size) applyUpdate(next, { type: 'update', fields: [...localOnly.values()] }, itemSlots);
  for (const state of Object.values(next)) for (const one of state.slots ?? [state]) knownExcerpts(one);
  const changed = changedKeys(fields, next);
  for (const key of Object.keys(fields)) delete fields[key];
  Object.assign(fields, next);
  finalized = true;
  visit.pipeline = 'done';
  visit.draftedAt ??= new Date().toISOString();
  rebuild(changed);
  // Reload obtains the memo citations from the API; don't copy private quotes into sessionStorage.
  savePipeline(visit.id, fieldsForStorage(), 'done', visit.draftedAt);
  renderFlags();
  showVisit();
  assistant.render();
  return changed;
}

// Back to what the copilot last said (or, without a result, to the page before the edit).
function undoEdit({ snapshot, logged }) {
  for (const line of logged) {
    const index = changeLog.indexOf(line);
    if (index >= 0) changeLog.splice(index, 1);
  }
  if (api.filled) {
    showResult({ filled: api.filled, costSafety: api.costSafety });
    return;
  }
  for (const key of Object.keys(fields)) delete fields[key];
  Object.assign(fields, snapshot);
  rebuild();
  keepFields();
}

// Edits go to the API one after another, in the order they were made.
let apiQueue = Promise.resolve();

function refreshAssistantResult(id, note = null) {
  return client.waitForResult(id).then((result) => {
    if (api.id !== id || result.visitId !== id) return;
    const revision = asRevision(result.resultRevision ?? result.filled?.generatedAt);
    if (revision < asRevision(api.revision) || (note && revision < asRevision(note.resultRevision))) return;
    showResult(result);
  });
}

// ISO UTC sort, including displays from providers that omit fractional seconds.
const asRevision = (value) => String(value ?? '').replace(/(\d\d:\d\d:\d\d)Z$/, '$1.000000Z');

function submitAssistantNote(id, { noteId, file, maxUsd }, onStatus) {
  const pending = apiQueue.then(async () => {
    if (api.id !== id) return null;
    const started = await (noteId ? client.retryVoiceNote(id, noteId, maxUsd) : client.addVoiceNote(id, file, maxUsd));
    const finished = await client.waitForVoiceNote(id, started, onStatus);
    if (finished.status === 'applied' && api.id === id) await refreshAssistantResult(id, finished);
    return finished;
  });
  apiQueue = pending.catch(() => {});
  return pending;
}

const assistant = mountAssistant(document.querySelector('#site-assistant'), {
  client,
  state: () => ({ id: api.up ? api.id : null, filled: api.filled, limits: api.noteLimits, transcripts: api.noteTranscripts,
    entries: model?.answers ?? [], selected: model && visitAreas[activeArea] ? areaComponent(visitAreas[activeArea])?.slug : null }),
  submit: submitAssistantNote,
  refresh: (id, note) => apiQueue.then(() => refreshAssistantResult(id, note)),
  openField: (id) => {
    const entry = model.answers.find((one) => one.item.id === id);
    if (entry) openDetail(entry.component, { field: entry.key });
    else navigate('#flags');
  },
  // 'camera' from the recorder (a running recording continues), 'photos' from a review row.
  addPhoto: (mode = 'photos') => (api.id ? openInputs(mode) : (uploadOpen.click(), true)),
  evidence: (flag) => {
    const entries = flag.evidence ?? [];
    const photo = entries.find((e) => e.type === 'photo' && e.file);
    openEvidence('Flag evidence', { voiceNotes: voiceNotesOf(entries),
      excerpts: [...new Set(entries.filter((e) => e.type === 'transcript').flatMap((e) => e.segments ?? []))],
      image: photo ? { src: apiPhotoSrc()(photo.file), alt: 'Photo evidence' } : undefined });
  },
  canAlert: () => !api.busy && !detailState?.editing && !detailPanel.open && !document.querySelector('dialog[open]'),
  launcher: document.querySelector('.assistant-fab'),
});
detailPanel.addEventListener('close', () => assistant.render());
dialog.addEventListener('close', () => assistant.render());

function sendEdit(edit) {
  const { entry, targets, patch, patches, file } = edit;
  const name = entry.short ?? entry.label;
  const plan = file ? [] : targets.map((target) => ({ target, ...editBody(target.item, patch) }));
  const local = plan.find((step) => step.local);
  if (local) {
    for (const p of patches) localOnly.set(p.slot === undefined ? p.item : `${p.item}-${p.slot}`, p);
    say(`${name}: ${local.reason}`);
    return;
  }
  const refused = plan.find((step) => !step.body);
  if (refused) {
    undoEdit(edit);
    say(`${name}: not saved. ${refused.reason}`);
    return;
  }
  say(`${name}: saving to the copilot…`);
  apiQueue = apiQueue.then(async () => {
    let response = null;
    let files = [];
    try {
      if (file) {
        response = await client.addPhotos(api.id, [file], slotTarget(entry.item, entry.slot));
        files = response.files ?? [];
        // The twin slot (same question in the other form) gets the same stored photo.
        for (const twin of targets.slice(1)) response = await client.patchItem(api.id, twin.item.id, slotFilesBody(twin.item, twin.slot, files, response.filled));
      } else {
        for (const { target, body } of plan) response = await client.patchItem(api.id, target.item.id, body);
      }
      for (const p of patches) localOnly.delete(p.slot === undefined ? p.item : `${p.item}-${p.slot}`);
      showResult(response);
      const cost = api.costSafety && !api.costSafety.complete ? ` ${api.costSafety.message}` : '';
      const stored = files.length ? ` The copilot stored the photo as ${files.join(', ')}.` : '';
      say(`${name}: saved. ${refineSummaryText(response.refine)}${stored}${cost} ${model.actionable.length} issues left to resolve.`.replace(/\s+/g, ' ').trim());
    } catch (error) {
      // A twin may already be saved: then the API's latest answer is the truth.
      if (response) showResult(response);
      else undoEdit(edit);
      say(`${name}: not saved. ${error.message}`);
    }
  });
}

// Redraw everything that depends on the field states.
function rebuild(changed = new Set()) {
  hideEvidencePop();
  model = buildChecklist(template, fields, { finalized });
  renderSummary();
  renderOverview();
  renderVisitStatus();
  updateAreas();
  renderChecklistGlance();
  if (detailState && detailPanel.open) renderDetail({ keepScroll: true });
  if (!changed.size) return;
  for (const component of model.components) {
    if (!component.entries.some((entry) => changed.has(entry.key))) continue;
    document.querySelector(`#card-${CSS.escape(component.slug)}`)?.classList.add('is-updated');
  }
  for (const key of changed) detailPanel.querySelector(`#detail-${CSS.escape(key)}`)?.classList.add('is-updated');
}

/* ---------- header: progress, issues, resolve next ---------- */

const visitStatus = document.querySelector('.visit-status');
const resolveNext = visitStatus.querySelector('.resolve-next');
let issueCursor = -1;
let currentIssue = null;

const checklistStats = () => countChecklist(model);

// The wording of the checklist's progress, shared by the header bar and the checklist section.
const progressWords = (filled, total, open) => `${filled} of ${total} answered · ${open} to resolve`;

function renderSummary() {
  // Counted as shown on the page, so a question both forms ask counts once.
  const { filled, total, issues } = checklistStats();
  document.querySelector('#review-summary').replaceChildren(
    element('p', 'progress-text',
      element('strong', 'progress-answered-count', String(filled)), ` of ${total} answered · `,
      element('strong', 'progress-attention-count', String(issues.length)), ' to resolve'));
}

/* ---------- header progress bar: one segment per component ---------- */

const visitTrack = document.querySelector('.visit-track');
const track = visitTrack.querySelector('.track');
const trackTip = visitTrack.querySelector('.track-tip');
const shownNumbers = new Map();

// Counts a number up or down to its new value, so a resolved issue is seen to change it.
function countTo(node, value) {
  const from = shownNumbers.get(node);
  shownNumbers.set(node, value);
  if (from === undefined || from === value || reducedMotion.matches) {
    node.textContent = value;
    return;
  }
  const start = performance.now();
  const step = (now) => {
    const t = Math.min(1, (now - start) / 500);
    node.textContent = Math.round(from + (value - from) * (1 - (1 - t) ** 3));
    if (t < 1 && shownNumbers.get(node) === value) requestAnimationFrame(step);
  };
  requestAnimationFrame(step);
}

// Short names under the segments; on narrow screens only the component's icon shows.
const segmentNames = {
  wishes: 'Wishes', roof: 'Roof', building: 'Building', meter: 'Meter', heating: 'Heating',
  'heat-pump': 'Heat pump', registration: 'Grid', signatures: 'Signatures',
};

function segmentCounts(component) {
  if (component.isSignatures) return { size: component.signatures.length, answered: 0, open: 0 };
  const applicable = component.entries.filter(({ field }) => field.status !== 'Not applicable');
  return {
    size: applicable.length,
    answered: applicable.filter(({ field }) => !field.status).length,
    open: applicable.filter(({ field }) => needsAttention(field)).length,
  };
}

function segmentTip(component, { size, answered, open }) {
  if (component.isSignatures) return `${component.name} · ${size} to sign · signed by the consultant`;
  return [`${component.name}`, `${answered} of ${size} answered`, open ? `${open} to resolve` : null].filter(Boolean).join(' · ');
}

function showTrackTip(segment) {
  trackTip.textContent = segment.dataset.tip;
  trackTip.hidden = false;
  const box = segment.getBoundingClientRect();
  const parent = visitTrack.getBoundingClientRect();
  const width = trackTip.offsetWidth;
  const center = box.left + box.width / 2 - parent.left;
  trackTip.style.left = `${Math.min(Math.max(0, center - width / 2), parent.width - width)}px`;
}

function renderTrack() {
  const { filled, total, issues } = checklistStats();
  const ready = finalized && !issues.length;
  visitTrack.classList.toggle('is-ready', ready);
  visitTrack.classList.toggle('is-drafting', !finalized);
  countTo(visitTrack.querySelector('.track-answered'), filled);
  // The total can change when a follow-up question appears.
  visitTrack.querySelector('.track-answered').nextSibling.textContent = ` of ${total} answered`;
  countTo(visitTrack.querySelector('.track-open'), issues.length);
  visitTrack.querySelector('.track-open-part').hidden = ready || (!finalized && !issues.length);
  const goal = visitTrack.querySelector('.track-goal');
  goal.textContent = ready ? '✓ Ready for planner' : finalized ? 'Ready for planner at 0 issues' : 'The copilot is still drafting';

  const components = model.components.filter((component) => segmentCounts(component).size);
  const existing = new Map([...track.children].map((segment) => [segment.dataset.slug, segment]));
  const segments = components.map((component) => {
    const counts = segmentCounts(component);
    let segment = existing.get(component.slug);
    if (!segment) {
      segment = element('button', 'track-segment',
        element('span', 'track-bar', element('span', 'track-answered-fill'), element('span', 'track-open-fill')),
        element('span', 'track-name', icon(component.icon), element('span', 'track-name-text', segmentNames[component.slug] ?? component.name)));
      segment.type = 'button';
      segment.dataset.slug = component.slug;
      segment.setAttribute('aria-describedby', 'track-tip');
      segment.addEventListener('click', () => openDetail(component.slug));
      segment.addEventListener('pointerenter', () => showTrackTip(segment));
      segment.addEventListener('pointerleave', () => { trackTip.hidden = true; });
      segment.addEventListener('focus', () => showTrackTip(segment));
      segment.addEventListener('blur', () => { trackTip.hidden = true; });
    }
    const before = segment.dataset.state;
    const state = `${counts.answered}/${counts.open}/${counts.size}`;
    segment.dataset.state = state;
    segment.dataset.tip = segmentTip(component, counts);
    segment.setAttribute('aria-label', `${segment.dataset.tip}. Open details.`);
    segment.classList.toggle('is-signatures', Boolean(component.isSignatures));
    segment.style.flexGrow = counts.size;
    segment.style.setProperty('--answered', counts.answered / counts.size);
    segment.style.setProperty('--open', counts.open / counts.size);
    if (before && before !== state && !reducedMotion.matches) {
      segment.classList.remove('is-changed');
      void segment.offsetWidth;
      segment.classList.add('is-changed');
    }
    if (!trackTip.hidden && segment.matches(':hover, :focus-visible')) showTrackTip(segment);
    return segment;
  });
  track.replaceChildren(...segments);
  visitTrack.hidden = false;
}

function renderVisitStatus() {
  const { issues } = checklistStats();
  renderTrack();
  resolveNext.disabled = !issues.length;
  visitStatus.hidden = false;
  const status = topbar.querySelector('.topbar-context-status');
  status.textContent = `${issues.length} to resolve`;
  status.hidden = !issues.length;
}

// Move the camera to the next open issue and open its component at that field.
function nextIssue() {
  const issues = model.actionable;
  if (!issues.length) return;
  const current = issues.findIndex((entry) => entry.key === currentIssue);
  // When the current issue was just resolved, the next one has moved into its place.
  issueCursor = current >= 0 ? (current + 1) % issues.length : Math.max(0, Math.min(issueCursor, issues.length - 1));
  const entry = issues[issueCursor];
  currentIssue = entry.key;
  const areaIndex = entry.area ? visitAreas.findIndex((area) => area.icon === entry.area) : -1;
  if (areaIndex >= 0) {
    activeArea = areaIndex;
    house?.focus(areaIndex);
    renderPanel(areaIndex);
  } else {
    house?.overview();
  }
  openDetail(entry.component, { field: entry.key });
}

document.addEventListener('checklist:changed', () => {
  if (model) rebuild();
});

resolveNext.addEventListener('click', nextIssue);

function setFilter(filter) {
  if (filter === attentionOnly) return;
  attentionOnly = filter;
  for (const control of filterButtons) {
    control.setAttribute('aria-pressed', String((control.dataset.filter === 'attention') === filter));
  }
  renderOverview();
}

/* ---------- navigation ---------- */

function updateNavigation() {
  const atBottom = window.scrollY + window.innerHeight >= document.documentElement.scrollHeight - 2;
  const inChecklist = checklist.getBoundingClientRect().top <= topbar.offsetHeight + 120 || (atBottom && window.scrollY > 0);
  const inFlags = !flagsSection.hidden && flagsSection.getBoundingClientRect().top <= topbar.offsetHeight + 120;
  const here = inChecklist ? '#checklist' : inFlags ? '#flags' : '#overview';
  for (const link of navigation.children) {
    if (link.hash === here) link.setAttribute('aria-current', 'location');
    else link.removeAttribute('aria-current');
  }
}

function goToSection(hash, { smooth = true } = {}) {
  const id = decodeURIComponent(hash.slice(1));
  const target = (id && document.getElementById(id)) || overview;
  target.focus({ preventScroll: true });
  target.scrollIntoView({ behavior: smooth && !reducedMotion.matches ? 'smooth' : 'auto', block: 'start' });
  updateNavigation();
}

function navigate(hash) {
  if (location.hash !== hash) history.pushState(history.state, '', hash);
  goToSection(hash);
}

/* ---------- updates arriving: the simulation and the live pipeline (?live) ---------- */

const replay = document.querySelector('#replay');
const replaySource = replay.querySelector('.replay-source-text');
const replayMessage = replay.querySelector('.replay-message');
const replayPlay = replay.querySelector('.replay-play');
const replayStep = replay.querySelector('.replay-step');
const replayReset = replay.querySelector('.replay-reset');
const replayRun = replay.querySelector('.replay-run');
const replaySteps = replay.querySelector('.replay-steps');
const STEP_DELAY = 2800;
const sim = { steps: null, next: 0, timer: 0, playing: false };

// Apply an update that arrived from outside, then show where it landed.
function arrive(update, { by = 'pipeline' } = {}) {
  const changed = receive(update, { by });
  if (!changed) return null;
  const areaIndex = update.area ? visitAreas.findIndex((area) => area.icon === update.area) : -1;
  if (areaIndex >= 0) selectArea(areaIndex);
  else if (update.type === 'reset') {
    activeArea = -1;
    house?.overview();
    pins.forEach((pin) => pin.setAttribute('aria-pressed', 'false'));
    options.forEach((option) => option.setAttribute('aria-pressed', 'false'));
    areaDetail.replaceChildren();
    areaDetail.dataset.mode = '';
    renderChecklistGlance({ force: true });
  }
  const issues = model.actionable.length;
  const result = update.type === 'complete'
    ? `${issues} ${issues === 1 ? 'issue' : 'issues'} to resolve.`
    : changed.size ? `${changed.size} ${changed.size === 1 ? 'field' : 'fields'} updated.` : '';
  replayMessage.replaceChildren(
    update.stage ? element('strong', '', update.stage) : null,
    ` ${update.message ?? ''} ${result}`.replace(/\s+/g, ' ').trimEnd());
  return changed;
}

function renderReplay() {
  const total = sim.steps?.length ?? 0;
  const state = replay.dataset.state;
  if (state === 'idle' && visit.simulation) {
    replaySource.textContent = 'Recorded sample';
    replayMessage.textContent = 'Play a hand-recorded run to see how the page fills step by step. These answers are not copilot output.';
  } else if (state === 'idle') {
    replaySource.textContent = 'Copilot · not run yet';
    replayMessage.textContent = `Run the copilot on this visit’s photos and conversation (test case from Reonic’s data${cacheNote(', cached model answers only, $0')}).`;
  } else if (state === 'upload') {
    replaySource.textContent = 'Simulated extraction · not copilot output';
  } else if (!['live', 'api'].includes(state)) {
    replaySource.textContent = state === 'done' ? 'Simulation finished' : `Simulating · step ${sim.next} of ${total}`;
  }
  // "Run the copilot" when the API answered and the visit has a cached test case; each run is a new API visit.
  replayRun.hidden = !api.up || !visit.testcase || liveMode || ['playing', 'paused', 'upload'].includes(state);
  replayRun.disabled = api.busy;
  replayRun.replaceChildren(icon('play'), element('span', '', api.busy ? 'Copilot running…' : api.id ? 'Run the copilot again' : 'Run the copilot'));
  replayPlay.hidden = ['live', 'upload', 'api'].includes(state) || !visit.simulation;
  replayPlay.replaceChildren(icon(state === 'playing' ? 'pause' : 'play'),
    element('span', '', { idle: 'Simulate visit', playing: 'Pause', paused: 'Resume', done: 'Play again' }[state] ?? ''));
  replayStep.hidden = !['playing', 'paused'].includes(state);
  replayReset.hidden = ['idle', 'live', 'upload', 'api'].includes(state);
  replaySteps.hidden = !sim.steps || ['idle', 'live', 'upload', 'api'].includes(state);
  if (sim.steps) {
    replaySteps.replaceChildren(...sim.steps.map((step, index) => {
      const item = element('li', index < sim.next - 1 ? 'is-done' : index === sim.next - 1 ? 'is-current' : '',
        element('span', 'visually-hidden', `Step ${index + 1}: ${step.stage}`));
      item.title = `${index + 1}. ${step.stage}`;
      if (index === sim.next - 1) item.setAttribute('aria-current', 'step');
      return item;
    }));
  }
}

async function loadSimulation() {
  if (!sim.steps) ({ visitSimulation: sim.steps } = await import('./simulation.js'));
}

function stepSimulation() {
  if (sim.next >= sim.steps.length) return;
  arrive(sim.steps[sim.next]);
  sim.next += 1;
  if (sim.next >= sim.steps.length) {
    stopTimer();
    replay.dataset.state = 'done';
  }
  renderReplay();
}

function stopTimer() {
  clearTimeout(sim.timer);
  sim.timer = 0;
  sim.playing = false;
}

function playLoop() {
  stepSimulation();
  if (replay.dataset.state === 'playing') sim.timer = setTimeout(playLoop, STEP_DELAY);
}

replayPlay.addEventListener('click', async () => {
  await loadSimulation();
  const state = replay.dataset.state;
  if (state === 'playing') {
    stopTimer();
    replay.dataset.state = 'paused';
    renderReplay();
    return;
  }
  if (state === 'idle' || state === 'done') {
    closeDetail();
    sim.next = 0;
  }
  replay.dataset.state = 'playing';
  sim.playing = true;
  playLoop();
});
replayStep.addEventListener('click', () => {
  stopTimer();
  replay.dataset.state = 'paused';
  stepSimulation();
});
replayReset.addEventListener('click', () => {
  stopTimer();
  sim.next = 0;
  showSample();
  replay.dataset.state = 'idle';
  renderReplay();
});

// Back to the recorded visit, as the page shows it on load.
function showSample() {
  loadSample();
  changeLog.length = 0;
  rebuild();
  aiDrafts.clear();
  const loaded = new Date();
  for (const entry of model.entries) {
    if (entry.kind !== 'signature') aiDrafts.set(entry.key, { time: loaded, text: describe(entry.field) });
  }
  if (activeArea < 0) activeArea = visitAreas.findIndex((area) => area.icon === 'meter');
  house?.focus(activeArea);
  renderPanel(activeArea);
}

/* ---------- the copilot through the API: run, load a result ---------- */

// The checklist and transcript the API visit uses (the same files as /data for the test cases).
// An uploaded visit may have its own checklist, and no transcript (photos only): each is taken
// from the API when it has one.
async function useApiSources(apiId) {
  const [checklistJson, transcriptJson] = await Promise.allSettled([client.checklist(apiId), client.transcript(apiId)]);
  if (checklistJson.status === 'fulfilled') {
    template = checklistJson.value;
    itemSlots.clear();
    for (const [key, slots] of slotsOf(template)) itemSlots.set(key, slots);
  } else console.warn('VisitLens keeps the page checklist:', checklistJson.reason?.message);
  if (transcriptJson.status === 'fulfilled') transcript = transcriptJson.value;
  else console.warn('VisitLens keeps the page transcript:', transcriptJson.reason?.message);
}

const seconds = (since) => `${Math.max(1, Math.round((Date.now() - since) / 1000))} s`;

// Create an API visit from the cached test case (a fresh id, so no rehearsal edits come back),
// run it at $0, wait for the result and fill the page block by block.
async function runCopilot() {
  if (api.busy || !visit.testcase) return;
  api.busy = true;
  renderAddInputs();
  stopTimer();
  closeDetail();
  replay.hidden = false;
  replay.dataset.state = 'api';
  renderReplay();
  const started = Date.now();
  const status = (text) => { replaySource.textContent = `Copilot · ${text}`; };
  try {
    status('creating the visit');
    replayMessage.textContent = `Creating a new copilot visit from test case ${visit.testcase}.`;
    const created = await client.fromTestcase(visit.testcase, freshApiId(visit.id));
    await client.run(created.visitId);
    api.id = created.visitId;
    api.filled = null;
    localOnly.clear();
    saveApi(visit.id, { apiId: api.id });
    replayMessage.textContent = `Reading the photos and the conversation${cacheNote(', with cached model answers only ($0)')}. The page fills when the run is done.`;
    const result = await client.waitForResult(api.id, { onStatus: (state) => status(`${state} · ${seconds(started)}`) });
    if (result?.status === 'failed') {
      // The new files were not analysed: the API still answers with the previous result.
      const summary = await client.summary(api.id).catch(() => null);
      status('run failed');
      say(`${addedLine} The new run failed${summary?.error ? ` (${summary.error})` : ''}. The page still shows the previous result.`);
      return;
    }
    status(`loading the result · ${seconds(started)}`);
    await useApiSources(api.id);
    const { updates, warnings } = updatesFromRun(result.filled, template, { photoSrc: apiPhotoSrc(), stage: 'Copilot run' });
    if (warnings.length) console.warn('VisitLens left out parts of the run:', warnings);
    for (const [index, update] of updates.entries()) {
      if (index) await wait(reducedMotion.matches ? 0 : API_STEP);
      arrive(update);
    }
    showResult(result);
    status(`done in ${seconds(started)}`);
    say(`${result.costSafety?.message ?? ''} ${model.actionable.length} issues to resolve.`.trim());
  } catch (error) {
    status('not run');
    say(error.message);
  } finally {
    api.busy = false;
    renderReplay();
    if (api.id) refreshInputs();
  }
}

// After a reload "Changes" and the AI drafts come from the API: an edited item's first answer
// (its history) is what the copilot drafted, the user evidence says when the installer changed it.
function restoreChanges(filled) {
  const { draft, edits } = installerEdits(filled);
  const drafted = fieldsFromRun(draft, template, { photoSrc: apiPhotoSrc() });
  const editedAt = new Map(edits.map((edit) => [edit.itemId.slice(0, 8), edit.at]));
  const loaded = new Date();
  aiDrafts.clear();
  changeLog.length = 0;
  for (const entry of model.entries) {
    if (entry.kind === 'signature') continue;
    const state = drafted[entry.id8];
    const before = (entry.kind === 'photo' ? state?.slots?.[entry.slot ?? 0] : !state?.slots && state) || entry.field;
    aiDrafts.set(entry.key, { time: loaded, text: describe(before) });
    if (!editedAt.has(entry.id8)) continue;
    const change = { time: new Date(editedAt.get(entry.id8) ?? loaded), key: entry.key, label: entry.short ?? entry.label, draft: describe(before), after: describe(entry.field) };
    if (change.draft !== change.after) changeLog.push(change);
  }
  changeLog.sort((a, b) => a.time - b.time);
}

// A page reload: the API visit's latest result, waiting through a $0 rebuild after an API restart.
// An uploaded visit has no "Run the copilot" button: when its run never finished (the API restarted
// before it ended, or it failed), it is started once more here (cached answers only, $0).
async function loadApiVisit({ retry = visit.source === 'upload' } = {}) {
  replay.dataset.state = 'api';
  replaySource.textContent = 'Copilot · loading the result';
  replayMessage.textContent = '';
  renderReplay();
  try {
    const result = await client.waitForResult(api.id, {
      onStatus: (state) => {
        replaySource.textContent = `Copilot · ${state}`;
        replayMessage.textContent = `Waiting for the copilot to read the photos and the conversation${cacheNote(' (cached model answers only, $0; after an API restart it rebuilds the visit the same way)')}.`;
      },
    });
    showResult(result);
    restoreChanges(result.filled);
    if (detailState && detailPanel.open) renderDetail({ keepScroll: true });
    replaySource.textContent = 'Copilot · done';
    replayMessage.replaceChildren(summaryText(`${result.costSafety?.message ?? ''} ${model.actionable.length} issues to resolve.`.trim(), { key: 'replay-done' }) ?? '');
  } catch (error) {
    if (retry && error.status === 409 && ['created', 'failed'].includes(error.body?.detail?.status)) {
      try {
        replayMessage.textContent = `The copilot run did not finish: starting it again${cacheNote(' (cached model answers only, $0)')}.`;
        await client.run(api.id);
        return loadApiVisit({ retry: false });
      } catch (runError) {
        // A visit created without files: nothing to run yet, so the page asks for files instead.
        if (nothingToAnalyse(runError)) {
          showEmptyState(true);
          return undefined;
        }
        error = runError;
      }
    }
    replaySource.textContent = 'Copilot · result not loaded';
    const gone = error.status === 404 ? ' The copilot API no longer has this visit: the answers shown are the ones saved in this tab, and edits cannot be saved.' : '';
    replayMessage.replaceChildren(summaryText(`${error.message}${gone}${visit.testcase ? ' Press “Run the copilot again” for a new run.' : ''}`, { key: 'replay-error' }) ?? '');
  } finally {
    renderReplay();
  }
}

replayRun.addEventListener('click', runCopilot);

function connectLive() {
  replay.dataset.state = 'live';
  replaySource.textContent = 'Live · connecting to the pipeline';
  replayMessage.textContent = 'Waiting for the first update.';
  renderReplay();
  let lastSeq = 0;
  const source = new EventSource('/api/stream');
  source.addEventListener('open', () => { replaySource.textContent = 'Live · connected to the pipeline'; });
  source.addEventListener('error', () => { replaySource.textContent = 'Live · reconnecting'; });
  source.addEventListener('message', (event) => {
    let update;
    try {
      update = JSON.parse(event.data);
    } catch {
      console.warn('VisitLens received an update that is not JSON.');
      return;
    }
    if (update.seq <= lastSeq) return;
    lastSeq = update.seq;
    if (replay.dataset.state === 'upload') liveUpdatesDuringUpload.push(update);
    else arrive(update);
  });
}

/* ---------- add site files ---------- */

// On a copilot (API) visit the photos go to the API as original files (sendSitePhotos). On other
// visits the files are read by fake-extract.js, a stand-in that only pretends to understand them,
// and arrive through run-adapter.js like a pipeline run would, labelled "Simulated".
// The standalone demo still simulates checklist updates when FastAPI is unavailable.
const siteInputs = createSiteInputs(visit?.id, visit && { name: visit.name ?? '', address: visit.address ?? '' });
// WhatsApp and mail icons in the top bar: counts and short summaries of what came in on each channel. Ready text
// messages are forwarded to the copilot API as text notes; once one is applied the checklist reloads like a voice note.
const channelInbox = mountChannelInbox(document.querySelector('.topbar-inner'), {
  apiId: () => api.id,
  onApplied: (id, note) => apiQueue.then(() => refreshAssistantResult(id, note)).catch(() => {}),
  openWhatsApp: () => siteInputs.openWhatsApp(),
});
siteInputs.onUpdate((result) => channelInbox.update(result));
const uploadDialog = document.querySelector('#upload-dialog');
const uploadForm = uploadDialog.querySelector('form');
const uploadInput = uploadDialog.querySelector('#upload-input');
const uploadDrop = uploadDialog.querySelector('.dropzone');
const uploadList = uploadDialog.querySelector('.upload-list');
const uploadError = uploadDialog.querySelector('.form-error');
const uploadOpen = document.querySelector('.upload-open');
const uploadIntro = uploadDialog.querySelector('.upload-intro');
const UPLOAD_STEP = 900;
const liveUpdatesDuringUpload = [];
let pending = [];
// Photos are shrunk before they are listed; "Process files" waits for all of them.
let adding = Promise.resolve();
let submitting = false;
function queuePending(files) {
  if (submitting) return;
  const batch = pending;
  adding = adding.then(() => addPending(files, batch));
}

const wait = (ms) => new Promise((resolve) => { setTimeout(resolve, ms); });
const plural = (count, word) => (count ? `${count} ${word}${count === 1 ? '' : 's'}` : '');

function uploadKind(file) {
  if (file.type.startsWith('image/')) return 'photo';
  if (file.type.startsWith('audio/') || /\.(m4a|mp3|wav|ogg|oga|webm|aac|flac)$/i.test(file.name)) return 'voice';
  if (file.type === 'text/plain' || /\.(txt|md)$/i.test(file.name)) return 'text';
  return null;
}

function showUploadError(message) {
  uploadError.textContent = message;
  uploadError.hidden = !message;
}

async function addPending(files, batch) {
  if (batch !== pending) return;
  const connected = await siteInputs.connect();
  if (batch !== pending) return;
  showUploadError('');
  const skipped = [];
  for (const file of files) {
    const kind = uploadKind(file);
    // After a copilot run only photos can be analysed: notes and voice notes are not offered.
    if (!kind || (api.id && kind !== 'photo')) {
      skipped.push(file.name);
      continue;
    }
    try {
      batch.push({ kind, file, ...(kind === 'photo' ? await downscale(file) : {}) });
    } catch {
      if (connected) batch.push({ kind, file });
      else skipped.push(file.name);
    }
  }
  if (batch !== pending) return;
  if (skipped.length) showUploadError(`Not added: ${skipped.join(', ')}. ${api.id ? 'Add photos (the copilot cannot read notes or voice notes after its run).' : 'Add photos, .txt notes or audio files.'}`);
  renderPending();
}

function renderPending() {
  uploadList.replaceChildren(...pending.map((entry, index) => {
    const remove = button('thumb-remove', () => {
      pending.splice(index, 1);
      renderPending();
    }, '×');
    remove.setAttribute('aria-label', `Remove ${entry.file.name}`);
    if (entry.kind === 'photo' && entry.src) {
      const img = element('img');
      img.src = entry.src;
      img.alt = entry.file.name;
      return element('li', 'upload-thumb', img, remove);
    }
    const typeIcon = { voice: 'voice', photo: 'camera', text: 'doc' }[entry.kind];
    return element('li', 'upload-chip', icon(typeIcon), element('span', '', entry.file.name), remove);
  }));
}

function uploadSummary(filled, counts) {
  const answers = Object.keys(filled.items).length;
  return [
    answers ? `${plural(answers, 'checklist answer')} from your files.` : 'No checklist answers added.',
    counts.conflicts ? `${plural(counts.conflicts, 'conflict')} with what the page showed.` : '',
    counts.photosUnplaced ? `${plural(counts.photosUnplaced, 'photo')} without a free slot.` : '',
    counts.voices ? `${plural(counts.voices, 'voice note')} received, not transcribed yet.` : '',
    ...counts.kept.map(({ title, page, quote }) => `“${title}” keeps “${page}” from the installer or photo. Please check the note “${quote}”.`),
    'Simulated extraction.',
  ].filter(Boolean).join(' ');
}

async function runUploads({ photos, texts, voices }) {
  uploadOpen.disabled = true;
  const previousState = replay.dataset.state === 'playing' ? 'paused' : replay.dataset.state;
  const previousSource = replaySource.textContent;
  const { filled, segments, counts } = simulateExtraction({
    template, fields, visitId: visit.id, startIndex: transcript.segments.length, photos, texts, voices,
  });
  transcript.segments.push(...segments);
  const sources = new Map(photos.map((photo) => [photo.file, photo.src]));
  const { updates } = updatesFromRun(filled, template, {
    merge: true, stage: 'Simulated extraction', from: 'your files', photoSrc: (file) => sources.get(file),
  });
  const read = [plural(photos.length, 'photo'), plural(texts.length, 'note'), plural(voices.length, 'voice note')].filter(Boolean).join(', ');
  const steps = [
    { type: 'update', stage: 'Simulated extraction', message: `Reading ${read}.`, fields: [] },
    ...updates,
    { type: 'update', stage: 'Simulated extraction', message: uploadSummary(filled, counts), fields: [] },
  ];
  stopTimer();
  closeDetail();
  replay.hidden = false;
  replay.dataset.state = 'upload';
  renderReplay();
  let summary;
  try {
    replay.scrollIntoView({ block: 'nearest', behavior: reducedMotion.matches ? 'auto' : 'smooth' });
    for (const [index, step] of steps.entries()) {
      if (index) await wait(reducedMotion.matches ? 0 : UPLOAD_STEP);
      arrive(step, { by: 'simulation' });
    }
    const names = [...photos, ...texts, ...voices].map((entry) => entry.name);
    visit.uploads = { files: [...(visit.uploads?.files ?? []), ...names], segments: [...(visit.uploads?.segments ?? []), ...segments] };
    const kept = saveUploads(visit.id, { files: names, segments, fields });
    const warning = kept ? '' : ' This tab could not save the added files and their answers for reload.';
    summary = uploadSummary(filled, counts) + warning;
    showVisit();
  } finally {
    replay.dataset.state = previousState || 'idle';
    if (previousState === 'live') replaySource.textContent = previousSource;
    renderReplay();
    if (summary) {
      replayMessage.textContent = summary;
      announce(summary);
    }
    for (const update of liveUpdatesDuringUpload.splice(0)) arrive(update);
  }
}

// Photos added after a copilot run: the original files go to the API, which places them in their
// slots and checks the flags again. The thumbnails in the dialog are the downscaled copies only.
async function sendSitePhotos(entries) {
  uploadOpen.disabled = true;
  closeDetail();
  replay.hidden = false;
  const names = entries.map((entry) => entry.file.name).join(', ');
  say(`Sending ${names} to the copilot…`);
  await apiQueue;
  try {
    const response = await client.addPhotos(api.id, entries.map((entry) => entry.file));
    showResult(response);
    const cost = api.costSafety && !api.costSafety.complete ? ` ${api.costSafety.message}` : '';
    say(`Photos saved as ${response.files?.join(', ') ?? names}. ${refineSummaryText(response.refine)}${cost}`.trim());
  } catch (error) {
    say(`Photos not saved. ${error.message}`);
  } finally {
    uploadOpen.disabled = false;
  }
}

// On a copilot visit the dialog takes photos only (labelled so); otherwise the simulated stand-in.
function setUploadMode() {
  const copilot = Boolean(api.id);
  uploadForm.querySelector('.upload-notes').hidden = copilot;
  uploadInput.accept = copilot ? 'image/*' : 'image/*,audio/*,.txt,text/plain';
  uploadDialog.querySelector('.upload-intro').textContent = copilot
    ? 'Photos for this visit go to the copilot: it puts them in their slots and checks the flags again. Notes and voice notes cannot be analysed after the run, so they are not offered here.'
    : 'Photos, notes and voice notes for this visit. For testing the page only: a simple stand-in reads them instead of the copilot and puts what it finds into the checklist. Every answer it adds is marked “Simulated”.';
  uploadDialog.querySelector('.dropzone-hint').textContent = copilot
    ? 'Photos (JPEG, PNG, WebP), sent as they are. To fill one slot, use “Add photo” on that checklist row.'
    : 'Photos (JPEG, PNG), notes (.txt) and voice notes (audio). A photo named after a checklist slot, such as “meter cabinet.jpg”, goes to that slot.';
  uploadForm.querySelector('[type="submit"]').textContent = copilot ? 'Send to the copilot' : 'Process files';
}

uploadOpen.addEventListener('click', () => {
  setUploadMode();
  uploadForm.reset();
  pending = [];
  renderPending();
  showUploadError('');
  uploadDialog.showModal();
  // On a copilot visit setUploadMode's text stays: its photos go to the copilot, not the feed.
  if (!api.id) siteInputs.connect().then((connected) => {
    uploadIntro.textContent = connected
      ? 'Photos, notes and voice notes appear in Site submissions as they are analyzed.'
      : 'The site input service is offline. The demo uses these files to show simulated checklist updates in this browser.';
  });
});
for (const close of uploadDialog.querySelectorAll('[data-close]')) close.addEventListener('click', () => uploadDialog.close());
uploadDialog.addEventListener('click', (event) => {
  if (event.target === uploadDialog) uploadDialog.close();
});
uploadInput.addEventListener('change', () => {
  const files = [...uploadInput.files];
  uploadInput.value = '';
  queuePending(files);
});
for (const type of ['dragenter', 'dragover']) {
  uploadDrop.addEventListener(type, (event) => {
    event.preventDefault();
    uploadDrop.classList.add('is-over');
  });
}
uploadDrop.addEventListener('dragleave', (event) => {
  if (!uploadDrop.contains(event.relatedTarget)) uploadDrop.classList.remove('is-over');
});
uploadDrop.addEventListener('drop', (event) => {
  event.preventDefault();
  uploadDrop.classList.remove('is-over');
  queuePending([...event.dataTransfer.files]);
});

async function submitSharedUploads(batch, typed) {
  const failures = [];
  let saved = 0;
  if (typed) {
    try {
      await siteInputs.submit('text', typed);
      saved += 1;
      if (uploadForm.elements.notes.value.trim() === typed) uploadForm.elements.notes.value = '';
    } catch (error) {
      failures.push(`Typed note: ${error.message}`);
    }
  }
  for (const entry of [...batch]) {
    try {
      await siteInputs.submit('file', entry.file);
      saved += 1;
      const index = batch.indexOf(entry);
      if (index >= 0) batch.splice(index, 1);
    } catch (error) {
      failures.push(`${entry.file.name}: ${error.message}`);
    }
  }
  await siteInputs.refresh();
  if (saved) announce(`${plural(saved, 'submission')} saved.`);
  if (failures.length) {
    renderPending();
    showUploadError(failures.join(' '));
    return;
  }
  uploadDialog.close();
  document.querySelector('#site-inputs').scrollIntoView({ block: 'nearest' });
}

uploadForm.addEventListener('submit', async (event) => {
  event.preventDefault();
  if (submitting) return;
  submitting = true;
  const batch = pending;
  const submitButton = event.submitter;
  if (submitButton) submitButton.disabled = true;
  uploadOpen.disabled = true;
  try {
    await adding;
    if (!uploadDialog.open || batch !== pending) return;
    if (api.id) {
      const photos = batch.filter((entry) => entry.kind === 'photo');
      if (!photos.length) {
        showUploadError('Add a photo.');
        return;
      }
      uploadDialog.close();
      await sendSitePhotos(photos);
      return;
    }
    const typed = uploadForm.elements.notes.value.trim();
    if (!batch.length && !typed) {
      showUploadError('Add a photo, a note or a voice note.');
      return;
    }
    if (await siteInputs.connect()) {
      if (uploadDialog.open && batch === pending) await submitSharedUploads(batch, typed);
      return;
    }
    const uploadId = Date.now().toString(36);
    const photos = batch.filter((entry) => entry.kind === 'photo')
      .map((entry, index) => ({ file: `upload-${uploadId}-${index}-${entry.file.name}`, name: entry.file.name, src: entry.src }));
    const texts = [
      ...(typed ? [{ name: 'Typed note', text: typed }] : []),
      ...await Promise.all(batch.filter((entry) => entry.kind === 'text').map(async (entry) => ({ name: entry.file.name, text: await entry.file.text() }))),
    ];
    const voices = batch.filter((entry) => entry.kind === 'voice').map((entry) => ({ name: entry.file.name }));
    if (!uploadDialog.open || batch !== pending) return;
    uploadDialog.close();
    await runUploads({ photos, texts, voices });
  } catch (error) {
    console.error(error);
    if (uploadDialog.open) showUploadError('Could not read the selected files.');
    else announce('Could not finish processing the added files.');
  } finally {
    submitting = false;
    uploadOpen.disabled = false;
    if (submitButton) submitButton.disabled = false;
  }
});

/* ---------- add to this visit (copilot visits): camera, photos, voice note, transcript ---------- */

// A copilot visit takes new files at any time: POST /api/visits/{id}/inputs stores them and starts
// a new cache-only run, which the replay bar follows like "Run the copilot". Photos go as the
// original (or captured full-size) files; the thumbnails are downscaled copies only.
const addGroup = document.querySelector('.add-inputs');
const addButtons = [...document.querySelectorAll('[data-add]')];
const inputsSummary = document.querySelector('.inputs-summary');
const inputsEmpty = document.querySelector('.inputs-empty');
const inputsDialog = document.querySelector('#inputs-dialog');
const inputsFormNode = inputsDialog.querySelector('form');
const inputsStaged = inputsDialog.querySelector('.inputs-staged');
const inputsError = inputsDialog.querySelector('.form-error');
const inputsSend = inputsDialog.querySelector('.inputs-send');
const cameraView = inputsDialog.querySelector('.camera-view');
const cameraVideo = inputsDialog.querySelector('.camera-video');
const cameraText = inputsDialog.querySelector('.camera-message-text');
const cameraFallbackOpen = inputsDialog.querySelector('.camera-fallback-open');
const cameraShutter = inputsDialog.querySelector('.camera-shutter');
const cameraSwitch = inputsDialog.querySelector('.camera-switch');
const recorderBox = inputsDialog.querySelector('.recorder');
const recordButton = inputsDialog.querySelector('.record-button');
const recordTime = inputsDialog.querySelector('.record-time');
const recordStatus = inputsDialog.querySelector('.record-status');
const recordPlayback = inputsDialog.querySelector('.record-playback');
const recordAgain = inputsDialog.querySelector('.record-again');
const ADD_MODES = {
  camera: { title: 'Take photo', icon: 'camera' },
  photos: { title: 'Upload photos', icon: 'image' },
  voice: { title: 'Voice note', icon: 'voice' },
  transcript: { title: 'Add the transcript', icon: 'transcript' },
};
// What the open dialog will send, and the camera / microphone it holds.
const staged = { photos: [], voice: null, transcript: null };
const media = { stream: null, devices: [], deviceIndex: 0, token: 0, recorder: null, mic: null, timer: 0, started: 0, playbackUrl: '' };
let inputsSending = false;
let summaryStatus = null;
// The staged shot the next camera photo replaces ("Retake").
let retakeTarget = null;
const cameraToastNode = inputsDialog.querySelector('.camera-toast');
const cameraRetakeNode = inputsDialog.querySelector('.camera-retake');
let cameraToastTimer = 0;

const inputsMode = () => inputsDialog.dataset.mode;

// The visit's photos, transcript and voice notes, from its summary (also after every run).
async function refreshInputs() {
  try {
    const summary = await client.summary(api.id);
    api.inputs = inputsOf(summary);
    summaryStatus = summary.status;
    // Files added later can clear an upload note such as "no photos": show the API's current notes.
    if (Array.isArray(summary.warnings) && summary.warnings.join('\n') !== (visit.warnings ?? []).join('\n')) {
      visit.warnings = summary.warnings;
      saveWarnings(visit.id, summary.warnings);
      showVisit();
    }
  } catch (error) {
    console.warn('VisitLens could not read what this visit has:', error.message);
  }
  renderAddInputs();
}

function summaryPart(iconName, text) {
  return element('span', 'inputs-summary-part', icon(iconName), element('span', '', text));
}

function renderAddInputs() {
  const copilot = Boolean(api.id && api.up && !liveMode);
  uploadOpen.hidden = Boolean(api.id);
  addGroup.hidden = !copilot || !inputsEmpty.hidden;
  const busy = api.busy || inputsSending;
  for (const control of addButtons) {
    control.disabled = busy || !copilot;
    if (control.dataset.add === 'transcript') control.hidden = Boolean(api.inputs?.transcript);
  }
  addGroup.setAttribute('aria-busy', String(busy));
  const inputs = api.inputs;
  const parts = [];
  if (inputs?.photos?.length) parts.push(summaryPart('camera', `${inputs.photos.length} ${inputs.photos.length === 1 ? 'photo' : 'photos'}`));
  if (inputs?.transcript) parts.push(summaryPart('transcript', 'transcript'));
  if (inputs?.voiceNotes?.length) parts.push(summaryPart('voice', `${inputs.voiceNotes.length} ${inputs.voiceNotes.length === 1 ? 'voice note' : 'voice notes'}`));
  inputsSummary.replaceChildren(...parts.flatMap((part, index) => (index ? [element('span', 'inputs-summary-dot', '·'), part] : [part])));
  if (busy) inputsSummary.append(element('span', 'inputs-summary-busy', parts.length ? ' · copilot running…' : 'Copilot running…'));
  inputsSummary.hidden = !inputsSummary.childNodes.length;
}

// A visit created without files: a friendly start instead of an empty result.
function showEmptyState(on) {
  inputsEmpty.hidden = !on;
  if (on) replay.hidden = true;
  renderAddInputs();
}

function showInputsError(problems = [], warnings = []) {
  const list = [].concat(problems).filter(Boolean);
  inputsError.replaceChildren(
    ...(list.length > 1 ? [element('ul', '', ...list.map((problem) => element('li', '', problem)))] : list.map((problem) => element('p', '', problem))),
    ...(warnings.length ? [element('p', 'form-warnings', `Also noted: ${warnings.join(' ')}`)] : []));
  inputsError.hidden = !list.length && !warnings.length;
}

function openInputs(mode) {
  if (api.busy || inputsSending || !ADD_MODES[mode]) return false;
  inputsDialog.dataset.mode = mode;
  inputsDialog.querySelector('.inputs-title-icon').replaceChildren(icon(ADD_MODES[mode].icon));
  inputsDialog.querySelector('.inputs-title-text').textContent = ADD_MODES[mode].title;
  for (const panel of inputsDialog.querySelectorAll('[data-panel]')) panel.hidden = panel.dataset.panel !== mode;
  staged.photos = [];
  staged.voice = null;
  staged.transcript = null;
  setRetake(null);
  showCameraToast('');
  resetRecorder();
  showInputsError();
  renderStaged();
  inputsDialog.querySelector('.inputs-hint-text').textContent = cacheOnly()
    ? 'The copilot reads the visit again with the new files. This server uses cached model answers only ($0): files it has not seen before are saved and listed as not analysed.'
    : 'The copilot reads the visit again with the new files, and the page fills when it is done.';
  inputsDialog.showModal();
  if (mode === 'camera') startCamera();
  return true;
}

function closeInputs() {
  if (inputsDialog.open) inputsDialog.close();
}

// After a run the House page's Site Assistant (D8) takes voice notes: it analyses only the new note instead of re-running
// the whole visit. Before a first result (an empty visit) a voice note goes to POST /inputs like the other files.
function openVoiceNote() {
  const section = document.querySelector('#site-assistant');
  const record = section?.querySelector('[data-assistant="record"]');
  if (!api.filled || !section || section.hidden || !record || record.hidden || record.disabled) return false;
  return assistant.open({ focus: 'record' });
}

for (const control of addButtons) control.addEventListener('click', () => {
  if (control.dataset.add === 'voice' && openVoiceNote()) return;
  openInputs(control.dataset.add);
});
for (const close of inputsDialog.querySelectorAll('[data-close]')) close.addEventListener('click', closeInputs);
inputsDialog.addEventListener('click', (event) => {
  if (event.target === inputsDialog && !inputsSending) closeInputs();
});
inputsDialog.addEventListener('cancel', (event) => {
  if (inputsSending) event.preventDefault();
});
// The camera and the microphone are released whenever the dialog closes, however it closes.
inputsDialog.addEventListener('close', () => {
  stopCamera();
  stopRecording({ keep: false });
  if (media.playbackUrl) URL.revokeObjectURL(media.playbackUrl);
  media.playbackUrl = '';
  recordPlayback.removeAttribute('src');
});

/* staged files */

const sizeText = (bytes) => (bytes >= 1e6 ? `${(bytes / 1e6).toFixed(1)} MB` : `${Math.max(1, Math.round(bytes / 1e3))} kB`);

async function stageTranscript(file) {
  if (!file) return;
  const problem = await checkJsonFile(file, 'transcript');
  if (problem) {
    showInputsError([problem]);
    return;
  }
  staged.transcript = file;
  showInputsError();
  renderStaged();
}

function stageVoice(file, { recorded = false, seconds = null } = {}) {
  if (!isAudioFile(file)) {
    showInputsError([`${file.name} is not an audio file. Voice notes can be WebM, Ogg, M4A, MP3, WAV or FLAC.`]);
    return;
  }
  staged.voice = file;
  if (media.playbackUrl) URL.revokeObjectURL(media.playbackUrl);
  media.playbackUrl = URL.createObjectURL(file);
  recordPlayback.src = media.playbackUrl;
  recordPlayback.hidden = false;
  recordAgain.hidden = false;
  setRecorder('recorded', recorded ? `Recorded ${seconds !== null ? timerText(seconds) : ''}. Play it back, or record again.`.replace(/\s+\./, '.') : `${file.name} chosen. Play it back, or record instead.`);
  showInputsError();
  renderStaged();
}

// Photos staged in the dialog: { file (the original), src (thumbnail), include, kept, code, full,
// checking, state }. Each one is checked right away (code check, then the model's view, in parallel
// across photos); a failed or missing check leaves no badge and never blocks sending.
async function stagePhotos(files, { replace = null } = {}) {
  const skipped = [];
  const added = [];
  for (const file of files) {
    if (!file.type.startsWith('image/')) {
      skipped.push(file.name);
      continue;
    }
    if (staged.photos.some((entry) => entry.file.name === file.name && entry.file.size === file.size)) continue;
    try {
      const entry = { file, ...await downscale(file, 320), include: true, kept: false, code: null, full: null, checking: 0, state: null };
      const at = replace ? staged.photos.indexOf(replace) : -1;
      if (at >= 0) staged.photos.splice(at, 1, entry);
      else staged.photos.push(entry);
      added.push(entry);
    } catch {
      skipped.push(file.name);
    }
  }
  showInputsError(skipped.length ? [`Not added: ${skipped.join(', ')}. Only photos (JPEG, PNG, WebP) go here.`] : []);
  renderStaged();
  for (const entry of added) checkStagedPhoto(entry);
  return added;
}

function checkStagedPhoto(entry) {
  if (!api.id) return;
  entry.checking += 2;
  renderStaged(); // the "Checking…" badge shows from the start
  for (const mode of ['code', 'full']) {
    client.checkPhotos(api.id, [entry.file], mode).then((answer) => {
      const check = answer?.photos?.find((photo) => photo.name === entry.file.name) ?? answer?.photos?.[0] ?? null;
      entry[mode] = check;
      const before = entry.state;
      entry.state = photoCheckState(entry.code, entry.full);
      // Unticked once when it first turns out not usable; the installer's own choice stays after that.
      if (entry.state?.tone === 'bad' && before?.tone !== 'bad' && !entry.kept) entry.include = includeByDefault(entry.state);
      if (mode === 'code' && entry.fromCamera && staged.photos.includes(entry)) showCameraToast(cameraToast(check));
    }, (error) => {
      if (!checkUnavailable(error)) console.warn(`VisitLens could not check ${entry.file.name}:`, error.message);
    }).finally(() => {
      entry.checking -= 1;
      if (staged.photos.includes(entry)) renderStaged();
    });
  }
}

function removeButton(label, onClick) {
  const remove = button('thumb-remove', onClick, '×');
  remove.setAttribute('aria-label', label);
  return remove;
}

const toneIcon = { good: 'check', warn: 'alert', bad: 'alert' };

function photoRow(entry, index) {
  const name = entry.file.name;
  const tick = element('input');
  tick.type = 'checkbox';
  tick.checked = entry.include;
  tick.setAttribute('aria-label', `Add ${name}`);
  tick.addEventListener('change', () => {
    entry.include = tick.checked;
    if (tick.checked && entry.state?.tone !== 'good') entry.kept = true;
    renderStaged();
  });
  const img = element('img');
  img.src = entry.src;
  img.alt = entry.state?.shows ?? name;
  const thumb = element('label', 'check-thumb', img, tick);
  const state = entry.state;
  const badge = entry.checking && !entry.full
    ? element('span', 'check-badge check-badge-busy', element('span', 'check-spinner', ''), state ? `${state.label} · checking more…` : 'Checking…')
    : state ? element('span', `check-badge check-badge-${state.tone}`, icon(toneIcon[state.tone]), state.label) : null;
  const head = element('div', 'check-head', element('span', 'check-name', state?.shows ?? name), badge);
  const sub = element('p', 'check-file', state?.shows ? name : sizeText(entry.file.size));
  const problem = state && state.tone !== 'good' && !entry.kept;
  const details = problem ? element('div', 'check-details',
    state.problems.length ? element('p', 'check-problems', state.problems.join(' ')) : null,
    state.tips.length ? element('p', 'check-tips', icon('help'), element('span', '', state.tips.join(' '))) : null,
    element('div', 'check-actions',
      inputsMode() === 'camera' ? actionButton('Retake', () => retakePhoto(entry), { iconName: 'camera', kind: 'primary', label: `Retake ${name}` }) : null,
      actionButton('Remove', () => removeStaged(entry), { label: `Remove ${name}` }),
      actionButton('Keep anyway', () => {
        entry.kept = true;
        entry.include = true;
        renderStaged();
      }, { label: `Keep ${name} anyway` }))) : null;
  const row = element('li', `check-row${state ? ` is-${state.tone}` : ''}${entry.include ? '' : ' is-off'}${retakeTarget === entry ? ' is-retake' : ''}`,
    thumb, element('div', 'check-text', head, sub, details), removeButton(`Remove ${name}`, () => removeStaged(entry)));
  row.dataset.index = index;
  return row;
}

function removeStaged(entry) {
  const at = staged.photos.indexOf(entry);
  if (at >= 0) staged.photos.splice(at, 1);
  if (retakeTarget === entry) setRetake(null);
  renderStaged();
}

function renderStaged() {
  const items = [
    ...staged.photos.map(photoRow),
    staged.transcript ? element('li', 'upload-chip', icon('transcript'), element('span', '', staged.transcript.name),
      element('small', '', sizeText(staged.transcript.size)), removeButton(`Remove ${staged.transcript.name}`, () => {
        staged.transcript = null;
        renderStaged();
      })) : null,
    staged.voice ? element('li', 'upload-chip', icon('voice'), element('span', '', staged.voice.name),
      element('small', '', sizeText(staged.voice.size)), removeButton(`Remove ${staged.voice.name}`, () => {
        staged.voice = null;
        resetRecorder();
        renderStaged();
      })) : null,
  ].filter(Boolean);
  inputsStaged.classList.toggle('has-photos', staged.photos.length > 0);
  inputsStaged.replaceChildren(...items);
  const photos = staged.photos.filter((entry) => entry.include);
  const label = staged.transcript ? 'Add the transcript'
    : staged.voice ? 'Add voice note'
      : staged.photos.length ? sendPhotosLabel(staged.photos)
        : { camera: 'Take a photo first', photos: 'Add photos', voice: 'Add voice note', transcript: 'Add the transcript' }[inputsMode()] ?? 'Add';
  inputsSend.textContent = inputsSending ? 'Sending…' : label;
  inputsSend.disabled = inputsSending || !hasFiles({ photos, transcript: staged.transcript, voiceNotes: staged.voice ? [staged.voice] : [] });
}

/* camera */

function setCamera(state, text = '') {
  cameraView.dataset.state = state;
  cameraText.textContent = text;
  cameraFallbackOpen.hidden = state !== 'unavailable';
  cameraShutter.disabled = state !== 'live';
}

function stopCamera() {
  media.token += 1;
  for (const track of media.stream?.getTracks() ?? []) track.stop();
  media.stream = null;
  cameraVideo.srcObject = null;
}

async function startCamera(deviceId = null) {
  stopCamera();
  const token = media.token;
  setCamera('starting', 'Starting the camera…');
  if (!window.isSecureContext || !navigator.mediaDevices?.getUserMedia) {
    setCamera('unavailable', 'The live camera needs a secure page (https or localhost). Use the camera app instead, or upload photos.');
    return;
  }
  try {
    // As large as the camera gives: the photo goes to the copilot at full resolution.
    const video = deviceId
      ? { deviceId: { exact: deviceId }, width: { ideal: 4096 }, height: { ideal: 3072 } }
      : { facingMode: 'environment', width: { ideal: 4096 }, height: { ideal: 3072 } };
    const stream = await navigator.mediaDevices.getUserMedia({ video, audio: false });
    if (token !== media.token || !inputsDialog.open || inputsMode() !== 'camera') {
      for (const track of stream.getTracks()) track.stop();
      return;
    }
    media.stream = stream;
    cameraVideo.srcObject = stream;
    await cameraVideo.play().catch(() => {});
    // The first frames can be a placeholder of a few pixels: wait for the camera's real size.
    for (let tries = 0; tries < 80 && cameraVideo.videoWidth < 64 && token === media.token; tries += 1) await wait(50);
    if (token !== media.token) return;
    setCamera('live');
    const devices = (await navigator.mediaDevices.enumerateDevices()).filter((device) => device.kind === 'videoinput');
    const current = stream.getVideoTracks()[0]?.getSettings?.().deviceId;
    media.devices = devices;
    media.deviceIndex = Math.max(0, devices.findIndex((device) => device.deviceId === current));
    cameraSwitch.hidden = devices.length < 2;
  } catch (error) {
    if (token !== media.token) return;
    const reason = {
      NotAllowedError: 'Camera access was not allowed. Allow it in the browser’s site settings, or use the camera app instead.',
      SecurityError: 'Camera access was not allowed. Allow it in the browser’s site settings, or use the camera app instead.',
      NotFoundError: 'No camera was found on this device. Use the camera app or upload photos instead.',
      NotReadableError: 'The camera is in use by another app. Close it and try again, or use the camera app instead.',
    }[error.name] ?? `The camera could not start (${error.message}). Use the camera app or upload photos instead.`;
    setCamera('unavailable', reason);
  }
}

async function takePhoto() {
  const width = cameraVideo.videoWidth;
  const height = cameraVideo.videoHeight;
  if (width < 64 || height < 64 || cameraShutter.disabled) return;
  const canvas = document.createElement('canvas');
  canvas.width = width;
  canvas.height = height;
  canvas.getContext('2d').drawImage(cameraVideo, 0, 0, width, height);
  cameraView.classList.remove('is-flash');
  void cameraView.offsetWidth;
  cameraView.classList.add('is-flash');
  const blob = await new Promise((resolve) => { canvas.toBlob(resolve, 'image/jpeg', 0.92); });
  if (!blob) {
    showInputsError(['The photo could not be taken. Try again, or use the camera app.']);
    return;
  }
  const name = captureName('photo', 'jpg', new Date(), staged.photos.map((entry) => entry.file.name));
  const replace = retakeTarget;
  setRetake(null);
  const [entry] = await stagePhotos([new File([blob], name, { type: 'image/jpeg', lastModified: Date.now() })], { replace });
  if (entry) entry.fromCamera = true;
  announce(replace ? 'Photo retaken.' : `Photo ${staged.photos.length} taken.`);
}

// A quick word on the live view as soon as the code check flags a shot (blurry, too dark, glare).
function showCameraToast(text) {
  clearTimeout(cameraToastTimer);
  cameraToastNode.textContent = text;
  cameraToastNode.hidden = !text || inputsMode() !== 'camera';
  if (text) cameraToastTimer = setTimeout(() => { cameraToastNode.hidden = true; }, 3500);
}

function setRetake(entry) {
  retakeTarget = entry;
  cameraRetakeNode.hidden = !entry;
  cameraRetakeNode.textContent = entry ? `Retaking ${entry.state?.shows ?? entry.file.name}: the next shot replaces it.` : '';
}

function retakePhoto(entry) {
  setRetake(entry);
  renderStaged();
  if (cameraView.dataset.state !== 'live') startCamera();
  cameraView.scrollIntoView({ block: 'nearest', behavior: reducedMotion.matches ? 'auto' : 'smooth' });
  cameraShutter.focus({ preventScroll: true });
}

cameraShutter.addEventListener('click', takePhoto);
cameraSwitch.addEventListener('click', () => {
  if (media.devices.length < 2) return;
  media.deviceIndex = (media.deviceIndex + 1) % media.devices.length;
  startCamera(media.devices[media.deviceIndex].deviceId);
});

/* voice note */

function setRecorder(state, text) {
  recorderBox.dataset.state = state;
  recordStatus.textContent = text;
  recordButton.setAttribute('aria-label', state === 'recording' ? 'Stop recording' : 'Start recording');
  recordButton.hidden = state === 'recorded';
}

function stopRecording({ keep = true } = {}) {
  clearInterval(media.timer);
  media.timer = 0;
  const recorder = media.recorder;
  if (recorder) {
    recorder.keep = keep;
    if (recorder.state !== 'inactive') recorder.stop();
  }
  if (!keep || !recorder) {
    for (const track of media.mic?.getTracks() ?? []) track.stop();
    media.mic = null;
    media.recorder = null;
  }
}

function resetRecorder() {
  stopRecording({ keep: false });
  staged.voice = null;
  recordPlayback.hidden = true;
  recordPlayback.removeAttribute('src');
  recordAgain.hidden = true;
  recordTime.textContent = '0:00';
  setRecorder('idle', 'Tap to record a voice note');
}

async function startRecording() {
  if (!window.isSecureContext || !navigator.mediaDevices?.getUserMedia || typeof MediaRecorder === 'undefined') {
    setRecorder('unavailable', 'This browser cannot record here (it needs a secure page). Choose an audio file instead.');
    return;
  }
  setRecorder('starting', 'Starting the microphone…');
  let mic;
  try {
    mic = await navigator.mediaDevices.getUserMedia({ audio: true });
  } catch (error) {
    const denied = ['NotAllowedError', 'SecurityError'].includes(error.name);
    setRecorder('unavailable', denied ? 'Microphone access was not allowed. Allow it in the browser’s site settings, or choose an audio file.'
      : error.name === 'NotFoundError' ? 'No microphone was found. Choose an audio file instead.' : `The microphone could not start (${error.message}). Choose an audio file instead.`);
    return;
  }
  if (!inputsDialog.open || inputsMode() !== 'voice') {
    for (const track of mic.getTracks()) track.stop();
    return;
  }
  const mime = pickAudioMime((type) => MediaRecorder.isTypeSupported(type));
  const recorder = new MediaRecorder(mic, mime ? { mimeType: mime } : undefined);
  const chunks = [];
  media.mic = mic;
  media.recorder = recorder;
  recorder.keep = true;
  recorder.addEventListener('dataavailable', (event) => {
    if (event.data.size) chunks.push(event.data);
  });
  recorder.addEventListener('stop', () => {
    for (const track of mic.getTracks()) track.stop();
    if (media.recorder === recorder) {
      media.recorder = null;
      media.mic = null;
    }
    const seconds = (Date.now() - media.started) / 1000;
    if (!recorder.keep || !inputsDialog.open || !chunks.length) return;
    const type = recorder.mimeType || mime || 'audio/webm';
    const file = new File(chunks, captureName('voice-note', audioExtension(type)), { type: type.split(';')[0], lastModified: Date.now() });
    stageVoice(file, { recorded: true, seconds });
  });
  recorder.start(250);
  media.started = Date.now();
  recordTime.textContent = '0:00';
  media.timer = setInterval(() => { recordTime.textContent = timerText((Date.now() - media.started) / 1000); }, 250);
  setRecorder('recording', 'Recording… tap to stop');
}

recordButton.addEventListener('click', () => {
  if (media.recorder?.state === 'recording') stopRecording();
  else if (recorderBox.dataset.state !== 'starting') startRecording();
});
recordAgain.addEventListener('click', () => {
  resetRecorder();
  renderStaged();
  startRecording();
});

/* file pickers and drag & drop */

function pickedFiles(input) {
  const files = [...input.files];
  input.value = '';
  return files;
}

inputsDialog.querySelector('#camera-fallback').addEventListener('change', (event) => stagePhotos(pickedFiles(event.target)));
inputsDialog.querySelector('#inputs-photo-input').addEventListener('change', (event) => stagePhotos(pickedFiles(event.target)));
inputsDialog.querySelector('#inputs-audio-input').addEventListener('change', (event) => {
  const [file] = pickedFiles(event.target);
  if (!file) return;
  stopRecording({ keep: false });
  stageVoice(file);
});
inputsDialog.querySelector('#inputs-transcript-input').addEventListener('change', (event) => stageTranscript(pickedFiles(event.target)[0]));

// Files dropped anywhere on the dialog go where the open mode takes them.
for (const type of ['dragenter', 'dragover']) {
  inputsDialog.addEventListener(type, (event) => {
    event.preventDefault();
    inputsDialog.classList.add('is-over');
  });
}
inputsDialog.addEventListener('dragleave', (event) => {
  if (!inputsDialog.contains(event.relatedTarget)) inputsDialog.classList.remove('is-over');
});
inputsDialog.addEventListener('drop', (event) => {
  event.preventDefault();
  inputsDialog.classList.remove('is-over');
  const files = [...event.dataTransfer.files];
  const mode = inputsMode();
  if (mode === 'transcript') stageTranscript(files.find((file) => /\.json$/i.test(file.name) || file.type === 'application/json') ?? files[0]);
  else if (mode === 'voice') {
    const audio = files.find(isAudioFile);
    if (audio) {
      stopRecording({ keep: false });
      stageVoice(audio);
    } else if (files[0]) stageVoice(files[0]);
  } else stagePhotos(files);
});

/* send */

inputsFormNode.addEventListener('submit', async (event) => {
  event.preventDefault();
  if (inputsSending || media.recorder?.state === 'recording') return;
  const files = { photos: staged.photos.filter((entry) => entry.include).map((entry) => entry.file), transcript: staged.transcript, voiceNotes: staged.voice ? [staged.voice] : [] };
  if (!hasFiles(files)) return;
  inputsSending = true;
  renderStaged();
  renderAddInputs();
  showInputsError();
  let response;
  try {
    await apiQueue;
    response = await client.addInputs(api.id, files);
  } catch (error) {
    const { problems, warnings } = error instanceof ApiError ? problemList(error.status, error.body) : { problems: [error.message], warnings: [] };
    showInputsError(problems, warnings);
    return;
  } finally {
    inputsSending = false;
    renderStaged();
    renderAddInputs();
  }
  closeInputs();
  const added = response.added ?? { photos: files.photos.map((file) => file.name), transcript: files.transcript?.name ?? null, voiceNotes: files.voiceNotes.map((file) => file.name) };
  api.inputs = mergeInputs(api.inputs, added);
  showEmptyState(false);
  // A Site Assistant note sent meanwhile (e.g. one recorded while taking this photo) waits for this run instead of
  // getting "This visit is already being updated".
  const run = followInputsRun(added, response.warnings ?? []);
  apiQueue = apiQueue.then(() => run).catch(() => {});
  await run;
});

// After a 202 from /inputs: the visit runs again; the page fills from the new result as after a run,
// keeping the installer's "Changes".
async function followInputsRun(added, warnings) {
  api.busy = true;
  renderAddInputs();
  stopTimer();
  closeDetail();
  replay.hidden = false;
  replay.dataset.state = 'api';
  renderReplay();
  const started = Date.now();
  const status = (text) => { replaySource.textContent = `Copilot · ${text}`; };
  const addedLine = `Added ${addedText(added)}.`;
  const warningLine = warnings.length ? ` Note: ${warnings.map((warning) => String(typeof warning === 'string' ? warning : warning?.message ?? warning?.reason ?? '').replace(/\.?$/, '.')).join(' ')}` : '';
  status('running');
  replayMessage.textContent = `${addedLine}${warningLine} Copilot is reading the new files${cacheNote(' (cached model answers only, $0)')}…`;
  replay.scrollIntoView({ block: 'nearest', behavior: reducedMotion.matches ? 'auto' : 'smooth' });
  try {
    const first = !api.filled;
    const result = await client.waitForResult(api.id, { onStatus: (state) => status(`${state} · ${seconds(started)}`) });
    status(`loading the result · ${seconds(started)}`);
    // A new transcript (or the visit's first result) brings the lines the quotes point at.
    await useApiSources(api.id);
    showResult(result);
    if (first) restoreChanges(result.filled);
    if (detailState && detailPanel.open) renderDetail({ keepScroll: true });
    status(`done in ${seconds(started)}`);
    const cost = api.costSafety?.message ? `${api.costSafety.complete ? '' : 'Note: '}${api.costSafety.message}` : '';
    const issues = model.actionable.length;
    say(`${addedLine}${warningLine} ${cost ? `${cost} ` : ''}${issues} ${issues === 1 ? 'issue' : 'issues'} to resolve.`.replace(/\s+/g, ' ').trim());
  } catch (error) {
    status('not finished');
    say(`${addedLine} ${error.message}`);
  } finally {
    api.busy = false;
    renderReplay();
    await refreshInputs();
  }
}

/* ---------- start ---------- */

async function loadJSON(path) {
  const response = await fetch(path);
  if (!response.ok) throw new Error(`Could not load ${path}`);
  return response.json();
}

for (const placeholder of document.querySelectorAll('[data-icon]')) {
  placeholder.replaceWith(icon(placeholder.dataset.icon));
}
if (/Mac|iPhone|iPad/.test(navigator.platform)) {
  document.querySelector('#stage-help').textContent = 'Drag to rotate. Pinch or ⌘ + scroll to zoom.';
}
for (const control of filterButtons) {
  control.addEventListener('click', () => setFilter(control.dataset.filter === 'attention'));
}
const pdfButton = document.querySelector('#pdf-button');
const pdfLabel = pdfButton.lastChild;
pdfButton.addEventListener('click', async () => {
  if (!model || pdfButton.getAttribute('aria-busy') === 'true') return;
  pdfButton.setAttribute('aria-busy', 'true');
  pdfLabel.textContent = 'Creating PDF…';
  try {
    const { downloadSummary } = await import('./pdf-summary.js');
    const meta = document.querySelector('.visit-meta');
    await downloadSummary({
      model,
      sourceText,
      visit: {
        name: document.querySelector('#property-name').textContent.trim(),
        address: meta.querySelector('.visit-address').textContent.trim(),
        date: meta.querySelector('time').textContent.trim(),
      },
    });
    pdfLabel.textContent = 'Download PDF summary';
  } catch (error) {
    console.error(error);
    pdfLabel.textContent = 'PDF failed, try again';
  } finally {
    pdfButton.removeAttribute('aria-busy');
  }
});
document.addEventListener('click', (event) => {
  if (event.ctrlKey || event.metaKey || event.shiftKey || event.altKey) return;
  const detail = event.target.closest('a[data-detail]');
  if (detail) {
    event.preventDefault();
    openDetail(detail.dataset.detail, { field: detail.dataset.field ?? null });
    return;
  }
  const link = event.target.closest('a[href^="#"]');
  if (!link || !document.getElementById(link.hash.slice(1))) return;
  event.preventDefault();
  navigate(link.hash);
});
window.addEventListener('hashchange', () => goToSection(location.hash || '#overview'));
let scrollFrame = 0;
window.addEventListener('scroll', () => {
  if (scrollFrame) return;
  scrollFrame = requestAnimationFrame(() => {
    scrollFrame = 0;
    updateNavigation();
  });
}, { passive: true });
window.addEventListener('resize', updateNavigation);

// Once the page heading scrolls under the bar, the bar shows the visit name instead.
new IntersectionObserver(([entry]) => {
  topbar.classList.toggle('is-condensed', !entry.isIntersecting && entry.boundingClientRect.top < 0);
}, { rootMargin: `-${parseFloat(getComputedStyle(document.documentElement).getPropertyValue('--bar'))}px 0px 0px 0px` })
  .observe(document.querySelector('#property-name'));

// Is the copilot API there? Without it the page works as before (recorded sample, ?live).
// A copilot visit on load: what it has, then its result, or the empty state when it has nothing yet.
async function startApiVisit() {
  await refreshInputs();
  if (summaryStatus === 'created' && api.inputs && !hasInputs(api.inputs)) {
    showEmptyState(true);
    return;
  }
  loadApiVisit();
}

async function apiAnswers() {
  try {
    const health = await client.health();
    api.spendAllowed = health?.spendAllowedUsd;
    api.noteLimits = health?.voiceNotes;
    return Boolean(health?.ok);
  } catch {
    return false;
  }
}

try {
  if (!visit) throw Object.assign(new Error(`Unknown visit: ${visitId}`), { notFound: true });
  api.up = liveMode ? false : await apiAnswers();
  showVisit();
  [template, transcript] = await Promise.all([
    loadJSON('/data/checklist.json'),
    visit.transcript ? loadJSON(`/data/${visit.transcript}.json`) : Promise.resolve(typedTranscript(visit.transcriptText)),
  ]);
  // TODO(PR 2): a visit uploaded on the board has only an API id; its checklist and transcript come from the API.
  if (api.id && api.up) await useApiSources(api.id);
  for (const [key, slots] of slotsOf(template)) itemSlots.set(key, slots);
  transcript.segments.push(...(visit.uploads?.segments ?? []));
  if (liveMode) finalized = false;
  else loadSample();
  renderAreas();
  rebuild();
  // The sample visit counts as the AI's draft, as loaded.
  const loaded = new Date();
  if (!liveMode) {
    for (const entry of model.entries) {
      if (entry.kind !== 'signature') aiDrafts.set(entry.key, { time: loaded, text: describe(entry.field) });
    }
  }
  pdfButton.disabled = false;
  uploadOpen.disabled = false;
  void siteInputs.connect();
  renderAddInputs();
  house.setSelected(activeArea);
  renderPanel(activeArea);
  updateNavigation();
  if (location.hash) goToSection(location.hash, { smooth: false });
  syncDetailFromUrl();
  // The recorded pipeline run exists for Becker only; "Run the copilot" for the visits with a test case.
  replay.hidden = !liveMode && !visit.simulation && !api.id && !(api.up && visit.testcase);
  if (liveMode) connectLive();
  else if (api.id && api.up) startApiVisit();
  else if (api.id) {
    // The bar stays, so a refused edit can say why.
    replay.dataset.state = 'api';
    replaySource.textContent = 'Copilot · not connected';
    replayMessage.textContent = 'The copilot API is not running: these are the answers saved in this tab. Start the API and reload to save edits.';
    renderReplay();
  } else renderReplay();
} catch (error) {
  console.error(error);
  const deleted = error.notFound && isDeleted(visitId);
  const back = element('a', '', 'Back to all visits');
  back.href = '/';
  checklistContent.replaceChildren(deleted
    ? element('p', 'load-error', 'This visit was deleted. ', back)
    : element('p', 'load-error', error.notFound
      ? 'There is no visit at this address. Go back to all visits and open it from there.'
      : 'The visit data could not be loaded. Refresh the page to try again.'));
  if (error.notFound) document.querySelector('#property-name').textContent = deleted ? 'Visit deleted' : 'Visit not found';
} finally {
  checklistContent.setAttribute('aria-busy', 'false');
}
