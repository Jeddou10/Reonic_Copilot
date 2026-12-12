// The site visits board: every visit as a card in the column for its stage. Stage, counts
// and key figures are worked out from each visit's checklist state (board-data.js), with the
// same code as the visit pages, so the two always match.

import {
  allVisits, setSent, setReady, backToReview, addVisit, findVisit, savePipeline, removeVisit, restoreVisit, isSample,
} from './visit-store.js';
import { boardSummary } from './board-data.js';
import { STAGES } from './checklist-model.js';
import { visitAreas } from './visit-data.js';
import { renderHouseSnapshot } from './house-model.js';
import { downscale } from './upload-files.js';
import {
  ApiError, apiVisitRecord, checkJsonFile, createClient, freshApiId, hasFiles, newVisitProblems, photoSrcFor, problemList, slugId, visitForm,
} from './api-client.js';
import { fieldsFromRun } from './run-adapter.js';
import { mountEmailInbox } from './email-inbox.js';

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
// The copilot API (through server.mjs): when /api/health answers, "New visit" sends the files to it.
const client = createClient();
let apiUp = false;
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

// `action`: a button in the toast ("Undo"), which stays a little longer.
function showToast(text, action = null) {
  toast.replaceChildren(element('span', '', text));
  if (action) {
    const button = element('button', 'toast-action', action.label);
    button.type = 'button';
    button.addEventListener('click', () => {
      toast.classList.remove('is-shown', 'has-action');
      action.run();
    });
    toast.append(button);
  }
  toast.classList.toggle('has-action', Boolean(action));
  toast.classList.add('is-shown');
  clearTimeout(showToast.timer);
  showToast.timer = setTimeout(() => toast.classList.remove('is-shown', 'has-action'), action ? 7000 : 3600);
}

/* ---------- icons (static SVG paths, built as elements) ---------- */

const ICONS = {
  more: ['M5.5 12h.01M12 12h.01M18.5 12h.01'],
  open: ['M14 5h5v5', 'm19 5-8 8', 'M17 14v5H5V7h5'],
  ready: ['M20 12a8 8 0 1 1-16 0 8 8 0 0 1 16 0z', 'm8.5 12.2 2.4 2.4 4.6-4.9'],
  send: ['M20.5 3.5 3.5 10.6l6.8 2.6 2.6 6.8z', 'm20.5 3.5-10.2 9.7'],
  back: ['M9 14 4 9l5-5', 'M4 9h10.5a5.5 5.5 0 0 1 0 11H11'],
  trash: ['M4 7h16', 'M10 11v6M14 11v6', 'M6 7l1 13h10l1-13', 'M9 7V4h6v3'],
};
const SVG = 'http://www.w3.org/2000/svg';
function icon(name) {
  const svg = document.createElementNS(SVG, 'svg');
  svg.setAttribute('viewBox', '0 0 24 24');
  svg.setAttribute('fill', 'none');
  svg.setAttribute('stroke', 'currentColor');
  svg.setAttribute('stroke-width', name === 'more' ? '3' : '1.8');
  svg.setAttribute('stroke-linecap', 'round');
  svg.setAttribute('stroke-linejoin', 'round');
  for (const d of ICONS[name]) {
    const path = document.createElementNS(SVG, 'path');
    path.setAttribute('d', d);
    svg.append(path);
  }
  const span = element('span', 'icon', svg);
  span.setAttribute('aria-hidden', 'true');
  return span;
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
    bar,
    // Marked ready on the board with issues still open: the card says so.
    card.markedReady ? element('span', 'card-marked', `marked ready · ${card.issues} open`) : null);
}

