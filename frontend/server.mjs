import { createServer, request as httpRequest } from 'node:http';
import { createReadStream } from 'node:fs';
import { stat } from 'node:fs/promises';
import { extname } from 'node:path';

const dataFolder = '../data/raw';
const publicFiles = new Map([
  ['/site-assistant.js', 'site-assistant.js'],
  ['/', 'board.html'],
  ['/board.css', 'board.css'],
  ['/board.js', 'board.js'],
  ['/board-data.js', 'board-data.js'],
  ['/visits.js', 'visits.js'],
  ['/visit-store.js', 'visit-store.js'],
  ['/checklist-model.js', 'checklist-model.js'],
  ['/checklist-overview.js', 'checklist-overview.js'],
  ['/index.html', 'index.html'],
  ['/styles.css', 'styles.css'],
  ['/theme.css', 'theme.css'],
  ['/theme.js', 'theme.js'],
  ['/app.js', 'app.js'],
  ['/house-model.js', 'house-model.js'],
  ['/visit-data.js', 'visit-data.js'],
  ['/visit-updates.js', 'visit-updates.js'],
  ['/simulation.js', 'simulation.js'],
  ['/checklist-layout.js', 'checklist-layout.js'],
  ['/component-summaries.js', 'component-summaries.js'],
  ['/pdf-summary.js', 'pdf-summary.js'],
  ['/run-adapter.js', 'run-adapter.js'],
  ['/api-client.js', 'api-client.js'],
  ['/fake-extract.js', 'fake-extract.js'],
  ['/upload-files.js', 'upload-files.js'],
  ['/site-inputs.js', 'site-inputs.js'],
  ['/channel-inbox.js', 'channel-inbox.js'],
  ['/email-inbox.js', 'email-inbox.js'],
  ['/text-summary.js', 'text-summary.js'],
  ['/summary-disclosure.js', 'summary-disclosure.js'],
  ['/reonic_logo.png', 'reonic_logo.png'],
  ['/reonic_logo_mark.png', 'reonic_logo_mark.png'],
  ['/visitlens-logo.svg', 'visitlens-logo.svg'],
  ['/vendor/jspdf.umd.min.js', 'vendor/jspdf.umd.min.js'],
  ['/data/checklist.json', `${dataFolder}/checklist/checklist.example.en.json`],
  ['/data/transcript-1.json', `${dataFolder}/transcripts/transcript-1.json`],
  ['/data/transcript-2.json', `${dataFolder}/transcripts/transcript-2.json`],
  ['/data/transcript-3.json', `${dataFolder}/transcripts/transcript-3.json`],
]);
const mimeTypes = {
  '.html': 'text/html; charset=utf-8',
  '.css': 'text/css; charset=utf-8',
  '.js': 'text/javascript; charset=utf-8',
  '.json': 'application/json; charset=utf-8',
  '.jpeg': 'image/jpeg',
  '.jpg': 'image/jpeg',
  '.png': 'image/png',
  '.svg': 'image/svg+xml',
  '.webp': 'image/webp',
};

/* ---------- pipeline updates ----------
   POST /api/updates   the pipeline sends one update, or a list of them (format in UPDATES.md)
   GET  /api/updates   every update since the last reset
   GET  /api/stream    the page listens here (server-sent events)
   The page checks each update against the checklist and ignores the ones it cannot use. */

const MAX_BODY = 2 * 1024 * 1024;
const UPDATE_TYPES = new Set(['reset', 'update', 'complete']);
let log = [];
let sequence = 0;
const listeners = new Set();

function sendEvent(response, update) {
  response.write(`id: ${update.seq}\ndata: ${JSON.stringify(update)}\n\n`);
}

function json(response, status, body) {
  const text = JSON.stringify(body);
  response.writeHead(status, { 'Content-Type': mimeTypes['.json'], 'Content-Length': Buffer.byteLength(text) }).end(text);
}

async function readBody(request) {
  let size = 0;
  const chunks = [];
  for await (const chunk of request) {
    size += chunk.length;
    if (size > MAX_BODY) throw Object.assign(new Error('The update is larger than 2 MB.'), { status: 413 });
    chunks.push(chunk);
  }
  return Buffer.concat(chunks).toString('utf8');
}

async function receiveUpdates(request, response) {
  if (!String(request.headers['content-type']).startsWith('application/json')) {
    json(response, 415, { error: 'Send the update as JSON (Content-Type: application/json).' });
    return;
  }
  let body;
  try {
    body = JSON.parse(await readBody(request));
  } catch (error) {
    json(response, error.status ?? 400, { error: error.status ? error.message : 'The body is not valid JSON.' });
    return;
  }
  const updates = Array.isArray(body) ? body : [body];
  const invalid = updates.findIndex((update) => !update || typeof update !== 'object' || !UPDATE_TYPES.has(update.type));
  if (invalid >= 0) {
    json(response, 400, { error: `Update ${invalid}: "type" must be one of ${[...UPDATE_TYPES].join(', ')}.` });
    return;
  }
  const stored = updates.map((update) => {
    const entry = { ...update, seq: ++sequence, receivedAt: new Date().toISOString() };
    if (entry.type === 'reset') log = [];
    log.push(entry);
    for (const listener of listeners) sendEvent(listener, entry);
    return entry.seq;
  });
  json(response, 202, { accepted: stored.length, seq: stored });
}

