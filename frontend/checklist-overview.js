// The House page's checklist overview (the side panel while no area is picked): overall progress and
// one row per component, counted from the page's checklist model like the header progress bar.
// No DOM code, so the node tests check the numbers.

import { checklistStats, needsAttention } from './checklist-model.js';

const plural = (n, one, many = `${one}s`) => `${n} ${n === 1 ? one : many}`;

function componentCounts(component) {
  if (component.isSignatures) {
    const size = component.signatures.length;
    return { size, answered: 0, open: 0, conflicts: 0, missing: 0, photos: 0, review: 0, waiting: 0, status: 'sign' };
  }
  const applicable = component.entries.filter(({ field }) => field.status !== 'Not applicable');
  const count = (test) => applicable.filter(test).length;
  const counts = {
    size: applicable.length,
    answered: count(({ field }) => !field.status),
    open: count(({ field }) => needsAttention(field)),
    conflicts: count(({ field }) => field.status === 'Conflicting'),
    missing: count((entry) => entry.field.status === 'Missing' && entry.kind !== 'photo'),
    photos: count((entry) => entry.field.status === 'Missing' && entry.kind === 'photo'),
    review: count(({ field }) => field.status === 'Needs review'),
    waiting: count(({ field }) => field.status === 'Waiting'),
  };
  counts.status = counts.open ? 'open' : counts.waiting === counts.size ? 'waiting' : counts.waiting ? 'progress' : 'settled';
  return counts;
}

// "Roof: 3 of 5 answered, 1 conflict, 1 photo missing."
function rowLabel(name, counts) {
  if (counts.status === 'sign') return `${name}: ${plural(counts.size, 'signature')} to sign by the consultant.`;
  const parts = [`${counts.answered} of ${counts.size} answered`];
  if (counts.conflicts) parts.push(plural(counts.conflicts, 'conflict'));
  if (counts.missing) parts.push(`${plural(counts.missing, 'answer')} missing`);
  if (counts.photos) parts.push(`${plural(counts.photos, 'photo')} missing`);
  if (counts.review) parts.push(`${counts.review} to check`);
  if (counts.status === 'settled') parts.push('all settled');
  if (counts.status === 'waiting') parts.push('waiting for data');
  return `${name}: ${parts.join(', ')}.`;
}

export function checklistOverview(model) {
  const { filled, total, issues } = checklistStats(model);
  const rows = model.components.map((component) => {
    const counts = componentCounts(component);
    return { slug: component.slug, name: component.name, icon: component.icon, ...counts, label: rowLabel(component.name, counts) };
  }).filter((row) => row.size);
  return {
    filled,
    total,
    percent: total ? Math.round((filled / total) * 100) : 0,
    open: issues.length,
    conflicts: issues.filter(({ field }) => field.status === 'Conflicting').length,
    missingPhotos: issues.filter((entry) => entry.kind === 'photo' && entry.field.status === 'Missing').length,
    review: issues.filter(({ field }) => field.status === 'Needs review').length,
    rows,
  };
}