function visitCard(card) {
  const { visit } = card;
  const link = element('a', 'visit-card');
  // A simulated visit created here opens the live run view; the others (also the ones sent to
  // the copilot API) show their saved state, or wait for the copilot's result.
  link.href = visit.source === 'upload' && !visit.apiId && visit.pipeline !== 'done' ? `/visits/${visit.id}?live` : `/visits/${visit.id}`;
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
      element('span', 'card-title', element('strong', 'card-name', visit.name), visit.recorded && !visit.apiId ? element('span', 'sample-badge', 'Recorded sample') : null),
      element('span', 'card-address', visit.address),
      meta,
      progress(card),
      element('span', 'card-tags', ...visit.systems.map((system) => element('span', 'tag', system)))),
  );
  const status = card.stage === 'processing' ? 'processing' : `${card.filled} of ${card.total} answered, ${plural(card.issues, 'open issue')}${card.markedReady ? ', marked ready for the planner anyway' : ''}`;
  link.setAttribute('aria-label', `${visit.name}, ${visit.address}. Visited ${formatDate(visit.date)} by ${visit.installer}. ${status}. ${visit.systems.join(', ')}.`);

  // Dragging only means something between "Ready for planner" and "Sent to planner".
  link.draggable = true;
  link.addEventListener('dragstart', (event) => {
    event.dataTransfer.setData('text/plain', visit.id);
    event.dataTransfer.effectAllowed = 'move';
    link.classList.add('is-dragging');
  });
  link.addEventListener('dragend', () => link.classList.remove('is-dragging'));

  // The actions menu: a button next to the link (not inside it), over the photo.
  const more = element('button', 'card-more', icon('more'));
  more.type = 'button';
  more.dataset.menuFor = visit.id;
  more.setAttribute('aria-label', `Actions for ${visit.name}`);
  more.setAttribute('aria-haspopup', 'menu');
  more.setAttribute('aria-expanded', 'false');
  more.setAttribute('aria-controls', 'card-menu');
  more.addEventListener('click', (event) => {
    event.preventDefault();
    event.stopPropagation();
    if (menuFor === more) closeMenu();
    else openMenu(more, card);
  });
  more.addEventListener('keydown', (event) => {
    if (!['ArrowDown', 'ArrowUp'].includes(event.key)) return;
    event.preventDefault();
    openMenu(more, card, event.key === 'ArrowUp' ? 'last' : 'first');
  });
  const shell = element('div', 'card-shell', link, more);
  shell.dataset.stage = card.stage;
  return shell;
}

/* ---------- card actions ---------- */

const stageName = (id) => STAGES.find((stage) => stage.id === id)?.name ?? id;
const confirmDialog = document.querySelector('.confirm-dialog');
const confirmForm = confirmDialog.querySelector('form');
const confirmButton = confirmDialog.querySelector('[data-confirm]');
const confirmError = confirmDialog.querySelector('.confirm-error');
const confirmNote = confirmDialog.querySelector('.confirm-note');
let confirming = null;

// A small "are you sure" dialog. With `run`, the dialog stays open while it works and shows its error;
// resolves true when confirmed (and `run` succeeded), false when cancelled.
function confirmAction({ title, text, note = '', confirm, busy = confirm, danger = false, run = null, returnTo = null }) {
  confirmDialog.querySelector('#confirm-title').textContent = title;
  confirmDialog.querySelector('#confirm-text').textContent = text;
  confirmNote.textContent = note;
  confirmNote.hidden = !note;
  confirmError.hidden = true;
  confirmButton.textContent = confirm;
  confirmButton.disabled = false;
  confirmButton.className = `button ${danger ? 'button-danger' : 'button-primary'}`;
  return new Promise((resolve) => {
    let working = false;
    const finish = (ok) => {
      confirming = null;
      if (confirmDialog.open) confirmDialog.close();
      if (!flushRender(returnTo?.dataset.menuFor ?? returnTo?.dataset.id) && returnTo?.isConnected) returnTo.focus();
      resolve(ok);
    };
    confirming = {
      cancel: () => { if (!working) finish(false); },
      async confirm() {
        if (working) return;
        if (!run) return finish(true);
        working = true;
        confirmButton.disabled = true;
        confirmButton.textContent = busy;
        confirmError.hidden = true;
        try {
          await run();
          working = false;
          finish(true);
        } catch (error) {
          working = false;
          confirmButton.disabled = false;
          confirmButton.textContent = confirm;
          confirmError.textContent = error.message;
          confirmError.hidden = false;
        }
      },
    };
    confirmDialog.showModal();
    confirmDialog.querySelector('[data-cancel]').focus();
  });
}
confirmForm.addEventListener('submit', (event) => {
  event.preventDefault();
  confirming?.confirm();
});
confirmDialog.querySelector('[data-cancel]').addEventListener('click', () => confirming?.cancel());
confirmDialog.addEventListener('cancel', (event) => {
  event.preventDefault();
  confirming?.cancel();
});
confirmDialog.addEventListener('click', (event) => {
  if (event.target === confirmDialog) confirming?.cancel();
});

const cardFor = (id) => summary.cards.find((candidate) => candidate.visit.id === id);
const linkFor = (id) => board.querySelector(`.visit-card[data-id="${CSS.escape(id)}"]`);

