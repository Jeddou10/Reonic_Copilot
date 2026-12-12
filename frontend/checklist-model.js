// The checklist as the page shows it, built from Reonic's template and one visit's field
// states. No DOM code: the visit page, the visits board and the tests all count answers,
// issues and stages with these functions, so they always agree.

import { checklistLayout } from './checklist-layout.js';

export const needsAttention = (field) => ['Missing', 'Conflicting', 'Needs review'].includes(field.status);

// A field in one line, for "Changes" and "What the AI drafted". A conflict without a chosen
// value lists its distinct sides ("Conflicting: Frankfurt pan tile vs Beaver tail"), so the
// history says what the sources disagreed on, not just "Photo".
export function describeField(field) {
  const format = (value) => (Array.isArray(value) ? value.join(', ') : value);
  let value = format(field.value);
  if (!value && field.status === 'Conflicting' && field.options?.length) {
    value = [...new Set(field.options.map((option) => format(option.value)).filter(Boolean))].join(' vs ');
  }
  value ||= field.image ? 'Photo' : '';
  if (!field.status) return value || 'Answered';
  return value ? `${field.status}: ${value}` : field.status;
}

// Until the pipeline says it is done (`finalized`), a question without an answer is still
// being worked on rather than missing.
function defaultField(required, finalized) {
  if (!finalized) return { status: 'Waiting' };
  return required ? { status: 'Missing' } : { status: 'Not recorded' };
}

// Checklist item id (8 characters) → number of photo slots, or 0.
export function itemSlots(template) {
  const slots = new Map();
  for (const item of template.blocks.flatMap((block) => block.segments).flatMap((segment) => segment.items)) {
    if (item.type === 'Title' || item.type === 'Description') continue;
    slots.set(item.id.slice(0, 8), item.type === 'Image' ? item.parts.length : 0);
  }
  return slots;
}

function itemEntries(item, fields, finalized) {
  const id8 = item.id.slice(0, 8);
  const field = fields[id8];
  if (item.type === 'Title' || item.type === 'Description') return [];
  if (item.type === 'Image') {
    const single = item.parts.length === 1;
    return item.parts.map((part, index) => ({
      key: single ? id8 : `${id8}-${index}`,
      id8,
      slot: single ? undefined : index,
      kind: 'photo',
      required: Boolean(part.required),
      label: single ? item.title : part.title,
      field: field?.slots?.[index] ?? defaultField(part.required, finalized),
    }));
  }
  // Signatures are never filled automatically.
  if (item.type === 'Signature') {
    return [{ key: id8, id8, kind: 'signature', label: item.title, field: { status: 'Awaiting signature' } }];
  }
  const required = item.type === 'Checkbox' ? item.parts.some((part) => part.required) : Boolean(item.required);
  return [{ key: id8, id8, kind: 'answer', required, label: item.title, field: (!field?.slots && field) || defaultField(required, finalized) }];
}

function fieldSignature(field) {
  return JSON.stringify([field.value, field.status, field.note, field.image?.src]);
}

// Conflicts first, then answers to check, then missing answers, then photos still needed.
export function actionOrder(entry) {
  const { status } = entry.field;
  if (status === 'Conflicting') return 0;
  if (entry.kind === 'photo') return 3;
  return status === 'Needs review' ? 1 : 2;
}

export const openIssues = (component) => component.entries
  .filter(({ field }) => needsAttention(field))
  .sort((a, b) => actionOrder(a) - actionOrder(b) || a.order - b.order);

