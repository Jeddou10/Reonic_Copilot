// The evidence inbox is separate from checklist edits and uses the same visit for both channels.
const statusNames = { uploaded: 'Uploaded', processing: 'Processing', ready: 'Ready', failed: 'Failed' };
const typeNames = { text: 'Note', image: 'Photo', voice: 'Voice note' };
const formatTime = new Intl.DateTimeFormat(undefined, { dateStyle: 'medium', timeStyle: 'short' });

function node(tag, className, text) {
  const element = document.createElement(tag);
  if (className) element.className = className;
  if (text) element.textContent = text;
  return element;
}

async function api(url, options) {
  const response = await fetch(url, { signal: AbortSignal.timeout(30000), ...options });
  if (!response.ok) {
    const body = await response.json().catch(() => null);
    throw new Error(typeof body?.detail === 'string' ? body.detail : 'The site input request failed.');
  }
  return response.status === 204 ? undefined : response.json();
}

function row(item, prefix) {
  const record = node('li', 'input-record');
  const meta = node('div', 'input-meta');
  const title = item.filename || typeNames[item.type] || 'Submission';
  const date = new Date(item.created_at);
  const time = node('time', '', Number.isFinite(date.getTime()) ? formatTime.format(date) : '');
  if (Number.isFinite(date.getTime())) time.dateTime = date.toISOString();
  const status = node('span', 'input-state', statusNames[item.status] ?? item.status);
  status.dataset.state = item.status;
  meta.append(node('strong', '', title), node('span', '', ({ whatsapp: 'WhatsApp', email: 'Email' })[item.channel] ?? 'Website'), time, status);
  record.append(meta);

  if (item.media_url === `${prefix}/${encodeURIComponent(item.id)}/media`) {
    if (item.type === 'image') {
      const image = node('img', 'input-photo');
      image.src = item.media_url;
      image.alt = title;
      image.loading = 'lazy';
      record.append(image);
    } else if (item.type === 'voice') {
      const audio = node('audio');
      audio.controls = true;
      audio.preload = 'none';
      audio.src = item.media_url;
      audio.setAttribute('aria-label', title);
      record.append(audio);
    } else if (item.type === 'text' && item.filename) {
      const original = node('a', '', 'Download original note');
      original.href = item.media_url;
      original.download = item.filename;
      record.append(original);
    }
  }
  if (item.text) record.append(node('p', 'input-text', item.text));
  if (item.transcript) record.append(node('strong', '', 'Transcript'), node('p', 'input-text', item.transcript));
  if (item.summary) record.append(node('strong', '', 'AI summary'), node('p', 'input-text', item.summary));
  if (item.type === 'image' && item.extracted_information?.length) {
    const extracted = node('ul', 'input-details');
    for (const { label, value, evidence } of item.extracted_information) {
      extracted.append(node('li', '', `${label}: ${value}. Visible cue: ${evidence}`));
    }
    record.append(extracted);
  }
  if (item.follow_up_message) record.append(node('p', 'input-text', item.follow_up_message));
  if (item.error) record.append(node('p', 'input-error', item.error));
  return record;
}

// profile: { name, address } of the visit, so the server can match incoming emails to it.
export function createSiteInputs(visitId, profile) {
  const panel = document.querySelector('#site-inputs');
  const list = panel.querySelector('ol');
  const empty = panel.querySelector('.input-empty');
  const notice = panel.querySelector('.input-notice');
  const prefix = `/api/input/visits/${encodeURIComponent(visitId)}`;
  const submissions = `${prefix}/submissions`;
  const currentRows = new Map();
  let connection;
  let connected = false;
  let loading = Promise.resolve();
  let timer;
  const listeners = new Set();

  function showNotice(message) {
    notice.textContent = message;
    notice.hidden = !message;
  }

  function refresh() {
    clearTimeout(timer);
    loading = loading.catch(() => {}).then(async () => {
      let delay = 7000;
      try {
        const result = await api(submissions);
        const ids = new Set(result.submissions.map(({ id }) => id));
        for (const [id, record] of currentRows) {
          if (ids.has(id)) continue;
          record.element.remove();
          currentRows.delete(id);
        }
        let next = list.firstElementChild;
        for (const item of result.submissions) {
          const json = JSON.stringify(item);
          let record = currentRows.get(item.id);
          if (record?.json !== json) {
            const element = row(item, submissions);
            if (record?.element === next) next = next?.nextElementSibling;
            record?.element.remove();
            record = { element, json };
            currentRows.set(item.id, record);
          }
          if (record.element !== next) list.insertBefore(record.element, next);
          next = record.element.nextElementSibling;
        }
        empty.hidden = Boolean(result.submissions.length);
        for (const listener of listeners) {
          try { listener(result); } catch (error) { console.error(error); }
        }
        if (result.submissions.some(({ status }) => ['uploaded', 'processing'].includes(status))) delay = 1500;
        panel.hidden = false;
        showNotice('');
      } catch (error) {
        if (!connected) throw error;
        showNotice('The submission list could not refresh. It will retry automatically.');
      } finally {
        if (!panel.hidden) {
          clearTimeout(timer);
          timer = setTimeout(refresh, delay);
        }
      }
    });
    return loading;
  }

  async function connect() {
    if (connected) return true;
    connection ??= (async () => {
      try {
        await api('/api/input/session', { method: 'POST' });
        if (visitId && profile?.name) {
          await api(`${prefix}/profile`, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(profile) })
            .catch(() => {});
        }
        await refresh();
        connected = true;
        return true;
      } catch {
        return false;
      } finally {
        connection = undefined;
      }
    })();
    return connection;
  }

  // The "Continue on WhatsApp" link (shown in the WhatsApp popover of channel-inbox.js).
  async function openWhatsApp() {
    if (!visitId) return;
    try {
      const { url } = await api(`${prefix}/link`, { method: 'POST' });
      const target = new URL(url);
      if (target.origin !== 'https://wa.me') throw new Error('The WhatsApp link was invalid.');
      window.location.assign(target.href);
    } catch (error) {
      showNotice(error.message);
      panel.scrollIntoView();
    }
  }

  return {
    connect,
    refresh,
    openWhatsApp,
    // listener(result): called with every submissions list (GET .../submissions body) the inbox loads
    onUpdate(listener) {
      listeners.add(listener);
    },
    async submit(kind, value) {
      const body = new FormData();
      body.append(kind, value);
      return api(submissions, { method: 'POST', body });
    },
  };
}
