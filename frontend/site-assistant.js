// Completed-note capture and the House page's grounded follow-up list.
import { headlineParts, cleanText } from './text-summary.js';
import { disclosureText, summaryText } from './summary-disclosure.js';

const FORMATS = [['audio/webm;codecs=opus', 'webm'], ['audio/mp4', 'm4a'], ['audio/ogg;codecs=opus', 'ogg']];
const active = (note) => ['queued', 'transcribing', 'analysing'].includes(note.status);

export function recordingFormat(Recorder) {
  return FORMATS.find(([mime]) => Recorder?.isTypeSupported?.(mime))?.[0];
}

export function recordingExtension(mime) {
  return FORMATS.find(([type]) => type.split(';')[0] === mime?.split(';')[0])?.[1];
}

export function startCapture(stream, Recorder, { ready, error }) {
  const release = () => stream.getTracks().forEach((track) => track.stop());
  const mimeType = recordingFormat(Recorder);
  let recorder, discarded = false;
  const chunks = [];
  try {
    recorder = mimeType ? new Recorder(stream, { mimeType }) : new Recorder(stream);
    recorder.ondataavailable = ({ data }) => { if (data.size) chunks.push(data); };
    recorder.onerror = () => { discarded = true; release(); error('Recording stopped unexpectedly. Try again or upload audio.'); };
    recorder.onstop = () => {
      release();
      if (discarded) return;
      const type = recorder.mimeType || chunks[0]?.type || '';
      const suffix = recordingExtension(type);
      if (!suffix || !chunks.length) error('No supported audio was recorded. Try again or upload a file.');
      else ready(new File(chunks, `site-note.${suffix}`, { type }));
    };
    recorder.start(1000);
  } catch (err) {
    release();
    throw err;
  }
  return (discard = false) => {
    discarded ||= discard;
    if (recorder.state !== 'inactive') recorder.stop();
    release();
  };
}

// Preview only. Never call a recognizer that can fall back to a remote speech service.
export function startLocalPreview(Recognition, { language, track, text, unavailable }) {
  if (!Recognition?.available || !track) return null;
  let recognizer;
  try {
    recognizer = new Recognition();
    if (!('processLocally' in recognizer)) return null;
    recognizer.processLocally = true;
    recognizer.continuous = true;
    recognizer.interimResults = true;
    recognizer.lang = language;
    recognizer.onresult = (event) => text(Array.from(event.results, (result) => result[0]?.transcript ?? '').join(' ').trim());
    recognizer.onerror = unavailable;
    recognizer.start(track);
  } catch { return null; }
  return () => {
    recognizer.onresult = recognizer.onerror = null;
    try { recognizer.abort(); } catch { /* already stopped */ }
  };
}

export function assistantActions(filled, entries, selected, later = new Set()) {
  const allowed = new Map(entries.filter((entry) => entry.kind !== 'signature'
    && !['Not applicable', 'Not recorded'].includes(entry.field.status)).map((entry) => [entry.item.id, entry]));
  const rows = [];
  for (const flag of filled?.flags ?? []) {
    const ids = (flag.itemIds ?? []).filter((id) => allowed.has(id));
    if (flag.itemIds?.length && !ids.length) continue;
    rows.push({ key: `flag:${flag.id}`, text: flag.text, action: flag.suggestedAction, ids, flag,
      priority: flag.level === 'high' ? 0 : ids.some((id) => allowed.get(id).component === selected) ? 2 : 4 });
  }
  for (const q of filled?.followUps ?? []) {
    const ids = (q.itemIds ?? []).filter((id) => allowed.has(id));
    if (q.itemIds?.length && !ids.length) continue;
    const key = JSON.stringify([q.audience, q.question, [...ids].sort()]);
    const nearby = ids.filter((id) => allowed.get(id).component === selected);
    const important = nearby.some((id) => allowed.get(id).field.status === 'Conflicting' || allowed.get(id).item.required);
    rows.push({ key, text: q.question, audience: q.audience, ids, priority: important ? 1 : nearby.length ? 2 : 3 });
  }
  const seen = new Set();
  return rows.sort((a, b) => a.priority - b.priority).filter((row) => {
    if (later.has(row.key) || seen.has(row.key)) return false;
    seen.add(row.key);
    return true;
  }).slice(0, 3).map((row) => ({ ...row, labels: row.ids.map((id) => allowed.get(id).short ?? allowed.get(id).label ?? null),
    photo: row.ids.some((id) => allowed.get(id).kind === 'photo') || ['missing_photo', 'poor_photo'].includes(row.flag?.category) }));
}


