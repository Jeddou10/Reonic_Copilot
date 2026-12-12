// The site visits board: every visit as a card in the column for its stage. Stage, counts
// and key figures are worked out from each visit's checklist state (board-data.js), with the
// same code as the visit pages, so the two always match.

import { allVisits, setSent, addVisit } from './visit-store.js';
import { boardSummary } from './board-data.js';
import { STAGES } from './checklist-model.js';
import { visitAreas } from './visit-data.js';
import { renderHouseSnapshot } from './house-model.js';

const board = document.querySelector('#board');
const empty = document.querySelector('.board-empty');
const search = document.querySelector('#search');
const stageTabs = document.querySelector('.stage-tabs');
const toast = document.querySelector('.board-toast');
const dialog = document.querySelector('.new-visit-dialog');
const form = dialog.querySelector('form');
const thumbs = dialog.querySelector('.thumbs');
const dropzone = dialog.querySelector('.dropzone');
const photoInput = dialog.querySelector('#photo-input');
const formError = dialog.querySelector('.form-error');

let template;
let summary;
let query = '';
let justAdded = null;

function element(tag, className, ...children) {
  const node = document.createElement(tag);
  if (className) node.className = className;
  node.append(...children.filter((child) => child !== null && child !== undefined && child !== false));
  return node;
}

const dateFormat = new Intl.DateTimeFormat('en-GB', { day: 'numeric', month: 'short' });
const formatDate = (iso) => dateFormat.format(new Date(`${iso}T12:00`));
const plural = (count, one, many = `${one}s`) => `${count} ${count === 1 ? one : many}`;

// Lower case without accents, so "muhl" finds "Mühlbach".
const fold = (text) => text.normalize('NFD').replace(/[̀-ͯ]/g, '').toLowerCase();
const matches = (visit) => !query || fold(`${visit.name} ${visit.address}`).includes(query);

function showToast(text) {
  toast.textContent = text;
  toast.classList.add('is-shown');
  clearTimeout(showToast.timer);
  showToast.timer = setTimeout(() => toast.classList.remove('is-shown'), 3600);
}

/* ---------- house snapshots ---------- */

// One small render of the 3D house per visit: the areas with open issues glow, as on the
// visit page, and a visit that is ready or sent shows its planned system.
const snapshots = new Map();
function houseSnapshot(card) {
  const fields = card.visit.fields ?? {};
  const attention = visitAreas
    .filter((area) => {
      const state = fields[area.evidenceField];
      const field = state?.slots ? state.slots[area.evidenceSlot ?? 0] : state;
      return card.visit.pipeline === 'done' && (!field || ['Missing', 'Conflicting', 'Needs review'].includes(field.status));
    })
    .map((area) => area.icon);
  const proposed = ['ready', 'sent'].includes(card.stage) ? 1 : 0;
  // Each visit is seen from a slightly different side, so the cards don't look copied.
  const seed = [...card.visit.id].reduce((sum, char) => sum + char.charCodeAt(0), 0);
  const yaw = 0.35 + ((seed % 7) - 3) * 0.12;
  const key = `${card.visit.id}|${attention.join()}|${proposed}`;
  if (!snapshots.has(key)) snapshots.set(key, renderHouseSnapshot({ width: 260, height: 196, yaw, proposed, attention }));
  return snapshots.get(key);
}

/* ---------- cards ---------- */

function progress(card) {
  if (card.stage === 'processing') {
    const text = card.filled ? `Drafting, ${card.filled} answers so far` : 'Waiting for the copilot';
    return element('p', 'card-progress is-processing', element('span', 'processing-dot', ''), text);
  }
  const bar = element('span', 'card-bar');
  bar.style.setProperty('--answered', `${(card.filled / card.total) * 100}%`);
  const issues = card.issues
    ? element('span', `card-issues${card.conflicts ? ' has-conflict' : ''}`, plural(card.issues, 'issue'))
    : element('span', 'card-issues is-clear', 'No issues');
  return element('div', 'card-progress',
    element('p', 'card-progress-line', element('span', 'card-answered', `${card.filled} of ${card.total} answered`), issues),
    bar);
}

