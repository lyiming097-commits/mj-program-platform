import { spawn, execFileSync } from "node:child_process";
import { createHash } from "node:crypto";
import { createServer, request as httpRequest } from "node:http";
import { dirname, resolve } from "node:path";
import { fileURLToPath } from "node:url";
import { canUseFrontendPreview, loadPreviewAllowedUserIds } from "./frontend-preview-access.mjs";
import { proxyStandaloneApi } from "./frontend-preview-standalone.mjs";

import { handleHistoryPreview, historyPreviewEnabled, HISTORY_MODULE } from "./after-sales-history-preview.mjs";

const root = resolve(dirname(fileURLToPath(import.meta.url)), "..");
const host = process.env.FRONTEND_PREVIEW_HOST || "172.26.0.1";
const port = Number(process.env.FRONTEND_PREVIEW_PORT || 5612);
const authOrigin = process.env.FRONTEND_PREVIEW_AUTH_ORIGIN || "http://127.0.0.1:18080";
const previewAllowedUserIds = loadPreviewAllowedUserIds(resolve(root, '.runtime/frontend-preview.json'));
const apps = JSON.parse(execFileSync("python3", [resolve(root, "scripts/frontend-preview-apps.py")], { encoding: "utf8" }));
const byId = new Map(apps.map((app) => [app.id, app]));
const servers = new Map();
const allocatedPorts = new Set();
const authCache = new Map();
let nextPort = Number(process.env.FRONTEND_PREVIEW_VITE_PORT_START || 22000);

function htmlEscape(value) {
  return String(value).replaceAll("&", "&amp;").replaceAll('"', "&quot;")
    .replaceAll("<", "&lt;").replaceAll(">", "&gt;");
}

function send(res, status, body, type = "text/plain; charset=utf-8", headers = {}) {
  res.writeHead(status, { "content-type": type, "cache-control": "no-store", ...headers });
  res.end(body);
}

function routeFor(pathname) {
  const candidates = [];
  for (const app of apps) {
    for (const route of app.routes) {
      const matches = route.exact ? pathname === route.path : pathname.startsWith(route.path);
      if (matches) candidates.push({ app, length: route.path.length });
    }
  }
  candidates.sort((a, b) => b.length - a.length);
  return candidates[0]?.app || null;
}

function allocatePort() {
  while (allocatedPorts.has(nextPort)) nextPort += 1;
  const value = nextPort;
  allocatedPorts.add(value);
  nextPort += 1;
  return value;
}

function sleep(ms) {
  return new Promise((resolvePromise) => setTimeout(resolvePromise, ms));
}

function previewClientConnection(req) {
  const forwardedHost = String(req.headers["x-forwarded-host"] || req.headers.host || "").trim();
  const forwardedProto = String(req.headers["x-forwarded-proto"] || "https").split(",")[0].trim().toLowerCase();
  let clientPort = forwardedProto === "https" ? "443" : "80";
  try {
    const parsed = new URL(`${forwardedProto}://${forwardedHost}`);
    if (parsed.port) clientPort = parsed.port;
  } catch {
    // The normal request path retains its fallback port if proxy metadata is absent.
  }
  return {
    clientPort,
    protocol: forwardedProto === "https" ? "wss" : "ws",
  };
}

