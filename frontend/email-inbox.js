// The visits board side of email intake (D9). It tells the server every visit's name and address,
// so incoming emails can be matched to a visit, and lists the emails that named no visit clearly,
// each with a visit picker. Nothing is shown when the server has no mailbox configured.

const JSON_POST = { method: 'POST', headers: { 'Content-Type': 'application/json' } };
const REFRESH_MS = 15000;
// Visit ids the server accepts for email (the same rule as the website proxy).
const VISIT_ID = /^[a-z0-9-]{1,80}$/;

async function api(url, options) {
  const response = await fetch(url, { signal: AbortSignal.timeout(15000), ...options });
  if (!response.ok) {
    const body = await response.json().catch(() => null);
    throw new Error(typeof body?.detail === 'string' ? body.detail : `Request failed (${response.status})`);
  }
  return response.status === 204 ? undefined : response.json();
}

function node(tag, className, ...children) {
  const element = document.createElement(tag);
  if (className) element.className = className;
  element.append(...children.filter((child) => child !== null && child !== undefined));
  return element;
}

const partText = (part) => (part.type === 'text' && !part.filename
  ? part.text
  : `${{ image: 'Photo', voice: 'Voice note', text: 'Text file' }[part.type] ?? 'File'}: ${part.filename ?? ''}`);

/**
 * @param {HTMLElement} panel  the #email-inbox section
 * @param {() => {id: string, name?: string, address?: string}[]} visitsNow  the board's visits
 */
export async function mountEmailInbox(panel, visitsNow) {
  const list = panel.querySelector('ol');
  const status = panel.querySelector('.email-inbox-status');
  let timer;
  let shown = '';

  try {
    await api('/api/input/session', { method: 'POST' });
  } catch {
    return; // no copilot API: the board works without email
  }

  async function sendProfiles() {
    await Promise.all(visitsNow().filter((visit) => VISIT_ID.test(visit.id) && visit.name)
      .map((visit) => api(`/api/input/visits/${visit.id}/profile`, {
        ...JSON_POST, body: JSON.stringify({ name: visit.name, address: visit.address ?? '' }),
      }).catch(() => {})));
  }

  function emailRow(email) {
    const picker = node('select', 'email-visit');
    picker.append(node('option', '', 'Choose a visit…'));
    picker.firstElementChild.value = '';
    for (const visit of visitsNow().filter(({ id }) => VISIT_ID.test(id))) {
      const option = node('option', '', `${visit.name}${visit.address ? ` · ${visit.address}` : ''}`);
      option.value = visit.id;
      picker.append(option);
    }
    picker.setAttribute('aria-label', `Visit for the email “${email.subject || '(no subject)'}”`);
    const assign = node('button', 'button button-primary email-assign', 'Assign');
    assign.type = 'button';
    assign.addEventListener('click', async () => {
      if (!picker.value) {
        picker.focus();
        return;
      }
      assign.disabled = true;
      try {
        await api(`/api/input/email/${email.id}/assign`, { ...JSON_POST, body: JSON.stringify({ page: picker.value }) });
        status.textContent = `Email added to ${picker.selectedOptions[0].textContent.split(' · ')[0]}.`;
        await refresh();
      } catch (error) {
        status.textContent = error.message;
        assign.disabled = false;
      }
    });
    const received = new Date(email.received_at);
    return node('li', 'email-row',
      node('div', 'email-head',
        node('strong', '', email.subject || '(no subject)'),
        node('span', 'email-from', email.sender ?? ''),
        node('time', 'email-time', Number.isNaN(received.getTime()) ? '' : received.toLocaleString([], { dateStyle: 'short', timeStyle: 'short' }))),
      node('ul', 'email-parts', ...email.parts.map((part) => node('li', '', partText(part)))),
      node('p', 'email-reason', email.reason ?? ''),
      node('div', 'email-actions', picker, assign));
  }

  async function refresh() {
    clearTimeout(timer);
    try {
      const { enabled, emails } = await api('/api/input/email/unassigned');
      panel.hidden = !enabled;
      if (!enabled) return;
      // Redraw only when the list changed, so a visit picker is not reset while someone chooses.
      const json = JSON.stringify(emails);
      if (json !== shown) list.replaceChildren(...emails.map(emailRow));
      shown = json;
      panel.querySelector('.email-inbox-empty').hidden = emails.length > 0;
      panel.querySelector('.email-inbox-count').textContent = emails.length ? String(emails.length) : '';
    } catch {
      // Keep what is shown; try again later.
    }
    timer = setTimeout(refresh, REFRESH_MS);
  }

  await sendProfiles();
  await refresh();
  return { sendProfiles, refresh };
}
