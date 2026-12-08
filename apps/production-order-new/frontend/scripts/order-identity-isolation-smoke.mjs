import assert from 'node:assert/strict';
import { mkdir, writeFile } from 'node:fs/promises';
import { chromium } from 'playwright';
import { TEST_PLATFORM_SESSION } from './browser-test-helpers.mjs';
import { installProductionOrderMocks, smokeData } from './production-order-smoke-mocks.mjs';

const base = process.env.BROWSER_BASE_URL || 'http://127.0.0.1:4197/production-order-new/';
const evidence = process.env.STAGE_SCREENSHOT_DIR || '';
const filter = process.env.SCENARIO_FILTER || '';
const path = '/api/production-order-new/crm-parity/contracts';
const sessionA = { ...TEST_PLATFORM_SESSION, sessionId: 'identity-a', userId: 'identity-a', actorUserId: 'identity-a', name: '身份甲', nick: '身份甲' };
const sessionB = { ...sessionA, sessionId: 'identity-b', userId: 'identity-b', actorUserId: 'identity-a', name: '身份乙', nick: '身份乙', isProxying: true, canManageApp: false, appPermission: 'user', businessRoles: ['sales'] };
const browser = await chromium.launch({ headless: true, args: ['--no-sandbox'], ...(process.env.CHROMIUM_PATH ? { executablePath: process.env.CHROMIUM_PATH } : {}) });
const reports = [];
const json = (route, body, status = 200) => route.fulfill({ status, contentType: 'application/json', body: JSON.stringify(body) });
const deferred = () => { let resolve; const promise = new Promise(done => { resolve = done; }); return { resolve, promise }; };
const drawer = page => page.locator('.sales-order-detail-drawer');

async function setup({ partialSession = false } = {}) {
  const context = await browser.newContext({ viewport: { width: 1440, height: 900 }, serviceWorkers: 'block' });
  const page = await context.newPage();
  page.setDefaultTimeout(6000);
  const blocked = [], writes = [], errors = [], dialogs = [], gates = [];
  let current = structuredClone(sessionA), detailGate = null, sessionGate = null, appSessionCalls = 0;
  const detailStarted = deferred(), sessionStarted = deferred();
  await context.route(url => url.pathname.startsWith('/api/'), route => {
    blocked.push(route.request().url()); return json(route, { error: 'Unmocked API blocked' }, 503);
  });
  const { telemetry } = await installProductionOrderMocks(page, { includeWorkspace: false });
  await page.route(url => url.pathname.startsWith('/api/'), route => {
    if (['GET', 'HEAD', 'OPTIONS'].includes(route.request().method())) return route.fallback();
    writes.push(route.request().url()); return json(route, { error: 'No business writes allowed' }, 503);
  });
  const initial = partialSession ? { userId: sessionA.userId, name: sessionA.name } : sessionA;
  await page.addInitScript(value => {
    const key = 'mj_program_login_session';
    if (!sessionStorage.getItem(key)) sessionStorage.setItem(key, JSON.stringify(value));
    sessionStorage.setItem('identity_document_loads', String(Number(sessionStorage.getItem('identity_document_loads') || 0) + 1));
  }, initial);
  await page.route(/\/api\/auth\/session\/validate/, route => json(route, current));
  await page.route(/\/api\/production-order-new\/session\/?(?:\?.*)?$/, async route => {
    appSessionCalls += 1;
    const captured = structuredClone(current), held = sessionGate;
    sessionGate = null;
    if (held) { sessionStarted.resolve(); await held.promise; }
    return json(route, captured);
  });
  const record = who => ({
    ...structuredClone(smokeData.crmContract), id: `IDENTITY-${who}`, contractId: `IDENTITY-${who}`,
    name: `身份${who}的订单`, projectName: `身份${who}的订单`, opportunityId: '', bindOpportunity: false,
    canEdit: true, canEnterOrder: true, canEditApplication: true, contractLocked: false, orderReviewVerified: false,
    contractDetails: { delivery: { leadTimeText: `身份${who}的完整详情` } },
  });
  await page.route(url => url.pathname === path || url.pathname.startsWith(`${path}/`), async route => {
    if (route.request().method() !== 'GET') return route.fallback();
    const who = current.userId === sessionA.userId ? '甲' : '乙';
    if (new URL(route.request().url()).pathname === path) return json(route, { items: [record(who)], total: 1, totalPages: 1 });
    const held = detailGate;
    detailGate = null;
    const item = record(who);
    if (held) { detailStarted.resolve(); await held.promise; }
    if (!decodeURIComponent(new URL(route.request().url()).pathname).endsWith(`/IDENTITY-${who}`)) return json(route, { error: '此身份无权读取旧订单' }, 404);
    return json(route, { item });
  });
  await page.route(/\/api\/production-order-new\/order-applications$/, route => json(route, { canApply: true, canEnter: true, capabilities: { applicationFullDraft: true } }));
  await page.route(/\/api\/production-order-new\/sales-orders\/.*\/execution/, route => json(route, { item: { contracts: [], canManage: false, history: [], completionBlockers: [] } }));
  page.on('pageerror', error => {
    if (error.message !== 'WebSocket closed without opened.') errors.push(error.message);
  });
  page.on('dialog', async dialog => { dialogs.push(dialog.type()); await dialog.dismiss(); });
  await page.goto(`${base}#/orders`);
  await page.getByRole('row', { name: '打开订单 身份甲的订单 详情', exact: true }).waitFor();
  return {
    context, page, blocked, writes, errors, dialogs, telemetry, detailStarted, sessionStarted,
    holdDetail() { detailGate = deferred(); gates.push(detailGate); return detailGate; },
    holdSession() { sessionGate = deferred(); gates.push(sessionGate); return sessionGate; },
    setApiSession(value) { current = structuredClone(value); },
    get appSessionCalls() { return appSessionCalls; },
    async switchSession(value, remote = false) {
      current = structuredClone(value);
      await page.evaluate(({ session, remote }) => {
        sessionStorage.setItem('mj_program_login_session', JSON.stringify(session));
        window.dispatchEvent(new CustomEvent('mj-program-login-session-change', { detail: { session, remote } }));
      }, { session: value, remote });
    },
    async close() { for (const gate of gates) gate.resolve(); await context.close(); },
  };
}