// Static line icons for the assistant (24px grid, stroked like the page's icon table in app.js).
const ICONS = {
  mic: '<rect x="9" y="3" width="6" height="11" rx="3"/><path d="M5.5 11a6.5 6.5 0 0 0 13 0M12 17.5V21"/>',
  stop: '<rect x="6.5" y="6.5" width="11" height="11" rx="2.2"/>',
  upload: '<path d="M12 20V9m-5 5 5-5 5 5M5 4h14"/>',
  eye: '<path d="M2.5 12S6 5.5 12 5.5 21.5 12 21.5 12 18 18.5 12 18.5 2.5 12 2.5 12Z"/><circle cx="12" cy="12" r="2.8"/>',
  open: '<path d="M14 4h6v6M20 4l-9 9M18 14v5a1 1 0 0 1-1 1H5a1 1 0 0 1-1-1V7a1 1 0 0 1 1-1h5"/>',
  camera: '<path d="M4 8h3.2l1.8-2.6h6l1.8 2.6H20v11H4z"/><circle cx="12" cy="13" r="3.4"/>',
  clock: '<circle cx="12" cy="12" r="8.5"/><path d="M12 7.5V12l3 2"/>',
  alert: '<path d="M12 3.5 2.5 20h19zM12 10v4.5M12 17.2v.3"/>',
  help: '<circle cx="12" cy="12" r="9"/><path d="M9.6 9.3a2.5 2.5 0 1 1 3.6 2.2c-.7.4-1.2 1-1.2 1.8M12 16.8v.3"/>',
  info: '<circle cx="12" cy="12" r="9"/><path d="M12 11v5.5M12 7.7v.3"/>',
  check: '<path d="m5 12.5 4.5 4.5L19 7.5"/>',
  error: '<circle cx="12" cy="12" r="9"/><path d="m9 9 6 6M15 9l-6 6"/>',
  refresh: '<path d="M20 5v5h-5M4 19v-5h5"/><path d="M18.5 10A7 7 0 0 0 6 7.5M5.5 14A7 7 0 0 0 18 16.5"/>',
  download: '<path d="M12 4v11m-5-5 5 5 5-5M5 20h14"/>',
  chevron: '<path d="m6 9 6 6 6-6"/>',
  close: '<path d="m6 6 12 12M18 6 6 18"/>',
  send: '<path d="M4 12 20 4l-5 16-3-7z"/><path d="m12 13 8-9"/>',
  trash: '<path d="M4.5 7h15M9.5 7V4.5h5V7M6.5 7l1 13h9l1-13M10 11v5.5M14 11v5.5"/>',
  redo: '<path d="M3 4v6h6M3 10a9 9 0 1 1 2 8"/>',
  pending: '<path d="M12 3a9 9 0 1 0 9 9"/>',
  assistant: '<path d="m2 10 10-7 10 7M5 12v7m14-7v7M8 16h2l2-3 2 6 2-3"/>',
};

export const assistantIcons = Object.keys(ICONS);

// "Allow up to $0.10 for this note": the opt-in shows the server's per-note cap, whatever its size.
export function spendLabel(cap) {
  return `Allow up to $${Number(cap).toFixed(2)} for this note`;
}

// 6 → "6 s", 75 → "1:15 min".
export function durationLabel(seconds) {
  const s = Math.max(0, Math.round(Number(seconds) || 0));
  return s < 60 ? `${s} s` : `${Math.floor(s / 60)}:${String(s % 60).padStart(2, '0')} min`;
}

