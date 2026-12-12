// Completed-note capture and the House page's grounded follow-up list.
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
  }).slice(0, 3).map((row) => ({ ...row, photo: row.ids.some((id) => allowed.get(id).kind === 'photo')
    || ['missing_photo', 'poor_photo'].includes(row.flag?.category) }));
}

export function mountAssistant(root, { client, state, submit, refresh, openField, addPhoto, evidence, canAlert }) {
  const control = (id) => root.querySelector(`[data-assistant="${id}"]`);
  const get = (name) => root.querySelector(`.assistant-${name}`);
  const questions = get('questions').querySelector('div');
  const saved = get('saved').querySelector('div');
  const preview = get('draft').querySelector('audio');
  const budget = get('budget').querySelector('input');
  const later = new Set();
  const announced = new Set();
  let draft, url, stop, timer, asking = false, working = false, hint = '';
  let visitId, lastQuestions, pendingAlert;
  let request = 0, notesRequest = 0;
  const say = (text) => { get('status').textContent = text; };
  const make = (tag, text) => Object.assign(document.createElement(tag), { textContent: text });
  const button = (text, action) => {
    const b = make('button', text);
    b.className = 'button button-quiet';
    b.type = 'button';
    b.addEventListener('click', action);
    return b;
  };
  const limit = () => state().limits?.maxSeconds ?? 120;
  const selectedSpend = () => {
    const amount = budget.checked ? (state().limits?.maxUsd ?? 0) : 0;
    budget.checked = false;
    return amount;
  };

  function sync() {
    root.dataset.recording = String(Boolean(stop));
    const disabled = Boolean(asking || working || stop);
    control('record').hidden = Boolean(draft || stop);
    control('stop').hidden = !stop;
    control('record').disabled = disabled || !navigator.mediaDevices?.getUserMedia || !globalThis.MediaRecorder;
    control('upload').disabled = disabled || Boolean(draft);
    for (const key of ['send', 'discard', 'rerecord']) control(key).disabled = disabled;
    control('rerecord').disabled ||= control('record').disabled;
    get('draft').hidden = !draft;
    get('timer').hidden = !stop;
    get('context').hidden = !hint;
    get('context').textContent = hint ? `${hint} Repeat the subject, value and unit in your note.` : '';
    const cap = state().limits?.maxUsd ?? 0;
    get('budget').hidden = cap <= 0;
    get('budget').querySelector('span').textContent = `Allow up to $${cap.toFixed(2)} for the next send or retry`;
    if (pendingAlert && !disabled && !draft && canAlert()) {
      get('alert').querySelector('p').textContent = pendingAlert;
      pendingAlert = null;
      get('alert').hidden = false;
    }
  }

  function clearDraft() {
    if (url) URL.revokeObjectURL(url);
    preview.removeAttribute('src');
    url = null;
    draft = null;
  }

  function receive(file) {
    clearDraft();
    if (file.size > (state().limits?.maxBytes ?? 10_000_000)) say('That audio file is too large. Choose a shorter recording.');
    else {
      draft = file;
      url = URL.createObjectURL(file);
      preview.src = url;
      say('Ready to preview. Send when you are happy with the recording.');
    }
    sync();
  }

  function stopCapture(discard = false) {
    clearInterval(timer);
    const finish = stop;
    stop = null;
    finish?.(discard);
    sync();
  }

  async function record() {
    if (asking || working || stop) return;
    if (!navigator.mediaDevices?.getUserMedia || !globalThis.MediaRecorder) {
      say('Microphone recording is unavailable here. Use Upload audio or edit the field.');
      return;
    }
    asking = true;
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
          stopCapture();
          receive(file);
          control('send').focus();
        },
        error: (text) => { if (current === request) { stopCapture(true); say(text); } },
      });
      const start = performance.now();
      get('timer').textContent = '● 0:00';
      say('Recording. Stop to preview before sending.');
      timer = setInterval(() => {
        const seconds = Math.floor((performance.now() - start) / 1000);
        get('timer').textContent = `● ${Math.floor(seconds / 60)}:${String(seconds % 60).padStart(2, '0')}`;
        // Leave headroom for encoder padding and stop-event latency; the server checks decoded length.
        if (performance.now() - start >= Math.max(0.5, limit() - 1) * 1000) stopCapture();
      }, 250);
    } catch {
      if (current === request) say('Microphone unavailable or permission denied. Upload audio or edit the field.');
    } finally {
      if (current === request) { asking = false; sync(); if (stop) control('stop').focus(); }
    }
  }

  async function send({ noteId = null, file = draft } = {}) {
    if (working || (!file && !noteId) || !state().id) return;
    const id = state().id;
    const maxUsd = selectedSpend();
    working = true;
    get('alert').hidden = true;
    sync();
    try {
      const note = await submit(id, { noteId, file, maxUsd }, update);
      if (!note || state().id !== id) return;
      if (file && !noteId) clearDraft();
      hint = '';
      const count = note.delta?.changedItemIds?.length ?? 0;
      if (note.status === 'applied') {
        say(count ? `${count} checklist ${count === 1 ? 'field changed' : 'fields changed'}. Review the evidence below.`
          : 'Note analysed. No checklist values needed to change.');
        for (const itemId of note.delta?.changedItemIds ?? []) {
          get('status').append(' ', button('Review changed field', () => openField(itemId)));
          break;
        }
      } else say(`Saved, not analysed. ${note.reason ?? 'Retry the note from Saved notes.'}`);
      await loadNotes();
    } catch (error) {
      if (state().id === id) say(error.message || 'Could not send this note. Check Saved notes or retry.');
    } finally { working = false; sync(); }
  }

  function update(note) {
    if (note.visitId !== state().id || !active(note)) return;
    say({ queued: 'Note saved; waiting to process.', transcribing: 'Transcribing the note…',
      analysing: 'Checking the transcript for evidence…' }[note.status]);
  }

  async function loadNotes({ resume = false, manual = false } = {}) {
    const id = state().id;
    if (!id) return;
    const current = ++notesRequest;
    try {
      const notes = await client.voiceNotes(id);
      if (id !== state().id || current !== notesRequest) return;
      const list = document.createElement('ul');
      for (const note of notes) {
        const row = make('li', `${new Date(note.createdAt).toLocaleString()} · ${Math.round(note.durationS)} s · ${note.status.replace('_', ' ')}`);
        if (note.reason) row.append(make('p', note.reason));
        if (['failed', 'not_analysed'].includes(note.status)) row.append(button('Retry analysis', () => send({ noteId: note.noteId, file: null })));
        const download = make('a', 'Download audio');
        download.href = client.voiceNoteAudio(id, note.noteId);
        row.append(' ', download);
        list.append(row);
      }
      saved.replaceChildren(notes.length ? list : make('p', 'No notes yet.'));
      if (resume && !working && !stop && !asking && !draft) {
        const pending = notes.find(active);
        if (pending) {
          working = true;
          sync();
          try {
            const finished = await client.waitForVoiceNote(id, pending, update);
            if (id === state().id && finished.status === 'applied') await refresh(id, finished);
            if (id === state().id) say(finished.status === 'applied' ? 'Saved note analysed.' : `Saved, not analysed. ${finished.reason ?? ''}`);
          } finally { working = false; sync(); }
          if (id === state().id) await loadNotes();
        } else if (manual && notes.some((note) => note.status === 'applied')) await refresh(id);
      }
    } catch { if (id === state().id) saved.replaceChildren(make('p', 'Could not load saved notes. Try Refresh.')); }
  }

  function render() {
    const current = state();
    root.hidden = !current.id || !current.filled;
    if (root.hidden) return;
    if (visitId !== current.id) {
      notesRequest++;
      if (visitId) { request++; asking = false; stopCapture(true); clearDraft(); budget.checked = false; }
      visitId = current.id;
      announced.clear();
      later.clear();
      pendingAlert = null;
      get('alert').hidden = true;
      hint = '';
      say('');
      if (!navigator.mediaDevices?.getUserMedia || !globalThis.MediaRecorder) say('Microphone unavailable. You can upload an audio file.');
      lastQuestions = null;
      for (const flag of current.filled.flags ?? []) announced.add(flag.id);
      void loadNotes({ resume: true });
    } else {
      const added = (current.filled.flags ?? []).filter((flag) => !announced.has(flag.id) && flag.level === 'high');
      if (added.length) pendingAlert = added.length === 1 ? added[0].text : `${added.length} new high-priority flags.`;
      for (const flag of current.filled.flags ?? []) announced.add(flag.id);
    }
    const rows = assistantActions(current.filled, current.entries, current.selected, later);
    const signature = JSON.stringify(rows);
    if (signature !== lastQuestions) {
      lastQuestions = signature;
      const list = document.createElement('ul');
      for (const row of rows) {
        const line = make('li', row.audience ? `Ask the ${row.audience}: ${row.text}` : row.text);
        if (row.action) line.append(make('p', row.action));
        const actions = document.createElement('div');
        actions.className = 'assistant-controls';
        if (row.flag?.evidence?.length) actions.append(button('Show evidence', () => evidence(row.flag)));
        for (const [index, id] of row.ids.entries()) actions.append(button(row.ids.length > 1 ? `Open field ${index + 1}` : 'Open field', () => openField(id)));
        if (row.photo) actions.append(button('Add photo', addPhoto));
        else if (row.audience === 'consultant') actions.append(button('Record answer', () => {
          hint = row.text; sync();
          if (draft) control('send').focus();
          else void record();
        }));
        actions.append(button('Later', () => { later.add(row.key); render(); get('questions').querySelector('summary').focus(); }));
        line.append(actions);
        list.append(line);
      }
      questions.replaceChildren(rows.length ? list : make('p', 'No new actions to show here.'));
    }
    sync();
  }

  control('record').addEventListener('click', record);
  control('stop').addEventListener('click', () => stopCapture());
  control('upload').addEventListener('click', () => control('file').click());
  control('file').addEventListener('change', () => {
    const file = control('file').files[0];
    control('file').value = '';
    if (file) receive(file);
  });
  control('discard').addEventListener('click', () => { clearDraft(); hint = ''; say('Note discarded.'); sync(); control('upload').focus(); });
  control('rerecord').addEventListener('click', () => { clearDraft(); void record(); });
  control('send').addEventListener('click', () => send());
  control('refresh').addEventListener('click', () => loadNotes({ resume: true, manual: true }));
  control('close-alert').addEventListener('click', () => { get('alert').hidden = true; get('questions').querySelector('summary').focus(); });
  window.addEventListener('pagehide', () => { request++; asking = false; stopCapture(true); clearDraft(); sync(); });
  return { render };
}