function stream(request, response) {
  response.writeHead(200, {
    'Content-Type': 'text/event-stream; charset=utf-8',
    'Cache-Control': 'no-cache',
    Connection: 'keep-alive',
  });
  // On reconnect the browser sends the last id it saw, so it gets only what it missed.
  const since = Number(request.headers['last-event-id'] ?? 0);
  response.write('retry: 2000\n\n');
  for (const update of log) if (update.seq > since) sendEvent(response, update);
  listeners.add(response);
  const keepAlive = setInterval(() => response.write(': keep-alive\n\n'), 25000);
  request.on('close', () => {
    clearInterval(keepAlive);
    listeners.delete(response);
  });
}

/* ---------- the copilot API (backend/src/copilot/api) on the same origin ----------
   /api/health, /api/visits and /api/visits/* are forwarded as they are (multipart uploads and photo
   bytes are streamed, not buffered), so the pages use relative URLs and need no CORS. Another API
   address: VISITLENS_API=http://127.0.0.1:8001 node server.mjs. /api/updates and /api/stream stay here. */

const API = new URL(process.env.VISITLENS_API ?? 'http://127.0.0.1:8000');
const isApiPath = (path) => path === '/api/health' || path === '/api/visits' || path.startsWith('/api/visits/');

function proxy(request, response) {
  const headers = { ...request.headers, host: API.host };
  delete headers.connection;
  const upstream = httpRequest({
    protocol: API.protocol, hostname: API.hostname, port: API.port, method: request.method, path: request.url, headers,
  }, (reply) => {
    response.writeHead(reply.statusCode, reply.headers);
    reply.pipe(response);
  });
  upstream.on('error', () => {
    if (response.headersSent) {
      response.destroy();
      return;
    }
    json(response, 502, { detail: `The copilot API is not running at ${API.origin} (start it in backend/ with “uv run uvicorn copilot.api:app --port ${API.port || 80}”).` });
  });
  request.on('aborted', () => upstream.destroy());
  request.pipe(upstream);
}

function photoName(path) {
  if (!path.startsWith('/photos/')) return null;
  let name;
  try {
    name = decodeURIComponent(path.slice('/photos/'.length));
  } catch {
    return null;
  }
  return /^[A-Za-z0-9][A-Za-z0-9 ._()-]*\.(?:jpe?g|png|webp)$/i.test(name) ? [path, name] : null;
}

const apiPort = Number(process.env.VISITLENS_API_PORT ?? 8000);
const MAX_UPLOAD_BODY = 17 * 1024 * 1024;
const MAX_WEBHOOK_BODY = 1024 * 1024;
const REQUEST_HEADERS = ['content-type', 'content-length', 'range'];
const RESPONSE_HEADERS = [
  'content-type', 'content-length', 'cache-control', 'accept-ranges', 'content-range',
  'content-disposition', 'x-content-type-options', 'set-cookie',
];

function selectedHeaders(headers, names) {
  return Object.fromEntries(names.filter((name) => headers[name] !== undefined).map((name) => [name, headers[name]]));
}

function proxyInput(request, response, path, extraHeaders, bodyLimit) {
  const length = request.headers['content-length'];
  if (bodyLimit !== undefined && Number(length) > bodyLimit) {
    return json(response, 413, { detail: 'The request is too large.' });
  }
  const headers = selectedHeaders(request.headers, [...REQUEST_HEADERS, ...extraHeaders]);
  const upstream = httpRequest({ hostname: '127.0.0.1', port: apiPort, method: request.method, path, headers }, (result) => {
    response.writeHead(result.statusCode, selectedHeaders(result.headers, RESPONSE_HEADERS));
    result.on('error', () => response.destroy());
    result.pipe(response);
  });
  upstream.setTimeout(30000, () => upstream.destroy());
  upstream.on('error', () => {
    if (response.writableEnded) return;
    if (response.headersSent) response.destroy();
    else json(response, 503, { detail: 'The site input service is unavailable.' });
  });
  response.on('close', () => upstream.destroy());
  request.on('error', () => upstream.destroy());
  if (length === undefined && bodyLimit !== undefined) {
    let bytes = 0;
    request.on('data', (chunk) => {
      bytes += chunk.length;
      if (bytes <= bodyLimit || response.writableEnded) return;
      request.unpipe(upstream);
      if (response.headersSent) response.destroy();
      else json(response, 413, { detail: 'The request is too large.' });
      upstream.destroy();
    });
  }
  request.pipe(upstream);
}

