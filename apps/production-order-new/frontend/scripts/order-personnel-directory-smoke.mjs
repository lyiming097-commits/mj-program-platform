import assert from 'node:assert/strict';
import { mkdir, writeFile } from 'node:fs/promises';
import { chromium } from 'playwright';
import { TEST_PLATFORM_SESSION } from './browser-test-helpers.mjs';
import { installProductionOrderMocks, smokeData } from './production-order-smoke-mocks.mjs';

const base = process.env.BROWSER_BASE_URL || 'http://127.0.0.1:22007/production-order-new/';
const evidence = process.env.STAGE_SCREENSHOT_DIR || '';
const directoryPath = '/api/production-order-new/order-applications/directory';
const applicationsPath = '/api/production-order-new/order-applications';
const contractsPath = '/api/production-order-new/crm-parity/contracts';
const clone = value => structuredClone(value);
const person = (userId, name, pinyin, pinyinInitials, department) => ({ id: userId, userId, name, pinyin, pinyinInitials, departments: [department] });
const sales = person('sales-jiang', '江颂扬', 'jiang song yang', 'jsy', '销售部');
const handler = person('handler-liu', '刘晓云', 'liu xiao yun', 'lxy', '商务部');
const dual = person('dual-zhou', '周兼岗', 'zhou jian gang', 'zjg', '业务协同部');
const directory = { ok: true, sales: [sales, dual], handlers: [handler, dual], orgRevision: 'personnel-scope-1', capabilities: { orderRoleCandidates: true } };
const reports = [], blocked = [], transportWarnings = [];
const browser = await chromium.launch({ headless: true, args: ['--no-sandbox'], ...(process.env.CHROMIUM_PATH ? { executablePath: process.env.CHROMIUM_PATH } : {}) });
const json = (route, value, status = 200) => route.fulfill({ status, contentType: 'application/json', body: JSON.stringify(value) });

function deferred() {
  let resolve;
  const promise = new Promise(done => { resolve = done; });
  return { promise, resolve };
}

