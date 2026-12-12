// The visit list as this browser tab sees it: the visits in visits.js, plus what changed
// here since. Installer edits, "sent to planner" and visits created with "New visit" are kept
// in sessionStorage, so the board and the visit pages show the same state until the tab closes.
//
// TODO(backend): replace sessionStorage with the server once it stores visits.

import { visits as listed } from './visits.js';

const KEY = 'visitlens:v1';

function read() {
  try {
    return JSON.parse(sessionStorage.getItem(KEY)) ?? {};
  } catch {
    return {};
  }
}

function write(state) {
  try {
    sessionStorage.setItem(KEY, JSON.stringify(state));
    return true;
  } catch (error) {
    // Most likely full: uploaded photos are the large part.
    console.warn('Could not keep the change for this tab.', error);
    return false;
  }
}

function update(change) {
  const state = read();
  change(state);
  return write(state);
}

export function allVisits() {
  const state = read();
  const created = (state.created ?? []).filter((visit) => !listed.some((known) => known.id === visit.id));
  return [...created, ...listed].map((visit) => {
    const changes = state.visits?.[visit.id];
    if (!changes) return visit;
    return {
      ...visit,
      ...(changes.fields ? { fields: changes.fields } : {}),
      ...('sentAt' in changes ? { sentAt: changes.sentAt } : {}),
      ...(changes.pipeline ? { pipeline: changes.pipeline, draftedAt: changes.draftedAt } : {}),
      ...(changes.uploads ? { uploads: changes.uploads } : {}),
      ...(changes.apiId ? { apiId: changes.apiId } : {}),
      ...(changes.warnings ? { warnings: changes.warnings } : {}),
    };
  });
}

export const findVisit = (id) => allVisits().find((visit) => visit.id === id);

// The visit page calls this after an installer edit.
export function saveFields(id, fields) {
  return update((state) => {
    state.visits ??= {};
    state.visits[id] = { ...state.visits[id], fields };
  });
}

// A run in progress: the live page keeps what has arrived, and when the draft is done.
export function savePipeline(id, fields, pipeline, draftedAt) {
  return update((state) => {
    state.visits ??= {};
    state.visits[id] = { ...state.visits[id], fields, pipeline, ...(draftedAt ? { draftedAt } : {}) };
  });
}

// The API's current upload notes for a visit (files added later can clear "no photos").
export function saveWarnings(id, warnings) {
  return update((state) => {
    state.visits ??= {};
    state.visits[id] = { ...state.visits[id], warnings };
  });
}

// The copilot API visit behind this page (a fresh id per "Run the copilot"), so a reload shows
// the API's result again. The result itself stays in the API, not here.
export function saveApi(id, { apiId }) {
  return update((state) => {
    state.visits ??= {};
    state.visits[id] = { ...state.visits[id], apiId };
  });
}

// Files added on the visit page: their names, and the note lines added to the transcript, in order,
// so the quotes in the saved fields still point at the right lines after a reload.
export function saveUploads(id, { files, segments, fields }) {
  return update((state) => {
    state.visits ??= {};
    const now = state.visits[id]?.uploads ?? { files: [], segments: [] };
    state.visits[id] = { ...state.visits[id], fields, uploads: { files: [...now.files, ...files], segments: [...now.segments, ...segments] } };
  });
}

// Moving a card between "Ready for planner" and "Sent to planner".
export function setSent(id, sentAt) {
  return update((state) => {
    state.visits ??= {};
    state.visits[id] = { ...state.visits[id], sentAt };
  });
}

export function addVisit(visit) {
  return update((state) => {
    state.created = [visit, ...(state.created ?? [])];
  });
}

export function resetChanges() {
  sessionStorage.removeItem(KEY);
}
