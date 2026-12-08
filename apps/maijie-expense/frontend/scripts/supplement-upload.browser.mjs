import assert from 'node:assert/strict';
import { createRequire } from 'node:module';
import { mkdir } from 'node:fs/promises';
import { EXPENSE_CATEGORY_DEFINITIONS, INVOICE_TITLES } from '../src/data/expenseSeed.js';

const { chromium } = createRequire(import.meta.url)(process.env.PLAYWRIGHT_MODULE || 'playwright');
const origin = process.env.EXPENSE_TEST_ORIGIN;
assert.ok(/^http:\/\/127\.0\.0\.1:\d+$/.test(origin || ''), 'Use a local build with mocked APIs');
const artifacts = process.env.EXPENSE_TEST_ARTIFACT_DIR;
if (artifacts) await mkdir(artifacts, { recursive: true });
const session = { sessionId: 'isolated-supplement-upload', userId: 'tester', name: '隔离测试员', canUseSystemAdmin: true,
  canManageApp: true, expenseDateRangeVersion: 1, expenseRecipientsVersion: 1, expenseAccountingDepartmentVersion: 1,
  expenseCashSubjectVersion: 1, expenseAttributionVersion: 1, invoiceTaxRulesVersion: 4, expenseMatterGroupsVersion: 1,
  expenseAccountingSubjectVersion: 2, expenseCategoryEditVersion: 1, expenseCategoryAmountVersion: 1, expenseAccountingAmountsVersion: 1 };
const department = { deptId: 'test-dept', name: '隔离测试部门' };
const company = INVOICE_TITLES[0];
const image = Buffer.from('iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+a1i8AAAAASUVORK5CYII=', 'base64');
const base = { id: 'supplement-test', recordId: 991, revision: 1, updatedAt: 'v1', claimNumber: 'SUPPLEMENT-TEST',
  status: 'draft', canEdit: true, company: company.name, companyId: String(company.id),
  applicant: session.name, applicantId: session.userId, department: department.name, departmentId: department.deptId,
  bearer: session.name, bearerId: session.userId, bearerDepartment: department.name,
  recipients: [{ id: session.userId, name: session.name }], reason: '补充附件上传验证', cashSubject: 'cash',
  expenseStartDate: '2026-11-23', expenseEndDate: '2026-11-23', travelDays: 1, matterGroups: [], amount: 106,
  items: [{ id: '1', stableId: 'supplement-row', category: '办公用品', calculationCategory: '办公用品', requiresInvoice: true,
    description: '补充附件验证明细', expenseAttribution: 'department', date: '2026-11-23', invoiceDate: '2026-11-23',
    amount: 106, invoiceAmount: 106, amountWithoutTax: 100, taxAmount: 6, deductibleTax: 6,
    invoiceNo: 'SUPPLEMENT-INVOICE', buyerName: company.name, invoiceType: '增值税专用发票',
    receiptFiles: [], routeFiles: [], supplementFiles: [] }] };

async function copyImage(page) {
  await page.evaluate(async () => {
    const canvas = document.createElement('canvas'); canvas.width = 8; canvas.height = 8;
    canvas.getContext('2d').fillRect(0, 0, 8, 8);
    const blob = await new Promise(resolve => canvas.toBlob(resolve, 'image/png'));
    await navigator.clipboard.write([new ClipboardItem({ 'image/png': blob })]);
  });
}

const browser = await chromium.launch({ headless: true, executablePath: process.env.CHROMIUM_PATH,
  args: ['--no-proxy-server', '--host-resolver-rules=MAP * ~NOTFOUND, EXCLUDE 127.0.0.1'] });
