import assert from 'node:assert/strict';
import { mkdir, writeFile } from 'node:fs/promises';
import { chromium } from 'playwright';
import { installPlatformApiMocks, TEST_PLATFORM_SESSION } from './browser-test-helpers.mjs';
import { installProductionOrderMocks, smokeData, SMOKE_CUSTOMER, SMOKE_PRODUCT } from './production-order-smoke-mocks.mjs';

const baseUrl = process.env.BROWSER_BASE_URL || 'http://127.0.0.1:22007/production-order-new/';
const origin = new URL(baseUrl).origin;
const previewHostname = new URL(baseUrl).hostname;
const isLocalPreview = ['127.0.0.1', 'localhost', '[::1]'].includes(previewHostname);
const previewWebSocketWarning = new RegExp(`^WebSocket connection to 'ws://${previewHostname.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')}/production-order-new/__preview/ws/production-order-new\\?token=[\\w-]+' failed: Connection closed before receiving a handshake response$`);
const evidenceDir = process.env.STAGE_SCREENSHOT_DIR || '';
const contractsPath = '/api/production-order-new/crm-parity/contracts';
const solutionPath = `/api/production-order-new/crm-parity/opportunities/${smokeData.crmProject.id}/solution-products`;
const linkedPath = '/maijie-mall/#/opportunity/391/solution/72';
const action = '[data-ai-action="contract-products.solution.open"]';
const reports = [], blockedRequests = [], previewTransportWarnings = [];
const browser = await chromium.launch({ headless: true, args: ['--no-sandbox'], ...(process.env.CHROMIUM_PATH ? { executablePath: process.env.CHROMIUM_PATH } : {}) });
const clone = value => structuredClone(value);
const json = (route, body, status = 200) => route.fulfill({ status, contentType: 'application/json', body: JSON.stringify(body) });

function fixture(linked) {
  const company = clone(smokeData.crmCompanyEntityA);
  const line = { id: 'SOLUTION-NAV-LINE', productId: SMOKE_PRODUCT.id, productName: '方案跳转验收产品', kingdeeCode: 'NAV-001', specModel: 'NAV-MODEL', brandModel: '迈杰', unit: '台', quantity: 2, salePrice: 120, taxRate: 13, remark: '当前订单产品' };
  return {
    ...clone(smokeData.crmContract), id: 'SOLUTION-NAV-ORDER', contractId: 'SOLUTION-NAV-ORDER', name: '方案系统跳转验收', projectName: '方案系统跳转验收',
    opportunityId: linked ? smokeData.crmProject.id : '', opportunityName: linked ? smokeData.crmProject.name : '', bindOpportunity: linked,
    ownerUserId: TEST_PLATFORM_SESSION.userId, owner: TEST_PLATFORM_SESSION.name,
    businessUserId: TEST_PLATFORM_SESSION.userId, businessUserName: TEST_PLATFORM_SESSION.name,
    buyerName: SMOKE_CUSTOMER.fullName, customerId: SMOKE_CUSTOMER.id, customerName: SMOKE_CUSTOMER.name,
    customerBusinessInfo: clone(SMOKE_CUSTOMER), sellerName: company.companyName, companyEntityId: String(company.id), companyBusinessInfo: company,
    canEdit: true, canEnterOrder: true, canEditApplication: true, canVerifyOrderReview: true,
    contractLocked: false, orderReviewVerified: false, orderLifecycle: 'preorder', updatedAt: 'solution-navigation-1',
    contractType: '标准合同', contractNo: '', contractAmount: 240, productLines: [line], splitProductLines: [], auxiliaryExpenses: [],
    contractDetails: { productLines: [line], projectInfo: { ...clone(smokeData.crmProject), customerId: SMOKE_CUSTOMER.id, customerName: SMOKE_CUSTOMER.name }, buyerType: '终端用户', buyerSourceId: SMOKE_CUSTOMER.id, buyerName: SMOKE_CUSTOMER.fullName, buyerBusinessInfo: clone(SMOKE_CUSTOMER), sellerBusinessInfo: company, payment: { mode: 'manual', manualTerm: '发货前付清。' }, delivery: { leadTimeText: '发货日期：客户进行预付款后25天内完成发货。', address: '杭州市测试路1号' } },
  };
}

