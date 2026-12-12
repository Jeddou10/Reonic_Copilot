// WhatsApp and mail icons at the top right of the visit page. Each shows how many submissions came in on that
// channel; a click opens a short list (newest first, one or two lines each). Ready text messages are also forwarded
// once to the copilot API (POST /api/visits/{id}/text-notes) so they can fill the checklist.
// The data comes from site-inputs.js (its submissions poll); this module never fetches the submission list itself.

export const CHANNELS = ['whatsapp', 'email'];
const NAMES = { whatsapp: 'WhatsApp', email: 'Email' };
const EMPTY = { whatsapp: 'No WhatsApp messages yet', email: 'No emails yet' };
const TYPES = { text: 'Text', image: 'Photo', voice: 'Voice note' };
const RUNNING = ['queued', 'transcribing', 'analysing'];
export const SHORT_MAX = 140;

/* ---------- pure helpers (tested in test-channel-inbox.mjs) ---------- */

export function truncate(text, max = SHORT_MAX) {
  const flat = String(text ?? '').replace(/\s+/g, ' ').trim();
  return flat.length <= max ? flat : `${flat.slice(0, max - 1).trimEnd()}…`;
}

export function channelCounts(submissions = []) {
  const counts = { whatsapp: 0, email: 0 };
  for (const { channel } of submissions) if (channel in counts) counts[channel] += 1;
  return counts;
}

const timeOf = (item) => {
  const time = new Date(item.created_at).getTime();
  return Number.isFinite(time) ? time : 0;
};

export function channelMessages(submissions = [], channel) {
  return submissions.filter((item) => item.channel === channel).sort((a, b) => timeOf(b) - timeOf(a));
}

// The short text of one message: what it says, the status when it is not ready, and up to three extracted facts.
export function shortMessage(item) {
  let text = '';
  if (item.type === 'voice') text = truncate(item.transcript || item.summary);
  else if (item.type === 'image') text = truncate(item.summary) || 'Photo received';
  else text = truncate(item.summary || item.text);
  const status = item.status === 'failed' ? 'Failed' : ['uploaded', 'processing'].includes(item.status) ? 'Processing…' : '';
  const facts = (item.extracted_information ?? []).filter((fact) => fact?.label && fact?.value).slice(0, 3)
    .map(({ label, value }) => truncate(`${label}: ${value}`, 80));
  return { type: TYPES[item.type] ?? 'Message', text, status, facts };
}

export function forwardable(submissions = [], sent = new Set()) {
  return submissions
    .filter((item) => CHANNELS.includes(item.channel) && item.type === 'text' && item.status === 'ready'
      && typeof item.text === 'string' && item.text.trim() && !sent.has(item.id))
    .map((item) => ({ channel: item.channel, text: item.text, submissionId: item.id }));
}

export function noteStateText(note) {
  if (!note) return '';
  if (note.status === 'applied') return 'Added to checklist';
  if (note.status === 'not_analysed') return `Not analysed${note.reason ? `: ${note.reason}` : ''}`;
  if (note.status === 'failed') return 'Not added to checklist';
  return 'Analysing…';
}

/* ---------- the icons and their popovers ---------- */

