// Builds the visit summary as a real PDF file with jsPDF (vendor/, MIT licence) and
// downloads it. Loaded on demand, so the library costs nothing until the button is used.

const PAGE = { width: 210, height: 297, margin: 16 };
const INK = [15, 23, 42];
const INK_2 = [71, 85, 105];
const MUTED = [138, 148, 166];
const LINE = [228, 231, 239];
const ACCENT = [79, 70, 229];
const AMBER = [180, 83, 9];
const AMBER_DOT = [245, 158, 11];
const AMBER_WASH = [255, 251, 235];
const RED = [185, 28, 28];

const attentionStatuses = ['Missing', 'Conflicting', 'Needs review'];

let libraryPromise;
function loadLibrary() {
  libraryPromise ??= new Promise((resolve, reject) => {
    const script = document.createElement('script');
    script.src = '/vendor/jspdf.umd.min.js';
    script.onload = () => resolve(window.jspdf.jsPDF);
    script.onerror = () => {
      libraryPromise = undefined;
      reject(new Error('The PDF library could not be loaded.'));
    };
    document.head.append(script);
  });
  return libraryPromise;
}

// The standard PDF fonts cover Windows-1252 only; anything else would print as garbage.
const extraCharacters = new Set('€‚ƒ„…†‡ˆ‰Š‹ŒŽ‘’“”•–—˜™š›œžŸ');
function clean(text) {
  return String(text ?? '').replace(/[^\x00-\xff]/gu, (character) => (extraCharacters.has(character) ? character : '?'));
}

async function imageData(source, { crop, type = 'image/jpeg', maxWidth = 480 } = {}) {
  const img = new Image();
  img.src = source;
  await img.decode();
  const region = crop ?? { x: 0, y: 0, width: img.naturalWidth, height: img.naturalHeight };
  const scale = Math.min(1, maxWidth / region.width);
  const canvas = document.createElement('canvas');
  canvas.width = Math.round(region.width * scale);
  canvas.height = Math.round(region.height * scale);
  const context = canvas.getContext('2d');
  if (type === 'image/jpeg') {
    context.fillStyle = '#fff';
    context.fillRect(0, 0, canvas.width, canvas.height);
  }
  context.drawImage(img, region.x, region.y, region.width, region.height, 0, 0, canvas.width, canvas.height);
  return { data: canvas.toDataURL(type, 0.82), ratio: canvas.height / canvas.width };
}

const formatValue = (value) => (Array.isArray(value) ? value.join(', ') : value);