function ensureVite(app, req) {
  let state = servers.get(app.id);
  if (state?.promise) return state.promise;

  const vitePort = allocatePort();
  const frontendDir = resolve(root, app.directory);
  const viteBin = resolve(frontendDir, "node_modules/.bin/vite");
  const client = previewClientConnection(req);
  const child = spawn(viteBin, ["--host", "127.0.0.1", "--port", String(vitePort), "--strictPort"], {
    cwd: frontendDir,
    env: {
      PATH: process.env.PATH || "/usr/bin:/bin",
      HOME: process.env.HOME || "/home/h3c",
      TMPDIR: process.env.TMPDIR || "/tmp",
      BROWSER: "none",
      MJ_FRONTEND_PREVIEW: "1",
      FRONTEND_PREVIEW_APP_ID: app.id,
      FRONTEND_PREVIEW_BASE: app.base,
      FRONTEND_PREVIEW_CLIENT_PORT: client.clientPort,
      FRONTEND_PREVIEW_CLIENT_PROTOCOL: client.protocol,
    },
    stdio: ["ignore", "pipe", "pipe"],
  });
  let launchError = null;
  child.on("error", (error) => {
    launchError = error;
  });
  const writeLog = (chunk) => process.stdout.write(`[${app.id}] ${chunk}`);
  child.stdout.on("data", writeLog);
  child.stderr.on("data", writeLog);
  state = { child, port: vitePort, promise: null };
  state.promise = (async () => {
    const deadline = Date.now() + 60000;
    while (Date.now() < deadline) {
      if (launchError) throw new Error(`${app.name} Vite could not start: ${launchError.message}`);
      if (child.exitCode !== null) throw new Error(`${app.name} Vite exited with code ${child.exitCode}`);
      try {
        await new Promise((resolvePromise, reject) => {
          const request = httpRequest({ host: "127.0.0.1", port: vitePort, path: app.base, method: "GET" }, (response) => {
            response.resume();
            response.on("end", () => resolvePromise());
          });
          request.setTimeout(500, () => request.destroy(new Error("Vite startup timeout")));
          request.on("error", reject);
          request.end();
        });
        return state;
      } catch {
        await sleep(200);
      }
    }
    child.kill("SIGTERM");
    throw new Error(`${app.name} Vite did not start within 60 seconds`);
  })().catch((error) => {
    allocatedPorts.delete(vitePort);
    servers.delete(app.id);
    throw error;
  });
  child.on("exit", () => {
    allocatedPorts.delete(vitePort);
    servers.delete(app.id);
  });
  servers.set(app.id, state);
  return state.promise;
}

async function isPreviewSession(req) {
  const cookie = String(req.headers.cookie || "");
  const cacheKey = createHash("sha256").update(cookie).digest("hex");
  const cached = authCache.get(cacheKey);
  if (cached && cached.expiresAt > Date.now()) return cached.value;

  let check = authCache.get(`${cacheKey}:pending`);
  if (check) return check;
  check = validatePreviewSession(cookie);
  authCache.set(`${cacheKey}:pending`, check);
  try {
    const result = await check;
    authCache.delete(`${cacheKey}:pending`);
    if (result.status < 500) {
      authCache.set(cacheKey, { value: result, expiresAt: Date.now() + 3000 });
    }
    return result;
  } catch (error) {
    authCache.delete(`${cacheKey}:pending`);
    throw error;
  }
}

async function validatePreviewSession(cookie) {
  const request = httpRequest(`${authOrigin}/api/auth/session/validate`, {
    method: "GET",
    headers: { cookie },
  });
  const response = await new Promise((resolvePromise, reject) => {
    request.on("response", resolvePromise);
    request.on("error", reject);
    request.end();
  });
  const chunks = [];
  for await (const chunk of response) chunks.push(chunk);
  const body = Buffer.concat(chunks).toString("utf8");
  let session = {};
  try { session = JSON.parse(body); } catch { /* The Auth endpoint owns validation. */ }
  const authenticated = response.statusCode >= 200 && response.statusCode < 300;
  const allowed = authenticated && canUseFrontendPreview(session, previewAllowedUserIds);
  return {
    ok: authenticated && allowed,
    authenticated,
    status: authenticated && !allowed ? 403 : response.statusCode || 502,
    cookies: response.headers.getSetCookie?.() || (response.headers["set-cookie"] || []),
  };
}

async function handleAuthorize(req, res) {
  try {
    const session = await isPreviewSession(req);
    send(res, session.ok ? 204 : session.status === 401 ? 401 : 403, "");
  } catch {
    send(res, 503, "Preview authorization is unavailable");
  }
}

