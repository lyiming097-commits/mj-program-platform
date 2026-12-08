import assert from 'node:assert/strict';
import { createRequire } from 'node:module';
import { mkdir, writeFile } from 'node:fs/promises';
import { EXPENSE_CATEGORY_DEFINITIONS, INVOICE_TITLES } from '../src/data/expenseSeed.js';
import { AIR, ROAD_WATER, BRIDGE_TOLL } from '../src/utils/otherInvoiceTax.js';
import { RAIL_ELECTRONIC, RAIL_PAPER } from '../src/utils/railInvoiceTax.js';

const { chromium } = createRequire(import.meta.url)(process.env.PLAYWRIGHT_MODULE || 'playwright');
const origin = process.env.EXPENSE_TEST_ORIGIN;
assert.ok(origin && /^http:\/\/127\.0\.0\.1:\d+$/.test(origin), 'Use an isolated local frontend with mocked APIs');
const artifacts = process.env.EXPENSE_TEST_ARTIFACT_DIR;
if (artifacts) await mkdir(artifacts, { recursive: true });
const session = { sessionId: 'category-fields-test', userId: 'admin', name: '隔离核验员', canUseSystemAdmin: true, canManageApp: true,
  expenseDateRangeVersion: 1, expenseRecipientsVersion: 1, expenseAccountingDepartmentVersion: 1, expenseCashSubjectVersion: 1,
  expenseAttributionVersion: 1, invoiceTaxRulesVersion: 4, expenseMatterGroupsVersion: 1, expenseAccountingSubjectVersion: 2,
  expenseCategoryEditVersion: 1, expenseCategoryAmountVersion: 1, expenseAccountingAmountsVersion: 1 };
const department = { deptId: 'test-department', name: '隔离测试部门', managerUserIds: ['admin'] };
const base = { id: 'category-fields-claim', recordId: 991, revision: 1, updatedAt: 'v1', claimNumber: 'CATEGORY-FIELDS-TEST',
  company: INVOICE_TITLES[0].name, companyId: String(INVOICE_TITLES[0].id), applicant: session.name, applicantId: session.userId,
  department: department.name, departmentId: department.deptId, bearer: session.name, bearerId: session.userId,
  bearerDepartment: department.name, bearerDepartmentId: department.deptId, recipients: [{ id: session.userId, name: session.name }],
  reason: '分类字段独立核验', cashSubject: 'cash', expenseStartDate: '2026-11-23', expenseEndDate: '2026-11-23', travelDays: 1,
  amount: 106, currentNode: '财务初审', currentNodeId: 'finance', submissionRound: 1, comments: [], timeline: [], matterGroups: [],
  approvalItemEditSupported: true, approvalBasicEditVersion: 1, approvalFinanceEditVersion: 1,
  expenseCategoryEditVersion: 1, expenseCategoryAmountVersion: 1, expenseAccountingDepartmentVersion: 1, invoiceTaxRulesVersion: 4,
  items: [{ id: '1', stableId: 'category-fields-item', category: '信息化建设', calculationCategory: '信息化建设', requiresInvoice: true,
    expenseAttribution: 'department', description: '分类字段独立核验明细', date: '2026-11-23', invoiceDate: '2026-11-23',
    amount: 106, invoiceAmount: 106, amountWithoutTax: 100, taxAmount: 6, deductibleTax: 0,
    invoiceNo: 'CATEGORY-FIELDS-INVOICE', buyerName: INVOICE_TITLES[0].name, invoiceType: '增值税电子普通发票',
    accountingSubject: '保留原科目', cashSubject: 'cash', origin: '历史出发地', destination: '历史目的地', distance: 100, mileageRate: 0.45,
    invoiceTaxMeta: { taxSource: 'manual', netSource: 'manual' }, receiptFiles: [], routeFiles: [], supplementFiles: [],
    reviewItemVersion: 'v1', review: { reviewed: false, version: 0 } }] };
const representatives = ['火车', '飞机', '里程补贴', '餐费', '住宿', '信息化建设'];
const scenarios = [
  { name: 'all-types', width: 1440, all: true },
  { name: 'rail-electronic', width: 1024, invoiceType: RAIL_ELECTRONIC, basis: true },
  { name: 'rail-paper', width: 1440, invoiceType: RAIL_PAPER, basis: true },
  { name: 'air', width: 1440, invoiceType: AIR, basis: true },
  { name: 'road-water', width: 1440, invoiceType: ROAD_WATER },
  { name: 'bridge', width: 1440, invoiceType: BRIDGE_TOLL },
  { name: 'no-invoice', width: 1440, noInvoice: true },
  { name: 'historical-attachments', width: 1440, historical: true },
  { name: 'approval', width: 1440, approval: true },
  { name: 'approval-narrow', width: 1024, approval: true, noInvoice: true, historical: true },
  { name: 'submitted', width: 1440, readonly: true, historical: true },
  { name: 'mobile', width: 390, mobile: true },
];
const browser = await chromium.launch({ headless: true, executablePath: process.env.CHROMIUM_PATH,
  args: ['--no-proxy-server', '--host-resolver-rules=MAP * ~NOTFOUND, EXCLUDE 127.0.0.1'] });
