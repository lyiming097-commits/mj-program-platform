import assert from 'node:assert/strict';
import { mkdir, writeFile } from 'node:fs/promises';
import { chromium } from 'playwright';
import { installPlatformApiMocks, TEST_PLATFORM_SESSION } from './browser-test-helpers.mjs';
import { installProductionOrderMocks, smokeData, SMOKE_CUSTOMER } from './production-order-smoke-mocks.mjs';
import { legacyStageState } from '../src/components/crm-parity/order-stage-completion.js';
import { validateOrderSaveDraft } from '../src/components/crm-parity/crm-contract-validation.js';

const baseUrl = process.env.BROWSER_BASE_URL || 'http://127.0.0.1:4182/production-order-new/';
const previewHostname = new URL(baseUrl).hostname;
const isLocalPreview = ['127.0.0.1', 'localhost', '[::1]'].includes(previewHostname);
const previewWebSocketWarning = new RegExp(`^WebSocket connection to 'ws://${previewHostname.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')}/production-order-new/__preview/ws/production-order-new\\?token=[\\w-]+' failed: Connection closed before receiving a handshake response$`);
const evidenceDir = process.env.STAGE_SCREENSHOT_DIR || '';
const contractsPath = '/api/production-order-new/crm-parity/contracts';
const applicationPath = '/api/production-order-new/order-applications';
const reports = [];
const previewTransportWarnings = [];
const blockedRequests = [];
const browser = await chromium.launch({
  headless: true,
  args: ['--no-sandbox'],
  ...(process.env.CHROMIUM_PATH ? { executablePath: process.env.CHROMIUM_PATH } : {}),
});
const clone = value => structuredClone(value);
const json = (route, body, status = 200) => route.fulfill({ status, contentType: 'application/json', body: JSON.stringify(body) });
const stageTab = (drawer, name) => drawer.getByRole('tablist', { name: '订单业务入口', exact: true }).getByRole('tab', { name, exact: true });
const footer = drawer => drawer.locator('[data-sales-order-detail-footer]');
const verifyButton = drawer => drawer.locator('[data-ai-action="sales-order.review.verify.open"]');
const verifyDialog = page => page.getByRole('alertdialog', { name: '完成确认', exact: true });

function reviewFixture() {
  const company = { ...clone(smokeData.crmCompanyEntityA), fullName: smokeData.crmCompanyEntityA.companyName };
  const product = { id: 'REVIEW-PRODUCT-001', productId: 'CATALOG-SMOKE-001', kingdeeCode: 'REVIEW-KD-001', productName: '核验专项产品', specModel: 'REVIEW-01', brandModel: '迈杰', unit: '台', quantity: 2, salePrice: 120, taxRate: 13, remark: '核验产品备注' };
  return {
    ...clone(smokeData.crmContract),
    id: 'ORDER-REVIEW-001', contractId: 'ORDER-REVIEW-001', orderNumber: 'DD-REVIEW-001',
    name: '订单确认核验专项', projectName: '订单确认核验专项',
    bindOpportunity: false, opportunityId: '', opportunityName: '',
    customerId: SMOKE_CUSTOMER.id, customerName: SMOKE_CUSTOMER.name,
    customerFullName: SMOKE_CUSTOMER.fullName, customerBusinessInfo: clone(SMOKE_CUSTOMER),
    customerProvince: '浙江省', customerCity: '杭州市',
    ownerUserId: 'sales', owner: '核验测试业务员', businessUserId: 'handler', businessUserName: '负责商务',
    buyerName: SMOKE_CUSTOMER.fullName, sellerName: company.companyName, signingCompany: company.companyName,
    companyEntityId: String(company.id), companyBusinessInfo: company,
    contractNo: '', contractType: '', contractAttachment: [],
    contractAmount: 240, totalAmount: 240, productCount: 1, productLines: [product], products: [product],
    totalProductQuantity: 2, shippedProductQuantity: 0, shipmentCount: 0,
    invoiceCompletedAmount: 0, invoicePendingAmount: 0, paymentCompletedAmount: 0, expenseCompletedAmount: 0,
    contractLocked: false, orderReviewVerified: false, splitLocked: false, splitProductLines: [],
    canEdit: true, canEnterOrder: true, canVerifyOrderReview: true, canEditOrderContracts: true, canManageSplit: true,
    canEditApplication: false, orderLifecycle: 'preorder', productionStatus: 'pending',
    updatedAt: 'review-revision-1',
    application: { applicantUserId: 'sales', applicantName: '核验测试业务员', submittedAt: '2099-01-01T01:00:00Z', status: 'submitted' },
    auxiliaryExpenses: [],
    contractDetails: {
      projectInfo: { ...clone(smokeData.crmProject), orderType: '产品销售', projectTime: '2099-06', customerId: SMOKE_CUSTOMER.id, customerName: SMOKE_CUSTOMER.name },
      contractNo: '', attachments: [], buyerType: '终端用户', buyerSourceId: SMOKE_CUSTOMER.id,
      buyerName: SMOKE_CUSTOMER.fullName, buyerBusinessInfo: clone(SMOKE_CUSTOMER), sellerBusinessInfo: company,
      warrantyStatus: '无', warrantyYears: '', productLines: [product],
      payment: { mode: 'manual', manualTerm: '合同生效后预付30%，发货前付清余款。' },
      delivery: { leadTimeText: '发货日期：客户进行预付款后25天内完成发货。', address: '杭州市核验路1号；收货人：核验员；电话：13800000001', packageRequirement: '防潮包装', transportRequirement: '专车运输' },
      sectionOverrides: { section2: '产品按双方确认参数验收，质保一年。' },
      internal: { reviewNote: '完整审核资料核验', otherNote: '保留内部说明' },
    },
  };
}