function visitCard(card) {
  const { visit } = card;
  const link = element('a', 'visit-card');
  // A visit created here opens the live run view; the others show their saved state.
  link.href = visit.source === 'upload' && visit.pipeline !== 'done' ? `/visits/${visit.id}?live` : `/visits/${visit.id}`;
  link.dataset.id = visit.id;
  link.dataset.stage = card.stage;
  if (visit.id === justAdded) link.classList.add('is-new');

  const snapshot = houseSnapshot(card);
  const model = element('span', 'card-image card-model');
  if (snapshot) {
    const img = element('img');
    img.src = snapshot;
    img.alt = '';
    model.append(img);
  }
  const photo = element('span', 'card-image card-photo');
  if (visit.cover) {
    const img = element('img');
    img.src = visit.cover.src;
    img.alt = '';
    img.loading = 'lazy';
    img.decoding = 'async';
    photo.append(img);
  }

  const meta = element('p', 'card-meta',
    element('time', '', formatDate(visit.date)),
    element('span', 'card-installer', visit.installer));
  meta.querySelector('time').dateTime = visit.date;

  link.append(
    element('span', 'card-images', model, photo),
    element('span', 'card-body',
      element('span', 'card-title', element('strong', 'card-name', visit.name), visit.recorded ? element('span', 'sample-badge', 'Recorded sample') : null),
      element('span', 'card-address', visit.address),
      meta,
      progress(card),
      element('span', 'card-tags', ...visit.systems.map((system) => element('span', 'tag', system)))),
  );
  const status = card.stage === 'processing' ? 'processing' : `${card.filled} of ${card.total} answered, ${plural(card.issues, 'open issue')}`;
  link.setAttribute('aria-label', `${visit.name}, ${visit.address}. Visited ${formatDate(visit.date)} by ${visit.installer}. ${status}. ${visit.systems.join(', ')}.`);

  // Dragging only means something between "Ready for planner" and "Sent to planner".
  link.draggable = true;
  link.addEventListener('dragstart', (event) => {
    event.dataTransfer.setData('text/plain', visit.id);
    event.dataTransfer.effectAllowed = 'move';
    link.classList.add('is-dragging');
  });
  link.addEventListener('dragend', () => link.classList.remove('is-dragging'));
  return link;
}

/* ---------- drag and drop ---------- */

function moveCard(id, stage) {
  const card = summary.cards.find((candidate) => candidate.visit.id === id);
  if (!card || card.stage === stage) return;
  const name = card.visit.name;
  if (stage === 'sent') {
    if (card.stage !== 'ready') {
      showToast(card.stage === 'processing'
        ? `${name} is still processing.`
        : `Resolve the ${plural(card.issues, 'open issue')} first, then send ${name} to the planner.`);
      return;
    }
    setSent(id, new Date().toISOString());
    showToast(`${name} sent to the planner.`);
  } else if (stage === 'ready') {
    if (card.stage !== 'sent') {
      showToast(card.stage === 'processing'
        ? `${name} is still processing.`
        : `${name} has ${plural(card.issues, 'open issue')}. Resolve them on the visit page first.`);
      return;
    }
    setSent(id, null);
    showToast(`${name} moved back to Ready for planner.`);
  } else {
    showToast('The stage follows the checklist: open issues put a visit under Needs review.');
    return;
  }
  render();
}

board.addEventListener('dragover', (event) => {
  const column = event.target.closest('.column');
  if (!column) return;
  event.preventDefault();
  for (const other of board.querySelectorAll('.column.is-target')) if (other !== column) other.classList.remove('is-target');
  column.classList.add('is-target');
});
board.addEventListener('dragleave', (event) => {
  const column = event.target.closest('.column');
  if (column && !column.contains(event.relatedTarget)) column.classList.remove('is-target');
});
board.addEventListener('drop', (event) => {
  const column = event.target.closest('.column');
  if (!column) return;
  event.preventDefault();
  column.classList.remove('is-target');
  moveCard(event.dataTransfer.getData('text/plain'), column.dataset.stage);
});

/* ---------- page ---------- */

