import assert from 'node:assert/strict';
import { createRequire } from 'node:module';
import { mkdir, readFile } from 'node:fs/promises';
import { resolve } from 'node:path';
import { EXPENSE_CATEGORY_DEFINITIONS, INVOICE_TITLES } from '../src/data/expenseSeed.js';
const require = createRequire(import.meta.url);
const { chromium } = require(process.env.PLAYWRIGHT_MODULE || 'playwright');
const origin = process.env.EXPENSE_TEST_ORIGIN || 'http://127.0.0.1:17902';
const artifacts = process.env.EXPENSE_TEST_ARTIFACT_DIR;
const pdfPath = process.env.EXPENSE_TEST_PDF;
assert.ok(pdfPath, 'Set EXPENSE_TEST_PDF to an isolated PDF fixture');
const session = { sessionId: 'isolated-dates', userId: 'isolated-dates-user', name: '日期验证员', canUseSystemAdmin: true, canManageApp: true };
const department = { deptId: 'isolated-date-dept', name: '日期验证组' };
const claim = {
  id: 'date-claim', recordId: 991, revision: 1, claimNumber: 'ISOLATED-DATES', status: 'completed', reason: '隔离日期验证',
  company: INVOICE_TITLES[0].name, companyId: String(INVOICE_TITLES[0].id), applicant: session.name, applicantId: session.userId,
  bearer: session.name, bearerId: session.userId, department: department.name, bearerDepartment: department.name,
  bearerDepartmentId: department.deptId, recipient: session.name, recipientId: session.userId, travelDays: 1,
  date: '2026-10-13', submittedAt: '2026-10-13T00:00:00Z', updatedAt: '2026-10-13T00:00:00Z', amount: 110,
  items: [
    { id: 'date-invoice', category: '办公费', date: '2026-09-21', invoiceDate: '2026-10-09', amount: 100, invoiceAmount: 100,
      invoiceType: '增值税电子普通发票', invoiceNo: 'INV-DATES-991', taxAmount: 0, amountWithoutTax: 100, receiptFiles: [], requiresInvoice: true },
    { id: 'date-mileage', category: '自驾油费补贴', date: '2026-09-22', invoiceDate: '', amount: 10, requiresInvoice: false, receiptFiles: [] },
  ],
};
const ocr = { status: 'recognized', fields: { invoiceDate: '2026-10-09', invoiceType: '增值税电子普通发票', category: '办公费',
  invoiceNo: 'OCR-ISOLATED-DATES', invoiceAmount: 100, amountWithoutTax: 100, taxAmount: 0 }, warnings: [], missingFields: [] };
