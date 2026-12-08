import assert from 'node:assert/strict';
import { createRequire } from 'node:module';
import { mkdir } from 'node:fs/promises';
import { EXPENSE_CATEGORY_DEFINITIONS, INVOICE_TITLES } from '../src/data/expenseSeed.js';

const { chromium } = createRequire(import.meta.url)(process.env.PLAYWRIGHT_MODULE || 'playwright');
const origin = process.env.EXPENSE_TEST_ORIGIN || 'http://127.0.0.1:22006';
assert.match(origin, /^http:\/\/127\.0\.0\.1:\d+$/);
const artifacts = process.env.EXPENSE_TEST_ARTIFACT_DIR;
if (artifacts) await mkdir(artifacts, { recursive: true });
const session = { sessionId: 'cash-invoice-isolated', userId: 'tester', name: '发票规则验证员', canUseSystemAdmin: true, canManageApp: true,
  expenseDateRangeVersion: 1, expenseRecipientsVersion: 1, expenseAccountingDepartmentVersion: 3, expenseCashSubjectVersion: 1,
  expenseCashInvoiceVersion: 1, expenseAttributionVersion: 1, invoiceTaxRulesVersion: 4, expenseMatterGroupsVersion: 1,
  expenseAccountingSubjectVersion: 2, expenseItemFieldEditVersion: 2, expenseDraftValidationVersion: 2,
  expenseOwnershipEditVersion: 1, expenseCategoryEditVersion: 1, expenseCategoryAmountVersion: 1, expenseAccountingAmountsVersion: 2 };
const department = { deptId: 'own', name: '业务部', managerUserIds: ['tester'] };
const makeClaim = () => ({ id: 'cash-invoice-test', recordId: 994, revision: 1, claimNumber: 'CASH-INVOICE', status: 'draft', canEdit: true,
  company: INVOICE_TITLES[0].name, companyId: String(INVOICE_TITLES[0].id), applicant: session.name, applicantId: session.userId,
  department: department.name, departmentId: department.deptId, bearer: session.name, bearerId: session.userId,
  bearerDepartment: department.name, bearerDepartmentId: department.deptId, recipients: [{ id: session.userId, name: session.name }],
  reason: '现金科目发票规则验证', cashSubject: 'cash', expenseStartDate: '2026-12-02', expenseEndDate: '2026-12-02',
  travelDays: 1, date: '2026-12-02', amount: 100, matterGroups: [],
  items: [{ id: '1', stableId: 'invoice-item-1', cashSubject: 'cash', category: '办公用品', calculationCategory: '办公用品',
    description: '办公用品费用', date: '2026-12-02', requiresInvoice: true, amount: 100, invoiceAmount: 0,
    amountWithoutTax: null, taxAmount: null, deductibleTax: 0, invoiceType: '', invoiceNo: '',
    expenseAttribution: 'department', accountingDepartment: { id: 'own', name: '业务部',
      bearers: [{ id: session.userId, name: session.name, amount: 100 }] }, receiptFiles: [], supplementFiles: [], routeFiles: [] }] });

const browser = await chromium.launch({ headless: true, executablePath: process.env.CHROMIUM_PATH,
  args: ['--no-proxy-server', '--host-resolver-rules=MAP * ~NOTFOUND, EXCLUDE 127.0.0.1'] });
