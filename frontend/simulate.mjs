// Plays the recorded pipeline run against a running VisitLens server, the same way the real
// pipeline will: one POST to /api/updates per step. Open http://localhost:3000/visits/becker?live first.
//
//   node simulate.mjs                      every step, 2.5 s apart
//   node simulate.mjs --delay 1000         faster
//   node simulate.mjs --url http://localhost:3100

import { visitSimulation } from './simulation.js';

const argument = (name, fallback) => {
  const index = process.argv.indexOf(`--${name}`);
  return index > 0 ? process.argv[index + 1] : fallback;
};
const base = argument('url', `http://localhost:${process.env.VISITLENS_PORT ?? 3000}`);
const delay = Number(argument('delay', 2500));
const wait = (ms) => new Promise((resolve) => { setTimeout(resolve, ms); });

for (const [index, update] of visitSimulation.entries()) {
  const response = await fetch(`${base}/api/updates`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(update),
  });
  const reply = await response.json();
  if (!response.ok) {
    console.error(`Step ${index + 1} was refused: ${reply.error}`);
    process.exit(1);
  }
  console.log(`${String(index + 1).padStart(2)}/${visitSimulation.length}  ${update.stage}: ${update.message}`);
  if (index < visitSimulation.length - 1) await wait(delay);
}