async function scenario(name, { width = 1440, plans = [], session = TEST_PLATFORM_SESSION } = {}) {
  const context = await browser.newContext({ viewport: { width, height: width === 1440 ? 900 : 768 }, serviceWorkers: 'block' });
  await context.route(url => url.pathname.startsWith('/api/'), async route => {
    blocked.push(`${name}: ${route.request().method()} ${route.request().url()}`);
    await json(route, { error: 'Unmocked API blocked by personnel-directory smoke' }, 503);
  });
  const page = await context.newPage();
  page.setDefaultTimeout(10000);
  await installProductionOrderMocks(page, { includeWorkspace: false });
  let currentSession = clone(session);
  let currentDirectory = directory;
  await page.addInitScript(value => {
    if (!sessionStorage.getItem('mj_program_login_session')) sessionStorage.setItem('mj_program_login_session', JSON.stringify(value));
    sessionStorage.setItem('personnelDocumentLoads', String(Number(sessionStorage.getItem('personnelDocumentLoads') || 0) + 1));
  }, currentSession);
  await page.route(/\/api\/auth\/session\/validate/, route => json(route, currentSession));
  await page.route(/\/api\/production-order-new\/session/, route => json(route, currentSession));
  const failures = [], requests = [], writes = [], fullDirectoryRequests = [];
  page.on('pageerror', error => {
    if (error.message === 'WebSocket closed without opened.' && ['127.0.0.1', 'localhost', '[::1]'].includes(new URL(base).hostname)) transportWarnings.push(error.message);
    else failures.push(error.message);
  });
  await page.route(url => url.pathname.startsWith('/api/'), async route => {
    if (['GET', 'HEAD', 'OPTIONS'].includes(route.request().method())) return route.fallback();
    writes.push({ path: new URL(route.request().url()).pathname, method: route.request().method(), payload: route.request().postDataJSON() });
    return json(route, { error: 'This UI-only smoke must not write business data' }, 503);
  });
  const record = {
    ...clone(smokeData.crmContract), id: 'PERSONNEL-HISTORY', contractId: 'PERSONNEL-HISTORY', name: '岗位人员验收订单', projectName: '岗位人员验收订单',
    opportunityId: '', opportunityName: '', bindOpportunity: false, contractLocked: false, orderReviewVerified: false,
    canEdit: true, canEnterOrder: true, canEditApplication: true, orderLifecycle: 'preorder',
    ownerUserId: 'former-sales', owner: '历史业务员', businessUserId: 'former-handler', businessUserName: '历史商务',
    productLines: [], contractDetails: {}, application: { applicantUserId: currentSession.userId, submittedAt: '2099-01-01T00:00:00Z' },
  };
  const opportunity = { ...clone(smokeData.crmProject), ownerUserId: 'not-a-salesperson', owner: '未配置销售的人员', businessUserId: 'not-a-handler', businessUserName: '未配置商务的人员', contractDetails: {} };
  await page.route(url => url.pathname === directoryPath, async route => {
    assert.equal(route.request().method(), 'GET');
    requests.push({ identity: currentSession.userId });
    const plan = plans.shift();
    const responsePayload = plan?.payload || currentDirectory;
    plan?.started?.resolve();
    if (plan?.ready) await plan.ready.promise;
    return json(route, responsePayload, plan?.status || 200);
  });
  await page.route(url => url.pathname === '/api/production-order-new/crm-parity/directory/employees', route => {
    fullDirectoryRequests.push(route.request().url());
    return json(route, { items: [person('unscoped-person', '不在岗位范围', 'buzai', 'bz', '其他部')] });
  });
  await page.route(url => url.pathname === applicationsPath, route => json(route, { canApply: true, canEnter: true, capabilities: { applicationFullDraft: true } }));
  await page.route(url => url.pathname === contractsPath || url.pathname === `${contractsPath}/${record.id}`, route => json(route,
    new URL(route.request().url()).pathname === contractsPath ? { items: [record], total: 1, totalPages: 1 } : { item: record }));
  await page.route(url => url.pathname === '/api/production-order-new/crm-parity/opportunities', route => json(route, { items: [opportunity] }));
  await page.route(url => url.pathname === `/api/production-order-new/crm-parity/opportunities/${opportunity.id}`, route => json(route, { item: opportunity }));
  await page.route('**/api/production-order-new/sales-orders/*/execution', route => json(route, { item: { contracts: [], canManage: false, history: [], completionBlockers: [] } }));
  await page.goto(`${base}#/orders`);
  try { await page.getByRole('heading', { name: '订单列表', exact: true }).waitFor(); }
  catch (error) { console.error(JSON.stringify({ name, failures, blocked, body: (await page.locator('body').innerText()).slice(0, 3500) })); throw error; }
  const drawer = page.locator('aside[role="dialog"][aria-labelledby="order-drawer-title"]');
  return { name, page, context, drawer, record, opportunity, width, plans, requests, writes, failures, fullDirectoryRequests,
    setDirectory(payload) { currentDirectory = clone(payload); },
    async setSession(next) {
      currentSession = clone(next);
      await page.evaluate(value => {
        sessionStorage.setItem('mj_program_login_session', JSON.stringify(value));
        window.dispatchEvent(new CustomEvent('mj-program-login-session-change', { detail: { session: value, remote: false } }));
      }, currentSession);
    },
  };
}

const field = (test, role) => test.drawer.getByRole('combobox', { name: role, exact: true });
const menu = (test, role) => test.page.getByRole('listbox', { name: role, exact: true });
async function ready(test) { await test.drawer.locator('[data-field="ownerUserId"] [role="combobox"]:enabled').waitFor(); }
async function editExisting(test) {
  await test.page.getByRole('row', { name: `打开订单 ${test.record.name} 详情`, exact: true }).click();
  await test.drawer.getByRole('button', { name: '编辑', exact: true }).click();
}
async function screenshot(test, suffix) {
  if (!evidence) return;
  await mkdir(evidence, { recursive: true });
  await test.page.screenshot({ path: `${evidence}/${test.name}-${suffix}-${test.width}.png` });
}
async function closeScenario(test) {
  assert.deepEqual(test.failures, [], `${test.name}: no JavaScript errors`);
  assert.deepEqual(test.writes, [], `${test.name}: no business writes`);
  assert.deepEqual(test.fullDirectoryRequests, [], `${test.name}: never fetch the unrestricted employee directory`);
  await test.context.close();
}
async function assertRows(test, role, ids) {
  await menu(test, role).waitFor({ state: 'attached' });
  if (!ids.length) await menu(test, role).getByRole('option').first().waitFor({ state: 'detached' });
  assert.deepEqual(await menu(test, role).getByRole('option').evaluateAll(rows => rows.map(row => row.dataset.value)), ids);
}
async function assertSearch(test, role, keyword, expected) {
  await field(test, role).fill(keyword);
  await assertRows(test, role, expected);
}