function launcherHtml() {
  const entries = apps.map((app) => `<a href="/__preview/start?app=${encodeURIComponent(app.id)}">${htmlEscape(app.name)}</a>`).join("");
  return `<!doctype html><html lang="zh-CN"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>前端预览</title>
<style>
*{box-sizing:border-box}body{margin:0;background:#f1f5f9;color:#172033;font:15px/1.5 system-ui,-apple-system,"Microsoft YaHei",sans-serif}.page{max-width:980px;margin:0 auto;padding:36px 24px}.head{display:flex;align-items:center;justify-content:space-between;gap:16px;border-bottom:1px solid #cbd5e1;padding-bottom:18px}h1{font-size:22px;margin:0;font-weight:650}.warning{margin:18px 0;padding:12px 14px;background:#fff7ed;border-left:4px solid #ea580c;color:#9a3412}.apps{display:grid;grid-template-columns:repeat(auto-fill,minmax(210px,1fr));gap:10px}a{display:flex;min-height:48px;align-items:center;padding:10px 14px;background:white;border:1px solid #d7dee8;border-radius:4px;color:#1d4ed8;text-decoration:none}a:hover,a:focus-visible{border-color:#2563eb;background:#eff6ff;outline:2px solid #93c5fd}.exit{color:#475569;background:transparent;border-color:#cbd5e1}.foot{margin-top:18px;color:#64748b;font-size:13px}@media(max-width:600px){.page{padding:20px 14px}.head{align-items:flex-start;flex-direction:column}}
</style><main class="page"><header class="head"><h1>工作区前端预览</h1><a class="exit" href="/__preview/exit">退出预览</a></header><p class="warning"><strong>连接正式接口和正式数据。</strong>预览页面中的新增、编辑、删除等操作会直接写入生产数据。账号权限和操作审计仍按正式系统执行。</p><nav class="apps" aria-label="选择应用">${entries}</nav><p class="foot">读取当前工作区代码；保存前端文件后页面自动热更新。此入口要求平台系统管理员或已获预览授权的账号登录。</p></main></html>`;
}

function previewEntryHtml(app, authorized, denied = false) {
  const name = htmlEscape(app.name);
  const retry = `/__preview/start?app=${encodeURIComponent(app.id)}`;
  const target = denied ? '/' : authorized ? htmlEscape(app.base) : retry;
  return `<!doctype html><html lang="zh-CN"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>${name} · 前端预览</title>
<style>
*{box-sizing:border-box}body{margin:0;background:#f1f5f9;color:#172033;font:15px/1.6 system-ui,-apple-system,"Microsoft YaHei",sans-serif}main{max-width:600px;margin:10vh auto;padding:28px;background:white;border:1px solid #e2e8f0;border-radius:8px}h1{margin:0 0 14px;font-size:22px}p{color:#475569}.actions{display:flex;flex-wrap:wrap;gap:12px;margin-top:24px}a{display:inline-flex;align-items:center;min-height:44px;padding:8px 16px;border:1px solid #2563eb;border-radius:4px;color:#1d4ed8;text-decoration:none}a.primary{background:#2563eb;color:white}a:focus-visible{outline:3px solid #93c5fd;outline-offset:3px}.note{font-size:13px;margin-top:22px}@media(max-width:640px){main{margin:24px 16px;padding:20px}}
</style><main><h1>${name} · 前端预览</h1>
<p>${denied ? '当前账号已登录，但没有前端预览访问资格。' : authorized ? '登录验证通过，点击下方按钮查看新版页面。' : '请先登录平台，再返回此页继续进入预览。登录页将在新标签页打开。'}</p>
<p class="note">${denied ? '此入口向平台系统管理员及已获预览授权的账号开放。重新登录同一账号不会改变权限；如需切换账号，请先返回首页，在右上角账号菜单中退出登录。' : authorized ? '预览连接正式业务数据，原有权限和操作审计继续生效。' : '预览要求使用平台系统管理员或已获预览授权的账号；登录不会自动开启预览。'}</p>
<nav class="actions" aria-label="预览入口操作">${authorized || denied ? '' : '<a href="/auth/" target="_blank" rel="noopener">登录平台（新标签页）</a>'}<a class="primary" href="${target}">${denied ? '返回正式首页' : authorized ? '进入预览' : '登录完成，继续预览'}</a></nav>
</main></html>`;
}

