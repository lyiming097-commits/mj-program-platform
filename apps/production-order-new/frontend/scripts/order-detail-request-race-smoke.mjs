import assert from 'node:assert/strict';
import { mkdir, writeFile } from 'node:fs/promises';
import { chromium } from 'playwright';
import { installPlatformApiMocks, TEST_PLATFORM_SESSION } from './browser-test-helpers.mjs';
import { installProductionOrderMocks, smokeData } from './production-order-smoke-mocks.mjs';

const baseUrl = process.env.BROWSER_BASE_URL || 'http://127.0.0.1:22007/production-order-new/';
const evidenceDir = process.env.STAGE_SCREENSHOT_DIR || '';
const scenarioFilter = process.env.SCENARIO_FILTER || '';
const contractsPath = '/api/production-order-new/crm-parity/contracts';
const browser = await chromium.launch({ headless: true, args: ['--no-sandbox'], ...(process.env.CHROMIUM_PATH ? { executablePath: process.env.CHROMIUM_PATH } : {}) });
const reports = [];
const json = (route, body, status = 200) => route.fulfill({ status, contentType: 'application/json', body: JSON.stringify(body) });
const clone = value => structuredClone(value);
const drawer = page => page.locator('.sales-order-detail-drawer');
const stage = (page, name) => drawer(page).getByRole('tablist', { name: '订单业务入口', exact: true }).getByRole('tab', { name, exact: true });
const details = Object.fromEntries(['A', 'B'].map(key => [key, {
  ...clone(smokeData.crmContract), id: `RACE-${key}`, name: `异步订单${key}`, projectName: `异步订单${key}`,
  opportunityId: '', bindOpportunity: false, orderNumber: `DD-RACE-${key}`,
  canEnterOrder: true, canVerifyOrderReview: true, canEditApplication: true,
  canEdit: true, contractLocked: false, orderReviewVerified: false, splitLocked: false,
  businessUserId: TEST_PLATFORM_SESSION.userId, ownerUserId: TEST_PLATFORM_SESSION.userId,
  businessUserName: TEST_PLATFORM_SESSION.name, owner: TEST_PLATFORM_SESSION.name,
  orderLifecycle: 'preorder', updatedAt: `race-${key}-1`, productLines: [], splitProductLines: [],
  capabilities: { orderReviewVerification: true },
  contractDetails: { delivery: { leadTimeText: `来自订单${key}完整详情的发货说明` } },
}]));

function deferred() {
  let resolve;
  const promise = new Promise(done => { resolve = done; });
  return { promise, resolve };
}

async function setup({ initialView = '' } = {}) {
  const context = await browser.newContext({ viewport: { width: 1440, height: 900 }, serviceWorkers: 'block' });
  const records = clone(details);
  const blocked = [], writes = [], errors = [], previewWarnings = [];
  await context.route(url => url.pathname.startsWith('/api/'), route => {
    blocked.push({ method: route.request().method(), path: new URL(route.request().url()).pathname });
    return json(route, { error: 'Unmocked API blocked' }, 503);
  });
  const page = await context.newPage();
  page.setDefaultTimeout(7000);
  await installProductionOrderMocks(page, { includeWorkspace: false });
  await installPlatformApiMocks(page);
  await page.route(url => url.pathname.startsWith('/api/'), route => {
    if (['GET', 'HEAD', 'OPTIONS'].includes(route.request().method())) return route.fallback();
    writes.push({ method: route.request().method(), path: new URL(route.request().url()).pathname });
    return json(route, { error: 'This regression must not write business data' }, 503);
  });
  page.on('pageerror', error => {
    if (error.message === 'WebSocket closed without opened.' && ['127.0.0.1', 'localhost'].includes(new URL(baseUrl).hostname)) previewWarnings.push(error.message);
    else errors.push(error.message);
  });
  const pending = new Map(), requested = new Map();
  for (const key of ['A', 'B']) requested.set(key, deferred());
  const held = new Set(['A']);
  await page.route(url => url.pathname === '/api/production-order-new/order-applications', route => json(route, { canApply: true, canEnter: true, handlers: [], capabilities: { applicationFullDraft: true } }));
  await page.route(url => url.pathname === contractsPath || url.pathname.startsWith(`${contractsPath}/`), async route => {
    if (route.request().method() !== 'GET') return route.fallback();
    const path = new URL(route.request().url()).pathname;
    if (path === contractsPath) {
      const items = Object.values(details).map(item => ({ ...clone(item), contractDetails: {} }));
      return json(route, { ok: true, items, total: items.length, totalPages: 1, capabilities: { orderReviewVerification: true } });
    }
    const key = path.endsWith('/RACE-A') ? 'A' : path.endsWith('/RACE-B') ? 'B' : '';
    if (!key) return route.fallback();
    if (held.has(key)) {
      const wait = deferred();
      const item = clone(records[key]);
      pending.set(key, wait);
      requested.get(key).resolve();
      const response = await wait.promise;
      return json(route, response.status === 200 ? { ok: true, item, capabilities: { orderReviewVerification: true } } : { error: `过期订单${key}的详情读取失败` }, response.status);
    }
    requested.get(key).resolve();
    return json(route, { ok: true, item: clone(records[key]), capabilities: { orderReviewVerification: true } });
  });
  const startUrl = new URL(baseUrl);
  if (initialView) { startUrl.searchParams.set('orders-open', details.A.id); startUrl.searchParams.set('orders-detail-view', initialView); }
  startUrl.hash = '/orders';
  await page.goto(startUrl.toString(), { waitUntil: 'load' });
  await page.getByRole('row', { name: `打开订单 ${details.A.name} 详情`, exact: true }).waitFor();
  return {
    context, page, records, held, pending, requested, blocked, writes, errors, previewWarnings,
    async open(key) {
      await page.getByRole('row', { name: `打开订单 ${details[key].name} 详情`, exact: true }).click();
      await requested.get(key).promise;
    },
    async close() {
      await drawer(page).getByRole('button', { name: '关闭订单详情', exact: true }).click();
      await drawer(page).waitFor({ state: 'detached' });
    },
    async release(key, status = 200) {
      const response = page.waitForResponse(response => response.url().includes(`${contractsPath}/${details[key].id}`));
      pending.get(key).resolve({ status });
      await (await response).finished();
      await page.evaluate(() => new Promise(resolve => requestAnimationFrame(() => requestAnimationFrame(resolve))));
    },
  };
}

