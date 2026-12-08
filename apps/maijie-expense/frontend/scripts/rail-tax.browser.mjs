import assert from 'node:assert/strict';
import { createRequire } from 'node:module';
import { mkdir, readFile } from 'node:fs/promises';
import { resolve } from 'node:path';
import { EXPENSE_CATEGORY_DEFINITIONS, INVOICE_TITLES } from '../src/data/expenseSeed.js';
const require = createRequire(import.meta.url);
const { chromium } = require(process.env.PLAYWRIGHT_MODULE || 'playwright');
const origin = process.env.EXPENSE_TEST_ORIGIN || 'http://127.0.0.1:17912';
const artifacts = process.env.EXPENSE_TEST_ARTIFACT_DIR;
const pdfPath = process.env.EXPENSE_TEST_PDF;
assert.ok(pdfPath, 'Set EXPENSE_TEST_PDF to an isolated PDF');
const browser = await chromium.launch({ headless: true, args: ['--no-proxy-server', '--host-resolver-rules=MAP * ~NOTFOUND, EXCLUDE 127.0.0.1'] });
const errors = [];
try {
  if (artifacts) await mkdir(artifacts, { recursive: true });
  for (const [width, scenario, version] of [[1440, 'paper', 1], [1024, 'paper', 1], [1440, 'electronic', 2], [1024, 'electronic', 2], [1440, 'historical', 3], [1024, 'historical', 3], [1440, 'preview', 1], [1440, 'printed', 1], [1440, 'legacy', 0], [390, 'mobile', 1]]) {
    const context = await browser.newContext({ viewport: { width, height: width === 390 ? 844 : 960 }, acceptDownloads: true });
    const session = { sessionId: 'isolated-rail-tax', userId: 'isolated-rail-user', name: '客票验证员', canUseSystemAdmin: true, canManageApp: true, invoiceTaxRulesVersion: version };
    const authSession = { sessionId: session.sessionId, userId: session.userId, name: session.name, canUseSystemAdmin: true };
    const department = { deptId: 'isolated-rail-dept', name: '隔离测试组' };
    await context.addInitScript(value => sessionStorage.setItem('mj_program_login_session', JSON.stringify(value)), session);
    // Auth returns platform identity only. Exercise the real ten-minute callback
    // without waiting ten minutes or adding App capabilities to the Auth fixture.
    await context.addInitScript(() => {
      const original = window.setInterval.bind(window);
      window.setInterval = (callback, delay, ...args) => {
        if (delay === 600000) window.runExpenseKeepAlive = () => callback(...args);
        return original(callback, delay, ...args);
      };
    });
    let savedPayload, savedClaim;
    if (scenario === 'historical') savedClaim = {
      id: 'isolated-historical', recordId: 992, revision: 1, claimNumber: 'ISOLATED-HISTORICAL', status: 'draft', canEdit: true,
      reason: '旧客票补算验证', company: INVOICE_TITLES[0].name, companyId: INVOICE_TITLES[0].id,
      applicant: session.name, applicantId: session.userId, department: department.name,
      bearer: session.name, bearerId: session.userId, bearerDepartment: department.name, bearerDepartmentId: department.deptId,
      recipient: session.name, recipientId: session.userId, travelDays: 1, date: '2026-11-16', amount: 24,
      items: [{ id: 'historical-item', stableId: 'historical-item', category: '高铁票', requiresInvoice: true,
        date: '2026-10-16', invoiceDate: '2026-10-30', invoiceType: '铁路电子客票', invoiceNo: 'ISOLATED-RAIL-19',
        amount: 24, invoiceAmount: 24, taxAmount: null, amountWithoutTax: null, description: '旧客票',
        recognitionStatus: 'recognized', buyerName: INVOICE_TITLES[0].name, receiptFiles: [], supplementFiles: [], routeFiles: [] }],
    };
    const paper = scenario === 'paper';
    const ocr = { status: 'recognized', warnings: [], missingFields: [], fields: {
      invoiceDate: '2026-10-30', invoiceType: paper ? '铁路纸质客票' : '铁路电子客票', category: '高铁票',
      invoiceNo: 'ISOLATED-RAIL-19', invoiceAmount: ['electronic', 'preview'].includes(scenario) ? 24 : 19, taxAmount: scenario === 'printed' ? 1 : null, amountWithoutTax: scenario === 'printed' ? 18 : null,
      invoiceTaxMeta: { travelDate: paper ? '2025-09-30' : '2026-10-28', railPaperConfirmed: paper, formulaBlocked: false,
        taxSource: scenario === 'printed' ? 'printed' : '', netSource: scenario === 'printed' ? 'printed' : '' },
    } };
    await context.route('**/api/**', async route => {
      const path = new URL(route.request().url()).pathname;
      let data = { ok: true, items: [], data: [], count: 0, total: 0, unreadCount: 0 };
      if (path === '/api/auth/session/validate') data = { ok: true, ...authSession };
      if (path === '/api/maijie-expense/session/') data = { ok: true, ...session };
      if (path.endsWith('/directory')) data = { ok: true, employees: [{ userId: session.userId, name: session.name, departments: [department] }], departments: [department], orgRevision: 1 };
      if (path.endsWith('/expense-categories')) data = { ok: true, data: EXPENSE_CATEGORY_DEFINITIONS, revision: 1 };
      if (path.endsWith('/invoice-titles')) data = { ok: true, data: INVOICE_TITLES, revision: 1 };
      if (path.endsWith('/ocr/recognize')) data = { ok: true, ...ocr };
      if (path.endsWith('/reports/claims')) data = { ok: true, items: savedClaim ? [{ ...savedClaim, status: 'completed' }] : [], allowedScopes: ['personal', 'department', 'company'] };
      if (path === '/api/maijie-expense/claims') data = { ok: true, items: savedClaim ? [savedClaim] : [], count: savedClaim ? 1 : 0 };
      if (path === '/api/maijie-expense/claims/992') data = { ok: true, item: savedClaim };
      if (path.endsWith('/claims/save')) {
        savedPayload = JSON.parse(route.request().postData().match(/name="payload"\r?\n\r?\n([\s\S]*?)\r?\n--/)[1]);
        savedClaim = { ...savedPayload, recordId: 992, revision: 1, status: 'draft', claimNumber: 'ISOLATED-RAIL', applicantId: session.userId,
          date: '2026-11-12', submittedAt: '2026-11-12T00:00:00Z', updatedAt: '2026-11-12T00:00:00Z', amount: 19,
          items: savedPayload.items.map(item => ({ ...item, deductibleTax: Number(item.taxAmount || 0), deductionStatus: '可抵扣', deductionStatusCode: 'deductible' })) };
        data = { ok: true, item: savedClaim };
      }
      await route.fulfill({ json: data });
    });
    const page = await context.newPage();
    page.setDefaultTimeout(12000);
    page.on('pageerror', error => errors.push(error.message));
    await page.goto(origin + (scenario === 'historical' ? '/maijie-expense/documents/' : '/maijie-expense/'));
    if (scenario !== 'historical') {
      await page.getByRole('textbox', { name: /报销事由/ }).fill('铁路税额隔离验证');
      await page.getByRole('spinbutton', { name: /出差天数/ }).fill('1');
      await page.waitForFunction(() => !document.querySelector('[aria-label="费用承担人"]')?.disabled);
      await page.getByRole('button', { name: '确认申请信息，开始上传', exact: true }).click();
    }
    await page.waitForFunction(() => typeof window.runExpenseKeepAlive === 'function');
    await page.evaluate(() => window.runExpenseKeepAlive());
    if (scenario === 'historical') await page.getByRole('button', { name: '打开ISOLATED-HISTORICAL详情', exact: true }).click();
    else await page.locator('input[type="file"][accept=".pdf,.ofd,.jpg,.jpeg,.png,.xlsx"]').setInputFiles(resolve(pdfPath));
    const row = page.getByRole('table', { name: '费用明细列表', exact: true }).getByRole('row').filter({ hasText: 'ISOLATED-RAIL-19' });
    await row.click();
    const editor = page.getByRole('dialog', { name: '费用明细详情', exact: true });
    const tax = editor.getByRole('spinbutton', { name: /^发票税额/ });
    const net = editor.getByRole('spinbutton', { name: /^发票不含税金额/ });
    const gross = editor.getByRole('spinbutton', { name: /发票价税合计/ });
    const values = async (taxValue, netValue) => {
      await page.waitForFunction(({ taxValue, netValue }) => {
        const inputs = [...document.querySelectorAll('.expense-line-item label')];
        return inputs.find(el => el.querySelector('span')?.textContent === '发票税额（元）')?.querySelector('input')?.value === taxValue
          && inputs.find(el => el.querySelector('span')?.textContent === '发票不含税金额（元）')?.querySelector('input')?.value === netValue;
      }, { taxValue, netValue });
      assert.equal(await tax.inputValue(), taxValue); assert.equal(await net.inputValue(), netValue);
    };
    if (scenario === 'historical') {
      await values('1.98', '22.02');
      assert.equal(await editor.getByLabel(/费用发生日期/).inputValue(), '2026-10-16');
      assert.equal(await editor.getByLabel(/^开票日期/).inputValue(), '2026-10-30');
      await page.evaluate(() => window.runExpenseKeepAlive());
      await gross.fill('109'); await values('9', '100');
      await gross.fill('24'); await values('1.98', '22.02');
      if (artifacts) await page.screenshot({ path: resolve(artifacts, `historical-${width}.png`) });
      await page.getByRole('button', { name: '关闭费用明细详情', exact: true }).click();
      const saving = page.waitForResponse(response => response.url().includes('/claims/save'));
      await page.getByRole('button', { name: '保存草稿', exact: true }).click(); await saving;
      assert.equal(savedPayload.items[0].taxAmount, 1.98);
      assert.equal(savedPayload.items[0].amountWithoutTax, 22.02);
      assert.equal(savedPayload.items[0].invoiceTaxMeta.taxSource, 'rail_electronic_formula');
      await row.click(); await values('1.98', '22.02');
    } else if (paper) {
      await values('1.57', '17.43');
      assert.equal(await editor.getByLabel('乘车日期', { exact: true }).inputValue(), '2025-09-30');
      await page.evaluate(() => Promise.all(document.getAnimations().filter(animation => animation.effect?.getTiming().iterations !== Infinity).map(animation => animation.finished.catch(() => {}))));
      if (artifacts) await page.screenshot({ path: resolve(artifacts, `paper-${width}.png`) });
      await gross.fill('109'); await values('9', '100');
      for (const type of ['铁路电子客票', '铁路电子客票（退票费）']) {
        await editor.getByRole('button', { name: '票种', exact: true }).click();
        await page.getByRole('option', { name: type, exact: true }).click(); await values(type === '铁路电子客票' ? '9' : '', type === '铁路电子客票' ? '100' : '');
        await editor.getByRole('button', { name: '票种', exact: true }).click();
        await page.getByRole('option', { name: '铁路纸质客票', exact: true }).click(); await values('9', '100');
      }
      await editor.getByLabel('乘车日期', { exact: true }).fill('2026-01-01'); await values('', '');
      await editor.getByLabel('乘车日期', { exact: true }).fill('2025-09-30'); await values('9', '100');
      await editor.getByRole('checkbox', { name: /已核对为实名纸质客票/ }).uncheck(); await values('', '');
      await editor.getByRole('checkbox', { name: /已核对为实名纸质客票/ }).check(); await values('9', '100');
      await gross.fill('19'); await values('1.57', '17.43');
      await page.getByRole('button', { name: '关闭费用明细详情', exact: true }).click();
      const saving = page.waitForResponse(response => response.url().includes('/claims/save'));
      await page.getByRole('button', { name: '保存草稿', exact: true }).click(); await saving;
      assert.equal(savedPayload.items[0].taxAmount, 1.57);
      assert.equal(savedPayload.items[0].amountWithoutTax, 17.43);
      assert.equal(savedPayload.items[0].invoiceTaxMeta.taxSource, 'rail_formula');
      await row.click(); await values('1.57', '17.43');
      await tax.fill('0');
      await values('0', '19');
      await gross.fill('109'); await values('0', '109');
      await tax.fill(''); await values('', '');
      await gross.fill('19'); await values('', '');
      await tax.fill('1.57'); await values('1.57', '17.43');
      await editor.getByText('人工填写', { exact: true }).waitFor();
      await page.getByRole('button', { name: '关闭费用明细详情', exact: true }).click();
      const savingManual = page.waitForResponse(response => response.url().includes('/claims/save'));
      await page.getByRole('button', { name: '保存草稿', exact: true }).click(); await savingManual;
      assert.equal(savedPayload.items[0].invoiceTaxMeta.taxSource, 'manual');
      await page.getByRole('navigation', { name: '主导航', exact: true }).getByRole('button', { name: /^查询报表/ }).filter({ visible: true }).click();
      await page.getByRole('button', { name: '发票抵扣台账', exact: true }).click();
      const table = page.getByRole('table', { name: '发票抵扣台账', exact: true });
      const reportRow = table.locator('tbody tr').filter({ hasText: 'ISOLATED-RAIL-19' });
      await reportRow.waitFor();
      assert.match(await reportRow.innerText(), /17\.43/); assert.match(await reportRow.innerText(), /1\.57/);
      const downloading = page.waitForEvent('download');
      await page.getByRole('button', { name: '导出 CSV', exact: true }).click();
      const csv = await readFile(await (await downloading).path(), 'utf8');
      assert.match(csv, /17\.43/); assert.match(csv, /1\.57/);
    } else if (['electronic', 'preview'].includes(scenario)) {
      await values('1.98', '22.02');
      const occurrence = editor.getByLabel(/费用发生日期/);
      const issued = editor.getByLabel(/^开票日期/);
      assert.equal(await occurrence.inputValue(), '2026-10-28');
      assert.equal(await issued.inputValue(), '2026-10-30');
      await issued.fill('2026-11-01');
      assert.equal(await occurrence.inputValue(), '2026-10-28');
      await occurrence.fill('2026-10-30');
      await editor.getByRole('button', { name: '使用出行日期 2026-10-28', exact: true }).click();
      assert.equal(await occurrence.inputValue(), '2026-10-28');
      if (artifacts) await page.screenshot({ path: resolve(artifacts, `${scenario}-${width}.png`) });
      await gross.fill('109'); await values('9', '100');
      await gross.fill('24'); await values('1.98', '22.02');
      await page.getByRole('button', { name: '关闭费用明细详情', exact: true }).click();
      if (scenario === 'preview') {
        await page.getByRole('button', { name: '保存草稿', exact: true }).click();
        await page.getByText(/铁路电子客票自动计算目前仅供预览/).waitFor();
        assert.equal(savedPayload, undefined, 'old servers must not receive new formula provenance');
      } else {
        const saving = page.waitForResponse(response => response.url().includes('/claims/save'));
        await page.getByRole('button', { name: '保存草稿', exact: true }).click(); await saving;
        assert.equal(savedPayload.items[0].taxAmount, 1.98);
        assert.equal(savedPayload.items[0].amountWithoutTax, 22.02);
        assert.equal(savedPayload.items[0].date, '2026-10-28');
        assert.equal(savedPayload.items[0].invoiceDate, '2026-11-01');
        assert.equal(savedPayload.items[0].invoiceTaxMeta.taxSource, 'rail_electronic_formula');
        await row.click(); await values('1.98', '22.02');
        await tax.fill('0'); await values('0', '24');
        await tax.fill(''); await values('', '');
      }
    } else {
      await values(scenario === 'printed' ? '1' : '', scenario === 'printed' ? '18' : '');
      assert.equal(await editor.getByLabel('乘车日期', { exact: true }).count(), 0);
      if (scenario === 'printed') {
        assert.equal(await editor.getByText('票面识别', { exact: true }).count(), 2);
        await gross.fill('109'); await values('1', '18');
      }
      if (scenario === 'legacy') {
        await editor.getByRole('button', { name: '票种', exact: true }).click();
        assert.equal(await page.getByRole('option', { name: '铁路纸质客票', exact: true }).count(), 0);
      }
      if (artifacts) await page.screenshot({ path: resolve(artifacts, `${scenario}-${width}.png`) });
    }
    await context.close();
    console.log(`PASS ${width} ${scenario}: isolated OCR, calculation boundaries, source/amount preservation, compatible controls${paper ? ', save payload and report CSV' : ''}`);
  }
  assert.deepEqual(errors, []);
} finally { await browser.close(); }
console.log('All business/session APIs are isolated fixtures; production data was not read or written.');