async function markReady(card, returnTo = null) {
  const { visit } = card;
  if (card.stage === 'processing') {
    showToast(`${visit.name} is still processing.`);
    return;
  }
  if (card.stage !== 'review') return;
  const ok = await confirmAction({
    title: 'Mark ready for the planner?',
    text: `${visit.name} still has ${plural(card.issues, 'open issue')}. Mark it ready for the planner anyway?`,
    note: 'The card keeps showing how many are open. “Move back to review” takes it back.',
    confirm: 'Mark ready',
    returnTo,
  });
  if (!ok) return;
  setReady(visit.id, new Date().toISOString());
  render();
  showToast(`${visit.name} marked ready for the planner, ${plural(card.issues, 'issue')} still open.`);
  linkFor(visit.id)?.focus();
}

function sendToPlanner(card) {
  setSent(card.visit.id, new Date().toISOString());
  render();
  showToast(`${card.visit.name} sent to the planner.`);
}

function backToReady(card) {
  setSent(card.visit.id, null);
  render();
  showToast(`${card.visit.name} moved back to Ready for planner.`);
}

function backToReviewCard(card) {
  backToReview(card.visit.id);
  render();
  const now = cardFor(card.visit.id);
  showToast(`${card.visit.name} moved back to ${stageName(now?.stage ?? 'review')}.`);
}

// What deleting does depends on where the visit comes from: the copilot API (permanent), the
// samples in visits.js (hidden in this tab, with Undo), or a simulated visit made in this tab.
function deleteKind(visit) {
  if (isSample(visit.id)) return 'sample';
  return visit.apiId ? 'api' : 'local';
}

async function deleteVisit(card, returnTo = null) {
  const { visit } = card;
  const kind = deleteKind(visit);
  const next = (() => {
    const shells = [...board.querySelectorAll('.card-shell')];
    const at = shells.findIndex((shell) => shell.querySelector('.visit-card')?.dataset.id === visit.id);
    return (shells[at + 1] ?? shells[at - 1])?.querySelector('.visit-card')?.dataset.id ?? null;
  })();
  const ok = await confirmAction({
    title: `Delete ${visit.name}?`,
    text: {
      api: `This deletes ${visit.name} from the copilot for good: its photos, transcript, voice notes, answers and edits. It cannot be undone.`,
      sample: `${visit.name} is a sample visit. It is removed from the board in this tab only, and comes back when the tab is closed.`,
      local: `${visit.name} was made in this tab only. It is removed with its photos and answers, and cannot be brought back.`,
    }[kind],
    confirm: kind === 'sample' ? 'Remove visit' : 'Delete visit',
    busy: 'Deleting…',
    danger: true,
    returnTo,
    run: kind === 'api' ? async () => {
      try {
        await client.deleteVisit(visit.apiId);
      } catch (error) {
        if (error instanceof ApiError && error.status === 404) return; // already gone from the API
        if (error instanceof ApiError && error.status === 409) throw new Error(`The copilot is still working on ${visit.name}. Delete it when the run is done.`);
        if (error instanceof ApiError && [0, 502].includes(error.status)) throw new Error(`The copilot API could not be reached, so ${visit.name} was not deleted. Start the API and try again.`);
        throw error;
      }
    } : null,
  });
  if (!ok) return;
  removeVisit(visit.id);
  render();
  (next && linkFor(next) ? linkFor(next) : board).focus();
  if (kind === 'sample') {
    showToast(`${visit.name} removed`, {
      label: 'Undo',
      run() {
        restoreVisit(visit.id);
        render();
        linkFor(visit.id)?.focus();
        showToast(`${visit.name} is back.`);
      },
    });
  } else showToast(`${visit.name} deleted.`);
}

/* ---------- the actions menu ---------- */

const menu = element('div', 'card-menu');
menu.id = 'card-menu';
menu.setAttribute('role', 'menu');
menu.hidden = true;
const menuBackdrop = element('div', 'card-menu-backdrop');
menuBackdrop.hidden = true;
document.body.append(menuBackdrop, menu);
const sheetQuery = window.matchMedia('(max-width: 560px)');
let menuFor = null;

