import assert from 'node:assert/strict';
import { createRequire } from 'node:module';
import { mkdir } from 'node:fs/promises';
import { EXPENSE_CATEGORY_DEFINITIONS, INVOICE_TITLES } from '../src/data/expenseSeed.js';
import { evaluateInvoiceDeduction } from '../src/utils/invoiceTax.js';

const { chromium } = createRequire(import.meta.url)(process.env.PLAYWRIGHT_MODULE || 'playwright');
const origin = process.env.EXPENSE_TEST_ORIGIN || 'http://127.0.0.1:22002';
const artifacts = process.env.EXPENSE_TEST_ARTIFACT_DIR;
if (artifacts) await mkdir(artifacts, { recursive: true });
const company = INVOICE_TITLES[0].name;
const session = { sessionId: 'unified-items-test', userId: 'unified-user', name: '隔离验证员', canUseSystemAdmin: true, canManageApp: true,
  expenseDateRangeVersion: 1, expenseRecipientsVersion: 1, expenseAttributionVersion: 1, invoiceTaxRulesVersion: 3, expenseMatterGroupsVersion: 1 };
const department = { deptId: 'unified-dept', name: '隔离验证部门 / 华东业务中心 / 客户技术服务支持组', managerUserIds: [session.userId] };
const editedDescription = '行内修改后完整保留的费用说明\n第二行：客户现场支持与交通费用';
const fallbackSizing = process.env.EXPENSE_TEST_FALLBACK_SIZING === '1';
const makeItem = (id, extra) => {
  const item = { id, stableId: id, category: '办公费', description: `费用-${id}`, date: '2026-11-18', invoiceDate: '2026-11-20',
    amount: 53, invoiceAmount: 106, amountWithoutTax: 100, taxAmount: 6, invoiceNo: '12345678901234567890', invoiceType: '增值税专用发票',
    requiresInvoice: true, buyerName: company, expenseAttribution: 'department', receiptFiles: [], routeFiles: [], supplementFiles: [],
    recognitionStatus: 'recognized', ...extra };
  const tax = evaluateInvoiceDeduction(item, { company });
  return { ...item, deductibleTax: tax.deductibleTax, deductionStatus: tax.status, deductionStatusCode: tax.statusCode, deductionReason: tax.reason };
};
const items = [
  makeItem('1', { description: '客户现场技术服务与出差交通费用，含往返交通及项目沟通说明，需要保留完整内容供详细核对。'.repeat(3), matterGroupId: 'trip-1', receiptFiles: [{ id: 999, name: '隔离原件.png', type: 'image/png', url: '/api/maijie-expense/attachments/999/download' }] }),
  makeItem('2', { expenseAttribution: 'project', projectName: '隔离项目完整名称 / 华东客户现场服务及设备安装项目', projectId: 'project-1', date: '2026-11-16', invoiceAmount: '', taxAmount: null, amountWithoutTax: null, invoiceNo: '', recognitionStatus: 'partial' }),
  makeItem('3', { date: '', invoiceAmount: 0, taxAmount: 0, amountWithoutTax: 0 }),
  makeItem('4', { category: '自驾油费补贴', requiresInvoice: false, invoiceType: '', invoiceNo: '', invoiceAmount: 0, date: '2026-11-17' }),
];
const base = { id: 'unified-claim', recordId: 991, revision: 1, updatedAt: '2026-11-18T00:00:00Z', claimNumber: 'UNIFIED-TEST',
  reason: '申请与审批费用明细一致性验证', company, companyId: String(INVOICE_TITLES[0].id), applicant: session.name, applicantId: session.userId,
  bearer: session.name, bearerId: session.userId, department: department.name, bearerDepartment: department.name, bearerDepartmentId: department.deptId,
  recipient: session.name, recipientId: session.userId, expenseStartDate: '2026-11-16', expenseEndDate: '2026-11-18', travelDays: 3,
  date: '2026-11-18', amount: 212, items, matterGroups: [{ id: 'trip-1', name: '客户现场支持（第二阶段）', color: 'blue' }],
  currentNode: '财务初审', currentNodeId: 'finance-first', submissionRound: 1, comments: [], timeline: [] };
