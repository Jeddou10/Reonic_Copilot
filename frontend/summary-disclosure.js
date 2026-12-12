// The summary-first block shared by the visit page and the Site Assistant: one short line shown
// directly, a "More" / "Less" button, and the other sentences opening in place below it.
// Text goes in as text nodes only; the chevron is a static SVG. Open blocks stay open across re-renders.
import { summarizeNote } from './text-summary.js';

const CHEVRON = '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="m6 9 6 6 6-6"/></svg>';
const opened = new Set();
let count = 0;

function node(tag, className, ...children) {
  const el = document.createElement(tag);
  if (className) el.className = className;
  el.append(...children.filter((child) => child !== null && child !== undefined && child !== false));
  return el;
}

// lead: the line shown directly; details: strings shown on click. options:
//   className  classes on the block; leadClass classes on the lead line
//   key        keeps the block open across re-renders (default: its text)
//   prefix     nodes placed before the lead text on the same line (e.g. a bold label)
//   inline     the toggle sits at the end of the lead line (default) or on its own line below it
//   label      what the toggle opens, for screen readers ("details of …")
export function disclosureText({ lead, details = [], className = '', leadClass = '', key, prefix = [], inline = true, label } = {}) {
  const text = node('span', 'summary-lead', lead);
  if (!details.length) return node('p', ['summary-text', className, leadClass].filter(Boolean).join(' '), ...prefix, text);

  const id = key ?? JSON.stringify([lead, details]);
  const isOpen = opened.has(id);
  const block = node('div', ['summary-text', 'has-details', className, isOpen ? 'is-open' : ''].filter(Boolean).join(' '));
  const list = node('ul', 'summary-details', ...details.map((line) => node('li', '', line)));
  const panel = node('div', 'disclosure-panel', node('div', 'disclosure-inner', list));
  panel.id = `summary-details-${++count}`;
  const word = node('span', 'summary-toggle-word', isOpen ? 'Less' : 'More');
  const chevron = node('span', 'disclosure-chevron');
  chevron.setAttribute('aria-hidden', 'true');
  chevron.innerHTML = CHEVRON;
  const toggle = node('button', 'summary-toggle', word, label ? node('span', 'visually-hidden', ` ${label}`) : null, chevron);
  toggle.type = 'button';
  toggle.setAttribute('aria-expanded', String(isOpen));
  toggle.setAttribute('aria-controls', panel.id);
  toggle.addEventListener('click', () => {
    const open = !opened.has(id);
    if (open) opened.add(id);
    else opened.delete(id);
    block.classList.toggle('is-open', open);
    toggle.setAttribute('aria-expanded', String(open));
    word.textContent = open ? 'Less' : 'More';
  });
  const line = node('p', ['summary-line', leadClass].filter(Boolean).join(' '), ...prefix, text, inline ? ' ' : null, inline ? toggle : null);
  block.append(...(inline ? [line, panel] : [line, toggle, panel]));
  return block;
}

// A note as summary + details (see text-summary.js). Returns null for an empty note.
export function summaryText(input, { names = [], max, ...options } = {}) {
  const { summary, details } = summarizeNote(input, { names, ...(max ? { max } : {}) });
  if (!summary) return null;
  return disclosureText({ lead: summary, details, label: 'details', ...options });
}
