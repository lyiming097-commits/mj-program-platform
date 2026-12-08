import assert from 'node:assert/strict';
import { mkdir, writeFile } from 'node:fs/promises';
import { chromium } from 'playwright';
import { TEST_PLATFORM_SESSION } from './browser-test-helpers.mjs';
import { installProductionOrderMocks } from './production-order-smoke-mocks.mjs';

const base = process.env.BROWSER_BASE_URL || 'http://127.0.0.1:22007/production-order-new/';
const evidence = process.env.STAGE_SCREENSHOT_DIR || '';
const permissionPath = '/api/production-order-new/crm-parity/permissions/current';
const allowed = { ok: true, canAccessCrm: true, canManageCrm: false, permission: 'user' };
const denied = { ok: true, canAccessCrm: false, canManageCrm: false, permission: '' };
const reports = [];
const browser = await chromium.launch({ headless: true, args: ['--no-sandbox'], ...(process.env.CHROMIUM_PATH ? { executablePath: process.env.CHROMIUM_PATH } : {}) });
const json = (route, body, status = 200) => route.fulfill({ status, contentType: 'application/json', body: JSON.stringify(body) });
const deferred = () => { let resolve; const promise = new Promise(done => { resolve = done; }); return { resolve, promise }; };

async function run(name, steps, verify) {
  const context = await browser.newContext({ viewport: { width: 1440, height: 900 }, serviceWorkers: 'block' });
  const page = await context.newPage();
  page.setDefaultTimeout(8000);
  const blocked = [], writes = [], errors = [], reads = [], permissions = [], gates = [];
  let session = structuredClone(TEST_PLATFORM_SESSION);
  await context.route(url => url.origin !== new URL(base).origin, route => {
    blocked.push(route.request().url()); return route.abort();
  });
  await context.route(url => url.pathname.startsWith('/api/'), route => {
    blocked.push(route.request().url()); return json(route, { error: 'Unmocked API blocked' }, 503);
  });
  await installProductionOrderMocks(page, { includeWorkspace: false });
  await page.addInitScript(value => {
    if (!sessionStorage.getItem('mj_program_login_session')) sessionStorage.setItem('mj_program_login_session', JSON.stringify(value));
  }, session);
  await page.route(/\/api\/auth\/session\/validate/, route => json(route, session));
  await page.route(/\/api\/production-order-new\/session\/?(?:\?.*)?$/, route => json(route, session));
  await page.route(url => url.pathname.startsWith('/api/'), route => {
    if (['GET', 'HEAD', 'OPTIONS'].includes(route.request().method())) return route.fallback();
    writes.push(route.request().url()); return json(route, { error: 'No business writes allowed' }, 503);
  });
  await page.route(url => url.pathname === permissionPath, async route => {
    const index = permissions.push(session.userId) - 1;
    const step = steps[index] || steps.at(-1);
    if (step.gate) { gates.push(step.gate); await step.gate.promise; }
    if (step.networkFailure) return route.abort('failed');
    return json(route, step.body || (step.status >= 400 ? { error: 'CRM项目服务暂不可用', code: 'CRM_SERVICE_UNAVAILABLE' } : allowed), step.status || 200);
  });
  page.on('request', request => {
    if (new URL(request.url()).pathname === '/api/production-order-new/crm-parity/contracts') reads.push(request.url());
  });
  page.on('pageerror', error => { if (error.message !== 'WebSocket closed without opened.') errors.push(error.message); });
  try {
    await page.goto(`${base}#/orders`);
    await verify({ page, permissions, reads, async switchIdentity() {
      session = { ...session, sessionId: 'initialization-new-session', userId: 'initialization-new-user', actorUserId: 'initialization-new-user' };
      await page.evaluate(value => {
        sessionStorage.setItem('mj_program_login_session', JSON.stringify(value));
        window.dispatchEvent(new CustomEvent('mj-program-login-session-change', { detail: { session: value } }));
      }, session);
    } });
    assert.deepEqual(blocked, []); assert.deepEqual(writes, []); assert.deepEqual(errors, []);
    reports.push({ name, passed: true, permissionCalls: permissions.length, businessWrites: writes.length });
    if (evidence) await page.screenshot({ path: `${evidence}/${name}.png` });
  } catch (error) {
    reports.push({ name, passed: false, error: error.stack });
    console.error(name, await page.locator('body').innerText());
  } finally {
    for (const gate of gates) gate.resolve();
    await context.close();
  }
}

