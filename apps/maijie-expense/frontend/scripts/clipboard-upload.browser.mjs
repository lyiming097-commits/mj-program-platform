import assert from 'node:assert/strict';
import { createRequire } from 'node:module';
import { mkdir } from 'node:fs/promises';
import { EXPENSE_CATEGORY_DEFINITIONS, INVOICE_TITLES } from '../src/data/expenseSeed.js';

const { chromium } = createRequire(import.meta.url)(process.env.PLAYWRIGHT_MODULE || 'playwright');
const origin = process.env.EXPENSE_TEST_ORIGIN || 'http://127.0.0.1:17914';
const artifacts = process.env.EXPENSE_TEST_ARTIFACT_DIR || '/tmp/expense-clipboard-20261116';
const browser = await chromium.launch({ headless: true, executablePath: process.env.CHROMIUM_PATH, args: ['--no-proxy-server'] });
const session = { userId: 'clipboard-fixture', name: '隔离验证员', canUseSystemAdmin: true, canManageApp: true, invoiceTaxRulesVersion: 3, expenseAttributionVersion: 1 };
const department = { deptId: 'clipboard-dept', name: '隔离验证组' };
const errors = [];
await mkdir(artifacts, { recursive: true });

async function fixture(width) {
  const context = await browser.newContext({ viewport: { width, height: width < 768 ? 844 : 1000 }, permissions: ['clipboard-read', 'clipboard-write'] });
  await context.addInitScript(value => sessionStorage.setItem('mj_program_login_session', JSON.stringify(value)), session);
  let recognized = 0, hold, release;
  const filenames = [];
  await context.route('**/api/**', async route => {
    const path = new URL(route.request().url()).pathname;
    let data = { ok: true, items: [], data: [], total: 0, count: 0, unreadCount: 0 };
    if (['/api/auth/session/validate', '/api/maijie-expense/session/'].includes(path)) data = { ok: true, ...session };
    if (path.endsWith('/directory')) data = { ok: true, employees: [{ userId: session.userId, name: session.name, departments: [department] }], departments: [department], orgRevision: 1 };
    if (path.endsWith('/expense-categories')) data = { ok: true, data: EXPENSE_CATEGORY_DEFINITIONS, revision: 1 };
    if (path.endsWith('/invoice-titles')) data = { ok: true, data: INVOICE_TITLES, revision: 1 };
    if (path.endsWith('/ocr/recognize')) {
      const index = ++recognized;
      filenames.push(route.request().postDataBuffer().toString().match(/filename="([^"]+)"/)?.[1]);
      if (hold) await hold;
      data = { ok: true, status: 'recognized', warnings: [], missingFields: [], fields: {
        invoiceNo: `CLIPBOARD-${index}`, invoiceDate: '2026-11-15', invoiceAmount: 106, amountWithoutTax: 100, taxAmount: 6,
        taxRate: '6%', invoiceType: '增值税电子普通发票', category: '交通费', buyerName: INVOICE_TITLES[0].name,
        invoiceTaxMeta: { travelDate: index === 1 ? '2026-11-12' : '' },
      } };
    }
    await route.fulfill({ json: data });
  });
  const page = await context.newPage();
  page.setDefaultTimeout(15000);
  page.on('pageerror', error => errors.push(error.message));
  await page.goto(origin + '/maijie-expense/');
  await page.getByRole('button', { name: '确认申请信息，开始上传', exact: true }).waitFor();
  await page.waitForFunction(() => !document.querySelector('[aria-label="费用承担人"]')?.disabled);
  await page.getByRole('textbox', { name: /报销事由/ }).fill('隔离剪贴板验证');
  await page.getByRole('spinbutton', { name: /出差天数/ }).fill('1');
  await page.getByRole('button', { name: '确认申请信息，开始上传', exact: true }).click();
  return { context, page, zone: page.getByRole('button', { name: '票据上传区域', exact: true }), count: () => recognized, filenames,
    pause: () => { hold = new Promise(resolve => { release = resolve; }); }, resume: () => { release(); hold = null; } };
}

async function copyImage(page, color = 'red') {
  await page.evaluate(async color => {
    const canvas = document.createElement('canvas'); canvas.width = 8; canvas.height = 8;
    const ctx = canvas.getContext('2d'); ctx.fillStyle = color; ctx.fillRect(0, 0, 8, 8);
    const blob = await new Promise(resolve => canvas.toBlob(resolve, 'image/png'));
    await navigator.clipboard.write([new ClipboardItem({ 'image/png': blob })]);
  }, color);
}

async function settled(page, count) {
  await page.getByText(`共 ${count} 条费用`, { exact: true }).waitFor();
  await page.waitForFunction(() => document.querySelector('[aria-label="票据上传区域"]')?.getAttribute('aria-busy') === 'false');
}

