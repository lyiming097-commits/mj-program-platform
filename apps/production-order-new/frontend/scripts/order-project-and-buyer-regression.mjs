import assert from 'node:assert/strict';
import { readFile, mkdir } from 'node:fs/promises';
import { chromium } from 'playwright';
import { installPlatformApiMocks, TEST_PLATFORM_SESSION } from './browser-test-helpers.mjs';
import { installProductionOrderMocks, smokeData, SMOKE_CUSTOMER, SMOKE_PRODUCT } from './production-order-smoke-mocks.mjs';

const base = process.env.BROWSER_BASE_URL || 'http://127.0.0.1:4182/production-order-new/';
const root = '/api/production-order-new/crm-parity';
const departments = [{ deptId: 'sales', name: '销售组' }];
const artifacts = new URL('../../../../.codex-artifacts/order-final-project/', import.meta.url);
await mkdir(artifacts, { recursive: true });
const browser = await chromium.launch({ executablePath: process.env.CHROMIUM_PATH, headless: true });
const dealer = { id: 'PARTY-DEALER', name: '独立经销商', fullName: '独立经销商有限公司', owner: '经销商销售', taxNumber: 'DEALER-TAX', bankName: '经销商银行', bankAccount: 'DEALER-ACCOUNT', categoryLevel1: '经销商' };
const source = {
  ...smokeData.crmProject, id: 'FINAL-PROJECT', name: '合同阶段完整资料',
  dealerCustomerId: dealer.id, dealerCustomerName: dealer.fullName,
  ourAmount: 10000, totalAmount: 50000, projectTime: '2026-11',
  ownerUserId: TEST_PLATFORM_SESSION.userId, owner: TEST_PLATFORM_SESSION.name,
  businessUserId: 'alternate-smoke-user', businessUserName: '另一位验收用户',
  solutionOwnerUserId: TEST_PLATFORM_SESSION.userId, solutionOwnerName: TEST_PLATFORM_SESSION.name,
  participants: [TEST_PLATFORM_SESSION.name], participantUserIds: [TEST_PLATFORM_SESSION.userId],
  contractSigningDate: '2026-11-17',
  companyEntityId: String(smokeData.crmCompanyEntityA.id),
  companyBusinessInfo: { fullName: smokeData.crmCompanyEntityA.companyName },
  contractDetails: {
    buyerType: '终端用户', buyerSourceId: SMOKE_CUSTOMER.id, buyerName: SMOKE_CUSTOMER.fullName,
    buyerBusinessInfo: { fullName: SMOKE_CUSTOMER.fullName }, sellerBusinessInfo: { fullName: smokeData.crmCompanyEntityA.companyName },
    productLines: [{ id: 'FINAL-LINE', productId: SMOKE_PRODUCT.productId, productName: '合同阶段产品', specModel: 'FINAL-01', unit: '台', salePrice: 120, quantity: 2, taxRate: 13 }],
    payment: { mode: 'manual', manualTerm: '安装验收后支付余款' },
    delivery: { standardLeadDays: 20, address: '测试地址和收货人', leadTimeText: '付款后20天' },
    attachments: [{ id: 'foreign-crm-file', name: '不应当作为本地附件.pdf' }],
  },
};
async function json(route, body, status = 200) { await route.fulfill({ status, contentType: 'application/json', body: JSON.stringify(body) }); }
async function scenario({ missingBuyerName = false, bindSource = true, manyCustomers = false } = {}) {
  const project = structuredClone(source);
  if (missingBuyerName) project.contractDetails.buyerBusinessInfo = { fullName: '', taxNumber: 'LEGACY-TAX' };
  const context = await browser.newContext({ viewport: { width: 1440, height: 900 } });
  const page = await context.newPage();
  page.setDefaultTimeout(12000);
  const problems = [], writes = [], crmWrites = [];
  let partyReadFailure = false, partyReadGate = null, businessSaveGate = null, businessSaveFailure = false;
  const businessWrites = [], searchRequests = [];
  let searchFailure = false;
  let partyCustomer = { ...SMOKE_CUSTOMER }, dealerCustomer = { ...dealer };
  let customerCanEdit = true;
  let saved = null, createdCustomer = null, permission = true, readFailure = false, saveGate = null, supported = true;
  await page.route(url => url.pathname.startsWith('/api/'), route => json(route, { error: 'Unmocked endpoint' }, 501));
  await page.route('https://**/*', route => route.abort());
  await installProductionOrderMocks(page, { includeWorkspace: false });
  await installPlatformApiMocks(page);
  await page.route(url => url.pathname.startsWith('/crm/'), async route => {
    const path = new URL(route.request().url()).pathname.slice('/crm/'.length) || 'index.html';
    const file = new URL(`../../../crm/frontend/dist/${path}`, import.meta.url);
    const body = await readFile(file);
    await route.fulfill({ body, contentType: path.endsWith('.js') ? 'text/javascript' : path.endsWith('.css') ? 'text/css' : 'text/html' });
  });
  await page.route(/\/api\/production-order-new\/crm-parity\/opportunities(?:[/?]|$)/, async route => {
    const path = new URL(route.request().url()).pathname;
    return json(route, path.endsWith('/solution-products') ? { products: [] } : path === `${root}/opportunities` ? { items: [project] } : { item: project });
  });
  await page.route(/\/api\/production-order-new\/crm-parity\/contracts(?:[/?]|$)/, async route => {
    const path = new URL(route.request().url()).pathname;
    if (route.request().method() === 'GET') return json(route, path === `${root}/contracts`
      ? { items: saved ? [saved] : [], total: saved ? 1 : 0, capabilities: { manualContractAmount: true, orderProjectInfo: supported } } : { item: saved });
    const payload = route.request().postDataJSON(); writes.push(payload);
    saved = { ...payload, id: 'FINAL-ORDER', name: payload.projectName, canEdit: true, contractLocked: false, updatedAt: '2026-11-17T12:00:00Z' };
    return json(route, { item: saved }, 201);
  });
  await page.route(url => [`${root}/customers`, `${root}/dealers`].includes(url.pathname), route => {
    const url = new URL(route.request().url());
    const q = url.searchParams.get('q') || '';
    const resource = url.pathname.split('/').at(-1);
    searchRequests.push({ resource, q });
    if (searchFailure) return json(route, { error: '客户查询暂时失败' }, 503);
    const extras = manyCustomers ? Array.from({ length: 24 }, (_, index) => ({ id: `LIST-${index}`, name: `列表客户${index + 1}`, fullName: `列表客户${index + 1}名称很长的客户有限公司`, owner: '销售人员' })) : [];
    const candidates = resource === 'dealers' ? [dealer] : [SMOKE_CUSTOMER, dealer, ...extras];
    const items = candidates.filter(row => `${row.fullName} ${row.name} ${row.owner || ''}`.includes(q));
    return json(route, { items, total: items.length });
  });
  await page.route(url => url.pathname === `${root}/customers/${dealer.id}`, async route => {
    if (route.request().method() === 'POST') {
      const payload = route.request().postDataJSON(); businessWrites.push(payload);
      if (businessSaveGate) await businessSaveGate;
      if (businessSaveFailure) return json(route, { error: '模拟工商信息保存失败' }, 503);
      dealerCustomer = { ...dealerCustomer, ...payload };
    }
    return json(route, { item: { ...dealerCustomer, canEdit: customerCanEdit } });
  });
  await page.route(url => url.pathname === `${root}/customers/${SMOKE_CUSTOMER.id}`, async route => {
    if (route.request().method() === 'POST') {
      const payload = route.request().postDataJSON(); businessWrites.push(payload);
      if (businessSaveGate) await businessSaveGate;
      if (businessSaveFailure) return json(route, { error: '模拟工商信息保存失败' }, 503);
      partyCustomer = { ...partyCustomer, ...payload };
      return json(route, { item: { ...partyCustomer, canEdit: customerCanEdit } });
    }
    if (partyReadGate) await partyReadGate;
    return partyReadFailure ? json(route, { error: '模拟工商信息读取失败' }, 503) : json(route, { item: { ...partyCustomer, canEdit: customerCanEdit } });
  });
  await page.route(/\/api\/production-order-new\/crm-parity\/customers\/CREATED-BUYER/, route => readFailure
    ? json(route, { error: '模拟回填读取失败' }, 503) : json(route, { item: createdCustomer }));
  await page.route(/\/api\/crm\//, async route => {
    const path = new URL(route.request().url()).pathname;
    if (path === '/api/crm/permissions/current') return json(route, { canAccessCrm: permission, canManageCrm: permission, permission: permission ? 'admin' : 'none', crmDepartments: departments, enabledCrmDepartments: departments });
    if (path === '/api/crm/directory/employees') return json(route, { items: [{ userId: TEST_PLATFORM_SESSION.userId, name: TEST_PLATFORM_SESSION.name, status: '在职', accountStatus: '启用', departments }], crmEditableOwnerNames: [TEST_PLATFORM_SESSION.name], crmDepartments: departments, enabledCrmDepartments: departments });
    if (path === '/api/crm/customer-categories') return json(route, { items: [{ id: 'school', name: '学校', children: [{ id: 'college', name: '本科院校' }] }, { id: 'dealer', name: '经销商', children: [{ id: 'integrator', name: '系统集成商' }] }] });
    if (path === '/api/crm/regions') return json(route, { revision: '1', items: [{ name: '浙江省', code: '330000', cities: [{ name: '杭州市', code: '330100', districts: [] }] }] });
    if (route.request().method() === 'POST' && path === '/api/crm/customers') {
      const payload = route.request().postDataJSON(); crmWrites.push(payload);
      if (saveGate) await saveGate;
      createdCustomer = { ...payload, id: 'CREATED-BUYER', fullName: payload.name, businessInfo: { name: payload.name }, canEdit: true };
      return json(route, { item: createdCustomer }, 201);
    }
    if (route.request().method() === 'GET') return json(route, { items: [], total: 0, revision: '1', filterOptions: {} });
    return json(route, { error: `Unmocked CRM write: ${path}` }, 501);
  });
  page.on('pageerror', err => problems.push(err.message));
  await page.goto(`${base}#/orders`, { waitUntil: 'load' });
  await page.getByRole('button', { name: '新增订单', exact: true }).click();
  const drawer = page.locator('aside[aria-labelledby="order-drawer-title"]');
  if (bindSource) {
    await drawer.getByRole('radiogroup', { name: '是否绑定商机', exact: true }).getByRole('radio', { name: '是', exact: true }).check();
    await drawer.getByRole('combobox', { name: '绑定商机', exact: true }).click();
    await page.getByRole('option', { name: new RegExp(source.name) }).click();
    await drawer.getByRole('textbox', { name: '合同金额', exact: true }).waitFor();
    await page.waitForFunction(() => document.querySelector('[aria-label="合同金额"]')?.value === '10000.00');
  } else {
    await drawer.getByRole('radiogroup', { name: '是否绑定商机', exact: true }).getByRole('radio', { name: '否', exact: true }).check();
  }
  return { context, page, drawer, writes, crmWrites, problems, businessWrites, searchRequests, failSearch: value => searchFailure = value,
    failPartyRead: value => partyReadFailure = value, setPartyReadGate: value => partyReadGate = value,
    setBusinessSaveGate: value => businessSaveGate = value, failBusinessSave: value => businessSaveFailure = value,
    setCustomerCanEdit: value => customerCanEdit = value, setPermission: value => permission = value, failRead: value => readFailure = value,
    setSaveGate: value => saveGate = value, setSupported: value => supported = value };
}
async function signal(check) {
  for (let i = 0; i < 120; i++) { if (check()) return; await new Promise(resolve => setTimeout(resolve, 50)); }
  assert.ok(check(), 'expected request was not received');
}
try {
  const searchCase = await scenario({ bindSource: false, manyCustomers: true });
  try {
    const { page, drawer, searchRequests } = searchCase;
    const group = drawer.getByRole('group', { name: '相关单位', exact: true });
    const terminal = group.getByRole('combobox', { name: '终端用户', exact: true });
    const distributor = group.getByRole('combobox', { name: '经销商用户', exact: true });
    await terminal.click();
    await page.getByRole('option', { name: new RegExp(SMOKE_CUSTOMER.fullName) }).waitFor();
    assert.equal(await page.getByRole('option', { name: new RegExp(dealer.fullName) }).count(), 0);
    const menu = page.locator('.platform-picker-menu:visible');
    const add = menu.getByRole('button', { name: '新增客户', exact: true });
    const layout = await page.getByRole('option', { name: new RegExp(SMOKE_CUSTOMER.fullName) }).evaluate(row => {
      const name = row.querySelector('.party-customer-name'), owner = row.querySelector('.party-customer-owner');
      const n = name.getBoundingClientRect(), o = owner.getBoundingClientRect();
      return { nameSize: getComputedStyle(name).fontSize, ownerSize: getComputedStyle(owner).fontSize,
        nameRight: n.right, ownerLeft: o.left, centerOffset: Math.abs(n.y + n.height / 2 - o.y - o.height / 2), rowHeight: row.clientHeight };
    });
    assert.equal(layout.nameSize, '14px');
    assert.ok(parseFloat(layout.ownerSize) < 12 && layout.nameRight < layout.ownerLeft && layout.centerOffset < 2 && layout.rowHeight < 40, JSON.stringify(layout));
    const before = await add.boundingBox();
    await menu.locator('.platform-picker-body').evaluate(el => { el.scrollTop = el.scrollHeight; });
    assert.ok(await menu.locator('.platform-picker-body').evaluate(el => el.scrollTop > 0));
    const after = await add.boundingBox();
    assert.ok(Math.abs(before.y - after.y) < 1, 'add action remains fixed while candidates scroll');
    await terminal.press('Home');
    await page.screenshot({ path: new URL('customer-dropdown-footer.png', artifacts).pathname });
    await terminal.press('Tab');
    assert.equal(await add.evaluate(el => el === document.activeElement), true);
    await add.press('Shift+Tab');
    assert.equal(await terminal.evaluate(el => el === document.activeElement), true);
    await terminal.fill('自动化');
    await signal(() => searchRequests.some(row => row.resource === 'customers' && row.q === '自动化'));
    await page.getByRole('option', { name: new RegExp(SMOKE_CUSTOMER.fullName) }).click();
    assert.equal(await terminal.inputValue(), SMOKE_CUSTOMER.fullName);
    await distributor.click();
    await page.getByRole('option', { name: new RegExp(dealer.fullName) }).waitFor();
    await distributor.fill('独立');
    await signal(() => searchRequests.some(row => row.resource === 'dealers' && row.q === '独立'));
    await page.getByRole('option', { name: new RegExp(dealer.fullName) }).waitFor();
    await distributor.press('ArrowDown');
    await distributor.press('Enter');
    assert.equal(await distributor.inputValue(), dealer.fullName);
    // Search failure must show retry, and escaping must preserve the selection.
    searchCase.failSearch(true);
    await terminal.click();
    const alert = page.getByRole('alert').filter({ hasText: '客户查询暂时失败' });
    await alert.waitFor();
    searchCase.failSearch(false);
    await alert.getByRole('button', { name: '重试', exact: true }).click();
    await page.getByRole('option', { name: new RegExp(SMOKE_CUSTOMER.fullName) }).waitFor();
    await terminal.fill('没有这个单位');
    await page.getByText('暂无匹配选项', { exact: true }).waitFor();
    assert.equal(await add.isVisible(), true, 'creation remains available with no matches');
    await terminal.press('Escape');
    assert.equal(await terminal.inputValue(), SMOKE_CUSTOMER.fullName);
    assert.equal(await distributor.inputValue(), dealer.fullName);
    await group.getByRole('region', { name: '终端用户工商信息', exact: true }).getByText(SMOKE_CUSTOMER.taxNumber, { exact: true }).waitFor();
    await group.getByRole('region', { name: '经销商用户工商信息', exact: true }).getByText(dealer.taxNumber, { exact: true }).waitFor();
    await group.locator('[data-field="projectInfo.dealerCustomerId"]').getByRole('button', { name: /清除/ }).click();
    assert.equal(await distributor.inputValue(), '');
    assert.equal(await group.getByRole('button', { name: '编辑经销商用户工商信息', exact: true }).isDisabled(), true);
    assert.equal(await group.getByRole('region', { name: '经销商用户工商信息', exact: true }).getByText(dealer.taxNumber, { exact: true }).count(), 0);
    await distributor.click();
    await page.getByRole('option', { name: new RegExp(dealer.fullName) }).click();
    await group.scrollIntoViewIfNeeded();
    await page.screenshot({ path: new URL('related-parties-search.png', artifacts).pathname });
    assert.equal(searchRequests.some(row => row.q.includes('[object Object]')), false);
    assert.equal(searchCase.writes.length, 0);
    assert.deepEqual(searchCase.problems, []);
    console.log('blank order: terminal/dealer remote keywords, selection, empty, retry, clear: passed');
  } finally { await searchCase.context.close(); }
  const signingCase = await scenario({ manyCustomers: true });
  try {
    const { page, drawer, searchRequests } = signingCase;
    const group = drawer.getByRole('group', { name: '相关单位', exact: true });
    const signing = group.getByRole('combobox', { name: '签订单位', exact: true });
    const terminal = group.getByRole('combobox', { name: '终端用户', exact: true });
    const distributor = group.getByRole('combobox', { name: '经销商用户', exact: true });
    const terminalBefore = await terminal.inputValue(), dealerBefore = await distributor.inputValue();
    const height = async input => input.evaluate(el => el.closest('[data-platform-picker-frame]').getBoundingClientRect().height);
    assert.equal(await height(signing), await height(terminal));
    assert.equal(await height(signing), await height(distributor));
    assert.equal(await group.getByRole('button', { name: '新增签订单位', exact: true }).count(), 0);
    await signing.click();
    const menu = page.locator('.platform-picker-menu:visible');
    await page.getByRole('option', { name: new RegExp(SMOKE_CUSTOMER.fullName) }).waitFor();
    await page.getByRole('option', { name: new RegExp(dealer.fullName) }).waitFor();
    const item = page.getByRole('option', { name: new RegExp(dealer.fullName) });
    assert.equal(await item.evaluate(el => {
      const n = el.querySelector('.party-customer-name'), o = el.querySelector('.party-customer-owner');
      const a = n.getBoundingClientRect(), b = o.getBoundingClientRect();
      return getComputedStyle(n).fontSize === '14px' && a.right < b.left && Math.abs(a.y + a.height / 2 - b.y - b.height / 2) < 2;
    }), true);
    const add = menu.getByRole('button', { name: '新增客户', exact: true });
    const before = await add.boundingBox();
    await menu.locator('.platform-picker-body').evaluate(el => { el.scrollTop = el.scrollHeight; });
    assert.ok(await menu.locator('.platform-picker-body').evaluate(el => el.scrollTop > 0));
    assert.ok(Math.abs(before.y - (await add.boundingBox()).y) < 1);
    await signing.press('Home');
    await page.screenshot({ path: new URL('signing-customer-dropdown.png', artifacts).pathname });
    await signing.fill(dealer.owner);
    await signal(() => searchRequests.some(row => row.q === dealer.owner));
    await item.waitFor();
    await signing.press('Home');
    await signing.press('Enter');
    await page.waitForFunction(name => document.querySelector('[aria-label="签订单位"]')?.value === name, dealer.fullName);
    await group.getByRole('region', { name: '签订单位工商信息', exact: true }).getByText(dealer.taxNumber, { exact: true }).waitFor();
    await group.getByRole('button', { name: '清除签订单位', exact: true }).click();
    assert.equal(await signing.inputValue(), '');
    assert.equal(await group.getByRole('region', { name: '签订单位工商信息', exact: true }).getByText(dealer.taxNumber, { exact: true }).count(), 0);
    signingCase.failSearch(true);
    await signing.click();
    const alert = page.getByRole('alert').filter({ hasText: '客户查询暂时失败' });
    await alert.waitFor();
    signingCase.failSearch(false);
    await alert.getByRole('button', { name: '重试', exact: true }).click();
    await page.getByRole('option', { name: new RegExp(SMOKE_CUSTOMER.fullName) }).waitFor();
    await signing.fill('没有这个签订单位');
    await page.getByText('暂无匹配选项', { exact: true }).waitFor();
    assert.equal(await add.isVisible(), true);
    await signing.press('Tab');
    assert.equal(await add.evaluate(el => el === document.activeElement), true);
    await add.press('Escape');
    assert.equal(await signing.getAttribute('aria-expanded'), 'false');
    await signing.click();
    await signing.fill('自动化');
    await page.getByRole('option', { name: new RegExp(SMOKE_CUSTOMER.fullName) }).click();
    await page.waitForFunction(name => document.querySelector('[aria-label="签订单位"]')?.value === name, SMOKE_CUSTOMER.fullName);
    assert.equal(await terminal.inputValue(), terminalBefore);
    assert.equal(await distributor.inputValue(), dealerBefore);
    assert.equal(signingCase.writes.length, 0);
    assert.deepEqual(signingCase.problems, []);
    await page.screenshot({ path: new URL('signing-customer-selected.png', artifacts).pathname });
    console.log('signing picker matches terminal/dealer: layout, fixed creation, search, clear, retry, keyboard and independent values: passed');
  } finally { await signingCase.context.close(); }
  for (const target of ['terminal', 'dealer', 'wrong-dealer']) {
    const created = await scenario();
    try {
      const { page, drawer } = created;
      const label = target === 'terminal' ? '终端用户' : '经销商用户';
      const picker = drawer.getByRole('combobox', { name: label, exact: true });
      const other = drawer.getByRole('combobox', { name: target === 'terminal' ? '经销商用户' : '终端用户', exact: true });
      const previous = await picker.inputValue(), otherPrevious = await other.inputValue();
      const buyerPrevious = await drawer.locator('[data-field="buyerName"]').textContent();
      await picker.click();
      await page.getByRole('button', { name: '新增客户', exact: true }).waitFor();
      await picker.press('Tab');
      await page.keyboard.press('Enter');
      const iframe = page.locator(`iframe[title="新增${label}：CRM 客户详情"]`);
      const form = page.frameLocator(`iframe[title="新增${label}：CRM 客户详情"]`);
      await form.getByRole('heading', { name: '新增客户', exact: true }).waitFor();
      await form.getByRole('combobox', { name: '客户类型', exact: true }).click();
      await form.getByRole('option', { name: '自拟客户', exact: true }).click();
      const name = `新增${label}测试${target}`;
      await form.getByRole('textbox', { name: '客户名称', exact: true }).fill(name);
      await form.getByRole('button', { name: target === 'dealer' ? '经销商' : '学校', exact: true }).click();
      await form.getByRole('button', { name: target === 'dealer' ? '系统集成商' : '本科院校', exact: true }).click();
      await form.getByRole('button', { name: '省份', exact: true }).click();
      await form.getByRole('option', { name: '浙江省', exact: true }).click();
      await form.getByRole('button', { name: '城市', exact: true }).click();
      await form.getByRole('option', { name: '杭州市', exact: true }).click();
      await form.getByRole('button', { name: '保存', exact: true }).click();
      await iframe.waitFor({ state: 'detached' });
      await page.waitForFunction(label => document.activeElement?.getAttribute('aria-label') === label, label);
      assert.equal(await picker.getAttribute('aria-expanded'), 'false');
      assert.equal(await picker.inputValue(), target === 'wrong-dealer' ? previous : name);
      assert.equal(await other.inputValue(), otherPrevious);
      assert.equal(await drawer.locator('[data-field="buyerName"]').textContent(), buyerPrevious);
      assert.equal(created.crmWrites.length, 1);
      assert.equal(created.writes.length, 0);
      if (target === 'wrong-dealer') await drawer.getByRole('alert').filter({ hasText: '不是经销商' }).waitFor();
      else await drawer.getByRole('region', { name: `${label}工商信息`, exact: true }).getByText(name, { exact: true }).waitFor();
      assert.deepEqual(created.problems, []);
    } finally { await created.context.close(); }
  }
  console.log('fixed customer footer: keyboard create, target-specific autofill, focus return and category guard: passed');
  const s = await scenario();
  try {
    const { page, drawer } = s;
    for (const key of ['purchaseNeed', 'classroomCount', 'canParticipate', 'cannotParticipate']) {
      assert.equal(await drawer.locator(`[data-field="projectInfo.${key}"]`).count(), 0);
    }
    assert.equal(await drawer.getByRole('textbox', { name: '合同金额', exact: true }).inputValue(), '10000.00');
    assert.equal(await drawer.locator('[data-field="contractSigningDate"]').count(), 0);
    assert.equal(await drawer.locator('[data-field="projectInfo.totalAmount"]').count(), 0);
    assert.equal(await drawer.getByRole('textbox', { name: '收货地址和收货人信息', exact: true }).inputValue(), source.contractDetails.delivery.address);
    // Basic information uses one contract amount. Historical integration/date snapshots
    // stay accepted by normalizeProjectInfo, but are no longer editable or
    // rendered in the order drawer.
    for (const key of ['integrationWorkTypes', 'integrationEngineeringArea', 'integrationWiringClassrooms', 'integrationEquipmentClassrooms', 'integrationFurnitureClassrooms', 'expectedCompletionStartDate', 'expectedCompletionEndDate', 'deadlineMustFinish']) {
      assert.equal(await drawer.locator(`[data-field="projectInfo.${key}"]`).count(), 0);
    }
    await drawer.getByRole('radio', { name: '产品销售', exact: true }).check();
    assert.equal(await drawer.getByRole('radio', { name: '产品销售', exact: true }).isChecked(), true);
    await drawer.getByRole('radio', { name: '项目销售', exact: true }).check();
    assert.equal(await drawer.getByRole('radio', { name: '项目销售', exact: true }).isChecked(), true);
    assert.equal(await drawer.getByRole('combobox', { name: '项目销售内容', exact: true }).count(), 0);
    await drawer.getByRole('textbox', { name: '合同金额', exact: true }).fill('60000.50');
    await drawer.locator('[data-field="projectInfo.orderType"]').scrollIntoViewIfNeeded();
    await page.screenshot({ path: new URL('project-fields.png', artifacts).pathname });
    s.setSupported(false);
    await drawer.getByRole('button', { name: '保存', exact: true }).click();
    await drawer.getByText(/订单项目资料功能尚未发布/).waitFor();
    assert.equal(s.writes.length, 0);
    s.setSupported(true);
    await drawer.getByRole('button', { name: '保存', exact: true }).click();
    await signal(() => s.writes.length === 1);
    const payload = s.writes[0];
    assert.equal(payload.contractDetails.projectInfo.purchaseNeed, source.purchaseNeed);
    assert.equal(payload.contractDetails.projectInfo.totalAmount, '50000');
    assert.equal(payload.contractDetails.projectInfo.deadlineMustFinish, null);
    assert.deepEqual(payload.contractDetails.projectInfo.integrationWorkTypes, []);
    for (const key of ['integrationEngineeringArea', 'integrationWiringClassrooms', 'integrationEquipmentClassrooms', 'integrationFurnitureClassrooms', 'expectedCompletionStartDate', 'expectedCompletionEndDate']) {
      assert.equal(payload.contractDetails.projectInfo[key], '');
    }
    assert.deepEqual(payload.contractAttachment, []);
    assert.equal(payload.contractAmount, 60000.5);
    assert.equal(payload.contractDetails.payment.manualTerm, source.contractDetails.payment.manualTerm);
    await drawer.getByRole('textbox', { name: '合同金额', exact: true }).waitFor({ state: 'detached' });
    await page.reload();
    await page.getByRole('row', { name: `打开订单 ${source.name} 详情`, exact: true }).press('Enter');
    await drawer.locator('[data-field="contractAmount"]').getByText('¥60,000.50', { exact: true }).waitFor();
    for (const key of ['purchaseNeed', 'classroomCount', 'canParticipate', 'cannotParticipate']) {
      assert.equal(await drawer.locator(`[data-field="projectInfo.${key}"]`).count(), 0);
    }
    const readonlyInfo = drawer.getByRole('region', { name: '签订单位工商信息', exact: true });
    await readonlyInfo.getByText(SMOKE_CUSTOMER.fullName, { exact: true }).waitFor();
    assert.equal(await readonlyInfo.getByRole('textbox').count(), 0);
    assert.equal(await readonlyInfo.getByRole('button').count(), 0);
    assert.deepEqual(s.problems, []);
    console.log('project source, required fields, API capability, save/reload: passed');
  } finally { await s.context.close(); }

  const parties = await scenario();
  try {
    const { page, drawer } = parties;
    const group = drawer.getByRole('group', { name: '相关单位', exact: true });
    assert.equal(await group.getByRole('combobox').count(), 5);
    assert.equal(await drawer.getByRole('group', { name: '基础资料', exact: true }).getByRole('combobox', { name: '终端用户', exact: true }).count(), 0);
    await group.scrollIntoViewIfNeeded();
    await page.screenshot({ path: new URL('related-parties.png', artifacts).pathname });
    const terminalField = group.locator('[data-field="projectInfo.customerId"]');
    const terminal = terminalField.getByRole('combobox', { name: '终端用户', exact: true });
    const terminalInfo = group.getByRole('region', { name: '终端用户工商信息', exact: true });
    const dealerInfo = group.getByRole('region', { name: '经销商用户工商信息', exact: true });
    await terminalInfo.getByText(SMOKE_CUSTOMER.taxNumber, { exact: true }).waitFor();
    await dealerInfo.getByText(dealer.taxNumber, { exact: true }).waitFor();
    // Clearing while a read is pending must not restore stale customer information.
    await terminalField.getByRole('button', { name: /清除/ }).click();
    let releaseRead;
    parties.setPartyReadGate(new Promise(resolve => { releaseRead = resolve; }));
    await terminal.click();
    await page.getByRole('option', { name: new RegExp(SMOKE_CUSTOMER.fullName) }).click();
    await terminalInfo.getByRole('status').waitFor();
    await terminalField.getByRole('button', { name: /清除/ }).click();
    releaseRead(); parties.setPartyReadGate(null);
    assert.equal(await terminal.inputValue(), '');
    assert.equal(await terminalInfo.getByText(SMOKE_CUSTOMER.taxNumber, { exact: true }).count(), 0);
    await dealerInfo.getByText(dealer.taxNumber, { exact: true }).waitFor();
    parties.failPartyRead(true);
    await terminal.click();
    await page.getByRole('option', { name: new RegExp(SMOKE_CUSTOMER.fullName) }).click();
    await terminalInfo.getByRole('alert').waitFor();
    assert.equal(await terminalInfo.getByRole('button', { name: '编辑终端用户工商信息', exact: true }).isDisabled(), true);
    parties.failPartyRead(false);
    await terminalInfo.getByRole('button', { name: '重试', exact: true }).click();
    await terminalInfo.getByText(SMOKE_CUSTOMER.taxNumber, { exact: true }).waitFor();
    const companyInfo = group.getByRole('region', { name: '我方公司工商信息', exact: true });
    await companyInfo.getByText(smokeData.crmCompanyEntityA.companyName, { exact: true }).waitFor();
    assert.equal(await companyInfo.getByRole('textbox').count(), 0);
    const buyerInfo = group.getByRole('region', { name: '签订单位工商信息', exact: true });
    for (const card of [terminalInfo, dealerInfo, buyerInfo]) {
      assert.deepEqual(await card.locator('dt').allTextContents().then(items => items.map(text => text.replace('*', '').trim())), ['全称', '税号']);
    }
    for (const title of ['开户行', '账号']) await companyInfo.getByText(title, { exact: true }).waitFor();
    const editInfo = buyerInfo.getByRole('button', { name: '编辑签订单位工商信息', exact: true });
    await group.scrollIntoViewIfNeeded();
    await page.screenshot({ path: new URL('business-info.png', artifacts).pathname });
    await editInfo.click();
    const dialog = page.getByRole('dialog', { name: '编辑签订单位工商信息', exact: true });
    assert.equal(await drawer.getAttribute('inert'), '');
    // A drag onto the backdrop must not close the editor; a full click does.
    const box = await dialog.boundingBox();
    await page.mouse.move(box.x + 20, box.y + 20); await page.mouse.down();
    await page.mouse.move(10, 10); await page.mouse.up();
    assert.equal(await dialog.isVisible(), true);
    await page.mouse.click(10, 10);
    await dialog.waitFor({ state: 'detached' });
    await page.waitForFunction(() => document.activeElement?.getAttribute('aria-label') === '编辑签订单位工商信息');
    await editInfo.click();
    const lastButton = dialog.getByRole('button', { name: '保存工商信息', exact: true });
    await lastButton.focus();
    await page.keyboard.press('Tab');
    assert.equal(await dialog.getByRole('button', { name: '关闭', exact: true }).evaluate(el => el === document.activeElement), true);
    const taxNumber = dialog.getByRole('textbox', { name: '签订单位工商信息税号', exact: true });
    assert.equal(await dialog.getByRole('textbox').count(), 2);
    await taxNumber.fill('UPDATED-TAX');
    await dialog.press('Escape');
    const confirm = page.getByRole('alertdialog', { name: '是否放弃修改', exact: true });
    await confirm.waitFor();
    await confirm.getByRole('button', { name: '继续编辑', exact: true }).click();
    assert.equal(await taxNumber.inputValue(), 'UPDATED-TAX');
    await page.evaluate(() => { location.hash = '#/shipping'; });
    const navigation = page.getByRole('alertdialog', { name: '是否离开当前操作', exact: true });
    await navigation.waitFor();
    assert.equal(await page.getByRole('dialog', { name: '编辑签订单位工商信息', exact: true, includeHidden: true }).getAttribute('inert'), '');
    await navigation.getByRole('button', { name: '继续编辑', exact: true }).click();
    assert.equal(await taxNumber.inputValue(), 'UPDATED-TAX');
    let releaseSave;
    parties.setBusinessSaveGate(new Promise(resolve => { releaseSave = resolve; }));
    parties.failBusinessSave(true);
    await dialog.getByRole('button', { name: '保存工商信息', exact: true }).click();
    await signal(() => parties.businessWrites.length === 1);
    assert.equal(await dialog.getByRole('button', { name: '处理中，请稍候', exact: true }).isDisabled(), true);
    await dialog.press('Escape');
    assert.equal(await dialog.isVisible(), true);
    releaseSave(); parties.setBusinessSaveGate(null);
    await dialog.getByRole('alert').waitFor();
    assert.equal(await taxNumber.inputValue(), 'UPDATED-TAX');
    parties.failBusinessSave(false);
    await dialog.getByRole('button', { name: '保存工商信息', exact: true }).click();
    await dialog.waitFor({ state: 'detached' });
    await buyerInfo.getByText('UPDATED-TAX', { exact: true }).waitFor();
    await terminalInfo.getByText('UPDATED-TAX', { exact: true }).waitFor();
    assert.equal(parties.businessWrites.at(-1).businessInfoOnly, true);
    assert.equal(await terminal.inputValue(), SMOKE_CUSTOMER.fullName);
    await editInfo.click();
    await taxNumber.fill('DISCARD-TAX');
    await dialog.getByRole('button', { name: '取消', exact: true }).click();
    await confirm.getByRole('button', { name: '确认放弃', exact: true }).click();
    await dialog.waitFor({ state: 'detached' });
    await buyerInfo.getByText('UPDATED-TAX', { exact: true }).waitFor();
    // Each CRM customer can be edited here; matching cards refresh together.
    for (const [label, id, card, expected] of [
      ['终端用户', SMOKE_CUSTOMER.id, terminalInfo, { ...SMOKE_CUSTOMER, ...parties.businessWrites.at(-1) }],
      ['经销商用户', dealer.id, dealerInfo, dealer],
    ]) {
      await card.getByRole('button', { name: `编辑${label}工商信息`, exact: true }).click();
      const editor = page.getByRole('dialog', { name: `编辑${label}工商信息`, exact: true });
      assert.equal(await editor.getByRole('textbox').count(), 2);
      for (const [key, title] of [['fullName', '全称'], ['taxNumber', '税号']]) {
        assert.equal(await editor.getByRole('textbox', { name: `${label}工商信息${title}`, exact: true }).inputValue(), expected[key]);
      }
      const fullName = editor.getByRole('textbox', { name: `${label}工商信息全称`, exact: true });
      await fullName.fill('');
      const before = parties.businessWrites.length;
      await editor.getByRole('button', { name: '保存工商信息', exact: true }).click();
      await editor.getByRole('alert').waitFor();
      assert.equal(await fullName.getAttribute('aria-invalid'), 'true');
      assert.equal(parties.businessWrites.length, before);
      const changed = { fullName: `${expected.fullName}更新`, taxNumber: `${label}-TAX` };
      for (const [key, title] of [['fullName', '全称'], ['taxNumber', '税号']]) {
        await editor.getByRole('textbox', { name: `${label}工商信息${title}`, exact: true }).fill(changed[key]);
      }
      await editor.getByRole('button', { name: '保存工商信息', exact: true }).click();
      await editor.waitFor({ state: 'detached' });
      const written = parties.businessWrites.at(-1);
      assert.equal(written.id, id);
      assert.equal(written.businessInfoOnly, true);
      for (const [key, value] of Object.entries(changed)) {
        assert.equal(written[key], value);
        await card.getByText(value, { exact: true }).waitFor();
      }
      if (label === '终端用户') {
        await buyerInfo.getByText(changed.taxNumber, { exact: true }).waitFor();
        await dealerInfo.getByText(dealer.taxNumber, { exact: true }).waitFor();
      } else {
        await buyerInfo.getByText('终端用户-TAX', { exact: true }).waitFor();
      }
    }
    // A permission change while editing is checked again before any write.
    await terminalInfo.getByRole('button', { name: '编辑终端用户工商信息', exact: true }).click();
    const denied = page.getByRole('dialog', { name: '编辑终端用户工商信息', exact: true });
    await denied.getByRole('textbox', { name: '终端用户工商信息税号', exact: true }).fill('NO-PERMISSION');
    parties.setCustomerCanEdit(false);
    const beforeDenied = parties.businessWrites.length;
    await denied.getByRole('button', { name: '保存工商信息', exact: true }).click();
    await denied.getByRole('alert').filter({ hasText: '无权编辑' }).waitFor();
    assert.equal(parties.businessWrites.length, beforeDenied);
    assert.equal(await denied.getByRole('textbox', { name: '终端用户工商信息税号', exact: true }).inputValue(), 'NO-PERMISSION');
    await denied.getByRole('button', { name: '取消', exact: true }).click();
    await confirm.getByRole('button', { name: '确认放弃', exact: true }).click();
    await terminalField.getByRole('button', { name: /清除/ }).click();
    await terminal.click();
    await page.getByRole('option', { name: new RegExp(SMOKE_CUSTOMER.fullName) }).click();
    await terminalInfo.getByText('终端用户-TAX', { exact: true }).waitFor();
    await page.waitForFunction(() => document.querySelector('[aria-label="编辑终端用户工商信息"]')?.disabled);
    for (const written of parties.businessWrites) {
      assert.equal(Object.hasOwn(written, 'bankName'), false, 'hidden banking fields must not be sent or cleared');
      assert.equal(Object.hasOwn(written, 'bankAccount'), false, 'hidden banking fields must not be sent or cleared');
    }
    assert.equal(parties.writes.length, 0);
    assert.deepEqual(parties.problems, []);
    console.log('four-party gray cards, automatic/stale reads, retry, buyer editor focus/backdrop, dirty/busy/save: passed');
  } finally { await parties.context.close(); }

  const requiredInfo = await scenario({ missingBuyerName: true });
  try {
    const { page, drawer } = requiredInfo;
    const seller = drawer.getByRole('region', { name: '我方公司工商信息' });
    const bank = seller.getByRole('combobox', { name: '开户行', exact: true });
    const company = drawer.getByRole('combobox', { name: '我方公司', exact: true });
    await company.click();
    await page.getByRole('option', { name: smokeData.crmCompanyEntityB.companyName, exact: true }).click();
    await seller.getByText(smokeData.crmCompanyEntityB.bankAccount, { exact: true }).waitFor();
    await bank.click();
    assert.equal(await page.getByRole('option', { name: /00000002/ }).count(), 0);
    await bank.press('Escape');
    await company.click();
    await page.getByRole('option', { name: smokeData.crmCompanyEntityA.companyName, exact: true }).click();
    await bank.click();
    await page.getByRole('option', { name: /自动化银行杭州分行.*00000002/ }).click();
    await seller.getByText('00000002', { exact: true }).waitFor();
    assert.equal(await seller.getByRole('textbox').count(), 0);
    await drawer.getByRole('button', { name: '保存', exact: true }).click();
    const dialog = page.getByRole('dialog', { name: '编辑签订单位工商信息', exact: true });
    const name = dialog.getByRole('textbox', { name: '签订单位工商信息全称', exact: true });
    await name.waitFor();
    await page.waitForFunction(() => document.activeElement?.getAttribute('aria-label') === '签订单位工商信息全称');
    assert.equal(await name.getAttribute('aria-invalid'), 'true');
    assert.equal(requiredInfo.writes.length, 0);
    await name.fill(SMOKE_CUSTOMER.fullName);
    await dialog.getByRole('button', { name: '保存工商信息', exact: true }).click();
    await dialog.waitFor({ state: 'detached' });
    await drawer.getByRole('region', { name: '签订单位工商信息', exact: true }).getByText(SMOKE_CUSTOMER.fullName, { exact: true }).waitFor();
    await drawer.getByRole('button', { name: '保存', exact: true }).click();
    await signal(() => requiredInfo.writes.length === 1);
    assert.equal(requiredInfo.writes[0].contractDetails.buyerBusinessInfo.fullName, SMOKE_CUSTOMER.fullName);
    assert.equal(requiredInfo.writes[0].contractDetails.buyerBusinessInfo.bankName, SMOKE_CUSTOMER.bankName);
    assert.equal(requiredInfo.writes[0].contractDetails.buyerBusinessInfo.bankAccount, SMOKE_CUSTOMER.bankAccount);
    assert.equal(requiredInfo.writes[0].companyBusinessInfo.bankAccount, '00000002');
    assert.equal(requiredInfo.writes[0].companyBusinessInfo.bankName, smokeData.crmCompanyEntityA.bankName);
    assert.deepEqual(requiredInfo.problems, []);
    console.log('missing business info opens popup, focuses required input, saves and clears validation: passed');
  } finally { await requiredInfo.context.close(); }

  const s2 = await scenario();
  try {
    const { page, drawer } = s2;
    const buyerPicker = drawer.getByRole('combobox', { name: '签订单位', exact: true });
    const openBuyerCreator = async () => {
      await buyerPicker.click();
      await page.getByRole('button', { name: '新增客户', exact: true }).click();
    };
    const frameLocator = page.frameLocator('iframe[title="新增签订单位：CRM 客户详情"]');
    await openBuyerCreator();
    await frameLocator.getByRole('heading', { name: '新增客户', exact: true }).waitFor();
    assert.equal(await drawer.getAttribute('inert'), '');
    await page.locator('iframe.is-ready[data-crm-layer]').waitFor({ state: 'visible' });
    await page.screenshot({ path: new URL('crm-buyer-creator.png', artifacts).pathname });
    const iframe = page.locator('iframe[title="新增签订单位：CRM 客户详情"]');
    const requestId = new URL(await iframe.getAttribute('src'), base).searchParams.get('requestId');
    await page.evaluate(requestId => window.postMessage({ type: 'crm-customer-create:created', requestId, customerId: 'FORGED' }, location.origin), requestId);
    assert.equal(s2.crmWrites.length, 0);
    await frameLocator.getByRole('combobox', { name: '客户类型', exact: true }).click();
    await frameLocator.getByRole('option', { name: '自拟客户', exact: true }).click();
    await frameLocator.getByRole('textbox', { name: '客户名称', exact: true }).fill('订单新增签订单位');
    await frameLocator.getByRole('button', { name: '关闭客户详情', exact: true }).click();
    await frameLocator.getByRole('button', { name: '继续编辑', exact: true }).click();
    assert.equal(await frameLocator.getByRole('textbox', { name: '客户名称', exact: true }).inputValue(), '订单新增签订单位');
    await page.evaluate(() => { location.hash = '#/shipping'; });
    await page.getByRole('alertdialog', { name: '是否离开当前操作', exact: true }).waitFor();
    assert.equal(await iframe.getAttribute('inert'), '');
    await page.getByRole('button', { name: '继续编辑', exact: true }).click();
    assert.equal(await frameLocator.getByRole('textbox', { name: '客户名称', exact: true }).inputValue(), '订单新增签订单位');
    await frameLocator.getByRole('button', { name: '学校', exact: true }).click();
    await frameLocator.getByRole('button', { name: '本科院校', exact: true }).click();
    await frameLocator.getByRole('button', { name: '省份', exact: true }).click();
    await frameLocator.getByRole('option', { name: '浙江省', exact: true }).click();
    await frameLocator.getByRole('button', { name: '城市', exact: true }).click();
    await frameLocator.getByRole('option', { name: '杭州市', exact: true }).click();
    s2.failRead(true);
    let release; s2.setSaveGate(new Promise(resolve => { release = resolve; }));
    await frameLocator.getByRole('button', { name: '保存', exact: true }).click();
    await signal(() => s2.crmWrites.length === 1);
    assert.equal(await frameLocator.getByRole('button', { name: '关闭客户详情', exact: true, includeHidden: true }).isDisabled(), true);
    release();
    await page.getByRole('button', { name: '重新带入签订单位', exact: true }).waitFor();
    s2.failRead(false);
    await page.getByRole('button', { name: '重新带入签订单位', exact: true }).click();
    await iframe.waitFor({ state: 'detached' });
    assert.equal(s2.crmWrites.length, 1, 'retry must not create another customer');
    assert.match(await drawer.locator('[data-field="buyerName"]').textContent(), /订单新增签订单位/);
    assert.equal(await drawer.getByRole('combobox', { name: '终端用户', exact: true }).inputValue(), source.customerName);
    s2.setPermission(false);
    await openBuyerCreator();
    await page.getByText('当前账号无权新增 CRM 客户', { exact: true }).waitFor();
    await page.getByRole('button', { name: '关闭新增签订单位', exact: true }).click();
    await iframe.waitFor({ state: 'detached' });
    s2.setPermission(true);
    await openBuyerCreator();
    await frameLocator.getByRole('heading', { name: '新增客户', exact: true }).waitFor();
    await frameLocator.getByRole('combobox', { name: '客户类型', exact: true }).click();
    await frameLocator.getByRole('option', { name: '自拟客户', exact: true }).click();
    await frameLocator.getByRole('textbox', { name: '客户名称', exact: true }).fill('放弃新增的客户');
    await frameLocator.getByRole('button', { name: '关闭客户详情', exact: true }).click();
    await frameLocator.getByRole('button', { name: '确认放弃', exact: true }).click();
    await iframe.waitFor({ state: 'detached' });
    assert.equal(s2.crmWrites.length, 1);
    assert.match(await drawer.locator('[data-field="buyerName"]').textContent(), /订单新增签订单位/);
    assert.deepEqual(s2.problems, []);
    console.log('actual CRM customer editor, dirty/busy, retry/autofill, permissions, terminal independence: passed');
  } finally { await s2.context.close(); }
} finally { await browser.close(); }