async function assertCurrent(test, key, { loading = false } = {}) {
  assert.equal(await drawer(test.page).getByRole('heading', { level: 2 }).textContent(), details[key].name, 'a stale detail response must not replace the current order');
  assert.equal(await drawer(test.page).getByText('加载合同详情...', { exact: true }).isVisible(), loading, 'only the current detail request may end its loading state');
  if (!loading) assert.equal(new URL(test.page.url()).searchParams.get('orders-open'), details[key].id, 'the detail URL must retain the current order');
  assert.equal(await drawer(test.page).getByRole('alert').count(), 0, 'a stale request error must not appear on another order');
}

async function scenario(name, options, run) {
  if (scenarioFilter && !name.includes(scenarioFilter)) return;
  const test = await setup(options);
  try {
    await run(test);
    assert.deepEqual(test.blocked, [], 'every API is mocked');
    assert.deepEqual(test.writes, [], 'read-only race regression emits no mutations');
    assert.deepEqual(test.errors, [], 'no application errors');
    reports.push({ scenario: name, passed: true, previewWarnings: test.previewWarnings.length });
  } catch (error) {
    reports.push({ scenario: name, passed: false, error: error.stack });
  } finally {
    if (evidenceDir) await test.page.screenshot({ path: `${evidenceDir}/${name}.png` });
    for (const wait of test.pending.values()) wait.resolve({ status: 200 });
    await test.context.close();
  }
}