async function scenario(name, { roles = ['handler'], assigned = true, ownApplication = false, capability = true, responseStatus = 200, saveStatus = 200, verified = false, contractRegisterMode = false, restart = false, restartStatus = 200, holdStageMutation = false, recordOverrides = {}, splitStatus = 200 } = {}) {
  const context = await browser.newContext({ viewport: { width: 1440, height: 900 }, serviceWorkers: 'block' });
  assert.equal((await context.cookies()).some(cookie => cookie.name === 'mj_frontend_preview'), false, 'browser verification starts without a preview cookie');
  await context.route(url => url.pathname.startsWith('/api/'), async route => {
    blockedRequests.push({ scenario: name, method: route.request().method(), path: new URL(route.request().url()).pathname });
    await json(route, { error: 'Unmocked API blocked by order review verification' }, 503);
  });
  const page = await context.newPage();
  page.setDefaultTimeout(10000);
  const { telemetry } = await installProductionOrderMocks(page, { includeWorkspace: false });
  await installPlatformApiMocks(page);
  const canReview = (assigned || ownApplication) && roles.some(role => ['handler', 'manager', 'admin'].includes(role));
  const actor = roles.includes('handler') ? 'handler' : roles[0];
  const session = { ...TEST_PLATFORM_SESSION, userId: actor, actorUserId: actor, canManageApp: roles.includes('admin'), appPermission: roles.includes('admin') ? 'admin' : '', businessRoles: roles.filter(role => role !== 'admin') };
  await page.addInitScript(value => sessionStorage.setItem('mj_program_login_session', JSON.stringify(value)), session);
  await page.route(/\/api\/auth\/session\/validate/, route => json(route, session));
  await page.route(/\/api\/production-order-new\/session/, route => json(route, session));
  let releaseStageMutation = () => {};
  const stageMutationGate = holdStageMutation ? new Promise(resolve => { releaseStageMutation = resolve; }) : Promise.resolve();
  const record = reviewFixture();
  if (ownApplication) record.application = { ...record.application, applicantUserId: actor, applicantName: '负责商务' };
  record.contractRegisterMode = contractRegisterMode;
  const capabilities = { ...(restart ? { orderStageRestart: true } : {}), orderProjectInfo: true, manualContractAmount: true, ...(capability ? { orderReviewVerification: true } : {}) };
  record.capabilities = clone(capabilities);
  if (!assigned) { record.businessUserId = ''; record.businessUserName = ''; }
  Object.assign(record, { canEnterOrder: canReview, canVerifyOrderReview: canReview, canEditApplication: ownApplication, canEditOrderContracts: canReview, canManageSplit: canReview });
  if (verified) markVerified(record, canReview);
  if (restart) {
    record.splitLocked = true;
    record.contractNo = 'HT-RESTART-001'; record.contractType = '标准合同';
    record.contractAttachment = [{ id: 'retained-file', name: '原合同.pdf' }];
  }
  Object.assign(record, clone(recordOverrides));
  const stageOverrides = {};
  function refreshMockStages() {
    if (!restart) return;
    const eligible = {
      application: Boolean(record.application), contract: record.contractLocked, split: record.splitLocked,
      agreements: Boolean(record.contractNo && record.contractType && record.contractAttachment?.length),
      production: ['completed', 'not_required'].includes(record.productionStatus),
      shipping: record.totalProductQuantity > 0 && record.shippedProductQuantity >= record.totalProductQuantity,
      invoice: record.contractAmount > 0 && record.invoiceCompletedAmount >= record.contractAmount,
      payment: record.contractAmount > 0 && record.paymentCompletedAmount >= record.contractAmount,
      expense: record.expenseCompletedAmount > 0,
      archive: record.archived,
    };
    record.stageWorkflow = {
      mode: 'independent',
      stages: Object.fromEntries(Object.entries(restartStageLabels).map(([key, label]) => {
        const previous = stageOverrides[key] || {};
        const originalState = legacyStageState(key, record);
        const state = previous.state || originalState;
        const confirmed = state === 'completed';
        const optional = ['design', 'procurement'].includes(key);
        return [key, { label, state, confirmed, restarted: Boolean(previous.restarted), disposition: previous.disposition || '',
          canManage: canReview, canRestart: canReview && confirmed,
          canConfirm: canReview && !confirmed && Boolean(eligible[key] || previous.disposition),
          canRecord: canReview && optional && !confirmed }];
      })),
    };
  }
  refreshMockStages();
  const expectedDraft = clone(record);
  const writes = [], unexpectedWrites = [], failures = [], mutationRequests = [];
  page.on('request', request => {
    if (new URL(request.url()).pathname.startsWith('/api/') && !['GET', 'HEAD', 'OPTIONS'].includes(request.method())) mutationRequests.push({ method: request.method(), path: new URL(request.url()).pathname });
  });
  page.on('pageerror', error => {
    if (isLocalPreview && error.message === 'WebSocket closed without opened.') previewTransportWarnings.push(error.message);
    else failures.push(`pageerror: ${error.message}`);
  });
  page.on('requestfailed', request => failures.push(`requestfailed: ${request.method()} ${request.url()}`));
  page.on('console', message => {
    if (!['warning', 'error'].includes(message.type())) return;
    const text = message.text();
    const preview = isLocalPreview && (text === '[vite] failed to connect to websocket (Error: WebSocket closed without opened.). ' || previewWebSocketWarning.test(text));
    if (preview) previewTransportWarnings.push('preview HMR websocket handshake closed');
    else if (!((responseStatus !== 200 || saveStatus !== 200 || restartStatus !== 200 || splitStatus !== 200) && /^Failed to load resource: the server responded with a status of (403|409|500|503)\b/.test(text))) failures.push(`console: ${text}`);
  });
  await page.route(url => url.pathname.startsWith('/api/'), async route => {
    if (['GET', 'HEAD', 'OPTIONS'].includes(route.request().method())) return route.fallback();
    unexpectedWrites.push({ method: route.request().method(), path: new URL(route.request().url()).pathname });
    return json(route, { error: 'Unexpected mutation blocked by verification scenario' }, 503);
  });
  await page.route(url => url.pathname === applicationPath, route => json(route, { canApply: roles.some(role => ['sales', 'handler', 'manager', 'admin'].includes(role)), canEnter: canReview, handlers: [{ userId: 'handler', name: '负责商务' }], capabilities: { applicationFullDraft: true } }));
  await page.route(url => url.pathname === `${applicationPath}/directory`, route => json(route, { ok: true, sales: [{ userId: 'sales', name: '核验测试业务员' }], handlers: [{ userId: 'handler', name: '负责商务' }], orgRevision: 'review-role-directory-1', capabilities: { orderRoleCandidates: true } }));
  await page.route(url => url.pathname === '/api/production-order-new/crm-parity/directory/employees', route => json(route, { items: [{ userId: 'sales', name: '核验测试业务员' }, { userId: 'handler', name: '负责商务' }] }));
  await page.route(url => url.pathname === '/api/production-order-new/crm-parity/permissions/current', route => json(route, { ok: true, canAccessCrm: true, canManageCrm: false, permission: 'user' }));
  await page.route(url => url.pathname === contractsPath || url.pathname.startsWith(`${contractsPath}/`), async route => {
    const request = route.request(), path = new URL(request.url()).pathname.replace(/\/+$/, '');
    if (request.method() === 'GET') return json(route, path === contractsPath
      ? { ok: true, items: [clone(record)], total: 1, totalPages: 1, capabilities }
      : { ok: true, item: clone(record), capabilities });
    const payload = request.postDataJSON();
    writes.push({ method: request.method(), path, payload: clone(payload) });
    if (request.method() === 'PUT' && payload.action === 'save_contract_info') {
      assert.equal(payload.updatedAt, record.updatedAt);
      assert.ok(canReview);
      if (saveStatus !== 200) return json(route, { error: '合同保存暂时不可用' }, saveStatus);
      Object.assign(record, { contractNo: payload.contractNo, contractType: payload.contractType,
        contractAttachment: clone(payload.attachments), updatedAt: `contract-revision-${writes.length}` });
      Object.assign(record.contractDetails, { contractNo: payload.contractNo, attachments: clone(payload.attachments) });
      refreshMockStages();
      return json(route, { item: clone(record), capabilities });
    }
    if (request.method() === 'PUT' && payload.action === 'lock_split_products') {
      assert.equal(payload.updatedAt, record.updatedAt);
      assert.ok(!record.splitLocked || stageOverrides.split?.restarted);
      record.splitLocked = true;
      delete stageOverrides.split;
      refreshMockStages();
      record.updatedAt = `split-completed-${writes.length}`;
      return json(route, { item: clone(record), capabilities });
    }
    if (request.method() === 'PUT' && payload.action === 'save_split_products') {
      await stageMutationGate;
      assert.equal(payload.updatedAt, record.updatedAt);
      if (!record.canManageSplit || (record.splitLocked && !stageOverrides.split?.restarted)) return json(route, { error: '拆单不可修改' }, 403);
      if (splitStatus !== 200) return json(route, { error: '拆单保存失败，请重试' }, splitStatus);
      record.splitProductLines = clone(payload.splitProductLines);
      record.contractDetails.splitProductLines = clone(payload.splitProductLines);
      refreshMockStages();
      record.updatedAt = `split-revision-${writes.length}`;
      return json(route, { item: clone(record), capabilities });
    }
    if (restart && ['restart_stage', 'confirm_stage', 'record_stage_disposition'].includes(payload.action)) {
      await stageMutationGate;
      assert.equal(payload.updatedAt, record.updatedAt);
      if (restartStatus !== 200) return json(route, { error: '阶段状态更新失败，请重新读取订单' }, restartStatus);
      const previous = record.stageWorkflow.stages[payload.stage];
      const permission = { restart_stage: previous.canRestart, confirm_stage: previous.canConfirm, record_stage_disposition: previous.canRecord };
      assert.equal(permission[payload.action], true);
      stageOverrides[payload.stage] = {
        state: payload.action === 'confirm_stage' ? 'completed' : 'current',
        restarted: payload.action === 'restart_stage' || (payload.action === 'record_stage_disposition' && previous.restarted),
        disposition: payload.disposition || previous.disposition,
      };
      refreshMockStages();
      record.updatedAt = `stage-revision-${writes.length}`;
      return json(route, { item: clone(record), capabilities });
    }
    if (canReview && request.method() === 'PUT' && payload.action === undefined && !record.orderReviewVerified) {
      assertVerificationPayload({ ...payload, action: 'verify_order_review' }, { ...expectedDraft, updatedAt: record.updatedAt });
      if (saveStatus !== 200) return json(route, { error: '订单保存暂时不可用' }, saveStatus);
      Object.assign(record, clone(payload), { name: payload.projectName, updatedAt: `saved-review-revision-${writes.length + 1}` });
      record.contractDetails.productLines = clone(payload.productLines);
      Object.assign(expectedDraft, clone(record));
      return json(route, { ok: true, item: clone(record), capabilities });
    }
    if (request.method() !== 'PUT' || payload.action !== 'verify_order_review') return json(route, { error: 'Only explicit mocked verification is accepted' }, 503);
    if (!canReview || !capability) return json(route, { error: '无核验权限' }, 403);
    assertVerificationPayload(payload, { ...expectedDraft, updatedAt: record.updatedAt });
    if (responseStatus !== 200) return json(route, { error: responseStatus === 409 ? '订单已被其他人修改，请刷新后重试' : '核验服务暂时不可用', code: `TEST_VERIFY_${responseStatus}` }, responseStatus);
    Object.assign(record, clone(payload), { name: payload.projectName });
    record.contractDetails.productLines = clone(payload.productLines);
    markVerified(record, canReview);
    return json(route, { ok: true, item: clone(record), capabilities });
  });
  await page.route('**/api/production-order-new/sales-orders/*/execution', async route => {
    if (route.request().method() === 'PUT') {
      const payload = route.request().postDataJSON();
      writes.push({ method: 'PUT', path: new URL(route.request().url()).pathname, payload: clone(payload) });
      assert.equal(payload.action, 'production');
      assert.equal(payload.updatedAt, record.updatedAt);
      if (saveStatus !== 200) return json(route, { error: '生产保存暂时不可用' }, saveStatus);
      record.productionStatus = payload.productionStatus;
      record.updatedAt = `production-revision-${writes.length}`;
      refreshMockStages();
    }
    return json(route, { item: { id: record.id, orderNumber: record.orderNumber, updatedAt: record.updatedAt, lifecycle: 'preorder', productionStatus: record.productionStatus, contracts: [], contractCount: 0, canManage: canReview, business: {}, history: [], completionBlockers: [] } });
  });
  await page.goto(`${baseUrl}#/orders`, { waitUntil: 'load' });
  await page.getByRole('row', { name: `打开订单 ${record.name} 详情`, exact: true }).click();
  const drawer = page.getByRole('dialog', { name: record.name, exact: true });
  await stageTab(drawer, '订单确认').waitFor();
  return { name, context, page, drawer, record, expectedDraft, writes, unexpectedWrites, failures, telemetry, mutationRequests, canReview, releaseStageMutation };
}

function markVerified(record, canReview) {
  Object.assign(record, { orderReviewVerified: true, contractLocked: true, canEnterOrder: false, canVerifyOrderReview: false, canEditApplication: false, canEditOrderContracts: canReview, canManageSplit: canReview, updatedAt: 'review-revision-2' });
}

function assertVerificationPayload(payload, record) {
  assert.equal(payload.action, 'verify_order_review');
  assert.equal(payload.updatedAt, record.updatedAt, 'verification must send the latest revision');
  for (const key of ['ownerUserId', 'owner', 'businessUserId', 'businessUserName', 'buyerName', 'sellerName', 'companyEntityId', 'customerId', 'customerName']) assert.equal(String(payload[key]), String(record[key]), `verification preserves ${key}`);
  assert.equal(payload.bindOpportunity, false);
  assert.equal(payload.opportunityId, '');
  assert.equal(payload.projectName, record.name);
  assert.equal(payload.contractAmount, 240);
  assert.equal(payload.productLines.length, 1);
  for (const key of ['productName', 'specModel', 'quantity', 'salePrice', 'taxRate', 'unit', 'remark']) assert.equal(String(payload.productLines[0][key]), String(record.productLines[0][key]), `verification preserves product ${key}`);
  assert.equal(payload.contractDetails.projectInfo.orderType, '产品销售');
  assert.equal(payload.contractDetails.projectInfo.projectTime, '2099-06');
  for (const key of ['leadTimeText', 'address', 'packageRequirement', 'transportRequirement']) assert.equal(payload.contractDetails.delivery[key], record.contractDetails.delivery[key]);
  assert.equal(payload.contractDetails.payment.manualTerm, record.contractDetails.payment.manualTerm);
  assert.equal(payload.contractDetails.sectionOverrides.section2, record.contractDetails.sectionOverrides.section2);
  assert.deepEqual(payload.contractDetails.internal, record.contractDetails.internal);
  assert.equal(payload.contractDetails.buyerBusinessInfo.fullName, SMOKE_CUSTOMER.fullName);
  assert.equal(payload.companyBusinessInfo.fullName, record.companyBusinessInfo.fullName);
  for (const key of ['contractNo', 'contractType', 'contractAttachment', 'splitProductLines']) assert.equal(Object.hasOwn(payload, key), false, `verification excludes later ${key}`);
  for (const key of ['contractNo', 'attachments', 'splitProductLines']) assert.equal(Object.hasOwn(payload.contractDetails, key), false, `verification details exclude later ${key}`);
}

