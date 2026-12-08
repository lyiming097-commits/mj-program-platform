import assert from "node:assert/strict";

import { chromium } from "playwright";

import { TEST_PLATFORM_SESSION } from "./browser-test-helpers.mjs";
import { installProductionOrderMocks } from "./production-order-smoke-mocks.mjs";

const baseUrl = process.env.BROWSER_BASE_URL || "http://127.0.0.1:4182/production-order-new/";
const executablePath = process.env.CHROMIUM_PATH || undefined;
const browser = await chromium.launch({ headless: true, executablePath });
const initialSession = {
  ...TEST_PLATFORM_SESSION,
  sessionId: "permission-session-refresh",
  userId: "permission-refresh-user",
  name: "权限刷新验收用户",
  nick: "权限刷新验收用户",
  actorUserId: "permission-refresh-user",
  actorName: "权限刷新验收用户",
  canManageApp: false,
  appPermission: "",
  businessRoles: ["sales"],
};
const elevatedSession = {
  ...initialSession,
  canManageApp: true,
  appPermission: "admin",
  businessRoles: ["sales", "handler", "production", "finance", "manager"],
};

let appSessionCalls = 0;
let elevated = false;
let sessionGate = null;

try {
  const page = await browser.newPage({ viewport: { width: 1440, height: 900 } });
  const problems = [];
  const unmocked = [];
  await page.route(url => url.pathname.startsWith('/api/'), route => {
    unmocked.push(route.request().url());
    return json(route, { error: 'Unmocked API blocked' }, 503);
  });
  const { telemetry } = await installProductionOrderMocks(page);

  await page.addInitScript(({ session }) => {
    try {
      const loadKey = "production_order_permission_refresh_loads";
      const loads = Number(window.sessionStorage.getItem(loadKey) || 0) + 1;
      window.sessionStorage.setItem(loadKey, String(loads));
      window.sessionStorage.setItem("mj_program_login_session", JSON.stringify(session));
    } catch {
      // Opaque initial documents do not expose sessionStorage.
    }
  }, { session: initialSession });

  await page.route(/\/api\/auth\/session\/validate\/?(?:\?.*)?$/, async (route) => {
    await json(route, initialSession);
  });
  await page.route(/\/api\/production-order-new\/session\/?(?:\?.*)?$/, async (route) => {
    appSessionCalls += 1;
    if (sessionGate) await sessionGate.promise;
    await json(route, elevated ? elevatedSession : initialSession);
  });

  page.on("console", (message) => {
    if (["warning", "error"].includes(message.type())) problems.push(`console: ${message.text()}`);
  });
  page.on("pageerror", (error) => problems.push(`pageerror: ${error.message}`));
  page.on("requestfailed", (request) => problems.push(`requestfailed: ${request.url()}`));

  await page.goto(`${baseUrl}#/orders`, { waitUntil: "load" });
  await page.locator(".app-state[role='status']").waitFor({ state: "detached" });
  assert.equal(appSessionCalls, 1, "initial mount must read the application session once");

  const sidebar = page.locator(".production-order-shell > .platform-sidebar.is-fixed");
  assert.equal(
    await sidebar.getByRole("button", { name: /^设置(?:$|\s)/ }).count(),
    0,
    "a regular user must not see the application settings entry",
  );

  const createButton = page.locator('[data-ai-action="orders.apply"]');
  await createButton.click();
  const createDialog = page.locator('.sales-order-detail-drawer');
  await createDialog.waitFor();
  const projectName = createDialog.getByRole('textbox', { name: '项目名称', exact: true });
  await projectName.fill("权限自动刷新不能丢失的草稿");

  const locationBefore = await pageLocation(page);
  const readsBefore = domainReadCount(telemetry.requests);
  const callsBefore = appSessionCalls;
  elevated = true;
  sessionGate = deferred();

  await page.evaluate(() => {
    window.dispatchEvent(new Event("focus"));
    window.dispatchEvent(new Event("focus"));
  });
  await expectCount(() => appSessionCalls, callsBefore + 1);
  await new Promise((resolve) => setTimeout(resolve, 100));
  assert.equal(appSessionCalls, callsBefore + 1, "concurrent focus events must share one app-session request");
  sessionGate.resolve();
  sessionGate = null;

  await sidebar.getByRole("button", { name: /^设置(?:$|\s)/ }).waitFor();
  assert.equal(await page.evaluate(() => JSON.parse(sessionStorage.getItem('mj_program_login_session')).canManageApp), true);

  assert.equal(await pageLocation(page), locationBefore, "permission refresh must preserve the current URL");
  assert.equal(
    await projectName.inputValue(),
    "权限自动刷新不能丢失的草稿",
    "permission refresh must keep the mounted unsaved draft",
  );
  assert.equal(await createDialog.count(), 1, "permission refresh must not remount the active workflow");
  assert.equal(domainReadCount(telemetry.requests), readsBefore, "permission refresh must not reload dashboard or orders");
  assert.equal(await page.locator(".app-state[role='status']").count(), 0, "silent refresh must not show the page loading state");
  assert.equal(
    await page.evaluate(() => window.sessionStorage.getItem("production_order_permission_refresh_loads")),
    "1",
    "permission refresh must not reload the document",
  );
  const callsBeforeVisibility = appSessionCalls;
  assert.equal(await page.evaluate(() => document.visibilityState), "visible");
  await page.evaluate(() => document.dispatchEvent(new Event("visibilitychange")));
  await expectCount(() => appSessionCalls, callsBeforeVisibility + 1);
  assert.equal(domainReadCount(telemetry.requests), readsBefore, "visibility refresh must remain session-only");
  assert.deepEqual(unmocked, [], 'all APIs must be mocked');
  assert.deepEqual(telemetry.requests.filter(request => !['GET', 'HEAD', 'OPTIONS'].includes(request.method)), [], 'session refresh must not submit business data');
  assert.deepEqual(problems, []);

  console.log(JSON.stringify({
    ok: true,
    appSessionCalls,
    verified: [
      "can-manage-false-to-true",
      "focus-refresh",
      "visibility-refresh",
      "in-flight-deduplication",
      "settings-entry-visible",
      "sidebar-role-update",
      "url-preserved",
      "unsaved-draft-preserved",
      "no-domain-reload",
      "no-document-reload",
    ],
  }));
} finally {
  sessionGate?.resolve?.();
  await browser.close();
}

function pageLocation(page) {
  return page.evaluate(() => `${window.location.pathname}${window.location.search}${window.location.hash}`);
}

function domainReadCount(requests) {
  return requests.filter(({ method, path }) => (
    method === "GET" && ["/api/production-order-new/dashboard", "/api/production-order-new/orders"].includes(path)
  )).length;
}

async function expectCount(read, expected) {
  const deadline = Date.now() + 3_000;
  while (Date.now() < deadline) {
    if (read() === expected) return;
    await new Promise((resolve) => setTimeout(resolve, 20));
  }
  assert.equal(read(), expected);
}

function deferred() {
  let resolve;
  const promise = new Promise((done) => { resolve = done; });
  return { promise, resolve };
}

async function json(route, body, status = 200) {
  await route.fulfill({ status, contentType: "application/json", body: JSON.stringify(body) });
}
