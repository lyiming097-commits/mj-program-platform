import assert from 'node:assert/strict';
import { createRequire } from 'node:module';
import { mkdir, writeFile } from 'node:fs/promises';
import { EXPENSE_CATEGORY_DEFINITIONS, INVOICE_TITLES } from '../src/data/expenseSeed.js';

const { chromium } = createRequire(import.meta.url)(process.env.PLAYWRIGHT_MODULE || 'playwright');
const origin = process.env.EXPENSE_TEST_ORIGIN;
assert.ok(/^http:\/\/127\.0\.0\.1:\d+$/.test(origin || ''), 'Use a local build with mocked APIs');
const artifacts = process.env.EXPENSE_TEST_ARTIFACT_DIR;
if (artifacts) await mkdir(artifacts, { recursive: true });
const session = { sessionId: 'amount-columns-isolated', userId: 'tester', name: '隔离核验员', canUseSystemAdmin: true, canManageApp: true,
  expenseDateRangeVersion: 1, expenseRecipientsVersion: 1, expenseAccountingDepartmentVersion: 1, expenseCashSubjectVersion: 1,
  expenseAttributionVersion: 1, invoiceTaxRulesVersion: 4, expenseMatterGroupsVersion: 1, expenseAccountingSubjectVersion: 2,
  expenseCategoryEditVersion: 1, expenseCategoryAmountVersion: 1, expenseAccountingAmountsVersion: 1 };
const department = { deptId: 'test-dept', name: '隔离测试部门' };
const base = { id: 'amount-columns-claim', recordId: 991, revision: 1, updatedAt: 'v1', claimNumber: 'AMOUNT-COLUMNS-TEST',
  company: INVOICE_TITLES[0].name, companyId: String(INVOICE_TITLES[0].id), applicant: session.name, applicantId: session.userId,
  department: department.name, departmentId: department.deptId, bearer: session.name, bearerId: session.userId,
  bearerDepartment: department.name, recipients: [{ id: session.userId, name: session.name }],
  reason: '新增金额列隔离验证', cashSubject: 'cash', expenseStartDate: '2026-11-23', expenseEndDate: '2026-11-23', travelDays: 1,
  amount: 80, currentNode: '财务初审', currentNodeId: 'finance', submissionRound: 1, comments: [], timeline: [], matterGroups: [],
  approvalItemEditSupported: true, approvalFinanceEditVersion: 1, expenseCategoryEditVersion: 1,
  expenseCategoryAmountVersion: 1, expenseAccountingDepartmentVersion: 1, invoiceTaxRulesVersion: 4,
  items: [{ id: '1', stableId: 'amount-columns-item', category: '办公用品', calculationCategory: '办公用品', requiresInvoice: true,
    expenseAttribution: 'department', description: '新增金额列隔离验证明细', date: '2026-11-23', invoiceDate: '2026-11-23',
    amount: 80, invoiceAmount: 106, amountWithoutTax: 100, taxAmount: 6, deductibleTax: 5,
    approvalAmounts: { amountWithoutTax: 104, deductibleTax: 5, invoiceAmount: 110 },
    invoiceNo: 'AMOUNT-COLUMNS-INVOICE', buyerName: INVOICE_TITLES[0].name, invoiceType: '增值税专用发票',
    accountingSubject: '管理费用', receiptFiles: [], routeFiles: [], supplementFiles: [],
    reviewItemVersion: 'v1', review: { reviewed: false, version: 0 } }] };
const scenarios = [
  { name: 'approval', width: 1440, approval: true },
  { name: 'approval-no-invoice', width: 1024, approval: true, noInvoice: true },
  { name: 'approval-readonly', width: 1440, approval: true, readonly: true },
  { name: 'application-no-invoice', width: 1024, noInvoice: true },
  { name: 'approval-mobile', width: 390, approval: true },
];
const browser = await chromium.launch({ headless: true, executablePath: process.env.CHROMIUM_PATH,
  args: ['--no-proxy-server', '--host-resolver-rules=MAP * ~NOTFOUND, EXCLUDE 127.0.0.1'] });