let lastPage;
try {
  for (const width of [1440, 1024, 390]) {
    let stored = makeClaim(), capability = 1;
    const writes = [], errors = [];
    const context = await browser.newContext({ viewport: { width, height: 960 }, locale: 'zh-CN', reducedMotion: 'reduce' });
    await context.routeWebSocket('**', socket => socket.send(JSON.stringify({ type: 'connected' })));
    await context.addInitScript(value => sessionStorage.setItem('mj_program_login_session', JSON.stringify(value)), session);
    await context.route('**/api/**', async route => {
      const request = route.request(), url = new URL(request.url()), path = url.pathname;
      let data = { ok: true, items: [], data: [], count: 0, total: 0 };
      if (!['GET', 'HEAD'].includes(request.method()) && !path.includes('/session')) {
        assert.ok(path.endsWith('/claims/save'), `Unexpected write: ${path}`);
        const form = await new Response(request.postDataBuffer(), { headers: { 'content-type': request.headers()['content-type'] } }).formData();
        const body = JSON.parse(form.get('payload'));
        writes.push({ body, submit: url.searchParams.get('submit') === '1' });
        stored = { ...stored, ...body, revision: stored.revision + 1 };
        return route.fulfill({ json: { ok: true, item: stored } });
      }
      if (path.includes('/session')) data = { ok: true, ...session, expenseCashInvoiceVersion: capability };
      else if (path.endsWith('/directory')) data = { departments: [department], employees: [{ userId: session.userId, name: session.name, departments: [department] }], orgRevision: 1 };
      else if (path.endsWith('/expense-categories')) data = { data: EXPENSE_CATEGORY_DEFINITIONS, expenseCategoryCatalogVersion: 1 };
      else if (path.endsWith('/invoice-titles')) data = { data: INVOICE_TITLES };
      else if (path.endsWith('/claims') || path.endsWith('/claims/994')) data = { items: [stored], item: stored, count: 1, page: 1, pages: 1 };
      await route.fulfill({ json: data });
    });
    const page = await context.newPage(); lastPage = page; page.setDefaultTimeout(12000);
    page.on('pageerror', error => errors.push(error.message));
    const openClaim = async () => {
      await page.goto(origin + '/maijie-expense/');
      await page.getByRole('button', { name: '确认申请信息，开始上传', exact: true }).waitFor();
      if (width < 768) await page.getByRole('button', { name: '打开导航菜单', exact: true }).click();
      await page.getByRole('navigation', { name: '主导航', exact: true }).getByRole('button', { name: /^我的单据/ }).filter({ visible: true }).click();
      await page.getByRole('button', { name: '打开CASH-INVOICE详情', exact: true }).click();
      await page.getByRole('table', { name: '费用明细列表', exact: true }).waitFor();
    };
    await openClaim();
    if (width < 768) {
      assert.equal(await page.getByRole('button', { name: '现金科目', exact: true }).count(), 0, 'mobile layout keeps its existing fields');
      await page.getByRole('button', { name: '提交审批', exact: true }).click();
      assert.equal(writes.length, 0, 'existing mobile receipt validation remains');
    } else {
      const table = page.getByRole('table', { name: '费用明细列表', exact: true });
      const receiptHeader = table.getByRole('columnheader', { name: /电子发票/ });
      const assertTableReceipt = async (required, uploaded = false) => {
        const heading = await receiptHeader.innerText();
        if (required) assert.match(heading, /\*\s*电子发票/);
        else assert.doesNotMatch(heading, /\*|必填/);
        assert.equal(await receiptHeader.locator('.sr-only').count(), Number(required));
        const row = table.getByRole('row').filter({ has: page.getByRole('button', { name: '编辑第1条费用', exact: true }) });
        const cell = row.getByRole('cell').nth(await receiptHeader.evaluate(node => node.cellIndex));
        assert.equal((await cell.innerText()).trim(), uploaded ? '查看（1）' : '无');
        const attachmentHeader = table.getByRole('columnheader', { name: '附件', exact: true });
        assert.equal((await row.getByRole('cell').nth(await attachmentHeader.evaluate(node => node.cellIndex)).innerText()).trim(), '无');
        return cell;
      };
      const editor = page.getByRole('dialog', { name: '费用明细详情', exact: true });
      const receipt = editor.getByRole('button', { name: '原始票据上传区域', exact: true });
      await (await assertTableReceipt(true)).scrollIntoViewIfNeeded();
      if (artifacts) await page.screenshot({ path: `${artifacts}/cash-table-required-${width}.png` });
      await page.getByRole('button', { name: '提交审批', exact: true }).click();
      await editor.waitFor();
      assert.match(await receipt.innerText(), /原始票据\s*\*/);
      assert.match(await receipt.innerText(), /现金科目须上传电子发票/);
      assert.equal(writes.length, 0);
      if (artifacts) await page.screenshot({ path: `${artifacts}/cash-required-${width}.png` });
      await page.getByRole('button', { name: '关闭费用明细详情', exact: true }).click();
      await page.getByRole('button', { name: '现金科目', exact: true }).click();
      await page.getByRole('option', { name: 'CMB', exact: true }).click();
      await (await assertTableReceipt(false)).scrollIntoViewIfNeeded();
      if (artifacts) await page.screenshot({ path: `${artifacts}/cmb-table-optional-${width}.png` });
      await page.getByRole('button', { name: '编辑第1条费用', exact: true }).click();
      assert.equal(await page.getByRole('alert').filter({ hasText: '请上传第 1 条费用的原始票据' }).count(), 0);
      assert.doesNotMatch(await receipt.innerText(), /\*/);
      assert.match(await receipt.innerText(), /CMB 电子发票选填/);
      if (artifacts) await page.screenshot({ path: `${artifacts}/cmb-optional-${width}.png` });
      await page.getByRole('button', { name: '关闭费用明细详情', exact: true }).click();
      await page.getByRole('button', { name: '现金科目', exact: true }).click();
      await page.getByRole('option', { name: '现金', exact: true }).click();
      await assertTableReceipt(true);
      await page.getByRole('button', { name: '提交审批', exact: true }).click();
      await editor.waitFor();
      assert.equal(writes.length, 0, 'switching back to cash restores the receipt requirement');
      await page.getByRole('button', { name: '关闭费用明细详情', exact: true }).click();
      await page.getByRole('button', { name: '现金科目', exact: true }).click();
      await page.getByRole('option', { name: 'CMB', exact: true }).click();
      const submitted = page.waitForResponse(response => response.url().includes('/claims/save?submit=1'));
      await page.getByRole('button', { name: '提交审批', exact: true }).click();
      await submitted;
      assert.equal(writes.length, 1);
      assert.equal(writes[0].body.cashSubject, 'mj-cmb');
      assert.equal(writes[0].body.items[0].cashSubject, 'mj-cmb');
      assert.equal(writes[0].body.items[0].amount, 100);
      assert.deepEqual(writes[0].body.items[0].receiptFiles, []);
      capability = 0;
      await openClaim();
      await page.getByRole('button', { name: '提交审批', exact: true }).click();
      await page.getByText('CMB 无票申报需发布配套后端后使用，当前填写内容已保留。', { exact: true }).waitFor();
      assert.equal(writes.length, 1, 'old backend never receives an unsupported submit');
      capability = 1;
      stored.items[0] = { ...stored.items[0], invoiceNo: 'EXISTING-INVOICE', invoiceAmount: 106, taxAmount: 6,
        amountWithoutTax: 100, deductibleTax: 6, invoiceType: '增值税专用发票', buyerName: stored.company,
        receiptFiles: [{ id: 9, name: '已有发票.pdf', type: 'application/pdf', available: true }] };
      const original = structuredClone(stored.items[0]);
      await openClaim();
      await assertTableReceipt(false, true);
      await page.getByRole('button', { name: '现金科目', exact: true }).click();
      await page.getByRole('option', { name: '现金', exact: true }).click();
      await assertTableReceipt(true, true);
      await table.getByRole('button', { name: '查看第1条费用的电子发票，共1份', exact: true }).click();
      await page.getByRole('dialog', { name: '办公用品 · 电子发票', exact: true }).getByText('已有发票.pdf', { exact: true }).waitFor();
      await page.getByRole('button', { name: '关闭附件预览', exact: true }).click();
      const saved = page.waitForResponse(response => response.url().includes('/claims/save'));
      await page.getByRole('button', { name: '保存草稿', exact: true }).click();
      await saved;
      const result = writes.at(-1).body.items[0];
      for (const key of ['invoiceNo', 'invoiceAmount', 'amount', 'deductibleTax', 'receiptFiles']) assert.deepEqual(result[key], original[key], key);
    }
    assert.deepEqual(errors, []);
    console.log(`PASS ${width}: ${width < 768 ? 'mobile form and validation retained' : 'table and drawer requirements, cash/CMB switching, receipt preview, no-invoice submission, amount preservation, backend capability guard'}`);
    await context.close();
  }
} catch (error) {
  if (artifacts && lastPage && !lastPage.isClosed()) await lastPage.screenshot({ path: `${artifacts}/failure.png` });
  throw error;
} finally { await browser.close(); }
console.log('All APIs mocked; no production records changed.');