try {
  if (evidenceDir) await mkdir(evidenceDir, { recursive: true });
  await scenario('stale-success-after-next-order', {}, async test => {
    await test.open('A'); await test.close(); await test.open('B');
    await stage(test.page, '订单确认').waitFor();
    await test.release('A');
    await assertCurrent(test, 'B');
  });
  await scenario('stale-success-during-next-load', {}, async test => {
    test.held.add('B');
    await test.open('A'); await test.close(); await test.open('B');
    await test.release('A');
    await assertCurrent(test, 'B', { loading: true });
    await test.release('B');
    await assertCurrent(test, 'B');
  });
  await scenario('stale-failure-after-next-order', {}, async test => {
    await test.open('A'); await test.close(); await test.open('B');
    await stage(test.page, '订单确认').waitFor();
    await test.release('A', 500);
    await assertCurrent(test, 'B');
  });
  await scenario('new-application-during-old-load', {}, async test => {
    await test.open('A'); await test.close();
    await test.page.locator('[data-ai-action="orders.apply"]').click();
    const name = drawer(test.page).getByRole('textbox', { name: '项目名称', exact: true });
    await name.fill('新的未保存订单申请');
    await test.release('A');
    assert.equal(await name.inputValue(), '新的未保存订单申请', 'stale detail must preserve the new application draft');
    assert.equal(await drawer(test.page).getByRole('heading', { level: 2 }).textContent(), '新的未保存订单申请');
    assert.equal(new URL(test.page.url()).searchParams.get('orders-open'), null, 'a new draft must not acquire the old order ID');
    assert.equal(await stage(test.page, '订单确认').count(), 0, 'a new application must remain a creation draft');
  });
  await scenario('stale-success-after-same-order-reopen', {}, async test => {
    await test.open('A'); await test.close();
    test.held.delete('A');
    test.records.A.contractDetails.delivery.leadTimeText = '同一订单重新读取后的最新发货说明';
    await test.open('A');
    await stage(test.page, '订单确认').waitFor();
    await drawer(test.page).getByRole('button', { name: '编辑', exact: true }).click();
    const name = drawer(test.page).getByRole('textbox', { name: '项目名称', exact: true });
    await name.fill('重新打开后的编辑草稿');
    await test.release('A');
    assert.equal(await name.inputValue(), '重新打开后的编辑草稿', 'a same-ID stale response must not disturb a new editing session');
    assert.equal(await stage(test.page, '订单确认').isDisabled(), true, 'reopened editing remains protected');
    await drawer(test.page).getByRole('button', { name: '取消', exact: true }).click();
    await test.page.getByRole('dialog', { name: '是否放弃修改', exact: true }).getByRole('button', { name: '确认放弃', exact: true }).click();
    await drawer(test.page).getByRole('button', { name: '编辑', exact: true }).click();
    assert.equal(await drawer(test.page).getByRole('textbox', { name: '发货日期', exact: true }).inputValue(), test.records.A.contractDetails.delivery.leadTimeText, 'discarding edits must retain the latest full detail for the same order');
  });
  await scenario('stale-url-restore-stage', { initialView: 'application' }, async test => {
    await test.requested.get('A').promise;
    await test.close(); await test.open('B');
    await stage(test.page, '订单确认').waitFor();
    await test.release('A');
    await assertCurrent(test, 'B');
    assert.equal(await stage(test.page, '订单确认').getAttribute('aria-selected'), 'true', 'a stale URL restore must not change the current stage');
    assert.equal(new URL(test.page.url()).searchParams.get('orders-detail-view'), null);
  });
  await scenario('detail-load-blocks-edit-and-verify', {}, async test => {
    await test.open('A');
    const edit = drawer(test.page).getByRole('button', { name: '编辑', exact: true });
    const verify = drawer(test.page).locator('[data-ai-action="sales-order.review.verify.open"]');
    assert.ok(await edit.count() === 0 || await edit.isDisabled(), 'editing must wait for full detail, instead of copying a partial list row');
    assert.ok(await verify.count() === 0 || await verify.isDisabled(), 'verification must wait for full detail');
    await test.release('A');
    await edit.click();
    assert.equal(await drawer(test.page).getByRole('textbox', { name: '发货日期', exact: true }).inputValue(), details.A.contractDetails.delivery.leadTimeText, 'editing receives complete saved fulfillment details');
  });
  await scenario('current-detail-failure-requires-retry', {}, async test => {
    await test.open('A');
    await test.release('A', 500);
    const edit = drawer(test.page).getByRole('button', { name: '编辑', exact: true });
    const verify = drawer(test.page).locator('[data-ai-action="sales-order.review.verify.open"]');
    assert.ok(await edit.count() === 0 || await edit.isDisabled(), 'a failed detail load must never allow editing a partial list row');
    assert.ok(await verify.count() === 0 || await verify.isDisabled(), 'failed detail must not be verifiable');
    assert.equal(await drawer(test.page).locator('[data-ai-action="sales-order.actions.open"]').count(), 0, 'failed detail must not offer deletion');
    assert.equal(await stage(test.page, '拆单').count(), 0, 'failed detail must not expose writable downstream stages');
    test.held.delete('A');
    await drawer(test.page).getByRole('button', { name: '重新加载订单详情', exact: true }).click();
    await edit.click();
    assert.equal(await drawer(test.page).getByRole('textbox', { name: '发货日期', exact: true }).inputValue(), details.A.contractDetails.delivery.leadTimeText, 'retry must restore full saved details before editing');
  });
} finally {
  await browser.close();
  if (evidenceDir) await writeFile(`${evidenceDir}/report.json`, `${JSON.stringify(reports, null, 2)}\n`);
  console.log(JSON.stringify(reports, null, 2));
}
assert.ok(reports.length > 0, 'the scenario filter must select at least one detail regression');
assert.equal(reports.filter(report => !report.passed).length, 0, 'detail request race scenarios must all pass');