const results = [];
let currentPage;
try {
  for (const scenario of scenarios.filter(row => !process.env.EXPENSE_TEST_SCENARIOS || process.env.EXPENSE_TEST_SCENARIOS.split(',').includes(row.name))) {
    let stored = { ...structuredClone(base), status: scenario.approval ? 'finance' : 'draft',
      canEdit: !scenario.approval, canApprove: scenario.approval && !scenario.readonly,
      alreadyHandledByMe: Boolean(scenario.readonly) };
    if (scenario.noInvoice) Object.assign(stored.items[0], { category: '里程补贴', calculationCategory: '里程补贴',
      requiresInvoice: false, invoiceType: '', invoiceAmount: 0, amountWithoutTax: null, taxAmount: null,
      approvalAmounts: {}, deductibleTax: 0 });
    const context = await browser.newContext({ viewport: { width: scenario.width, height: scenario.width < 768 ? 844 : 960 }, locale: 'zh-CN' });
    await context.addInitScript(value => sessionStorage.setItem('mj_program_login_session', JSON.stringify(value)), session);
    const writes = [];
    await context.route('**/api/**', async route => {
      const request = route.request(), path = new URL(request.url()).pathname;
      let data = { ok: true, items: [], data: [], count: 0 };
      if (!['GET', 'HEAD'].includes(request.method()) && !path.includes('/session')) {
        assert.ok(!scenario.readonly && scenario.width >= 768, 'readonly/mobile must not write');
        assert.ok(path.endsWith('/claims/save') || /\/items\/1\/amend$/.test(path), path);
        const form = await new Response(request.postDataBuffer(), { headers: { 'content-type': request.headers()['content-type'] } }).formData();
        const payload = JSON.parse(form.get('payload')); writes.push(payload);
        stored = { ...stored, items: payload.items, revision: stored.revision + 1, updatedAt: `v${stored.revision + 1}` };
        stored.items[0].reviewItemVersion = stored.updatedAt;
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
    await page.goto(`${origin}/maijie-expense/${scenario.approval ? 'approvals' : 'documents'}/`);
    await page.getByRole('button', { name: `打开AMOUNT-COLUMNS-TEST${scenario.approval ? '审批' : ''}详情`, exact: true }).click();
    const table = scenario.approval ? page.getByRole('table', { name: '费用与发票明细', exact: true, includeHidden: scenario.width < 768 })
      : page.getByRole('spinbutton', { name: '第1条费用的报销金额', exact: true }).locator('xpath=ancestor::table');
    await table.locator('thead th').nth(4).waitFor({ state: 'attached' });
    const headers = await table.locator('thead th').evaluateAll(cells => cells.map(cell =>
      (cell.querySelector('.expense-detail-money-heading > span')?.textContent || cell.textContent).replace(/\*/g, '').trim()));
    if (scenario.width < 768) {
      assert.ok(headers.includes('报销金额'));
      assert.ok(!headers.includes('发票金额') && !headers.includes('不含税价'));
      assert.equal(await page.getByRole('button', { name: '修改第1条费用的报销金额', exact: true }).count(), 0);
      await table.scrollIntoViewIfNeeded();
      if (artifacts) await page.screenshot({ path: `${artifacts}/${scenario.name}.png` });
    } else {
      const amountStart = headers.indexOf('报销金额');
      assert.deepEqual(headers.slice(amountStart, amountStart + 4), ['报销金额', '不含税价', '抵扣税额', '发票金额']);
      assert.ok(!headers.includes('价税合计'));
      assert.equal(await table.locator('tbody tr').first().locator('td').count(), await table.locator('col').count());
      const projectColumn = headers.indexOf('工程项目');
      assert.ok(projectColumn >= 0);
      assert.equal((await table.locator('tbody tr').first().locator('td').nth(projectColumn).textContent()).trim(), '—');
      if (!scenario.approval) assert.equal(await table.getByRole('button', { name: '第1条费用的工程项目', exact: true }).count(), 0);
      if (scenario.approval) assert.match(await table.locator('tbody tr').first().locator('td').nth(headers.indexOf('发票金额')).textContent(), scenario.noInvoice ? /—/ : /106.00/);
      else assert.equal(await table.getByRole('spinbutton', { name: '第1条费用的发票金额', exact: true }).inputValue(), '0');
      const canEditInvoice = Boolean(scenario.approval && !scenario.readonly && !scenario.noInvoice);
      assert.equal(await page.getByRole('button', { name: '修改第1条费用的发票金额', exact: true }).count(), Number(canEditInvoice));
      if (scenario.approval) {
        const cells = await table.locator('tbody tr').first().locator('td').allTextContents();
        for (const [offset, amount] of (scenario.noInvoice ? [80, 80, 0, null] : [80, 75, 5, 106]).entries()) {
          if (amount !== null) assert.match(cells[amountStart + offset], new RegExp(`${amount.toFixed(2).replace('.', '\\.')}`));
        }
        if (scenario.readonly) assert.equal(await page.getByRole('button', { name: /^修改第1条费用的/ }).count(), 0);
        else {
          await page.getByRole('button', { name: '修改第1条费用的报销金额', exact: true }).click();
          const editor = page.getByRole('dialog', { name: '修改报销金额', exact: true });
          await editor.getByRole('spinbutton', { name: '报销金额', exact: true }).fill('70');
          await editor.getByRole('button', { name: '保存此项', exact: true }).click();
          await editor.waitFor({ state: 'detached' });
          assert.equal(writes.at(-1).items[0].amount, 70);
          assert.equal(writes.at(-1).items[0].invoiceAmount, scenario.noInvoice ? 0 : 106);
          if (!scenario.noInvoice) assert.equal(writes.at(-1).items[0].approvalAmounts.invoiceAmount, 110);
        }
      } else {
        await page.getByRole('spinbutton', { name: '第1条费用的报销金额', exact: true }).fill('60');
        assert.equal(await page.getByLabel('第1条费用的不含税价', { exact: true }).textContent(), '60.00');
      }
      const actionLabel = scenario.approval ? '详情' : '编辑';
      const action = table.getByRole('button', { name: scenario.approval ? '查看第1条费用详情' : '编辑第1条费用', exact: true });
      assert.equal(await table.getByRole('columnheader', { name: actionLabel, exact: true }).count(), 1);
      assert.equal(await action.innerText(), actionLabel);
      await action.click();
      const detail = page.getByRole('dialog', { name: '费用明细详情', exact: true });
      await detail.waitFor();
      const labels = (await detail.locator('.expense-field > span:first-child').allTextContents()).map(label => label.replace(/\*/g, '').trim());
      const start = labels.indexOf('报销金额（元）');
      assert.deepEqual(labels.slice(start, start + 4), ['报销金额（元）', '不含税价（元）', '抵扣税额（元）', '发票金额（元）']);
      assert.ok(!labels.includes('价税合计（元）'));
      assert.equal(await detail.getByRole('spinbutton', { name: '价税合计', exact: true }).count(), 0);
      assert.equal(await detail.getByRole('button', { name: '修改价税合计', exact: true }).count(), 0);
      if (scenario.approval) {
        const invoice = canEditInvoice ? detail.getByRole('button', { name: '修改发票金额', exact: true })
          : detail.getByRole('status', { name: '发票金额', exact: true });
        assert.match(await invoice.textContent(), scenario.noInvoice ? /—/ : /106.00/);
      }
      else {
        for (const [label, value] of [['报销金额', '60'], ['发票金额', '0'], ['抵扣税额', '0']]) {
          const input = detail.getByRole('spinbutton', { name: label, exact: true });
          assert.equal(await input.inputValue(), value); assert.equal(await input.getAttribute('readonly'), null);
        }
        assert.equal(await detail.getByLabel('不含税价', { exact: true }).textContent(), '60.00');
        await detail.getByRole('spinbutton', { name: '抵扣税额', exact: true }).fill('1');
      }
      assert.equal(await detail.getByRole('button', { name: '修改发票金额', exact: true }).count(), Number(canEditInvoice));
      if (scenario.approval && !scenario.readonly) {
        await detail.getByRole('button', { name: '修改报销金额', exact: true }).click();
        const editor = page.getByRole('dialog', { name: '修改报销金额', exact: true });
        assert.equal(await editor.getByRole('spinbutton', { name: '报销金额', exact: true }).inputValue(), '70');
        await editor.getByRole('spinbutton', { name: '报销金额', exact: true }).fill('65');
        await editor.getByRole('button', { name: '保存此项', exact: true }).click();
        await editor.waitFor({ state: 'detached' });
        assert.equal(writes.at(-1).items[0].amount, 65);
      }
      if (artifacts) await detail.screenshot({ path: `${artifacts}/${scenario.name}-detail.png` });
      await detail.getByRole('button', { name: '关闭费用明细详情', exact: true }).click();
      await detail.waitFor({ state: 'detached' });
      if (!scenario.approval) {
        const save = page.getByRole('button', { name: '保存草稿', exact: true });
        const tax = page.getByRole('spinbutton', { name: '第1条费用的抵扣税额', exact: true });
        assert.equal(await tax.inputValue(), '1');
        await save.click(); await page.getByText(/无需发票的费用，抵扣税额应为 0/).waitFor(); assert.equal(writes.length, 0);
        await tax.fill(''); assert.equal(await tax.inputValue(), '0');
        const invoice = page.getByRole('spinbutton', { name: '第1条费用的发票金额', exact: true });
        await invoice.fill('30');
        await save.click(); await page.getByText(/无需发票的费用，发票金额应为 0/).waitFor(); assert.equal(writes.length, 0);
        await invoice.fill(''); assert.equal(await invoice.inputValue(), '0');
        await save.click();
        await page.getByText('草稿已保存', { exact: true }).waitFor();
        assert.equal(writes.at(-1).items[0].amount, 60);
        assert.equal(writes.at(-1).items[0].invoiceAmount, 0);
      }
      await table.evaluate(el => { const viewport = el.closest('.overflow-x-auto') || el.parentElement; viewport.scrollLeft = viewport.scrollWidth; });
      if (artifacts) await table.screenshot({ path: `${artifacts}/${scenario.name}-table.png` });
    }
    assert.deepEqual(errors, []);
    assert.equal(await page.evaluate(() => document.documentElement.scrollWidth > innerWidth), false);
    results.push({ ...scenario, passed: true, writes: writes.length });
    console.log(`PASS ${scenario.name} (${scenario.width})`);
    await context.close();
  }
  if (artifacts) await writeFile(`${artifacts}/results.json`, JSON.stringify(results, null, 2) + '\n');
} catch (error) {
  if (artifacts && currentPage && !currentPage.isClosed()) {
    await currentPage.screenshot({ path: `${artifacts}/failure.png`, fullPage: true });
    await writeFile(`${artifacts}/failure.html`, await currentPage.content());
  }
  throw error;
} finally { await browser.close(); }
