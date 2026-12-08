/** Opt-in isolated historical preview. Does not set the global frontend-preview cookie. */
import { request } from 'node:http';
import { readFileSync } from 'node:fs';
export const HISTORY_PREFIX = '/__preview/after-sales-history/';
export const HISTORY_MODULE = Object.freeze({
  id: 'after-sales-history', label: '旧版售后对比（只读）',
  description: '查看合并前的售后系统与历史数据', icon: 'History',
  path: HISTORY_PREFIX, status: 'active',
});

export function historyPreviewEnabled(configPath) {
  try { return JSON.parse(readFileSync(configPath, 'utf8')).enabled === true; }
  catch { return false; }
}

export async function handleHistoryPreview(req, res, { authorize, enabled, proxyRequest = request }) {
  const pathname = new URL(req.url, 'http://preview.local').pathname;
  if (!pathname.startsWith(HISTORY_PREFIX) && pathname !== HISTORY_PREFIX.slice(0, -1)) return false;
  const reply = (status, body, type='application/json; charset=utf-8') => {
    res.writeHead(status, {'content-type':type,'cache-control':'no-store'}); res.end(body);
  };
  if (!enabled) { reply(404, JSON.stringify({code:'HISTORY_PREVIEW_DISABLED'})); return true; }
  let session;
  try { session = await authorize(req); }
  catch { reply(503, JSON.stringify({code:'PREVIEW_AUTH_UNAVAILABLE'})); return true; }
  if (!session.ok) {
    const status = [401,403].includes(session.status) ? session.status : 503;
    if (req.method === 'GET' && pathname === HISTORY_PREFIX && status === 401) {
      reply(401, '<!doctype html><html lang="zh-CN"><meta charset="utf-8"><title>旧版历史对比</title><h1>旧版历史对比</h1><p>请先登录平台，再返回本页。此入口需现有预览资格及业务权限。</p><a href="/auth/" target="_blank" rel="noopener">登录平台（新标签页）</a> <a href="'+HISTORY_PREFIX+'">登录完成，继续查看</a></html>', 'text/html; charset=utf-8');
    } else reply(status, JSON.stringify({code:status===403?'PREVIEW_ACCESS_DENIED':'PREVIEW_AUTH_REQUIRED'}));
    return true;
  }
  if (pathname === HISTORY_PREFIX.slice(0,-1)) {
    res.writeHead(302, {location:HISTORY_PREFIX,'cache-control':'no-store'});res.end();return true;
  }
  const upstream = proxyRequest({hostname:'127.0.0.1',port:18179,path:req.url,method:req.method,
    headers:{...req.headers,'x-forwarded-proto':'https'}}, response => {
      const headers={...response.headers,'cache-control':'no-store'};
      // This proxy must never select another app's frontend or persist a history login.
      delete headers['set-cookie'];
      res.writeHead(response.statusCode || 502,headers);response.pipe(res);
    });
  upstream.setTimeout(30000,()=>upstream.destroy(new Error('History upstream timeout')));
  upstream.on('error',()=>{if(!res.headersSent) reply(502,JSON.stringify({code:'HISTORY_PREVIEW_UNAVAILABLE'}));else res.destroy();});
  req.on('aborted',()=>upstream.destroy());
  req.pipe(upstream);
  return true;
}
