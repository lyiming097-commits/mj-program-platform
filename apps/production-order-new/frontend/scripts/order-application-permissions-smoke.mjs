import assert from 'node:assert/strict';
import { mkdir, writeFile } from 'node:fs/promises';
import { chromium } from 'playwright';
import { installPlatformApiMocks, TEST_PLATFORM_SESSION } from './browser-test-helpers.mjs';
import { installProductionOrderMocks, smokeData, SMOKE_CUSTOMER, SMOKE_PRODUCT } from './production-order-smoke-mocks.mjs';

const base = process.env.BROWSER_BASE_URL || 'http://127.0.0.1:4192/production-order-new/';
const isLocalPreview = ['127.0.0.1', 'localhost', '[::1]'].includes(new URL(base).hostname);
const screenshots = process.env.STAGE_SCREENSHOT_DIR;
const browser = await chromium.launch({ headless: true, args: ['--no-sandbox'], ...(process.env.CHROMIUM_PATH ? { executablePath: process.env.CHROMIUM_PATH } : {}) });
const reports = [];
const previewTransportWarnings = [];
const fields = ['bindOpportunity', 'name', 'ownerUserId', 'businessUserId', 'projectInfo.orderType', 'projectInfo.projectTime', 'productLines', 'contractAmount', 'delivery.leadTimeText', 'delivery.address', 'sectionOverrides.section2', 'payment.manualTerm'];
const entryPath = '/api/production-order-new/crm-parity/contracts';
const applicationPath = '/api/production-order-new/order-applications';
const drawerFor = page => page.locator('aside[role="dialog"][aria-labelledby="order-drawer-title"]');
const clone = value => structuredClone(value);
async function json(route, body, status = 200) { await route.fulfill({ contentType: 'application/json', status, body: JSON.stringify(body) }); }

async function scenario(roles, { seed, capability = true, backendCanApply, canEnter: assigned = true, canEditApplication = true, delayCompanies = false } = {}) {
  const context = await browser.newContext({ viewport: { width: 1440, height: 900 } });
  const page = await context.newPage();
  await installProductionOrderMocks(page, { includeWorkspace: false });
  await installPlatformApiMocks(page);
  const actor = roles.includes('handler') ? 'handler' : roles[0];
  const canApply = roles.some(role => ['sales', 'handler', 'manager', 'admin'].includes(role));
  const canEnter = roles.some(role => ['handler', 'manager', 'admin'].includes(role));
  const session = { ...TEST_PLATFORM_SESSION, userId: actor, actorUserId: actor, canManageApp: roles.includes('admin'), appPermission: roles.includes('admin') ? 'admin' : '', businessRoles: roles.filter(role => role !== 'admin') };
  await page.addInitScript(value => sessionStorage.setItem('mj_program_login_session', JSON.stringify(value)), session);
  await page.route(/\/api\/auth\/session\/validate/, route => json(route, session));
  await page.route(/\/api\/production-order-new\/session/, route => json(route, session));
  const record = { ...clone(smokeData.crmContract), id: 'APPLICATION-TEST-001', contractId: 'APPLICATION-TEST-001', orderNumber: 'DD-APPLICATION-TEST', orderLifecycle: 'preorder', name: '待完善申请订单', opportunityId: '', opportunityName: '', canEdit: canApply || canEnter, contractLocked: false, businessUserId: 'handler', businessUserName: '负责商务', ownerUserId: 'sales', owner: '测试业务员', updatedAt: 'application-revision-1', contractType: '标准合同', contractNo: '', productLines: [], contractDetails: {}, application: { applicantUserId: 'sales', applicantName: '测试业务员', submittedAt: '2099-01-01T01:00:00Z', status: 'submitted' }, ...clone(seed || {}) };
  record.canEnterOrder = canEnter && assigned;
  record.canEditApplication = canApply && canEditApplication;
  const writes = [], failures = [], forbidden = [];
  let revision = 1, rejectNextApplication = false;
  page.on('pageerror', error => {
    if (isLocalPreview && error.message === 'WebSocket closed without opened.') previewTransportWarnings.push(error.message);
    else failures.push(error.message);
  });
  page.on('requestfailed', request => failures.push(`${request.method()} ${request.url()}`));
  let releaseCompanies, markCompaniesRequested;
  const companiesRequested = new Promise(resolve => { markCompaniesRequested = resolve; });
  const companiesReady = new Promise(resolve => { releaseCompanies = resolve; });
  if (!delayCompanies) releaseCompanies();
  await page.route(url => ['/api/production-order-new/crm-parity/company-entities', '/api/production-order-new/crm-company-entities'].includes(url.pathname), async route => {
    markCompaniesRequested();
    await companiesReady;
    await json(route, { ok: true, items: clone([smokeData.crmCompanyEntityA, smokeData.crmCompanyEntityB]) });
  });
  await page.route(url => url.pathname === '/api/production-order-new/crm-parity/directory/employees', route => json(route, { items: [{ userId: 'sales', name: '测试业务员' }, { userId: 'handler', name: '负责商务' }] }));
  await page.route(url => url.pathname === '/api/production-order-new/crm-parity/permissions/current', route => json(route, { ok: true, canAccessCrm: true, canManageCrm: false, permission: 'user' }));
  await page.route(url => url.pathname.startsWith(applicationPath), async route => {
    const request = route.request(), path = new URL(request.url()).pathname;
    if (path === `${applicationPath}/directory`) return json(route, { ok: true, sales: [{ userId: 'sales', name: '测试业务员' }], handlers: [{ userId: 'handler', name: '负责商务' }], orgRevision: 'application-roles-1', capabilities: { orderRoleCandidates: true } });
    if (request.method() === 'GET' && path === applicationPath) return json(route, { canApply: backendCanApply ?? canApply, canEnter, handlers: [{ userId: 'handler', name: '负责商务' }], ...(capability ? { capabilities: { applicationFullDraft: true } } : {}) });
    const payload = request.postDataJSON(); writes.push({ path, method: request.method(), payload: clone(payload) });
    if (!(backendCanApply ?? canApply) || (request.method() === 'PUT' && !record.canEditApplication)) { forbidden.push({ path, method: request.method() }); return json(route, { error: '当前身份不可保存订单申请' }, 403); }
    if (request.method() === 'PUT') assert.equal(payload.updatedAt, record.updatedAt, 'application edits must use the latest revision');
    if (rejectNextApplication) { rejectNextApplication = false; return json(route, { error: '申请保存失败，请重试', code: 'TEST_APPLICATION_FAILURE' }, 503); }
    for (const field of ['contractNo', 'contractType', 'contractAttachment']) assert.equal(Object.hasOwn(payload, field), false, `application must not write later ${field}`);
    const details = clone(payload.contractDetails || {});
    Object.assign(record, clone(payload), { name: payload.projectName || '', projectName: payload.projectName || '', customerFullName: payload.customerName || '', updatedAt: `application-revision-${++revision}`, contractDetails: { ...details, productLines: clone(payload.productLines || []), buyerName: payload.buyerName || '', sellerBusinessInfo: clone(payload.companyBusinessInfo || {}) }, application: { ...record.application, ...(request.method() === 'POST' ? { applicantUserId: actor, applicantName: actor === 'handler' ? '负责商务' : '测试业务员' } : {}), updatedAt: `application-revision-${revision}`, draft: clone(payload) } });
    return json(route, { item: record }, request.method() === 'POST' ? 201 : 200);
  });
  await page.route(url => url.pathname === entryPath || url.pathname.startsWith(`${entryPath}/`), async route => {
    const request = route.request(), path = new URL(request.url()).pathname;
    if (request.method() === 'GET') return json(route, path === entryPath ? { items: [record], total: 1, totalPages: 1 } : { item: record });
    writes.push({ path, method: request.method(), payload: request.postDataJSON() });
    assert.notEqual(request.method(), 'POST', 'every new order must use the application endpoint');
    if (!canEnter || !assigned) { forbidden.push({ path, method: request.method() }); return json(route, { error: '无订单确认权限' }, 403); }
    return json(route, { item: record });
  });
  await page.route('**/sales-orders/*/execution', route => json(route, { item: { contracts: [], canManage: false, history: [], completionBlockers: [] } }));
  await page.goto(`${base}#/orders`);
  try { await page.getByRole('heading', { name: '订单列表', exact: true }).waitFor({ timeout: 10000 }); }
  catch (error) { console.error(await page.locator('body').innerText(), failures); throw error; }
  if (!delayCompanies) await page.waitForLoadState('networkidle');
  const test = { page, context, record, writes, failures, forbidden, roles, canApply, canEnter, companiesRequested, releaseCompanies, rejectApplication: () => { rejectNextApplication = true; } };
  await assertCreateEntries(test);
  return test;
}

