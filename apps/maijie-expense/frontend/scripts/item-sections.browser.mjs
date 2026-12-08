import assert from 'node:assert/strict';
import { createRequire } from 'node:module';
import { mkdir } from 'node:fs/promises';
import { EXPENSE_CATEGORY_DEFINITIONS, INVOICE_TITLES } from '../src/data/expenseSeed.js';

const { chromium } = createRequire(import.meta.url)(process.env.PLAYWRIGHT_MODULE || 'playwright');
const origin = process.env.EXPENSE_TEST_ORIGIN || 'http://127.0.0.1:17914';
const artifacts = process.env.EXPENSE_TEST_ARTIFACT_DIR || '/tmp/expense-item-sections-20261116';
const browser = await chromium.launch({ headless: true, executablePath: process.env.CHROMIUM_PATH, args: ['--no-proxy-server', '--host-resolver-rules=MAP * ~NOTFOUND, EXCLUDE 127.0.0.1'] });
const errors = [];
const session = { userId: 'sections-fixture', name: '隔离验证员', canUseSystemAdmin: true, canManageApp: true, invoiceTaxRulesVersion: 3, expenseAttributionVersion: 1, expenseDateRangeVersion: 1, expenseRecipientsVersion: 1, expenseMatterGroupsVersion: 1 };
const department = { deptId: 'sections-dept', name: '隔离验证组' };
await mkdir(artifacts, { recursive: true });

async function fixture(width) {
  const context = await browser.newContext({ viewport: { width, height: width === 390 ? 844 : 960 } });
  await context.addInitScript(value => sessionStorage.setItem('mj_program_login_session', JSON.stringify(value)), session);
  const item = { id: 'item-1', stableId: 'item-1', category: '差旅费', requiresInvoice: true, date: '2026-11-01', invoiceDate: '2026-11-02',
    invoiceType: '增值税电子普通发票', invoiceNo: 'ISOLATED-ORIGINAL', amount: 106, invoiceAmount: 106, taxAmount: null, amountWithoutTax: null,
    description: '隔离测试费用', recognitionStatus: 'recognized', buyerName: INVOICE_TITLES[0].name,
    receiptFiles: [{ id: 991, name: '原始票据.pdf', type: 'application/pdf', url: '/api/maijie-expense/claims/991/attachments/991' }], supplementFiles: [{ id: 992, name: '补充证明.pdf', type: 'application/pdf' }], routeFiles: [] };
  let claim = { id: 'sections-draft', recordId: 991, revision: 1, claimNumber: 'ISOLATED-SECTIONS', status: 'draft', canEdit: true,
    reason: '隔离板块验证', company: INVOICE_TITLES[0].name, companyId: INVOICE_TITLES[0].id,
    applicant: session.name, applicantId: session.userId, department: department.name,
    bearer: session.name, bearerId: session.userId, bearerDepartment: department.name, bearerDepartmentId: department.deptId,
    recipient: session.name, recipientId: session.userId, travelDays: 1, expenseStartDate: '2026-10-25', expenseEndDate: '2026-10-25', date: '2026-11-16', amount: 130,
    items: [item, { ...item, id: 'item-2', stableId: 'item-2', invoiceNo: 'ISOLATED-DUPLICATE', receiptFiles: [] }] };
  let ocrMode = 'success', ocrCount = 0, downloads = 0, savePayload, saveSuccess = false;
  await context.route('**/api/**', async route => {
    const path = new URL(route.request().url()).pathname;
    let data = { ok: true, items: [], data: [], total: 0, count: 0, unreadCount: 0 };
    if (['/api/auth/session/validate', '/api/maijie-expense/session/'].includes(path)) data = { ok: true, ...session };
    if (path.endsWith('/directory')) data = { ok: true, employees: [{ userId: session.userId, name: session.name, departments: [department] }], departments: [department], orgRevision: 1 };
    if (path.endsWith('/expense-categories')) data = { ok: true, data: EXPENSE_CATEGORY_DEFINITIONS, revision: 1 };
    if (path.endsWith('/invoice-titles')) data = { ok: true, data: INVOICE_TITLES, revision: 1 };
    if (path === '/api/maijie-expense/claims') data = { ok: true, items: [claim], count: 1 };
    if (path === '/api/maijie-expense/claims/991') data = { ok: true, item: claim };
    if (path.endsWith('/attachments/991')) { downloads++; return route.fulfill({ contentType: 'application/pdf', body: '%PDF-isolated-receipt' }); }
    if (path.endsWith('/ocr/recognize')) {
      ocrCount++;
      if (ocrMode === 'failure') return route.fulfill({ status: 500, json: { error: '隔离识别失败，请重试' } });
      if (ocrMode === 'partial') return route.fulfill({ json: { ok: true, status: 'partial', fields: { invoiceNo: 'NEW-PARTIAL' }, missingFields: ['buyerName'], warnings: [] } });
      data = { ok: true, status: 'recognized', warnings: [], missingFields: [], fields: {
        invoiceNo: ocrMode === 'duplicate' ? 'ISOLATED-DUPLICATE' : 'ISOLATED-RAIL', invoiceDate: '2026-11-03', invoiceAmount: 24,
        invoiceType: '铁路电子客票', category: '高铁票', buyerName: INVOICE_TITLES[0].name,
        itemSummary: '识别返回的说明', invoiceTaxMeta: { travelDate: '2026-11-01' },
      } };
    }
    if (path.endsWith('/claims/save')) {
      savePayload = JSON.parse(route.request().postData().match(/name="payload"\r?\n\r?\n([\s\S]*?)\r?\n--/)[1]);
      if (saveSuccess) { claim = { ...claim, ...savePayload, revision: claim.revision + 1 }; return route.fulfill({ json: { ok: true, item: claim } }); }
      return route.fulfill({ status: 500, json: { error: '隔离保存失败，检查保留输入' } });
    }
    await route.fulfill({ json: data });
  });
  const page = await context.newPage();
  page.setDefaultTimeout(15000);
  page.on('pageerror', error => errors.push(error.message));
  await page.goto(origin + '/maijie-expense/documents/');
  await page.getByRole('button', { name: '打开ISOLATED-SECTIONS详情', exact: true }).click();
  if (width < 768) await page.getByRole('table', { name: '费用明细列表', exact: true }).getByRole('row').filter({ hasText: 'ISOLATED-ORIGINAL' }).click();
  else await page.getByRole('button', { name: '编辑第1条费用', exact: true }).click();
  return { setSaveSuccess: value => { saveSuccess = value; }, page, context, editor: page.getByRole('dialog', { name: '费用明细详情', exact: true }), setMode: value => { ocrMode = value; }, counts: () => ({ ocrCount, downloads }), payload: () => savePayload };
}

