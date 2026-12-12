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
  }).slice(0, 3).map((row) => ({ ...row, photo: row.ids.some((id) => allowed.get(id).kind === 'photo')
    || ['missing_photo', 'poor_photo'].includes(row.flag?.category) }));
}

export function mountAssistant(root, { client, state, submit, refresh, openField, addPhoto, evidence, canAlert }) {
  const control = (id) => root.querySelector(`[data-assistant="${id}"]`);
  const get = (name) => root.querySelector(`.assistant-${name}`);
  const questions = get('questions').querySelector('div');
  const saved = get('saved').querySelector('div');
  const panel = get('panel');
  const alerts = control('alerts');
  const Recognition = globalThis.SpeechRecognition ?? globalThis.webkitSpeechRecognition;
  const language = navigator.language || document.documentElement.lang || 'en-US';
  const localOptions = { langs: [language], processLocally: true, quality: 'dictation' };
  let localState, stopPreview, previewText = '', stopping = false, transcriptRequest = 0;
  const later = new Set();
  const announced = new Set();
  let draft, stop, timer, sendOnStop = false, asking = false, working = false, hasSummary = false, hint = '';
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
  const cap = () => state().limits?.maxUsd ?? 0;
  const canRecord = () => Boolean(navigator.mediaDevices?.getUserMedia && globalThis.MediaRecorder);
  const noteMessage = (note) => note.status === 'failed'
    ? `Note saved. ${note.reason ?? 'Analysis failed; retry from Saved notes.'}`
    : `Note saved; checklist unchanged. ${state().limits?.analysisUnavailable ?? note.reason ?? 'Retry from Saved notes.'}`;

  function preference(load) {
    try {
      if (load) alerts.checked = localStorage.getItem('visitlens-assistant-alerts') === '1';
      else localStorage.setItem('visitlens-assistant-alerts', alerts.checked ? '1' : '0');
    } catch { /* preferences still work in this tab */ }
  }
  preference(true);

  async function checkLocalPreview() {
    if (!Recognition?.available || localState === 'available') return;
    try { localState = await Recognition.available(localOptions); } catch { localState = 'unavailable'; }
    sync();
  }

  function openPanel(open, { start = false } = {}) {
    if (!open && asking) { request++; asking = false; }
    if (!open && stop) stopCapture(true); // Only the Stop & send action submits a recording.
    panel.hidden = !open;
    control('toggle').setAttribute('aria-expanded', String(open));
    if (open) {
      get('alert').hidden = true;
      void checkLocalPreview();
      if (start && canRecord()) void record();
      else if (start) control('record').focus();
      else control('close').focus();
    } else control('toggle').focus();
    sync();
  }

  function sync() {
    root.dataset.recording = String(Boolean(stop));
    root.dataset.working = String(working);
    const disabled = Boolean(asking || working || stop || stopping);
    control('toggle').setAttribute('aria-label', !panel.hidden ? 'Close voice note'
      : draft || working || hasSummary ? 'Open voice note' : 'Record a site note');
    root.querySelector('#site-assistant-title').textContent = stop ? 'Recording' : working ? 'Checking note…' : 'Voice note';
    control('record').hidden = Boolean(draft || disabled);
    control('stop').hidden = !stop;
    control('stop').textContent = cap() > 0 ? 'Stop & send' : 'Stop & save';
    control('record').textContent = canRecord() ? 'New note' : 'Upload & send audio';
    control('record').disabled = disabled;
    control('upload').disabled = disabled || Boolean(draft);
    for (const key of ['send', 'save', 'discard']) control(key).disabled = disabled;
    get('draft').hidden = !draft || working;
    get('timer').hidden = !stop;
    get('context').hidden = !hint;
    get('context').textContent = hint ? `${hint} Repeat the subject, value and unit in your note.` : '';
    control('send').textContent = cap() > 0 ? 'Send' : 'Save';
    get('budget-note').hidden = cap() <= 0;
    control('save').hidden = !draft || cap() <= 0;
    get('more').hidden = disabled;
    get('policy').hidden = disabled || cap() > 0 || hasSummary;
    get('policy').textContent = 'Analysis is off. You can still save a note.';
    const offerPack = ['downloadable', 'downloading'].includes(localState) && Boolean(Recognition?.install);
    get('live-text').hidden = !previewText;
    if (get('live-text').textContent !== previewText) get('live-text').textContent = previewText;
    control('enable-live').hidden = !offerPack || disabled || Boolean(draft);
    if (pendingAlert && panel.hidden && alerts.checked && !disabled && !draft && canAlert()) {
      get('alert').querySelector('p').textContent = pendingAlert;
      pendingAlert = null;
      get('alert').hidden = false;
    }
  }

  function receive(file, { recorded = false, sendNow = true } = {}) {
    draft = null;
    if (!recorded) resetSummary();
    if (file.size > (state().limits?.maxBytes ?? 10_000_000)) say('That audio file is too large. Choose a shorter recording.');
    else {
      draft = file;
      if (sendNow) {
        void send({ maxUsd: cap() });
        return;
      }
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

  function resetSummary() {
    hasSummary = false;
    previewText = '';
    transcriptRequest++;
    get('transcript').hidden = true;
    get('transcript').querySelector('p').textContent = '';
  }

  async function record() {
    if (asking || working || stop || stopping) return;
    if (!canRecord()) {
      control('file').click();
      return;
    }
    asking = true;
    sendOnStop = false;
    resetSummary();
    get('more').open = false;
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
          receive(file, { recorded: true, sendNow });
          if (!sendNow && !panel.hidden && draft) control('send').focus();
        },
        error: (text) => { if (current === request) { stopCapture(true); say(text); } },
      });
      if (localState === 'available') {
        stopPreview = startLocalPreview(Recognition, { language, track: stream.getAudioTracks()[0],
          text: (value) => { previewText = value; sync(); }, unavailable: () => {} });
      }
      const start = performance.now();
      get('timer').textContent = '● 0:00';
      say('');
      timer = setInterval(() => {
        const seconds = Math.floor((performance.now() - start) / 1000);
        get('timer').textContent = `● ${Math.floor(seconds / 60)}:${String(seconds % 60).padStart(2, '0')}`;
        // Leave headroom for encoder padding and stop-event latency; the server checks decoded length.
        if (performance.now() - start >= Math.max(0.5, limit() - 1) * 1000) stopCapture();
      }, 250);
    } catch {
      if (current === request) {
        stopCapture(true);
        say('Microphone unavailable.');
        get('status').append(' ', button('Upload & send audio', () => control('file').click()));
      }
    } finally {
      if (current === request) { asking = false; sync(); if (stop) control('stop').focus(); }
    }
  }

  async function send({ noteId = null, file = draft, maxUsd = 0 } = {}) {
    if (working || asking || stop || stopping || (!file && !noteId) || !state().id) return;
    const id = state().id;
    working = true;
    if (!noteId) get('more').open = false;
    get('alert').hidden = true;
    say('Sending…');
    sync();
    try {
      const note = await submit(id, { noteId, file, maxUsd }, update);
      if (!note || state().id !== id) return;
      if (file && !noteId) draft = null;
      resetSummary();
      hasSummary = true;
      hint = '';
      const count = note.delta?.changedItemIds?.length ?? 0;
      if (note.status === 'applied') {
        say(count ? `${count} checklist ${count === 1 ? 'field updated' : 'fields updated'}.` : 'Note analysed. No checklist changes.');
        for (const itemId of note.delta?.changedItemIds ?? []) {
          get('status').append(' ', button('Review changed field', () => openField(itemId)));
          break;
        }
      } else say(noteMessage(note));
      if (note.hasTranscript) await showTranscript(id, note.noteId);
      await loadNotes();
    } catch (error) {
      if (state().id === id) say(error.message || 'Could not send this note. Check Saved notes or retry.');
    } finally {
      working = false;
      sync();
      if (state().id === id && !panel.hidden && document.activeElement === document.body) {
        (get('status').querySelector('button') ?? control(draft ? 'send' : 'record')).focus();
      }
    }
  }

  async function showTranscript(id, noteId) {
    const current = ++transcriptRequest;
    try {
      const transcript = await client.voiceNoteTranscript(id, noteId);
      if (id !== state().id || current !== transcriptRequest) return;
      get('transcript').querySelector('p').textContent = (transcript?.segments ?? []).map((s) => s.text).join(' ');
      get('transcript').hidden = false;
      get('transcript').open = true;
    } catch {
      if (id === state().id && current === transcriptRequest) say('Could not load this note’s transcript. Try again in Saved notes.');
    }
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
        if (['failed', 'not_analysed'].includes(note.status) && cap() > 0) row.append(button('Retry analysis',
          () => send({ noteId: note.noteId, file: null, maxUsd: cap() })));
        if (note.hasTranscript) row.append(button('View transcript', () => showTranscript(id, note.noteId)));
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
            if (id === state().id) {
              hasSummary = true;
              say(finished.status === 'applied' ? 'Saved note analysed.' : noteMessage(finished));
            }
            if (id === state().id && finished.hasTranscript) await showTranscript(id, finished.noteId);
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
      if (visitId) { request++; asking = false; stopCapture(true); draft = null; }
      visitId = current.id;
      announced.clear();
      later.clear();
      pendingAlert = null;
      get('alert').hidden = true;
      resetSummary();
      hint = '';
      say('');
      if (!canRecord()) say('Microphone unavailable. You can upload an audio file.');
      lastQuestions = null;
      for (const flag of current.filled.flags ?? []) announced.add(flag.id);
      void loadNotes({ resume: true });
      void checkLocalPreview();
    } else {
      const added = (current.filled.flags ?? []).filter((flag) => !announced.has(flag.id) && flag.level === 'high');
      if (alerts.checked && added.length) pendingAlert = added.length === 1 ? added[0].text : `${added.length} new high-priority flags.`;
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

  control('toggle').addEventListener('click', () => openPanel(panel.hidden,
    { start: panel.hidden && !draft && !working && !hasSummary && !stopping }));
  control('close').addEventListener('click', () => openPanel(false));
  panel.addEventListener('keydown', (event) => { if (event.key === 'Escape') { event.stopPropagation(); openPanel(false); } });
  alerts.addEventListener('change', () => {
    preference(false);
    if (!alerts.checked) { pendingAlert = null; get('alert').hidden = true; }
  });
  control('enable-live').addEventListener('click', async () => {
    control('enable-live').disabled = true;
    try {
      const installed = await Recognition.install(localOptions);
      await checkLocalPreview();
      say(installed ? 'On-device preview is ready for your next recording.' : 'On-device preview could not be enabled.');
    } catch { say('On-device preview could not be enabled.'); }
    finally { control('enable-live').disabled = false; }
  });
  control('record').addEventListener('click', record);
  control('stop').addEventListener('click', () => {
    if (!stop) return;
    sendOnStop = true;
    say('Finishing recording…');
    stopCapture();
  });
  control('upload').addEventListener('click', () => control('file').click());
  control('file').addEventListener('change', () => {
    const file = control('file').files[0];
    control('file').value = '';
    if (file) receive(file);
  });
  control('discard').addEventListener('click', () => {
    draft = null; resetSummary(); hint = ''; say(''); sync(); control('record').focus();
  });
  control('send').addEventListener('click', () => send({ maxUsd: cap() }));
  control('save').addEventListener('click', () => send());
  control('refresh').addEventListener('click', () => loadNotes({ resume: true, manual: true }));
  control('close-alert').addEventListener('click', () => { get('alert').hidden = true; control('toggle').focus(); });
  window.addEventListener('pagehide', () => { request++; asking = false; stopCapture(true); draft = null; sync(); });
  return { render };
}
