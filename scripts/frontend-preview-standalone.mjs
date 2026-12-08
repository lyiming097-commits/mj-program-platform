/** Forward only a registered standalone App's public API after preview authorization. */
import { request } from 'node:http';

function reply(res, status, detail) {
  res.writeHead(status, { 'content-type': 'application/json; charset=utf-8', 'cache-control': 'no-store' });
  res.end(JSON.stringify({ detail }));
}

function stripHopHeaders(headers) {
  const result = { ...headers };
  for (const name of String(headers.connection || '').split(',')) delete result[name.trim().toLowerCase()];
  for (const name of ['connection', 'keep-alive', 'proxy-authenticate', 'proxy-authorization',
    'te', 'trailer', 'transfer-encoding', 'upgrade', 'cookie', 'set-cookie']) delete result[name];
  return result;
}

export function proxyStandaloneApi(req, res, app, { proxyRequest = request } = {}) {
  if (!app.apiOrigin) return false;
  const prefix = `${app.base}api/`;
  const url = new URL(req.url, 'http://preview.local');
  if (!url.pathname.startsWith(prefix)) return false;
  let relative;
  try {
    relative = decodeURIComponent(req.url.split('?')[0].slice(app.base.length));
    if (!relative.startsWith('api/v1/') || /[\\\0\r\n%]/.test(relative)
        || relative.split('/').some(part => part === '.' || part === '..')) throw new Error('invalid path');
  } catch {
    reply(res, 404, '此预览入口仅转发当前应用的公开业务接口。');
    return true;
  }
  const target = new URL(app.apiOrigin);
  const headers = stripHopHeaders(req.headers);
  // Only the proposal application's refresh cookie may cross this boundary.
  // Platform Auth and preview-access cookies must never reach the source service.
  const proposalCookie = app.id === 'prototype-proposal' || app.base === '/__preview/apps/prototype-proposal/';
  if (proposalCookie) {
    const cookie = String(req.headers.cookie || '').split(';').map(value => value.trim()).find(value => value.startsWith('mj_proposal_refresh='));
    if (cookie) headers.cookie = cookie;
  }
  for (const name of Object.keys(headers)) {
    if (name.startsWith('x-forwarded-') || name === 'forwarded') delete headers[name];
  }
  headers.host = target.host;
  const upstream = proxyRequest({ hostname: target.hostname, port: target.port,
    path: `/${url.pathname.slice(app.base.length)}${url.search}`, method: req.method, headers }, response => {
    const forwarded = { ...stripHopHeaders(response.headers), 'cache-control': 'no-store' };
    if (proposalCookie) {
      const cookies = [].concat(response.headers['set-cookie'] || []).filter(value => /^mj_proposal_refresh=/.test(value))
        .map(value => value.replace(/;\s*Domain=[^;]*/ig, '').replace(/;\s*Path=[^;]*/ig, '') + `; Path=${app.base}`);
      if (cookies.length) forwarded['set-cookie'] = cookies;
    }
    res.writeHead(response.statusCode || 502, forwarded);
    response.on('error', () => res.destroy());
    response.pipe(res);
  });
  // Preserve incremental transcription, downloads, large uploads and cancellation.
  upstream.setTimeout(600000, () => upstream.destroy(new Error('Standalone API timeout')));
  upstream.on('error', () => {
    if (!res.headersSent) reply(res, 502, '生产业务接口暂时不可用，请稍后重试。');
    else res.destroy();
  });
  req.on('aborted', () => upstream.destroy());
  res.on('close', () => { if (!res.writableEnded) upstream.destroy(); });
  req.pipe(upstream);
  return true;
}
