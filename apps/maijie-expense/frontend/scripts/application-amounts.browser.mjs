import assert from 'node:assert/strict';
import { createRequire } from 'node:module';
import { mkdir } from 'node:fs/promises';
import { EXPENSE_CATEGORY_DEFINITIONS, INVOICE_TITLES } from '../src/data/expenseSeed.js';
const { chromium } = createRequire(import.meta.url)(process.env.PLAYWRIGHT_MODULE || 'playwright');
const origin = process.env.EXPENSE_TEST_ORIGIN;
assert.ok(/^http:\/\/127\.0\.0\.1:\d+$/.test(origin || ''), 'Use a local build with mocked APIs');
const artifacts = process.env.EXPENSE_TEST_ARTIFACT_DIR;
if (artifacts) await mkdir(artifacts, { recursive: true });
const identity = { sessionId: 'isolated-app-amounts', userId: 'amounts-user', name: '隔离核算员', canUseSystemAdmin: true, canManageApp: true,
  expenseDateRangeVersion: 1, expenseRecipientsVersion: 1, expenseAccountingDepartmentVersion: 1, expenseCashSubjectVersion: 1,
  expenseAttributionVersion: 1, invoiceTaxRulesVersion: 4, expenseMatterGroupsVersion: 1, expenseAccountingSubjectVersion: 2,
  expenseCategoryEditVersion: 1, expenseCategoryAmountVersion: 1, expenseDraftValidationVersion: 2 };
const company = INVOICE_TITLES[0], department = { deptId: 'amounts-dept', name: '隔离测试部门' };
const image = Buffer.from('iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+a9WQAAAAASUVORK5CYII=', 'base64');
const attachment = (id, name) => ({ id, name, size: image.length, type: 'image/png', url: `/api/maijie-expense/attachments/${id}` });
const base = { id: 'amounts-claim', recordId: 991, revision: 1, updatedAt: 'v1', claimNumber: 'AMOUNTS-TEST', status: 'draft', canEdit: true,
  company: company.name, companyId: String(company.id), applicant: identity.name, applicantId: identity.userId,
  department: department.name, departmentId: department.deptId, bearer: identity.name, bearerDepartment: department.name,
  recipients: [{ id: identity.userId, name: identity.name }], reason: '申报核算金额验证', cashSubject: 'cash',
  expenseStartDate: '2026-11-23', expenseEndDate: '2026-11-23', travelDays: 1, matterGroups: [], amount: 106,
  items: [{ id: '1', stableId: 'amounts-row', category: '办公用品', calculationCategory: '办公用品', requiresInvoice: true,
    description: '申报核算金额验证', expenseAttribution: 'department', date: '2026-11-23', invoiceDate: '2026-11-23',
    amount: 106, invoiceAmount: 106, amountWithoutTax: 100, taxAmount: 6, deductibleTax: 6,
    approvalAmounts: { invoiceAmount: 110 },
    invoiceNo: 'ISOLATED-AMOUNTS', buyerName: company.name, invoiceType: '增值税专用发票', cashSubject: 'cash',
    receiptFiles: [attachment(11, '电子发票.png')], routeFiles: [attachment(21, '行程证明.png')], supplementFiles: [attachment(31, '补充证明.png')] }] };
const browser = await chromium.launch({ headless: true, executablePath: process.env.CHROMIUM_PATH,
  args: ['--no-proxy-server', '--host-resolver-rules=MAP * ~NOTFOUND, EXCLUDE 127.0.0.1'] });
