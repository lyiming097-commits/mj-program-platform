import assert from 'node:assert/strict';
import { mkdir } from 'node:fs/promises';
import { chromium } from 'playwright';
import { installPlatformApiMocks } from './browser-test-helpers.mjs';
import { installProductionOrderMocks, smokeData } from './production-order-smoke-mocks.mjs';

const base = process.env.BROWSER_BASE_URL || 'http://127.0.0.1:4197/production-order-new/';
const artifacts = process.env.ARTIFACT_DIR || '/tmp/mj-order-single-create-20261116';
await mkdir(artifacts, { recursive: true });
const browser = await chromium.launch({ headless: true, executablePath: process.env.CHROMIUM_PATH || undefined });
const opportunity = { id: 'OPP-EXECUTION', name: '并行履约验收商机', customerId: 'C-1', customerName: '验收学校', stage: '方案渗透', status: '进行中', owner: '验收用户', ourAmount: 100, totalAmount: 100, probability: 90 };
const order = {
  id: 'afc39141-a824-4ba8-810e-216a09634d65', orderNumber: 'DD-ACCEPTANCE-001', name: opportunity.name,
  opportunityId: opportunity.id, opportunityName: opportunity.name, customerId: 'C-1', customerName: opportunity.customerName,
  companyEntityId: smokeData.crmCompanyEntityA.id, companyBusinessInfo: smokeData.crmCompanyEntityA, sellerName: smokeData.crmCompanyEntityA.companyName,
  contractNo: '', contractRegisterMode: true, orderLifecycle: 'preorder', productionStatus: 'pending', canEdit: true,
  contractAmount: 100, totalProductQuantity: 2, shippedProductQuantity: 0, shipmentCount: 0,
  invoiceCompletedAmount: 0, invoicePendingAmount: 0, paymentCompletedAmount: 40, expenseCompletedAmount: 0,
  updatedAt: 'order-revision-1', contractDetails: { productLines: [{ id: 'LINE-1', productName: '验收设备', specModel: 'A', unit: '台', quantity: 2, unitPrice: 50, salePrice: 50, taxRate: 13 }], delivery: { address: '测试路1号' } }, splitProductLines: [],
};
let linked = false, readOnly = false, missing = false, conflict = false, revision = 1, workflowRevision = '';
let hideOrder = false;
const writes = [], problems = [], forbidden = [], history = [];
const contracts = [{ id: 'contract-1', contractNo: 'HT-001', name: '设备主合同', amount: '100.00', status: 'signed', signingDate: '2026-11-16', contractType: 'sales', partyA: '验收学校', partyB: '供应商', orderEffect: 'base', adjustmentAmount: '0', opportunityId: opportunity.id, orderId: '', updatedAt: 'contract-revision-1', attachments: [] }];
const visible = row => ({ ...row, canEdit: !readOnly });
const lifecycleLabels = { preorder: '预订单', confirmed: '正式订单', completed: '已结单', cancelled: '已取消' };
const stage = () => linked ? (order.orderLifecycle === 'confirmed' ? 'formal_order' : order.orderLifecycle) : '';
const orderLink = () => ({ id: order.id, name: order.name, orderNumber: order.orderNumber, lifecycle: order.orderLifecycle, lifecycleLabel: lifecycleLabels[order.orderLifecycle] });
const workflow = () => ({ stage: stage(), orderCentric: true, orderLinked: linked, order: linked && !hideOrder ? orderLink() : null, canManage: !readOnly, updatedAt: workflowRevision, history: [] });
const overlay = () => ({ ...opportunity, localOrderLinked: linked, localContractCount: contracts.length, localWorkflowStage: stage() });
const execution = () => ({ ...orderLink(), opportunityId: opportunity.id, opportunityName: opportunity.name, productionStatus: order.productionStatus, updatedAt: order.updatedAt, contractRegisterMode: true, canManage: !readOnly, contracts: contracts.filter(row => row.orderId === order.id).map(visible), contractCount: contracts.filter(row => row.orderId === order.id).length, completionBlockers: ['存在未发货产品', '开票尚未结清', '收款尚未结清'], history, business: Object.fromEntries(['contractAmount', 'totalProductQuantity', 'shippedProductQuantity', 'shipmentCount', 'invoiceCompletedAmount', 'invoicePendingAmount', 'paymentCompletedAmount', 'expenseCompletedAmount'].map(key => [key, order[key]])) });
let page;
try {
  page = await browser.newPage({ viewport: { width: 1440, height: 900 } });
  page.setDefaultTimeout(12000);
  page.on('pageerror', error => problems.push(error.message));
  page.on('request', request => { if (/maijie-mall|mall-amounts|solution-products|\/projects/.test(request.url())) forbidden.push(request.url()); });
  await page.route(url => url.pathname.startsWith('/api/'), route => route.fulfill({ status: 501, contentType: 'application/json', body: '{"error":"未声明的测试接口"}' }));
  await installProductionOrderMocks(page); await installPlatformApiMocks(page);
  const send = (route, body, status = 200) => route.fulfill({ status, contentType: 'application/json', body: JSON.stringify(body) });
  await page.route(/\/api\/production-order-new\/crm-parity\/opportunities(?:\/|\?|$)/, route => send(route, new URL(route.request().url()).pathname.endsWith(opportunity.id) ? { item: overlay() } : { items: [overlay()] }));
  await page.route('**/api/production-order-new/opportunity-workflows/*', route => {
    if (missing) return send(route, { error: 'Not found' }, 404);
    if (route.request().method() === 'GET') return send(route, { item: workflow() });
    const data = route.request().postDataJSON(); writes.push(data);
    if (conflict) { conflict = false; return send(route, { error: '商机进度已更新，请重新读取后核对' }, 409); }
    assert.ok(['create_order', 'bind_order'].includes(data.action));
    linked = true; workflowRevision = `workflow-${++revision}`; contracts[0].orderId = order.id;
    return send(route, { item: workflow() });
  });
  await page.route(/\/api\/production-order-new\/contract-register(?:\/|\?|$)/, route => {
    const request = route.request(), path = new URL(request.url()).pathname, method = request.method();
    if (path.includes('/by-opportunity/')) return send(route, { items: contracts.map(visible), bindingCount: contracts.length, canCreate: !readOnly });
    if (path.endsWith('/orders')) return send(route, { items: [{ value: order.id, label: `${order.orderNumber} · ${order.name}`, opportunityId: '' }] });
    if (path.endsWith('/opportunities')) {
      const query = new URL(request.url()).searchParams.get('q') || '';
      return send(route, { items: query === '无匹配' ? [] : [{ value: opportunity.id, label: opportunity.name, description: opportunity.customerName, searchText: opportunity.customerName }] });
    }
    if (path.endsWith('/contract-register')) {
      if (method === 'GET') return send(route, { items: contracts.filter(row => !row.orderId).map(visible), total: contracts.length, page: 1, canCreate: !readOnly });
      const data = request.postDataJSON(); writes.push(data);
      assert.equal(data.orderId, order.id); assert.equal(data.opportunityId, opportunity.id);
      const row = { ...data, id: `contract-${++revision}`, updatedAt: `contract-${revision}`, orderNumber: order.orderNumber, orderLabel: `${order.orderNumber} · ${order.name}`, attachments: [] };
      contracts.push(row); return send(route, { item: visible(row) });
    }
    const id = path.split('/')[4], row = contracts.find(row => row.id === id);
    assert.ok(row, `Unknown contract ${path}`);
    if (method === 'PUT') { Object.assign(row, request.postDataJSON(), { updatedAt: `contract-${++revision}` }); }
    return send(route, { item: visible(row) });
  });
  await page.route(/\/api\/production-order-new\/crm-parity\/contracts(?:\/|\?|$)/, route => {
    const detail = new URL(route.request().url()).pathname.endsWith(order.id);
    if (route.request().method() === 'PUT') {
      const data = route.request().postDataJSON(); writes.push(data);
      assert.equal(data.updatedAt, order.updatedAt);
      Object.assign(order, data, { updatedAt: `order-${++revision}` });
    }
    return send(route, detail ? { item: order } : { items: linked ? [order] : [], total: linked ? 1 : 0, page: 1, pageSize: 20, totalPages: 1 });
  });
  await page.route('**/api/production-order-new/sales-orders/*/execution', route => {
    if (missing) return send(route, { error: 'Not found' }, 404);
    if (route.request().method() === 'GET') return send(route, { item: execution() });
    const data = route.request().postDataJSON(); writes.push(data);
    if (conflict) { conflict = false; return send(route, { error: '订单已更新，请刷新后核对；当前输入仍保留' }, 409); }
    assert.equal(data.updatedAt, order.updatedAt);
    if (data.action === 'confirm') order.orderLifecycle = 'confirmed';
    if (data.action === 'production') order.productionStatus = data.productionStatus;
    order.updatedAt = `order-${++revision}`;
    history.unshift({ action: data.action, actorName: '验收用户', createdAt: '2026-11-16T03:00:00Z', after: {} });
    return send(route, { item: execution() });
  });
  const panel = () => page.getByRole('region', { name: '关联订单', exact: true });
  const chooser = () => page.getByRole('dialog').filter({ has: page.locator('#order-from-opportunity-title') });
  const drawer = page.getByRole('dialog').filter({ has: page.locator('#order-drawer-title') });
  await page.goto(`${base}#/orders`);
  await page.getByRole('heading', { name: '订单列表', exact: true }).waitFor();
  assert.equal(await page.getByRole('complementary').getByRole('button', { name: '商机下单', exact: true }).count(), 0);
  assert.equal(await page.getByRole('button', { name: '从商机创建', exact: true }).count(), 0);
  const createOrder = page.getByRole('button', { name: '新增订单', exact: true });
  assert.equal(await createOrder.count(), 1);
  await createOrder.click();
  const bindingChoice = drawer.getByRole('radiogroup', { name: '是否绑定商机', exact: true });
  await bindingChoice.waitFor();
  await bindingChoice.getByRole('radio', { name: '否', exact: true }).check();
  await drawer.getByRole('button', { name: '关闭订单详情', exact: true }).click();
  const discardNewOrder = page.getByRole('dialog', { name: '是否放弃修改', exact: true });
  await discardNewOrder.getByRole('button', { name: '继续编辑', exact: true }).click();
  assert.equal(await bindingChoice.getByRole('radio', { name: '否', exact: true }).isChecked(), true);
  await drawer.getByRole('button', { name: '关闭订单详情', exact: true }).click();
  await discardNewOrder.getByRole('button', { name: '确认放弃', exact: true }).click();
  await drawer.waitFor({ state: 'hidden' });
  assert.equal(writes.length, 0, '打开新增订单不提交业务数据');
  await page.screenshot({ path: `${artifacts}/single-create-order-list-1440x900.png` });
  await page.goto(`${base}#/opportunities`);
  const opportunityEntry = page.getByRole('button', { name: `创建订单：${opportunity.name}`, exact: true });
  await opportunityEntry.click();
  await panel().getByRole('button', { name: '创建订单', exact: true }).waitFor();
  await page.keyboard.press('Escape');
  await chooser().waitFor({ state: 'hidden' });
  await page.waitForFunction(name => document.activeElement?.getAttribute('aria-label') === name, `创建订单：${opportunity.name}`);
  await opportunityEntry.click();
  const convertButton = panel().getByRole('button', { name: '创建订单', exact: true });
  await convertButton.waitFor();
  await page.screenshot({ path: `${artifacts}/opportunity-create-order-1440x900.png` });
  conflict = true; await convertButton.click();
  await panel().getByRole('alert').filter({ hasText: '商机进度已更新' }).waitFor();
  assert.equal(writes.length, 1); assert.equal(linked, false);
  await chooser().getByText(opportunity.name, { exact: true }).waitFor();
  await panel().getByRole('button', { name: '重新读取', exact: true }).click();
  await convertButton.click();
  await drawer.getByRole('heading', { name: new RegExp(order.orderNumber) }).first().waitFor();
  assert.equal(writes.length, 2);
  assert.match(page.url(), new RegExp(`orders-open=${order.id}`));
  await drawer.getByRole('button', { name: '关闭订单详情', exact: true }).click();
  await page.screenshot({ path: `${artifacts}/merged-order-list-1440x900.png` });
  await page.goto(`${base}#/opportunities`);
  await page.getByRole('button', { name: `查看订单：${opportunity.name}`, exact: true }).click();
  await drawer.getByRole('heading', { name: new RegExp(order.orderNumber) }).first().waitFor();
  assert.equal(writes.length, 2, '查看已下单商机不得再次转单');
  await page.reload();
  const executionPanel = () => drawer.getByRole('region', { name: '订单履约与合同', exact: true });
  await executionPanel().getByRole('heading', { name: new RegExp(order.orderNumber) }).waitFor();
  assert.match(page.url(), /orders-detail-view=agreements/);
  assert.equal(await drawer.locator('.contract-workflow__line').count(), 0);
  assert.equal(await drawer.locator('.contract-workflow__node').filter({ hasText: /^\d+$/ }).count(), 0);
  // The existing receipt is visible while production/shipment/invoice are all pending.
  await executionPanel().getByText('¥40.00', { exact: true }).waitFor();
  conflict = true;
  await executionPanel().getByRole('button', { name: '确认正式订单', exact: true }).click();
  let confirmation = page.getByRole('alertdialog', { name: '确认正式订单', exact: true });
  await confirmation.getByRole('button', { name: '确认', exact: true }).click();
  await confirmation.getByText('订单已更新', { exact: false }).waitFor();
  assert.equal(order.orderLifecycle, 'preorder');
  await confirmation.getByRole('button', { name: '取消', exact: true }).click();
  await executionPanel().getByRole('button', { name: '重新读取', exact: true }).click();
  await executionPanel().getByRole('button', { name: '确认正式订单', exact: true }).click();
  await confirmation.getByRole('button', { name: '确认', exact: true }).click();
  await confirmation.waitFor({ state: 'hidden' });
  await executionPanel().getByRole('heading', { name: /正式订单/ }).waitFor();
  assert.equal(await executionPanel().getByRole('button', { name: '结单', exact: true }).isDisabled(), true);
  await executionPanel().getByRole('button', { name: '新增合同登记', exact: true }).click();
  const contractDrawer = page.getByRole('dialog').filter({ has: page.locator('#contract-register-title') });
  await contractDrawer.getByText(order.orderNumber, { exact: false }).waitFor();
  await contractDrawer.getByLabel('合同名称', { exact: false }).fill('不增加金额的补充协议');
  const effect = contractDrawer.getByRole('combobox', { name: '订单金额归属', exact: true });
  await effect.click(); await page.getByRole('option', { name: '金额变更协议（仅计入增减额）', exact: true }).click();
  await contractDrawer.getByLabel('订单金额增减（元）', { exact: false }).fill('-10');
  assert.equal(await contractDrawer.getByLabel('订单金额增减（元）', { exact: false }).getAttribute('min'), '-99999999999999.99');
  await effect.click(); await page.getByRole('option', { name: '其他补充协议（不增加金额）', exact: true }).click();
  assert.equal(await contractDrawer.getByLabel('订单金额增减（元）', { exact: false }).count(), 0);
  await contractDrawer.getByRole('button', { name: '取消', exact: true }).click();
  let discard = page.getByRole('alertdialog', { name: '是否放弃修改', exact: true });
  await discard.getByRole('button', { name: '继续编辑', exact: true }).click();
  assert.equal(await contractDrawer.getByLabel('合同名称', { exact: false }).inputValue(), '不增加金额的补充协议');
  await contractDrawer.getByLabel('甲方', { exact: false }).fill('验收学校');
  await contractDrawer.getByLabel('乙方', { exact: false }).fill('供应商');
  await contractDrawer.getByLabel('合同金额（元）', { exact: false }).fill('100');
  await contractDrawer.getByRole('tab', { name: '合同附件', exact: true }).click();
  await contractDrawer.getByLabel('合同编号', { exact: false }).fill('HT-REFERENCE');
  await contractDrawer.getByRole('button', { name: '保存合同', exact: true }).click();
  await contractDrawer.getByRole('button', { name: '编辑合同', exact: true }).waitFor();
  await contractDrawer.getByRole('button', { name: '关闭', exact: true }).click();
  await page.waitForFunction(() => document.activeElement?.textContent === '新增合同登记');
  assert.equal(contracts.at(-1).orderId, order.id);
  const tabs = drawer.getByRole('tablist', { name: '订单业务入口', exact: true });
  await tabs.getByRole('tab', { name: '生产', exact: true }).click();
  const production = executionPanel().getByRole('combobox', { name: '生产进度', exact: true });
  await production.click(); await page.getByRole('option', { name: '生产中', exact: true }).click();
  assert.equal(await drawer.getByRole('button', { name: '关闭订单详情', exact: true }).isDisabled(), true);
  await executionPanel().getByRole('button', { name: '保存生产进度', exact: true }).click();
  await executionPanel().getByText('已保存', { exact: true }).waitFor();
  assert.equal(order.paymentCompletedAmount, 40); assert.equal(order.invoiceCompletedAmount, 0); assert.equal(order.shipmentCount, 0);
  await page.screenshot({ path: `${artifacts}/parallel-execution-1440x900.png` });
  await tabs.getByRole('tab', { name: '订单信息', exact: true }).click();
  await drawer.getByRole('button', { name: '编辑订单资料', exact: true }).click();
  await drawer.getByRole('textbox', { name: '订单名称', exact: true }).fill('未保存订单名称');
  await drawer.getByRole('button', { name: '取消', exact: true }).click();
  await discard.getByRole('button', { name: '继续编辑', exact: true }).click();
  assert.equal(await drawer.getByRole('textbox', { name: '订单名称', exact: true }).inputValue(), '未保存订单名称');
  await drawer.getByRole('button', { name: '取消', exact: true }).click();
  await discard.getByRole('button', { name: '确认放弃', exact: true }).click();
  assert.equal(order.name, opportunity.name);
  await drawer.getByRole('button', { name: '编辑订单资料', exact: true }).click();
  await drawer.getByRole('spinbutton', { name: '第1行含税单价', exact: true }).fill('75');
  const productPicker = drawer.getByRole('combobox', { name: '选择订单产品', exact: true });
  await productPicker.click(); await productPicker.fill('自动化产品');
  await page.getByRole('option', { name: /自动化产品/ }).click();
  await drawer.getByRole('button', { name: '添加产品', exact: true }).click();
  assert.equal(await drawer.getByRole('spinbutton', { name: '第2行含税单价', exact: true }).inputValue(), '120');
  await drawer.getByRole('textbox', { name: '订单收货信息', exact: true }).fill('测试路2号');
  await drawer.getByRole('button', { name: '保存订单资料', exact: true }).click();
  await drawer.getByText('订单资料已保存', { exact: true }).waitFor();
  assert.equal(order.contractAmount, 100); assert.equal(order.contractDetails.productLines[0].salePrice, 75); assert.equal(order.contractDetails.productLines[0].unitPrice, 75);
  await page.reload(); await drawer.getByRole('heading', { name: '订单信息', exact: true }).waitFor();
  await drawer.getByRole('button', { name: '关闭订单详情', exact: true }).click();
  await page.goto(`${base}#/opportunity-followup`);
  await page.waitForFunction(() => window.location.hash === '#/orders');
  await page.getByRole('heading', { name: '订单列表', exact: true }).waitFor();
  // Binding an existing order uses the same chooser and opens that order.
  linked = false;
  await page.goto(`${base}#/opportunities`);
  await opportunityEntry.click();
  const existingOrder = panel().getByRole('combobox', { name: '关联已有订单', exact: true });
  await existingOrder.click();
  await page.getByRole('option', { name: new RegExp(order.orderNumber) }).click();
  await panel().getByRole('button', { name: '关联已有订单', exact: true }).click();
  await drawer.getByRole('heading', { name: new RegExp(order.orderNumber) }).first().waitFor();
  assert.equal(writes.at(-1).action, 'bind_order');
  assert.equal(writes.at(-1).orderId, order.id);
  hideOrder = true;
  await page.goto(`${base}#/opportunities`);
  await page.getByRole('button', { name: `查看订单：${opportunity.name}`, exact: true }).click();
  await panel().getByText('已生成主订单，当前账号无权查看订单详情。', { exact: true }).waitFor();
  assert.equal(await panel().getByRole('button', { name: '创建订单', exact: true }).count(), 0);
  hideOrder = false;
  await chooser().getByRole('button', { name: '关闭', exact: true }).click();
  readOnly = true; linked = false;
  await page.reload();
  await page.getByRole('button', { name: `创建订单：${opportunity.name}`, exact: true }).click();
  await panel().getByText('尚未生成订单，由销售、商务或管理者确认成单。', { exact: true }).waitFor();
  assert.equal(await panel().getByRole('button', { name: '创建订单', exact: true }).count(), 0);
  missing = true;
  await panel().getByRole('button', { name: '刷新进度', exact: true }).click();
  await panel().getByRole('alert').filter({ hasText: '暂不可用' }).waitFor();
  assert.equal(await panel().getByRole('button', { name: '创建订单', exact: true }).count(), 0);
  linked = true; missing = false;
  readOnly = true;
  await page.goto(`${base}?orders-open=${order.id}&orders-detail-view=agreements#/orders`);
  await executionPanel().getByRole('heading', { name: new RegExp(order.orderNumber) }).waitFor();
  assert.equal(await executionPanel().getByRole('button', { name: '新增合同登记', exact: true }).count(), 0);
  missing = true;
  await page.reload(); await executionPanel().getByRole('alert').filter({ hasText: '订单履约功能尚未发布' }).waitFor();
  assert.equal(await executionPanel().getByRole('button', { name: '确认正式订单', exact: true }).count(), 0);
  assert.deepEqual(problems, []); assert.deepEqual(forbidden, []);
  console.log(`订单列表单一新增入口、商机入口关闭焦点、创建和绑定直达订单、已下单直达/无权查看、旧链接、订单合同/并行履约、409及草稿保护均通过。截图：${artifacts}`);
} catch (error) {
  if (page) { await page.screenshot({ path: `${artifacts}/failure.png` }); console.error({ alerts: await page.getByRole('alert').allTextContents(), problems }); }
  throw error;
} finally { await browser.close(); }
