import assert from 'node:assert/strict';
import { createRequire } from 'node:module';
import { mkdir } from 'node:fs/promises';
import { EXPENSE_CATEGORY_DEFINITIONS, INVOICE_TITLES } from '../src/data/expenseSeed.js';

const { chromium } = createRequire(import.meta.url)(process.env.PLAYWRIGHT_MODULE || 'playwright');
const origin = process.env.EXPENSE_TEST_ORIGIN || 'http://127.0.0.1:17914';
const artifacts = process.env.EXPENSE_TEST_ARTIFACT_DIR || '/tmp/expense-item-upload-20261116';
const browser = await chromium.launch({ headless: true, executablePath: process.env.CHROMIUM_PATH, args: ['--no-proxy-server', '--host-resolver-rules=MAP * ~NOTFOUND, EXCLUDE 127.0.0.1'] });
const errors = [];
const session = { userId: 'sections-fixture', name: '隔离验证员', canUseSystemAdmin: true, canManageApp: true, invoiceTaxRulesVersion: 3, expenseAttributionVersion: 1 };
const department = { deptId: 'sections-dept', name: '隔离验证组' };
await mkdir(artifacts, { recursive: true });

async function fixture(width) {
  const context = await browser.newContext({ viewport: { width, height: width === 390 ? 844 : 960 }, permissions: ["clipboard-read", "clipboard-write"] });
  await context.addInitScript(value => sessionStorage.setItem('mj_program_login_session', JSON.stringify(value)), session);
  const item = { id: 'item-1', stableId: 'item-1', category: '差旅费', requiresInvoice: true, date: '2026-11-01', invoiceDate: '2026-11-02',
    invoiceType: '增值税电子普通发票', invoiceNo: 'ISOLATED-ORIGINAL', amount: 106, invoiceAmount: 106, taxAmount: null, amountWithoutTax: null,
    description: '隔离测试费用', recognitionStatus: 'recognized', buyerName: INVOICE_TITLES[0].name,
    receiptFiles: [{ id: 991, name: '原始票据.pdf', type: 'application/pdf', url: '/api/maijie-expense/claims/991/attachments/991' }], supplementFiles: [], routeFiles: [] };
  const claim = { id: 'sections-draft', recordId: 991, revision: 1, claimNumber: 'ISOLATED-SECTIONS', status: 'draft', canEdit: true,
    reason: '隔离板块验证', company: INVOICE_TITLES[0].name, companyId: INVOICE_TITLES[0].id,
    applicant: session.name, applicantId: session.userId, department: department.name,
    bearer: session.name, bearerId: session.userId, bearerDepartment: department.name, bearerDepartmentId: department.deptId,
    recipient: session.name, recipientId: session.userId, travelDays: 1, date: '2026-11-16', amount: 130,
    items: [item, { ...item, id: 'item-2', stableId: 'item-2', invoiceNo: 'ISOLATED-DUPLICATE', receiptFiles: [] }] };
  let ocrMode = 'success', ocrCount = 0, downloads = 0, savePayload, hold, release;
  const filenames = [];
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
      filenames.push(route.request().postDataBuffer().toString().match(/filename="([^"]+)"/)?.[1]);
      if (hold) await hold;
      if (ocrMode === 'failure') return route.fulfill({ status: 500, json: { error: '隔离识别失败，请重试' } });
      data = { ok: true, status: 'recognized', warnings: [], missingFields: [], fields: {
        invoiceNo: ocrMode === 'duplicate' ? 'ISOLATED-DUPLICATE' : 'ISOLATED-RAIL', invoiceDate: '2026-11-03', invoiceAmount: 24,
        invoiceType: '铁路电子客票', category: '高铁票', buyerName: INVOICE_TITLES[0].name,
        itemSummary: '识别返回的说明', invoiceTaxMeta: { travelDate: '2026-11-01' },
      } };
    }
    if (path.endsWith('/claims/save')) {
      savePayload = JSON.parse(route.request().postData().match(/name="payload"\r?\n\r?\n([\s\S]*?)\r?\n--/)[1]);
      return route.fulfill({ status: 500, json: { error: '隔离保存失败，检查保留输入' } });
    }
    await route.fulfill({ json: data });
  });
  const page = await context.newPage();
  page.setDefaultTimeout(15000);
  page.on('pageerror', error => errors.push(error.message));
  await page.goto(origin + '/maijie-expense/documents/');
  await page.getByRole('button', { name: '打开ISOLATED-SECTIONS详情', exact: true }).click();
  await page.getByRole('table', { name: '费用明细列表', exact: true }).getByRole('row').filter({ hasText: 'ISOLATED-ORIGINAL' }).click();
  return { page, context, editor: page.getByRole('dialog', { name: '费用明细详情', exact: true }), setMode: value => { ocrMode = value; }, counts: () => ({ ocrCount, downloads }), payload: () => savePayload, filenames, pause: () => { hold = new Promise(resolve => { release = resolve; }); }, resume: () => { release(); hold = null; } };
}

