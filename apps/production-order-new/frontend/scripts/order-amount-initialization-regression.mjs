import assert from 'node:assert/strict';
import { chromium } from 'playwright';
import { installPlatformApiMocks, TEST_PLATFORM_SESSION } from './browser-test-helpers.mjs';
import { installProductionOrderMocks, SMOKE_CUSTOMER, smokeData } from './production-order-smoke-mocks.mjs';

const baseUrl = process.env.BROWSER_BASE_URL || 'http://127.0.0.1:4197/production-order-new/';
const root = '/api/production-order-new/crm-parity';
const applicationsPath = '/api/production-order-new/order-applications';
const opportunities = [
  ['AMOUNT-A', '金额初始化商机甲', 1340370],
  ['AMOUNT-B', '金额初始化商机乙', 2000],
  ['AMOUNT-ZERO', '零金额商机', 0],
  ['AMOUNT-MISSING', '金额未填写商机', null],
].map(([id, name, ourAmount]) => ({
  ...smokeData.crmProject, id, name, ourAmount, totalAmount: 9000000,
  customerFullName: SMOKE_CUSTOMER.fullName,
  customerBusinessInfo: { fullName: SMOKE_CUSTOMER.fullName },
  ownerUserId: TEST_PLATFORM_SESSION.userId, owner: TEST_PLATFORM_SESSION.name,
  businessUserId: 'alternate-smoke-user', businessUserName: '另一位验收用户',
}));
const solutionProduct = { ...smokeData.crmSolutionProduct, salespersonPrice: 120, standardLeadDays: 25 };
const browser = await chromium.launch({ headless: true, ...(process.env.CHROMIUM_PATH ? { executablePath: process.env.CHROMIUM_PATH } : {}), args: ['--no-sandbox'] });

function deferred() {
  let resolve;
  const promise = new Promise((done) => { resolve = done; });
  return { promise, resolve };
}

async function waitForSignal(signal, label, page) {
  let timer;
  try {
    await Promise.race([signal.promise, new Promise((_, reject) => {
      timer = setTimeout(() => reject(new Error(`Timed out: ${label}`)), 10000);
    })]);
  } catch (error) {
    console.error(await page.locator('aside[role="dialog"]').innerText());
    throw error;
  } finally { clearTimeout(timer); }
}

async function json(route, body, status = 200) {
  await route.fulfill({ status, contentType: 'application/json', body: JSON.stringify(body) });
}

async function scenario({ detailGate = null, productGate = null, emptyProducts = false } = {}) {
  const context = await browser.newContext({ viewport: { width: 1440, height: 900 } });
  const page = await context.newPage();
  const problems = [];
  const writes = [];
  const productRequested = deferred();
  const detailRequested = deferred();
  let saved = null;
  await page.route((url) => url.pathname.startsWith('/api/'), (route) => json(route, { error: 'Unmocked test endpoint' }, 501));
  await installProductionOrderMocks(page, { includeWorkspace: false });
  await installPlatformApiMocks(page);
  await page.route(url => url.pathname === applicationsPath, async route => {
    if (route.request().method() === 'GET') return json(route, {
      canApply: true, canEnter: true, capabilities: { applicationFullDraft: true },
    });
    const payload = route.request().postDataJSON();
    writes.push(payload);
    saved = { ...payload, id: 'SAVED-AMOUNT', name: payload.projectName, canEdit: true,
      canEditApplication: true, contractLocked: false, application: { draft: payload } };
    return json(route, { item: saved }, 201);
  });
  await page.route(/\/api\/production-order-new\/crm-parity\/opportunities(?:[/?]|$)/, async (route) => {
    const path = new URL(route.request().url()).pathname;
    if (process.env.DEBUG_AMOUNT_INIT) console.log('source request', path);
    if (path === `${root}/opportunities`) return json(route, { items: opportunities });
    const opportunity = opportunities.find((item) => path.startsWith(`${root}/opportunities/${item.id}`));
    assert.ok(opportunity, path);
    if (path.endsWith('/solution-products')) {
      if (opportunity.id === 'AMOUNT-A') {
        productRequested.resolve();
        if (productGate) await productGate.promise;
      }
      return json(route, { products: emptyProducts ? [] : [{ ...solutionProduct, opportunityId: opportunity.id }] });
    }
    if (opportunity.id === 'AMOUNT-A') {
      detailRequested.resolve();
      if (detailGate) await detailGate.promise;
    }
    return json(route, { item: opportunity });
  });
  await page.route(/\/api\/production-order-new\/crm-parity\/contracts(?:[/?]|$)/, async (route) => {
    const request = route.request();
    const path = new URL(request.url()).pathname;
    if (request.method() === 'GET') {
      return json(route, path === `${root}/contracts`
        ? { items: saved ? [saved] : [], total: saved ? 1 : 0, capabilities: { manualContractAmount: true, orderProjectInfo: true } }
        : { item: saved });
    }
    assert.fail('New orders must use the order-application endpoint');
  });
  page.on('pageerror', (error) => problems.push(error.message));
  await page.goto(`${baseUrl}#/orders`, { waitUntil: 'load' });
  await page.getByRole('button', { name: '订单申请', exact: true }).click();
  const drawer = page.locator('aside[role="dialog"][aria-labelledby="order-drawer-title"]');
  await drawer.getByRole('radiogroup', { name: '是否绑定商机', exact: true }).getByRole('radio', { name: '是', exact: true }).check();
  const amount = drawer.getByRole('textbox', { name: '合同金额', exact: true });
  const picker = drawer.getByRole('combobox', { name: '绑定商机', exact: true });
  async function choose(id) {
    const opportunity = opportunities.find((item) => item.id === id);
    await picker.click();
    await picker.fill(opportunity.name);
    await page.getByRole('option', { name: new RegExp(opportunity.name) }).click();
  }
  async function expectAmount(value) {
    await page.waitForFunction((expected) => document.querySelector('input[aria-label="合同金额"]')?.value === expected, value);
    assert.equal(await amount.inputValue(), value);
  }
  return { page, context, drawer, amount, choose, expectAmount, writes, problems, productRequested, detailRequested };
}