async function scenario(name, options, run) {
  if (filter && !name.includes(filter)) return;
  const test = await setup(options);
  try {
    await run(test);
    assert.deepEqual(test.blocked, []); assert.deepEqual(test.writes, []); assert.deepEqual(test.errors, []);
    assert.deepEqual(test.dialogs, [], 'an already changed identity cannot remain in an old draft behind beforeunload');
    reports.push({ name, passed: true });
  } catch (error) { reports.push({ name, passed: false, error: error.stack }); }
  finally {
    if (evidence) await test.page.screenshot({ path: `${evidence}/${name}.png` });
    await test.close();
  }
}

async function assertNewIdentity(test) {
  await test.page.getByRole('row', { name: '打开订单 身份乙的订单 详情', exact: true }).waitFor();
  assert.equal(await drawer(test.page).count(), 0, 'old identity detail and draft must be destroyed');
  assert.equal(new URL(test.page.url()).searchParams.get('orders-open'), null, 'old order URL must not reopen under the new identity');
  assert.equal(await test.page.locator('.production-order-shell > .platform-sidebar').getByRole('button', { name: /^设置(?:$|\s)/ }).count(), 0);
  assert.equal(await test.page.evaluate(() => JSON.parse(sessionStorage.getItem('mj_program_login_session')).userId), sessionB.userId);
  assert.equal(await test.page.evaluate(() => sessionStorage.getItem('identity_document_loads')), '2');
}

try {
  if (evidence) await mkdir(evidence, { recursive: true });
  await scenario('local-identity-delayed-detail-and-session', {}, async test => {
    const detail = test.holdDetail(), session = test.holdSession();
    await test.page.getByRole('row', { name: '打开订单 身份甲的订单 详情', exact: true }).click();
    await test.detailStarted.promise;
    await test.page.evaluate(() => window.dispatchEvent(new Event('focus')));
    await test.sessionStarted.promise;
    await test.switchSession(sessionB);
    detail.resolve(); session.resolve();
    await test.page.waitForTimeout(200);
    assert.equal(await drawer(test.page).getByRole('heading', { name: '身份甲的订单', exact: true }).count(), 0, 'late A detail must not survive after switching to B');
    await assertNewIdentity(test);
  });
  for (const remote of [false, true]) {
    await scenario(`${remote ? 'remote' : 'local'}-identity-discards-old-draft`, {}, async test => {
      if (remote) {
        await test.page.getByRole('row', { name: '打开订单 身份甲的订单 详情', exact: true }).click();
        await drawer(test.page).getByRole('button', { name: '编辑', exact: true }).click();
        assert.ok(new URL(test.page.url()).searchParams.get('orders-open'));
      } else await test.page.locator('[data-ai-action="orders.apply"]').click();
      await drawer(test.page).getByRole('textbox', { name: '项目名称', exact: true }).fill('仅属于身份甲的草稿');
      await test.switchSession(sessionB, remote);
      await assertNewIdentity(test);
    });
  }
  await scenario('same-identity-permission-refresh-keeps-draft', {}, async test => {
    await test.page.locator('[data-ai-action="orders.apply"]').click();
    const name = drawer(test.page).getByRole('textbox', { name: '项目名称', exact: true });
    await name.fill('同身份权限刷新保留草稿');
    const beforeUrl = test.page.url();
    const next = { ...sessionA, canManageApp: false, appPermission: 'user', businessRoles: ['sales'] };
    test.setApiSession(next);
    const response = test.page.waitForResponse(response => /\/api\/production-order-new\/session\/?$/.test(response.url()));
    await test.page.evaluate(() => window.dispatchEvent(new Event('focus')));
    await response;
    await test.page.waitForFunction(() => JSON.parse(sessionStorage.getItem('mj_program_login_session')).canManageApp === false);
    assert.equal(await name.inputValue(), '同身份权限刷新保留草稿');
    assert.equal(test.page.url(), beforeUrl);
    assert.equal(await test.page.evaluate(() => sessionStorage.getItem('identity_document_loads')), '1');
    await test.switchSession({ ...next, tokenExpiresAt: '2099-01-01' });
    assert.equal(await name.inputValue(), '同身份权限刷新保留草稿');
  });
  await scenario('initial-partial-identity-is-enriched-once', { partialSession: true }, async test => {
    assert.equal(test.appSessionCalls, 1);
    assert.equal(await test.page.evaluate(() => sessionStorage.getItem('identity_document_loads')), '1');
    assert.equal(await test.page.evaluate(() => JSON.parse(sessionStorage.getItem('mj_program_login_session')).sessionId), sessionA.sessionId);
  });
} finally {
  await browser.close();
  if (evidence) await writeFile(`${evidence}/report.json`, JSON.stringify(reports, null, 2));
  console.log(JSON.stringify(reports, null, 2));
}
assert.ok(reports.length);
assert.equal(reports.filter(row => !row.passed).length, 0, 'identity isolation scenarios must all pass');