try {
  for (const width of [1440, 1024]) {
    const test = await scenario(`scope-search-${width}`, { width });
    try {
      await editExisting(test); await ready(test);
      assert.equal(await field(test, '业务员').inputValue(), '历史业务员');
      assert.equal(await field(test, '商务').inputValue(), '历史商务');
      await field(test, '业务员').click();
      assert.match(await field(test, '业务员').getAttribute('placeholder'), /姓名.*拼音/);
      await assertRows(test, '业务员', ['sales-jiang', 'dual-zhou']);
      for (const keyword of ['江颂', 'JIANG SONG YANG', 'jiang-song-yang', "jiang'song'yang", 'JSY', 'sales-jiang']) {
        await assertSearch(test, '业务员', keyword, ['sales-jiang']);
        assert.equal(await menu(test, '业务员').getByText('江颂扬', { exact: true }).count(), 1);
        assert.doesNotMatch(await menu(test, '业务员').innerText(), /jiang|jsy/i, 'pinyin is searchable metadata, never a visible name');
      }
      for (const keyword of ['刘晓云', 'handler-liu', '历史业务员', 'former-sales', '不在岗位范围']) {
        await assertSearch(test, '业务员', keyword, []);
        await field(test, '业务员').press('Enter');
        assert.equal(await field(test, '业务员').getAttribute('data-value'), 'former-sales', 'search or Enter cannot reselect an out-of-scope snapshot');
      }
      await field(test, '业务员').press('Escape');
      assert.equal(await field(test, '业务员').inputValue(), '历史业务员');
      await field(test, '商务').click(); await assertRows(test, '商务', ['handler-liu', 'dual-zhou']);
      for (const keyword of ['刘晓', 'LIU-XIAO-YUN', 'lxy', 'handler-liu']) await assertSearch(test, '商务', keyword, ['handler-liu']);
      await assertSearch(test, '商务', '江颂扬', []);
      await assertSearch(test, '商务', '历史商务', []);
      await assertSearch(test, '商务', 'ZJG', ['dual-zhou']);
      await field(test, '商务').press('Enter');
      assert.equal(await field(test, '商务').getAttribute('data-value'), 'dual-zhou');
      assert.equal(await field(test, '商务').inputValue(), '周兼岗');
      await field(test, '业务员').click(); await assertSearch(test, '业务员', 'zjg', ['dual-zhou']);
      await field(test, '业务员').press('Enter');
      assert.equal(await field(test, '业务员').inputValue(), '周兼岗');
      await field(test, '业务员').click();
      await assertRows(test, '业务员', ['sales-jiang', 'dual-zhou']);
      const bounds = await menu(test, '业务员').boundingBox();
      assert.ok(bounds.x >= 0 && bounds.x + bounds.width <= width && bounds.y >= 0, 'people menu stays in the desktop viewport');
      await screenshot(test, 'sales-options');
      await field(test, '业务员').press('Escape');
      await test.drawer.getByRole('button', { name: '关闭订单详情', exact: true }).click();
      const discard = test.page.getByRole('dialog', { name: '是否放弃修改', exact: true });
      await discard.getByRole('button', { name: '继续编辑', exact: true }).click();
      assert.equal(await field(test, '业务员').inputValue(), '周兼岗', 'draft survives canceling discard');
      reports.push({ name: test.name, roleScoped: true, chinesePinyinIdSearch: true, dualRole: true, historyDisplayOnly: true, keyboard: true, draftProtected: true });
    } finally { await closeScenario(test); }
  }

  for (const [name, plan] of [
    ['directory-failure', { status: 503, payload: { error: '岗位目录暂时不可用', code: 'AUTH_ORG_UNAVAILABLE' } }],
    ['directory-old-api', { status: 404, payload: { error: 'Not found' } }],
    ['directory-capability', { payload: { ok: true, sales: [sales], handlers: [handler] } }],
    ['directory-forbidden', { status: 403, payload: { error: '当前身份没有岗位目录权限' } }],
  ]) {
    const test = await scenario(name, { plans: [plan] });
    try {
      await editExisting(test);
      const retry = test.drawer.getByRole('button', { name: '重新加载人员', exact: true });
      await retry.waitFor();
      assert.equal(await field(test, '业务员').isDisabled(), true);
      assert.equal(await field(test, '商务').isDisabled(), true);
      assert.equal(await field(test, '业务员').inputValue(), '历史业务员');
      assert.equal(await field(test, '商务').inputValue(), '历史商务');
      await screenshot(test, 'disabled');
      await retry.click(); await ready(test);
      assert.equal(test.requests.length, 2);
      await field(test, '业务员').click(); await assertRows(test, '业务员', ['sales-jiang', 'dual-zhou']);
      await field(test, '业务员').press('Escape');
      assert.equal(await field(test, '业务员').inputValue(), '历史业务员', 'retry does not clear saved historical values');
      reports.push({ name, failClosed: true, retry: true, retainedSnapshot: true });
    } finally { await closeScenario(test); }
  }

  {
    const gate = deferred(), started = deferred();
    const target = person('proxy-target-sales', '代理目标销售', 'dailimubiaoxiaoshou', 'dlmbxs', '销售部');
    const test = await scenario('identity-stale-response', { plans: [
      { started, ready: gate },
    ] });
    try {
      await editExisting(test); await started.promise;
      assert.equal(await field(test, '业务员').isDisabled(), true);
      test.setDirectory({ ...directory, sales: [target], handlers: [], orgRevision: 'proxy-org-2' });
      await test.setSession({ ...TEST_PLATFORM_SESSION, sessionId: 'proxy-session', userId: target.userId, name: target.name, actorUserId: TEST_PLATFORM_SESSION.userId, isProxying: true, canManageApp: false, appPermission: 'user', businessRoles: ['sales'] });
      await test.page.waitForFunction(() => sessionStorage.getItem('personnelDocumentLoads') === '2');
      await test.page.getByRole('heading', { name: '订单列表', exact: true }).waitFor();
      assert.equal(await test.drawer.count(), 0, 'identity change destroys the old order drawer');
      gate.resolve();
      await editExisting(test); await ready(test);
      await field(test, '业务员').click(); await assertRows(test, '业务员', [target.userId]);
      await field(test, '业务员').press('Escape');
      await field(test, '商务').click(); await assertRows(test, '商务', []);
      assert.equal(test.requests[0].identity, TEST_PLATFORM_SESSION.userId);
      assert.ok(test.requests.length >= 2);
      assert.ok(test.requests.slice(1).every(row => row.identity === target.userId));
      reports.push({ name: test.name, finalIdentityScope: true, staleResponseIgnored: true, oldDrawerDestroyed: true });
    } finally { gate.resolve(); await closeScenario(test); }
  }

  {
    const test = await scenario('new-application-initial-people');
    try {
      await test.page.getByRole('button', { name: '订单申请', exact: true }).click(); await ready(test);
      assert.equal(await field(test, '业务员').getAttribute('data-value'), '');
      assert.equal(await field(test, '商务').getAttribute('data-value'), '');
      await test.drawer.getByRole('button', { name: '关闭订单详情', exact: true }).click();
      await test.drawer.waitFor({ state: 'hidden' });
      assert.equal(await test.page.getByRole('dialog', { name: '是否放弃修改', exact: true }).count(), 0, 'directory initialization does not create a false dirty state');
      await test.page.getByRole('button', { name: '订单申请', exact: true }).click(); await ready(test);
      await test.drawer.getByRole('radio', { name: '是', exact: true }).check();
      await test.drawer.getByRole('combobox', { name: '绑定商机', exact: true }).click();
      await test.page.getByRole('option', { name: new RegExp(test.opportunity.name) }).click();
      await test.drawer.locator('[data-field="name"] input').waitFor();
      await ready(test);
      assert.equal(await field(test, '业务员').getAttribute('data-value'), '', 'an imported non-sales owner is not valid historical data on a new order');
      assert.equal(await field(test, '商务').getAttribute('data-value'), '', 'an imported non-handler is cleared on a new order');
      assert.equal(await field(test, '业务员').inputValue(), '');
      assert.equal(await field(test, '商务').inputValue(), '');
      reports.push({ name: test.name, noInvalidAutomaticPeople: true, noFalseDirty: true });
    } finally { await closeScenario(test); }
  }

  assert.deepEqual(blocked, [], 'all business requests must be mocked');
  if (evidence) await writeFile(`${evidence}/personnel-browser.json`, JSON.stringify({ reports, blocked, transportWarnings }, null, 2));
  console.log(JSON.stringify({ passed: reports.length, reports, blocked, transportWarnings }, null, 2));
} finally { await browser.close(); }
