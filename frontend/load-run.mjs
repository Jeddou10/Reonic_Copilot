// Show a pipeline run on the visit page: read its filled_checklist.json, turn it into updates
// (run-adapter.js) and post them to a running server.mjs.
//
//   node load-run.mjs <run>            <run> is a run folder (out/runs/<visit>/<time>), a visit's
//                                      runs folder (the newest run is used) or a JSON file
//   --url http://localhost:3000        the server (default: VISITLENS_PORT or 3000)
//   --delay 600                        ms between updates, so the page fills step by step
//   --checklist <file>                 the checklist the run answered (default: from the test
//                                      visit, else data/raw/checklist/checklist.example.en.json)
//   --dry-run                          print the updates instead of posting them
//
// Then open the visit page with ?live; the script prints which one.

import { existsSync, readFileSync, readdirSync, statSync } from 'node:fs';
import { basename, dirname, join, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';
import { updatesFromRun } from './run-adapter.js';
import { visits } from './visits.js';

const here = dirname(fileURLToPath(import.meta.url));
const root = resolve(here, '..');
const args = process.argv.slice(2);
const option = (name, fallback) => {
  const index = args.indexOf(`--${name}`);
  return index >= 0 ? args[index + 1] : fallback;
};
// The one argument that is neither an option nor an option's value.
const withValue = ['--url', '--delay', '--checklist'];
const target = args.find((arg, index) => !arg.startsWith('--') && !withValue.includes(args[index - 1]));
if (!target) {
  console.error('Usage: node load-run.mjs <run folder | runs folder | filled_checklist.json> [--url ...] [--delay ms] [--checklist file] [--dry-run]');
  process.exit(2);
}

// The filled checklist: the file itself, a run folder, or the newest run in a visit's folder.
function findRunFile(path) {
  const full = resolve(path);
  if (!existsSync(full)) throw new Error(`Not found: ${full}`);
  if (statSync(full).isFile()) return full;
  if (existsSync(join(full, 'filled_checklist.json'))) return join(full, 'filled_checklist.json');
  const runs = readdirSync(full).filter((name) => existsSync(join(full, name, 'filled_checklist.json'))).sort();
  if (!runs.length) throw new Error(`No filled_checklist.json in ${full} or its run folders.`);
  return join(full, runs.at(-1), 'filled_checklist.json');
}

const readJson = (file) => JSON.parse(readFileSync(file, 'utf8'));
const runFile = findRunFile(target);
const filled = readJson(runFile);
const testVisitFile = join(root, 'data', 'testcases', filled.visitId ?? '', 'visit.json');
const testVisit = existsSync(testVisitFile) ? readJson(testVisitFile) : null;

const exampleChecklist = join(root, 'data', 'raw', 'checklist', 'checklist.example.en.json');
const checklistFile = resolve(option('checklist', testVisit?.checklist ? join(root, testVisit.checklist) : exampleChecklist));
const template = readJson(checklistFile);
if (resolve(checklistFile) !== resolve(exampleChecklist)) {
  console.warn('Note: this run answers another checklist. The page groups items for the example checklist only, so some fields may show under "Other fields".');
}

// The page to open: the visit whose transcript the run used (the quotes point into it).
const transcriptName = testVisit?.transcript ? basename(testVisit.transcript, '.json') : null;
const page = visits.find((visit) => visit.transcript && visit.transcript === transcriptName);

const { updates, warnings, counts } = updatesFromRun(filled, template);
for (const warning of warnings) console.warn(`Warning: ${warning}`);

if (args.includes('--dry-run')) {
  console.log(JSON.stringify(updates, null, 2));
  process.exit(0);
}

const base = option('url', `http://localhost:${process.env.VISITLENS_PORT ?? 3000}`);
const delay = Number(option('delay', 600));
const sleep = (ms) => new Promise((done) => setTimeout(done, ms));

console.log(`Run: ${runFile}`);
console.log(`${counts.filled} answered, ${counts.toCheck} to check, ${counts.skippedSignatures} signatures left empty.`);
if (page) console.log(`Open ${base}/visits/${page.id}?live to watch it.`);
else console.log(`Open a visit page with ?live. No page uses this run's transcript${transcriptName ? ` (${transcriptName})` : ''}, so quotes may not match.`);

for (const update of updates) {
  const response = await fetch(`${base}/api/updates`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(update),
  }).catch((error) => {
    console.error(`Could not reach ${base}: ${error.message}. Start the server first (npm start).`);
    process.exit(1);
  });
  if (!response.ok) {
    console.error(`The server refused a ${update.type} update: ${response.status} ${await response.text()}`);
    process.exit(1);
  }
  console.log(`sent ${update.type}${update.message ? `: ${update.message}` : ''}`);
  await sleep(delay);
}