async function capture(test, label) {
  if (!evidenceDir) return;
  await test.page.screenshot({ path: `${evidenceDir}/${test.name}-${label}.png`, fullPage: false });
}

async function finish(test, extra = {}) {
  assert.deepEqual(test.unexpectedWrites, [], `${test.name}: all mutations must use the explicit mock`);
  assert.deepEqual(test.failures, [], `${test.name}: no unexpected browser errors`);
  assert.equal(test.telemetry.workspacePuts.length, 0, 'verification must not write retired workspace data');
  assert.equal(test.telemetry.requests.filter(item => !['GET', 'HEAD', 'OPTIONS'].includes(item.method)).length, 0, 'no writes may fall through to generic application mocks');
  assert.equal(test.mutationRequests.length, test.writes.length, 'every browser mutation must be fully captured by the explicit scenario mock');
  reports.push({ scenario: test.name, mockedWrites: test.writes.length, mutationsSentToServer: 0, ...extra });
  await test.context.close();
}

async function expectFocused(locator, message) {
  await locator.evaluate(element => new Promise((resolve, reject) => {
    const deadline = performance.now() + 3000;
    function check() { if (document.activeElement === element) resolve(); else if (performance.now() > deadline) reject(new Error('Expected element to receive focus')); else requestAnimationFrame(check); }
    check();
  }));
  assert.equal(await locator.evaluate(element => document.activeElement === element), true, message);
}

async function assertDialogFocusCycle(page, dialog, initial) {
  const count = await dialog.locator('button:not(:disabled), input:not(:disabled), select:not(:disabled), textarea:not(:disabled), a[href], [tabindex="0"]').count();
  assert.ok(count >= 2, 'confirmation must expose both cancel and confirm actions');
  for (const key of ['Tab', 'Shift+Tab']) {
    for (let index = 0; index < count; index += 1) {
      await page.keyboard.press(key);
      assert.equal(await dialog.evaluate(element => element.contains(document.activeElement)), true, `${key} must keep focus inside the confirmation`);
    }
    await expectFocused(initial, `${key} cycles through all confirmation controls`);
  }
}

async function assertMenuAndDeleteCancellation(test) {
  const { page, drawer } = test;
  const more = drawer.locator('[data-ai-action="sales-order.actions.open"]');
  assert.equal(await footer(drawer).getByRole('button', { name: '删除', exact: true }).count(), 0, 'delete must be absent from the bottom toolbar');
  await more.click();
  const menu = page.getByRole('menu', { name: '订单更多操作', exact: true });
  await menu.waitFor();
  const remove = menu.locator('[data-ai-action="sales-order.delete.open"]');
  await remove.waitFor();
  await page.keyboard.press('Escape');
  await menu.waitFor({ state: 'detached' });
  assert.equal(await drawer.count(), 1, 'Escape closes only the more menu');
  await expectFocused(more, 'closing the menu with Escape restores trigger focus');
  for (const key of ['Tab', 'Shift+Tab']) {
    await more.click();
    await menu.waitFor();
    await page.keyboard.press(key);
    await menu.waitFor({ state: 'detached' });
    assert.equal(await drawer.evaluate(element => element.contains(document.activeElement)), true, `${key} closes the menu and returns to drawer focus order`);
    assert.equal(await drawer.count(), 1, `${key} must preserve the detail drawer`);
  }
  await more.click();
  await menu.waitFor();
  await drawer.getByRole('heading', { name: '订单阶段', exact: true }).click();
  await menu.waitFor({ state: 'detached' });
  assert.equal(await drawer.count(), 1, 'outside click closes only the menu');
  await more.click();
  await remove.click();
  const confirmation = page.getByRole('alertdialog', { name: '确认删除订单', exact: true });
  await confirmation.waitFor();
  const cancel = confirmation.getByRole('button', { name: '取消', exact: true });
  await expectFocused(cancel, 'delete confirmation starts on cancel');
  await cancel.click();
  await confirmation.waitFor({ state: 'detached' });
  assert.equal(test.writes.length, 0, 'canceling deletion must not submit any request');
  assert.equal(await drawer.count(), 1);
}

async function assertDownstreamAccess(test) {
  const { drawer } = test;
  await assertParallelBranches(test, 'pending');
  for (const name of ['合同录入', '拆单', '计划生产', '发货', '开票', '收款', '费用登记']) {
    const tab = stageTab(drawer, name);
    assert.equal(await tab.isEnabled(), true, `${name} remains viewable before verification`);
    await tab.click();
    assert.equal(await tab.getAttribute('aria-selected'), 'true');
    if (name === '合同录入') {
      assert.equal(await drawer.getByText('请先完成订单确认核验，再办理合同录入。', { exact: true }).count(), 0);
      assert.equal(await drawer.getByRole('textbox', { name: '合同编号', exact: true }).count(), test.record.canEditOrderContracts ? 1 : 0,
        'contract editing depends on its own permission, not order confirmation');
    }
    if (name === '拆单') {
      assert.equal(await drawer.getByRole('button', { name: `拆单：${test.record.productLines[0].productName}`, exact: true }).isEnabled(), test.record.canManageSplit,
        'split editing depends on its own permission, not order confirmation');
      await capture(test, 'split-before-verification');
    }
  }
  await stageTab(drawer, '订单确认').click();
  assert.equal(test.writes.length, 0, 'viewing stages must not submit requests');
}

async function assertVerificationCancellation(test) {
  const { page, drawer } = test;
  const trigger = verifyButton(drawer);
  assert.equal(await trigger.innerText(), '完成确认');
  assert.equal(await trigger.isEnabled(), true);
  assert.equal(await footer(drawer).getByRole('button', { name: '编辑', exact: true }).count(), 0);
  assert.equal(await footer(drawer).getByRole('button', { name: '取消', exact: true }).count(), 0);
  const save = footer(drawer).getByRole('button', { name: '保存', exact: true });
  assert.equal(await save.isDisabled(), true, 'unchanged review has no pending save');
  assert.ok((await save.boundingBox()).x < (await trigger.boundingBox()).x, 'save sits left of save and next');
  assert.equal(await drawer.locator('[data-ai-component="sales-order-detail-stage-body"] form').count(), 1, 'unverified confirmation opens in edit mode');
  await trigger.click();
  let confirmation = verifyDialog(page);
  await confirmation.waitFor();
  const cancel = confirmation.getByRole('button', { name: '取消', exact: true });
  await expectFocused(cancel, 'verification confirmation initially focuses cancel');
  await assertDialogFocusCycle(page, confirmation, cancel);
  await capture(test, 'verification-confirmation');
  await cancel.click();
  await confirmation.waitFor({ state: 'detached' });
  await expectFocused(trigger, 'cancel restores verification trigger focus');
  await trigger.click();
  confirmation = verifyDialog(page);
  await confirmation.waitFor();
  await page.keyboard.press('Escape');
  await confirmation.waitFor({ state: 'detached' });
  await expectFocused(trigger, 'Escape restores verification trigger focus');
  assert.equal(await drawer.count(), 1, 'Escape closes only the verification confirmation');
  assert.equal(test.writes.length, 0, 'cancel and Escape must not verify');
}

async function submitVerification(test) {
  await verifyButton(test.drawer).click();
  const confirmation = verifyDialog(test.page);
  await confirmation.waitFor();
  const response = test.page.waitForResponse(value => value.request().method() === 'PUT' && new URL(value.url()).pathname === `${contractsPath}/${test.record.id}`);
  await confirmation.getByRole('button', { name: '完成确认', exact: true }).click();
  return response;
}

async function testIndependentFulfillment() {
  const test = await scenario('independent-fulfillment-confirmation', {
    verified: true, restart: true,
    recordOverrides: { shippedProductQuantity: 2, shipmentCount: 1,
      invoiceCompletedAmount: 240, paymentCompletedAmount: 240, expenseCompletedAmount: 12 },
  });
  const { drawer, page } = test;
  const keys = ['shipping', 'invoice', 'payment', 'expense'];
  for (const key of keys) {
    assert.equal(await stageTab(drawer, restartStageLabels[key]).getAttribute('data-workflow-state'), 'current');
  }
  for (const key of keys) {
    await stageTab(drawer, restartStageLabels[key]).click();
    await footer(drawer).getByRole('button', { name: '完成确认', exact: true }).click();
    const dialog = page.getByRole('alertdialog', { name: '完成确认', exact: true });
    await dialog.locator('[data-ai-action="sales-order.stage.action.confirm"]').click();
    await dialog.waitFor({ state: 'detached' });
    assert.equal(await stageTab(drawer, restartStageLabels[key]).getAttribute('data-workflow-state'), 'completed');
  }
  await stageTab(drawer, '发货').click();
  await footer(drawer).getByRole('button', { name: '重启', exact: true }).click();
  const dialog = page.getByRole('alertdialog', { name: '重启阶段', exact: true });
  await dialog.locator('[data-ai-action="sales-order.stage.action.confirm"]').click();
  await dialog.waitFor({ state: 'detached' });
  assert.equal(await stageTab(drawer, '发货').getAttribute('data-workflow-state'), 'current');
  for (const key of ['invoice', 'payment', 'expense']) {
    assert.equal(await stageTab(drawer, restartStageLabels[key]).getAttribute('data-workflow-state'), 'completed');
  }
  await capture(test, 'independent-fulfillment-1440');
  await finish(test, { fullTotalsStayBlue: true, explicitConfirmationTurnsGreen: true, siblingsRemainCompleted: true });
}