function menuItem(name, label, run, { hint = '', disabled = false, danger = false } = {}) {
  const item = element('button', `menu-item${danger ? ' is-danger' : ''}`, icon(name),
    element('span', 'menu-item-text', element('span', 'menu-item-label', label), hint ? element('span', 'menu-item-hint', hint) : null));
  item.type = 'button';
  item.tabIndex = -1;
  item.setAttribute('role', 'menuitem');
  if (disabled) item.setAttribute('aria-disabled', 'true');
  item.addEventListener('click', (event) => {
    event.stopPropagation();
    if (disabled) return;
    const trigger = menuFor;
    closeMenu({ focus: false });
    run(trigger);
  });
  return item;
}

function menuItems(card) {
  const { visit, stage } = card;
  const link = linkFor(visit.id);
  const items = [menuItem('open', 'Open visit', () => location.assign(link?.href ?? `/visits/${visit.id}`))];
  if (stage === 'processing') {
    items.push(menuItem('ready', 'Mark ready for planner', () => {}, { disabled: true, hint: 'Not yet: the copilot is still drafting the checklist.' }));
  }
  if (stage === 'review') {
    items.push(menuItem('ready', 'Mark ready for planner', (trigger) => markReady(card, trigger), { hint: `${plural(card.issues, 'issue')} still open` }));
  }
  if (stage === 'ready') items.push(menuItem('send', 'Send to planner', () => sendToPlanner(card)));
  if (stage === 'sent') items.push(menuItem('back', 'Move back to Ready for planner', () => backToReady(card)));
  if (card.markedReady) items.push(menuItem('back', 'Move back to review', () => backToReviewCard(card), { hint: 'Takes back “marked ready”' }));
  const separator = element('div', 'menu-separator');
  separator.setAttribute('role', 'separator');
  items.push(separator, menuItem('trash', 'Delete visit…', (trigger) => deleteVisit(card, trigger), { danger: true }));
  return items;
}

const menuButtons = () => [...menu.querySelectorAll('[role="menuitem"]')];

function placeMenu() {
  if (!menuFor) return;
  const sheet = sheetQuery.matches;
  menu.classList.toggle('is-sheet', sheet);
  menuBackdrop.hidden = !sheet;
  if (sheet) {
    menu.style.left = menu.style.top = '';
    return;
  }
  const at = menuFor.getBoundingClientRect();
  const { width, height } = menu.getBoundingClientRect();
  const left = Math.min(Math.max(8, at.right - width), window.innerWidth - width - 8);
  const below = at.bottom + 6;
  const top = below + height <= window.innerHeight - 8 ? below : Math.max(8, at.top - height - 6);
  menu.style.left = `${Math.round(left)}px`;
  menu.style.top = `${Math.round(top)}px`;
}

function openMenu(button, card, focusAt = 'first') {
  closeMenu({ focus: false });
  menuFor = button;
  const title = element('p', 'card-menu-title', card.visit.name);
  title.id = 'card-menu-title';
  menu.setAttribute('aria-labelledby', title.id);
  menu.replaceChildren(title, ...menuItems(card));
  menu.hidden = false;
  button.setAttribute('aria-expanded', 'true');
  placeMenu();
  const buttons = menuButtons();
  (focusAt === 'last' ? buttons.at(-1) : buttons[0])?.focus();
}

function closeMenu({ focus = true } = {}) {
  if (!menuFor) return;
  const button = menuFor;
  menuFor = null;
  menu.hidden = true;
  menuBackdrop.hidden = true;
  button.setAttribute('aria-expanded', 'false');
  if (!flushRender(focus ? button.dataset.menuFor : null) && focus && button.isConnected) button.focus();
}

menu.addEventListener('keydown', (event) => {
  const buttons = menuButtons();
  const at = buttons.indexOf(document.activeElement);
  const move = { ArrowDown: at + 1, ArrowUp: at - 1, Home: 0, End: buttons.length - 1 }[event.key];
  if (move !== undefined) {
    event.preventDefault();
    buttons[(move + buttons.length) % buttons.length].focus();
  } else if (event.key === 'Escape') {
    event.preventDefault();
    closeMenu();
  } else if (event.key === 'Tab') {
    event.preventDefault();
    closeMenu();
  }
});
document.addEventListener('pointerdown', (event) => {
  if (menuFor && !menu.contains(event.target) && !menuFor.contains(event.target)) closeMenu({ focus: false });
});
menuBackdrop.addEventListener('click', () => closeMenu());
window.addEventListener('resize', () => closeMenu({ focus: false }));
// The popover sits at a fixed place: scrolling the page or the board closes it (the sheet stays).
window.addEventListener('scroll', (event) => {
  if (menuFor && !sheetQuery.matches && !menu.contains(event.target)) closeMenu({ focus: false });
}, { capture: true, passive: true });