function websiteInput(request, response, path) {
  const { method, headers, socket } = request;
  const hosts = [`localhost:${socket.localPort}`, `127.0.0.1:${socket.localPort}`];
  if (!hosts.includes(headers.host) || (headers.origin && headers.origin !== `http://${headers.host}`)) {
    return json(response, 403, { detail: 'Open the visit on the local website.' });
  }
  const visitPath = /^\/api\/input\/visits\/[a-z0-9-]+\/(submissions|link|submissions\/[a-zA-Z0-9_-]+\/media)$/.exec(path)?.[1];
  if (method === 'POST' && (path === '/api/input/session' || ['link', 'submissions'].includes(visitPath))) {
    return proxyInput(request, response, path, ['cookie'], visitPath === 'submissions' ? MAX_UPLOAD_BODY : undefined);
  }
  if ((method === 'GET' && visitPath === 'submissions') || (['GET', 'HEAD'].includes(method) && visitPath?.endsWith('/media'))) {
    return proxyInput(request, response, path, ['cookie']);
  }
  // Email intake: a visit's name and address for matching, and the emails that matched no visit.
  if (method === 'POST' && (/^\/api\/input\/visits\/[a-z0-9-]+\/profile$/.test(path) || /^\/api\/input\/email\/[0-9a-f]{32}\/assign$/.test(path))) {
    return proxyInput(request, response, path, ['cookie']);
  }
  if (method === 'GET' && path === '/api/input/email/unassigned') return proxyInput(request, response, path, ['cookie']);
  return json(response, 404, { detail: 'Unknown site input endpoint.' });
}

const server = createServer(async (request, response) => {
  const path = new URL(request.url, 'http://localhost').pathname;
  if (path.startsWith('/api/input/')) return websiteInput(request, response, path);
  if (path === '/api/updates' && request.method === 'POST') return receiveUpdates(request, response);
  if (path === '/api/updates' && request.method === 'GET') return json(response, 200, log);
  if (path === '/api/stream' && request.method === 'GET') return stream(request, response);
  if (isApiPath(path)) return proxy(request, response);

  if (!['GET', 'HEAD'].includes(request.method)) {
    response.writeHead(405, { Allow: 'GET, HEAD' }).end();
    return;
  }
  // Any photo in data/raw/images by its plain file name (what the pipeline's evidence names).
  // No slashes or backslashes, even encoded, so nothing outside that folder can be reached.
  const photo = photoName(path);
  // Every visit page is the same document; app.js reads the visit id from the path.
  const visitPage = /^\/visits\/[a-z0-9-]+\/?$/.test(path);
  const file = photo ? `${dataFolder}/images/${photo[1]}` : visitPage ? 'index.html' : publicFiles.get(path);
  if (!file) {
    response.writeHead(404).end();
    return;
  }
  const fileUrl = new URL(file, import.meta.url);
  const info = await stat(fileUrl).catch(() => null);
  if (!info?.isFile()) {
    response.writeHead(404).end();
    return;
  }
  response.writeHead(200, {
    'Content-Type': mimeTypes[extname(file).toLowerCase()] ?? 'application/octet-stream',
    'Content-Length': info.size,
    'X-Content-Type-Options': 'nosniff',
    // Always check for a newer file, so an edit shows on the next reload.
    'Cache-Control': 'no-cache',
  });
  if (request.method === 'HEAD') {
    response.end();
    return;
  }
  const fileStream = createReadStream(fileUrl);
  fileStream.on('error', () => response.destroy());
  response.on('close', () => fileStream.destroy());
  fileStream.pipe(response);
});

const port = Number(process.env.VISITLENS_PORT ?? 3000);
server.listen(port, 'localhost', () => {
  console.log(`VisitLens is running at http://localhost:${server.address().port}`);
  console.log(`Pipeline updates: POST http://localhost:${server.address().port}/api/updates`);
  console.log(`Copilot API: /api/visits is forwarded to ${API.origin} (VISITLENS_API)`);
});

if (process.env.VISITLENS_WEBHOOK_PORT) {
  const webhook = createServer((request, response) => {
    let url;
    try {
      url = new URL(request.url, 'http://localhost');
    } catch {
      return json(response, 400, { detail: 'Invalid webhook URL.' });
    }
    if (url.pathname !== '/api/whatsapp/webhook' || !['GET', 'POST'].includes(request.method)) {
      return json(response, 404, { detail: 'Unknown webhook endpoint.' });
    }
    return proxyInput(request, response, url.pathname + url.search, ['x-hub-signature-256'],
      request.method === 'POST' ? MAX_WEBHOOK_BODY : undefined);
  });
  webhook.listen(Number(process.env.VISITLENS_WEBHOOK_PORT), '127.0.0.1', () => {
    console.log(`WhatsApp webhook only: http://127.0.0.1:${webhook.address().port}/api/whatsapp/webhook`);
  });
}