const results = [];
let currentPage;
async function fieldSignature(detail) {
  return detail.evaluate(el => ({
    fields: [...el.querySelectorAll('.expense-field > span:first-child')].map(node => node.textContent.trim()),
    sections: [...el.querySelectorAll('.expense-field-section-header h3')].map(node => node.textContent.trim()),
    uploads: [...el.querySelectorAll('input[type="file"]')].map(node => node.accept),
  }));
}
async function noMileageFields(detail) {
  assert.equal(await detail.getByLabel('出发地（选填）', { exact: true }).count(), 0);
  assert.equal(await detail.getByLabel('目的地（选填）', { exact: true }).count(), 0);
  assert.equal(await detail.getByLabel('实际里程（选填）', { exact: true }).count(), 0);
  assert.equal(await detail.getByText('路线截图', { exact: true }).count(), 0);
  assert.equal(await detail.getByText('路线信息仅作补充说明，金额按填写值保存。', { exact: true }).count(), 0);
}
async function choose(page, scope, category) {
  await scope.getByRole('button', { name: '费用类型', exact: true }).click();
  const picker = page.getByRole('dialog', { name: '费用类型选择', exact: true });
  if (await picker.getByRole('combobox').count()) await picker.getByRole('combobox').fill(category);
  await picker.getByRole('option', { name: category, exact: true }).click();
  await picker.waitFor({ state: 'hidden' });
}
try {
  for (const scenario of scenarios.filter(row => !process.env.EXPENSE_TEST_SCENARIOS || process.env.EXPENSE_TEST_SCENARIOS.split(',').includes(row.name))) {
    const stored = { ...structuredClone(base), status: scenario.approval ? 'finance' : scenario.readonly ? 'paid' : 'draft',
      canEdit: !scenario.approval && !scenario.readonly, canApprove: Boolean(scenario.approval) };
    const item = stored.items[0];
    if (scenario.invoiceType) item.invoiceType = scenario.invoiceType;
    if (scenario.noInvoice) Object.assign(item, { category: '里程补贴', calculationCategory: '里程补贴', requiresInvoice: false,
      invoiceType: '', invoiceAmount: 0, amountWithoutTax: null, taxAmount: null });
    if (scenario.historical) item.routeFiles = [{ id: 333, name: '历史行程材料.pdf', size: 1024, type: 'application/pdf',
      url: '/api/maijie-expense/attachments/333/' }];
    const context = await browser.newContext({ viewport: { width: scenario.width, height: scenario.mobile ? 844 : 960 }, locale: 'zh-CN' });
    await context.addInitScript(value => sessionStorage.setItem('mj_program_login_session', JSON.stringify(value)), session);
    const writes = [];
    await context.route('**/api/**', async route => {
      const request = route.request(), path = new URL(request.url()).pathname;
      let data = { ok: true, items: [], data: [], count: 0 };
      if (!['GET', 'HEAD'].includes(request.method()) && !path.includes('/session')) {
        assert.ok(path.endsWith('/claims/save') || /\/items\/1\/amend$/.test(path), path);
        const form = await new Response(request.postDataBuffer(), { headers: { 'content-type': request.headers()['content-type'] } }).formData();
        const payload = JSON.parse(form.get('payload')); writes.push(payload);
        if (scenario.approval) {
          assert.equal(payload.editField, 'category');
          assert.deepEqual(Object.keys(payload.items[0]), ['category']);
          item.category = payload.items[0].category;
          item.reviewItemVersion = `v${stored.revision + 1}`;
        } else stored.items = payload.items;
        stored.revision += 1;
        stored.updatedAt = `v${stored.revision}`;
        return route.fulfill({ json: { ok: true, item: stored } });
      }
      if (path.includes('/session')) data = { ok: true, ...session };
      else if (path.endsWith('/directory')) data = { departments: [department], employees: [{ userId: session.userId, name: session.name, departments: [department] }], orgRevision: 1 };
      else if (path.endsWith('/expense-categories')) data = { data: EXPENSE_CATEGORY_DEFINITIONS, expenseCategoryCatalogVersion: 1 };
      else if (path.endsWith('/invoice-titles')) data = { data: INVOICE_TITLES };
      else if (path.endsWith('/claims') || path.endsWith('/approvals') || path.endsWith('/claims/991')) data = { items: [stored], item: stored, count: 1, page: 1, pages: 1 };
      await route.fulfill({ json: data });
    });
    const page = await context.newPage(); currentPage = page; page.setDefaultTimeout(12000);
    const errors = []; page.on('pageerror', error => errors.push(error.message));
    await page.goto(origin + `/maijie-expense/${scenario.approval ? 'approvals' : 'documents'}/`);
    await page.getByRole('button', { name: scenario.approval ? '打开CATEGORY-FIELDS-TEST审批详情' : '打开CATEGORY-FIELDS-TEST详情', exact: true }).click();
    const detail = page.getByRole('dialog', { name: '费用明细详情', exact: true });
    const openDetail = async () => {
      if (scenario.mobile) await page.getByRole('row').filter({ hasText: item.description }).click();
      else await page.getByRole('button', { name: scenario.approval || scenario.readonly ? '查看第1条费用详情' : '编辑第1条费用', exact: true }).click();
      await detail.waitFor();
    };
    const closeDetail = async () => {
      await detail.getByRole('button', { name: '关闭费用明细详情', exact: true }).click();
      await detail.waitFor({ state: 'detached' });
    };
    const save = async () => {
      const count = writes.length;
      await page.getByRole('button', { name: '保存草稿', exact: true }).click();
      await page.waitForFunction(() => [...document.querySelectorAll('button')].some(node => node.textContent.includes('保存草稿') && !node.disabled));
      assert.equal(writes.length, count + 1);
      return structuredClone(writes.at(-1).items[0]);
    };
    let before = !scenario.approval && !scenario.readonly ? await save() : structuredClone(item);
    await openDetail();
    if (!scenario.approval && !scenario.readonly) {
      // Establish the baseline after the detail initializes existing invoice metadata.
      await closeDetail();
      before = await save();
      await openDetail();
    }
    if (scenario.mobile) {
      await detail.getByRole('button', { name: '费用类型', exact: true }).click();
      await page.getByRole('option', { name: '里程补贴', exact: true }).click();
      assert.equal(await detail.getByLabel('出发地（选填）', { exact: true }).inputValue(), item.origin);
      assert.equal(await detail.getByText('路线截图', { exact: true }).count(), 1);
      await closeDetail();
      const after = await save();
      assert.deepEqual({ ...after, category: before.category }, before);
    } else {
      await noMileageFields(detail);
      const signature = await fieldSignature(detail);
      assert.equal(await detail.getByRole('region', { name: '税额计算依据', exact: true }).count(), scenario.basis ? 1 : 0);
      if (scenario.historical) assert.equal(await detail.getByRole('button', { name: '预览 PDF：历史行程材料.pdf', exact: true }).count(), 1);
      const categories = scenario.readonly ? [] : scenario.all ? EXPENSE_CATEGORY_DEFINITIONS.map(row => row.name) : representatives;
      for (const category of categories) {
        if (scenario.approval) {
          await closeDetail();
          await page.getByRole('button', { name: '修改第1条费用的费用类型', exact: true }).click();
          const editor = page.getByRole('dialog', { name: '修改费用类型', exact: true });
          await choose(page, editor, category);
          await editor.getByRole('button', { name: '保存此项', exact: true }).click();
          await editor.waitFor({ state: 'detached' });
          await openDetail();
          assert.deepEqual({ ...item, category: before.category, reviewItemVersion: before.reviewItemVersion }, before);
        } else await choose(page, detail, category);
        await noMileageFields(detail);
        assert.deepEqual(await fieldSignature(detail), signature, `${scenario.name}: ${category} changes fields`);
      }
      if (artifacts) await detail.screenshot({ path: `${artifacts}/${scenario.name}-${scenario.width}.png` });
      await closeDetail();
      if (!scenario.approval && !scenario.readonly) {
        const after = await save();
        assert.deepEqual({ ...after, category: before.category }, before);
      }
    }
    assert.deepEqual(errors, []);
    assert.equal(await page.evaluate(() => document.documentElement.scrollWidth > innerWidth), false);
    results.push({ scenario: scenario.name, width: scenario.width, types: scenario.all ? 82 : scenario.readonly ? 0 : scenario.mobile ? 1 : representatives.length, passed: true });
    console.log(`PASS ${scenario.name} (${scenario.width})`);
    await context.close();
  }
  if (artifacts) await writeFile(`${artifacts}/results.json`, JSON.stringify(results, null, 2) + '\n');
} catch (error) {
  if (artifacts && currentPage && !currentPage.isClosed()) await currentPage.screenshot({ path: `${artifacts}/failure.png`, fullPage: true });
  throw error;
} finally { await browser.close(); }