async function testIndependentEntry() {
  const test = await scenario('unverified-independent-stage-entry', { restart: true, recordOverrides: {
    splitLocked: false, contractNo: '', contractType: '标准合同',
  } });
  const { drawer, page, record } = test;
  await stageTab(drawer, '合同录入').click();
  await drawer.getByRole('textbox', { name: '合同编号', exact: true }).fill('HT-BEFORE-REVIEW');
  await footer(drawer).locator('[data-stage-save]').click();
  await page.waitForFunction(() => !document.querySelector('[data-stage-complete]')?.disabled);
  assert.equal(record.contractNo, 'HT-BEFORE-REVIEW');
  assert.equal(record.orderReviewVerified, false);
  await capture(test, 'contract-before-review');
  for (const label of ['合同录入', '拆单']) {
    await stageTab(drawer, label).click();
    await footer(drawer).locator('[data-stage-complete]').click();
    const dialog = page.getByRole('alertdialog', { name: '完成确认', exact: true });
    await dialog.getByRole('button', { name: '完成确认', exact: true }).click();
    await dialog.waitFor({ state: 'detached' });
    assert.equal(await stageTab(drawer, label).getAttribute('data-workflow-state'), 'completed');
    assert.equal(record.orderReviewVerified, false, 'completing another stage must not verify the order');
  }
  await stageTab(drawer, '计划生产').click();
  await drawer.getByRole('combobox', { name: '生产进度', exact: true }).click();
  await page.getByRole('option', { name: '已完成', exact: true }).click();
  await footer(drawer).locator('[data-stage-save]').click();
  await page.waitForFunction(() => !document.querySelector('[data-stage-complete]')?.disabled);
  assert.equal(record.productionStatus, 'completed');
  assert.equal(record.orderReviewVerified, false);
  assert.equal(record.stageWorkflow.stages.production.state, 'current');
  await finish(test, { contractAndSplitBeforeReview: true, productionBeforeFormalOrder: true });
}

async function testUnifiedStageSave() {
  const test = await scenario('unified-stage-save', { verified: true, restart: true });
  const { drawer, page, record } = test;
  for (const [key, label] of Object.entries(restartStageLabels)) {
    await stageTab(drawer, label).click();
    const save = footer(drawer).locator('[data-stage-save]');
    const complete = footer(drawer).locator('[data-stage-complete]');
    assert.equal(await save.count(), 1, `${key}: exactly one stage save`);
    assert.equal(await complete.count(), 1, `${key}: exactly one completion`);
    const left = await save.boundingBox(), right = await complete.boundingBox();
    assert.ok(left.width >= 128 && left.height >= 40);
    assert.ok(Math.abs(left.width - right.width) < 1 && Math.abs(left.height - right.height) < 1);
    assert.ok(left.x < right.x);
  }
  await stageTab(drawer, '合同录入').click();
  assert.equal(await drawer.getByRole('button', { name: '保存合同编号', exact: true }).count(), 0);
  await drawer.getByRole('textbox', { name: '合同编号', exact: true }).fill('HT-UNIFIED-SAVE');
  assert.equal(test.writes.length, 0);
  assert.equal(await footer(drawer).locator('[data-stage-complete]').isDisabled(), true);
  await footer(drawer).locator('[data-stage-save]').click();
  await page.waitForFunction(() => !document.querySelector('[data-stage-complete]')?.disabled);
  assert.equal(record.contractNo, 'HT-UNIFIED-SAVE');
  assert.equal(record.stageWorkflow.stages.agreements.state, 'current');
  await stageTab(drawer, '计划生产').click();
  assert.equal(await drawer.getByRole('button', { name: '保存生产进度', exact: true }).count(), 0);
  await drawer.getByRole('combobox', { name: '生产进度', exact: true }).click();
  await page.getByRole('option', { name: '已完成', exact: true }).click();
  assert.equal(test.writes.length, 1, 'changing production only updates the draft');
  assert.equal(await footer(drawer).locator('[data-stage-complete]').isDisabled(), true);
  await footer(drawer).locator('[data-stage-save]').click();
  await page.waitForFunction(() => !document.querySelector('[data-stage-complete]')?.disabled);
  assert.equal(record.productionStatus, 'completed');
  assert.equal(record.stageWorkflow.stages.production.state, 'current', 'saving completed progress does not confirm the stage');
  await footer(drawer).locator('[data-stage-complete]').click();
  const dialog = page.getByRole('alertdialog', { name: '完成确认', exact: true });
  await dialog.locator('[data-ai-action="sales-order.stage.action.confirm"]').click();
  await dialog.waitFor({ state: 'detached' });
  assert.equal(await stageTab(drawer, '计划生产').getAttribute('data-workflow-state'), 'completed');
  await finish(test, { allStagesHaveUniformActions: true, contractSaveAndConfirmSeparate: true, productionSaveAndConfirmSeparate: true });
}

async function assertVerifiedReview(test) {
  const { drawer } = test;
  await stageTab(drawer, '订单确认').click();
  const node = drawer.locator('[data-workflow-stage="contract"] button');
  await node.evaluate(element => new Promise((resolve, reject) => {
    const deadline = performance.now() + 3000;
    function check() { if (element.dataset.workflowState === 'completed') resolve(); else if (performance.now() > deadline) reject(new Error(`Verified review remained ${element.dataset.workflowState}: ${element.outerHTML}`)); else requestAnimationFrame(check); }
    check();
  }));
  assert.equal(await node.locator('.contract-workflow__node svg').count(), 1, 'only verified review displays a check');
  assert.equal(await footer(drawer).getByRole('button', { name: '编辑', exact: true }).count(), 0, 'verified review has no edit entry');
  assert.equal(await verifyButton(drawer).count(), 0, 'verified review cannot be verified twice');
  assert.equal(await drawer.getByRole('button', { name: /解锁(?:合同|订单)?$/ }).count(), 0, 'verified review has no unlock entry');
  assert.equal(await drawer.locator('[data-ai-component="sales-order-detail-stage-body"] form').count(), 0, 'verified review stays read only');
  assert.equal(await drawer.getByText('核验通过，订单确认资料已锁定。可以开始拆单或合同录入。', { exact: true }).count(), 0, 'verified review does not show the removed success banner');
  await assertParallelBranches(test, 'pending');
}

async function assertParallelBranches(test, state) {
  for (const name of ['拆单', '合同录入']) {
    const tab = stageTab(test.drawer, name);
    assert.equal(await tab.getAttribute('data-workflow-state'), state, `${name} uses its own saved data to determine whether it has started`);
    assert.equal(await tab.locator('.contract-workflow__node svg').count(), 0, `${name} is not completed by verification alone`);
  }
}

async function assertIndependentDownstream(test) {
  const { drawer, page } = test;
  assert.equal(test.record.contractNo, '', 'contract metadata remains unfilled after verification');
  assert.equal(test.record.splitProductLines.length, 0, 'verification does not manufacture split results');
  await stageTab(drawer, '拆单').click();
  await assertParallelBranches(test, 'pending');
  const splitAction = drawer.getByRole('button', { name: `拆单：${test.record.productLines[0].productName}`, exact: true });
  await splitAction.waitFor();
  assert.equal(await splitAction.isEnabled(), true, 'splitting is editable while contract metadata remains empty');
  await splitAction.click();
  const picker = page.getByRole('dialog', { name: '选择拆单产品', exact: true });
  await picker.waitFor();
  await picker.getByRole('button', { name: '关闭产品选择', exact: true }).click();
  await picker.waitFor({ state: 'detached' });
  await stageTab(drawer, '合同录入').click();
  await assertParallelBranches(test, 'pending');
  assert.equal(await drawer.getByRole('textbox', { name: '合同编号', exact: true }).isEditable(), true, 'contract entry is editable without completing splitting');
  await drawer.locator('[data-ai-component="sales-order-detail-stage-body"] form').waitFor();
  assert.equal(test.writes.length, 1, 'opening either downstream branch must not write');
  await stageTab(drawer, '订单确认').click();
}