const errors = [];
const browser = await chromium.launch({ headless: true, executablePath: process.env.CHROMIUM_PATH,
  args: ['--no-proxy-server', '--host-resolver-rules=MAP * ~NOTFOUND, EXCLUDE 127.0.0.1'] });
let currentPage;
try {
  for (const width of [1440, 1024, 390]) {
    let approval = false;
    const writes = [];
    const claim = () => ({ ...base, status: approval ? 'finance' : 'draft', canEdit: !approval, canApprove: false });
    const context = await browser.newContext({ locale: 'zh-CN', viewport: { width, height: width === 390 ? 844 : 960 } });
    await context.addInitScript(value => sessionStorage.setItem('mj_program_login_session', JSON.stringify(value)), session);
    await context.route('**/api/**', async route => {
      const request = route.request(), path = new URL(request.url()).pathname;
      if (!['GET', 'HEAD'].includes(request.method()) && !path.includes('/session')) {
        assert.equal(path, '/api/maijie-expense/claims/save');
        const form = await new Response(request.postDataBuffer(), { headers: { 'content-type': request.headers()['content-type'] } }).formData();
        writes.push(JSON.parse(form.get('payload')));
        return route.fulfill({ status: 500, json: { error: '隔离模拟保存失败，请重试' } });
      }
      let data = { ok: true, items: [], data: [], count: 0, total: 0, unreadCount: 0 };
      if (path.includes('/session')) data = { ok: true, ...session };
      else if (path.endsWith('/directory')) data = { ok: true, employees: [{ userId: session.userId, name: session.name, departments: [department] }], departments: [department], orgRevision: 1 };
      else if (path === '/api/crm/opportunities') data = { items: [{ id: 'inline-project', name: '行内选择项目' }], total: 1, hasNext: false };
      else if (path.endsWith('/expense-categories')) data = { ok: true, data: EXPENSE_CATEGORY_DEFINITIONS, revision: 1 };
      else if (path.endsWith('/invoice-titles')) data = { ok: true, data: INVOICE_TITLES, revision: 1 };
      else if (['/api/maijie-expense/claims', '/api/maijie-expense/approvals'].includes(path)) data = { ok: true, items: [claim()], count: 1 };
      else if (path.endsWith('/claims/991')) data = { ok: true, item: claim() };
      await route.fulfill({ json: data });
    });
    const page = await context.newPage(); currentPage = page;
    page.setDefaultTimeout(12000); page.on('pageerror', error => errors.push(error.message));
    page.on('dialog', dialog => dialog.accept());
    await page.goto(origin + '/maijie-expense/documents/');
    await page.getByRole('button', { name: '打开UNIFIED-TEST详情', exact: true }).click();
    const table = page.getByRole('table', { name: '费用明细列表', exact: true });
    await table.waitFor();
    if (width >= 768) {
      assert.deepEqual(await table.locator('thead tr').first().locator('th').allTextContents().then(values => values.map(value => value.replace('*', '').trim())),
        ['费用说明', '费用类型', '财务核算科目', '不含税价', '抵扣税额', '价税合计', '工程项目', '财务核算部门', '现金科目', '编辑']);
      const row = table.locator('tbody tr').first();
      const description = row.getByRole('textbox', { name: '第1条费用的费用说明', exact: true });
      assert.equal(await row.locator('td').first().locator('textarea').inputValue(), items[0].description);
      assert.equal(await description.evaluate(el => el.scrollHeight <= el.clientHeight + 1), true);
      const attribution = row.getByRole('combobox', { name: '财务核算部门', exact: true });
      await attribution.waitFor();
      assert.match(await attribution.innerText(), /部门费用/);
      assert.match(await attribution.innerText(), new RegExp(department.name));
      assert.match(await attribution.innerText(), new RegExp(session.name));
      await attribution.click();
      await page.getByRole('option', { name: '项目费用', exact: true }).click();
      const project = row.getByRole('combobox', { name: '项目名称', exact: true });
      if (await project.getAttribute('aria-expanded') !== 'true') await project.click();
      await page.getByRole('option', { name: /行内选择项目/ }).click();
      assert.equal(await attribution.innerText(), '项目费用 · 行内选择项目');
      assert.equal(await row.getByRole('button', { name: '第1条费用的工程项目', exact: true }).innerText(), '行内选择项目');
      await description.fill(editedDescription);
      const details = row.getByRole('button', { name: '编辑第1条费用', exact: true });
      await details.click();
      const editor = page.getByRole('dialog', { name: '费用明细详情', exact: true });
      await editor.waitFor();
      const detailAttribution = editor.getByRole('combobox', { name: '费用归属', exact: true });
      assert.equal(await detailAttribution.innerText(), '项目费用 · 行内选择项目');
      assert.equal(await editor.getByLabel('费用说明', { exact: false }).inputValue(), editedDescription);
      await detailAttribution.click();
      await page.getByRole('option', { name: '售后费用', exact: true }).click();
      await editor.getByLabel('费用说明', { exact: false }).fill(editedDescription + '\n详情补充');
      await editor.getByRole('button', { name: '关闭费用明细详情', exact: true }).click();
      await editor.waitFor({ state: 'detached' });
      assert.equal(await description.inputValue(), editedDescription + '\n详情补充');
      assert.equal(await attribution.innerText(), '售后费用');
      assert.equal(await row.getByRole('button', { name: '第1条费用的工程项目', exact: true }).innerText(), '选择项目');
      assert.equal(await row.getByRole('combobox', { name: '项目名称', exact: true }).count(), 0);
      await attribution.click();
      await page.getByRole('option', { name: new RegExp(`部门费用.*${session.name}`) }).click();
      assert.match(await attribution.innerText(), new RegExp(department.name));
      await page.getByRole('button', { name: '保存草稿', exact: true }).click();
      await page.getByText('隔离模拟保存失败，请重试', { exact: true }).waitFor();
      const saved = writes.at(-1).items.find(item => item.stableId === '1');
      assert.equal(saved.expenseAttribution, 'department');
      assert.equal(saved.projectId, ''); assert.equal(saved.projectName, '');
      assert.equal(saved.description, editedDescription + '\n详情补充');
      assert.equal(await description.inputValue(), saved.description, 'save failure retains shared draft');
      assert.equal(await attribution.innerText(), `部门费用 · ${department.name} · ${session.name}`);
      assert.equal(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth + 1), true);
      if (artifacts) await page.screenshot({ path: `${artifacts}/accounting-attribution-${width}.png`, animations: 'disabled' });
    } else {
      assert.deepEqual(await table.locator('thead tr').first().locator('th').allTextContents(),
        ['费用类型', '报销金额', '票据信息', '识别状态', '抵扣状态', '费用发生日期', '附件']);
      assert.equal(await table.locator('tbody tr').first().locator('td').count(), 7);
      assert.equal(await table.getByRole('combobox', { name: '财务核算部门', exact: true }).count(), 0);
    }
    approval = true;
    await page.goto(origin + '/maijie-expense/approvals/');
    await page.getByRole('button', { name: '打开UNIFIED-TEST审批详情', exact: true }).click();
    const approvalTable = page.getByRole('table', { name: '费用与发票明细', exact: true });
    await approvalTable.waitFor();
    if (width >= 768) {
      assert.equal((await approvalTable.locator('thead th').first().innerText()).replace('*', '').trim(), '费用说明');
      assert.equal(await approvalTable.locator('tbody tr').first().locator('td').first().innerText(), items[0].description);
      assert.equal(await approvalTable.locator('tbody textarea').count(), 0, 'readonly approval stays readonly');
      if (artifacts) await page.screenshot({ path: `${artifacts}/approval-description-first-${width}.png`, animations: 'disabled' });
    } else assert.equal(await approvalTable.locator('tbody tr').first().locator('td').count(), 8);
    await context.close();
  }
  assert.deepEqual(errors, []);
  console.log('1440/1024/390: description first, accounting attribution, project linking, detail/table synchronization, retained save payload, readonly approval and mobile passed');
} catch (error) {
  if (artifacts && currentPage && !currentPage.isClosed()) await currentPage.screenshot({ path: `${artifacts}/accounting-attribution-failure.png`, fullPage: true });
  throw error;
} finally { await browser.close(); }