try {
  for (const width of [1440, 1024, 390]) {
    const { context, page, zone, count, filenames, pause, resume } = await fixture(width);
    if (width < 768) {
      assert.equal(await zone.getAttribute('aria-pressed'), null);
      assert.equal(await page.getByText(/点击选中此区域/).count(), 0);
      const picker = page.waitForEvent('filechooser');
      await zone.click();
      await (await picker).setFiles({ name: 'mobile.png', mimeType: 'image/png', buffer: Buffer.from('isolated-mobile-fixture') });
      await settled(page, 1);
      assert.equal(count(), 1);
      await page.screenshot({ path: `${artifacts}/mobile-${width}.png` });
      await context.close();
      console.log('PASS 390: tap still opens the file picker; no desktop selection UI.');
      continue;
    }
    let pickers = 0;
    page.on('filechooser', () => { pickers++; });
    await copyImage(page);
    await page.keyboard.press('Control+v');
    await page.waitForTimeout(150);
    assert.equal(count(), 0, 'unselected clipboard paste does not upload');
    await zone.click();
    assert.equal(await zone.getAttribute('aria-pressed'), 'true');
    assert.equal(pickers, 0, 'click selects the zone without opening a dialog');
    await page.screenshot({ path: `${artifacts}/selected-${width}.png` });
    pause();
    await page.keyboard.press('Control+v');
    await page.waitForFunction(() => document.querySelector('[aria-label="票据上传区域"]')?.getAttribute('aria-busy') === 'true');
    await page.waitForFunction(() => [...document.querySelectorAll('td')].some(cell => cell.textContent.includes('识别中')));
    await copyImage(page, 'blue');
    await page.keyboard.press('Control+v');
    await page.waitForTimeout(150);
    assert.equal(count(), 1, 'paste while recognition is running is ignored');
    resume();
    await settled(page, 1);
    assert.match(filenames[0], /\.png$/);
    const table = page.getByRole('table', { name: '费用明细列表', exact: true });
    await table.getByRole('row').filter({ hasText: 'CLIPBOARD-1' }).getByText('2026-11-12', { exact: true }).waitFor();
    await copyImage(page);
    await page.keyboard.press('Control+v');
    await page.getByRole('region', { name: '重复票据核对' }).waitFor();
    await settled(page, 1);
    assert.equal(count(), 1, 'same image content is deduplicated before OCR');

    // Browsers expose one OS image at a time; DataTransfer covers multi-image and MIME normalization.
    await zone.evaluate(async element => {
      const transfer = new DataTransfer();
      for (const [color, type] of [['green', 'image/png'], ['yellow', 'image/jpeg']]) {
        const canvas = document.createElement('canvas'); canvas.width = 8; canvas.height = 8;
        const ctx = canvas.getContext('2d'); ctx.fillStyle = color; ctx.fillRect(0, 0, 8, 8);
        const blob = await new Promise(resolve => canvas.toBlob(resolve, type));
        transfer.items.add(new File([blob], 'image', { type }));
      }
      transfer.items.add('copied page text', 'text/plain');
      element.dispatchEvent(new ClipboardEvent('paste', { clipboardData: transfer, bubbles: true, cancelable: true }));
    });
    await settled(page, 3);
    assert.equal(count(), 3);
    assert.match(filenames[2], /\.jpg$/);
    await page.evaluate(() => navigator.clipboard.writeText('只复制了文字'));
    await page.keyboard.press('Control+v');
    await page.getByRole('status').filter({ hasText: '剪贴板中没有图片' }).waitFor();
    assert.equal(count(), 3);

    await table.getByRole('row').filter({ hasText: 'CLIPBOARD-3' }).click();
    assert.equal(await zone.getAttribute('aria-pressed'), 'false');
    const editor = page.getByRole('dialog', { name: '费用明细详情', exact: true });
    const date = editor.getByLabel(/费用发生日期/);
    assert.equal(await date.inputValue(), '', 'issue date is not used when no departure date was recognized');
    await date.fill('2026-11-10');
    const description = editor.getByRole('textbox', { name: /费用说明/ });
    await description.fill('');
    await page.evaluate(() => navigator.clipboard.writeText('手动填写费用说明'));
    await description.focus();
    await page.keyboard.press('Control+v');
    assert.equal(await description.inputValue(), '手动填写费用说明', 'normal text paste stays in the focused input');
    await copyImage(page, 'purple');
    await page.keyboard.press('Control+v');
    await page.waitForTimeout(150);
    assert.equal(count(), 3, 'paste in another input never uploads an image');
    await editor.getByRole('button', { name: '关闭费用明细详情', exact: true }).click();
    await zone.focus();
    assert.equal(await zone.getAttribute('aria-pressed'), 'true', 'keyboard focus selects the zone');
    await page.keyboard.press('Escape');
    assert.equal(await zone.getAttribute('aria-pressed'), 'false');
    const picker = page.waitForEvent('filechooser');
    await page.getByRole('button', { name: '上传票据/excel', exact: true }).click();
    await (await picker).setFiles({ name: 'picker.pdf', mimeType: 'application/pdf', buffer: Buffer.from('%PDF-isolated-picker') });
    await settled(page, 4);
    await zone.evaluate(element => {
      const transfer = new DataTransfer();
      transfer.items.add(new File(['%PDF-isolated-drop'], 'drop.pdf', { type: 'application/pdf' }));
      element.dispatchEvent(new DragEvent('drop', { bubbles: true, cancelable: true, dataTransfer: transfer }));
    });
    await settled(page, 5);
    assert.equal(count(), 5);
    assert.ok(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth));
    await page.screenshot({ path: `${artifacts}/completed-${width}.png` });
    await context.close();
    console.log(`PASS ${width}: native Ctrl+V, selection/blur/Escape, busy guard, deduplication, multi-image MIME handling, normal text paste, picker/drop and editable missing departure date.`);
  }
  assert.deepEqual(errors, []);
  console.log('All business APIs mocked. No production records read or written.');
} finally { await browser.close(); }