/* ---------- drag and drop ---------- */

// Dropping a card does what the same item of its actions menu does.
function moveCard(id, stage) {
  const card = cardFor(id);
  if (!card || card.stage === stage) return;
  const name = card.visit.name;
  if (card.stage === 'processing') {
    showToast(`${name} is still processing.`);
  } else if (stage === 'sent') {
    if (card.stage === 'ready') sendToPlanner(card);
    else showToast(`Mark ${name} ready for the planner first, then send it.`);
  } else if (stage === 'ready') {
    if (card.stage === 'sent') backToReady(card);
    else markReady(card, linkFor(id));
  } else if (stage === 'review' && card.markedReady) {
    backToReviewCard(card);
  } else {
    showToast('The stage follows the checklist: open issues put a visit under Needs review.');
  }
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
  rerender.pending = false;
  closeMenu({ focus: false });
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

async function addPhotos(files) {
  const images = [...files].filter((file) => file.type.startsWith('image/'));
  if (!images.length) return;
  try {
    // The original file is what the copilot gets; the downscaled copy is the thumbnail (and what a
    // simulated visit keeps in this tab).
    photos.push(...await Promise.all(images.map(async (file) => ({ file, ...await downscale(file) }))));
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

function showFormError(problems, warnings = []) {
  const list = [].concat(problems);
  formError.replaceChildren(...[
    list.length > 1 ? element('p', '', 'The copilot cannot take this visit yet:') : null,
    list.length > 1 ? element('ul', '', ...list.map((problem) => element('li', '', problem))) : element('p', '', list[0] ?? ''),
    warnings.length ? element('p', 'form-warnings', `Also noted: ${warnings.join(' ')}`) : null,
  ].filter(Boolean));
  formError.hidden = false;
}

// With the API the dialog asks for files (transcript JSON, optional checklist); without it, the
// simulated flow with a typed transcript stays as it was.
function setDialogMode() {
  for (const node of dialog.querySelectorAll('.api-only')) node.hidden = !apiUp;
  for (const node of dialog.querySelectorAll('.local-only')) node.hidden = apiUp;
  dialog.querySelector('.new-visit-intro').textContent = apiUp
    ? 'Only the homeowner and the address are needed now. Add what you already have, or nothing: you can add photos, a voice note or the transcript later on the visit page.'
    : 'Add what you collected on site. The copilot drafts the checklist from it, and the visit appears under Processing until the draft is ready.';
  dialog.querySelector('[type="submit"]').textContent = apiUp ? 'Send to the copilot' : 'Start processing';
}

function openNewVisit() {
  form.reset();
  photos = [];
  createdNotRun = null;
  thumbs.replaceChildren();
  formError.hidden = true;
  setDialogMode();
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

const fileOf = (value) => (value instanceof File && value.size ? value : null);
let sending = false;
// A visit the API created whose run did not start: "Send" again only starts its run, so a retry
// never leaves a second visit behind.
let createdNotRun = null;

// "New visit" with the API: create the visit from the original files, start the run, keep a card
// for it and open its page, which waits for the result (as after "Run the copilot").
async function sendToCopilot(data) {
  const submit = dialog.querySelector('[type="submit"]');
  sending = true;
  submit.disabled = true;
  const name = data.get('name').trim();
  const address = data.get('address').trim();
  const transcript = fileOf(data.get('transcriptFile'));
  const checklist = fileOf(data.get('checklistFile'));
  const voiceNotes = [fileOf(data.get('voice'))].filter(Boolean);
  const problems = newVisitProblems({ name, address });
  for (const [file, what] of [[transcript, 'transcript'], [checklist, 'checklist']]) {
    const problem = await checkJsonFile(file, what);
    if (problem) problems.push(problem);
  }
  if (problems.length) {
    showFormError(problems);
    sending = false;
    submit.disabled = false;
    return;
  }
  const now = new Date();
  const displayName = /residence$/i.test(name) ? name : `${name} residence`;
  const meta = {
    name: displayName, address, systems: data.getAll('systems'), installer: 'You',
    date: now.toISOString().slice(0, 10), visitEnd: now.toISOString(),
  };
  submit.textContent = 'Sending…';
  formError.hidden = true;
  try {
    const created = createdNotRun ?? await client.createVisit(visitForm({
      visitId: freshApiId(slugId(name)), meta, photos: photos.map((photo) => photo.file), transcript, checklist, voiceNotes,
    }));
    createdNotRun = created;
    // Without files the visit is only created: its page asks for photos, a voice note or the transcript.
    if (hasFiles({ photos, transcript, voiceNotes })) await client.run(created.visitId);
    createdNotRun = null;
    addVisit(apiVisitRecord(created));
    // The button stays disabled until the visit page has loaded: no second visit from a late click.
    location.assign(`/visits/${created.visitId}`);
  } catch (error) {
    const { problems: list, warnings } = error instanceof ApiError ? problemList(error.status, error.body) : { problems: [error.message], warnings: [] };
    if (createdNotRun) list.push('The visit was saved but its run did not start. Send again to start it.');
    showFormError(list, warnings);
    sending = false;
    submit.disabled = false;
    submit.textContent = 'Send to the copilot';
  }
}

form.addEventListener('submit', (event) => {
  event.preventDefault();
  const data = new FormData(form);
  if (apiUp) {
    if (!sending) sendToCopilot(data);
    return;
  }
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
    cover: photos[0] ? { src: photos[0].src, alt: photos[0].alt } : null,
    photos: photos.map(({ src, alt }) => ({ src, alt })),
    transcriptText,
    voiceNote: voice?.size ? voice.name : null,
    source: 'upload',
    pipeline: 'running',
    fields: {},
  };
  // Without the copilot API: a simulated visit. Its live page listens to the one shared stream
  // in UPDATES.md, which `npm run simulate` fills with the Becker run.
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

/* ---------- visits the copilot API knows ---------- */

// Visits created with "New visit" in another tab (or before a restart): the API lists them, so
// they get a card here, with their answers once the run is done.
async function syncApiVisits() {
  let listed;
  try {
    listed = await client.list();
  } catch {
    return;
  }
  const uploads = listed.filter((summary) => summary.source === 'upload');
  // The cards first (under Processing), then each one's answers as its result arrives.
  let changed = false;
  for (const summary of uploads) {
    if (findVisit(summary.visitId)) continue;
    addVisit(apiVisitRecord(summary));
    changed = true;
  }
  if (changed) rerender();
  changed = false;
  for (const summary of uploads) {
    const id = summary.visitId;
    // After an API restart every visit is listed as "stored": its result comes back from the
    // cache ($0) when asked for, so ask (waitForResult polls through the rebuild).
    if (!findVisit(id) || findVisit(id).pipeline === 'done' || !['done', 'stored'].includes(summary.status)) continue;
    try {
      const [result, checklistJson] = await Promise.all([client.waitForResult(id), client.checklist(id)]);
      savePipeline(id, fieldsFromRun(result.filled, checklistJson, { photoSrc: photoSrcFor(id) }), 'done', summary.finishedAt ?? new Date().toISOString());
      changed = true;
    } catch (error) {
      console.warn(`VisitLens could not load the result of ${id}:`, error.message);
    }
  }
  if (changed) rerender();
}

// A render that keeps an open actions menu or confirmation: a sync arriving then waits for it.
function rerender() {
  if (menuFor || confirmDialog.open) {
    rerender.pending = true;
    return;
  }
  render();
}

// The render that waited, once the menu or the confirmation is closed; focus goes to the same card's
// button (or link) again. False when there was none.
function flushRender(focusId) {
  if (!rerender.pending) return false;
  render();
  if (focusId) (board.querySelector(`.card-more[data-menu-for="${CSS.escape(focusId)}"]`) ?? linkFor(focusId))?.focus();
  return true;
}

/* ---------- start ---------- */

try {
  const health = client.health().then((answer) => Boolean(answer?.ok), () => false);
  const response = await fetch('/data/checklist.json');
  if (!response.ok) throw new Error(`Checklist: ${response.status}`);
  template = await response.json();
  render();
  apiUp = await health;
  // "New visit" opened while the API was still starting: switch it to the API form (unless it is sending).
  if (dialog.open && !sending) setDialogMode();
  if (apiUp) await syncApiVisits();
  // Email intake: register every visit for matching and list unassigned emails (hidden without a mailbox).
  if (apiUp) void mountEmailInbox(document.querySelector('#email-inbox'), allVisits);
} catch (error) {
  console.error(error);
  board.replaceChildren(element('p', 'load-error', 'The visits could not be loaded. Refresh the page to try again.'));
}
// Coming back from a visit page: show what changed there.
window.addEventListener('pageshow', (event) => {
  if (event.persisted && template) render();
});