async function assertCreateEntries(test) {
  for (const [name, action, visible] of [['订单申请', 'orders.apply', test.canApply]]) {
    const button = test.page.getByRole('button', { name, exact: true });
    assert.equal(await button.count(), Number(visible), `${test.roles.join('+')} must ${visible ? 'have' : 'not have'} the ${name} entry`);
    if (visible) {
      assert.equal((await button.innerText()).trim(), name);
      assert.equal(await button.getAttribute('data-ai-action'), action);
    }
  }
  assert.equal(await test.page.getByRole('button', { name: '订单确认', exact: true }).count(), 0, 'confirmation must not remain a separate creation entry');
  assert.equal(await test.page.locator('[data-ai-action="orders.create"]').count(), 0, 'the direct confirmation-create action must be removed');
  assert.equal(await test.page.getByRole('button', { name: '新增订单', exact: true }).count(), 0, 'the only creation entry is the unified application action');
}
async function openNew(test, stage) {
  await assertCreateEntries(test);
  const create = test.page.getByRole('button', { name: stage, exact: true });
  await screenshot(test.page, `list-${test.roles.join('-')}-1440`);
  await create.click();
  const drawer = drawerFor(test.page);
  await drawer.getByRole('heading', { name: '订单信息', exact: true }).waitFor();
  await drawer.getByText(stage, { exact: true }).waitFor();
  assert.equal(await drawer.getByRole('tablist', { name: '订单业务入口', exact: true }).count(), 0, 'new orders start with the form without the workflow navigation');
  return drawer;
}
async function assertSelected(drawer, label) {
  const tab = drawer.getByRole('tablist', { name: '订单业务入口', exact: true }).getByRole('tab', { name: label, exact: true });
  await tab.waitFor(); assert.equal(await tab.getAttribute('aria-selected'), 'true');
  assert.equal(await drawer.getByRole('tab', { name: '订单录入', exact: true }).count(), 0);
}
async function assertSharedFields(drawer) {
  await drawer.locator('[data-ai-contract-workspace-panel="basic"]').waitFor();
  const editing = await drawer.locator('form').count() > 0;
  for (const field of fields.filter(field => editing || !['bindOpportunity', 'name'].includes(field))) await drawer.locator(`[data-field="${field}"]`).first().waitFor();
  assert.equal(await drawer.locator('[data-field="contractNo"], [data-field="contractType"]').count(), 0, 'contract information stays in the later contract-entry stage');
  return drawer.locator('[data-ai-contract-workspace-panel="basic"] [data-field]').evaluateAll(elements => [...new Set(elements.map(element => element.dataset.field))].filter(field => !['bindOpportunity', 'name'].includes(field) && !/^productLines\./.test(field)));
}
async function assertOptional(drawer) {
  assert.equal(await drawer.locator('input[required], textarea[required], select[required], [aria-required="true"]').count(), 0, 'application fields must not remain required in native or accessible semantics');
  const markers = await drawer.locator('[data-ai-contract-workspace-panel="basic"] span').evaluateAll(elements => elements.filter(element => element.textContent.trim() === '*' && element.getClientRects().length).length);
  assert.equal(markers, 0, 'application must not show required-field stars');
}
async function closeDraft(test, drawer) {
  await drawer.getByRole('button', { name: '关闭订单详情', exact: true }).click();
  const discard = test.page.getByRole('dialog', { name: '是否放弃修改', exact: true });
  if (await discard.count()) await discard.getByRole('button', { name: '确认放弃', exact: true }).click();
  await drawer.waitFor({ state: 'detached' });
}
async function saveAndWait(test, drawer, method) {
  const response = test.page.waitForResponse(response => new URL(response.url()).pathname.startsWith(applicationPath) && response.request().method() === method);
  await drawer.getByRole('button', { name: '保存', exact: true }).click();
  assert.equal((await response).ok(), true);
  await drawer.getByRole('button', { name: '保存', exact: true }).waitFor({ state: 'detached' });
}
async function assertApplicationViewActions(drawer) {
  assert.equal(await drawer.locator('[data-sales-order-detail-footer]').count(), 0, 'saved application views have no footer or empty footer space');
  for (const name of ['编辑', '进入订单确认']) assert.equal(await drawer.getByRole('button', { name, exact: true }).count(), 0);
}
async function screenshot(page, name) {
  if (!screenshots) return;
  await mkdir(screenshots, { recursive: true });
  await page.screenshot({ path: `${screenshots}/${name}.png` });
}
async function formScreenshots(page, drawer, name) {
  if (!screenshots) return;
  await page.waitForLoadState('networkidle');
  for (const width of [1440, 1024]) {
    await page.setViewportSize({ width, height: width === 1440 ? 900 : 768 });
    await drawer.locator('[data-ai-component="sales-order-detail-stage-body"]').evaluate(async body => { body.scrollTop = 0; await new Promise(resolve => requestAnimationFrame(() => requestAnimationFrame(resolve))); });
    assert.equal(await page.evaluate(() => document.documentElement.scrollWidth > innerWidth), false, `${name} must fit the ${width}px desktop viewport`);
    await screenshot(page, `${name}-${width}`);
  }
  await page.setViewportSize({ width: 1440, height: 900 });
}