const server = createServer(async (req, res) => {
  let pathname;
  let url;
  try {
    url = new URL(req.url || "/", "http://preview.local");
    pathname = url.pathname;
  } catch {
    send(res, 400, "Invalid URL");
    return;
  }

  if (await handleHistoryPreview(req, res, {
    authorize: isPreviewSession,
    enabled: historyPreviewEnabled(resolve(root, '.runtime/after-sales-history-preview.json')),
  })) return;

  if (pathname === "/__preview/health") {
    send(res, 200, JSON.stringify({ ok: true, appCount: apps.length, runningApps: [...servers.keys()] }), "application/json; charset=utf-8");
    return;
  }
  if (pathname === "/__preview/authorize") {
    await handleAuthorize(req, res);
    return;
  }
  if (pathname === "/__preview/modules") {
    try {
      const session = await isPreviewSession(req);
      if (!session.ok) {
        send(res, session.status === 401 ? 401 : session.status === 403 ? 403 : 503, "无法读取待预览入口。");
        return;
      }
      send(res, 200, JSON.stringify({ items: [...apps.map(app => app.pendingModule).filter(Boolean), ...(historyPreviewEnabled(resolve(root, '.runtime/after-sales-history-preview.json')) ? [HISTORY_MODULE] : [])] }), "application/json; charset=utf-8");
    } catch {
      send(res, 503, "无法验证预览权限。");
    }
    return;
  }
  if (pathname === "/__preview/" || pathname === "/__preview") {
    send(res, 200, launcherHtml(), "text/html; charset=utf-8");
    return;
  }
  if (pathname === "/__preview/exit") {
    send(res, 302, "", "text/plain; charset=utf-8", {
      location: "/",
      "set-cookie": "mj_frontend_preview=; Path=/; Max-Age=0; Secure; HttpOnly; SameSite=Strict",
    });
    return;
  }
  if (pathname === "/__preview/start") {
    const app = byId.get(url.searchParams.get("app") || "");
    if (!app) {
      send(res, 404, "Unknown preview app");
      return;
    }
    try {
      const session = await isPreviewSession(req);
      if (!session.ok) {
        if (session.status === 401) {
          // Keep the requested app visible while Auth performs its normal login.
          // Auth returns to the published homepage and does not restore this URL.
          send(res, 401, previewEntryHtml(app, false), "text/html; charset=utf-8");
          return;
        }
        if (session.status === 403 && session.authenticated) {
          send(res, 403, previewEntryHtml(app, false, true), "text/html; charset=utf-8");
          return;
        }
        send(res, session.status === 401 || session.status === 403 ? session.status : 503,
          session.status === 401 || session.status === 403
            ? "登录校验未通过，请返回平台首页确认账号状态。"
            : "暂时无法验证登录状态，请稍后重试。");
        return;
      }
      // Finish external navigation on an actual same-origin document first.
      // Its explicit link sends Strict cookies even when start came from another site.
      send(res, 200, previewEntryHtml(app, true), "text/html; charset=utf-8", {
        "set-cookie": [...session.cookies, "mj_frontend_preview=workspace; Path=/; Max-Age=28800; Secure; HttpOnly; SameSite=Strict"],
      });
    } catch (error) {
      send(res, 503, `登录校验失败：${error.message}`);
    }
    return;
  }

  const app = routeFor(pathname);
  if (!app) {
    send(res, 404, "No frontend app owns this path");
    return;
  }
  try {
    const session = await isPreviewSession(req);
    if (!session.ok) {
      if (session.status === 401 && req.method === "GET" && !pathname.includes("/assets/") && !pathname.startsWith(`${app.base}api/`)) {
        send(res, 302, "", "text/plain; charset=utf-8", { location: "/auth/" });
        return;
      }
      send(res, session.status === 401 ? 401 : session.status === 403 ? 403 : 503,
        session.status === 401 ? "请先登录。" : session.status === 403 ? "当前账号没有前端预览访问资格。" : "无法验证预览权限。");
      return;
    }
    if (proxyStandaloneApi(req, res, app)) return;
    const vite = await ensureVite(app, req);
    const proxy = httpRequest({
      host: "127.0.0.1",
      port: vite.port,
      path: req.url,
      method: req.method,
      headers: { ...req.headers, host: `127.0.0.1:${vite.port}` },
    }, (response) => {
      res.writeHead(response.statusCode || 502, response.headers);
      response.pipe(res);
    });
    proxy.on("error", (error) => {
      if (!res.headersSent) send(res, 502, `预览服务请求失败：${error.message}`);
      else res.destroy(error);
    });
    req.pipe(proxy);
  } catch (error) {
    send(res, 503, error.message);
  }
});