// How a review row looks: a flag is a risk at its level (a photo flag gets the camera), a question
// for someone is a question (the camera when it asks for a photo).
export function reviewKind(row) {
  const words = (text) => String(text ?? '').replaceAll('_', ' ');
  if (row.flag) {
    const tone = ['high', 'medium'].includes(row.flag.level) ? row.flag.level : 'low';
    const photo = ['missing_photo', 'poor_photo'].includes(row.flag.category);
    const level = { high: 'High priority', medium: 'Medium priority', low: 'Flag' }[tone];
    const category = words(row.flag.category);
    return { kind: photo ? 'photo' : 'risk', tone, icon: photo ? 'camera' : 'alert',
      label: category ? `${level} · ${category.charAt(0).toUpperCase()}${category.slice(1)}` : level };
  }
  const who = row.audience ? `Ask the ${row.audience}` : 'Follow-up';
  return row.photo ? { kind: 'photo', tone: 'info', icon: 'camera', label: who }
    : { kind: 'question', tone: 'info', icon: 'help', label: who };
}

// The chip on a saved note.
export function noteBadge(status) {
  return {
    applied: { text: 'Analysed', tone: 'done', icon: 'check' },
    not_analysed: { text: 'Not analysed', tone: 'warning', icon: 'alert' },
    failed: { text: 'Failed', tone: 'error', icon: 'error' },
    queued: { text: 'Waiting…', tone: 'busy', icon: 'pending' },
    transcribing: { text: 'Transcribing…', tone: 'busy', icon: 'pending' },
    analysing: { text: 'Analysing…', tone: 'busy', icon: 'pending' },
  }[status] ?? { text: String(status ?? '').replaceAll('_', ' '), tone: 'info', icon: 'info' };
}

// The header chip: "3 to review · 1 note".
export function assistantSummary(review, notes) {
  const parts = [review ? `${review} to review` : 'Nothing to review'];
  if (notes) parts.push(`${notes} ${notes === 1 ? 'note' : 'notes'}`);
  return parts.join(' · ');
}

