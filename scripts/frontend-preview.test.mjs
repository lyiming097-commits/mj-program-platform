import assert from 'node:assert/strict';
import { spawn } from 'node:child_process';
import { once } from 'node:events';
import { copyFile, mkdir, mkdtemp, rm, writeFile } from 'node:fs/promises';
import { createServer, request as httpRequest } from 'node:http';
import os from 'node:os';
import path from 'node:path';
import test from 'node:test';
import { loadPreviewAllowedUserIds } from './frontend-preview-access.mjs';

async function upgradeStatus(url, cookie) {
  return new Promise((resolve, reject) => {
    const request = httpRequest(url, { headers: { cookie, connection: 'Upgrade', upgrade: 'websocket' } });
    request.on('upgrade', (response, socket) => { socket.destroy(); resolve(response.statusCode); });
    request.on('response', response => { response.resume(); resolve(response.statusCode); });
    request.on('error', reject);
    request.end();
  });
}

for (const previewGrant of [false, true]) test(`preview access follows Auth effective identity (explicit grant: ${previewGrant})`, { timeout: 20000 }, async () => {
  const directory = await mkdtemp(path.join(os.tmpdir(), 'frontend-preview-auth-'));
  const module = { id: 'warehouse-management', label: '仓储管理', icon: 'Warehouse', path: '/warehouse-management/', status: 'active' };
  const auth = createServer((req, res) => {
    assert.equal(req.url, '/api/auth/session/validate');
    const cookie = req.headers.cookie || '';
    const identities = {
      'session=administrator': { userId: 'administrator', canUseSystemAdmin: true },
      'session=ordinary': { userId: 'ordinary', name: 'Approved reviewer', canUseSystemAdmin: false },
      'session=reviewer': { userId: 'reviewer', canUseSystemAdmin: false },
      'session=reviewer-proxy-other': { userId: 'ordinary', actorUserId: 'reviewer', isProxying: true },
      'session=admin-proxy-other': { userId: 'ordinary', actorUserId: 'administrator', isProxying: true, canUseSystemAdmin: false },
      'session=proxy-reviewer': { userId: 'reviewer', actorUserId: 'administrator', isProxying: true, canUseSystemAdmin: false },
      'session=disabled': { userId: 'reviewer', canUseSystemAdmin: false },
      'session=expired': { userId: 'reviewer', canUseSystemAdmin: false },
    };
    const status = cookie === 'session=disabled' ? 403 : cookie === 'session=expired' || !identities[cookie] ? 401 : 200;
    res.writeHead(status, { 'content-type': 'application/json' });
    res.end(JSON.stringify(identities[cookie] || {}));
  });
  let child;
  try {
    await mkdir(path.join(directory, 'scripts'));
    await copyFile(new URL('./frontend-preview.mjs', import.meta.url), path.join(directory, 'scripts/frontend-preview.mjs'));
    await copyFile(new URL('./frontend-preview-access.mjs', import.meta.url), path.join(directory, 'scripts/frontend-preview-access.mjs'));
    await copyFile(new URL('./frontend-preview-standalone.mjs', import.meta.url), path.join(directory, 'scripts/frontend-preview-standalone.mjs'));
    await copyFile(new URL('./after-sales-history-preview.mjs', import.meta.url), path.join(directory, 'scripts/after-sales-history-preview.mjs'));
    if (previewGrant) {
      await mkdir(path.join(directory, '.runtime'));
      await writeFile(path.join(directory, '.runtime/frontend-preview.json'), JSON.stringify({ allowedUserIds: ['reviewer'] }));
    }
    await mkdir(path.join(directory, 'frontend/node_modules/.bin'), { recursive: true });
    await writeFile(path.join(directory, 'frontend/node_modules/.bin/vite'), `#!/usr/bin/env node
const http = require('node:http');
const server = http.createServer((req, res) => res.end('isolated preview frontend'));
server.on('upgrade', (req, socket) => socket.write('HTTP/1.1 101 Switching Protocols\\r\\nConnection: Upgrade\\r\\nUpgrade: websocket\\r\\n\\r\\n'));
server.listen(Number(process.argv[process.argv.indexOf('--port') + 1]), '127.0.0.1');
`, { mode: 0o755 });
    await writeFile(path.join(directory, 'scripts/frontend-preview-apps.py'), `print(${JSON.stringify(JSON.stringify([
      { id: module.id, name: module.label, base: module.path, routes: [{ path: module.path }], pendingModule: module },
      { id: 'portal', name: '门户', base: '/', directory: 'frontend', routes: [{ path: '/' }], pendingModule: null },
      { id: 'prototype-proposal', name: '校方预览', base: '/__preview/apps/prototype-proposal/', directory: 'frontend',
        routes: [{ path: '/__preview/apps/prototype-proposal/' }], apiOrigin: 'http://127.0.0.1:9', pendingModule: null },
    ]))})\n`);
    auth.listen(0, '127.0.0.1');
    await once(auth, 'listening');
    // Reserve an available port before launching the isolated service.
    const reservation = createServer();
    reservation.listen(0, '127.0.0.1');
    await once(reservation, 'listening');
    const port = reservation.address().port;
    await new Promise(resolve => reservation.close(resolve));
    const viteReservation = createServer();
    viteReservation.listen(0, '127.0.0.1');
    await once(viteReservation, 'listening');
    const vitePort = viteReservation.address().port;
    await new Promise(resolve => viteReservation.close(resolve));
    child = spawn(process.execPath, [path.join(directory, 'scripts/frontend-preview.mjs')], {
      env: { ...process.env, FRONTEND_PREVIEW_HOST: '127.0.0.1', FRONTEND_PREVIEW_PORT: String(port), FRONTEND_PREVIEW_VITE_PORT_START: String(vitePort), FRONTEND_PREVIEW_AUTH_ORIGIN: `http://127.0.0.1:${auth.address().port}` },
      stdio: ['ignore', 'pipe', 'pipe'],
    });
    await new Promise((resolve, reject) => {
      child.stdout.on('data', chunk => { if (String(chunk).includes('Frontend preview listening')) resolve(); });
      child.stderr.on('data', chunk => reject(new Error(String(chunk))));
      child.once('exit', code => reject(new Error(`Preview exited: ${code}`)));
    });
    const endpoint = `http://127.0.0.1:${port}/__preview/modules`;
    assert.equal((await fetch(endpoint)).status, 401);
    assert.equal((await fetch(endpoint, { headers: { cookie: 'session=ordinary' } })).status, 403);
    const authorized = await fetch(endpoint, { headers: { cookie: 'session=administrator' } });
    assert.equal(authorized.status, 200);
    assert.equal(authorized.headers.get('cache-control'), 'no-store');
    assert.deepEqual(await authorized.json(), { items: [module] });
    assert.equal((await fetch(endpoint)).status, 401, 'an administrator request must not authorize other sessions');

    const start = `http://127.0.0.1:${port}/__preview/start?app=portal`;
    const signedOut = await fetch(start, { redirect: 'manual' });
    assert.equal(signedOut.status, 401);
    assert.equal(signedOut.headers.get('location'), null, 'login must not silently lose the requested preview');
    assert.equal(signedOut.headers.get('set-cookie'), null, 'no preview cookie before authorization');
    const loginPage = await signedOut.text();
    assert.match(loginPage, /href="\/auth\/" target="_blank" rel="noopener"/);
    assert.match(loginPage, /href="\/__preview\/start\?app=portal"/);
    const ordinary = await fetch(start, { headers: { cookie: 'session=ordinary' }, redirect: 'manual' });
    assert.equal(ordinary.status, 403);
    assert.equal(ordinary.headers.get('set-cookie'), null);
    const deniedPage = await ordinary.text();
    assert.match(deniedPage, /当前账号已登录，但没有前端预览访问资格/);
    assert.doesNotMatch(deniedPage, /请先登录|登录完成，继续预览/);
    assert.match(deniedPage, /href="\/">返回正式首页<\/a>/);
    const entry = await fetch(start, { headers: { cookie: 'session=administrator', 'sec-fetch-site': 'cross-site' }, redirect: 'manual' });
    assert.equal(entry.status, 200, 'land on a same-origin document before using Strict cookies');
    assert.equal(entry.headers.get('location'), null);
    assert.equal(entry.headers.get('cache-control'), 'no-store');
    assert.match(entry.headers.get('set-cookie'), /mj_frontend_preview=workspace; Path=\/; Max-Age=28800; Secure; HttpOnly; SameSite=Strict/);
    assert.match(await entry.text(), /href="\/">进入预览<\/a>/);
    const invalid = await fetch(start.replace('portal', 'missing'), { redirect: 'manual' });
    assert.equal(invalid.status, 404);

    for (const [cookie, expected] of [
      ['session=reviewer', previewGrant ? 200 : 403],
      ['session=proxy-reviewer', previewGrant ? 200 : 403],
      ['session=reviewer-proxy-other', 403], ['session=admin-proxy-other', 403],
      ['session=disabled', 403], ['session=expired', 401],
      ['mj_frontend_preview=workspace; userId=reviewer', 401],
    ]) {
      const response = await fetch(start, { headers: { cookie }, redirect: 'manual' });
      assert.equal(response.status, expected, cookie);
      assert.equal(Boolean(response.headers.get('set-cookie')), expected === 200, cookie);
      const modules = await fetch(endpoint, { headers: { cookie } });
      assert.equal(modules.status, expected, cookie);
      const authorization = await fetch(endpoint.replace('modules', 'authorize'), { headers: { cookie } });
      assert.equal(authorization.status, expected === 200 ? 204 : expected, cookie);
    }
    assert.equal((await fetch(`${start}&userId=reviewer`, { headers: { cookie: 'session=ordinary' } })).status, 403);
    const schoolStart = start.replace('portal', 'prototype-proposal');
    const schoolEntry = await fetch(schoolStart, { headers: { cookie: 'session=administrator' } });
    assert.equal(schoolEntry.status, 200);
    assert.match(await schoolEntry.text(), /href="\/__preview\/apps\/prototype-proposal\/"/);
    const schoolApi = `http://127.0.0.1:${port}/__preview/apps/prototype-proposal/api/v1/projects/`;
    assert.equal((await fetch(schoolApi)).status, 401);
    assert.equal((await fetch(schoolApi, { headers: { cookie: 'session=ordinary' } })).status, 403);
    assert.equal((await fetch(schoolApi, { headers: { cookie: 'session=administrator' } })).status, 502,
      'business API failure must never fall back to a Vite page or another backend');
    const base = `http://127.0.0.1:${port}/`;
    const frontend = await fetch(base, { headers: { cookie: 'session=reviewer' } });
    assert.equal(frontend.status, previewGrant ? 200 : 403);
    if (previewGrant) assert.equal(await frontend.text(), 'isolated preview frontend');
    assert.equal(await upgradeStatus(`${base}__preview/ws/portal`, 'session=reviewer'), previewGrant ? 101 : 403);
    assert.equal(await upgradeStatus(`${base}__preview/ws/portal`, 'session=ordinary'), 403);
  } finally {
    if (child && child.exitCode === null) { child.kill('SIGTERM'); await once(child, 'exit'); }
    auth.closeAllConnections();
    await new Promise(resolve => auth.close(resolve));
    await rm(directory, { recursive: true, force: true });
  }
});

test('invalid preview access configuration fails closed', async () => {
  const directory = await mkdtemp(path.join(os.tmpdir(), 'frontend-preview-config-'));
  const config = path.join(directory, 'preview.json');
  try {
    assert.deepEqual([...loadPreviewAllowedUserIds(config)], []);
    for (const allowedUserIds of ['reviewer', [1], [''], [' reviewer'], ['reviewer', 'reviewer']]) {
      await writeFile(config, JSON.stringify({ allowedUserIds }));
      assert.throws(() => loadPreviewAllowedUserIds(config));
    }
    await writeFile(config, '{broken');
    assert.throws(() => loadPreviewAllowedUserIds(config));
  } finally { await rm(directory, { recursive: true, force: true }); }
});