let currentPage;
try {
  for (const [width, noInvoice] of [[1440, false], [1024, false], [1024, true], [390, false]]) {
    let stored = structuredClone(base), failNext = true;
    if (noInvoice) Object.assign(stored.items[0], { category: '里程补贴', calculationCategory: '里程补贴',
      requiresInvoice: false, invoiceAmount: 0, amountWithoutTax: null, taxAmount: null, deductibleTax: 0, invoiceType: '' });
    const writes = [], errors = [];
    const context = await browser.newContext({ viewport: { width, height: width < 768 ? 844 : 960 }, locale: 'zh-CN',
      permissions: ['clipboard-read', 'clipboard-write'] });
    await context.addInitScript(value => sessionStorage.setItem('mj_program_login_session', JSON.stringify(value)), session);
    await context.route('**/api/**', async route => {
      const request = route.request(), path = new URL(request.url()).pathname;
      if (path.startsWith('/api/maijie-expense/attachments/')) return route.fulfill({ contentType: 'image/png', body: image });
      let data = { ok: true, items: [], data: [], count: 0 };
      if (path.endsWith('/claims/save')) {
        const form = await new Response(request.postDataBuffer(), { headers: { 'content-type': request.headers()['content-type'] } }).formData();
        const payload = JSON.parse(form.get('payload'));
        const uploads = JSON.parse(form.get('attachments')).map(entry => ({ kind: entry.kind, name: form.get(entry.field).name }));
        writes.push({ payload, uploads });
        if (failNext) { failNext = false; return route.fulfill({ status: 503, json: { error: '隔离保存失败' } }); }
        stored = { ...stored, ...payload, revision: stored.revision + 1, updatedAt: `v${stored.revision + 1}` };
        for (const [index, upload] of uploads.entries()) stored.items[0][upload.kind + 'Files'].push({
          id: index + 101, name: upload.name, size: image.length, type: upload.name.endsWith('.pdf') ? 'application/pdf' : 'image/png',
          url: '/api/maijie-expense/attachments/' + (index + 101) });
        return route.fulfill({ json: { ok: true, item: stored } });
      }
      assert.ok(['GET', 'HEAD'].includes(request.method()) || path.includes('/session'), 'Unexpected business write: ' + path);
      if (path.includes('/session')) data = { ok: true, ...session };
      else if (path.endsWith('/directory')) data = { departments: [department], employees: [{ userId: session.userId, name: session.name, departments: [department] }], orgRevision: 1 };
      else if (path.endsWith('/expense-categories')) data = { data: EXPENSE_CATEGORY_DEFINITIONS, expenseCategoryCatalogVersion: 1 };
      else if (path.endsWith('/invoice-titles')) data = { data: INVOICE_TITLES };
      else if (path.endsWith('/claims') || path.endsWith('/claims/991')) data = { items: [stored], item: stored, count: 1 };
      await route.fulfill({ json: data });
    });
    const page = await context.newPage(); currentPage = page; page.setDefaultTimeout(12000);
    page.on('pageerror', error => errors.push(error.message));
    const detail = page.getByRole('dialog', { name: '费用明细详情', exact: true });
    const openClaim = async () => {
      await page.goto(origin + '/maijie-expense/documents/');
      await page.getByRole('button', { name: '打开SUPPLEMENT-TEST详情', exact: true }).click();
    };
    const openDetail = async () => {
      if (width < 768) await page.getByRole('row').filter({ hasText: '补充附件验证明细' }).click();
      else await page.getByRole('button', { name: '编辑第1条费用', exact: true }).click();
      await detail.waitFor();
    };
    await openClaim(); await openDetail();
    const supporting = detail.getByRole('region', { name: '补充附件', exact: true });
    if (width < 768) {
      assert.equal(await supporting.getByRole('button', { name: '补充附件上传区域', exact: true }).count(), 0);
      const picker = page.waitForEvent('filechooser');
      await supporting.getByRole('button', { name: '上传附件', exact: true }).click();
      await (await picker).setFiles({ name: 'mobile.png', mimeType: 'image/png', buffer: image });
      await supporting.getByRole('button', { name: '查看大图：mobile.png', exact: true }).waitFor();
      assert.deepEqual(errors, []); await context.close(); console.log('PASS mobile: existing supplement picker retained'); continue;
    }
    const zone = supporting.getByRole('button', { name: '补充附件上传区域', exact: true });
    await zone.click(); assert.equal(await zone.getAttribute('aria-pressed'), 'true');
    await copyImage(page); await page.keyboard.press('Control+v');
    const pasted = supporting.getByRole('button', { name: /^查看大图：剪贴板图片-/ });
    await pasted.waitFor();
    const pastedName = (await pasted.getAttribute('aria-label')).replace('查看大图：', '');
    const picker = page.waitForEvent('filechooser');
    await supporting.getByRole('button', { name: '从本地上传', exact: true }).click();
    await (await picker).setFiles({ name: 'local.png', mimeType: 'image/png', buffer: image });
    await supporting.getByRole('button', { name: '查看大图：local.png', exact: true }).waitFor();
    await zone.evaluate(el => {
      const data = new DataTransfer(); data.items.add(new File(['%PDF-isolated'], 'dropped.pdf', { type: 'application/pdf' }));
      el.dispatchEvent(new DragEvent('drop', { bubbles: true, cancelable: true, dataTransfer: data }));
    });
    await supporting.getByRole('button', { name: '预览 PDF：dropped.pdf', exact: true }).waitFor();
    await page.evaluate(() => navigator.clipboard.writeText('仅文本'));
    await zone.focus(); await page.keyboard.press('Control+v');
    await supporting.getByRole('status').filter({ hasText: '剪贴板中没有图片' }).waitFor();
    await page.keyboard.press('Escape');
    assert.equal(await zone.getAttribute('aria-pressed'), 'false');
    assert.equal(await detail.isVisible(), true);
    const description = detail.getByRole('textbox', { name: /费用说明/ });
    await description.fill(''); await description.focus(); await page.keyboard.press('Control+v');
    assert.equal(await description.inputValue(), '仅文本');
    await description.fill('补充附件验证明细');
    if (artifacts) await supporting.screenshot({ path: `${artifacts}/application-${width}-${noInvoice ? 'no-invoice' : 'invoice'}.png` });
    await detail.getByRole('button', { name: '关闭费用明细详情', exact: true }).click();
    await detail.waitFor({ state: 'detached' });
    const save = page.getByRole('button', { name: '保存草稿', exact: true });
    await save.click(); await page.getByText('隔离保存失败', { exact: true }).waitFor();
    await openDetail(); await pasted.waitFor();
    await supporting.getByRole('button', { name: '查看大图：local.png', exact: true }).waitFor();
    await detail.getByRole('button', { name: '关闭费用明细详情', exact: true }).click();
    await detail.waitFor({ state: 'detached' });
    await save.click(); await page.getByText('草稿已保存', { exact: true }).waitFor();
    assert.equal(writes.length, 2);
    assert.deepEqual(writes.at(-1).uploads, [pastedName, 'local.png', 'dropped.pdf'].map(name => ({ kind: 'supplement', name })));
    assert.deepEqual(writes.at(-1).payload.items[0].receiptFiles, []);
    assert.equal(writes.at(-1).payload.items[0].invoiceNo, 'SUPPLEMENT-INVOICE');
    assert.equal(writes.at(-1).payload.items[0].amount, 106);
    assert.equal(writes.at(-1).payload.items[0].invoiceAmount, noInvoice ? 0 : 106);
    await openClaim(); await openDetail();
    await supporting.getByText(pastedName, { exact: true }).waitFor();
    await supporting.getByText('local.png', { exact: true }).waitFor();
    await supporting.getByRole('button', { name: '预览 PDF：dropped.pdf', exact: true }).waitFor();
    assert.equal(await page.evaluate(() => document.documentElement.scrollWidth > innerWidth), false);
    assert.deepEqual(errors, []); await context.close();
    console.log(`PASS application ${width}${noInvoice ? ' no-invoice' : ''}: real Ctrl+V, local picker, drop, text paste, failed save, retry and reopen`);
  }
} catch (error) {
  if (artifacts && currentPage && !currentPage.isClosed()) await currentPage.screenshot({ path: artifacts + '/failure.png', fullPage: true });
  throw error;
} finally { await browser.close(); }