function portalHost({ channel, existingMall, response }) {
  return `<!doctype html><html><head><meta charset="utf-8"></head><body style="margin:0;overflow:hidden">
  <iframe data-portal-embed title="订单应用" src="${baseUrl}#/orders" style="display:block;width:100vw;height:100vh;border:0"></iframe>
  <script>
  const config = ${JSON.stringify({ channel, existingMall, response })};
  const order = document.querySelector('[data-portal-embed]');
  let mall = null, nextWindow = 0;
  const pendingActions = [];
  const state = window.__portal = { requests: [], cancellations: [], eventAttempts: 0, created: 0, reused: 0, active: 'production-order-new', response: config.response };
  function ensureMall(url) {
    if (mall) state.reused += 1;
    else {
      mall = document.createElement('iframe');
      mall.title = '方案系统应用窗口';
      mall.dataset.workspaceId = 'mall-window-' + (++nextWindow);
      mall.style.cssText = 'display:none;width:100vw;height:100vh;border:0';
      document.body.appendChild(mall);
      state.created += 1;
    }
    mall.src = url;
    return mall;
  }
  function activateMall(url) {
    ensureMall(url);
    order.style.display = 'none';
    mall.style.display = 'block';
    state.active = 'maijie-mall';
  }
  state.activateOrder = () => {
    order.style.display = 'block';
    if (mall) mall.style.display = 'none';
    state.active = 'production-order-new';
  };
  state.snapshot = () => ({ requests: state.requests, cancellations: state.cancellations, eventAttempts: state.eventAttempts, created: state.created, reused: state.reused, active: state.active, mallWindow: mall?.dataset.workspaceId || null, mallUrl: mall?.src || null });
  function accept(channel, detail, reply) {
    const signal = channel === 'event' ? detail.signal : null;
    const request = { channel, appId: detail.appId, url: detail.url, requestId: detail.requestId || '', hasAbortSignal: !!signal && typeof signal.addEventListener === 'function', cancelled: false, settled: false, completionAttempts: 0, suppressedOpenAttempts: 0 };
    const index = state.requests.push(request) - 1;
    const cancel = kind => {
      if (request.cancelled || request.settled) return;
      request.cancelled = true;
      state.cancellations.push({ index, kind, appId: request.appId, requestId: request.requestId });
    };
    const complete = (ok, message = '', navigate = false) => {
      request.completionAttempts += 1;
      if (request.cancelled) {
        if (ok && navigate) request.suppressedOpenAttempts += 1;
        return false;
      }
      if (request.settled) return false;
      request.settled = true;
      if (ok && navigate) activateMall(detail.url);
      reply(ok, message);
      return true;
    };
    pendingActions.push({ cancel, complete });
    if (request.hasAbortSignal) {
      signal.addEventListener('abort', () => cancel('abort-signal'), { once: true });
      if (signal.aborted) cancel('abort-signal');
    }
    state.reply = complete;
    if (state.response === 'success') complete(true, '', true);
    else if (state.response === 'reject') complete(false, '门户无权打开方案系统，请联系管理员');
  }
  // Simulate accepting a delayed unsaved-window confirmation, even after cancellation.
  // Cancellation must prevent this queued host action from opening the old destination.
  state.completeRequest = (index, ok = true, message = '', navigate = true) => pendingActions[index].complete(ok, message, navigate);
  document.addEventListener('mj.portal.app.open', event => {
    state.eventAttempts += 1;
    if (config.channel !== 'event') return;
    event.preventDefault();
    accept('event', event.detail, event.detail.reply);
  });
  window.addEventListener('message', event => {
    if (event.origin !== location.origin || event.source !== order.contentWindow) return;
    const request = event.data;
    if (request?.type === 'mj.portal.app.open.cancel') {
      if (request.appId !== 'maijie-mall' || !request.requestId) return;
      const index = state.requests.findIndex(item => item.channel === 'message' && item.requestId === request.requestId && item.appId === request.appId);
      if (index >= 0) pendingActions[index].cancel('message');
      return;
    }
    if (request?.type !== 'mj.portal.app.open') return;
    accept('message', request, (ok, message) => order.contentWindow.postMessage({ type: 'mj.portal.app.open.result', requestId: request.requestId, ok, message }, location.origin));
  });
  if (config.existingMall) ensureMall(location.origin + '/maijie-mall/');
  </script></body></html>`;
}