async function waitForCompanyDefault(drawer) {
  const company = drawer.getByRole('combobox', { name: '我方公司', exact: true });
  await company.waitFor();
  await company.evaluate(async element => {
    for (let attempt = 0; attempt < 300; attempt += 1) {
      if (/迈杰教育科技有限公司|宝诺智能科技有限公司/.test(element.value) && !element.disabled) {
        await new Promise(resolve => requestAnimationFrame(() => requestAnimationFrame(resolve)));
        return;
      }
      await new Promise(resolve => requestAnimationFrame(resolve));
    }
    throw new Error('company defaults did not arrive in the visible form');
  });
}

async function dismissDraft(test, drawer, action) {
  if (action === 'close') await drawer.getByRole('button', { name: '关闭订单详情', exact: true }).click();
  else if (action === 'cancel') await drawer.getByRole('button', { name: '取消', exact: true }).click();
  else if (action === 'escape') await test.page.keyboard.press('Escape');
  else if (action === 'backdrop') await test.page.mouse.click(24, 450);
  else throw new Error(`unsupported dismissal ${action}`);
  await test.page.evaluate(() => new Promise(resolve => requestAnimationFrame(() => requestAnimationFrame(resolve))));
}

async function assertCleanDismissal(test, drawer, action, message) {
  await dismissDraft(test, drawer, action);
  assert.equal(await test.page.getByRole('dialog', { name: '是否放弃修改', exact: true }).count(), 0, message);
  await drawer.waitFor({ state: 'detached', timeout: 5000 });
  assert.deepEqual(test.writes, [], 'closing an unchanged draft must not save it');
}

async function keepChangedDraft(test, drawer, { name, delivery, action = 'close' }) {
  await dismissDraft(test, drawer, action);
  const discard = test.page.getByRole('dialog', { name: '是否放弃修改', exact: true });
  await discard.waitFor({ timeout: 5000 });
  await discard.getByRole('button', { name: '继续编辑', exact: true }).click();
  await discard.waitFor({ state: 'detached' });
  assert.equal(await drawer.locator('[data-field="name"] input').inputValue(), name, 'continuing editing must retain the project name');
  assert.equal(await drawer.getByRole('textbox', { name: '发货日期', exact: true }).inputValue(), delivery, 'continuing editing must retain nested fulfillment text');
}