function renderKpis(kpis, visits) {
  const set = (key, value, note) => {
    document.querySelector(`[data-kpi="${key}"]`).textContent = value;
    document.querySelector(`[data-kpi-note="${key}"]`).textContent = note;
  };
  set('thisWeek', String(kpis.thisWeek), `of ${plural(visits.length, 'visit')} on the board`);
  set('copilotShare', `${Math.round(kpis.copilotShare * 100)}%`, `${kpis.byCopilot} of ${kpis.filled} answers in drafted checklists`);
  set('openIssues', String(kpis.openIssues), `across ${plural(kpis.needsReview, 'visit')} to review`);
  set('avgMinutes', kpis.avgMinutes === null ? '–' : `${Math.round(kpis.avgMinutes)} min`, `visit end to drafted checklist, ${plural(kpis.timedVisits, 'visit')}`);
}

function render() {
  const visits = allVisits();
  summary = boardSummary(template, visits);
  renderKpis(summary.kpis, visits);

  const shown = summary.cards.filter((card) => matches(card.visit));
  board.replaceChildren(...STAGES.map((stage) => {
    const cards = shown.filter((card) => card.stage === stage.id);
    const column = element('section', `column column-${stage.id}`,
      element('h2', 'column-head', element('span', 'column-dot', ''), stage.name, element('span', 'column-count', String(cards.length))),
      cards.length
        ? element('div', 'column-cards', ...cards.map(visitCard))
        : element('p', 'column-empty', query ? 'No matches' : 'No visits'));
    column.dataset.stage = stage.id;
    column.id = `stage-${stage.id}`;
    column.setAttribute('aria-label', `${stage.name}, ${plural(cards.length, 'visit')}`);
    return column;
  }));
  stageTabs.replaceChildren(...STAGES.map((stage) => {
    const tab = element('a', 'stage-tab', stage.name, element('span', 'column-count', String(shown.filter((card) => card.stage === stage.id).length)));
    tab.href = `#stage-${stage.id}`;
    tab.dataset.stage = stage.id;
    return tab;
  }));
  updateStageTabs();
  empty.hidden = Boolean(shown.length);
  empty.textContent = shown.length ? '' : `No visit matches “${search.value.trim()}”. Search by homeowner name or address.`;
  board.setAttribute('aria-busy', 'false');
}

// On narrow screens the columns scroll sideways; the tabs show which one is in view.
function updateStageTabs() {
  const columns = [...board.querySelectorAll('.column')];
  const left = board.getBoundingClientRect().left;
  let current = columns[0];
  for (const column of columns) if (column.getBoundingClientRect().left - left < column.offsetWidth / 2) current = column;
  for (const tab of stageTabs.querySelectorAll('.stage-tab')) {
    if (tab.dataset.stage === current?.dataset.stage) tab.setAttribute('aria-current', 'true');
    else tab.removeAttribute('aria-current');
  }
}
board.addEventListener('scroll', () => requestAnimationFrame(updateStageTabs), { passive: true });
stageTabs.addEventListener('click', (event) => {
  const tab = event.target.closest('.stage-tab');
  if (!tab) return;
  event.preventDefault();
  const column = document.getElementById(tab.hash.slice(1));
  const smooth = !window.matchMedia('(prefers-reduced-motion: reduce)').matches;
  board.scrollTo({ left: board.scrollLeft + column.getBoundingClientRect().left - board.getBoundingClientRect().left - 16, behavior: smooth ? 'smooth' : 'auto' });
});

search.addEventListener('input', () => {
  query = fold(search.value.trim());
  render();
});

/* ---------- new visit ---------- */

let photos = [];

// Downscaled so a handful of photos fits in this tab's storage.
function downscale(file, size = 960) {
  return new Promise((resolve, reject) => {
    const url = URL.createObjectURL(file);
    const img = new Image();
    img.onload = () => {
      const scale = Math.min(1, size / Math.max(img.width, img.height));
      const canvas = document.createElement('canvas');
      canvas.width = Math.round(img.width * scale);
      canvas.height = Math.round(img.height * scale);
      canvas.getContext('2d').drawImage(img, 0, 0, canvas.width, canvas.height);
      URL.revokeObjectURL(url);
      resolve({ src: canvas.toDataURL('image/jpeg', 0.78), alt: file.name.replace(/\.[^.]+$/, '') });
    };
    img.onerror = () => {
      URL.revokeObjectURL(url);
      reject(new Error(`${file.name} could not be read as an image.`));
    };
    img.src = url;
  });
}

