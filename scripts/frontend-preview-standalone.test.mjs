import assert from 'node:assert/strict';
import { once } from 'node:events';
import { createServer } from 'node:http';
import test from 'node:test';
import { proxyStandaloneApi } from './frontend-preview-standalone.mjs';

test('standalone proxy streams public APIs with business tokens and isolates platform cookies', async () => {
  const received = [];
  const source = createServer(async (req, res) => {
    const body = [];
    for await (const chunk of req) body.push(chunk);
    received.push({ path: req.url, headers: req.headers, body: Buffer.concat(body).toString() });
    if (req.url.includes('stream')) {
      res.writeHead(200, { 'content-type': 'text/plain', 'set-cookie': 'session=wrong; Path=/' });
      res.write('first');
      setTimeout(() => res.end('second'), 50);
    } else if (req.headers.range) {
      res.writeHead(206, { 'content-range': 'bytes 0-2/6', 'content-length': '3', 'content-type': 'application/octet-stream' });
      res.end('abc');
    } else {
      res.writeHead(req.url.includes('conflict') ? 409 : 200, { 'content-type': 'application/json', 'set-cookie': 'session=wrong; Path=/' });
      res.end(JSON.stringify({ ok: true }));
    }
  });
  source.listen(0, '127.0.0.1'); await once(source, 'listening');
  const app = { base: '/__preview/apps/prototype-proposal/', apiOrigin: `http://127.0.0.1:${source.address().port}` };
  const preview = createServer((req, res) => {
    if (req.headers.cookie !== 'session=preview-user') { res.writeHead(403); res.end(); return; }
    if (!proxyStandaloneApi(req, res, app)) { res.writeHead(404); res.end(); }
  });
  preview.listen(0, '127.0.0.1'); await once(preview, 'listening');
  const base = `http://127.0.0.1:${preview.address().port}${app.base}`;
  const headers = { cookie: 'session=preview-user', authorization: 'Bearer school-business-token',
    'x-forwarded-host': 'forged-host', 'x-forwarded-proto': 'https', forwarded: 'for=forged' };
  try {
    assert.equal((await fetch(`${base}api/v1/projects/`)).status, 403);
    assert.equal(received.length, 0);
    const response = await fetch(`${base}api/v1/proposals/?q=%E6%B5%8B%E8%AF%95`, {
      method: 'PATCH', headers: { ...headers, 'content-type': 'multipart/form-data; boundary=sample' }, body: '--sample\r\nbody\r\n--sample--',
    });
    assert.equal(response.status, 200);
    assert.equal(response.headers.get('set-cookie'), null);
    assert.equal(response.headers.get('cache-control'), 'no-store');
    assert.equal(received[0].path, '/api/v1/proposals/?q=%E6%B5%8B%E8%AF%95');
    assert.equal(received[0].body, '--sample\r\nbody\r\n--sample--');
    assert.equal(received[0].headers.authorization, 'Bearer school-business-token');
    for (const name of ['cookie', 'forwarded', 'x-forwarded-host', 'x-forwarded-proto']) assert.equal(received[0].headers[name], undefined);
    const stream = await fetch(`${base}api/v1/speech/stream/`, { headers });
    const reader = stream.body.getReader();
    assert.equal(new TextDecoder().decode((await reader.read()).value), 'first');
    assert.equal(new TextDecoder().decode((await reader.read()).value), 'second');
    assert.equal((await reader.read()).done, true);
    const range = await fetch(`${base}api/v1/attachments/example/content/`, { headers: { ...headers, range: 'bytes=0-2' } });
    assert.equal(range.status, 206); assert.equal(range.headers.get('content-range'), 'bytes 0-2/6'); assert.equal(await range.text(), 'abc');
    assert.equal((await fetch(`${base}api/v1/conflict/`, { headers })).status, 409);
    const count = received.length;
    for (const suffix of ['api/internal/permissions/', 'api/v1/%252e%252e/internal/', 'api/v1/%5cprivate']) {
      assert.equal((await fetch(base + suffix, { headers })).status, 404);
    }
    assert.equal(received.length, count);
  } finally {
    for (const server of [preview, source]) { server.closeAllConnections(); await new Promise(resolve => server.close(resolve)); }
  }
});

test('proposal refresh cookie is whitelisted and scoped to its preview path', async () => {
  let received;
  const source = createServer((req, res) => {
    received = req.headers;
    res.writeHead(200, { 'content-type': 'application/json', 'set-cookie': [
      'mj_proposal_refresh=rotated; Path=/; Domain=school.hzmaijie.com; Secure; HttpOnly; SameSite=Lax; Max-Age=604800',
      'mj_auth_token=never-forward; Path=/',
    ] });
    res.end('{}');
  });
  source.listen(0, '127.0.0.1'); await once(source, 'listening');
  const app = { id: 'prototype-proposal', base: '/__preview/apps/prototype-proposal/', apiOrigin: `http://127.0.0.1:${source.address().port}` };
  const preview = createServer((req, res) => proxyStandaloneApi(req, res, app));
  preview.listen(0, '127.0.0.1'); await once(preview, 'listening');
  try {
    const response = await fetch(`http://127.0.0.1:${preview.address().port}${app.base}api/v1/auth/refresh/`, {
      method: 'POST', headers: { cookie: 'mj_auth_token=platform-secret; mj_frontend_preview=access; mj_proposal_refresh=previous',
        origin: 'https://oa.hzmaijie.com:4433', 'x-auth-client': 'cookie-v1', 'sec-fetch-site': 'same-origin' }, body: '{}',
    });
    assert.equal(received.cookie, 'mj_proposal_refresh=previous');
    assert.equal(received.origin, 'https://oa.hzmaijie.com:4433');
    assert.equal(received['x-auth-client'], 'cookie-v1');
    const cookie = response.headers.get('set-cookie');
    assert.match(cookie, /mj_proposal_refresh=rotated/);
    assert.match(cookie, /Path=\/__preview\/apps\/prototype-proposal\//);
    assert.match(cookie, /HttpOnly/); assert.match(cookie, /Secure/);
    assert.doesNotMatch(cookie, /Domain=|platform-secret|never-forward/);
  } finally {
    for (const server of [preview, source]) { server.closeAllConnections(); await new Promise(resolve => server.close(resolve)); }
  }
});