async function verifyDraftDismissal() {
  for (const [roles, entry] of [[['sales'], '订单申请'], [['handler'], '订单申请']]) {
    const test = await scenario(roles);
    try {
      for (const action of ['close', 'cancel', 'escape', 'backdrop']) {
        const drawer = await openNew(test, entry);
        await waitForCompanyDefault(drawer);
        await assertCleanDismissal(test, drawer, action, `${entry}: defaults alone must not prompt on ${action}`);
      }
      const drawer = await openNew(test, entry);
      await waitForCompanyDefault(drawer);
      const name = drawer.locator('[data-field="name"] input');
      const delivery = drawer.getByRole('textbox', { name: '发货日期', exact: true });
      const initial = { name: await name.inputValue(), delivery: await delivery.inputValue() };
      const changed = { name: `${entry}手工项目名称`, delivery: `${entry}手工履约约定，请等待客户通知。` };
      await name.fill(changed.name); await delivery.fill(changed.delivery);
      await keepChangedDraft(test, drawer, changed);
      await screenshot(test.page, `dirty-draft-${roles[0]}-1440`);
      await name.fill(initial.name); await delivery.fill(initial.delivery);
      await assertCleanDismissal(test, drawer, 'cancel', `${entry}: restoring original values must clear the dirty state`);
      assert.deepEqual(test.failures, []);
    } finally { await test.context.close(); }
  }

  for (const [roles, entry] of [[['sales'], '订单申请'], [['handler'], '订单申请']]) {
    const test = await scenario(roles, { delayCompanies: true });
    try {
      const drawer = await openNew(test, entry);
      await test.companiesRequested;
      const name = drawer.locator('[data-field="name"] input');
      const delivery = drawer.getByRole('textbox', { name: '发货日期', exact: true });
      const initial = { name: await name.inputValue(), delivery: await delivery.inputValue() };
      const changed = { name: roles[0] === 'handler' ? initial.name : `${entry}在公司加载前填写`, delivery: '公司资料加载前手工填写的发货约定。' };
      await name.fill(changed.name); await delivery.fill(changed.delivery);
      test.releaseCompanies();
      await waitForCompanyDefault(drawer);
      await keepChangedDraft(test, drawer, { ...changed, action: 'escape' });
      await name.fill(initial.name); await delivery.fill(initial.delivery);
      await assertCleanDismissal(test, drawer, 'close', `${entry}: defaults must merge without swallowing earlier user changes`);
      assert.deepEqual(test.failures, []);
    } finally { test.releaseCompanies(); await test.context.close(); }
  }

  const existing = await scenario(['handler']);
  try {
    await existing.page.getByRole('row', { name: `打开订单 ${existing.record.name} 详情`, exact: true }).click();
    const drawer = drawerFor(existing.page);
    await waitForCompanyDefault(drawer);
    await assertCleanDismissal(existing, drawer, 'close', 'unchanged default editing must close immediately');
    await existing.page.getByRole('row', { name: `打开订单 ${existing.record.name} 详情`, exact: true }).click();
    await waitForCompanyDefault(drawer);
    const name = drawer.locator('[data-field="name"] input');
    const delivery = drawer.getByRole('textbox', { name: '发货日期', exact: true });
    const initial = { name: await name.inputValue(), delivery: await delivery.inputValue() };
    const changed = { name: '已有订单的未保存修改', delivery: '已有订单手工调整的发货条件。' };
    await name.fill(changed.name); await delivery.fill(changed.delivery);
    await keepChangedDraft(existing, drawer, { ...changed, action: 'close' });
    await name.fill(initial.name); await delivery.fill(initial.delivery);
    await assertCleanDismissal(existing, drawer, 'close', 'reverted default editing must close immediately');
    assert.deepEqual(existing.writes, []); assert.deepEqual(existing.failures, []);
  } finally { await existing.context.close(); }
  reports.push({ unchangedDraftClosesImmediately: true, allDismissActions: true, bothApplicantRoles: true, unifiedCreationEntry: true, changedDraftRetained: true, revertedDraftClean: true, delayedCompanyDefaultsPreserveUserEdits: true, delayedCompanyNestedOnlyChangeProtected: true, unchangedExistingEditClosesImmediately: true });
}