server.on("upgrade", async (req, socket, head) => {
  socket.on("error", () => socket.destroy());
  let pathname;
  try {
    pathname = new URL(req.url || "/", "http://preview.local").pathname;
  } catch {
    socket.end("HTTP/1.1 400 Bad Request\r\nConnection: close\r\n\r\n");
    return;
  }
  const hmrAppId = pathname.startsWith("/__preview/ws/")
    ? pathname.slice("/__preview/ws/".length).split("/")[0]
    : "";
  const app = hmrAppId ? byId.get(hmrAppId) : routeFor(pathname);
  if (!app) {
    socket.end("HTTP/1.1 404 Not Found\r\nConnection: close\r\n\r\n");
    return;
  }
  try {
    const session = await isPreviewSession(req);
    if (!session.ok) {
      socket.end(`HTTP/1.1 ${session.status === 401 ? 401 : 403} ${session.status === 401 ? "Unauthorized" : "Forbidden"}\r\nConnection: close\r\n\r\n`);
      return;
    }
    const vite = await ensureVite(app, req);
    const proxy = httpRequest({
      host: "127.0.0.1",
      port: vite.port,
      path: req.url,
      headers: { ...req.headers, host: `127.0.0.1:${vite.port}` },
    });
    proxy.on("upgrade", (response, upstream, upstreamHead) => {
      const closeTunnel = () => {
        socket.destroy();
        upstream.destroy();
      };
      socket.on("error", closeTunnel);
      upstream.on("error", closeTunnel);
      socket.on("close", () => upstream.destroy());
      upstream.on("close", () => socket.destroy());
      socket.write(`HTTP/1.1 ${response.statusCode || 101} ${response.statusMessage || "Switching Protocols"}\r\n`);
      for (let i = 0; i < response.rawHeaders.length; i += 2) {
        socket.write(`${response.rawHeaders[i]}: ${response.rawHeaders[i + 1]}\r\n`);
      }
      socket.write("\r\n");
      if (head.length) upstream.write(head);
      if (upstreamHead.length) socket.write(upstreamHead);
      upstream.pipe(socket);
      socket.pipe(upstream);
    });
    proxy.on("error", () => socket.end("HTTP/1.1 502 Bad Gateway\r\nConnection: close\r\n\r\n"));
    proxy.end();
  } catch {
    socket.end("HTTP/1.1 503 Service Unavailable\r\nConnection: close\r\n\r\n");
  }
});

server.listen(port, host, () => {
  process.stdout.write(`Frontend preview listening on http://${host}:${port} for ${apps.length} Apps\n`);
});

function stopChildren() {
  for (const state of servers.values()) state.child.kill("SIGTERM");
  server.close(() => process.exit(0));
  setTimeout(() => process.exit(1), 5000).unref();
}
process.on("SIGINT", stopChildren);
process.on("SIGTERM", stopChildren);
