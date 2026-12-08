import assert from 'node:assert/strict';
import { mkdir, writeFile } from 'node:fs/promises';
import { browser, open } from './finance-review-groups.browser.mjs';

const artifacts = process.env.EXPENSE_TEST_ARTIFACT_DIR;
if (artifacts) await mkdir(artifacts, { recursive: true });
const results = []; let lastPage;
const button = (scope, name) => scope.getByRole('button', { name, exact: true });
const detail = page => page.getByRole('dialog', { name: '费用详情 · 高铁票', exact: true });
const row = (page, n) => page.getByRole('row', { name: `第${n}条费用：高铁票`, exact: true });
const file = (id, name, type = 'image/png') => ({ id, name, type, url: '/api/maijie-expense/detail-fixture/' + id });
function pdf() {
  const content = 'BT /F1 20 Tf 30 100 Td (Isolated invoice preview) Tj ET';
  const objects = ['<< /Type /Catalog /Pages 2 0 R >>', '<< /Type /Pages /Kids [3 0 R 4 0 R] /Count 2 >>',
    ...[1, 2].map(() => '<< /Type /Page /Parent 2 0 R /MediaBox [0 0 400 200] /Resources << /Font << /F1 5 0 R >> >> /Contents 6 0 R >>'),
    '<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>', `<< /Length ${content.length} >>\nstream\n${content}\nendstream`];
  let out = '%PDF-1.4\n'; const offsets = [0];
  objects.forEach((value, i) => { offsets.push(Buffer.byteLength(out)); out += `${i + 1} 0 obj\n${value}\nendobj\n`; });
  const start = Buffer.byteLength(out);
  out += `xref\n0 7\n0000000000 65535 f \n${offsets.slice(1).map(n => String(n).padStart(10, '0') + ' 00000 n \n').join('')}trailer\n<< /Size 7 /Root 1 0 R >>\nstartxref\n${start}\n%%EOF`;
  return Buffer.from(out);
}
try {
  const seed = await open(1440); const items = structuredClone(seed.stored.items.slice(0, 6)); await seed.context.close();
  items.forEach(item => { item.matterGroupId = 'm1'; item.receiptFiles = []; });
  items[0].receiptFiles = [file('image', '隔离发票.png'), file('pdf', '两页发票.pdf', 'application/pdf'), file('slow', '延迟发票.png')];
  items[2].supplementFiles = [file('attachment', '证明附件.png')];
  items[3].receiptFiles = [{ ...file('missing', '缺失原件.png'), available: false }];
  items[4].receiptFiles = [file('xml', '发票.xml', 'application/xml')];
  items[5].receiptFiles = [file('retry', '重试发票.png')];
  for (const width of [1732, 1440, 1024]) {
    const env = await open(width, 'finance-review', 'finance', true, 'standard', { claim: { items: structuredClone(items) } });
    const { page, context } = env; lastPage = page;
    const png = Buffer.from(await page.evaluate(() => {
      const canvas = document.createElement('canvas'); canvas.width = 800; canvas.height = 500;
      const c = canvas.getContext('2d'); c.fillStyle = '#fff'; c.fillRect(0, 0, 800, 500);
      c.strokeStyle = '#8c5b4f'; c.lineWidth = 2; c.strokeRect(24, 24, 752, 452);
      c.fillStyle = '#8c5b4f'; c.font = '28px sans-serif'; c.fillText('ISOLATED RECEIPT', 250, 75);
      c.font = '18px sans-serif'; c.fillText('Invoice preview test', 50, 130);
      c.fillText('Amount 110.00     Tax 10.00', 50, 190);
      [230, 290, 350, 410].forEach(y => { c.beginPath(); c.moveTo(24, y); c.lineTo(776, y); c.stroke(); });
      return canvas.toDataURL('image/png').split(',')[1];
    }), 'base64');
    await page.evaluate(() => {
      const create = URL.createObjectURL.bind(URL), revoke = URL.revokeObjectURL.bind(URL);
      window.__previewUrls = new Set();
      URL.createObjectURL = blob => { const url = create(blob); if (/^(image\/|application\/pdf)/.test(blob.type)) window.__previewUrls.add(url); return url; };
      URL.revokeObjectURL = url => { window.__previewUrls.delete(url); revoke(url); };
    });
    let failed = false, releaseSlow;
    let slowStarted;
    const slowRequested = new Promise(resolve => { slowStarted = resolve; });
    await context.route('**/detail-fixture/**', async route => {
      const id = new URL(route.request().url()).pathname.split('/').at(-1);
      if (id === 'slow') { slowStarted(); await new Promise(resolve => { releaseSlow = resolve; }); }
      if (id === 'retry' && !failed) { failed = true; return route.fulfill({ status: 503, json: { error: '隔离原件暂时不可读' } }); }
      return route.fulfill({ contentType: id === 'pdf' ? 'application/pdf' : id === 'xml' ? 'application/xml' : 'image/png', body: id === 'pdf' ? pdf() : id === 'xml' ? '<invoice />' : png });
    });
    const trigger = button(page, '查看高铁票费用详情'); await trigger.click();
    const dialog = detail(page); await dialog.waitFor();
    await page.getByRole('img', { name: '隔离发票.png', exact: true }).waitFor();
    await page.waitForFunction(el => el.getBoundingClientRect().right <= innerWidth + 1, await dialog.locator('.platform-detail-drawer-panel').elementHandle());
    const bounds = await dialog.evaluate(el => {
      const left = el.querySelector('.expense-finance-detail-left').getBoundingClientRect();
      const right = el.querySelector('.expense-finance-detail-right').getBoundingClientRect();
      return { left: left.x, leftRight: left.right, right: right.x, rightRight: right.right, rightWidth: right.width, width: innerWidth, scrollWidth: document.documentElement.scrollWidth };
    });
    assert.ok(bounds.left >= 0 && bounds.right >= bounds.leftRight - 1 && bounds.rightWidth > 400 && bounds.rightRight <= width + 1 && bounds.scrollWidth <= width + 1, JSON.stringify(bounds));
    assert.equal(await page.getByRole('table', { name: '财务复审费用类型汇总', exact: true }).count(), 0, 'Underlying drawer is inert and hidden to accessibility');
    assert.equal(await row(page, 1).getAttribute('aria-selected'), 'true');
    await button(dialog, '放大图片').click(); assert.equal(await dialog.locator('img').evaluate(el => el.style.width), '150%');
    await button(dialog, '适应窗口').click();
    await page.waitForFunction(el => el.getBoundingClientRect().width <= el.parentElement.clientWidth + 1, await dialog.locator('img').elementHandle());
    if (artifacts) await page.screenshot({ path: `${artifacts}/detail-${width}.png` });
    await button(dialog, '查看原件 2：两页发票.pdf').click();
    await dialog.getByRole('img', { name: '两页发票.pdf 第 1 页', exact: true }).waitFor();
    await button(dialog.getByLabel('PDF 预览：两页发票.pdf', { exact: true }), '下一页').click(); await dialog.getByRole('img', { name: '两页发票.pdf 第 2 页', exact: true }).waitFor();
    await button(dialog, '放大 PDF').click(); await button(dialog, '适应窗口').click();
    const expand = button(dialog, '打开原件大图预览'); await expand.click();
    const large = page.getByRole('dialog', { name: '高铁票 · 电子发票', exact: true }); await large.waitFor();
    await large.getByRole('img', { name: '两页发票.pdf 第 1 页', exact: true }).waitFor();
    await page.keyboard.press('Escape'); await large.waitFor({ state: 'hidden' }); await dialog.waitFor();
    await page.waitForFunction(el => document.activeElement === el, await expand.elementHandle());
    await row(page, 2).focus(); await page.keyboard.press('Enter');
    assert.equal(await row(page, 2).getAttribute('aria-selected'), 'true'); await dialog.getByText('该费用暂无原件', { exact: true }).waitFor();
    assert.ok(await expand.isDisabled());
    await row(page, 3).focus(); await page.keyboard.press('Space');
    assert.equal(await button(dialog, '附件（1）').getAttribute('aria-pressed'), 'true');
    await dialog.getByRole('img', { name: '证明附件.png', exact: true }).waitFor();
    await button(dialog, '电子发票（0）').click(); await dialog.getByText('该费用暂无原件', { exact: true }).waitFor();
    await row(page, 4).getByRole('cell').first().click(); await dialog.getByText('原件已缺失', { exact: true }).waitFor();
    await row(page, 5).getByRole('cell').first().click(); await dialog.getByText('此文件格式暂不支持在线预览', { exact: true }).waitFor();
    const download = dialog.getByRole('link', { name: '下载第 5 笔 · 电子发票：发票.xml', exact: true });
    const downloaded = page.waitForEvent('download'); await download.click(); assert.equal((await downloaded).suggestedFilename(), '发票.xml');
    await row(page, 6).getByRole('cell').first().click(); await dialog.getByRole('alert').getByText('原件读取失败', { exact: true }).waitFor();
    await button(dialog, '重新加载').click(); await dialog.getByRole('img', { name: '重试发票.png', exact: true }).waitFor();
    if (width === 1440) {
      await row(page, 1).getByRole('cell').first().click();
      await button(dialog, '查看原件 3：延迟发票.png').click(); await slowRequested;
      await dialog.getByRole('status').getByText('正在读取原件…', { exact: true }).waitFor();
      await row(page, 3).getByRole('cell').first().click();
      await dialog.getByRole('img', { name: '证明附件.png', exact: true }).waitFor();
      releaseSlow(); await page.evaluate(() => new Promise(resolve => requestAnimationFrame(() => requestAnimationFrame(resolve))));
      assert.equal(await dialog.getByRole('img', { name: '延迟发票.png', exact: true }).count(), 0);
      await row(page, 6).getByRole('cell').first().click();
    }
    // Returning from a nested item drawer must preserve the selected row and focus.
    const itemTrigger = button(row(page, 6), '查看第6条费用详情'); await itemTrigger.click();
    const nested = page.getByRole('dialog', { name: '费用明细详情', exact: true }); await nested.waitFor();
    assert.equal(await detail(page).count(), 0); await button(nested, '关闭费用明细详情').click(); await dialog.waitFor();
    assert.equal(await row(page, 6).getAttribute('aria-selected'), 'true'); await page.waitForFunction(el => document.activeElement === el, await itemTrigger.elementHandle());
    const releaseWrite = env.holdNextWrite(); await button(row(page, 6), '标记第6条费用已阅').click();
    assert.ok(await button(dialog, '关闭复审费用详情').isDisabled()); await page.keyboard.press('Escape'); assert.ok(await dialog.isVisible());
    releaseWrite(); await button(row(page, 6), '取消第6条费用已阅').waitFor();
    // Keyboard navigation stays in the current drawer.
    await button(dialog, '关闭复审费用详情').focus(); await page.keyboard.press('Shift+Tab');
    assert.ok(await dialog.evaluate(el => el.contains(document.activeElement)));
    await page.keyboard.press('Escape'); await dialog.waitFor({ state: 'hidden' }); await page.waitForFunction(el => document.activeElement === el, await trigger.elementHandle());
    assert.equal(await page.evaluate(() => window.__previewUrls.size), 0, 'Closing releases preview object URLs');
    assert.equal(env.writes.length, 1); assert.match(env.writes[0].path, /items\/1006\/review$/); assert.deepEqual(env.errors, []);
    results.push({ width, splitLayout: true, rowKeyboardSelection: true, imageZoom: true, pdfPagesAndZoom: true, selectedFileLargePreview: true, attachmentAndEmptyStates: true, missingAndUnsupported: true, download: true, retry: true, nestedFocusAndEscape: true, busyProtection: true, releasedObjectUrls: true, stalePreviewBlocked: width === 1440 });
    await context.close();
  }
  if (artifacts) await writeFile(`${artifacts}/results.json`, JSON.stringify(results, null, 2));
  console.log(JSON.stringify(results));
} catch (error) {
  if (artifacts && lastPage && !lastPage.isClosed()) { await lastPage.screenshot({ path: `${artifacts}/failure.png` }); await writeFile(`${artifacts}/failure.html`, await lastPage.content()); }
  throw error;
} finally { await browser.close(); }
