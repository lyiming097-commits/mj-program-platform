import assert from 'node:assert/strict';
import { createRequire } from 'node:module';
import { mkdir } from 'node:fs/promises';
import { EXPENSE_CATEGORY_DEFINITIONS, INVOICE_TITLES } from '../src/data/expenseSeed.js';

const { chromium } = createRequire(import.meta.url)(process.env.PLAYWRIGHT_MODULE || 'playwright');
const origin = process.env.EXPENSE_TEST_ORIGIN || 'http://127.0.0.1:22878';
assert.ok(/^http:\/\/127\.0\.0\.1:\d+$/.test(origin), 'Use a local build with mocked APIs');
const artifacts = process.env.EXPENSE_TEST_ARTIFACT_DIR;
if (artifacts) await mkdir(artifacts, { recursive: true });

const session = { sessionId: 'isolated-attachments', userId: 'reviewer', name: '隔离审核员', canManageApp: true };
const department = { deptId: 'product', name: '产品部', managerUserIds: ['reviewer'] };
const company = INVOICE_TITLES[0];
const image = Buffer.from('iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+a9WQAAAAASUVORK5CYII=', 'base64');
const invoiceType = '增值税电子普通发票';
function attachment(id, name) {
  return { id, name, size: image.length, type: 'image/png', url: '/api/maijie-expense/attachments/' + id };
}
function file(name) {
  return { name, mimeType: 'image/png', buffer: image };
}
async function copyImage(page) {
  await page.evaluate(async () => {
    const canvas = document.createElement('canvas'); canvas.width = 8; canvas.height = 8;
    canvas.getContext('2d').fillRect(0, 0, 8, 8);
    const blob = await new Promise(resolve => canvas.toBlob(resolve, 'image/png'));
    await navigator.clipboard.write([new ClipboardItem({ 'image/png': blob })]);
  });
}
const base = {
  id: 'attachment-test', recordId: 991, revision: 1, claimNumber: 'ATTACHMENT-TEST',
  reason: '隔离附件验证', company: company.name, companyId: String(company.id),
  applicant: '申请员', applicantId: 'applicant', department: department.name, departmentId: department.deptId,
  bearer: '隔离审核员', bearerDepartment: department.name, date: '2026-11-18', amount: 20, status: 'finance',
  expenseStartDate: '2026-11-18', expenseEndDate: '2026-11-18', travelDays: 1,
  currentNode: '财务初审', currentNodeId: 'finance', submissionRound: 1, canApprove: true, canAmend: true,
  approvalItemEditSupported: true, expenseItemFieldEditVersion: 2, approvalFinanceEditVersion: 1, expenseAccountingDepartmentVersion: 1,
  itemReviewSupported: true, matterGroups: [], comments: [],
  timeline: [{ id: 'finance', label: '财务初审', type: 'approval', owner: session.name, state: 'current' }],
  items: [{
    id: '1', stableId: 'item-1', category: '打车', requiresInvoice: true, expenseAttribution: 'department',
    description: '隔离费用说明', date: '2026-11-18', amount: 20, invoiceAmount: 30, invoiceNo: 'ORIGINAL',
    invoiceDate: '2026-11-18', buyerName: company.name, invoiceType, taxAmount: 1, amountWithoutTax: 29,
    recognitionStatus: 'recognized', receiptFiles: [attachment(11, '原发票.png')],
    supplementFiles: [attachment(21, '原附件.png')], routeFiles: [],
    reviewItemVersion: 'v1', review: { reviewed: true, version: 1 },
  }],
};

function multipart(body, field) {
  const json = body.match(new RegExp('name="' + field + '"\\r\\n\\r\\n([^\\r\\n]+)\\r\\n'));
  assert.ok(json, 'missing multipart field ' + field);
  return JSON.parse(json[1]);
}

const browser = await chromium.launch({ headless: true, executablePath: process.env.CHROMIUM_PATH,
  args: ['--no-proxy-server', '--host-resolver-rules=MAP * ~NOTFOUND, EXCLUDE 127.0.0.1'] });