export async function downloadSummary({ model, visit, sourceText }) {
  const JsPDF = await loadLibrary();
  const doc = new JsPDF({ unit: 'mm', format: 'a4' });
  const width = PAGE.width - 2 * PAGE.margin;
  let y = PAGE.margin;

  const photos = new Map();
  const photoFields = [...model.brief, ...model.sections.flatMap((section) => section.entries)]
    .map(({ field }) => field.image)
    .filter(Boolean);
  await Promise.all([...new Set(photoFields.map((photo) => photo.src))].map(async (src) => {
    photos.set(src, await imageData(src).catch(() => null));
  }));
  const logo = await imageData('/reonic_logo_mark.png', { crop: { x: 45, y: 52, width: 229, height: 57 }, type: 'image/png', maxWidth: 600 }).catch(() => null);

  const font = (size, style = 'normal', color = INK) => {
    doc.setFont('helvetica', style);
    doc.setFontSize(size);
    doc.setTextColor(...color);
  };
  const lineHeight = (size) => size * 0.3528 * 1.35;
  const wrap = (text, size, style, maxWidth) => {
    font(size, style);
    return doc.splitTextToSize(clean(text), maxWidth);
  };
  const ensure = (height) => {
    if (y + height <= PAGE.height - PAGE.margin - 8) return;
    doc.addPage();
    y = PAGE.margin;
  };
  const text = (lines, x, top, size, style, color) => {
    font(size, style, color);
    doc.text(lines, x, top + size * 0.3528, { baseline: 'alphabetic' });
  };
  const statusColor = (status) => (status === 'Conflicting' ? RED : AMBER);
  const answerSource = (field) => {
    const source = attentionStatuses.includes(field.status) ? field.status : sourceText(field);
    return [/^Simulated\b/.test(field.note ?? '') ? 'Simulated' : '', source].filter(Boolean).join(' · ');
  };

  // Header
  doc.setFillColor(...ACCENT);
  doc.rect(0, 0, PAGE.width, 3, 'F');
  if (logo) doc.addImage(logo.data, 'PNG', PAGE.margin, y, 26, 26 * logo.ratio);
  font(9.5);
  const kicker = 'Site visit summary';
  text(kicker, PAGE.width - PAGE.margin - doc.getTextWidth(kicker), y + 1, 9.5, 'normal', INK_2);
  y += 13;
  text(clean(visit.name), PAGE.margin, y, 22, 'bold');
  y += 11;
  text(clean(`${visit.address}   ·   visited ${visit.date}`), PAGE.margin, y, 10.5, 'normal', INK_2);
  y += 9;

  // Progress
  // Counted like the page: questions marked not needed are left out.
  const answers = [...model.brief, ...model.sections.flatMap((section) => section.entries)].filter(({ field }) => field.status !== 'Not applicable');
  const filled = answers.filter(({ field }) => !field.status).length;
  const attention = answers.filter(({ field }) => attentionStatuses.includes(field.status)).length;
  font(10.5, 'normal', INK);
  const parts = [[String(filled), 'bold', INK], [` of ${answers.length} answers filled,  `, 'normal', INK_2], [String(attention), 'bold', AMBER], [' need attention', 'normal', INK_2]];
  let x = PAGE.margin;
  for (const [part, style, color] of parts) {
    text(part, x, y, 10.5, style, color);
    font(10.5, style);
    x += doc.getTextWidth(part);
  }
  y += 7;
  doc.setFillColor(230, 232, 241);
  doc.roundedRect(PAGE.margin, y, width, 2, 1, 1, 'F');
  doc.setFillColor(...ACCENT);
  doc.roundedRect(PAGE.margin, y, width * (filled / answers.length), 2, 1, 1, 'F');
  doc.setFillColor(...AMBER_DOT);
  doc.roundedRect(PAGE.margin + width * (filled / answers.length) + 0.8, y, width * (attention / answers.length), 2, 1, 1, 'F');
  y += 10;

  const heading = (title, count) => {
    ensure(16);
    y += 2;
    text(clean(title), PAGE.margin, y, 13.5, 'bold');
    if (count) {
      font(13.5, 'bold');
      const after = PAGE.margin + doc.getTextWidth(clean(title)) + 3;
      text(count, after, y + 0.6, 10, 'bold', AMBER);
    }
    y += 8;
    doc.setDrawColor(...LINE);
    doc.setLineWidth(0.3);
    doc.line(PAGE.margin, y, PAGE.margin + width, y);
  };

  // What the customer wants: two columns of label, value and source.
  heading('What the customer wants');
  y += 3;
  const columnWidth = (width - 8) / 2;
  for (let i = 0; i < model.brief.length; i += 2) {
    const pair = model.brief.slice(i, i + 2).map((entry) => {
      const missing = attentionStatuses.includes(entry.field.status);
      const value = formatValue(entry.field.value) || 'No answer yet';
      const valueLines = wrap(value, 10.5, 'bold', columnWidth);
      const source = wrap(answerSource(entry.field), 8.5, missing ? 'bold' : 'normal', columnWidth);
      return { entry, missing, valueLines, source, height: 5 + valueLines.length * lineHeight(10.5) + source.length * lineHeight(8.5) };
    });
    const rowHeight = Math.max(...pair.map((item) => item.height)) + 3;
    ensure(rowHeight);
    pair.forEach((item, column) => {
      const left = PAGE.margin + column * (columnWidth + 8);
      text(clean(item.entry.short), left, y, 8.5, 'normal', INK_2);
      text(item.valueLines, left, y + 4.5, 10.5, 'bold', item.missing ? MUTED : INK);
      if (item.source.length) text(item.source, left, y + 4.5 + item.valueLines.length * lineHeight(10.5) + 0.8, 8.5, item.missing ? 'bold' : 'normal', item.missing ? AMBER : ACCENT);
    });
    y += rowHeight;
  }

  // To resolve
  y += 4;
  heading('To resolve', String(model.actionable.length));
  y += 3;
  for (const entry of model.actionable) {
    const label = wrap(entry.short ?? entry.label, 10, 'bold', width - 34);
    const note = wrap(entry.field.note ?? 'No answer recorded yet.', 9, 'normal', width - 34);
    const height = label.length * lineHeight(10) + note.length * lineHeight(9) + 3.5;
    ensure(height);
    doc.setFillColor(...statusColor(entry.field.status));
    doc.circle(PAGE.margin + 1.4, y + 1.9, 1, 'F');
    text(label, PAGE.margin + 5, y, 10, 'bold');
    text(note, PAGE.margin + 5, y + label.length * lineHeight(10) + 0.3, 9, 'normal', INK_2);
    font(8.5, 'bold');
    const status = clean(entry.field.status);
    text(status, PAGE.margin + width - doc.getTextWidth(status), y + 0.4, 8.5, 'bold', statusColor(entry.field.status));
    y += height;
  }

  // Every section, as a table: field, answer (with photo), status or source.
  const labelWidth = 56;
  const metaWidth = 34;
  const answerLeft = PAGE.margin + labelWidth + 4;
  const answerWidth = width - labelWidth - metaWidth - 8;
  for (const section of model.sections) {
    y += 5;
    const open = section.entries.filter(({ field }) => attentionStatuses.includes(field.status)).length;
    heading(section.name, open ? `${open} to resolve` : '');
    for (const entry of section.entries) {
      const { field } = entry;
      const needs = attentionStatuses.includes(field.status);
      const photo = field.image ? photos.get(field.image.src) : null;
      const photoWidth = photo ? 16 : 0;
      const textWidth = answerWidth - (photo ? photoWidth + 3 : 0);
      const label = wrap(entry.label, 9.5, 'bold', labelWidth - (needs ? 2.5 : 0));
      const value = formatValue(field.value);
      const valueLines = value ? wrap(value, 9.5, 'normal', textWidth) : [];
      const empty = !value && !field.note ? wrap({ 'Not applicable': 'Not applicable', 'Not recorded': 'Not recorded' }[field.status] ?? 'No answer', 9.5, 'normal', textWidth) : [];
      const noteLines = field.note ? wrap(field.note, 8.5, 'normal', textWidth) : [];
      const meta = answerSource(field);
      const metaLines = meta ? wrap(meta, 8, needs ? 'bold' : 'normal', metaWidth) : [];
      const answerHeight = (valueLines.length + empty.length) * lineHeight(9.5) + noteLines.length * lineHeight(8.5);
      const height = Math.max(label.length * lineHeight(9.5), answerHeight, photo ? photoWidth * photo.ratio : 0, metaLines.length * lineHeight(8)) + 5;
      ensure(height);
      if (needs) {
        doc.setFillColor(...AMBER_WASH);
        doc.rect(PAGE.margin, y, width, height, 'F');
        doc.setFillColor(...AMBER_DOT);
        doc.rect(PAGE.margin, y, 0.8, height, 'F');
      }
      const top = y + 2.5;
      text(label, PAGE.margin + (needs ? 2.5 : 0), top, 9.5, 'bold');
      let answerX = answerLeft;
      if (photo) {
        doc.addImage(photo.data, 'JPEG', answerLeft, top, photoWidth, photoWidth * photo.ratio);
        answerX += photoWidth + 3;
      }
      let answerY = top;
      if (valueLines.length) {
        text(valueLines, answerX, answerY, 9.5, 'normal', INK);
        answerY += valueLines.length * lineHeight(9.5);
      }
      if (empty.length) {
        text(empty, answerX, answerY, 9.5, 'normal', MUTED);
        answerY += empty.length * lineHeight(9.5);
      }
      if (noteLines.length) text(noteLines, answerX, answerY + 0.2, 8.5, 'normal', INK_2);
      if (metaLines.length) {
        font(8, needs ? 'bold' : 'normal');
        const metaX = PAGE.margin + width - Math.max(...metaLines.map((line) => doc.getTextWidth(line)));
        text(metaLines, metaX, top + 0.4, 8, needs ? 'bold' : 'normal', needs ? statusColor(field.status) : ACCENT);
      }
      y += height;
      doc.setDrawColor(...LINE);
      doc.line(PAGE.margin, y, PAGE.margin + width, y);
    }
  }

  // Signatures
  y += 5;
  heading('Signatures');
  y += 3;
  ensure(8);
  const count = model.signatures.length;
  text(`${count} signature ${count === 1 ? 'field is' : 'fields are'} left blank for the consultant to sign after review.`, PAGE.margin, y, 9.5, 'normal', INK_2);

  // Footer on every page
  const pages = doc.getNumberOfPages();
  const created = new Date().toLocaleDateString('en-GB', { day: 'numeric', month: 'short', year: 'numeric' });
  for (let page = 1; page <= pages; page += 1) {
    doc.setPage(page);
    font(8, 'normal', MUTED);
    doc.text(clean(`${visit.name} · site visit summary · created ${created}`), PAGE.margin, PAGE.height - 9);
    const label = `Page ${page} of ${pages}`;
    doc.text(label, PAGE.width - PAGE.margin - doc.getTextWidth(label), PAGE.height - 9);
  }

  const fileName = `${visit.name.toLowerCase().replace(/[^a-z0-9]+/g, '-')}-site-visit-summary.pdf`;
  doc.save(fileName);
  return fileName;
}