async function scenario(name, { width = 1440, linked = true, embedded = true, channel = 'event', existingMall = false, response = 'success', projectDetailUrl = linkedPath } = {}) {
  const context = await browser.newContext({ viewport: { width, height: width === 1440 ? 900 : 768 }, serviceWorkers: 'block' });
  assert.equal((await context.cookies()).some(cookie => cookie.name === 'mj_frontend_preview'), false);
  const windowOpenCalls = [];
  await context.exposeBinding('__recordUnexpectedWindowOpen', (_source, args) => windowOpenCalls.push(args));
  await context.addInitScript(() => {
    window.open = (...args) => { window.__recordUnexpectedWindowOpen(args.map(String)); return null; };
  });
  await context.route(url => ['http:', 'https:'].includes(url.protocol) && url.origin !== origin, async route => {
    blockedRequests.push({ scenario: name, unexpectedDestination: route.request().url() });
    await route.abort();
  });
  await context.route(url => url.pathname.startsWith('/api/'), async route => {
    blockedRequests.push({ scenario: name, path: new URL(route.request().url()).pathname, method: route.request().method() });
    await json(route, { error: 'Unmocked API blocked by solution-navigation smoke' }, 503);
  });
  await context.route(url => url.pathname === '/maijie-mall/', route => route.fulfill({ contentType: 'text/html; charset=utf-8', body: '<!doctype html><html><head><meta charset="utf-8"><title>方案系统模拟页</title></head><body><h1>方案系统模拟页</h1></body></html>' }));
  const page = await context.newPage();
  page.setDefaultTimeout(10000);
  const failures = [], mutations = [], requests = [], plans = [], expectedHttpErrors = [];
  page.on('pageerror', error => {
    if (isLocalPreview && error.message === 'WebSocket closed without opened.') previewTransportWarnings.push(error.message);
    else failures.push(`pageerror: ${error.message}`);
  });
  page.on('requestfailed', request => failures.push(`requestfailed: ${request.method()} ${request.url()} ${request.failure()?.errorText}`));
  page.on('console', message => {
    if (!['warning', 'error'].includes(message.type())) return;
    const text = message.text();
    if (isLocalPreview && (text === '[vite] failed to connect to websocket (Error: WebSocket closed without opened.). ' || previewWebSocketWarning.test(text))) previewTransportWarnings.push('preview HMR websocket handshake closed');
    else if (expectedHttpErrors.length && new URL(message.location().url || origin).pathname === solutionPath && /^Failed to load resource: the server responded with a status of 503/.test(text)) expectedHttpErrors.shift();
    else failures.push(`console: ${text}`);
  });
  context.on('request', request => {
    if (new URL(request.url()).pathname.startsWith('/api/') && !['GET', 'HEAD', 'OPTIONS'].includes(request.method())) mutations.push({ method: request.method(), url: request.url() });
  });
  await installProductionOrderMocks(page, { includeWorkspace: false });
  await installPlatformApiMocks(page);
  const record = fixture(linked);
  await page.route(url => url.pathname.startsWith('/api/'), async route => {
    if (['GET', 'HEAD', 'OPTIONS'].includes(route.request().method())) return route.fallback();
    return json(route, { error: 'Navigation must not mutate business data' }, 503);
  });
  await page.route(url => url.pathname === '/api/production-order-new/order-applications', route => json(route, { canApply: true, canEnter: true, capabilities: { applicationFullDraft: true } }));
  await page.route(url => url.pathname === '/api/production-order-new/order-applications/directory', route => json(route, { sales: [{ userId: TEST_PLATFORM_SESSION.userId, name: TEST_PLATFORM_SESSION.name }], handlers: [{ userId: TEST_PLATFORM_SESSION.userId, name: TEST_PLATFORM_SESSION.name }], capabilities: { orderRoleCandidates: true } }));
  await page.route(url => url.pathname === contractsPath || url.pathname === `${contractsPath}/${record.id}`, route => json(route, new URL(route.request().url()).pathname === contractsPath ? { items: [record], total: 1, totalPages: 1, capabilities: { orderProjectInfo: true, manualContractAmount: true, orderReviewVerification: true } } : { item: record }));
  await page.route(url => url.pathname === solutionPath, async route => {
    requests.push({ path: new URL(route.request().url()).pathname, method: route.request().method() });
    assert.equal(route.request().method(), 'GET', 'opening a solution must never create it');
    const plan = plans.shift();
    plan?.started?.();
    if (plan?.ready) await plan.ready;
    const status = plan?.status || 200;
    if (status >= 400) expectedHttpErrors.push(status);
    return json(route, status >= 400 ? { error: '方案读取失败，请重试' } : { ok: true, items: [], projectDetailUrl }, status);
  });
  await page.route('**/api/production-order-new/sales-orders/*/execution', route => json(route, { item: { contracts: [], canManage: false, history: [], completionBlockers: [] } }));
  if (embedded) {
    await page.route(`${origin}/__order-solution-test-host`, route => route.fulfill({ contentType: 'text/html; charset=utf-8', body: portalHost({ channel, existingMall, response }) }));
    await page.goto(`${origin}/__order-solution-test-host`);
  } else await page.goto(`${baseUrl}#/orders`);
  const app = embedded ? await (await page.locator('iframe[data-portal-embed]').elementHandle()).contentFrame() : page;
  try { await app.getByRole('row', { name: `打开订单 ${record.name} 详情`, exact: true }).click(); }
  catch (error) { console.error('Scenario diagnostic:', name, app.url(), await app.locator('body').innerText(), failures); throw error; }
  const drawer = app.getByRole('dialog', { name: record.name, exact: true });
  const products = drawer.getByRole('group', { name: '合同产品', exact: true });
  await products.getByRole('heading', { name: '合同产品', exact: true }).waitFor();
  if (linked) await products.locator(action).waitFor();
  const sourceUrl = app.url();
  return { name, context, page, app, drawer, products, record, width, embedded, channel, existingMall, sourceUrl, requests, plans, failures, mutations, windowOpenCalls };
}