let lastPage;
try {
  for (const width of [1440, 1024, 390]) {
    let stored = structuredClone(base);
    let saveFailure = true;
    let ocrFailure = true;
    const writes = [];
    const errors = [];
    const context = await browser.newContext({ viewport: { width, height: 920 }, locale: 'zh-CN', permissions: ['clipboard-read', 'clipboard-write'] });
    await context.routeWebSocket("**", socket => socket.send(JSON.stringify({ type: "connected" })));
    await context.addInitScript(value => sessionStorage.setItem('mj_program_login_session', JSON.stringify(value)), session);
    await context.route('**/api/**', async route => {
      const request = route.request();
      const path = new URL(request.url()).pathname;
      let data = { ok: true, items: [], data: [], count: 0 };
      if (path.startsWith('/api/maijie-expense/attachments/')) {
        return route.fulfill({ contentType: 'image/png', body: image });
      }
      if (path.endsWith('/ocr/recognize')) {
        if (ocrFailure) return route.fulfill({ status: 422, json: { error: '隔离票据识别失败' } });
        return route.fulfill({ json: { ok: true, status: 'recognized', confidence: 0.99, fields: {
          invoiceType, invoiceNo: 'REPLACEMENT', invoiceDate: '2026-11-19', invoiceAmount: 40,
          amountWithoutTax: 39, taxAmount: 1, buyerName: company.name, itemSummary: 'OCR 不应覆盖已填说明',
        } } });
      }
      if (path.endsWith('/items/1/amend')) {
        const raw = request.postData();
        const payload = multipart(raw, 'payload');
        const attachments = multipart(raw, 'attachments');
        const uploads = attachments.map(entry => {
          const parts = raw.match(new RegExp('name="' + entry.field + '"; filename="([^"]+)"'));
          assert.ok(parts, 'missing uploaded file');
          return { kind: entry.kind, name: parts[1] };
        });
        writes.push({ payload, uploads });
        if (saveFailure) return route.fulfill({ status: 500, json: { error: '隔离保存失败，可重试' } });
        assert.equal(payload.revision, stored.revision);
        assert.equal(payload.itemVersion, stored.items[0].reviewItemVersion);
        assert.equal(payload.nodeId, 'finance');
        assert.equal(payload.editField, "files");
        const { receiptData, ...fileChanges } = structuredClone(payload.items[0]);
        const item = { ...stored.items[0], ...fileChanges, ...receiptData, reviewItemVersion: 'v' + (stored.revision + 1), review: { reviewed: false } };
        uploads.forEach(({ kind, name }, index) => item[kind + 'Files'].push(attachment(100 + 10 * stored.revision + index, name)));
        stored = { ...stored, revision: stored.revision + 1, items: [item] };
        return route.fulfill({ json: { ok: true, item: stored } });
      }
      if (path.includes('/session')) data = { ok: true, ...session };
      else if (path.endsWith('/directory')) data = { ok: true, departments: [department], employees: [], orgRevision: 1 };
      else if (path.endsWith('/expense-categories')) data = { ok: true, data: EXPENSE_CATEGORY_DEFINITIONS, expenseCategoryCatalogVersion: EXPENSE_CATEGORY_DEFINITIONS[0].catalogVersion };
      else if (path.endsWith('/invoice-titles')) data = { ok: true, data: INVOICE_TITLES };
      else if (path.endsWith('/approvals')) data = { ok: true, items: [stored], count: 1 };
      else if (path.endsWith('/claims/991')) data = { ok: true, item: stored };
      else assert.ok(['GET', 'HEAD'].includes(request.method()), 'unhandled business write: ' + path);
      await route.fulfill({ json: data });
    });
    const page = await context.newPage();
    lastPage = page;
    page.setDefaultTimeout(12000);
    page.on('pageerror', error => errors.push(error.message));
    const openApproval = async () => {
      await page.goto(origin + '/maijie-expense/approvals/');
      await page.getByRole('button', { name: '打开ATTACHMENT-TEST审批详情', exact: true }).click();
    };
    await openApproval();
    const detailButton = page.getByRole('button', { name: '查看第1条费用详情', exact: true });
    if (width < 768) {
      await page.getByRole('heading', { name: '报销基本信息', exact: true }).waitFor();
      assert.equal(await detailButton.count(), 0);
      assert.equal(await page.getByRole('button', { name: '保存票证和附件', exact: true }).count(), 0);
      await context.close();
      console.log('PASS mobile: approval layout has no desktop editing controls.');
      continue;
    }
    const detail = page.getByRole('dialog', { name: '费用明细详情', exact: true });
    for (const [label, name] of [['电子发票', '原发票.png'], ['附件', '原附件.png']]) {
      const link = page.getByRole('button', { name: `查看第1条费用的${label}${label === '电子发票' ? '，共1份' : ''}`, exact: true });
      await link.click();
      const preview = page.getByRole('dialog', { name: `打车 · ${label}`, exact: true });
      await preview.getByRole('img', { name, exact: true }).waitFor();
      assert.equal(await preview.getByText(label === '电子发票' ? '原附件.png' : '原发票.png', { exact: true }).count(), 0);
      await page.keyboard.press('Escape'); await preview.waitFor({ state: 'detached' });
      assert.equal(await link.evaluate(el => el === document.activeElement), true);
    }
    assert.equal(writes.length, 0, 'file column previews remain read-only');
    const remove = async (section, name) => {
      await section.getByRole('button', { name: '移除：' + name, exact: true }).click();
      await page.getByRole('dialog', { name: '确认移除附件', exact: true }).getByRole('button', { name: '确认移除', exact: true }).click();
    };

    await detailButton.click();
    const receipts = detail.getByRole('region', { name: '原始票据', exact: true });
    const supporting = detail.getByRole('region', { name: '补充附件', exact: true });
    const save = detail.getByRole('button', { name: '保存票证和附件', exact: true });
    assert.equal(await detail.getByRole('button', { name: /^修改(电子票证|附件)$/ }).count(), 0);
    assert.equal(await save.count(), 0, 'opening detail must not start an edit');
    const chooseFile = page.waitForEvent('filechooser');
    await supporting.getByRole('button', { name: '从本地上传', exact: true }).click();
    await (await chooseFile).setFiles(file('discard.png'));
    await supporting.getByText('discard.png', { exact: true }).waitFor();
    await detail.getByRole('button', { name: '关闭费用明细详情', exact: true }).click();
    const discardDialog = page.getByRole('alertdialog', { name: '是否放弃修改', exact: true });
    await discardDialog.getByRole('button', { name: '继续编辑', exact: true }).click();
    await supporting.getByText('discard.png', { exact: true }).waitFor();
    await detail.getByRole('button', { name: '不保存', exact: true }).click();
    await discardDialog.getByRole('button', { name: '确认放弃', exact: true }).click();
    await supporting.getByText('discard.png', { exact: true }).waitFor({ state: 'detached' });
    assert.equal(writes.length, 0);

    await remove(supporting, '原附件.png');
    await supporting.locator('input[type="file"]').setInputFiles(file('supplement.png'));
    const zone = supporting.getByRole('button', { name: '补充附件上传区域', exact: true });
    await zone.click();
    assert.equal(await zone.getAttribute('aria-pressed'), 'true');
    await copyImage(page); await page.keyboard.press('Control+v');
    const pasted = supporting.getByRole('button', { name: /^查看大图：剪贴板图片-/ });
    await pasted.waitFor();
    const pastedName = (await pasted.getAttribute('aria-label')).replace('查看大图：', '');
    assert.equal(await receipts.getByRole('button', { name: /^查看大图：剪贴板图片-/ }).count(), 0);
    await page.evaluate(() => navigator.clipboard.writeText('只有文字'));
    await zone.focus(); await page.keyboard.press('Control+v');
    await supporting.getByRole('status').filter({ hasText: '剪贴板中没有图片' }).waitFor();
    await page.keyboard.press('Escape');
    assert.equal(await zone.getAttribute('aria-pressed'), 'false');
    assert.equal(await detail.isVisible(), true);
    if (artifacts) await supporting.screenshot({ path: artifacts + '/supplement-' + width + '.png' });
    await save.click();
    await detail.getByRole('alert').filter({ hasText: '隔离保存失败' }).waitFor();
    await supporting.getByText('supplement.png', { exact: true }).waitFor();
    await supporting.getByText(pastedName, { exact: true }).waitFor();
    saveFailure = false;
    await save.click();
    await save.waitFor({ state: 'detached' });
    assert.equal(writes[0].payload.operationKey, writes[1].payload.operationKey, 'retry keeps the operation key');
    assert.deepEqual(writes[1].uploads, [{ kind: 'supplement', name: 'supplement.png' }, { kind: 'supplement', name: pastedName }]);
    assert.equal(writes[1].payload.items[0].receiptFiles, undefined);
    assert.equal(stored.items[0].receiptFiles[0].id, 11);
    assert.deepEqual(writes[1].payload.items[0].supplementFiles, []);
    await supporting.getByText('supplement.png', { exact: true }).waitFor();

    await remove(receipts, '原发票.png');
    assert.equal(await detail.getByLabel('发票号码').inputValue(), '');
    await receipts.locator('input[type="file"]').setInputFiles(file('replacement.png'));
    const recognize = receipts.getByRole('button', { name: '识别发票', exact: true });
    await recognize.click();
    await detail.getByRole('alert').filter({ hasText: '隔离票据识别失败' }).waitFor();
    assert.equal(await detail.getByLabel('发票号码').inputValue(), '');
    ocrFailure = false;
    await recognize.click();
    await page.waitForFunction(() => Array.from(document.querySelectorAll('input')).some(input => input.value === 'REPLACEMENT'));
    if (artifacts) await detail.screenshot({ path: artifacts + '/invoice-' + width + '.png' });
    await save.click();
    await save.waitFor({ state: 'detached' });
    assert.deepEqual(writes[2].uploads, [{ kind: 'receipt', name: 'replacement.png' }]);
    assert.equal(writes[2].payload.items[0].receiptData.invoiceNo, 'REPLACEMENT');
    assert.equal(writes[2].payload.items[0].description, undefined);
    assert.equal(stored.items[0].description, '隔离费用说明');
    assert.equal(writes[2].payload.items[0].amount, undefined);
    assert.equal(stored.items[0].amount, 20);
    assert.equal(writes[2].payload.items[0].supplementFiles, undefined);
    assert.equal(stored.items[0].supplementFiles[0].name, 'supplement.png');
    assert.equal(stored.items[0].supplementFiles[1].name, pastedName);
    await receipts.getByText('replacement.png', { exact: true }).waitFor();
    assert.equal(writes.length, 3);

    stored = { ...stored, canAmend: false, canApprove: false };
    await openApproval();
    await detailButton.click();
    await detail.getByText('replacement.png', { exact: true }).waitFor();
    assert.equal(await detail.getByRole('button', { name: '识别发票', exact: true }).count(), 0);
    assert.equal(await detail.locator('input[type="file"]').count(), 0);
    assert.equal(await detail.getByRole('button', { name: '补充附件上传区域', exact: true }).count(), 0);
    await detail.getByRole('region', { name: '补充附件', exact: true }).getByText(pastedName, { exact: true }).waitFor();
    assert.deepEqual(errors, []);
    await context.close();
    console.log('PASS ' + width + ': isolated amend, replacement OCR, retry, discard and readonly access.');
  }
} catch (error) {
  if (artifacts && lastPage && !lastPage.isClosed()) await lastPage.screenshot({ path: artifacts + '/failure.png' });
  throw error;
} finally {
  await browser.close();
}