const ready = page => page.locator('[data-ai-action="orders.apply"]').waitFor();
const failed = page => page.getByRole('heading', { name: '暂时无法校验 CRM 权限', exact: true }).waitFor();
const assertNoData = test => assert.equal(test.reads.length, 0, 'business data cannot load before successful authorization');
async function waitForCalls(test, expected) {
  const deadline = Date.now() + 3000;
  while (test.permissions.length < expected && Date.now() < deadline) await new Promise(resolve => setTimeout(resolve, 20));
  assert.equal(test.permissions.length, expected);
}

try {
  if (evidence) await mkdir(evidence, { recursive: true });
  await run('two-service-failures-recover-automatically', [{ status: 503 }, { status: 503 }, {}], async test => {
    await test.page.getByRole('status').filter({ hasText: '正在自动重试' }).waitFor();
    assert.equal(await test.page.getByText('暂无CRM访问权限', { exact: true }).count(), 0);
    assertNoData(test);
    await ready(test.page);
    assert.equal(test.permissions.length, 3);
  });
  await run('network-failure-recovers', [{ networkFailure: true }, {}], async test => {
    await ready(test.page); assert.equal(test.permissions.length, 2);
  });
  await run('service-recovery-does-not-bypass-denial', [{ status: 503 }, { body: denied }], async test => {
    await test.page.getByRole('heading', { name: '暂无CRM访问权限', exact: true }).waitFor();
    assert.equal(test.permissions.length, 2); assertNoData(test);
  });
  for (const response of [{ body: denied }, { status: 403, body: { error: '当前部门未启用 CRM', code: 'CRM_PERMISSION_DENIED' } }]) {
    await run(response.status ? 'http-forbidden-stops' : 'permission-denied-stops', [response], async test => {
      await test.page.getByRole('heading', { name: '暂无CRM访问权限', exact: true }).waitFor();
      await test.page.waitForTimeout(1000);
      assert.equal(test.permissions.length, 1); assertNoData(test);
    });
  }
  await run('persistent-failure-bounded-and-manual-recovery', [{ status: 503 }, { status: 503 }, { status: 503 }, {}], async test => {
    await failed(test.page); assert.equal(test.permissions.length, 3); assertNoData(test);
    await test.page.waitForTimeout(1000); assert.equal(test.permissions.length, 3);
    await test.page.getByRole('button', { name: '重试', exact: true }).dblclick();
    await ready(test.page); assert.equal(test.permissions.length, 4, 'rapid manual retries share a single active request');
  });
  await run('nontransient-error-no-retry', [{ status: 404, body: { error: '接口不存在' } }], async test => {
    await failed(test.page); await test.page.waitForTimeout(1000);
    assert.equal(test.permissions.length, 1); assertNoData(test);
  });
  await run('leaving-page-cancels-retry', [{ status: 503 }], async test => {
    await test.page.getByRole('status').filter({ hasText: '正在自动重试' }).waitFor();
    await test.page.evaluate(() => { location.hash = '#/contracts'; });
    await test.page.locator('[data-crm-parity-page]').waitFor({ state: 'detached' });
    await test.page.waitForTimeout(2700); assert.equal(test.permissions.length, 1); assertNoData(test);
  });
  const late = deferred();
  await run('late-permission-cannot-authorize-another-page', [{ gate: late }, { body: denied }], async test => {
    await waitForCalls(test, 1);
    await test.page.evaluate(() => { location.hash = '#/shipping'; });
    await test.page.getByRole('heading', { name: '暂无CRM访问权限', exact: true }).waitFor();
    late.resolve();
    await test.page.waitForTimeout(300); assert.equal(test.permissions.length, 2); assertNoData(test);
    assert.equal(await test.page.locator('[data-crm-parity-page="shipping"]').count(), 1);
    assert.equal(await test.page.getByRole('heading', { name: '暂无CRM访问权限', exact: true }).count(), 1);
  });
  await run('identity-change-during-retry', [{ status: 503 }, { body: denied }], async test => {
    await test.page.getByRole('status').filter({ hasText: '正在自动重试' }).waitFor();
    await test.switchIdentity();
    await test.page.getByRole('heading', { name: '暂无CRM访问权限', exact: true }).waitFor();
    await test.page.waitForTimeout(1000);
    assert.deepEqual(test.permissions, [TEST_PLATFORM_SESSION.userId, 'initialization-new-user']); assertNoData(test);
  });
  console.log(JSON.stringify({ ok: reports.every(report => report.passed), reports }, null, 2));
  if (evidence) await writeFile(`${evidence}/results.json`, JSON.stringify(reports, null, 2));
  if (reports.some(report => !report.passed)) process.exitCode = 1;
} finally { await browser.close(); }