async function assertBranchGeometry(test, width) {
  const { page, drawer } = test;
  await page.setViewportSize({ width, height: width === 1440 ? 900 : 768 });
  const workflow = drawer.getByRole('region', { name: '订单业务状态', exact: true });
  await workflow.locator('.contract-workflow__scroll').evaluate(async element => { element.scrollLeft = 0; await new Promise(resolve => requestAnimationFrame(() => requestAnimationFrame(resolve))); });
  const geometry = await workflow.evaluate(root => {
    const box = element => { const r = element.getBoundingClientRect(); return { left: r.left, top: r.top, right: r.right, bottom: r.bottom, width: r.width, height: r.height, cy: r.y + r.height / 2 }; };
    const sample = selector => { const route = root.querySelector(selector), path = route.querySelector('path'), matrix = path.getScreenCTM(), length = path.getTotalLength(); const point = offset => { const p = path.getPointAtLength(offset), screen = new DOMPoint(p.x, p.y).matrixTransform(matrix); return { x: screen.x, y: screen.y }; }; return { start: point(0), end: point(length), points: Array.from({ length: 201 }, (_, index) => point(length * index / 200)), decorative: Boolean(route.closest('[aria-hidden="true"]')), pointerEvents: getComputedStyle(route).pointerEvents, focusable: route.matches('button, a, [tabindex="0"]') || Boolean(route.querySelector('button, a, [tabindex="0"]')) }; };
    const terminal = root.querySelector('[data-workflow-group="contract-split"]');
    const fulfillment = root.querySelector('[data-workflow-group="fulfillment"]');
    const scroller = root.querySelector('.contract-workflow__scroll');
    const agreements = root.querySelector('[data-workflow-stage="agreements"]');
    return {
      root: box(root), stages: Object.fromEntries([...root.querySelectorAll('[data-workflow-stage]')].map(element => [element.dataset.workflowStage, box(element)])),
      reviewContract: sample('[data-workflow-connector="review-contract"]'), stockShipping: sample('[data-workflow-connector="stock-shipping"]'),
      productionIncoming: sample('[data-workflow-group="design"] [data-workflow-connector="incoming"]'),
      procurementIncoming: sample('[data-workflow-group="procurement"] [data-workflow-connector="incoming"]'),
      fulfillmentIncoming: sample('[data-workflow-group="fulfillment"] [data-workflow-connector="incoming"]'),
      fulfillmentStages: [...fulfillment.querySelectorAll('[data-workflow-stage]')].map(stage => stage.dataset.workflowStage),
      fulfillmentFork: box(fulfillment.querySelector('[data-workflow-connector="fork"]')),
      fulfillmentJoin: box(fulfillment.querySelector('[data-workflow-connector="join"]')),
      archiveIncoming: box(root.querySelector('[data-workflow-group="archive"] [data-workflow-connector="incoming"]')),
      splitProcurement: sample('[data-workflow-connector="split-procurement"]'),
      splitProcurementEnd: box(root.querySelector('[data-workflow-connector="split-procurement-end"]')),
      stockOrigin: box(root.querySelector('[data-workflow-connector="stock-origin"]')),
      terminalConnectors: [...terminal.querySelectorAll('[data-workflow-connector]')].map(element => element.dataset.workflowConnector),
      terminalRightArm: getComputedStyle(agreements, '::after').content,
      scroll: { clientWidth: scroller.clientWidth, scrollWidth: scroller.scrollWidth }, documentWidth: document.documentElement.scrollWidth,
    };
  });
  const near = (actual, expected, message) => assert.ok(Math.abs(actual - expected) <= 1, `${width}px ${message}: ${actual} vs ${expected}`);
  const { stages, reviewContract, stockShipping, stockOrigin, productionIncoming, procurementIncoming, fulfillmentIncoming, fulfillmentStages, fulfillmentFork, fulfillmentJoin, archiveIncoming, splitProcurement, splitProcurementEnd } = geometry;
  const mainY = stages.application.cy, productionY = stages.procurement.cy, designY = stages.design.cy;
  for (const key of ['contract', 'split', 'archive']) near(stages[key].cy, mainY, `${key} follows the main center line`);
  assert.deepEqual(fulfillmentStages, ['shipping', 'invoice', 'payment', 'expense']);
  for (const [index, key] of fulfillmentStages.entries()) {
    near(stages[key].left, stages.shipping.left, `${key} shares the fulfillment column`);
    near(stages[key].right, stages.shipping.right, `${key} shares the fulfillment column width`);
    if (index > 0) assert.ok(stages[key].top > stages[fulfillmentStages[index - 1]].bottom, `${key} does not overlap the previous card`);
  }
  for (const line of [fulfillmentFork, fulfillmentJoin]) {
    near(line.top, stages.shipping.cy, 'branch line starts at the shipping center');
    near(line.bottom, stages.expense.cy, 'branch line ends at the expense center');
  }
  near(archiveIncoming.left, fulfillmentJoin.right, 'the four branches rejoin at the archive incoming line');
  near(archiveIncoming.right, stages.archive.left, 'the joined line reaches archive');
  assert.ok(productionY < mainY - 1, 'production route is above the main center line');
  near(stages.production.cy, productionY, 'procurement and production follow the same upper line');
  assert.ok(designY < productionY - 1, 'design is above the procurement center line');
  near(stages.agreements.left, stages.split.left, 'contract entry shares the split column');
  assert.ok(stages.agreements.bottom < stages.split.top, 'contract entry is above the main split card');
  near(reviewContract.start.x, stages.contract.right, 'contract branch starts at review right');
  near(reviewContract.start.y, stages.contract.cy, 'contract branch starts at review center');
  near(reviewContract.end.x, stages.agreements.left, 'contract branch ends at contract left');
  near(reviewContract.end.y, stages.agreements.cy, 'contract branch ends at contract center');
  assert.deepEqual(geometry.terminalConnectors, ['incoming', 'review-contract'], 'contract entry has no shared join or outgoing connector');
  assert.ok(['none', 'normal'].includes(geometry.terminalRightArm), 'contract entry must have no right arm');
  near(stockOrigin.left, stages.split.right, 'stock origin starts on split right');
  near(stockOrigin.top, stages.split.cy, 'stock origin starts on split center');
  near(stockOrigin.right, stockShipping.start.x, 'stock origin meets the vertical stock route');
  near(productionIncoming.start.x, stages.split.right, 'production route starts on split right');
  near(productionIncoming.start.y, mainY, 'production route starts on the main center line');
  near(productionIncoming.end.x, stages.design.left, 'production route ends at design left');
  near(productionIncoming.end.y, designY, 'production route ends at the raised design center');
  near(procurementIncoming.start.x, stages.design.right, 'procurement incoming starts on design right');
  near(procurementIncoming.start.y, designY, 'procurement incoming starts on the design center line');
  near(procurementIncoming.end.x, stages.procurement.left, 'procurement incoming ends on procurement left');
  near(procurementIncoming.end.y, productionY, 'procurement incoming returns to the production center line');
  near(stockShipping.start.x, (productionIncoming.start.x + productionIncoming.end.x) / 2, 'production and stock routes share the split-side fork');
  near(stockShipping.start.y, stages.split.cy, 'stock route starts on the split center line');
  near(stockShipping.end.y, mainY, 'stock route rejoins the fulfillment incoming line');
  near(fulfillmentIncoming.start.x, stages.production.right, 'fulfillment incoming starts on production right');
  near(fulfillmentIncoming.start.y, productionY, 'fulfillment incoming starts on the upper center line');
  near(fulfillmentIncoming.end.x, fulfillmentFork.left, 'fulfillment incoming reaches the four-way fork');
  near(fulfillmentIncoming.end.y, mainY, 'fulfillment incoming returns to the main center line');
  near(stockShipping.end.x, (fulfillmentIncoming.start.x + fulfillmentIncoming.end.x) / 2, 'production and stock routes share the fulfillment-side join');
  assert.ok(stockShipping.end.x > stages.production.right && stockShipping.end.x < fulfillmentFork.left, 'stock route rejoins before the four-way fork');
  const stockY = Math.max(...stockShipping.points.map(point => point.y));
  assert.ok(stockY > mainY + 1, 'stock route runs below the main center line');
  near(mainY - productionY, stockY - mainY, 'production and stock routes are symmetric around the main center line');
  near(splitProcurement.start.x, (productionIncoming.start.x + productionIncoming.end.x) / 2, 'direct procurement route starts on the shared split-side vertical fork');
  const bypassY = splitProcurement.start.y;
  assert.ok(bypassY > productionY + 1 && bypassY < mainY - 1, 'direct procurement route branches below the procurement center line');
  near(productionY - designY, bypassY - productionY, 'design and its direct bypass are symmetric around the procurement center line');
  near(splitProcurement.end.x, splitProcurementEnd.left, 'direct procurement route joins its final incoming segment');
  near(splitProcurement.end.y, stages.procurement.cy, 'direct procurement route rises to the procurement center line');
  near(splitProcurementEnd.right, stages.procurement.left, 'direct procurement route ends at procurement left');
  near(splitProcurementEnd.top, stages.procurement.cy, 'direct procurement route ends at procurement center');
  near(splitProcurement.end.x, (stages.design.right + stages.procurement.left) / 2, 'direct procurement route rises in the design-to-procurement gap');
  const beneathDesign = splitProcurement.points.filter(point => point.x >= stages.design.left && point.x <= stages.design.right);
  assert.ok(beneathDesign.length > 1 && beneathDesign.every(point => Math.abs(point.y - bypassY) <= 1 && point.y > stages.design.bottom + 1), 'direct procurement route bypasses the design card along its lower parallel line');
  const directProcurement = { ...splitProcurement, points: [...splitProcurement.points, { x: splitProcurementEnd.right, y: splitProcurementEnd.top }] };
  for (const route of [reviewContract, stockShipping, productionIncoming, procurementIncoming, fulfillmentIncoming, directProcurement]) {
    assert.equal(route.decorative, true); assert.equal(route.pointerEvents, 'none'); assert.equal(route.focusable, false);
    assert.ok(route.points.every(point => Object.values(stages).every(card => !(point.x > card.left + 1 && point.x < card.right - 1 && point.y > card.top + 1 && point.y < card.bottom - 1))), 'branch lines do not cross card interiors');
  }
  for (const [key, card] of Object.entries(stages)) assert.ok(card.width >= (key === 'archive' ? 72 : 96) - 1, `${key} retains a readable card width`);
  assert.ok(geometry.documentWidth <= width + 1, 'workflow must not create page horizontal overflow');
  await workflow.locator('[data-workflow-stage="archive"]').scrollIntoViewIfNeeded();
  const reachable = await workflow.evaluate(root => { const viewport = root.querySelector('.contract-workflow__scroll').getBoundingClientRect(), card = root.querySelector('[data-workflow-stage="archive"]').getBoundingClientRect(); return card.left >= viewport.left - 1 && card.right <= viewport.right + 1; });
  assert.equal(reachable, true, 'archive remains reachable through internal scrolling');
  if (evidenceDir) await workflow.screenshot({ path: `${evidenceDir}/${test.name}-fulfillment-${width}.png` });
  await workflow.locator('.contract-workflow__scroll').evaluate(element => { element.scrollLeft = 0; });
  if (evidenceDir) { await writeFile(`${evidenceDir}/${test.name}-geometry-${width}.json`, JSON.stringify(geometry, null, 2)); await workflow.screenshot({ path: `${evidenceDir}/${test.name}-workflow-${width}.png` }); }
}