try {
  await verifyDraftDismissal();
  if (process.env.DRAFT_DISMISSAL_ONLY === '1') {
    console.log(JSON.stringify({ ok: true, reports, previewTransportWarnings }));
  } else {
  const sales = await scenario(['sales']);
  let applicationFields, savedApplication;
  try {
    const drawer = await openNew(sales, '订单申请');
    applicationFields = await assertSharedFields(drawer);
    await assertOptional(drawer);
    await formScreenshots(sales.page, drawer, 'application-form');
    for (const label of ['发货日期', '质量与质保约定', '付款约定']) await drawer.getByRole('textbox', { name: label, exact: true }).fill('');
    assert.equal(await drawer.locator('[data-field="name"] input').inputValue(), '');
    await saveAndWait(sales, drawer, 'POST');
    assert.equal(sales.writes.length, 1, 'a blank application must be saved once');
    for (const field of ['projectName', 'customerId', 'businessUserId']) assert.equal(sales.writes[0].payload[field], '');
    assert.equal(sales.writes[0].payload.productLines.length, 0);
    await assertSelected(drawer, '订单申请');
    await assertApplicationViewActions(drawer);
    await drawer.getByRole('button', { name: '关闭订单详情', exact: true }).click();
    await openNew(sales, '订单申请');
    await assertOptional(drawer);
    const name = drawer.locator('[data-field="name"] input');
    await name.fill('申请完整资料回显测试');
    await drawer.getByRole('textbox', { name: '发货日期', exact: true }).fill('收到通知后发货，日期待定。');
    await drawer.getByRole('textbox', { name: '付款约定', exact: true }).fill('申请阶段暂未约定付款。');
    await drawer.getByRole('textbox', { name: '收货地址和收货人信息', exact: true }).fill('申请阶段地址待补；联系人李老师。');
    const amount = drawer.getByRole('textbox', { name: '合同金额', exact: true });
    await amount.fill('abc');
    await drawer.getByRole('button', { name: '保存', exact: true }).click();
    await drawer.locator('[data-field="contractAmount"] [aria-invalid="true"]').waitFor();
    assert.equal(await drawer.getByRole('tablist', { name: '订单业务入口', exact: true }).count(), 0, 'invalid drafts remain in the new-application form');
    assert.equal(sales.writes.length, 1, 'invalid nonempty numeric text must not submit or switch an application into review');
    await amount.fill('1234.56');
    await drawer.getByRole('radiogroup', { name: '订单类型', exact: true }).getByRole('radio', { name: '项目销售', exact: true }).check();
    await drawer.getByRole('combobox', { name: '商务', exact: true }).click();
    await sales.page.getByRole('option', { name: '负责商务', exact: true }).click();
    await drawer.getByRole('button', { name: '新增产品', exact: true }).click();
    const picker = sales.page.getByRole('dialog', { name: '选择产品', exact: true });
    await picker.getByRole('row').filter({ hasText: SMOKE_PRODUCT.label }).last().click();
    await picker.getByRole('button', { name: '加入（1）', exact: true }).click();
    await drawer.getByRole('textbox', { name: '第 1 行规格型号', exact: true }).fill('');
    await drawer.getByRole('textbox', { name: '第 1 行产品名称', exact: true }).fill('申请阶段设备，规格待完善');
    for (const label of ['第 1 行数量', '第 1 行含税单价', '第 1 行税率']) await drawer.getByRole('spinbutton', { name: label, exact: true }).fill('');
    await drawer.getByRole('button', { name: '关闭订单详情', exact: true }).click();
    const discard = sales.page.getByRole('dialog', { name: '是否放弃修改', exact: true });
    await discard.getByRole('button', { name: '继续编辑', exact: true }).click();
    assert.equal(await name.inputValue(), '申请完整资料回显测试');
    sales.rejectApplication();
    const failedResponse = sales.page.waitForResponse(response => response.request().method() === 'POST' && new URL(response.url()).pathname === applicationPath);
    await drawer.getByRole('button', { name: '保存', exact: true }).click();
    assert.equal((await failedResponse).status(), 503);
    await drawer.getByRole('alert').filter({ hasText: '申请保存失败' }).waitFor();
    assert.equal(await name.inputValue(), '申请完整资料回显测试');
    assert.equal(await drawer.getByRole('textbox', { name: '第 1 行产品名称', exact: true }).inputValue(), '申请阶段设备，规格待完善');
    await screenshot(sales.page, 'application-partial-1440');
    await saveAndWait(sales, drawer, 'POST');
    assert.equal(sales.writes.length, 3, 'one blank creation and a failed/successful partial creation are expected');
    await assertApplicationViewActions(drawer);
    const payload = sales.writes.at(-1).payload;
    assert.equal(payload.businessUserId, 'handler');
    assert.equal(payload.contractDetails.projectInfo.orderType, '项目销售');
    assert.equal(Number(payload.contractDetails.contractAmountOverride), 1234.56);
    assert.equal(payload.contractDetails.delivery.leadTimeText, '收到通知后发货，日期待定。');
    assert.equal(payload.contractDetails.payment.manualTerm, '申请阶段暂未约定付款。');
    assert.equal(payload.productLines[0].productName, '申请阶段设备，规格待完善');
    assert.equal(payload.productLines[0].specModel, '', 'application products may be incomplete');
    for (const field of ['quantity', 'salePrice', 'taxRate']) assert.equal(payload.productLines[0][field], '', `application must preserve explicitly cleared ${field}`);
    savedApplication = clone(sales.record);
    await drawer.getByRole('button', { name: '关闭订单详情', exact: true }).click();
    await sales.page.getByRole('row', { name: `打开订单 ${sales.record.name} 详情`, exact: true }).click();
    await assertSelected(drawer, '订单确认');
    await drawer.getByRole('tab', { name: '订单申请', exact: true }).click();
    await drawer.getByText('收到通知后发货，日期待定。', { exact: true }).waitFor();
    await drawer.getByRole('tab', { name: '订单确认', exact: true }).click();
    assert.equal(await drawer.getByRole('button', { name: '编辑', exact: true }).count(), 0, 'sales may view but cannot edit review');
    assert.deepEqual(await assertSharedFields(drawer), applicationFields, 'application and review share all full-form fields');
    await drawer.getByText('申请阶段设备，规格待完善', { exact: true }).waitFor();
    assert.equal(sales.writes.filter(write => write.path.startsWith(entryPath)).length, 0, 'sales must not write order review');
    assert.deepEqual(sales.forbidden, []); assert.deepEqual(sales.failures, []);
    reports.push({ roles: ['sales'], blankCreate: true, partialCreate: true, savedApplicationFooterHidden: true, failedDraftPreserved: true, writes: sales.writes.map(({ path, method }) => ({ path, method })) });
  } finally { await sales.context.close(); }

  const handlerBlank = await scenario(['handler']);
  try {
    const drawer = await openNew(handlerBlank, '订单申请');
    await assertSharedFields(drawer);
    await assertOptional(drawer);
    await formScreenshots(handlerBlank.page, drawer, 'handler-application-form');
    await saveAndWait(handlerBlank, drawer, 'POST');
    assert.equal(handlerBlank.writes.length, 1, 'business staff can submit an untouched application once');
    const payload = handlerBlank.writes[0].payload;
    for (const field of ['projectName', 'customerId', 'businessUserId']) assert.equal(payload[field], '', `blank business application does not require ${field}`);
    assert.deepEqual(payload.productLines, []);
    assert.equal(handlerBlank.record.application.applicantUserId, 'handler', 'business applications belong to their effective applicant');
    await assertSelected(drawer, '订单申请');
    await assertApplicationViewActions(drawer);
    for (const width of [1440, 1024]) {
      await handlerBlank.page.setViewportSize({ width, height: width === 1440 ? 900 : 768 });
      await drawer.locator('[data-ai-component="sales-order-detail-stage-body"]').evaluate(body => { body.scrollTop = body.scrollHeight; });
      await screenshot(handlerBlank.page, `application-without-footer-${width}`);
    }
    await handlerBlank.page.setViewportSize({ width: 1440, height: 900 });
    await drawer.getByRole('tab', { name: '订单确认', exact: true }).click();
    await assertSelected(drawer, '订单确认');
    await drawer.locator('[data-ai-action="sales-order.review.save"]').waitFor();
    assert.ok(await drawer.locator('input[required], textarea[required], [aria-required="true"]').count() > 0, 'business applicants still complete confirmation requirements');
    await drawer.getByRole('button', { name: '保存', exact: true }).click();
    await drawer.locator('[data-ai-status="sales-order.validation-summary"]').waitFor();
    assert.equal(handlerBlank.writes.length, 1, 'an incomplete confirmation cannot write');
    assert.deepEqual(handlerBlank.forbidden, []); assert.deepEqual(handlerBlank.failures, []);
    reports.push({ roles: ['handler'], blankCreate: true, ownApplicationConfirmable: true, confirmationStillRequired: true, creationEndpoint: applicationPath });
  } finally { await handlerBlank.context.close(); }

  for (const roles of [['handler'], ['sales', 'handler'], ['manager'], ['sales', 'admin']]) {
    const test = await scenario(roles, { seed: savedApplication });
    try {
      const application = await openNew(test, '订单申请');
      await assertSharedFields(application);
      await assertOptional(application);
      await closeDraft(test, application);
      assert.deepEqual(test.writes, [], 'opening and cancelling the application entry must not save a review');
      await test.page.getByRole('row', { name: `打开订单 ${test.record.name} 详情`, exact: true }).click();
      const drawer = drawerFor(test.page); await assertSelected(drawer, '订单确认');
      assert.equal(await drawer.getByRole('textbox', { name: '发货日期', exact: true }).inputValue(), '收到通知后发货，日期待定。');
      await drawer.getByRole('tab', { name: '订单申请', exact: true }).click();
      await drawer.getByText('申请阶段设备，规格待完善', { exact: true }).waitFor();
      await assertSharedFields(drawer);
      await assertApplicationViewActions(drawer);
      await drawer.getByRole('tab', { name: '订单确认', exact: true }).click();
      await assertSelected(drawer, '订单确认');
      await drawer.locator('[data-ai-action="sales-order.review.save"]').waitFor();
      assert.deepEqual(await assertSharedFields(drawer), applicationFields);
      assert.equal(await drawer.getByRole('radiogroup', { name: '是否绑定商机', exact: true }).getAttribute('aria-required'), 'true');
      assert.ok(await drawer.locator('input[required], textarea[required], [aria-required="true"]').count() > 0);
      if (roles.length === 1 && roles[0] === 'handler') await formScreenshots(test.page, drawer, 'review-form');
      await drawer.getByRole('button', { name: '保存', exact: true }).click();
      const summary = drawer.locator('[data-ai-status="sales-order.validation-summary"]'); await summary.waitFor();
      assert.match(await summary.innerText(), /规格型号/, 'review must require the specification omitted from the application');
      await screenshot(test.page, `review-${roles.join('-')}-1440`);
      assert.equal(test.writes.length, 0); assert.deepEqual(test.failures, []);
      reports.push({ roles, entries: ['订单申请'], selectedStage: '订单确认', applicationDataVisible: true, reviewRequirementsPreserved: true });
    } finally { await test.context.close(); }
  }
  for (const roles of [['finance'], ['sales']]) {
    const test = await scenario(roles, { seed: savedApplication });
    try {
      if (roles[0] === 'finance') { await assertCreateEntries(test); await screenshot(test.page, 'list-no-applicant-role-1440'); }
      const url = new URL(base); url.searchParams.set('orders-open', test.record.id); url.searchParams.set('orders-detail-view', 'contract'); url.hash = '/orders';
      await test.page.goto(url.toString());
      const drawer = drawerFor(test.page); await assertSelected(drawer, '订单确认');
      for (const label of ['编辑', '锁定']) assert.equal(await drawer.getByRole('button', { name: label, exact: true }).count(), 0);
      await drawer.getByRole('tab', { name: '合同录入', exact: true }).click();
      for (const label of ['编辑', '选择附件']) assert.equal(await drawer.getByRole('button', { name: label, exact: true }).count(), 0);
      assert.deepEqual(test.writes, []); assert.deepEqual(test.failures, []);
      reports.push({ roles, deepLinkCannotGrantReviewPermission: true });
    } finally { await test.context.close(); }
  }
  const reviewed = await scenario(['sales'], { seed: { ...savedApplication, name: '商务审核后更新的项目', contractLocked: true }, canEditApplication: false });
  try {
    await reviewed.page.getByRole('row', { name: '打开订单 商务审核后更新的项目 详情', exact: true }).click();
    const drawer = drawerFor(reviewed.page); await drawer.getByRole('tab', { name: '订单申请', exact: true }).click();
    await assertSelected(drawer, '订单申请');
    await drawer.getByText('商务审核后更新的项目', { exact: true }).first().waitFor();
    await assertApplicationViewActions(drawer);
    assert.deepEqual(reviewed.writes, []); reports.push({ reviewedApplicationReadOnly: true, latestOrderDataVisible: true });
  } finally { await reviewed.context.close(); }
  const customer = await scenario(['sales'], { seed: {
    ...savedApplication,
    customerId: 'LEGACY-APPLICATION-CUSTOMER', customerName: '申请原终端客户',
    customerBusinessInfo: { name: '申请原终端客户', taxNumber: 'OLD-CUSTOMER-TAX' },
    customerProvince: '原省份', customerCity: '原城市',
    contractDetails: { ...savedApplication.contractDetails, projectInfo: { ...savedApplication.contractDetails.projectInfo, customerId: 'LEGACY-APPLICATION-CUSTOMER', customerName: '申请原终端客户' } },
  } });
  try {
    const drawer = await openNew(customer, '订单申请');
    await drawer.getByRole('combobox', { name: '终端用户', exact: true }).click();
    await customer.page.getByRole('option', { name: new RegExp(SMOKE_CUSTOMER.name) }).click();
    const selectedTerminalName = await drawer.getByRole('combobox', { name: '终端用户', exact: true }).inputValue();
    await saveAndWait(customer, drawer, 'POST');
    const selected = customer.writes.at(-1).payload;
    assert.equal(selected.customerId, SMOKE_CUSTOMER.id);
    assert.equal(selected.customerName, selectedTerminalName);
    assert.equal(selected.contractDetails.projectInfo.customerId, selected.customerId);
    assert.equal(selected.contractDetails.projectInfo.customerName, selected.customerName);
    assert.deepEqual(selected.customerBusinessInfo, {}, 'a new application must not inherit an unrelated order customer snapshot');
    assert.equal(selected.customerProvince, ''); assert.equal(selected.customerCity, '');
    await assertApplicationViewActions(drawer);
    await drawer.getByRole('button', { name: '关闭订单详情', exact: true }).click();
    await openNew(customer, '订单申请');
    await drawer.getByRole('combobox', { name: '终端用户', exact: true }).click();
    await customer.page.getByRole('option', { name: new RegExp(SMOKE_CUSTOMER.name) }).click();
    await drawer.getByRole('button', { name: '清除终端用户', exact: true }).click();
    await saveAndWait(customer, drawer, 'POST');
    const cleared = customer.writes.at(-1).payload;
    for (const key of ['customerId', 'customerName']) {
      assert.equal(cleared[key], '', `clearing the terminal customer must clear top-level ${key}`);
      assert.equal(cleared.contractDetails.projectInfo[key], '');
    }
    assert.deepEqual(cleared.customerBusinessInfo, {});
    assert.equal(cleared.customerProvince, ''); assert.equal(cleared.customerCity, '');
    assert.deepEqual(customer.failures, []); assert.deepEqual(customer.forbidden, []);
    reports.push({ selectedTerminalCustomerMatchesPayload: true, clearedTerminalCustomerMatchesPayload: true, unrelatedCustomerSnapshotNotInherited: true });
  } finally { await customer.context.close(); }
  const cleared = await scenario(['sales']);
  let clearedRecord;
  try {
    const opportunity = { ...clone(smokeData.crmProject), id: 'APPLICATION-IMPORT-TEST', name: '可清空产品的申请', ourAmount: 240 };
    let imports = 0;
    await cleared.page.route(/\/api\/production-order-new\/crm-parity\/opportunities(?:[/?]|$)/, route => {
      const path = new URL(route.request().url()).pathname;
      if (path.endsWith('/solution-products')) { imports += 1; return json(route, { products: [smokeData.crmSolutionProduct] }); }
      return json(route, path.endsWith('/opportunities') ? { items: [opportunity] } : { item: opportunity });
    });
    const drawer = await openNew(cleared, '订单申请');
    assert.equal(await drawer.locator('[data-ai-action="contract-products.solution.open"]').count(), 0, 'an application without a selected opportunity has no solution action');
    await drawer.getByRole('radio', { name: '是', exact: true }).check();
    await drawer.getByRole('combobox', { name: '绑定商机', exact: true }).click();
    await cleared.page.getByRole('option', { name: new RegExp(opportunity.name) }).click();
    await drawer.getByRole('textbox', { name: '第 1 行产品名称', exact: true }).waitFor();
    await drawer.locator('[data-ai-action="contract-products.solution.open"]').waitFor();
    assert.equal(cleared.writes.length, 0, 'selecting an opportunity exposes navigation without saving the application');
    assert.ok(imports > 0, 'the fixture must import an actual opportunity solution product before clearing');
    const importedRequests = imports;
    await drawer.getByTitle('删除产品', { exact: true }).click();
    await drawer.getByText('暂无合同产品', { exact: true }).waitFor();
    for (const label of ['包装要求', '运输要求']) await drawer.getByRole('textbox', { name: label, exact: true }).fill('');
    await saveAndWait(cleared, drawer, 'POST');
    await drawer.locator('[data-ai-action="contract-products.solution.open"]').waitFor();
    assert.equal(cleared.writes[0].payload.bindOpportunity, true);
    assert.deepEqual(cleared.writes[0].payload.productLines, []);
    assert.equal(cleared.writes[0].payload.contractDetails.delivery.packageRequirement, '');
    assert.equal(cleared.writes[0].payload.contractDetails.delivery.transportRequirement, '');
    await drawer.getByRole('button', { name: '关闭订单详情', exact: true }).click();
    await cleared.page.getByRole('row', { name: `打开订单 ${cleared.record.name} 详情`, exact: true }).click();
    await drawer.getByText('暂无合同产品', { exact: true }).waitFor();
    await drawer.getByRole('tab', { name: '订单申请', exact: true }).click();
    await assertApplicationViewActions(drawer);
    await drawer.getByText('暂无合同产品', { exact: true }).waitFor();
    assert.equal(imports, importedRequests, 'reopening a saved application must not import a deliberately removed source product again');
    clearedRecord = clone(cleared.record);
    assert.deepEqual(cleared.failures, []);
    reports.push({ opportunityImported: true, lastProductRemovable: true, savedEmptyProductsNotReimported: true, clearedFulfillmentTextRetained: true });
  } finally { await cleared.context.close(); }
  const clearedReview = await scenario(['handler'], { seed: clearedRecord });
  try {
    await clearedReview.page.getByRole('row', { name: `打开订单 ${clearedReview.record.name} 详情`, exact: true }).click();
    const drawer = drawerFor(clearedReview.page);
    await drawer.locator('[data-ai-action="sales-order.review.save"]').waitFor();
    for (const label of ['包装要求', '运输要求']) assert.equal(await drawer.getByRole('textbox', { name: label, exact: true }).inputValue(), '');
    await drawer.getByRole('button', { name: '保存', exact: true }).click();
    const summary = drawer.locator('[data-ai-status="sales-order.validation-summary"]'); await summary.waitFor();
    assert.match(await summary.innerText(), /合同产品/, 'review must require products cleared in the application');
    assert.deepEqual(clearedReview.writes, []);
    assert.deepEqual(clearedReview.failures, []);
    reports.push({ clearedApplicationProductsRequiredOnReview: true });
  } finally { await clearedReview.context.close(); }
  const oldApi = await scenario(['sales'], { capability: false });
  try {
    const drawer = await openNew(oldApi, '订单申请');
    await drawer.locator('[data-field="name"] input').fill('旧接口不能丢失的申请');
    const save = drawer.getByRole('button', { name: '保存', exact: true }); if (await save.isEnabled()) await save.click();
    await drawer.getByRole('alert').filter({ hasText: /申请/ }).waitFor();
    assert.equal(await drawer.locator('[data-field="name"] input').inputValue(), '旧接口不能丢失的申请');
    assert.deepEqual(oldApi.writes, [], 'old API must not receive a lossy application payload');
    assert.deepEqual(oldApi.failures, []);
    reports.push({ oldApiGuard: true, draftPreserved: true });
  } finally { await oldApi.context.close(); }
  const oldHandlerApi = await scenario(['handler'], { backendCanApply: false });
  try {
    const drawer = await openNew(oldHandlerApi, '订单申请');
    await drawer.locator('[data-field="name"] input').fill('旧后端待支持的商务申请');
    await drawer.getByRole('alert').filter({ hasText: '当前账号暂不能提交订单申请，请刷新权限后重试。' }).waitFor();
    assert.equal(await drawer.getByRole('button', { name: '保存', exact: true }).isDisabled(), true, 'backend denial must disable application saving even with the full-draft capability');
    assert.equal(await drawer.locator('[data-field="name"] input').inputValue(), '旧后端待支持的商务申请');
    assert.deepEqual(oldHandlerApi.writes, []); assert.deepEqual(oldHandlerApi.failures, []);
    await screenshot(oldHandlerApi.page, 'handler-old-backend-draft-1440');
    reports.push({ handlerBackendCanApplyFalse: true, saveDisabled: true, draftPreserved: true, writes: 0 });
  } finally { await oldHandlerApi.context.close(); }
  for (const [contractNo, state] of [['', 'current'], ['HT-COMPLETE', 'completed']]) {
    const test = await scenario(['finance'], { seed: { contractNo, contractType: '标准合同', contractAttachment: [{ id: 'stamped-contract', name: '双方盖章合同.pdf' }] } });
    try {
      await test.page.getByRole('row', { name: `打开订单 ${test.record.name} 详情`, exact: true }).click();
      const step = drawerFor(test.page).getByRole('tab', { name: '合同录入', exact: true });
      await step.waitFor();
      assert.equal(await step.getAttribute('data-workflow-state'), state, 'later contract completion still requires number, type and attachment');
      assert.deepEqual(test.writes, []); assert.deepEqual(test.failures, []);
    } finally { await test.context.close(); }
  }
  reports.push({ laterContractCompletionPreserved: true });
  if (screenshots) await writeFile(`${screenshots}/application-verification.json`, `${JSON.stringify({ ok: true, reports, previewTransportWarnings }, null, 2)}\n`);
  console.log(JSON.stringify({ ok: true, reports, previewTransportWarnings }));
  }
} finally { await browser.close(); }