async function geometry(test, editing) {
  const { products, page, width } = test;
  const button = products.getByRole('button', { name: '打开方案系统', exact: true });
  assert.equal(await button.getAttribute('data-ai-action'), 'contract-products.solution.open');
  assert.equal(await button.getAttribute('type'), 'button');
  await button.scrollIntoViewIfNeeded();
  const bounds = await button.boundingBox(), heading = await products.getByRole('heading', { name: '合同产品', exact: true }).boundingBox();
  assert.ok(bounds.x > heading.x + heading.width, 'solution action is to the right of the product title');
  assert.ok(bounds.x >= 0 && bounds.x + bounds.width <= width, 'the entire action stays in the desktop viewport');
  if (editing) {
    const add = await products.getByRole('button', { name: '新增产品', exact: true }).boundingBox();
    assert.ok(bounds.x + bounds.width <= add.x && Math.abs(bounds.y - add.y) <= 2, 'solution action is on the left of Add Product in the same row');
  } else assert.equal(await products.getByRole('button', { name: '新增产品', exact: true }).count(), 0);
  if (evidenceDir) await page.screenshot({ path: `${evidenceDir}/${test.name}-${editing ? 'edit' : 'view'}.png` });
}

async function snapshot(test) {
  return {
    url: test.app.url(),
    scroll: await test.drawer.locator('[data-ai-component="sales-order-detail-stage-body"]').evaluate(element => ({ top: element.scrollTop, left: element.scrollLeft })),
    products: await test.products.locator('input').evaluateAll(nodes => nodes.map(node => ({ label: node.getAttribute('aria-label'), value: node.value }))),
    tableScroll: await test.products.locator('.product-detail-scroll').evaluate(element => element.scrollLeft),
  };
}

async function hostState(test) {
  return test.page.evaluate(() => window.__portal.snapshot());
}

async function settle(test) {
  await test.app.evaluate(() => new Promise(resolve => requestAnimationFrame(() => requestAnimationFrame(resolve))));
}

async function openAndCheck(test, key, expectedPath) {
  const button = test.products.locator(action);
  await button.focus();
  const before = await snapshot(test);
  const beforeHost = await hostState(test);
  await button.press(key);
  await test.page.waitForFunction(count => window.__portal.requests.length === count + 1 && window.__portal.active === 'maijie-mall', beforeHost.requests.length);
  const mall = test.page.frameLocator('iframe[title="方案系统应用窗口"]');
  await mall.getByRole('heading', { name: '方案系统模拟页', exact: true }).waitFor();
  const afterHost = await hostState(test);
  assert.equal(afterHost.requests.at(-1).channel, test.channel);
  assert.equal(afterHost.requests.at(-1).appId, 'maijie-mall');
  assert.equal(afterHost.requests.at(-1).url, `${origin}${expectedPath}`);
  assert.equal(afterHost.mallUrl, `${origin}${expectedPath}`);
  assert.equal(afterHost.created, 1, 'the Portal must have exactly one Mall application window');
  assert.equal(await test.page.locator('iframe[title="方案系统应用窗口"]').count(), 1);
  if (beforeHost.mallWindow) {
    assert.equal(afterHost.mallWindow, beforeHost.mallWindow, 'an existing Mall application window must be reused');
    assert.equal(afterHost.reused, beforeHost.reused + 1);
  }
  await test.page.evaluate(() => window.__portal.activateOrder());
  await button.waitFor({ state: 'visible' });
  assert.equal(await button.isEnabled(), true, 'the matching successful host acknowledgment completes navigation');
  assert.deepEqual(await snapshot(test), before, 'switching Portal application windows must preserve source URL, draft inputs and both scroll positions');
  assert.equal(await test.app.getByRole('alertdialog', { name: /放弃/ }).count(), 0, 'switching Portal windows must not leave or discard the order draft');
  await assertClean(test);
}

async function editProducts(test) {
  await test.drawer.getByRole('button', { name: '编辑', exact: true }).click();
  await test.products.getByRole('textbox', { name: '第 1 行产品名称', exact: true }).fill('尚未保存的订单产品');
  await test.products.getByRole('spinbutton', { name: '第 1 行数量', exact: true }).fill('7');
  await test.products.locator(action).scrollIntoViewIfNeeded();
  await test.products.locator('.product-detail-scroll').evaluate(element => { element.scrollLeft = 140; });
}