const restartStageLabels = { application: '订单申请', contract: '订单确认', agreements: '合同录入', split: '拆单', design: '设计定制', procurement: '采购备料', production: '计划生产', shipping: '发货', invoice: '开票', payment: '收款', expense: '费用登记', archive: '归档' };
async function testStageRestart() {
  const unfinished = await scenario('restart-unfinished-hidden', { verified: true, restart: true, recordOverrides: {
    splitLocked: false, productionStatus: 'preparing', contractAttachment: [], contractNo: '',
    totalProductQuantity: 20, shippedProductQuantity: 10, contractAmount: 100,
    invoiceCompletedAmount: 50, paymentCompletedAmount: 60, archived: false,
  } });
  for (const key of ['split', 'agreements', 'design', 'procurement', 'production', 'shipping', 'invoice', 'payment', 'expense', 'archive']) {
    await stageTab(unfinished.drawer, restartStageLabels[key]).click();
    assert.notEqual(await stageTab(unfinished.drawer, restartStageLabels[key]).getAttribute('data-workflow-state'), 'completed');
    assert.equal(await footer(unfinished.drawer).getByRole('button', { name: '重启', exact: true }).count(), 0, `${key}: permissive legacy API must not expose restart before completion`);
  }
  await stageTab(unfinished.drawer, '拆单').click();
  await capture(unfinished, 'unfinished-split-no-restart-1440');
  await unfinished.page.setViewportSize({ width: 1024, height: 768 });
  await capture(unfinished, 'unfinished-split-no-restart-1024');
  assert.equal(unfinished.writes.length, 0);
  await finish(unfinished, { unfinishedStagesHidden: true, partialTotalsHidden: true });
  const test = await scenario('restart-retains-records', { verified: true, restart: true, holdStageMutation: true });
  const { page, drawer, record } = test;
  const restart = footer(drawer).getByRole('button', { name: '重启', exact: true });
  assert.deepEqual(await footer(drawer).getByRole('button').allTextContents(), ['保存', '完成确认', '重启']);
  const before = clone({ details: record.contractDetails, products: record.productLines, files: record.contractAttachment, amount: record.contractAmount });
  await restart.click();
  let dialog = page.getByRole('alertdialog', { name: '重启阶段', exact: true });
  await dialog.waitFor();
  assert.match(await dialog.innerText(), /您正在重启阶段【订单确认】，本阶段已有数据会保留。/);
  await capture(test, 'restart-dialog-1440');
  await page.setViewportSize({ width: 1024, height: 768 });
  await capture(test, 'restart-dialog-1024');
  await page.setViewportSize({ width: 1440, height: 900 });
  await assertDialogFocusCycle(page, dialog, dialog.getByRole('button', { name: '取消', exact: true }));
  await page.keyboard.press('Escape');
  await dialog.waitFor({ state: 'detached' });
  await expectFocused(restart, 'restart cancellation restores focus');
  assert.equal(test.writes.length, 0);
  await restart.click();
  await dialog.locator('[data-ai-action="sales-order.stage.action.confirm"]').click();
  await page.waitForFunction(() => document.querySelector('[role="alertdialog"]')?.getAttribute('aria-busy') === 'true');
  assert.equal(await dialog.getByRole('button', { name: '取消', exact: true }).isDisabled(), true);
  await page.keyboard.press('Escape');
  assert.equal(await dialog.isVisible(), true, 'saving cannot dismiss the confirmation');
  assert.equal(test.writes.length, 1, 'busy operation sends a single request');
  test.releaseStageMutation();
  await dialog.waitFor({ state: 'detached' });
  const reconfirm = footer(drawer).getByRole('button', { name: '完成确认', exact: true });
  await reconfirm.waitFor();
  await expectFocused(reconfirm, 'restart returns focus to new reconfirmation action');
  assert.equal(await stageTab(drawer, '订单确认').getAttribute('data-workflow-state'), 'current');
  assert.equal(await stageTab(drawer, '合同录入').getAttribute('data-workflow-state'), 'current');
  assert.equal(await stageTab(drawer, '拆单').getAttribute('data-workflow-state'), 'completed');
  assert.deepEqual({ details: record.contractDetails, products: record.productLines, files: record.contractAttachment, amount: record.contractAmount }, before);
  await assertBranchGeometry(test, 1440);
  await capture(test, 'pending-1440');
  await assertBranchGeometry(test, 1024);
  await capture(test, 'pending-1024');
  await stageTab(drawer, '合同录入').click();
  await reconfirm.click();
  dialog = page.getByRole('alertdialog', { name: '完成确认', exact: true });
  await dialog.locator('[data-ai-action="sales-order.stage.action.confirm"]').click();
  await dialog.waitFor({ state: 'detached' });
  assert.equal(await stageTab(drawer, '合同录入').getAttribute('data-workflow-state'), 'completed');
  assert.equal(await stageTab(drawer, '订单确认').getAttribute('data-workflow-state'), 'current');
  await stageTab(drawer, '订单确认').click();
  await page.reload();
  await stageTab(drawer, '订单确认').waitFor();
  await reconfirm.click();
  dialog = page.getByRole('alertdialog', { name: '完成确认', exact: true });
  await dialog.locator('[data-ai-action="sales-order.stage.action.confirm"]').click();
  await dialog.waitFor({ state: 'detached' });
  await restart.waitFor();
  assert.equal(await stageTab(drawer, '订单确认').getAttribute('data-workflow-state'), 'completed');
  assert.equal(await stageTab(drawer, '拆单').getAttribute('data-workflow-state'), 'completed');
  assert.equal(await stageTab(drawer, '合同录入').getAttribute('data-workflow-state'), 'completed');
  await stageTab(drawer, '设计定制').click();
  assert.equal(await stageTab(drawer, '设计定制').getAttribute('data-workflow-state'), 'pending');
  await drawer.getByRole('combobox', { name: '办理情况', exact: true }).click();
  await page.getByRole('option', { name: '无需办理', exact: true }).click();
  assert.equal(await reconfirm.isDisabled(), true, 'unsaved disposition cannot be confirmed');
  await footer(drawer).getByRole('button', { name: '保存', exact: true }).click();
  await reconfirm.click();
  dialog = page.getByRole('alertdialog', { name: '完成确认', exact: true });
  assert.doesNotMatch(await dialog.innerText(), /已有数据会保留/);
  await dialog.locator('[data-ai-action="sales-order.stage.action.confirm"]').click();
  await dialog.waitFor({ state: 'detached' });
  assert.equal(await stageTab(drawer, '设计定制').getAttribute('data-workflow-state'), 'completed');
  assert.equal(await stageTab(drawer, '采购备料').getAttribute('data-workflow-state'), 'pending');
  await finish(test, { dataRetained: true, reloadPersists: true, keyboard: true, widths: [1440, 1024] });
  for (const status of [409, 503]) {
    const failed = await scenario(`restart-failure-${status}`, { verified: true, restart: true, restartStatus: status });
    await footer(failed.drawer).getByRole('button', { name: '重启', exact: true }).click();
    const modal = failed.page.getByRole('alertdialog', { name: '重启阶段', exact: true });
    await modal.locator('[data-ai-action="sales-order.stage.action.confirm"]').click();
    await modal.getByRole('alert').waitFor();
    assert.equal(await stageTab(failed.drawer, '订单确认').getAttribute('data-workflow-state'), 'completed');
    assert.equal(failed.record.stageWorkflow.stages.contract.restarted, false);
    await modal.getByRole('button', { name: '取消', exact: true }).click();
    await finish(failed, { status, noOptimisticCompletion: true });
  }
  const old = await scenario('restart-old-backend', { verified: true });
  assert.equal(await footer(old.drawer).getByRole('button', { name: '重启', exact: true }).isDisabled(), true);
  assert.match(await footer(old.drawer).innerText(), /待后端上线/);
  await finish(old, { missingCapabilityDisabled: true });
  const denied = await scenario('restart-sales-no-commercial-permission', { verified: true, restart: true, roles: ['sales'] });
  assert.equal(await footer(denied.drawer).getByRole('button', { name: '重启', exact: true }).count(), 0);
  await finish(denied, { unauthorizedHidden: true });
}