// Components are what the page shows: "What the customer wants", the parts of the house,
// grid registration and signatures. Each entry keeps the schema segment it belongs to.
export function buildModel(template, fields, { finalized = true, warn = console.warn } = {}) {
  const entries = [];
  const groupOrder = [];
  for (const block of template.blocks) {
    for (const segment of block.segments) {
      const group = segment.name.includes(':') ? segment.name : `${block.name}: ${segment.name}`;
      groupOrder.push(group);
      for (const item of segment.items) {
        for (const entry of itemEntries(item, fields, finalized)) entries.push({ ...entry, item, group, order: entries.length });
      }
    }
  }

  // A follow-up question is hidden until its parent is answered, and not needed when the
  // parent has another answer.
  const hidden = new Set();
  const answered = (field) => field && field.value !== undefined && field.value !== '' && !['Missing', 'Waiting'].includes(field.status);
  for (const entry of entries) {
    const rule = checklistLayout.dependencies?.[entry.id8];
    if (!rule) continue;
    const parent = entries.find((candidate) => candidate.id8 === rule.parent)?.field;
    if (!answered(parent)) {
      hidden.add(entry.id8);
      continue;
    }
    entry.dependsOn = rule.parent;
    if (![].concat(parent.value).includes(rule.when)) entry.field = { status: 'Not applicable', note: `Not needed. ${rule.reason}` };
  }
  const shown = entries.filter((entry) => !hidden.has(entry.id8));

  const byId = new Map();
  for (const entry of shown) byId.set(entry.id8, [...(byId.get(entry.id8) ?? []), entry]);
  const used = new Set();
  const take = (id8) => {
    const list = byId.get(id8) ?? [];
    if (!list.length && !hidden.has(id8)) warn(`Checklist layout names an unknown item: ${id8}`);
    list.forEach((entry) => used.add(entry));
    return list;
  };
  // A question asked in both registration forms is shown once while both answers agree;
  // an edit to it then fills both forms.
  const resolve = (reference) => {
    if (!Array.isArray(reference)) return take(reference);
    const [first, second] = reference.map(take);
    const same = first.length === second.length && first.every((entry, i) => fieldSignature(entry.field) === fieldSignature(second[i].field));
    return same ? first.map((entry, i) => ({ ...entry, twins: [second[i]] })) : [...first, ...second];
  };

  const components = [
    {
      id: 'customer-wishes', slug: 'wishes', name: 'What the customer wants', icon: 'user',
      entries: checklistLayout.brief.flatMap(([id8, short]) => take(id8).map((entry) => ({ ...entry, short }))),
    },
    ...checklistLayout.sections.map((section) => ({ ...section, entries: section.items.flatMap(resolve) })),
  ];
  const leftover = shown.filter((entry) => !used.has(entry) && entry.kind !== 'signature');
  if (leftover.length) components.push({ id: 'other-fields', slug: 'other', name: 'Other fields', icon: 'doc', entries: leftover });
  for (const component of components) {
    component.entries = component.entries.map((entry) => ({ ...entry, place: component.name, area: component.area, component: component.slug }));
  }

  // Each signature goes with the component holding most of its schema segment.
  const signatures = entries.filter((entry) => entry.kind === 'signature').map((signature) => {
    let best;
    let most = 0;
    for (const component of components) {
      const count = component.entries.filter((entry) => entry.group === signature.group).length;
      if (count > most) [best, most] = [component, count];
    }
    return { ...signature, owner: best?.slug, place: 'Signatures', component: 'signatures' };
  });
  for (const component of components) component.signatures = signatures.filter((entry) => entry.owner === component.slug);
  components.push({ id: 'signatures', slug: 'signatures', name: 'Signatures', icon: 'pen', entries: [], signatures, isSignatures: true });

  const answers = components.flatMap((component) => component.entries);
  return {
    entries: shown,
    groupOrder,
    components,
    brief: components[0].entries,
    sections: components.filter((component) => component.slug !== 'wishes' && !component.isSignatures),
    signatures,
    answers,
    // Read from the field states each time, so they follow any change.
    get actionable() {
      return answers.filter(({ field }) => needsAttention(field)).sort((a, b) => actionOrder(a) - actionOrder(b) || a.order - b.order);
    },
  };
}

// Counted as shown on the page: a question both forms ask counts once, and a question
// marked not needed does not count at all.
export function checklistStats(model) {
  const applicable = model.answers.filter(({ field }) => field.status !== 'Not applicable');
  const filled = applicable.filter(({ field }) => !field.status);
  return {
    filled: filled.length,
    total: applicable.length,
    byCopilot: filled.filter(({ field }) => field.by !== 'installer').length,
    issues: model.actionable,
  };
}

// The visit's place on the board. A visit is processing until the pipeline has finished;
// after that its open issues decide, and "sent" is only possible with none left, unless the
// installer marked it ready anyway on the board (`readyAt`).
export const STAGES = [
  { id: 'processing', name: 'Processing' },
  { id: 'review', name: 'Needs review' },
  { id: 'ready', name: 'Ready for planner' },
  { id: 'sent', name: 'Sent to planner' },
];

// `readyAt`: marked ready for the planner on the board although issues are still open.
export function visitStage({ pipeline, sentAt, readyAt }, model) {
  if (pipeline !== 'done') return 'processing';
  if (model.actionable.length && !readyAt) return 'review';
  return sentAt ? 'sent' : 'ready';
}