async function assertClean(test, { sourcePreserved = true } = {}) {
  await settle(test);
  assert.deepEqual(test.mutations, [], 'navigation must not save, import, create or mutate any business record');
  assert.deepEqual(test.failures, []);
  assert.equal(test.context.pages().length, 1, 'Portal navigation must retain one browser page');
  assert.deepEqual(test.windowOpenCalls, [], 'navigation must never call window.open');
  if (sourcePreserved) assert.equal(test.app.url(), test.sourceUrl);
}

async function beginPendingRead(test, { status = 200, doubleClick = false } = {}) {
  let release, markStarted;
  const ready = new Promise(resolve => { release = resolve; });
  const started = new Promise(resolve => { markStarted = resolve; });
  test.plans.push({ ready, started: markStarted, status });
  if (doubleClick) await test.products.locator(action).dblclick();
  else await test.products.locator(action).click();
  await started;
  assert.equal(await test.products.locator(action).isDisabled(), true);
  assert.equal((await hostState(test)).requests.length, 0, 'the Portal cannot navigate before the solution lookup completes');
  return { release };
}

async function finishPendingResponse(test, release) {
  const response = test.page.waitForResponse(value => new URL(value.url()).pathname === solutionPath);
  release();
  await (await response).finished();
  await settle(test);
}

async function assertHostCancelled(test, index) {
  await test.page.waitForFunction(index => window.__portal.requests[index]?.cancelled === true, index);
  const host = await hostState(test);
  const request = host.requests[index];
  const cancellations = host.cancellations.filter(item => item.index === index);
  assert.equal(request.settled, false, 'the queued host action was cancelled before it completed');
  assert.equal(cancellations.length, 1, 'the order helper must actually cancel the pending host action once');
  assert.equal(cancellations[0].kind, test.channel === 'event' ? 'abort-signal' : 'message');
  assert.equal(cancellations[0].appId, 'maijie-mall');
  if (test.channel === 'event') assert.equal(request.hasAbortSignal, true, 'the custom event must carry its real AbortSignal');
  else {
    assert.ok(request.requestId, 'message cancellation must identify the pending open request');
    assert.equal(cancellations[0].requestId, request.requestId);
  }
  const completed = await test.page.evaluate(index => window.__portal.completeRequest(index, true, '', true), index);
  assert.equal(completed, false, 'accepting the old host confirmation must be suppressed by cancellation');
  const after = await hostState(test);
  assert.equal(after.requests[index].suppressedOpenAttempts, request.suppressedOpenAttempts + 1);
  assert.equal(after.created, host.created);
  assert.equal(after.reused, host.reused);
  assert.equal(after.mallUrl, host.mallUrl);
  assert.equal(after.active, 'production-order-new');
}

async function assertFreshRetry(test) {
  const host = await hostState(test);
  assert.equal(host.requests.length, 2, 'retry must create one new host request');
  assert.equal(host.requests[0].cancelled, true);
  assert.equal(host.requests[1].cancelled, false);
  assert.equal(host.requests[1].settled, true, 'the new request must complete normally');
  if (test.channel === 'message') assert.notEqual(host.requests[1].requestId, host.requests[0].requestId, 'retry must not reuse a cancelled request ID');
  await assertHostCancelled(test, 0);
  assert.equal(await test.products.getByRole('alert').count(), 0);
}

async function changeContext(test, change) {
  if (change === 'order-closed') {
    await test.drawer.getByRole('button', { name: '关闭订单详情', exact: true }).click();
    await test.drawer.waitFor({ state: 'detached' });
  } else {
    await test.app.evaluate(() => {
      window.__previousIdentityDocument = true;
      const key = 'mj_program_login_session';
      const session = JSON.parse(sessionStorage.getItem(key));
      sessionStorage.setItem(key, JSON.stringify({ ...session, userId: 'changed-user', actorUserId: 'changed-user', sessionId: 'changed-session' }));
      window.dispatchEvent(new Event('mj-program-login-session-change'));
    });
    await test.app.waitForFunction(() => !window.__previousIdentityDocument);
    await test.app.getByRole('row', { name: `打开订单 ${test.record.name} 详情`, exact: true }).waitFor();
  }
}

