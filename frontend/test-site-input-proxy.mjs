import assert from 'node:assert/strict';
import { spawn } from 'node:child_process';
import { once } from 'node:events';
import { createServer } from 'node:http';
import { fileURLToPath } from 'node:url';
import { test } from 'node:test';

test('the website forwards private uploads and the public listener exposes only the webhook', async (t) => {
  const seen = [];
  const api = createServer(async (request, response) => {
    const chunks = [];
    for await (const chunk of request) chunks.push(chunk);
    seen.push({ path: request.url, headers: request.headers, body: Buffer.concat(chunks).toString() });
    response.writeHead(200, {
      'Content-Type': 'text/plain',
      'Set-Cookie': 'input_session=test; Path=/api/input; HttpOnly; SameSite=Strict',
    }).end('ok');
  }).listen(0, '127.0.0.1');
  t.after(() => api.close());
  await once(api, 'listening');
  const frontend = spawn(process.execPath, [fileURLToPath(new URL('./server.mjs', import.meta.url))], {
    env: {
      ...process.env,
      VISITLENS_API_PORT: String(api.address().port),
      VISITLENS_PORT: '0',
      VISITLENS_WEBHOOK_PORT: '0',
    },
    stdio: ['ignore', 'pipe', 'inherit'],
  });
  t.after(() => frontend.kill());
  const origins = await new Promise((resolve, reject) => {
    const timeout = setTimeout(() => reject(new Error('The frontend test listeners could not start.')), 5000);
    let output = '';
    frontend.stdout.on('data', (chunk) => {
      output += chunk;
      const website = /VisitLens is running at (http:\/\/localhost:\d+)/.exec(output)?.[1];
      const webhook = /WhatsApp webhook only: (http:\/\/127\.0\.0\.1:\d+)/.exec(output)?.[1];
      if (website && webhook) {
        clearTimeout(timeout);
        resolve({ website, webhook });
      }
    });
  });
  const session = await fetch(`${origins.website}/api/input/session`, { method: 'POST' });
  assert.equal(session.status, 200);
  assert.match(session.headers.get('set-cookie'), /HttpOnly/);
  const files = new FormData();
  files.set('text', 'The heat pump is beside the garage.');
  const submissionPath = '/api/input/visits/becker/submissions';
  const submission = await fetch(origins.website + submissionPath, {
    method: 'POST',
    headers: { Cookie: 'input_session=test' },
    body: files,
  });
  assert.equal(submission.status, 200);
  assert.equal(seen.at(-1).headers.cookie, 'input_session=test');
  assert.match(seen.at(-1).body, /The heat pump is beside the garage\./);

  const webhook = '/api/whatsapp/webhook';
  assert.equal((await fetch(origins.website + webhook)).status, 404);
  assert.equal((await fetch(origins.webhook + submissionPath)).status, 404);
  assert.equal((await fetch(`${origins.webhook}/api/visits`)).status, 404);
  // Email intake routes are for the local website only, never through the public webhook tunnel.
  assert.equal((await fetch(`${origins.webhook}/api/input/email/unassigned`)).status, 404);
  const verifyPath = `${webhook}?hub.mode=subscribe&hub.challenge=123`;
  assert.equal((await fetch(origins.webhook + verifyPath)).status, 200);
  assert.equal(seen.at(-1).path, verifyPath);
  const payload = '{"entry":[{"sample":"ß"}]}\n';
  const event = await fetch(origins.webhook + webhook, {
    method: 'POST',
    headers: { 'X-Hub-Signature-256': 'sha256=test', 'Content-Type': 'application/json' },
    body: payload,
  });
  assert.equal(event.status, 200);
  assert.equal(seen.at(-1).headers['x-hub-signature-256'], 'sha256=test');
  assert.equal(seen.at(-1).body, payload);
});
