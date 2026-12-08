import assert from 'node:assert/strict';
import { createRequire } from 'node:module';
import { mkdir } from 'node:fs/promises';
import { EXPENSE_CATEGORY_DEFINITIONS, INVOICE_TITLES } from '../src/data/expenseSeed.js';

const { chromium } = createRequire(import.meta.url)(process.env.PLAYWRIGHT_MODULE || 'playwright');
const origin = process.env.EXPENSE_TEST_ORIGIN || 'http://127.0.0.1:22002';
const artifacts = process.env.EXPENSE_TEST_ARTIFACT_DIR;
if (artifacts) await mkdir(artifacts, { recursive: true });
const AIR = '航空运输电子客票';
const browser = await chromium.launch({ headless: true, executablePath: process.env.CHROMIUM_PATH, args: ['--no-proxy-server', '--host-resolver-rules=MAP * ~NOTFOUND, EXCLUDE 127.0.0.1'] });
const errors = [];
let currentPage;
try {
  for (const [width, mode] of [[1440, 'ocr'], [1024, 'manual'], [390, 'mobile']]) {
    const session = { sessionId: 'air-default-fixture', userId: 'air-test', name: '验证员', canUseSystemAdmin: true, canManageApp: true,
      expenseDateRangeVersion: 1, expenseRecipientsVersion: 1, expenseAttributionVersion: 1, invoiceTaxRulesVersion: 3, expenseMatterGroupsVersion: 1 };
    const department = { deptId: 'air-test-dept', name: '验证部门', managerUserIds: [session.userId] };
    let claim = { id: 'air-draft', recordId: 991, revision: 1, claimNumber: 'AIR-DEFAULT-TEST', status: 'draft', canEdit: true,
      reason: '航空票默认勾选验证', company: INVOICE_TITLES[0].name, companyId: INVOICE_TITLES[0].id, applicant: session.name, applicantId: session.userId,
      department: department.name, bearer: session.name, bearerId: session.userId, bearerDepartment: department.name, bearerDepartmentId: department.deptId,
      recipient: session.name, recipientId: session.userId, expenseStartDate: '2026-11-17', expenseEndDate: '2026-11-17', travelDays: 1,
      date: '2026-11-18', amount: 790, matterGroups: [], items: [{ id: 'line-1', stableId: 'line-1', category: '飞机', description: '航空票', amount: 790,
        invoiceAmount: 790, invoiceType: mode === 'mobile' ? AIR : '增值税电子普通发票', invoiceNo: '', date: '2026-11-17', invoiceDate: '2026-11-17',
        expenseAttribution: 'department', buyerName: INVOICE_TITLES[0].name, requiresInvoice: true, taxAmount: null, amountWithoutTax: null,
        receiptFiles: [{ id: 999, name: '隔离票据.png', type: 'image/png', url: '/api/maijie-expense/attachments/999/download' }], supplementFiles: [], routeFiles: [] }] };
    const context = await browser.newContext({ viewport: { width, height: width < 768 ? 844 : 960 } });
    await context.addInitScript(value => sessionStorage.setItem('mj_program_login_session', JSON.stringify(value)), session);
    let saved, ocrCalls = 0;
    await context.route('**/api/**', async route => {
      const path = new URL(route.request().url()).pathname;
      let data = { ok: true, items: [], data: [], total: 0, count: 0, unreadCount: 0 };
      if (path === '/api/auth/session/validate' || path === '/api/maijie-expense/session/') data = { ok: true, ...session };
      if (path.endsWith('/directory')) data = { ok: true, employees: [{ userId: session.userId, name: session.name, departments: [department] }], departments: [department], orgRevision: 1 };
      if (path.endsWith('/expense-categories')) data = { ok: true, data: EXPENSE_CATEGORY_DEFINITIONS, revision: 1 };
      if (path.endsWith('/invoice-titles')) data = { ok: true, data: INVOICE_TITLES, revision: 1 };
      if (path.endsWith('/claims')) data = { ok: true, items: [claim], count: 1 };
      if (path.endsWith('/claims/991')) data = { ok: true, item: claim };
      if (path.endsWith('/attachments/999/download')) return route.fulfill({ contentType: 'image/png', body: Buffer.from('iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+a9WQAAAAASUVORK5CYII=', 'base64') });
      if (path.endsWith('/ocr/recognize')) {
        ocrCalls++;
        data = { ok: true, status: 'partial', warnings: [], missingFields: ['发票税额'], fields: { invoiceNo: 'AIR-NEW-001', invoiceType: AIR,
          invoiceDate: '2026-11-17', invoiceAmount: 790, taxAmount: null, amountWithoutTax: null, buyerName: INVOICE_TITLES[0].name,
          invoiceTaxMeta: { travelDate: '2026-11-17', otherTax: { invoiceType: AIR, rate: '9', rateSource: 'printed',
            airElectronicConfirmed: false, domesticBusinessConfirmed: false, airTaxableNet: '678.90', airNonTaxable: '50.00' } } } };
      }
      if (path.endsWith('/claims/save')) {
        saved = JSON.parse(route.request().postData().match(/name="payload"\r?\n\r?\n([\s\S]*?)\r?\n--/)[1]);
        claim = { ...claim, ...saved, revision: claim.revision + 1 };
        data = { ok: true, item: claim };
      }
      await route.fulfill({ json: data });
    });
    const page = await context.newPage(); currentPage = page; page.setDefaultTimeout(12000); page.on('pageerror', error => errors.push(error.message));
    const open = async () => {
      await page.goto(origin + '/maijie-expense/documents/');
      await page.getByRole('button', { name: '打开AIR-DEFAULT-TEST详情', exact: true }).click();
      if (width >= 768) {
        await page.getByRole('button', { name: '编辑第1条费用', exact: true }).click();
      } else {
        await page.getByRole('table', { name: '费用明细列表', exact: true }).getByRole('row').filter({ hasText: '航空票' }).click();
      }
    };
    await open();
    const editor = page.getByRole('dialog', { name: '费用明细详情', exact: true });
    const electronic = editor.getByRole('checkbox', { name: /已核对为数电航空电子行程单/ });
    const domestic = editor.getByRole('checkbox', { name: /已确认是本单位员工/ });
    const tax = editor.getByLabel(/^发票税额/), net = editor.getByLabel(/^发票不含税金额/);
    if (mode === 'mobile') {
      assert.equal(await electronic.count(), 0); assert.equal(await domestic.count(), 0);
      assert.equal(await tax.inputValue(), ''); assert.equal(await net.inputValue(), '');
    } else {
      if (mode === 'manual') {
        await editor.getByRole('button', { name: '票种', exact: true }).click();
        await page.getByRole('option', { name: AIR, exact: true }).click();
      } else {
        await editor.getByRole('button', { name: '识别发票', exact: true }).click();
        await page.waitForFunction(() => [...document.querySelectorAll('input')].some(input => input.value === 'AIR-NEW-001'));
      }
      assert.equal(await electronic.isChecked(), true); assert.equal(await domestic.isChecked(), true);
      if (mode === 'ocr') {
        assert.equal(await tax.inputValue(), '61.1'); assert.equal(await net.inputValue(), '728.9');
        if (artifacts) await editor.screenshot({ path: `${artifacts}/air-defaults-${width}.png` });
        for (const checkbox of [electronic, domestic]) {
          await checkbox.uncheck(); assert.equal(await tax.inputValue(), ''); assert.equal(await net.inputValue(), '');
          await checkbox.check(); assert.equal(await tax.inputValue(), '61.1'); assert.equal(await net.inputValue(), '728.9');
        }
      }
      await domestic.uncheck();
      await editor.getByRole('button', { name: '关闭费用明细详情', exact: true }).click();
      const response = page.waitForResponse(res => res.url().endsWith('/claims/save'));
      await page.getByRole('button', { name: '保存草稿', exact: true }).click(); await response;
      assert.equal(saved.items[0].invoiceTaxMeta.otherTax.airElectronicConfirmed, true);
      assert.equal(saved.items[0].invoiceTaxMeta.otherTax.domesticBusinessConfirmed, false);
      await open(); assert.equal(await electronic.isChecked(), true); assert.equal(await domestic.isChecked(), false);
      if (mode === 'ocr') {
        for (let attempt = 0; attempt < 2; attempt++) {
          const response = page.waitForResponse(res => res.url().endsWith('/ocr/recognize'));
          await editor.getByRole('button', { name: '识别发票', exact: true }).click(); await response;
          await editor.getByRole('button', { name: '识别发票', exact: true }).waitFor();
          assert.equal(await domestic.isChecked(), false); assert.equal(await tax.inputValue(), '');
        }
        assert.equal(ocrCalls, 3);
      }
    }
    await context.close(); console.log(`PASS ${width} ${mode}: defaults, calculation, explicit choices and mocked persistence`);
  }
  assert.deepEqual(errors, []);
} catch (error) {
  if (currentPage && !currentPage.isClosed()) {
    console.error((await currentPage.locator('body').innerText()).slice(-6500));
    if (artifacts) await currentPage.screenshot({ path: `${artifacts}/failure.png` });
  }
  throw error;
} finally { await browser.close(); }
console.log('All APIs mocked; no production records read or changed.');