async function testInlineSplit() {
  const base = reviewFixture();
  const products = [
    { ...base.productLines[0], quantity: 66, customizationType: 'custom' },
    { ...base.productLines[0], id: 'STANDARD-002', productName: '标准合同产品', quantity: 1, customizationType: 'standard' },
  ];
  const children = [
    { id: 'split-a', productId: 'catalog-a', sourceContractLineId: products[0].id, productName: '拆出产品甲', specModel: 'A-01', unit: '台', quantity: 66, perUnitQuantity: 1, kingdeeCode: 'KD-001', remark: '保留备注' },
    { id: 'split-b', productId: 'catalog-b', sourceContractLineId: products[0].id, productName: '拆出产品乙', unit: '只', quantity: 66, remark: '' },
    { id: 'legacy', productId: 'catalog-c', sourceContractLineId: 'removed-source', productName: '历史拆单产品', quantity: 1, remark: '不能丢失' },
  ];
  const overrides = {
    splitLocked: false, productLines: products, products,
    contractDetails: { ...base.contractDetails, productLines: products }, splitProductLines: children,
  };
  const test = await scenario('inline-split-products', { verified: true, restart: true, recordOverrides: overrides });
  const { page, drawer, record } = test;
  await stageTab(drawer, '订单确认').click();
  assert.equal(await drawer.getByRole('checkbox', { name: '第 1 行定制', exact: true }).getAttribute('aria-checked'), 'true');
  await stageTab(drawer, '拆单').click();
  const table = drawer.getByRole('table', { name: '合同产品及拆单', exact: true });
  await table.waitFor();
  const headings = await table.getByRole('columnheader').allTextContents();
  assert.equal(headings[4], '合计数量');
  assert.equal(headings[5], '单件');
  assert.equal(await table.getByLabel('拆出产品甲单件', { exact: true }).inputValue(), '1');
  assert.equal(await table.getByLabel('拆出产品乙单件', { exact: true }).inputValue(), '1', 'legacy rows derive per-unit quantity from their source');
  assert.equal(await table.locator('[data-split-total-quantity] input').count(), 0, 'total quantities are read-only');
  assert.equal(await drawer.getByRole('tablist', { name: '拆单视图', exact: true }).count(), 0);
  assert.deepEqual(await table.locator('[data-split-row]').evaluateAll(rows => rows.map(row => row.dataset.splitLineId)), [products[0].id, 'split-a', 'split-b', products[1].id, 'legacy']);
  assert.deepEqual(await table.locator('[data-split-row="contract"] .split-sequence-cell').allTextContents(), ['1', '2']);
  const mergedCell = table.locator('[data-split-line-id="split-a"] .split-sequence-cell');
  assert.equal(await mergedCell.textContent(), '');
  assert.equal(await mergedCell.getAttribute('rowspan'), '2');
  assert.equal(await table.locator('[data-split-line-id="split-b"] .split-sequence-cell').count(), 0);
  assert.equal(await table.getByRole('checkbox', { name: '第 1 行定制', exact: true }).getAttribute('aria-checked'), 'true');
  assert.equal(await table.getByRole('checkbox', { name: '第 2 行定制', exact: true }).getAttribute('aria-checked'), 'false');
  assert.equal(await table.getByRole('checkbox').first().getAttribute('aria-readonly'), 'true');
  assert.equal(await table.locator('[data-split-row="contract"]').getByRole('button', { name: /^删除/ }).count(), 0);
  assert.equal(await table.getByRole('button', { name: /^删除拆单产品/ }).count(), 3);
  assert.match(await drawer.locator('[data-ai-split-workspace-panel]').innerText(), /¥8,040.00/);
  const scroller = table.locator('..');
  for (const width of [1440, 1024]) {
    await page.setViewportSize({ width, height: width === 1440 ? 900 : 768 });
    await table.scrollIntoViewIfNeeded();
    await scroller.evaluate(el => { el.scrollLeft = 0; });
    await capture(test, `inline-products-${width}`);
    const before = await table.locator('thead .split-operation-cell').boundingBox();
    await scroller.evaluate(el => { el.scrollLeft = el.scrollWidth; });
    const after = await table.locator('thead .split-operation-cell').boundingBox();
    assert.ok(Math.abs(before.x - after.x) < 1, 'actions remain fixed during horizontal scroll');
    assert.ok(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth + 1));
    await capture(test, `inline-customization-${width}`);
  }
  await page.setViewportSize({ width: 1440, height: 900 });
  await table.getByRole('button', { name: '删除拆单产品拆出产品甲', exact: true }).click();
  let modal = page.getByRole('alertdialog', { name: '确认删除拆单产品', exact: true });
  await modal.getByRole('button', { name: '取消', exact: true }).click();
  assert.equal(test.writes.length, 0);
  const perUnitInput = table.getByLabel('拆出产品乙单件', { exact: true });
  const totalCell = table.locator('[data-split-line-id="split-b"] [data-split-total-quantity]');
  await perUnitInput.fill('');
  assert.equal(await perUnitInput.inputValue(), '', 'clearing a draft does not restore the previous per-unit quantity');
  assert.equal((await totalCell.textContent()).trim(), '-');
  await perUnitInput.fill('0.125');
  assert.equal((await totalCell.textContent()).trim(), '8.25', 'fractional per-unit quantities calculate immediately');
  await perUnitInput.fill('2');
  assert.equal((await totalCell.textContent()).trim(), '132', '66 contract units times 2 pieces yields 132');
  await capture(test, 'per-unit-calculated-total');
  await table.getByLabel('拆出产品乙备注', { exact: true }).fill('修改子行备注');
  await table.getByRole('button', { name: '删除拆单产品拆出产品甲', exact: true }).click();
  await modal.getByRole('button', { name: '确认删除', exact: true }).click();
  await modal.waitFor({ state: 'detached' });
  assert.equal(test.writes.length, 0, 'split deletion and edits remain a local draft');
  assert.equal(await footer(drawer).getByRole('button', { name: '完成确认', exact: true }).isDisabled(), true);
  await footer(drawer).getByRole('button', { name: '保存', exact: true }).click();
  await page.waitForFunction(() => document.querySelector('[data-stage-save]')?.disabled);
  assert.deepEqual(record.splitProductLines.map(line => line.id), ['split-b', 'legacy']);
  assert.equal(Number(record.splitProductLines[0].quantity), 132);
  assert.equal(Number(record.splitProductLines[0].perUnitQuantity), 2);
  assert.equal(record.splitProductLines[0].remark, '修改子行备注');
  assert.deepEqual(record.contractDetails.productLines, products, 'deletion preserves the contract data and customization');
  assert.equal(await table.locator('[data-split-line-id="split-b"] .split-sequence-cell').getAttribute('rowspan'), '1');
  await page.reload();
  await table.waitFor();
  assert.equal(await perUnitInput.inputValue(), '2', 'saved per-unit quantity survives reload');
  assert.equal((await totalCell.textContent()).trim(), '132', 'saved calculated total survives reload');
  for (const name of ['拆出产品乙', '历史拆单产品']) {
    await table.getByRole('button', { name: `删除拆单产品${name}`, exact: true }).click();
    await modal.getByRole('button', { name: '确认删除', exact: true }).click();
    await modal.waitFor({ state: 'detached' });
  }
  assert.equal(await table.locator('[data-split-row="child"]').count(), 0);
  assert.equal(await table.locator('[data-split-row="contract"]').count(), 2);
  await footer(drawer).getByRole('button', { name: '保存', exact: true }).click();
  await page.waitForFunction(() => document.querySelector('[data-stage-save]')?.disabled);
  await page.reload();
  await table.waitFor();
  assert.equal(await table.locator('[data-split-row="child"]').count(), 0, 'saved deletion survives reload without a fake child');
  const completeSplit = footer(drawer).getByRole('button', { name: '完成确认', exact: true });
  assert.equal(await footer(drawer).getByRole('button', { name: /锁定|重新确认/ }).count(), 0);
  await completeSplit.click();
  modal = page.getByRole('alertdialog', { name: '完成确认', exact: true });
  await modal.waitFor();
  assert.match(await modal.innerText(), /阶段【拆单】/);
  await capture(test, 'split-completion-confirmation');
  await modal.getByRole('button', { name: '取消', exact: true }).click();
  await completeSplit.click();
  await modal.getByRole('button', { name: '完成确认', exact: true }).click();
  await modal.waitFor({ state: 'detached' });
  assert.equal(record.splitLocked, true, 'completion preserves the existing finalized-state contract');
  assert.equal(await stageTab(drawer, '拆单').getAttribute('data-workflow-state'), 'completed');
  assert.equal(await footer(drawer).getByRole('button', { name: '完成确认', exact: true }).isDisabled(), true);
  await footer(drawer).getByRole('button', { name: '重启', exact: true }).waitFor();
  await finish(test, { inlineRows: true, perUnitEditing: true, calculatedTotalSavedAndRetained: true, blankAndFractionalDrafts: true, blankMergedSequence: true, sameCustomization: true, deleteSavedAndRetained: true, unifiedCompletion: true, widths: [1440, 1024] });

  const failed = await scenario('inline-delete-failure', { verified: true, restart: true, splitStatus: 409, recordOverrides: overrides });
  await stageTab(failed.drawer, '拆单').click();
  await failed.drawer.getByLabel('拆出产品乙单件', { exact: true }).fill('2');
  await failed.drawer.getByRole('button', { name: '删除拆单产品拆出产品甲', exact: true }).click();
  modal = failed.page.getByRole('alertdialog', { name: '确认删除拆单产品', exact: true });
  await modal.getByRole('button', { name: '确认删除', exact: true }).click();
  await modal.waitFor({ state: 'detached' });
  await footer(failed.drawer).getByRole('button', { name: '保存', exact: true }).click();
  await failed.drawer.getByRole('alert').filter({ hasText: '拆单保存失败' }).waitFor();
  assert.deepEqual(failed.record.splitProductLines, children);
  assert.equal(await failed.drawer.locator('[data-split-row="child"]').count(), 2, 'failed save preserves the draft');
  assert.equal(await failed.drawer.getByLabel('拆出产品乙单件', { exact: true }).inputValue(), '2');
  assert.equal((await failed.drawer.locator('[data-split-line-id="split-b"] [data-split-total-quantity]').textContent()).trim(), '132');
  await finish(failed, { failedDeletePreservesRows: true, failedSavePreservesQuantities: true });

  const locked = await scenario('inline-split-locked', { verified: true, restart: true, recordOverrides: { ...overrides, splitLocked: true } });
  await stageTab(locked.drawer, '拆单').click();
  assert.equal(await locked.drawer.getByRole('button', { name: /^删除拆单产品/ }).count(), 0);
  assert.equal(await locked.drawer.getByLabel('拆出产品甲单件', { exact: true }).count(), 0);
  assert.equal((await locked.drawer.locator('[data-split-line-id="split-a"] [data-split-per-unit]').textContent()).trim(), '1');
  assert.equal(await footer(locked.drawer).getByRole('button', { name: '重启', exact: true }).isEnabled(), true);
  await finish(locked, { lockedReadOnly: true, completedRestartVisible: true });
}