try {
  if (evidenceDir) await mkdir(evidenceDir, { recursive: true });
  for (const width of [1440, 1024]) {
    for (const channel of ['event', 'message']) {
      const test = await scenario(`portal-${channel}-${width}`, { width, channel, existingMall: width === 1024 });
      try {
        await geometry(test, false);
        await openAndCheck(test, 'Enter', linkedPath);
        await editProducts(test);
        await geometry(test, true);
        await openAndCheck(test, 'Space', linkedPath);
        assert.equal(await test.products.getByRole('textbox', { name: '第 1 行产品名称', exact: true }).inputValue(), '尚未保存的订单产品');
        assert.equal(await test.products.getByRole('spinbutton', { name: '第 1 行数量', exact: true }).inputValue(), '7');
        assert.equal(test.requests.length, 2);
        const host = await hostState(test);
        assert.equal(host.eventAttempts, 2);
        assert.equal(host.requests.length, 2, 'custom event and fallback message must not open two windows');
        await assertClean(test);
        reports.push({ scenario: test.name, channel, viewAndEdit: true, keyboardEnterAndSpace: true, linkedTarget: true, sourceDraftAndScrollPreserved: true, mallInitiallyOpen: test.existingMall, mallWindowCount: host.created, reusedOnSecondOpen: true });
      } finally { await test.context.close(); }
    }
  }
  for (const [name, options] of [['missing-url-home', { projectDetailUrl: '', channel: 'message' }]]) {
    const test = await scenario(name, options);
    try {
      await openAndCheck(test, 'Enter', '/maijie-mall/');
      assert.equal(test.requests.length, options.linked === false ? 0 : 1);
      await assertClean(test);
      reports.push({ scenario: name, homepageFallback: true, solutionReads: test.requests.length });
    } finally { await test.context.close(); }
  }
  const unlinkedDouble = await scenario('unsaved-opportunity-navigation', { linked: false });
  try {
    assert.equal(await unlinkedDouble.products.locator(action).count(), 0);
    await unlinkedDouble.drawer.getByRole('button', { name: '编辑', exact: true }).click();
    assert.equal(await unlinkedDouble.products.locator(action).count(), 0);
    await unlinkedDouble.drawer.getByRole('radiogroup', { name: '是否绑定商机', exact: true }).getByRole('radio', { name: '是', exact: true }).click();
    await unlinkedDouble.drawer.getByRole('combobox', { name: '绑定商机', exact: true }).click();
    await unlinkedDouble.app.getByRole('option').filter({ hasText: smokeData.crmProject.name }).click();
    assert.equal(await unlinkedDouble.drawer.getByRole('combobox', { name: '绑定商机', exact: true }).inputValue(), smokeData.crmProject.name);
    await unlinkedDouble.products.locator(action).waitFor();
    await openAndCheck(unlinkedDouble, 'Enter', linkedPath);
    assert.equal(unlinkedDouble.requests.length, 1, 'the selected opportunity can be opened before saving');
    await unlinkedDouble.drawer.getByRole('radiogroup', { name: '是否绑定商机', exact: true }).getByRole('radio', { name: '否', exact: true }).click();
    assert.equal(await unlinkedDouble.products.locator(action).count(), 0, 'removing the draft association hides the action immediately');
    await assertClean(unlinkedDouble);
    reports.push({ scenario: unlinkedDouble.name, hiddenWithoutOpportunity: true, selectedUnsavedOpportunityOpens: true, removedAssociationHidden: true, writes: 0 });
  } finally { await unlinkedDouble.context.close(); }
  const newApplication = await scenario('new-application-unsaved-navigation', { linked: false });
  try {
    await newApplication.drawer.getByRole('button', { name: '关闭订单详情', exact: true }).click();
    await newApplication.app.locator('[data-ai-action="orders.apply"]').click();
    const drawer = newApplication.app.locator('.sales-order-detail-drawer');
    assert.equal(await drawer.locator(action).count(), 0);
    await drawer.getByRole('radio', { name: '是', exact: true }).click();
    await drawer.getByRole('combobox', { name: '绑定商机', exact: true }).click();
    await newApplication.app.getByRole('option').filter({ hasText: smokeData.crmProject.name }).click();
    const button = drawer.locator(action);
    await button.waitFor();
    const projectName = drawer.getByRole('textbox', { name: '项目名称', exact: true });
    await projectName.fill('未保存申请直接查看商城方案');
    await button.click();
    await newApplication.page.waitForFunction(() => window.__portal.active === 'maijie-mall');
    assert.equal((await hostState(newApplication)).requests.at(-1).url, `${origin}${linkedPath}`);
    await newApplication.page.evaluate(() => window.__portal.activateOrder());
    assert.equal(await projectName.inputValue(), '未保存申请直接查看商城方案');
    assert.equal(await drawer.getByRole('combobox', { name: '绑定商机', exact: true }).inputValue(), smokeData.crmProject.name);
    assert.deepEqual(newApplication.mutations, [], 'opening the selected opportunity must not save a new application');
    await assertClean(newApplication, { sourcePreserved: false });
    if (evidenceDir) await newApplication.page.screenshot({ path: `${evidenceDir}/new-application-unsaved-navigation.png` });
    reports.push({ scenario: newApplication.name, selectedUnsavedOpportunityOpens: true, newApplicationDraftPreserved: true, writes: 0 });
  } finally { await newApplication.context.close(); }
  const failure = await scenario('failure-retry');
  try {
    await editProducts(failure);
    const button = failure.products.locator(action);
    await button.focus();
    const before = await snapshot(failure);
    const pending = await beginPendingRead(failure, { status: 503, doubleClick: true });
    assert.equal(failure.requests.length, 1, 'a double click must issue one solution read');
    await finishPendingResponse(failure, pending.release);
    await failure.products.getByRole('alert').filter({ hasText: /方案读取失败/ }).waitFor();
    assert.equal(await button.isEnabled(), true, 'a failed open can be retried');
    assert.deepEqual(await snapshot(failure), before, 'a failed lookup must preserve the order draft and scroll');
    if (evidenceDir) await failure.page.screenshot({ path: `${evidenceDir}/failure-retry-error.png` });
    await openAndCheck(failure, 'Enter', linkedPath);
    assert.equal(await failure.products.getByRole('alert').count(), 0, 'successful retry clears the previous error');
    assert.equal(failure.requests.length, 2);
    await assertClean(failure);
    reports.push({ scenario: 'failure-retry', oneReadOnDoubleClick: true, loadingDisabled: true, failedReadNeverOpenedWorkspace: true, retrySucceeded: true, draftAndScrollPreserved: true });
  } finally { await failure.context.close(); }
  for (const channel of ['event', 'message']) {
    const rejected = await scenario(`portal-${channel}-rejected-retry`, { channel, response: 'reject' });
    try {
      await rejected.products.locator(action).click();
      await rejected.products.getByRole('alert').filter({ hasText: '门户无权打开方案系统' }).waitFor();
      assert.equal((await hostState(rejected)).created, 0);
      assert.equal(await rejected.products.locator(action).isEnabled(), true);
      await rejected.page.evaluate(() => { window.__portal.response = 'success'; });
      await openAndCheck(rejected, 'Enter', linkedPath);
      assert.equal(await rejected.products.getByRole('alert').count(), 0);
      await assertClean(rejected);
      reports.push({ scenario: rejected.name, visibleRejection: true, retrySucceeded: true });
    } finally { await rejected.context.close(); }
  }
  for (const channel of ['event', 'message']) {
    const timedOut = await scenario(`portal-${channel}-10-second-timeout`, { channel, response: 'silent' });
    try {
      const start = Date.now();
      await timedOut.products.locator(action).click();
      await timedOut.page.waitForFunction(() => window.__portal.requests.length === 1);
      assert.equal(await timedOut.products.locator(action).isDisabled(), true);
      await timedOut.products.getByRole('alert').filter({ hasText: '门户未响应' }).waitFor({ timeout: 13000 });
      assert.ok(Date.now() - start >= 9500, 'the Portal request must allow the actual 10-second acknowledgment timeout');
      assert.equal(await timedOut.products.locator(action).isEnabled(), true);
      await assertHostCancelled(timedOut, 0);
      assert.equal((await hostState(timedOut)).created, 0);
      await timedOut.page.evaluate(() => { window.__portal.response = 'success'; });
      await openAndCheck(timedOut, 'Enter', linkedPath);
      await assertFreshRetry(timedOut);
      await assertClean(timedOut);
      reports.push({ scenario: timedOut.name, actualTenSecondTimeout: true, cancellationSent: true, oldHostActionSuppressed: true, retrySucceeded: true });
    } finally { await timedOut.context.close(); }
  }
  const forged = await scenario('portal-forged-replies', { channel: 'message', response: 'silent' });
  try {
    await forged.products.locator(action).click();
    await forged.page.waitForFunction(() => window.__portal.requests.length === 1);
    for (const invalid of ['source', 'origin', 'requestId']) {
      await forged.page.evaluate(invalid => {
        const child = document.querySelector('[data-portal-embed]').contentWindow;
        const request = window.__portal.requests.at(-1);
        child.dispatchEvent(new MessageEvent('message', {
          source: invalid === 'source' ? child : window,
          origin: invalid === 'origin' ? 'https://forged.invalid' : location.origin,
          data: { type: 'mj.portal.app.open.result', requestId: invalid === 'requestId' ? request.requestId + '-forged' : request.requestId, ok: false, message: '伪造回执不可接受' },
        }));
      }, invalid);
      await settle(forged);
      assert.equal(await forged.products.locator(action).isDisabled(), true, `${invalid} mismatch must not finish the pending navigation`);
      assert.equal(await forged.products.getByRole('alert').count(), 0, `${invalid} mismatch must not display the forged message`);
    }
    await forged.page.evaluate(() => window.__portal.reply(true, '', true));
    await forged.page.waitForFunction(() => window.__portal.active === 'maijie-mall');
    await forged.page.evaluate(() => window.__portal.activateOrder());
    await settle(forged);
    assert.equal(await forged.products.locator(action).isEnabled(), true);
    assert.equal(await forged.products.getByRole('alert').count(), 0);
    await assertClean(forged);
    reports.push({ scenario: forged.name, rejectsWrongSource: true, rejectsWrongOrigin: true, rejectsWrongRequestId: true, acceptsMatchingReply: true });
  } finally { await forged.context.close(); }
  for (const [name, projectDetailUrl] of [['external-url-rejected', 'https://example.invalid/maijie-mall/'], ['query-url-rejected', '/maijie-mall/?token=test']]) {
    const test = await scenario(name, { projectDetailUrl });
    try {
      await test.products.locator(action).click();
      await test.products.getByRole('alert').filter({ hasText: '方案地址无效' }).waitFor();
      assert.equal((await hostState(test)).requests.length, 0);
      await assertClean(test);
      reports.push({ scenario: name, unsafeDestinationRejectedBeforePortalRequest: true });
    } finally { await test.context.close(); }
  }
  for (const change of ['order-closed', 'identity-changed']) {
    const test = await scenario(`${change}-lookup`, { channel: 'message', response: 'silent' });
    try {
      const pending = await beginPendingRead(test);
      await changeContext(test, change);
      if (change === 'identity-changed') {
        // Identity refresh replaces the document and aborts its outstanding HTTP request.
        pending.release();
        await settle(test);
      } else await finishPendingResponse(test, pending.release);
      const host = await hostState(test);
      assert.equal(host.created, 0, 'a stale solution lookup must not create or navigate a workspace');
      assert.equal(host.requests.length, 0, 'a cancelled lookup must never send a Portal open request');
      if (change === 'identity-changed') {
        assert.equal(await test.drawer.count(), 0, 'changing identity clears the old order detail');
        const expectedAbort = test.failures.indexOf(`requestfailed: GET ${origin}${solutionPath} net::ERR_ABORTED`);
        if (expectedAbort !== -1) test.failures.splice(expectedAbort, 1);
      }
      await assertClean(test, { sourcePreserved: false });
      reports.push({ scenario: test.name, staleResponseIgnored: true, portalRequestNotSent: true });
    } finally { await test.context.close(); }
    for (const channel of ['event', 'message']) {
      const pendingHost = await scenario(`${change}-${channel}-pending-host`, { channel, response: 'silent' });
      try {
        await pendingHost.products.locator(action).click();
        await pendingHost.page.waitForFunction(() => window.__portal.requests.length === 1);
        assert.equal(await pendingHost.products.locator(action).isDisabled(), true);
        await changeContext(pendingHost, change);
        await assertHostCancelled(pendingHost, 0);
        const host = await hostState(pendingHost);
        assert.equal(host.created, 0, 'accepting a cancelled host confirmation must not open the old destination');
        assert.equal(host.requests.length, 1);
        if (change === 'order-closed' || change === 'identity-changed') {
          await pendingHost.app.getByRole('row', { name: `打开订单 ${pendingHost.record.name} 详情`, exact: true }).click();
          await pendingHost.products.locator(action).waitFor();
          pendingHost.sourceUrl = pendingHost.app.url();
        }
        assert.equal(await pendingHost.products.locator(action).isEnabled(), true);
        assert.equal(await pendingHost.products.getByRole('alert').count(), 0);
        await pendingHost.page.evaluate(() => { window.__portal.response = 'success'; });
        await openAndCheck(pendingHost, 'Enter', linkedPath);
        await assertFreshRetry(pendingHost);
        await assertClean(pendingHost);
        reports.push({ scenario: pendingHost.name, cancellationSent: true, oldHostActionSuppressed: true, retrySucceeded: true });
      } finally { await pendingHost.context.close(); }
    }
  }
  for (const [name, options, expectedPath] of [
    ['standalone-linked', { linked: true }, linkedPath],
    ['standalone-home', { projectDetailUrl: '' }, '/maijie-mall/'],
  ]) {
    const test = await scenario(name, { ...options, embedded: false });
    try {
      await geometry(test, false);
      await test.products.locator(action).press('Enter');
      await test.page.waitForURL(`${origin}${expectedPath}`);
      await test.page.getByRole('heading', { name: '方案系统模拟页', exact: true }).waitFor();
      assert.equal(test.requests.length, 1);
      await assertClean(test, { sourcePreserved: false });
      reports.push({ scenario: name, currentPageNavigation: true, noDraft: true, solutionReads: test.requests.length });
    } finally { await test.context.close(); }
  }
  assert.deepEqual(blockedRequests, []);
  const report = { ok: true, reports, previewTransportWarnings, browserPagesPerScenario: 1, windowOpenCalls: 0, realBusinessWrites: 0, blockedRequests };
  if (evidenceDir) await writeFile(`${evidenceDir}/solution-navigation-report.json`, `${JSON.stringify(report, null, 2)}\n`);
  console.log(JSON.stringify(report));
} finally { await browser.close(); }