export function mountAssistant(root, { client, state, submit, refresh, openField, addPhoto, evidence, canAlert, launcher }) {
  const control = (id) => root.querySelector(`[data-assistant="${id}"]`);
  const get = (name) => root.querySelector(`.assistant-${name}`);
  const questions = get('questions').querySelector('.assistant-section-body');
  const saved = get('saved').querySelector('.assistant-section-body');
  const Recognition = globalThis.SpeechRecognition ?? globalThis.webkitSpeechRecognition;
  const language = navigator.language || 'en-US';
  let stopPreview, stopping = false, sendOnStop = false;
  let localAvailability;
  const live = document.querySelector('#voice-note-caption');
  const alerts = control('alerts');
  try { alerts.checked = localStorage.getItem('visitlens-assistant-alerts') === '1'; } catch { /* optional preference */ }
  const later = new Set();
  const announced = new Set();
  let draft, stop, timer, asking = false, working = false, hint = '';
  let visitId, lastQuestions, pendingAlert, reviewCount = 0, noteCount = 0, isOpen = false;
  let request = 0, notesRequest = 0;
  const make = (tag, text, className) => {
    const node = Object.assign(document.createElement(tag), { textContent: text ?? '' });
    if (className) node.className = className;
    return node;
  };
  const icon = (name) => {
    const node = make('span', '', 'icon');
    node.setAttribute('aria-hidden', 'true');
    node.innerHTML = `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round">${ICONS[name]}</svg>`;
    return node;
  };
  // A small round icon button; the label is its accessible name and its tooltip.
  const iconButton = (name, label, action, className = '') => {
    const b = make('button', '', `assistant-icon-button ${className}`.trim());
    b.type = 'button';
    b.title = label;
    b.setAttribute('aria-label', label);
    b.append(icon(name));
    b.addEventListener('click', action);
    return b;
  };
  const textButton = (name, text, action, className = 'assistant-small-button') => {
    const b = make('button', '', className);
    b.type = 'button';
    b.append(icon(name), make('span', text));
    b.addEventListener('click', action);
    return b;
  };
  for (const node of root.querySelectorAll('[data-aicon]')) node.replaceWith(icon(node.dataset.aicon));
  if (launcher) for (const node of launcher.querySelectorAll('[data-aicon]')) node.replaceWith(icon(node.dataset.aicon));

  // The status line: one notice with an icon and a tone (info, success, warning, error).
  const say = (text, tone = 'info') => {
    const box = get('status');
    if (!text) { box.replaceChildren(); return; }
    const notice = make('div', '', `assistant-notice assistant-notice-${tone}`);
    notice.append(icon({ info: 'info', success: 'check', warning: 'alert', error: 'error', busy: 'pending' }[tone] ?? 'info'),
      make('span', text, 'assistant-notice-text'));
    box.replaceChildren(notice);
  };
  const limit = () => state().limits?.maxSeconds ?? 120;
  // The server's note allowance: null = no limit (the default), 0 = cached answers only, else a cap in USD.
  const noteCap = () => { const cap = state().limits?.maxUsd; return cap === null ? null : (cap ?? 0); };

  function open({ focus } = {}) {
    if (root.hidden) return false;
    isOpen = true;
    localAvailability ??= Recognition?.available?.({ langs: [language], processLocally: true, quality: 'dictation' }).catch(() => 'unavailable');
    sync();
    (focus ? control(focus) : root.querySelector('.assistant-title'))?.focus({ preventScroll: true });
    return true;
  }

  function close({ restore = true } = {}) {
    if (!isOpen) return;
    const inside = root.contains(document.activeElement);
    isOpen = false;
    live.hidden = true;
    if (asking) { request++; asking = false; }
    if (stop) stopCapture(true);
    sync();
    if (restore && inside && launcher && !launcher.hidden) launcher.focus({ preventScroll: true });
  }

  function sync() {
    root.dataset.recording = String(Boolean(stop));
    root.dataset.open = String(isOpen);
    const disabled = Boolean(asking || working || stop || stopping);
    control('record').hidden = Boolean(draft || stop);
    control('stop').hidden = !stop;
    control('record').disabled = disabled;
    for (const key of ['send', 'discard', 'rerecord']) control(key).disabled = disabled;
    control('rerecord').disabled ||= control('record').disabled;
    get('draft').hidden = !draft;
    get('timer').hidden = !stop;
    get('context').hidden = !hint;
    get('context').querySelector('span:last-child').textContent = hint ? `${hint} Repeat the subject, value and unit in your note.` : '';
    control('stop').setAttribute('aria-label', noteCap() !== 0 ? 'Stop & send' : 'Stop & save');
    get('summary').textContent = assistantSummary(reviewCount, noteCount);
    get('questions').querySelector('.assistant-count').textContent = reviewCount ? String(reviewCount) : '';
    get('saved').querySelector('.assistant-count').textContent = noteCount ? String(noteCount) : '';
    if (alerts.checked && pendingAlert && !disabled && !draft && canAlert()) {
      get('alert').querySelector('p').textContent = pendingAlert;
      pendingAlert = null;
      get('alert').hidden = false;
    }
    if (launcher) {
      launcher.hidden = root.hidden;
      launcher.setAttribute('aria-expanded', String(isOpen));
      launcher.dataset.recording = String(Boolean(stop));
      launcher.dataset.alert = String(!get('alert').hidden);
      const badge = launcher.querySelector('.assistant-fab-badge');
      badge.textContent = String(reviewCount);
      badge.hidden = !reviewCount;
      launcher.setAttribute('aria-label', `Site Assistant${stop ? ', recording' : ''}, ${assistantSummary(reviewCount, noteCount)}`);
    }
  }

  function clearDraft() {
    draft = null;
  }

  function receive(file, sendNow = true) {
    clearDraft();
    if (file.size > (state().limits?.maxBytes ?? 10_000_000)) say('That audio file is too large. Choose a shorter recording.', 'error');
    else {
      draft = file;
      if (sendNow) { void send(); return; }
      say('Recording stopped. Send or discard the note.');
    }
    sync();
  }

  function stopCapture(discard = false) {
    clearInterval(timer);
    const finish = stop;
    stop = null;
    stopping = Boolean(finish && !discard);
    if (discard) sendOnStop = false;
    stopPreview?.();
    stopPreview = null;
    finish?.(discard);
    sync();
  }

  async function record() {
    if (asking || working || stop || stopping) return;
    if (!navigator.mediaDevices?.getUserMedia || !globalThis.MediaRecorder) {
      control('file').click();
      return;
    }
    asking = true;
    sendOnStop = false;
    live.hidden = true;
    live.textContent = '';
    get('alert').hidden = true;
    const current = ++request;
    say('Allow microphone access to record.');
    sync();
    try {
      const stream = await navigator.mediaDevices.getUserMedia({ audio: true, video: false });
      if (current !== request) { stream.getTracks().forEach((track) => track.stop()); return; }
      stop = startCapture(stream, globalThis.MediaRecorder, {
        ready: (file) => {
          if (current !== request) return;
          const sendNow = sendOnStop;
          sendOnStop = false;
          stopCapture();
          receive(file, sendNow);
          if (!sendNow && isOpen && draft) control('send').focus();
        },
        error: (text) => { if (current === request) { stopCapture(true); say(text, 'error'); } },
      });
      void localAvailability?.then((value) => {
        if (value !== 'available' || request !== current || !stop) return;
        stopPreview = startLocalPreview(Recognition, { language, track: stream.getAudioTracks()[0],
          text: (text) => { live.textContent = text; live.hidden = !text; }, unavailable: () => {} });
      });
      const start = performance.now();
      get('timer').textContent = '0:00';
      say('Recording. Stop to send the note.');
      timer = setInterval(() => {
        const seconds = Math.floor((performance.now() - start) / 1000);
        get('timer').textContent = `${Math.floor(seconds / 60)}:${String(seconds % 60).padStart(2, '0')}`;
        // Leave headroom for encoder padding and stop-event latency; the server checks decoded length.
        if (performance.now() - start >= Math.max(0.5, limit() - 1) * 1000) stopCapture();
      }, 250);
    } catch {
      if (current === request) say('Microphone permission is unavailable. You can still edit checklist fields.', 'warning');
    } finally {
      if (current === request) { asking = false; sync(); if (stop) control('stop').focus(); }
    }
  }

  async function send({ noteId = null, file = draft } = {}) {
    if (working || asking || stop || stopping || (!file && !noteId) || !state().id) return;
    const id = state().id;
    const maxUsd = noteCap();
    working = true;
    say('Sending note…', 'busy');
    get('alert').hidden = true;
    sync();
    try {
      const note = await submit(id, { noteId, file, maxUsd }, update);
      if (!note || state().id !== id) return;
      if (file && !noteId) clearDraft();
      hint = '';
      const count = note.delta?.changedItemIds?.length ?? 0;
      if (note.status === 'applied') {
        const transcript = (state().transcripts ?? []).find((item) => item.file === note.file)?.text;
        if (transcript) { live.textContent = transcript; live.hidden = !isOpen; }
        say(count ? `${count} checklist ${count === 1 ? 'field updated' : 'fields updated'}.`
          : 'Note saved. No matching checklist field changed.', 'success');
        for (const itemId of note.delta?.changedItemIds ?? []) {
          get('status').querySelector('.assistant-notice')?.append(textButton('open', 'Review changed field', () => openField(itemId)));
          break;
        }
      } else say(`Saved, not analysed. ${note.reason ?? 'Retry the note from Saved notes.'}`, 'warning');
      await loadNotes();
    } catch (error) {
      if (state().id === id) say(error.message || 'Could not send this note. Check Saved notes or retry.', 'error');
    } finally { working = false; sync(); }
  }

  function update(note) {
    if (note.visitId !== state().id || !active(note)) return;
    say({ queued: 'Note saved; waiting to process.', transcribing: 'Transcribing the note…',
      analysing: 'Checking the transcript for evidence…' }[note.status], 'busy');
  }

  function noteRow(id, note) {
    const row = make('li', '', 'assistant-note');
    const badge = noteBadge(note.status);
    const chip = make('span', '', `assistant-chip assistant-chip-${badge.tone}`);
    chip.append(icon(badge.icon), make('span', badge.text));
    const when = new Date(note.createdAt);
    const time = make('time', when.toLocaleString(undefined, { day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit' }));
    if (!Number.isNaN(when.getTime())) time.dateTime = when.toISOString();
    const meta = make('p', '', 'assistant-note-meta');
    meta.append(time, make('span', ` · ${durationLabel(note.durationS)}`));
    const head = make('div', '', 'assistant-note-head');
    const mark = make('span', '', 'assistant-note-icon');
    mark.append(icon('mic'));
    head.append(mark, meta, chip);
    row.append(head);
    if (note.reason) row.append(summaryText(note.reason, { className: 'assistant-note-reason', key: `note-reason:${note.noteId}` }));
    const actions = make('div', '', 'assistant-note-actions');
    if (['failed', 'not_analysed'].includes(note.status)) {
      actions.append(textButton('redo', 'Retry analysis', () => send({ noteId: note.noteId, file: null })));
    }
    if (note.hasTranscript) actions.append(textButton('open', 'View transcript', async () => {
      try {
        const transcript = await client.voiceNoteTranscript(id, note.noteId);
        if (state().id !== id) return;
        live.textContent = (transcript.segments ?? []).map((segment) => segment.text).join(' ');
        live.hidden = !isOpen || !live.textContent;
      } catch { if (state().id === id) say('Could not load the transcript.', 'error'); }
    }));
    const download = make('a', '', 'assistant-icon-button');
    download.href = client.voiceNoteAudio(id, note.noteId);
    download.title = 'Download audio';
    download.setAttribute('aria-label', `Download audio of the note from ${time.textContent}`);
    download.append(icon('download'));
    actions.append(download);
    row.append(actions);
    return row;
  }

  async function loadNotes({ resume = false, manual = false } = {}) {
    const id = state().id;
    if (!id) return;
    const current = ++notesRequest;
    try {
      const notes = await client.voiceNotes(id);
      if (id !== state().id || current !== notesRequest) return;
      const list = make('ul', '', 'assistant-notes');
      for (const note of notes) list.append(noteRow(id, note));
      noteCount = notes.length;
      saved.replaceChildren(notes.length ? list : make('p', 'No notes yet. Recorded notes are kept here.', 'assistant-empty'));
      sync();
      if (resume && !working && !stop && !asking && !draft) {
        const pending = notes.find(active);
        if (pending) {
          working = true;
          sync();
          try {
            const finished = await client.waitForVoiceNote(id, pending, update);
            if (id === state().id && finished.status === 'applied') await refresh(id, finished);
            if (id === state().id) {
              if (finished.status === 'applied') say('Saved note analysed.', 'success');
              else say(`Saved, not analysed. ${finished.reason ?? ''}`, 'warning');
            }
          } finally { working = false; sync(); }
          if (id === state().id) await loadNotes();
        } else if (manual && notes.some((note) => note.status === 'applied')) await refresh(id);
      }
    } catch { if (id === state().id) saved.replaceChildren(make('p', 'Could not load saved notes. Try Refresh.', 'assistant-empty')); }
  }

  // One compact card per review row: icon by kind, headline, next step, and an icon toolbar.
  function reviewCard(row) {
    const look = reviewKind(row);
    const card = make('li', '', `assistant-item assistant-item-${look.kind} assistant-tone-${look.tone}`);
    const mark = make('span', '', 'assistant-item-icon');
    mark.append(icon(look.icon));
    const text = make('div', '', 'assistant-item-text');
    // Summary first: the headline on up to 2 lines; the rest and the next step open on "More".
    const { headline, details } = headlineParts(row.text, row.action);
    text.append(make('p', look.label, 'assistant-item-label'),
      disclosureText({ lead: headline || row.text, details, leadClass: 'assistant-item-title', className: 'assistant-item-more',
        key: `assistant:${row.key}`, inline: false, label: 'details' }));
    const tools = make('div', '', 'assistant-tools');
    tools.setAttribute('role', 'group');
    tools.setAttribute('aria-label', 'Actions');
    if (row.flag?.evidence?.length) tools.append(iconButton('eye', 'Show evidence', () => evidence(row.flag)));
    if (row.ids.length === 1) {
      tools.append(iconButton('open', row.labels?.[0] ? `Open field: ${row.labels[0]}` : 'Open field', () => openField(row.ids[0])));
    } else if (row.ids.length > 1) {
      const set = make('span', '', 'assistant-open-set');
      set.setAttribute('role', 'group');
      set.setAttribute('aria-label', `Open one of ${row.ids.length} fields`);
      set.append(icon('open'));
      row.ids.forEach((id, index) => {
        const label = `Open field ${index + 1} of ${row.ids.length}${row.labels?.[index] ? `: ${row.labels[index]}` : ''}`;
        const b = make('button', String(index + 1), 'assistant-open-number');
        b.type = 'button';
        b.title = label;
        b.setAttribute('aria-label', label);
        b.addEventListener('click', () => openField(id));
        set.append(b);
      });
      tools.append(set);
    }
    if (row.photo) tools.append(iconButton('camera', 'Add photo', () => addPhoto('photos')));
    else if (row.audience === 'consultant') tools.append(iconButton('mic', 'Record answer', () => {
      hint = row.text; sync();
      if (draft) control('send').focus();
      else void record();
    }));
    tools.append(iconButton('clock', 'Later (hide for now)', () => {
      later.add(row.key); render(); get('questions').querySelector('summary').focus();
    }, 'assistant-later'));
    card.append(mark, text, tools);
    return card;
  }

  function render() {
    const current = state();
    root.hidden = !current.id || !current.filled;
    if (root.hidden) { isOpen = false; if (launcher) launcher.hidden = true; return; }
    if (visitId !== current.id) {
      notesRequest++;
      if (visitId) { request++; asking = false; stopCapture(true); clearDraft(); }
      visitId = current.id;
      announced.clear();
      later.clear();
      pendingAlert = null;
      noteCount = 0;
      get('alert').hidden = true;
      hint = '';
      say('');
      if (!navigator.mediaDevices?.getUserMedia || !globalThis.MediaRecorder) say('Microphone unavailable. You can upload an audio file.', 'warning');
      lastQuestions = null;
      for (const flag of current.filled.flags ?? []) announced.add(flag.id);
      void loadNotes({ resume: true });
    } else {
      const added = (current.filled.flags ?? []).filter((flag) => !announced.has(flag.id) && flag.level === 'high');
      if (added.length) pendingAlert = added.length === 1 ? cleanText(added[0].text) : `${added.length} new high-priority flags.`;
      for (const flag of current.filled.flags ?? []) announced.add(flag.id);
    }
    const rows = assistantActions(current.filled, current.entries, current.selected, later);
    reviewCount = rows.length;
    const signature = JSON.stringify(rows);
    if (signature !== lastQuestions) {
      lastQuestions = signature;
      const list = make('ul', '', 'assistant-review');
      for (const row of rows) list.append(reviewCard(row));
      questions.replaceChildren(rows.length ? list : make('p', 'No new actions to show here.', 'assistant-empty'));
    }
    sync();
  }

  control('record').addEventListener('click', record);
  alerts.addEventListener('change', () => {
    try { localStorage.setItem('visitlens-assistant-alerts', alerts.checked ? '1' : '0'); } catch { /* tab only */ }
    if (!alerts.checked) { pendingAlert = null; get('alert').hidden = true; }
    sync();
  });
  control('stop').addEventListener('click', () => { if (stop) { sendOnStop = true; stopCapture(); } });
  control('file').addEventListener('change', () => {
    const file = control('file').files[0];
    control('file').value = '';
    if (file) receive(file);
  });
  control('discard').addEventListener('click', () => { clearDraft(); hint = ''; say('Note discarded.'); sync(); control('record').focus(); });
  control('rerecord').addEventListener('click', () => { clearDraft(); void record(); });
  control('send').addEventListener('click', () => send());
  // A photo while recording: the camera opens over the assistant and the recording keeps running.
  control('photo').addEventListener('click', () => {
    if (addPhoto('camera') === false) say('Wait until the visit has finished updating, then take the photo.', 'warning');
  });
  control('refresh').addEventListener('click', () => loadNotes({ resume: true, manual: true }));
  control('close-alert').addEventListener('click', () => { get('alert').hidden = true; sync(); get('questions').querySelector('summary').focus(); });
  control('close').addEventListener('click', () => close());
  root.addEventListener('keydown', (event) => {
    if (event.key === 'Escape' && isOpen && !event.defaultPrevented) { event.preventDefault(); close(); }
  });
  launcher?.addEventListener('click', () => {
    if (isOpen) close();
    else if (open() && !draft && !working && !stopping) void record();
  });
  window.addEventListener('pagehide', () => { request++; asking = false; stopCapture(true); clearDraft(); sync(); });
  return { render, open, close };
}