const MAIL_ICON = '<svg viewBox="0 0 24 24" width="20" height="20" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true" focusable="false"><rect x="3" y="5" width="18" height="14" rx="2.5"/><path d="m4 7 8 6 8-6"/></svg>';
const WHATSAPP_ICON = '<svg viewBox="0 0 32 32" width="20" height="20" aria-hidden="true" focusable="false"><path fill="#25D366" d="M16 3A13 13 0 0 0 4.8 22.6L3 29l6.6-1.7A13 13 0 1 0 16 3z"/><path fill="#fff" d="M11.6 9.5c-.3-.6-.6-.6-.9-.6h-.8c-.3 0-.7.1-1 .5-.4.4-1.3 1.3-1.3 3.1s1.4 3.6 1.5 3.8c.2.3 2.6 4.2 6.5 5.7 3.2 1.3 3.9 1 4.6.9.7-.1 2.3-.9 2.6-1.8.3-.9.3-1.7.2-1.8-.1-.2-.4-.3-.8-.5s-2.3-1.1-2.6-1.3c-.4-.1-.6-.2-.9.2-.3.4-1 1.3-1.2 1.5-.2.3-.4.3-.8.1-.4-.2-1.6-.6-3.1-1.9-1.1-1-1.9-2.3-2.1-2.7-.2-.4 0-.6.2-.8l.6-.7c.2-.2.3-.4.4-.7.1-.3.1-.5 0-.7-.1-.2-.8-2.1-1.1-2.9z"/></svg>';
const formatTime = new Intl.DateTimeFormat(undefined, { day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit' });

function node(tag, className, text) {
  const element = document.createElement(tag);
  if (className) element.className = className;
  if (text) element.textContent = text;
  return element;
}

function readSent(key) {
  try { return JSON.parse(sessionStorage.getItem(key) ?? '{}') ?? {}; } catch { return {}; }
}

function writeSent(key, value) {
  try { sessionStorage.setItem(key, JSON.stringify(value)); } catch { /* private mode: the server de-duplicates */ }
}

// host: the element the icons go into. apiId(): the copilot API visit (or null). onApplied(apiId, note): reload
// the checklist. openWhatsApp(): the "Continue on WhatsApp" link (site-inputs.js).
export function mountChannelInbox(host, { apiId = () => null, onApplied = () => {}, openWhatsApp = null, fetchFn = (...args) => fetch(...args) } = {}) {
  const wrap = node('div', 'channel-icons');
  wrap.hidden = true;
  // left of the theme switch when theme.js has already added it, otherwise at the end (it is appended after)
  host.insertBefore(wrap, host.querySelector(':scope > .theme-toggle'));
  let latest = { submissions: [], whatsapp_enabled: false };
  let open = null;
  const parts = {};
  // submissionId -> note status, per API visit; kept in sessionStorage so a reload neither re-sends nor forgets
  let notesKey = null;
  let notes = {};
  let backendMissing = false;
  const inFlight = new Set();
  const polling = new Set();

  for (const channel of CHANNELS) {
    const box = node('div', 'channel-box');
    const button = node('button', `channel-button channel-${channel}`);
    button.type = 'button';
    button.setAttribute('aria-expanded', 'false');
    button.setAttribute('aria-haspopup', 'true');
    button.innerHTML = channel === 'whatsapp' ? WHATSAPP_ICON : MAIL_ICON;
    const badge = node('span', 'channel-badge');
    badge.hidden = true;
    button.append(badge);
    const pop = node('div', 'channel-pop');
    pop.id = `channel-pop-${channel}`;
    pop.hidden = true;
    pop.setAttribute('role', 'region');
    pop.setAttribute('aria-label', `${NAMES[channel]} messages`);
    button.setAttribute('aria-controls', pop.id);
    button.addEventListener('click', () => toggle(open === channel ? null : channel));
    box.append(button, pop);
    wrap.append(box);
    parts[channel] = { button, badge, pop };
  }

  function toggle(channel, { focus = false } = {}) {
    const was = open;
    open = channel;
    for (const name of CHANNELS) {
      parts[name].pop.hidden = name !== open;
      parts[name].button.setAttribute('aria-expanded', String(name === open));
    }
    if (open) renderPop(open);
    if (focus && was) parts[was].button.focus();
  }

  document.addEventListener('keydown', (event) => {
    if (event.key === 'Escape' && open) toggle(null, { focus: true });
  });
  document.addEventListener('click', (event) => {
    if (open && !wrap.contains(event.target)) toggle(null);
  });

  function renderButtons() {
    const counts = channelCounts(latest.submissions);
    for (const channel of CHANNELS) {
      const { button, badge } = parts[channel];
      const count = counts[channel];
      badge.textContent = count > 99 ? '99+' : String(count);
      badge.hidden = !count;
      const label = `${NAMES[channel]}: ${count ? `${count} message${count === 1 ? '' : 's'}` : 'no messages yet'}`;
      button.setAttribute('aria-label', label);
      button.title = label;
    }
  }

  function renderPop(channel) {
    const { pop } = parts[channel];
    const messages = channelMessages(latest.submissions, channel);
    const children = [node('p', 'channel-pop-title', NAMES[channel])];
    if (!messages.length) children.push(node('p', 'channel-empty', EMPTY[channel]));
    else {
      const list = node('ol', 'channel-list');
      for (const item of messages) {
        const short = shortMessage(item);
        const row = node('li', 'channel-item');
        const head = node('p', 'channel-head');
        const date = new Date(item.created_at);
        const time = node('time', '', Number.isFinite(date.getTime()) ? formatTime.format(date) : '');
        if (Number.isFinite(date.getTime())) time.dateTime = date.toISOString();
        head.append(time, document.createTextNode(` · ${short.type}`));
        if (short.status) {
          const status = node('span', 'channel-status', short.status);
          status.dataset.state = item.status;
          head.append(status);
        }
        const state = noteStateText(notes[item.id]);
        if (state) {
          const chip = node('span', 'channel-note', state);
          chip.dataset.state = notes[item.id].status in { applied: 1, not_analysed: 1, failed: 1 } ? notes[item.id].status : 'running';
          head.append(chip);
        }
        row.append(head);
        if (short.text) row.append(node('p', 'channel-text', short.text));
        if (short.facts.length) row.append(node('p', 'channel-facts', short.facts.join(' · ')));
        list.append(row);
      }
      children.push(list);
    }
    if (channel === 'whatsapp' && latest.whatsapp_enabled && openWhatsApp) {
      const link = node('button', 'channel-action', 'Continue on WhatsApp');
      link.type = 'button';
      link.addEventListener('click', async () => {
        link.disabled = true;
        try { await openWhatsApp(); } finally { link.disabled = false; }
      });
      children.push(link);
    }
    pop.replaceChildren(...children);
  }

  async function postJson(url, body) {
    const response = await fetchFn(url, body === undefined ? {} : {
      method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body),
    });
    if (response.status === 404 || response.status === 405) {
      const error = new Error('missing');
      error.missing = true;
      throw error;
    }
    if (!response.ok) throw new Error(`HTTP ${response.status}`);
    return response.json();
  }

  function remember(id, submissionId, note) {
    if (!note || typeof note !== 'object') return;
    const previous = notes[submissionId];
    notes[submissionId] = { noteId: note.noteId ?? previous?.noteId ?? null, status: String(note.status ?? 'queued'), reason: note.reason ?? '' };
    writeSent(notesKey, notes);
    if (open) renderPop(open);
    if (notes[submissionId].status === 'applied' && previous?.status !== 'applied') onApplied(id, note);
  }

  // Follows a forwarded note until it is done (GET /api/visits/{id}/text-notes/{noteId}, like voice notes).
  async function follow(id, submissionId) {
    if (polling.has(submissionId)) return;
    polling.add(submissionId);
    try {
      for (let poll = 0; poll < 200; poll += 1) {
        const note = notes[submissionId];
        if (!note?.noteId || !RUNNING.includes(note.status) || apiId() !== id) return;
        await new Promise((resolve) => { setTimeout(resolve, 2000); });
        const next = await postJson(`/api/visits/${encodeURIComponent(id)}/text-notes/${encodeURIComponent(note.noteId)}`);
        remember(id, submissionId, next);
      }
    } catch { /* an older backend or a hiccup: the state stays "Analysing…" until the next page load */ } finally {
      polling.delete(submissionId);
    }
  }

  async function forward() {
    const id = apiId();
    if (!id || backendMissing) return;
    const key = `visitlens:text-notes:${id}`;
    if (key !== notesKey) {
      notesKey = key;
      notes = readSent(key);
    }
    for (const [submissionId, note] of Object.entries(notes)) if (RUNNING.includes(note.status)) void follow(id, submissionId);
    for (const body of forwardable(latest.submissions, new Set([...Object.keys(notes), ...inFlight]))) {
      inFlight.add(body.submissionId);
      try {
        const note = await postJson(`/api/visits/${encodeURIComponent(id)}/text-notes`, body);
        remember(id, body.submissionId, note);
        void follow(id, body.submissionId);
      } catch (error) {
        if (error.missing) { backendMissing = true; return; }
      } finally {
        inFlight.delete(body.submissionId);
      }
    }
  }

  return {
    // result: the GET /api/input/visits/{id}/submissions body
    update(result) {
      if (!result || !Array.isArray(result.submissions)) return;
      latest = result;
      wrap.hidden = false;
      renderButtons();
      if (open) renderPop(open);
      void forward();
    },
  };
}