async function select(page, scope, name, value) {
  await scope.getByRole(name === '费用归属' ? 'combobox' : 'button', { name, exact: true }).click();
  await page.getByRole('option', { name: value === '部门费用' ? /^部门费用 · / : value, exact: true }).click();
  await page.getByRole('listbox', { name, exact: true }).waitFor({ state: 'hidden' });
}

try {
  for (const width of [1440, 1024, 390]) {
    const { page, context, editor, setMode, counts, payload, setSaveSuccess } = await fixture(width);
    const invoiceNo = editor.getByRole('textbox', { name: /发票号码/ });
    if (width === 390) {
      assert.equal(await editor.getByRole('region', { name: '费用信息', exact: true }).count(), 0);
      assert.equal(await invoiceNo.isEditable(), true);
      assert.equal(await editor.getByRole('button', { name: '识别发票', exact: true }).count(), 0);
      await invoiceNo.fill('MOBILE-MANUAL');
      await page.screenshot({ path: `${artifacts}/mobile-${width}.png` });
      await context.close();
      console.log('PASS 390: original mobile field order and manual input retained.');
      continue;
    }
    const expense = editor.getByRole('region', { name: '费用信息', exact: true });
    const invoice = editor.getByRole('region', { name: '发票信息', exact: true });
    assert.equal(await expense.isVisible(), true);
    assert.equal(await invoice.isVisible(), true);
    const a = await expense.boundingBox(), b = await invoice.boundingBox();
    assert.ok(b.y >= a.y + a.height + 12 && Math.abs(a.width - b.width) < 2, 'both panels directly visible in vertical order');
    for (const name of [/开票日期/, /发票号码/, /发票价税合计/, /^发票不含税金额/, /^发票税额/, /购买方名称/]) {
      assert.equal(await invoice.getByLabel(name).isEditable(), false, `${name} is read-only`);
    }
    await expense.getByLabel(/费用发生日期/).fill('2026-10-25');
    await expense.getByRole('spinbutton', { name: /报销金额/ }).fill('80');
    await expense.getByRole('textbox', { name: /费用说明/ }).fill('保留手工填写的费用说明');
    await select(page, expense, '费用归属', '部门费用');
    await select(page, invoice, '票面税率／征收率', '6%');
    assert.equal(await invoice.getByLabel(/^发票税额/).inputValue(), '6');
    assert.equal(await invoice.getByLabel(/^发票不含税金额/).inputValue(), '100');
    await select(page, invoice, '票面税率／征收率', '13%');
    assert.equal(await invoice.getByLabel(/^发票税额/).inputValue(), '12.19');
    await editor.locator('.expense-item-platform-body').evaluate(element => { element.scrollTop = 0; });
    await page.screenshot({ path: `${artifacts}/sections-${width}.png` });
    await invoice.getByRole('button', { name: '识别发票', exact: true }).click();
    await page.waitForFunction(() => [...document.querySelectorAll('input')].some(element => element.value === 'ISOLATED-RAIL'));
    assert.equal(await invoice.getByLabel(/^发票税额/).inputValue(), '1.98');
    assert.equal(await invoice.getByLabel(/^发票不含税金额/).inputValue(), '22.02');
    assert.equal(await expense.getByLabel(/费用发生日期/).inputValue(), '2026-10-25');
    assert.equal(await expense.getByLabel(/报销金额/).inputValue(), '80');
    assert.equal(await expense.getByLabel(/费用说明/).inputValue(), '保留手工填写的费用说明');
    assert.equal(counts().downloads, 1);
    setMode('failure');
    await invoice.getByRole('button', { name: '识别发票', exact: true }).click();
    await editor.getByRole('status').filter({ hasText: '隔离识别失败' }).waitFor();
    assert.equal(await invoiceNo.inputValue(), 'ISOLATED-RAIL');
    setMode('duplicate');
    await invoice.getByRole('button', { name: '识别发票', exact: true }).click();
    await editor.getByRole('status').filter({ hasText: /与第 2 条费用重复/ }).waitFor();
    assert.equal(await invoiceNo.inputValue(), 'ISOLATED-RAIL');
    setMode('success');
    await invoice.locator('input[type="file"][accept=".pdf,.ofd,.jpg,.jpeg,.png"]').setInputFiles({ name: '本地票据.pdf', mimeType: 'application/pdf', buffer: Buffer.from('%PDF-local-fixture') });
    await select(page, invoice, '选择待识别票据', '本地票据.pdf');
    await invoice.getByRole('button', { name: '识别发票', exact: true }).click();
    await editor.getByRole('status').filter({ hasText: /重复|失败|正在识别/ }).waitFor({ state: 'hidden' });
    assert.equal(counts().ocrCount, 4);
    assert.equal(counts().downloads, 3, 'local file recognition does not download a server attachment');
    await editor.getByRole('separator', { name: '调整费用明细抽屉宽度' }).press('Home');
    const overflow = await editor.evaluate(element => element.scrollWidth > element.clientWidth || [...element.querySelectorAll('.expense-field-section')].some(section => section.scrollWidth > section.clientWidth));
    assert.equal(overflow, false, 'narrow drawer wraps fields without horizontal overflow');
    await page.screenshot({ path: `${artifacts}/narrow-${width}.png` });
    await editor.getByRole('button', { name: '关闭费用明细详情', exact: true }).click();
    await page.getByRole('button', { name: '保存草稿', exact: true }).click();
    await page.getByRole('alert').getByText('隔离保存失败，检查保留输入', { exact: true }).waitFor();
    assert.equal(payload().items[0].taxAmount, 1.98);
    assert.equal(payload().items[0].amount, 80);
    assert.equal(payload().items[0].description, '保留手工填写的费用说明');
    await page.getByRole('button', { name: '编辑第1条费用', exact: true }).click();
    const confirmRemoval = page.getByRole('dialog', { name: '确认移除附件', exact: true });
    await editor.getByRole('button', { name: '移除：补充证明.pdf', exact: true }).click();
    await confirmRemoval.getByRole('button', { name: '确认移除', exact: true }).click();
    assert.equal(await invoiceNo.inputValue(), 'ISOLATED-RAIL', 'supplement deletion does not reset the receipt');
    await invoice.getByRole('button', { name: '移除：本地票据.pdf', exact: true }).click();
    await confirmRemoval.getByRole('button', { name: '取消', exact: true }).click();
    assert.equal(await invoiceNo.inputValue(), 'ISOLATED-RAIL', 'cancelled deletion preserves invoice data');
    await invoice.getByRole('button', { name: '移除：本地票据.pdf', exact: true }).click();
    await confirmRemoval.getByRole('button', { name: '确认移除', exact: true }).click();
    const assertEmpty = async () => {
      for (const field of [/开票日期/, /发票号码/, /发票价税合计/, /^发票不含税金额/, /^发票税额/, /购买方名称/]) assert.equal(await invoice.getByLabel(field).inputValue(), '', String(field));
      assert.equal(await expense.getByLabel(/报销金额/).inputValue(), '80');
      assert.equal(await expense.getByLabel(/费用说明/).inputValue(), '保留手工填写的费用说明');
    };
    await assertEmpty();
    assert.equal(await invoice.getByRole('button', { name: '识别发票', exact: true }).isEnabled(), true, 'remaining receipt can be recognized again');
    await invoice.getByRole('button', { name: '识别发票', exact: true }).click();
    await page.waitForFunction(() => [...document.querySelectorAll('input')].some(element => element.value === 'ISOLATED-RAIL'));
    await invoice.getByRole('button', { name: '移除：原始票据.pdf', exact: true }).click();
    await confirmRemoval.getByRole('button', { name: '确认移除', exact: true }).click();
    await assertEmpty();
    assert.equal(await invoice.getByRole('button', { name: '识别发票', exact: true }).isDisabled(), true);
    await page.screenshot({ path: `${artifacts}/receipt-cleared-${width}.png` });
    await editor.getByRole('button', { name: '关闭费用明细详情', exact: true }).click();
    setSaveSuccess(true);
    await page.getByRole('button', { name: '保存草稿', exact: true }).click();
    await page.getByRole('button', { name: '保存草稿', exact: true }).waitFor();
    assert.equal(payload().items[0].invoiceNo, '');
    assert.deepEqual(payload().items[0].receiptFiles, []);
    assert.equal(payload().items[0].invoiceTaxMeta.otherTax.rate, '');
    assert.equal(payload().items[0].invoiceTaxMeta.travelDate, '');
    await page.goto(origin + '/maijie-expense/documents/');
    await page.getByRole('button', { name: '打开ISOLATED-SECTIONS详情', exact: true }).click();
    await page.getByRole('button', { name: '编辑第1条费用', exact: true }).click();
    await assertEmpty();
    await invoice.locator('input[type="file"][accept=".pdf,.ofd,.jpg,.jpeg,.png"]').setInputFiles({ name: '新票据.pdf', mimeType: 'application/pdf', buffer: Buffer.from('%PDF-new-fixture') });
    setMode('partial');
    await invoice.getByRole('button', { name: '识别发票', exact: true }).click();
    await page.waitForFunction(() => [...document.querySelectorAll('input')].some(element => element.value === 'NEW-PARTIAL'));
    assert.equal(await invoice.getByLabel(/购买方名称/).inputValue(), '', 'missing new buyer cannot inherit the old buyer');
    assert.equal(await invoice.getByLabel(/^发票税额/).inputValue(), '');
    setMode('success');
    await invoice.getByRole('button', { name: '识别发票', exact: true }).click();
    await page.waitForFunction(() => [...document.querySelectorAll('input')].some(element => element.value === 'ISOLATED-RAIL'));
    assert.equal(await invoice.getByLabel(/^发票税额/).inputValue(), '1.98');
    assert.equal(await invoice.getByLabel(/^发票不含税金额/).inputValue(), '22.02');
    await editor.getByRole('button', { name: '关闭费用明细详情', exact: true }).click();
    await page.getByRole('button', { name: '新增一行', exact: true }).click();
    await page.getByRole('button', { name: '编辑第3条费用', exact: true }).click();
    assert.equal(await editor.getByRole('region', { name: '费用信息', exact: true }).isVisible(), true);
    assert.equal(await editor.getByRole('region', { name: '发票信息', exact: true }).isVisible(), true);
    assert.equal(await editor.getByRole('button', { name: '识别发票', exact: true }).isDisabled(), true);
    assert.equal(await editor.getByLabel(/发票号码/).isEditable(), false);
    await editor.getByRole('button', { name: '关闭费用明细详情', exact: true }).click();
    assert.equal(await page.getByRole('button', { name: '添加自驾补贴', exact: true }).count(), 0);
    await page.getByRole('button', { name: '新增一行', exact: true }).click();
    await select(page, page, '第4条费用的费用类型', '里程补贴');
    await page.getByRole('button', { name: '编辑第4条费用', exact: true }).click();
    await editor.getByLabel(/实际里程/).fill('100');
    assert.equal(await editor.getByLabel(/报销金额/).inputValue(), '45');
    assert.equal(await editor.getByRole('region', { name: '附件信息', exact: true }).isVisible(), true);
    assert.equal(await editor.getByRole('region', { name: '发票信息', exact: true }).count(), 0);
    await page.screenshot({ path: `${artifacts}/mileage-${width}.png` });
    await context.close();
    console.log(`PASS ${width}: stacked panels, read-only invoice fields, rate calculation, stored/local OCR, failure/duplicate protection, editable expense preservation and payload.`);
  }
  assert.deepEqual(errors, []);
} finally { await browser.close(); }