let currentPage;
async function assertAmountCellBounds(page, state) {
  const bounds = await page.getByLabel(/^第1条费用的(报销金额|发票金额|不含税价|抵扣税额)$/).evaluateAll(inputs => inputs.map(input => {
    const rect = input.getBoundingClientRect(), cell = input.closest('td').getBoundingClientRect();
    return { label: input.getAttribute('aria-label'), left: rect.left, right: rect.right,
      cellLeft: cell.left, cellRight: cell.right, height: rect.height, align: getComputedStyle(input).textAlign };
  }));
  assert.equal(bounds.length, 4);
  for (const bound of bounds) {
    assert.ok(bound.left >= bound.cellLeft && bound.right <= bound.cellRight + 1,
      `${state}: amount input overflows its column: ${JSON.stringify(bound)}`);
    assert.ok(bound.height >= 16, `${state}: amount value must remain visible`);
    assert.equal(bound.align, 'right');
  }
}
try {
  for (const [width, version, blank] of [[1440, 2], [1024, 2], [390, 2], [1440, 0], [1440, 1], [1440, 2, true]]) {
    let stored = structuredClone(base), writes = [], failNext = false;
    if (blank) Object.assign(stored.items[0], { amount: '', invoiceAmount: null, amountWithoutTax: '', taxAmount: null, deductibleTax: 0, approvalAmounts: {}, receiptFiles: [], routeFiles: [], supplementFiles: [] });
    const session = { ...identity, expenseAccountingAmountsVersion: version };
    const context = await browser.newContext({ viewport: { width, height: width < 768 ? 844 : 960 }, locale: 'zh-CN' });
    await context.routeWebSocket('**', socket => socket.send(JSON.stringify({ type: 'connected' })));
    await context.addInitScript(value => sessionStorage.setItem('mj_program_login_session', JSON.stringify(value)), session);
    await context.route('**/api/**', async route => {
      const req = route.request(), path = new URL(req.url()).pathname;
      let data = { ok: true, items: [], data: [], count: 0 };
      if (path.startsWith('/api/maijie-expense/attachments/')) return route.fulfill({ contentType: 'image/png', body: image });
      if (path.endsWith('/claims/save')) {
        const form = await new Response(req.postDataBuffer(), { headers: { 'content-type': req.headers()['content-type'] } }).formData();
        const payload = JSON.parse(form.get('payload')); writes.push(payload);
        if (failNext) { failNext = false; return route.fulfill({ status: 503, json: { error: '隔离测试模拟保存失败' } }); }
        stored = { ...stored, ...payload, revision: stored.revision + 1, updatedAt: 'v' + (stored.revision + 1) };
        return route.fulfill({ json: { ok: true, item: stored } });
      }
      assert.ok(['GET', 'HEAD'].includes(req.method()) || path.includes('/session'), 'unexpected business request ' + path);
      if (path.includes('/session')) data = { ok: true, ...session };
      else if (path.endsWith('/directory')) data = { ok: true, departments: [department], employees: [{ userId: identity.userId, name: identity.name, departments: [department] }], orgRevision: 1 };
      else if (path.endsWith('/expense-categories')) data = { ok: true, data: EXPENSE_CATEGORY_DEFINITIONS, expenseCategoryCatalogVersion: 1 };
      else if (path.endsWith('/invoice-titles')) data = { ok: true, data: INVOICE_TITLES };
      else if (path.endsWith('/claims') || path.endsWith('/claims/991')) data = { ok: true, items: [stored], item: stored, count: 1 };
      await route.fulfill({ json: data });
    });
    const page = await context.newPage(); page.on('pageerror',e=>console.error(e.message)); page.on('requestfailed',r=>console.error(r.url(),r.failure()?.errorText)); currentPage = page; page.setDefaultTimeout(12000);
    const errors = []; page.on('pageerror', error => errors.push(error.message));
    const open = async () => {
      await page.goto(origin + '/maijie-expense/documents/');
      await page.getByRole('button', { name: '打开AMOUNTS-TEST详情', exact: true }).click();
      await page.getByRole('button', { name: '新增一行', exact: true }).waitFor();
    };
    await open();
    if (width < 768) {
      await page.getByRole('row').filter({ hasText: '申报核算金额验证' }).click();
      const drawer = page.getByRole('dialog', { name: '费用明细详情', exact: true }); await drawer.waitFor();
      assert.equal(await drawer.getByRole('region', { name: '费用信息', exact: true }).count(), 0);
      assert.equal(await drawer.getByRole('spinbutton', { name: '抵扣税额', exact: true }).count(), 0);
      assert.equal(await page.evaluate(() => document.documentElement.scrollWidth > innerWidth), false);
      assert.deepEqual(errors, []); await context.close(); console.log('PASS mobile: existing form retained'); continue;
    }
    await assertAmountCellBounds(page, 'initial amounts');
    if (blank) {
      const emptyRow = page.getByRole('table', { name: '费用明细列表', exact: true }).locator('tbody tr').first();
      assert.deepEqual((await emptyRow.locator('td').allTextContents()).slice(-3, -1).map(text => text.trim()), ['无', '无']);
      for (const label of ['报销金额', '发票金额', '不含税价', '抵扣税额']) {
        const input = page.getByRole('spinbutton', { name: `第1条费用的${label}`, exact: true });
        assert.equal(await input.inputValue(), '0');
        await input.fill(''); assert.equal(await input.inputValue(), '0');
        assert.equal(await input.getAttribute('readonly'), null);
      }
      await page.getByRole('button', { name: '编辑第1条费用', exact: true }).click();
      const detail = page.getByRole('dialog', { name: '费用明细详情', exact: true });
      for (const label of ['报销金额', '发票金额', '不含税价', '抵扣税额']) {
        const input = detail.getByRole('spinbutton', { name: label, exact: true });
        assert.equal(await input.inputValue(), '0');
        await input.fill(''); assert.equal(await input.inputValue(), '0');
      }
      await detail.getByRole('button', { name: '关闭费用明细详情', exact: true }).click();
      await page.getByRole('button', { name: '保存草稿', exact: true }).click();
      await page.getByText('草稿已保存', { exact: true }).waitFor();
      assert.equal(writes.at(-1).items[0].amount, 0);
      assert.equal(writes.at(-1).items[0].invoiceAmount, 0);
      assert.deepEqual(writes.at(-1).items[0].approvalAmounts, { deductibleTax: 0 });
      assert.equal(writes.at(-1).items[0].accountingNetAmountOverride, 0);
      await open();
      for (const label of ['报销金额', '发票金额', '不含税价', '抵扣税额'])
        assert.equal(await page.getByRole('spinbutton', { name: `第1条费用的${label}`, exact: true }).inputValue(), '0');
      assert.deepEqual(errors, []); await context.close(); console.log('PASS blank: all four fields display and save zero'); continue;
    }
    const table = page.getByRole('spinbutton', { name: '第1条费用的报销金额', exact: true }).locator('xpath=ancestor::table');
    const headers = (await table.getByRole('columnheader').allTextContents()).map(text => text.replace(/\*/g, '').trim());
    const amountStart = headers.indexOf('报销金额');
    assert.deepEqual(headers.slice(amountStart, amountStart + 4), ['报销金额', '不含税价', '抵扣税额', '发票金额']);
    assert.ok(!headers.includes('价税合计'));
    assert.deepEqual(headers.slice(-3), ['电子发票', '附件', '编辑']);
    assert.equal(await table.locator('tbody tr').first().locator('td').count(), await table.locator('col').count());
    const receiptLink = table.getByRole('button', { name: '查看第1条费用的电子发票，共1份', exact: true });
    const supportingLink = table.getByRole('button', { name: '查看第1条费用的附件', exact: true });
    assert.equal((await supportingLink.innerText()).trim(), '2 个');
    await receiptLink.click();
    const receiptPreview = page.getByRole('dialog', { name: '办公用品 · 电子发票', exact: true });
    await receiptPreview.getByRole('img', { name: '电子发票.png', exact: true }).waitFor();
    assert.equal(await receiptPreview.getByText('行程证明.png', { exact: true }).count(), 0);
    await page.keyboard.press('Escape'); await receiptPreview.waitFor({ state: 'detached' });
    assert.equal(await receiptLink.evaluate(el => el === document.activeElement), true);
    await supportingLink.click();
    const supportingPreview = page.getByRole('dialog', { name: '办公用品 · 附件', exact: true });
    await supportingPreview.getByRole('img', { name: '行程证明.png', exact: true }).first().waitFor();
    assert.equal(await supportingPreview.locator('li').count(), 2);
    assert.equal(await supportingPreview.getByText('电子发票.png', { exact: true }).count(), 0);
    await supportingPreview.getByRole('button', { name: /补充证明.png/ }).click();
    await supportingPreview.getByRole('button', { name: '关闭附件预览', exact: true }).click();
    assert.equal(await supportingLink.evaluate(el => el === document.activeElement), true);
    assert.equal(writes.length, 0, 'viewing both file columns does not save or modify the draft');
    if (artifacts) await page.screenshot({ path: `${artifacts}/application-file-columns-${width}-v${version}.png` });
    await page.getByRole('button', { name: '编辑第1条费用', exact: true }).click();
    const drawer = page.getByRole('dialog', { name: '费用明细详情', exact: true });
    for (const [label, value] of [['报销金额', '106'], ['发票金额', '106'], ['抵扣税额', '6']]) {
      const input = drawer.getByRole('spinbutton', { name: label, exact: true });
      assert.equal(await input.inputValue(), value); assert.equal(await input.getAttribute('readonly'), null);
    }
    assert.equal(await drawer.getByRole('spinbutton', { name: '不含税价', exact: true }).inputValue(), '100');
    await drawer.getByRole('spinbutton', { name: '抵扣税额', exact: true }).fill('5');
    assert.equal(await drawer.getByRole('spinbutton', { name: '价税合计', exact: true }).count(), 0);
    await drawer.getByRole('spinbutton', { name: '报销金额', exact: true }).fill('80');
    await drawer.getByRole('spinbutton', { name: '发票金额', exact: true }).fill('108');
    assert.equal(await drawer.getByLabel(/发票价税合计/).inputValue(), '108');
    assert.equal(await drawer.getByLabel(/^发票不含税金额/).inputValue(), '100');
    assert.equal(await drawer.getByLabel(/^发票税额/).inputValue(), '6');
    if (artifacts) await drawer.screenshot({ path: `${artifacts}/application-amounts-${width}-v${version}.png` });
    await drawer.getByRole('button', { name: '关闭费用明细详情', exact: true }).click(); await drawer.waitFor({ state: 'detached' });
    const net = page.getByLabel('第1条费用的不含税价', { exact: true });
    const tax = page.getByRole('spinbutton', { name: '第1条费用的抵扣税额', exact: true });
    assert.equal(await page.getByRole('spinbutton', { name: '第1条费用的价税合计', exact: true }).count(), 0);
    const reimbursement = page.getByRole('spinbutton', { name: '第1条费用的报销金额', exact: true });
    assert.equal(await net.inputValue(), '75'); assert.equal(await tax.inputValue(), '5');
    assert.equal(await reimbursement.inputValue(), '80');
    const invoice = page.getByRole('spinbutton', { name: '第1条费用的发票金额', exact: true });
    assert.equal(await invoice.inputValue(), '108');
    await assertAmountCellBounds(page, 'edited amounts');
    if (artifacts) await net.locator('xpath=ancestor::table').screenshot({ path: `${artifacts}/application-table-${width}-v${version}.png` });
    await tax.fill('0');
    await assertAmountCellBounds(page, 'blank amounts and zero tax');
    assert.equal(await net.inputValue(), '80'); assert.equal(await tax.inputValue(), '0');
    if (artifacts) await net.locator('xpath=ancestor::table').screenshot({ path: `${artifacts}/application-table-blank-${width}-v${version}.png` });
    await tax.fill('5'); await reimbursement.fill('80');
    const save = page.getByRole('button', { name: '保存草稿', exact: true });
    await net.fill('71.25');
    if (version < 2) {
      await save.click(); await page.getByText(/不含税价的编辑已更新预览/).waitFor(); assert.equal(writes.length, 0);
      assert.equal(await reimbursement.inputValue(), '80');
      await context.close(); console.log('PASS old backend: changed amounts retained and save guarded'); continue;
    }
    await page.getByRole('button', { name: '编辑第1条费用', exact: true }).click();
    assert.equal(await drawer.getByRole('spinbutton', { name: '不含税价', exact: true }).inputValue(), '71.25');
    await drawer.getByRole('spinbutton', { name: '不含税价', exact: true }).fill('72.25');
    await drawer.getByRole('button', { name: '关闭费用明细详情', exact: true }).click();
    await drawer.waitFor({ state: 'detached' });
    await invoice.fill('112'); failNext = true;
    await save.click(); await page.getByText('隔离测试模拟保存失败', { exact: true }).waitFor();
    assert.equal(await net.inputValue(), '72.25'); assert.equal(await tax.inputValue(), '5');
    const response = page.waitForResponse(res => new URL(res.url()).pathname.endsWith('/claims/save') && res.status() === 200);
    await save.click(); await response; await page.getByText('草稿已保存', { exact: true }).waitFor();
    const saved = writes.at(-1).items[0];
    for (const key of ['receiptFiles', 'routeFiles', 'supplementFiles']) assert.deepEqual(saved[key], base.items[0][key]);
    assert.deepEqual(saved.approvalAmounts, { deductibleTax: 5 });
    assert.equal(saved.accountingNetAmountOverride, 72.25);
    assert.equal(saved.amount, 80); assert.equal(saved.invoiceAmount, 112); assert.equal(saved.amountWithoutTax, 100); assert.equal(saved.taxAmount, 6);
    await open(); assert.equal(await net.inputValue(), '72.25'); assert.equal(await tax.inputValue(), '5');
    assert.equal(await receiptLink.count(), 1); assert.equal((await supportingLink.innerText()).trim(), '2 个');
    assert.equal(await reimbursement.inputValue(), '80'); assert.equal(await invoice.inputValue(), '112');
    await tax.fill('0');
    const zeroResponse = page.waitForResponse(res => new URL(res.url()).pathname.endsWith('/claims/save'));
    await save.click(); await zeroResponse; assert.equal(writes.at(-1).items[0].approvalAmounts.deductibleTax, 0);
    assert.equal(writes.at(-1).items[0].accountingNetAmountOverride, 72.25);
    assert.equal(await page.evaluate(() => document.documentElement.scrollWidth > innerWidth), false);
    assert.deepEqual(errors, []); await context.close(); console.log('PASS ' + width + ': detail and table editing, original receipt, validation, failed save, save/reopen and zero');
  }
} catch (error) {
  if (artifacts && currentPage && !currentPage.isClosed()) await currentPage.screenshot({ path: artifacts + '/failure.png', fullPage: true });
  throw error;
} finally { await browser.close(); }
