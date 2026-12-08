import assert from 'node:assert/strict';
import { createRequire } from 'node:module';
import { mkdir } from 'node:fs/promises';
import { EXPENSE_CATEGORY_DEFINITIONS, INVOICE_TITLES } from '../src/data/expenseSeed.js';

const { chromium } = createRequire(import.meta.url)(process.env.PLAYWRIGHT_MODULE || 'playwright');
const origin = process.env.EXPENSE_TEST_ORIGIN || 'http://127.0.0.1:17914';
const artifacts = process.env.EXPENSE_TEST_ARTIFACT_DIR;
const browser = await chromium.launch({ executablePath: process.env.CHROMIUM_PATH, headless: true,
  args: ['--no-proxy-server', '--host-resolver-rules=MAP * ~NOTFOUND, EXCLUDE 127.0.0.1'] });
const department = { deptId: 'own', name: '隔离产品组', managerUserIds: ['manager'] };
const session = { userId: 'applicant', name: '隔离申请人', sessionId: 'recipient-fixture', canUseSystemAdmin: true,
  canManageApp: true, expenseDateRangeVersion: 1, expenseCashSubjectVersion: 1, invoiceTaxRulesVersion: 3, expenseAttributionVersion: 1, expenseRecipientsVersion: 1 };
const employees = [
  { userId: 'applicant', name: session.name, departments: [department], pinyin: 'gelishenqingren', pinyinInitials: 'glsqr' },
  { userId: 'manager', name: '隔离主管', departments: [department], pinyin: 'gelizhuguan', pinyinInitials: 'glzg' },
];
const otherCompany = INVOICE_TITLES.find(item => item.id !== INVOICE_TITLES[0].id);
const errors = [];
async function fixture(width, { saved = false, supported = true } = {}) {
  const context = await browser.newContext({ viewport: { width, height: 960 } });
  const identity = { ...session, expenseRecipientsVersion: supported ? 1 : 0 };
  await context.addInitScript(value => sessionStorage.setItem('mj_program_login_session', JSON.stringify(value)), identity);
  let payload, saves = 0, submissions = 0, recognition = 0, buyer = otherCompany.name;
  const claim = { id: 'recipient-draft', recordId: 995, updatedAt: '2026-11-17T01:00:00Z', revision: 1,
    claimNumber: 'ISOLATED-RECIPIENTS', status: 'draft', canEdit: true, reason: '已保存收款人员',
    company: INVOICE_TITLES[0].name, companyId: INVOICE_TITLES[0].id,
    applicant: session.name, applicantId: session.userId, department: department.name,
    bearer: '隔离主管', bearerId: 'manager', bearerDepartment: department.name, bearerDepartmentId: department.deptId,
    recipient: session.name, recipientId: 'applicant', recipients: [{ id: 'applicant', name: session.name }, { id: 'manager', name: '隔离主管' }],
    travelDays: 1, items: [] };
  await context.route('**/api/**', async route => {
    const url = new URL(route.request().url()), path = url.pathname;
    let data = { ok: true, items: [], data: [], total: 0, count: 0, unreadCount: 0 };
    if (path.endsWith('/session/') || path.endsWith('/session/validate')) data = { ok: true, ...identity };
    if (path.endsWith('/directory')) data = { ok: true, orgRevision: 1, departments: [department], employees };
    if (path.endsWith('/expense-categories')) data = { ok: true, data: EXPENSE_CATEGORY_DEFINITIONS, expenseCategoryCatalogVersion: 2, revision: 1 };
    if (path.endsWith('/invoice-titles')) data = { ok: true, data: INVOICE_TITLES, revision: 1 };
    if (path === '/api/maijie-expense/claims') data = { ok: true, items: saved ? [claim] : [], count: saved ? 1 : 0 };
    if (path.endsWith('/claims/995')) data = { ok: true, item: claim };
    if (path.endsWith('/ocr/recognize')) data = { ok: true, status: 'recognized', confidence: 100, warnings: [], missingFields: [], fields: {
      invoiceNo: `ISOLATED-BUYER-${++recognition}`, invoiceDate: '2026-11-17', invoiceType: '增值税电子普通发票',
      invoiceAmount: 106, amountWithoutTax: 100, taxAmount: 6, category: '办公费', itemSummary: '隔离办公用品',
      invoiceTaxMeta: { travelDate: '2026-11-17' }, ...(buyer ? { buyerName: buyer } : {}),
    } };
    if (path.endsWith('/claims/save')) {
      payload = JSON.parse(route.request().postData().match(/name="payload"\r?\n\r?\n([\s\S]*?)\r?\n--/)[1]);
      saves++; if (url.searchParams.get('submit') === '1') submissions++;
      return route.fulfill({ status: 500, json: { error: '隔离保存验证' } });
    }
    return route.fulfill({ json: data });
  });
  const page = await context.newPage();
  page.setDefaultTimeout(15000);
  page.on('pageerror', error => errors.push(error.message));
  await page.goto(origin + (saved ? '/maijie-expense/documents/' : '/maijie-expense/'));
  if (saved) await page.getByRole('button', { name: '打开ISOLATED-RECIPIENTS详情', exact: true }).click();
  const selector = width < 768 ? '费用承担人' : '收款人';
  await page.waitForFunction(label => [...document.querySelectorAll('button')].some(button => button.getAttribute('aria-label') === label && !button.disabled), selector);
  return { page, context, payload: () => payload, saves: () => saves, submissions: () => submissions, setBuyer: value => { buyer = value; } };
}
async function selectRecipient(page) {
  await page.getByRole('button', { name: '收款人', exact: true }).click();
  const dialog = page.getByRole('dialog', { name: '选择收款人', exact: true });
  await dialog.getByRole('searchbox', { name: '搜索收款人' }).waitFor();
  assert.equal(await dialog.getByRole('searchbox', { name: '搜索收款人' }).evaluate(el => document.activeElement === el), true);
  await dialog.getByRole('searchbox', { name: '搜索收款人' }).fill('glzg');
  await dialog.getByRole('button', { name: '选择隔离主管（隔离产品组）', exact: true }).click();
  await dialog.waitFor({ state: 'hidden' });
  await page.waitForFunction(() => document.activeElement?.getAttribute('aria-label') === '收款人');
  await page.getByRole('button', { name: '收款人', exact: true }).click();
  await dialog.getByRole('searchbox', { name: '搜索收款人' }).press('Escape');
  await dialog.waitFor({ state: 'hidden' });
  await page.waitForFunction(() => document.activeElement?.getAttribute('aria-label') === '收款人');
}
async function upload(page, suffix) {
  const png = Buffer.from('iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAusB9Wl2tJAAAAAASUVORK5CYII=', 'base64');
  await page.locator('input[type="file"][accept=".pdf,.ofd,.jpg,.jpeg,.png,.xlsx"]').setInputFiles({ name: `receipt-${suffix}.png`, mimeType: 'image/png', buffer: Buffer.concat([png, Buffer.from(suffix)]) });
}
try {
  for (const width of [1440, 1024]) {
    const f = await fixture(width), { page, context } = f;
    assert.match(await page.getByRole('button', { name: '收款人', exact: true }).innerText(), /隔离申请人/);
    assert.equal(await page.locator('.expense-field-applicant').evaluate(el => Boolean(el.compareDocumentPosition(document.querySelector('.expense-field-recipient')) & Node.DOCUMENT_POSITION_FOLLOWING)), true);
    await selectRecipient(page);
    assert.equal((await page.getByRole('button', { name: '收款人', exact: true }).innerText()).trim(), '隔离主管');
    const recipientDisplay = await page.getByRole('button', { name: '收款人', exact: true }).evaluate(button => {
      const names = button.querySelector('span[title]'), box = names.getBoundingClientRect(), control = button.getBoundingClientRect();
      const style = getComputedStyle(names);
      return { text: names.textContent, clipped: names.scrollWidth > names.clientWidth + 1 || names.scrollHeight > names.clientHeight + 1,
        inside: box.top >= control.top && box.bottom <= control.bottom, ellipsis: style.textOverflow === 'ellipsis' };
    });
    assert.equal(recipientDisplay.text, '隔离主管');
    assert.equal(recipientDisplay.clipped || recipientDisplay.ellipsis, false);
    assert.equal(recipientDisplay.inside, true);

    await page.getByRole('textbox', { name: /报销事由/ }).fill('收款人及公司校验');
    await page.getByLabel('费用开始日期', { exact: false }).fill('2026-11-16');
  await page.getByLabel('费用结束日期', { exact: false }).fill('2026-11-16');
    await page.getByRole('button', { name: '现金科目', exact: true }).click();
    await page.getByRole('option', { name: '现金', exact: true }).click();
    if (artifacts) { await mkdir(artifacts, { recursive: true }); await page.screenshot({ path: `${artifacts}/recipients-${width}.png`, animations: 'disabled' }); }
    await page.getByRole('button', { name: '确认申请信息，开始上传', exact: true }).click();
    await upload(page, 'wrong');
    const companyAlert = page.getByRole('alert', { name: '票据公司校验', exact: true });
    await companyAlert.waitFor();
    await page.getByRole('button', { name: '保存草稿', exact: true }).click();
    await page.getByText('隔离保存验证', { exact: true }).waitFor();
    assert.deepEqual(f.payload().recipients, [{ id: 'manager', name: '隔离主管' }]);
    await companyAlert.getByRole('button').click();
    const drawer = page.getByRole('dialog', { name: '费用明细详情', exact: true });
    assert.equal(await drawer.getByLabel(/购买方名称/).inputValue(), otherCompany.name, 'actual OCR buyer is retained');
    assert.equal(await drawer.getByLabel(/购买方名称/).isEditable(), false);
    await drawer.getByRole('button', { name: '关闭费用明细详情', exact: true }).click();
    await drawer.waitFor({ state: 'hidden' });
    await page.getByRole('button', { name: '提交审批', exact: true }).click();
    await drawer.waitFor();
    assert.equal(f.submissions(), 0);
    await drawer.getByRole('button', { name: '关闭费用明细详情', exact: true }).click();
    await drawer.waitFor({ state: 'hidden' });
    await page.getByRole('button', { name: '公司抬头', exact: true }).click();
    await page.getByRole('option', { name: otherCompany.name, exact: true }).click();
    await companyAlert.waitFor({ state: 'hidden' });
    await page.getByRole('button', { name: '提交审批', exact: true }).click();
    await page.getByText('隔离保存验证', { exact: true }).waitFor();
    assert.equal(f.submissions(), 1, 'matching selected company passes the frontend check');
    f.setBuyer('');
    await upload(page, 'missing');
    await companyAlert.waitFor();
    await companyAlert.getByRole('button').click();
    assert.equal(await drawer.getByLabel(/购买方名称/).inputValue(), '', 'missing OCR buyer is not filled with selected company');
    if (artifacts) await page.screenshot({ path: `${artifacts}/missing-buyer-${width}.png`, animations: 'disabled' });
    assert.equal(await page.evaluate(() => document.documentElement.scrollWidth > innerWidth + 1), false);
    await context.close();
    console.log(`PASS ${width}: recipient position/default/replacement/payload, OCR mismatch blocked, company change revalidated, absent buyer stays blank.`);
  }
  {
    const { page, context } = await fixture(1440, { saved: true });
    assert.match(await page.getByRole('button', { name: '收款人', exact: true }).innerText(), /隔离申请人.*隔离主管/);
    const recipientDisplay = await page.getByRole('button', { name: '收款人', exact: true }).evaluate(button => {
      const names = button.querySelector('span[title]'), box = names.getBoundingClientRect(), control = button.getBoundingClientRect();
      const style = getComputedStyle(names);
      return { text: names.textContent, clipped: names.scrollWidth > names.clientWidth + 1 || names.scrollHeight > names.clientHeight + 1,
        inside: box.top >= control.top && box.bottom <= control.bottom, ellipsis: style.textOverflow === 'ellipsis' };
    });
    assert.equal(recipientDisplay.text, '隔离申请人、隔离主管');
    assert.equal(recipientDisplay.clipped || recipientDisplay.ellipsis, false);
    assert.equal(recipientDisplay.inside, true);

    await context.close(); console.log('PASS saved draft: all saved recipients are retained.');
  }
  {
    const f = await fixture(1440, { saved: true, supported: false });
    await f.page.getByRole('button', { name: '保存草稿', exact: true }).click();
    await f.page.getByText('请重新选择一位收款人后再保存。', { exact: true }).waitFor();
    assert.equal(f.saves(), 0);
    await selectRecipient(f.page);
    await f.page.getByRole('button', { name: '保存草稿', exact: true }).click();
    await f.page.getByText('隔离保存验证', { exact: true }).waitFor();
    assert.deepEqual(f.payload().recipients, [{ id: 'manager', name: '隔离主管' }]);
    await f.context.close();
    console.log('PASS older backend: historical recipients are preserved until explicitly replaced.');
  }
  {
    const { page, context } = await fixture(390);
    assert.equal(await page.getByRole('button', { name: '收款人', exact: true }).count(), 0);
    assert.equal(await page.evaluate(() => document.documentElement.scrollWidth > innerWidth + 1), false);
    await context.close(); console.log('PASS 390: mobile form layout remains unchanged.');
  }
  assert.deepEqual(errors, []);
} finally { await browser.close(); }