const browser = await chromium.launch({ headless: true, args: ['--no-proxy-server', '--host-resolver-rules=MAP * ~NOTFOUND, EXCLUDE 127.0.0.1'] });
const errors = [];
try {
  if (artifacts) await mkdir(artifacts, { recursive: true });
  for (const width of [1440, 1024, 390]) {
    const context = await browser.newContext({ viewport: { width, height: width === 390 ? 844 : 960 }, acceptDownloads: true });
    await context.addInitScript(value => sessionStorage.setItem('mj_program_login_session', JSON.stringify(value)), session);
    let payload;
    await context.route('**/api/**', async route => {
      const path = new URL(route.request().url()).pathname;
      let data = { ok: true, items: [], data: [], count: 0, total: 0, unreadCount: 0 };
      if (['/api/auth/session/validate', '/api/maijie-expense/session/'].includes(path)) data = { ok: true, ...session };
      if (path.endsWith('/directory')) data = { ok: true, employees: [{ userId: session.userId, name: session.name, departments: [department] }], departments: [department], orgRevision: 1 };
      if (path.endsWith('/expense-categories')) data = { ok: true, data: EXPENSE_CATEGORY_DEFINITIONS, revision: 1 };
      if (path.endsWith('/invoice-titles')) data = { ok: true, data: INVOICE_TITLES, revision: 1 };
      if (path.endsWith('/ocr/recognize')) data = { ok: true, ...ocr };
      if (path.endsWith('/reports/claims')) data = { ok: true, items: [claim], allowedScopes: ['personal', 'department', 'company'] };
      if (path === '/api/maijie-expense/claims') data = { ok: true, items: [claim], count: 1 };
      if (path === '/api/maijie-expense/claims/991') data = { ok: true, item: claim };
      if (path.endsWith('/claims/save')) {
        const body = route.request().postData();
        payload = JSON.parse(body.match(/name="payload"\r?\n\r?\n([\s\S]*?)\r?\n--/)[1]);
        data = { ok: true, item: { ...claim, id: payload.id, revision: 2, status: 'draft', items: payload.items } };
      }
      await route.fulfill({ json: data });
    });
    const page = await context.newPage();
    page.on('pageerror', error => errors.push(error.message));
    await page.goto(origin + '/maijie-expense/');
    await page.getByRole('textbox', { name: /报销事由/ }).fill('两个日期隔离验证');
    await page.getByRole('spinbutton', { name: /出差天数/ }).fill('1');
    await page.waitForFunction(() => !document.querySelector('[aria-label="费用承担人"]')?.disabled);
    await page.getByRole('button', { name: '确认申请信息，开始上传', exact: true }).click();
    await page.locator('input[type="file"][accept=".pdf,.ofd,.jpg,.jpeg,.png,.xlsx"]').setInputFiles(resolve(pdfPath));
    await page.getByRole('table', { name: '费用明细列表', exact: true }).getByRole('row').filter({ hasText: 'OCR-ISOLATED-DATES' }).click();
    const editor = page.getByRole('dialog', { name: '费用明细详情', exact: true });
    const occurrence = editor.getByLabel(/费用发生日期/);
    const invoice = editor.locator('label').filter({ has: page.locator('span', { hasText: /^开票日期$/ }) }).locator('input');
    assert.equal(await occurrence.inputValue(), '', 'an issue date alone must not become the expense date');
    assert.equal(await invoice.inputValue(), '2026-10-09');
    if (width >= 768) {
      await editor.getByText('出行费用填写实际出行日期，识别到出行日期时自动带入', { exact: true }).waitFor();
      if (artifacts) await page.screenshot({ path: resolve(artifacts, `default-date-${width}.png`) });
      await occurrence.fill('');
      assert.equal(await occurrence.inputValue(), '', 'clearing the date does not immediately refill it');
      await invoice.fill('2026-10-10');
      assert.equal(await occurrence.inputValue(), '', 'changing the issue date never fills an expense date');
    }
    await occurrence.fill('2026-09-21');
    await invoice.fill('2026-10-09');
    assert.equal(await occurrence.inputValue(), '2026-09-21', 'invoice edits preserve the manually selected expense date');
    assert.equal(await invoice.inputValue(), '2026-10-09');
    if (artifacts) await page.screenshot({ path: resolve(artifacts, `editor-${width}.png`) });
    await page.getByRole('button', { name: '关闭费用明细详情', exact: true }).click();
    if (width >= 768) {
      await page.getByRole('button', { name: '新增一行', exact: true }).click();
      await page.getByRole('button', { name: '第2条费用的费用类型', exact: true }).click();
      await page.getByRole('option', { name: '里程补贴', exact: true }).click();
      await page.getByRole('button', { name: '编辑第2条费用', exact: true }).click();
    } else {
      await page.getByRole('button', { name: '添加自驾补贴', exact: true }).click();
      await page.getByRole('table', { name: '费用明细列表', exact: true }).getByRole('row').filter({ hasText: '里程补贴' }).click();
    }
    await editor.waitFor();
    assert.equal(await editor.locator('input[type="date"]').count(), 1);
    assert.equal(await editor.locator('input[type="date"]').inputValue(), '');
    await editor.locator('input[type="date"]').fill('2026-09-22');
    await page.getByRole('button', { name: '关闭费用明细详情', exact: true }).click();
    const saved = page.waitForResponse(response => response.url().includes('/claims/save'));
    await page.getByRole('button', { name: '保存草稿', exact: true }).click();
    await saved;
    assert.equal(payload.items[0].date, '2026-09-21');
    assert.equal(payload.items[0].invoiceDate, '2026-10-09');
    assert.equal(payload.items[1].date, '2026-09-22');
    assert.equal(payload.items[1].invoiceDate, '');
    const navigate = async name => {
      if (width < 768) await page.getByRole('button', { name: '打开导航菜单', exact: true }).click();
      await page.getByRole('navigation', { name: '主导航', exact: true }).getByRole('button', { name: new RegExp(`^${name}`) }).filter({ visible: true }).click();
    };
    await navigate('查询报表');
    for (const [tab, button] of [['费用台账', '导出筛选数据'], ['发票抵扣台账', '导出 CSV']]) {
      await page.getByRole('button', { name: tab, exact: true }).click();
      const table = page.getByRole('table', { name: tab, exact: true });
      const labels = await table.locator('thead tr').first().locator('th').allTextContents();
      assert.ok(labels.includes('开票日期'));
      if (tab === '费用台账') assert.ok(labels.includes('费用发生日期'));
      const row = table.locator('tbody tr').filter({ hasText: tab === '费用台账' ? '办公费' : 'INV-DATES-991' }).first();
      assert.equal((await row.locator('td').nth(labels.indexOf('开票日期')).innerText()).trim(), '2026-10-09');
      if (tab === '费用台账') assert.equal((await row.locator('td').nth(labels.indexOf('费用发生日期')).innerText()).trim(), '2026-09-21');
      if (tab === '发票抵扣台账') assert.equal((await row.locator('td').nth(0).innerText()).trim(), '2026-10', 'report month still follows submission');
      const downloading = page.waitForEvent('download');
      await page.getByRole('button', { name: button, exact: true }).click();
      const csv = await readFile(await (await downloading).path(), 'utf8');
      assert.ok(csv.includes('开票日期'));
      assert.ok(csv.includes('2026-10-09'));
      if (tab === '费用台账') assert.ok(csv.includes('"2026-09-21","2026-10-09"'));
      if (artifacts) await page.screenshot({ path: resolve(artifacts, `${tab}-${width}.png`) });
    }
    await navigate('我的单据');
    await page.getByRole('button', { name: '打开ISOLATED-DATES详情', exact: true }).click();
    await page.getByRole('table', { name: '费用与发票明细', exact: true }).getByText('2026-09-21', { exact: true }).waitFor();
    await page.getByText('开票日期：2026-10-09', { exact: true }).waitFor();
    await page.evaluate(() => { window.print = () => {}; });
    await page.getByRole('button', { name: '打印 / PDF', exact: true }).click();
    const print = page.locator('.expense-claim-print-items');
    assert.ok((await print.innerText()).includes('消费日期'));
    assert.ok((await print.innerText()).includes('开票日期'));
    assert.ok((await print.innerText()).includes('2026-09-21'));
    assert.ok((await print.innerText()).includes('2026-10-09'));
    await context.close();
    console.log(`PASS ${width}: no issue-date default/mobile unchanged, manual overrides, no-invoice editor, draft payload, report fields/CSV, submitted month, saved detail and print.`);
  }
  assert.deepEqual(errors, []);
} finally { await browser.close(); }
console.log('All business/session APIs are isolated fixtures. No production business data read or written.');