async function copyImage(page) {
  await page.evaluate(async () => {
    const canvas = document.createElement('canvas'); canvas.width = 320; canvas.height = 180;
    const ctx = canvas.getContext('2d'); ctx.fillStyle = '#eff6ff'; ctx.fillRect(0, 0, 320, 180);
    ctx.fillStyle = '#2563eb'; ctx.font = '24px sans-serif'; ctx.fillText('Clipboard receipt', 24, 90);
    const blob = await new Promise(resolve => canvas.toBlob(resolve, 'image/png'));
    await navigator.clipboard.write([new ClipboardItem({ 'image/png': blob })]);
  });
}
const png = Buffer.from('iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+a1i8AAAAASUVORK5CYII=', 'base64');
try {
  for (const width of [1440, 1024, 768, 390]) {
    const { page, context, editor, filenames, counts, pause, resume } = await fixture(width);
    if (width < 768) {
      assert.equal(await editor.getByRole('button', { name: '原始票据上传区域', exact: true }).count(), 0);
      assert.equal(await editor.getByRole('button', { name: '识别发票', exact: true }).count(), 0);
      const receipt = editor.getByRole('region', { name: '原始票据', exact: true });
      await receipt.locator('input[type="file"]').setInputFiles({ name: '手机票据.png', mimeType: 'image/png', buffer: png });
      await receipt.getByRole('button', { name: '查看大图：手机票据.png', exact: true }).waitFor();
      assert.equal(await editor.getByRole('textbox', { name: /发票号码/ }).isEditable(), true);
      const position = await receipt.boundingBox(), fields = await editor.getByLabel(/发票号码/).boundingBox();
      assert.ok(position.y > fields.y, 'mobile original attachment position retained');
      await page.screenshot({ path: `${artifacts}/mobile-${width}.png` });
      await context.close(); console.log('PASS 390: mobile file upload and editable invoice fields retained.'); continue;
    }
    const invoice = editor.getByRole('region', { name: '发票信息', exact: true });
    const receipt = invoice.getByRole('region', { name: '原始票据', exact: true });
    const zone = receipt.getByRole('button', { name: '原始票据上传区域', exact: true });
    assert.equal(await receipt.count(), 1, 'exactly one receipt attachment section');
    const top = await receipt.boundingBox(), fields = await invoice.getByLabel(/开票日期/).boundingBox();
    assert.ok(top.y + top.height <= fields.y, 'receipt upload and saved originals are above invoice fields');
    assert.equal(await receipt.getByRole('button', { name: '识别发票', exact: true }).count(), 1);
    let pickers = 0; page.on('filechooser', () => { pickers++; });
    await zone.click();
    assert.equal(pickers, 0, 'click selects without opening local file dialog');
    assert.equal(await zone.getAttribute('aria-pressed'), 'true');
    await copyImage(page);
    await page.keyboard.press('Control+v');
    await receipt.getByRole('button', { name: /^查看大图：剪贴板图片-/ }).waitFor();
    assert.equal(counts().ocrCount, 0, 'paste stages the file before explicit recognition');
    assert.match(await invoice.getByRole('button', { name: '选择待识别票据', exact: true }).innerText(), /剪贴板图片-/);
    pause();
    await receipt.getByRole('button', { name: '识别发票', exact: true }).click();
    await receipt.getByRole('button', { name: '识别中…', exact: true }).waitFor();
    assert.equal(await zone.isDisabled(), true);
    assert.equal(await receipt.getByRole('button', { name: '从本地上传', exact: true }).isDisabled(), true);
    await zone.evaluate(el => {
      const data = new DataTransfer(); data.items.add(new File(['blocked'], 'busy.png', { type: 'image/png' }));
      el.dispatchEvent(new DragEvent('drop', { bubbles: true, cancelable: true, dataTransfer: data }));
      el.dispatchEvent(new ClipboardEvent('paste', { bubbles: true, cancelable: true, clipboardData: data }));
    });
    assert.equal(await receipt.getByText('busy.png', { exact: true }).count(), 0);
    resume();
    await receipt.getByRole('button', { name: '识别发票', exact: true }).waitFor();
    assert.match(filenames[0], /^剪贴板图片-.*\.png$/);
    assert.equal(await invoice.getByLabel(/发票号码/).inputValue(), 'ISOLATED-RAIL');
    const picker = page.waitForEvent('filechooser');
    await receipt.getByRole('button', { name: '从本地上传', exact: true }).click();
    await (await picker).setFiles({ name: '本地票据.png', mimeType: 'image/png', buffer: png });
    await receipt.getByRole('button', { name: '查看大图：本地票据.png', exact: true }).waitFor();
    assert.match(await invoice.getByRole('button', { name: '选择待识别票据', exact: true }).innerText(), /本地票据/);
    await zone.evaluate(el => {
      const data = new DataTransfer(); data.items.add(new File(['%PDF-isolated'], '拖拽票据.pdf', { type: 'application/pdf' }));
      el.dispatchEvent(new DragEvent('drop', { bubbles: true, cancelable: true, dataTransfer: data }));
    });
    await receipt.getByRole('button', { name: '预览 PDF：拖拽票据.pdf', exact: true }).waitFor();
    await receipt.getByRole('button', { name: '识别发票', exact: true }).click();
    await page.waitForFunction(() => [...document.querySelectorAll('button')].some(el => el.textContent.trim() === '识别发票' && !el.disabled));
    assert.equal(filenames[1], '拖拽票据.pdf', 'newly dropped original is selected for recognition');
    await page.evaluate(() => navigator.clipboard.writeText('只有文字'));
    await zone.focus(); await page.keyboard.press('Control+v');
    await receipt.getByRole('status').filter({ hasText: '剪贴板中没有图片' }).waitFor();
    await page.keyboard.press('Escape');
    assert.equal(await zone.getAttribute('aria-pressed'), 'false');
    assert.equal(await editor.isVisible(), true, 'Escape first clears upload selection');
    const description = editor.getByRole('textbox', { name: /费用说明/ });
    await description.fill(''); await description.focus(); await page.keyboard.press('Control+v');
    assert.equal(await description.inputValue(), '只有文字', 'text paste still edits its field');
    await copyImage(page); await page.keyboard.press('Control+v');
    assert.equal(await receipt.getByRole('button', { name: /^查看大图：剪贴板图片-/ }).count(), 1, 'image paste outside upload region is ignored');
    await receipt.getByRole('button', { name: '移除：本地票据.png', exact: true }).click();
    const confirmation = page.getByRole('dialog', { name: '确认移除附件', exact: true });
    await confirmation.getByRole('button', { name: '取消', exact: true }).click();
    assert.equal(await receipt.getByRole('button', { name: '查看大图：本地票据.png', exact: true }).count(), 1);
    await editor.getByRole('separator', { name: '调整费用明细抽屉宽度' }).press('Home');
    await zone.click();
    assert.equal(await editor.evaluate(el => el.scrollWidth > el.clientWidth || [...el.querySelectorAll('.expense-field-section')].some(section => section.scrollWidth > section.clientWidth)), false);
    await page.screenshot({ path: `${artifacts}/narrow-selected-${width}.png` });
    await editor.getByRole('separator', { name: '调整费用明细抽屉宽度' }).press('Enter');
    await zone.click(); await page.screenshot({ path: `${artifacts}/top-selected-${width}.png` });
    await context.close();
    console.log(`PASS ${width}: top placement, real Ctrl+V, local picker, drop, newest original recognition, busy guard, text paste, Escape, removal and narrow layout.`);
  }
  assert.deepEqual(errors, []);
  console.log('All business APIs mocked; no production records changed.');
} finally { await browser.close(); }