try {
  // An opportunity without products must still initialize its own amount.
  const empty = await scenario({ emptyProducts: true });
  try {
    await empty.choose('AMOUNT-A');
    await empty.expectAmount('1340370.00');
    await empty.drawer.getByText(/暂无合同产品/).waitFor();
    assert.match(await empty.drawer.getByRole('textbox', { name: '付款约定', exact: true }).inputValue(), /402,111.00.*938,259.00/);
    if (process.env.AMOUNT_INIT_SCREENSHOT_PATH) {
      await empty.amount.scrollIntoViewIfNeeded();
      await empty.page.screenshot({ path: process.env.AMOUNT_INIT_SCREENSHOT_PATH });
    }
    assert.deepEqual(empty.problems, []);
  } finally { await empty.context.close(); }

  // Detail loading blocks edits; products arriving later retain a manual amount.
  const detailGate = deferred();
  const productGate = deferred();
  const delayed = await scenario({ detailGate, productGate });
  try {
    await delayed.choose('AMOUNT-A');
    await waitForSignal(delayed.detailRequested, 'detail request', delayed.page);
    assert.equal(await delayed.amount.isDisabled(), true);
    detailGate.resolve();
    await delayed.expectAmount('1340370.00');
    await waitForSignal(delayed.productRequested, 'product request', delayed.page);
    await delayed.amount.fill('1250000.50');
    productGate.resolve();
    const quantity = delayed.drawer.getByLabel('第 1 行数量', { exact: true });
    await quantity.waitFor();
    await delayed.expectAmount('1250000.50');
    await quantity.fill('3');
    await delayed.expectAmount('1250000.50');
    assert.match(await delayed.drawer.getByText('产品合计（￥）：', { exact: true }).locator('..').textContent(), /360.00/);
    await delayed.drawer.getByLabel('收货地址和收货人信息', { exact: true }).fill('测试收货地址，测试收货人');
    const request = delayed.page.waitForRequest((entry) => entry.method() === 'POST' && new URL(entry.url()).pathname === applicationsPath);
    await delayed.drawer.getByRole('button', { name: '保存', exact: true }).click();
    const payload = (await request).postDataJSON();
    assert.equal(payload.opportunityId, 'AMOUNT-A');
    assert.equal(payload.contractAmount, 1250000.5);
    assert.equal(payload.contractDetails.contractAmountOverride, '1250000.50');
    assert.equal(payload.productLines[0].quantity, 3);
    await delayed.amount.waitFor({ state: 'detached' });
    assert.deepEqual(delayed.problems, []);
  } finally { detailGate.resolve(); productGate.resolve(); await delayed.context.close(); }

  // Switching to a different opportunity resets the default; stale products do not.
  const staleProducts = deferred();
  const switched = await scenario({ productGate: staleProducts });
  try {
    await switched.choose('AMOUNT-A');
    await switched.expectAmount('1340370.00');
    await waitForSignal(switched.productRequested, 'stale product request', switched.page);
    await switched.amount.fill('123.45');
    await switched.choose('AMOUNT-B');
    await switched.expectAmount('2000.00');
    const staleResponse = switched.page.waitForResponse((response) => response.url().includes('/AMOUNT-A/solution-products'));
    staleProducts.resolve();
    await staleResponse;
    await switched.drawer.getByLabel('第 1 行数量', { exact: true }).fill('4');
    await switched.expectAmount('2000.00');
    await switched.choose('AMOUNT-ZERO');
    await switched.drawer.getByLabel('第 1 行数量', { exact: true }).waitFor();
    await switched.expectAmount('0.00');
    await switched.choose('AMOUNT-MISSING');
    await switched.expectAmount('240.00');
    await switched.drawer.getByLabel('第 1 行数量', { exact: true }).fill('3');
    await switched.expectAmount('360.00');
    assert.deepEqual(switched.problems, []);
  } finally { staleProducts.resolve(); await switched.context.close(); }
  console.log(JSON.stringify({ ok: true, initialized: 1340370, saved: 1250000.5, scenarios: ['empty products', 'detail loading', 'delayed products', 'manual edits', 'new source defaults', 'stale response', 'explicit zero', 'missing amount uses products'] }));
} finally {
  await browser.close();
}