try {
  if (evidenceDir) await mkdir(evidenceDir, { recursive: true });
  assert.deepEqual(validateOrderSaveDraft(reviewFixture()).labels, [], 'the verification fixture must contain complete order review data');
  await testStageRestart();
  await testIndependentFulfillment();
  await testUnifiedStageSave();
  await testIndependentEntry();
  await testInlineSplit();
  if (!process.env.ORDER_STAGE_RESTART_ONLY) {
  const main = await scenario('handler-success');
  assert.equal(await main.drawer.locator('[data-workflow-stage="contract"] button').getAttribute('data-workflow-state'), 'current', 'unverified review must not display a completion check');
  await assertMenuAndDeleteCancellation(main);
  await assertBranchGeometry(main, 1440);
  await assertBranchGeometry(main, 1024);
  await main.page.setViewportSize({ width: 1440, height: 900 });
  await assertDownstreamAccess(main);
  await assertVerificationCancellation(main);
  const editedDelivery = '发货日期：本次确认修改后30天内发货。';
  await main.drawer.getByRole('textbox', { name: '发货日期', exact: true }).fill(editedDelivery);
  main.expectedDraft.contractDetails.delivery.leadTimeText = editedDelivery;
  assert.notEqual(main.record.contractDetails.delivery.leadTimeText, editedDelivery, 'the edited value has not been saved before next');
  await capture(main, 'default-edit-save-and-next');
  const success = await submitVerification(main);
  assert.equal(success.status(), 200);
  await verifyDialog(main.page).waitFor({ state: 'detached' });
  await expectFocused(stageTab(main.drawer, '拆单'), 'successful verification focuses the next split stage');
  assert.equal(await stageTab(main.drawer, '拆单').getAttribute('aria-selected'), 'true', 'save and next automatically enters splitting');
  assert.equal(main.record.contractDetails.delivery.leadTimeText, editedDelivery, 'save and next commits the current form');
  assert.equal(main.writes.length, 1, 'verification sends exactly one complete request');
  await assertVerifiedReview(main);
  await assertIndependentDownstream(main);
  await capture(main, 'verified-review');
  await finish(main, { geometryWidths: [1440, 1024], defaultEditing: true, menuCancellation: true, confirmationKeyboard: true, fullPayload: true, unsavedDraftCommittedAtomically: true, autoNextSplit: true, independentBranches: true });

  const savedOnly = await scenario('handler-save-stays-in-confirmation');
  const savedDelivery = '发货日期：保存草稿后保留在订单确认。';
  await savedOnly.drawer.getByRole('textbox', { name: '发货日期', exact: true }).fill(savedDelivery);
  savedOnly.expectedDraft.contractDetails.delivery.leadTimeText = savedDelivery;
  const savedResponse = savedOnly.page.waitForResponse(response => response.request().method() === 'PUT' && new URL(response.url()).pathname === `${contractsPath}/${savedOnly.record.id}`);
  await footer(savedOnly.drawer).getByRole('button', { name: '保存', exact: true }).click();
  assert.equal((await savedResponse).status(), 200);
  await savedOnly.drawer.getByRole('textbox', { name: '发货日期', exact: true }).waitFor();
  await savedOnly.page.waitForFunction(() => document.querySelector('[data-stage-save]')?.disabled && !document.querySelector('[data-stage-complete]')?.disabled);
  assert.equal(await stageTab(savedOnly.drawer, '订单确认').getAttribute('aria-selected'), 'true');
  assert.equal(savedOnly.record.orderReviewVerified, false);
  assert.equal(savedOnly.writes[0].payload.action, undefined, 'save alone must not verify');
  assert.equal(await savedOnly.drawer.getByRole('textbox', { name: '发货日期', exact: true }).inputValue(), savedDelivery);
  assert.equal((await submitVerification(savedOnly)).status(), 200);
  await verifyDialog(savedOnly.page).waitFor({ state: 'detached' });
  assert.equal(savedOnly.writes.length, 2);
  assert.equal(savedOnly.writes[1].payload.updatedAt, 'saved-review-revision-2', 'next uses the revision returned by save');
  await finish(savedOnly, { saveKeepsEditing: true, saveDoesNotVerify: true, nextUsesSavedRevision: true });

  const own = await scenario('handler-own-application', { ownApplication: true, assigned: false });
  assert.equal(own.record.application.applicantUserId, 'handler');
  assert.equal(own.record.businessUserId, '', 'self-created application can initially omit the business owner');
  await stageTab(own.drawer, '订单申请').click();
  assert.equal(await footer(own.drawer).getByRole('button', { name: '编辑', exact: true }).count(), 0, 'saved application view does not retain footer actions');
  await stageTab(own.drawer, '订单确认').click();
  await stageTab(own.drawer, '订单确认').waitFor();
  await verifyButton(own.drawer).click();
  await own.drawer.locator('[data-ai-status="sales-order.validation-summary"]').waitFor();
  assert.equal(await verifyDialog(own.page).count(), 0, 'incomplete confirmation must not open next confirmation');
  assert.equal(own.writes.length, 0);
  await own.drawer.getByRole('combobox', { name: '商务', exact: true }).click();
  await own.page.getByRole('option', { name: '负责商务', exact: true }).click();
  own.expectedDraft.businessUserId = 'handler';
  own.expectedDraft.businessUserName = '负责商务';
  const ownResponse = await submitVerification(own);
  assert.equal(ownResponse.status(), 200);
  await verifyDialog(own.page).waitFor({ state: 'detached' });
  await assertVerifiedReview(own);
  await stageTab(own.drawer, '订单申请').click();
  assert.equal(await footer(own.drawer).getByRole('button', { name: '编辑', exact: true }).count(), 0, 'verified own application becomes read only');
  assert.equal(await own.drawer.locator('[data-ai-action="sales-order.review.start"]').count(), 0, 'verified application no longer exposes confirmation editing');
  assert.equal(own.writes.length, 1, 'self-created confirmation saves and verifies atomically through one mocked request');
  await capture(own, 'verified-application');
  await finish(own, { ownApplicationConfirmable: true, initialBusinessOwnerOptional: true, inheritedFullPayload: true, confirmationCompleted: true, applicationAndConfirmationLocked: true });

  const compatibility = await scenario('register-mode-review', { contractRegisterMode: true });
  await compatibility.drawer.locator('[data-ai-component="sales-order-detail-stage-body"] form').waitFor();
  await compatibility.drawer.getByRole('textbox', { name: '发货日期', exact: true }).waitFor();
  await compatibility.drawer.getByRole('button', { name: '关闭订单详情', exact: true }).click();
  await compatibility.drawer.waitFor({ state: 'detached' });
  assert.equal(await compatibility.page.getByRole('dialog', { name: '是否放弃修改', exact: true }).count(), 0, 'unchanged default edit closes immediately');
  await compatibility.page.getByRole('row', { name: `打开订单 ${compatibility.record.name} 详情`, exact: true }).click();
  await compatibility.drawer.locator('[data-ai-component="sales-order-detail-stage-body"] form').waitFor();
  assert.equal(compatibility.writes.length, 0, 'closing unchanged review editing in register mode must not write');
  const compatibilityResponse = await submitVerification(compatibility);
  assert.equal(compatibilityResponse.status(), 200);
  await verifyDialog(compatibility.page).waitFor({ state: 'detached' });
  await expectFocused(stageTab(compatibility.drawer, '拆单'), 'register mode verification focuses the next split stage');
  await assertVerifiedReview(compatibility);
  await capture(compatibility, 'verified-review');
  await finish(compatibility, { contractRegisterMode: true, fullReviewEditor: true, canceledEditWrites: 0, verifiedReadOnly: true });

  for (const status of [409, 500]) {
    const failed = await scenario(`handler-failure-${status}`, { responseStatus: status });
    const retainedDelivery = `核验失败${status}时保留的发货约定。`;
    await failed.drawer.getByRole('textbox', { name: '发货日期', exact: true }).fill(retainedDelivery);
    failed.expectedDraft.contractDetails.delivery.leadTimeText = retainedDelivery;
    const response = await submitVerification(failed);
    assert.equal(response.status(), status);
    await failed.page.getByRole('alert').filter({ hasText: status === 409 ? '订单已被其他人修改' : '核验服务暂时不可用' }).waitFor();
    assert.equal(failed.record.orderReviewVerified, false);
    assert.equal(await failed.drawer.locator('[data-workflow-stage="contract"] button').getAttribute('data-workflow-state'), 'current', 'a failed request must not complete verification');
    await assertParallelBranches(failed, 'pending');
    await verifyDialog(failed.page).getByRole('button', { name: '取消', exact: true }).click();
    await verifyDialog(failed.page).waitFor({ state: 'detached' });
    await expectFocused(verifyButton(failed.drawer), 'failed verification can be canceled back to the original trigger');
    assert.equal(await footer(failed.drawer).getByRole('button', { name: '保存', exact: true }).isEnabled(), true);
    assert.equal(await failed.drawer.getByRole('textbox', { name: '发货日期', exact: true }).inputValue(), retainedDelivery);
    assert.equal(await stageTab(failed.drawer, '订单确认').getAttribute('aria-selected'), 'true');
    assert.equal(failed.writes.length, 1);
    await capture(failed, 'still-unverified');
    await finish(failed, { status, remainsUnverified: true });
  }

  const saveFailure = await scenario('handler-save-failure', { saveStatus: 503 });
  const unsavedDelivery = '保存失败也不能丢失的发货文本。';
  await saveFailure.drawer.getByRole('textbox', { name: '发货日期', exact: true }).fill(unsavedDelivery);
  saveFailure.expectedDraft.contractDetails.delivery.leadTimeText = unsavedDelivery;
  await footer(saveFailure.drawer).getByRole('button', { name: '保存', exact: true }).click();
  await saveFailure.drawer.getByRole('alert').filter({ hasText: '订单保存暂时不可用' }).waitFor();
  assert.equal(await saveFailure.drawer.getByRole('textbox', { name: '发货日期', exact: true }).inputValue(), unsavedDelivery);
  assert.equal(await stageTab(saveFailure.drawer, '订单确认').getAttribute('aria-selected'), 'true');
  assert.equal(saveFailure.record.orderReviewVerified, false);
  assert.equal(saveFailure.writes.length, 1);
  await finish(saveFailure, { saveFailureRetainsDraft: true, remainsUnverified: true });

  const previouslyVerified = await scenario('previously-verified-read-only', { verified: true });
  await assertVerifiedReview(previouslyVerified);
  await finish(previouslyVerified, { verifiedNeverAutoEdits: true });

  for (const options of [{ name: 'sales-no-verification', roles: ['sales'] }, { name: 'unassigned-business-no-verification', roles: ['handler'], assigned: false }]) {
    const denied = await scenario(options.name, options);
    assert.equal(await verifyButton(denied.drawer).count(), 0, 'an actor without order review permission must have no verification action');
    assert.equal(await footer(denied.drawer).getByRole('button', { name: '编辑', exact: true }).count(), 0);
    assert.equal(await denied.drawer.locator('[data-ai-component="sales-order-detail-stage-body"] form').count(), 0, 'no permission means no default editing');
    await assertDownstreamAccess(denied);
    await finish(denied, { verificationActionAbsent: true });
  }

  const oldBackend = await scenario('legacy-backend-no-capability', { capability: false });
  await verifyButton(oldBackend.drawer).waitFor();
  assert.equal(await verifyButton(oldBackend.drawer).isDisabled(), true, 'an old backend must leave verification visible and disabled');
  const disabledBox = await verifyButton(oldBackend.drawer).boundingBox();
  assert.ok(disabledBox);
  await oldBackend.page.mouse.click(disabledBox.x + disabledBox.width / 2, disabledBox.y + disabledBox.height / 2);
  assert.equal(await verifyDialog(oldBackend.page).count(), 0, 'disabled verification must not open a confirmation');
  assert.equal(oldBackend.writes.length, 0);
  await finish(oldBackend, { missingCapabilityDisabled: true });
  }
  assert.deepEqual(blockedRequests, [], 'all business APIs were mocked; no requests escaped to the server');
  console.log(JSON.stringify({ ok: true, reports, previewTransportWarnings, realBusinessWrites: 0, blockedRequests }));
} finally {
  if (evidenceDir) await writeFile(`${evidenceDir}/verification-report.json`, JSON.stringify({ reports, previewTransportWarnings, blockedRequests }, null, 2));
  await browser.close();
}