async function addPhotos(files) {
  const images = [...files].filter((file) => file.type.startsWith('image/'));
  if (!images.length) return;
  try {
    photos.push(...await Promise.all(images.map((file) => downscale(file))));
  } catch (error) {
    formError.textContent = error.message;
    formError.hidden = false;
  }
  renderThumbs();
}

function renderThumbs() {
  thumbs.replaceChildren(...photos.map((photo, index) => {
    const img = element('img');
    img.src = photo.src;
    img.alt = photo.alt;
    const remove = element('button', 'thumb-remove', '×');
    remove.type = 'button';
    remove.setAttribute('aria-label', `Remove ${photo.alt}`);
    remove.addEventListener('click', () => {
      photos.splice(index, 1);
      renderThumbs();
    });
    return element('li', '', img, remove);
  }));
}

function openNewVisit() {
  form.reset();
  photos = [];
  thumbs.replaceChildren();
  formError.hidden = true;
  dialog.showModal();
  form.elements.name.focus();
}

document.querySelector('.new-visit').addEventListener('click', openNewVisit);
for (const close of dialog.querySelectorAll('[data-close]')) close.addEventListener('click', () => dialog.close());
dialog.addEventListener('click', (event) => {
  if (event.target === dialog) dialog.close();
});
photoInput.addEventListener('change', () => addPhotos(photoInput.files));
for (const type of ['dragenter', 'dragover']) {
  dropzone.addEventListener(type, (event) => {
    event.preventDefault();
    dropzone.classList.add('is-over');
  });
}
dropzone.addEventListener('dragleave', (event) => {
  if (!dropzone.contains(event.relatedTarget)) dropzone.classList.remove('is-over');
});
dropzone.addEventListener('drop', (event) => {
  event.preventDefault();
  dropzone.classList.remove('is-over');
  addPhotos(event.dataTransfer.files);
});

form.addEventListener('submit', (event) => {
  event.preventDefault();
  const data = new FormData(form);
  const name = data.get('name').trim();
  const address = data.get('address').trim();
  const transcriptText = data.get('transcript').trim();
  const voice = data.get('voice');
  const problems = [];
  if (!name) problems.push('the homeowner’s name');
  if (!address) problems.push('the address');
  if (!photos.length && !transcriptText && !voice?.size) problems.push('photos, a transcript or a voice note');
  if (problems.length) {
    formError.textContent = `Add ${problems.join(' and ')}.`;
    formError.hidden = false;
    return;
  }
  const now = new Date();
  const visit = {
    id: `new-${now.getTime().toString(36)}`,
    name: /residence$/i.test(name) ? name : `${name} residence`,
    address,
    date: now.toISOString().slice(0, 10),
    visitEnd: now.toISOString(),
    installer: 'You',
    systems: data.getAll('systems').length ? data.getAll('systems') : ['PV'],
    cover: photos[0] ?? null,
    photos,
    transcriptText,
    voiceNote: voice?.size ? voice.name : null,
    source: 'upload',
    pipeline: 'running',
    fields: {},
  };
  // TODO(pipeline): start the run here. Send the photos, transcript and voice note to the
  // pipeline (for example POST /api/visits/<id>/run) and have it post its updates for this
  // visit, so /visits/<id>?live follows this visit only (for example /api/visits/<id>/stream).
  // Until then the live page listens to the one shared stream in UPDATES.md, which
  // `npm run simulate` fills with the Becker run.
  if (!addVisit(visit)) {
    formError.textContent = 'The photos are too large to keep in this tab. Add fewer photos and try again.';
    formError.hidden = false;
    return;
  }
  dialog.close();
  justAdded = visit.id;
  search.value = '';
  query = '';
  render();
  showToast(`${visit.name} added under Processing.`);
  board.querySelector(`[data-id="${CSS.escape(visit.id)}"]`)?.focus();
});

/* ---------- start ---------- */

try {
  const response = await fetch('/data/checklist.json');
  if (!response.ok) throw new Error(`Checklist: ${response.status}`);
  template = await response.json();
  render();
} catch (error) {
  console.error(error);
  board.replaceChildren(element('p', 'load-error', 'The visits could not be loaded. Refresh the page to try again.'));
}
// Coming back from a visit page: show what changed there.
window.addEventListener('pageshow', (event) => {
  if (event.persisted && template) render();
});
