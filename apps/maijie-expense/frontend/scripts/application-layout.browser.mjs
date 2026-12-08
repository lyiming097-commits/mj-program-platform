import assert from 'node:assert/strict';
import { createRequire } from 'node:module';
import { mkdir } from 'node:fs/promises';
import { EXPENSE_CATEGORY_DEFINITIONS, INVOICE_TITLES } from '../src/data/expenseSeed.js';

const { chromium } = createRequire(import.meta.url)(process.env.PLAYWRIGHT_MODULE || 'playwright');
const origin = process.env.EXPENSE_TEST_ORIGIN || 'http://127.0.0.1:17914';
const artifacts = process.env.EXPENSE_TEST_ARTIFACT_DIR;
const session = { userId: 'layout-fixture', name: '隔离验证员', sessionId: 'layout-session', canUseSystemAdmin: true, canManageApp: true, expenseDateRangeVersion: 1, expenseAttributionVersion: 1, invoiceTaxRulesVersion: 3 };
const department = { deptId: 'layout-dept', name: '隔离验证组', managerUserIds: [session.userId] };
const browser = await chromium.launch({ executablePath: process.env.CHROMIUM_PATH, headless: true, args: ['--no-proxy-server', '--host-resolver-rules=MAP * ~NOTFOUND, EXCLUDE 127.0.0.1'] });
const errors = [];

async function fixture(width, height, existing = false) {
  const context = await browser.newContext({ viewport: { width, height } });
  await context.addInitScript(value => sessionStorage.setItem('mj_program_login_session', JSON.stringify(value)), session);
  const claim = {
    id: 'layout-draft', recordId: 991, revision: 1, claimNumber: 'ISOLATED-LAYOUT', status: 'draft', canEdit: true,
    reason: '已有草稿上下布局验证', company: INVOICE_TITLES[0].name, companyId: INVOICE_TITLES[0].id,
    applicant: session.name, applicantId: session.userId, department: department.name,
    bearer: session.name, bearerId: session.userId, bearerDepartment: department.name, bearerDepartmentId: department.deptId,
    recipient: session.name, recipientId: session.userId, travelDays: 2, date: '2026-11-16', amount: 576,
    items: Array.from({ length: 24 }, (_, index) => ({ id: `layout-${index}`, stableId: `layout-${index}`, category: index === 22 ? '办公费' : '高铁票', requiresInvoice: true,
      date: '2026-10-16', invoiceDate: '2026-10-30', invoiceType: '铁路电子客票', invoiceNo: `ISOLATED-RAIL-${index}`,
      amount: 24, invoiceAmount: 24, taxAmount: null, amountWithoutTax: null, description: `隔离测试费用 ${index + 1}`,
      expenseAttribution: index < 21 ? 'department' : index === 21 ? 'project' : index === 22 ? 'after_sales' : '',
      ...(index === 21 ? { projectId: 'isolated-project', projectName: '隔离项目完整名称' } : {}),
      recognitionStatus: 'recognized', buyerName: INVOICE_TITLES[0].name, receiptFiles: [], supplementFiles: [], routeFiles: [] })),
  };
  let finishSave;
  let savePayload;
  await context.route('**/api/**', async route => {
    const path = new URL(route.request().url()).pathname;
    let data = { ok: true, items: [], data: [], total: 0, count: 0, unreadCount: 0 };
    if (path === '/api/auth/session/validate') { const { invoiceTaxRulesVersion, canManageApp, ...identity } = session; data = { ok: true, ...identity }; }
    if (path === '/api/maijie-expense/session/') data = { ok: true, ...session };
    if (path.endsWith('/directory')) data = { ok: true, employees: [{ userId: session.userId, name: session.name, departments: [department] }], departments: [department], orgRevision: 1 };
    if (path.endsWith('/expense-categories')) data = { ok: true, data: EXPENSE_CATEGORY_DEFINITIONS, revision: 1 };
    if (path.endsWith('/invoice-titles')) data = { ok: true, data: INVOICE_TITLES, revision: 1 };
    if (path === '/api/maijie-expense/claims') data = { ok: true, items: existing ? [claim] : [], count: existing ? 1 : 0 };
    if (path === '/api/maijie-expense/claims/991') data = { ok: true, item: claim };
    if (path.endsWith('/ocr/recognize')) data = { ok: true, status: 'recognized', warnings: [], missingFields: [], fields: {
      invoiceNo: 'ISOLATED-UPLOAD', invoiceDate: '2026-10-30', invoiceAmount: 24, invoiceType: '铁路电子客票', category: '高铁票',
      invoiceTaxMeta: { travelDate: '2026-10-16', formulaBlocked: false },
    } };
    if (path.endsWith('/claims/save')) {
      savePayload = JSON.parse(route.request().postData().match(/name="payload"\r?\n\r?\n([\s\S]*?)\r?\n--/)[1]);
      finishSave = () => route.fulfill({ status: 500, json: { error: '隔离验证保存失败' } });
      return;
    }
    await route.fulfill({ json: data });
  });
  const page = await context.newPage();
  page.setDefaultTimeout(15000);
  page.on('pageerror', error => errors.push(error.message));
  await page.goto(origin + (existing ? '/maijie-expense/documents/' : '/maijie-expense/'));
  if (existing) await page.getByRole('button', { name: '打开ISOLATED-LAYOUT详情', exact: true }).click();
  await page.waitForFunction(() => !document.querySelector('[aria-label="费用承担人"]')?.disabled);
  return { page, context, failSave: () => finishSave(), payload: () => savePayload };
}

async function screenshot(page, name) {
  if (!artifacts) return;
  await mkdir(artifacts, { recursive: true });
  await page.screenshot({ path: `${artifacts}/${name}.png` });
}
async function layout(page) {
  return page.locator('.expense-application-layout').evaluate(element => {
    const base = document.querySelector('#expense-basic-info').getBoundingClientRect();
    const invoices = document.querySelector('#expense-invoice-details').getBoundingClientRect();
    const area = element.getBoundingClientRect();
    return { base: base.toJSON(), invoices: invoices.toJSON(), area: area.toJSON(), overflow: document.documentElement.scrollWidth > innerWidth };
  });
}
async function confirm(page) {
  await page.getByRole('textbox', { name: /报销事由/ }).fill('上下布局草稿验证');
  if (page.viewportSize().width < 768) await page.getByRole('spinbutton', { name: /出差天数/ }).fill('2');
  else {
    await page.getByLabel('费用开始日期', { exact: false }).fill('2026-11-16');
    await page.getByLabel('费用结束日期', { exact: false }).fill('2026-11-17');
  }
  await page.getByRole('button', { name: '确认申请信息，开始上传', exact: true }).click();
  await page.getByRole('button', { name: '申请信息已确认', exact: true }).waitFor();
}

try {
  for (const width of [1440, 1920, 1024]) {
    const { page, context, failSave, payload } = await fixture(width, width === 1024 ? 768 : 960);
    assert.equal(await page.getByRole('region', { name: '票据上传与费用明细', exact: true }).count(), 0);
    assert.equal(await page.getByRole('button', { name: '提交审批', exact: true }).count(), 0);
    const initial = await layout(page);
    assert.ok(initial.base.width <= 781, JSON.stringify(initial));
    assert.ok(Math.abs(initial.base.x + initial.base.width / 2 - initial.area.x - initial.area.width / 2) <= 5, 'step 1 centered in workspace');
    assert.equal(initial.overflow, false);
    await page.getByRole('textbox', { name: /备注说明/ }).focus();
    await page.keyboard.press('Tab');
    assert.equal(await page.getByRole('button', { name: '确认申请信息，开始上传', exact: true }).evaluate(element => element === document.activeElement), true, 'confirmation follows the fields in keyboard order');
    await screenshot(page, `initial-${width}`);
    await page.getByRole('button', { name: '确认申请信息，开始上传', exact: true }).click();
    await page.getByRole('alert').getByText('请填写报销事由。', { exact: true }).waitFor();
    assert.equal(await page.getByRole('region', { name: '票据上传与费用明细', exact: true }).count(), 0);
    await confirm(page);
    assert.equal(await page.getByRole('heading', { name: '票据上传与费用明细', exact: true }).evaluate(element => element === document.activeElement), true, 'confirmation moves focus to the revealed step');
    const confirmed = await layout(page);
    assert.ok(confirmed.invoices.y >= confirmed.base.bottom + 10, JSON.stringify(confirmed));
    assert.ok(Math.abs(confirmed.base.width - confirmed.invoices.width) < 2);
    assert.equal(await page.getByRole('separator').count(), 0);
    const footer = page.locator('.expense-application-actions');
    const footerBefore = await footer.boundingBox();
    assert.ok(footerBefore.y + footerBefore.height <= (width === 1024 ? 768 : 960));
    await screenshot(page, `confirmed-${width}`);
    // Upload still works after the form moves and reveals the next section.
    await page.locator('input[type="file"][accept=".pdf,.ofd,.jpg,.jpeg,.png,.xlsx"]').setInputFiles({ name: '隔离票据.pdf', mimeType: 'application/pdf', buffer: Buffer.from('%PDF-layout-fixture') });
    const row = page.getByRole('table', { name: '费用明细列表', exact: true }).getByRole('row').filter({ hasText: 'ISOLATED-UPLOAD' });
    await row.click();
    const editor = page.getByRole('dialog', { name: '费用明细详情', exact: true });
    assert.equal(await editor.getByRole('spinbutton', { name: /^发票税额/ }).inputValue(), '1.98');
    assert.equal(await editor.getByRole('spinbutton', { name: /^发票不含税金额/ }).inputValue(), '22.02');
    await page.getByRole('button', { name: '关闭费用明细详情', exact: true }).click();
    await page.getByRole('textbox', { name: /报销事由/ }).fill('确认后仍可修改基础信息');
    await page.getByRole('button', { name: '保存草稿', exact: true }).click();
    await page.waitForFunction(() => document.querySelector('.expense-application-layout')?.inert);
    assert.equal(payload().reason, '确认后仍可修改基础信息');
    await failSave();
    await page.getByRole('alert').getByText('隔离验证保存失败', { exact: true }).waitFor();
    await page.getByRole('button', { name: '退出编辑', exact: true }).click();
    await page.getByRole('button', { name: '继续编辑', exact: true }).click();
    assert.equal(await page.getByRole('textbox', { name: /报销事由/ }).inputValue(), '确认后仍可修改基础信息');
    assert.equal(await row.count(), 1);
    await page.locator('.expense-application-layout').evaluate(element => { element.scrollTop = element.scrollHeight; });
    const footerAfter = await footer.boundingBox();
    await screenshot(page, `uploaded-${width}`);
    const scrollState = await footer.evaluate(element => {
      const rows = [];
      for (let parent = element; parent; parent = parent.parentElement) rows.push({ class: parent.className, scroll: parent.scrollTop, height: parent.clientHeight, content: parent.scrollHeight, box: parent.getBoundingClientRect().toJSON(), overflow: getComputedStyle(parent).overflowY });
      return rows;
    });
    assert.equal(footerAfter.y, footerBefore.y, `actions remain fixed while stacked sections scroll: ${JSON.stringify(scrollState)}`);
    assert.equal((await layout(page)).overflow, false);
    await page.getByRole('button', { name: '退出编辑', exact: true }).click();
    await page.getByRole('button', { name: '确认放弃', exact: true }).click();
    await page.getByRole('button', { name: '确认申请信息，开始上传', exact: true }).waitFor();
    assert.equal(await page.getByRole('region', { name: '票据上传与费用明细', exact: true }).count(), 0);
    assert.equal(await page.getByRole('textbox', { name: /报销事由/ }).inputValue(), '');
    await context.close();
    console.log(`PASS ${width}: centered first step, validation, stacked sections, upload/tax, editable base, save/leave protection, fixed actions and reset.`);
  }
  for (const width of [1440, 1024]) {
    const { page, context } = await fixture(width, width === 1024 ? 768 : 960, true);
    const boxes = await layout(page);
    assert.ok(boxes.invoices.y >= boxes.base.bottom + 10, 'existing draft opens both stacked sections');
    const table = page.getByRole('table', { name: '费用明细列表', exact: true });
    assert.equal(await table.locator('.expense-table-heading-row th').first().innerText(), '事项分组');
    assert.equal(await table.locator('.expense-table-heading-row th').count(), 9);
    const attribution = page.getByRole('button', { name: '筛选费用归属', exact: true });
    const choose = async (control, option) => {
      await control.click();
      await page.getByRole('option', { name: option, exact: true }).click();
    };
    const pagination = page.getByRole('navigation', { name: '申请费用明细分页', exact: true });
    await choose(attribution, '部门费用');
    await pagination.getByRole('button', { name: '下一页', exact: true }).click();
    await table.getByText('ISOLATED-RAIL-20', { exact: true }).waitFor();
    assert.equal(await table.locator('tbody tr').count(), 1);
    await choose(attribution, '项目费用');
    await table.getByText('项目费用 · 隔离项目完整名称', { exact: true }).waitFor();
    assert.equal(await table.locator('tbody tr').count(), 1, 'filter resets to the first page');
    await screenshot(page, `application-attribution-${width}`);
    await table.locator('tbody tr').first().click();
    const editor = page.getByRole('dialog', { name: '费用明细详情', exact: true });
    assert.equal(await editor.getByRole('textbox', { name: /费用说明/ }).inputValue(), '隔离测试费用 22', 'filter preserves the original item identity');
    await choose(editor.getByRole('combobox', { name: '费用归属', exact: true }), '售后费用');
    await page.getByRole('button', { name: '关闭费用明细详情', exact: true }).click();
    await table.getByText('没有符合筛选条件的费用明细', { exact: true }).waitFor();
    assert.equal(await table.locator('tbody td').getAttribute('colspan'), '9');
    await choose(attribution, '售后费用');
    assert.equal(await table.locator('tbody tr').count(), 2, 'editing attribution updates the active filter');
    const category = page.getByRole('button', { name: '筛选费用类型', exact: true });
    await choose(category, '办公费');
    await table.getByText('ISOLATED-RAIL-22', { exact: true }).waitFor();
    assert.equal(await table.locator('tbody tr').count(), 1, 'category and attribution filters intersect');
    await choose(category, '全部费用类型');
    await choose(attribution, '未填写');
    await table.getByText('ISOLATED-RAIL-23', { exact: true }).waitFor();
    assert.equal(await table.locator('tbody tr').first().locator('td').nth(1).innerText(), '未填写');
    await attribution.press('ArrowDown');
    await attribution.press('Home');
    await attribution.press('Enter');
    await table.getByText('ISOLATED-RAIL-0', { exact: true }).waitFor();
    assert.equal(await table.locator('tbody tr').count(), 20);
    const scroll = page.locator('.expense-application-layout');
    await scroll.evaluate(element => {
      const table = element.querySelector('table');
      element.scrollTop += table.getBoundingClientRect().top - element.getBoundingClientRect().top + 150;
    });
    await page.waitForTimeout(120);
    const heading = await table.locator('thead').boundingBox();
    const viewport = await scroll.boundingBox();
    assert.ok(Math.abs(heading.y - viewport.y) < 3, `sticky table heading ${heading.y}, viewport ${viewport.y}`);
    const horizontal = page.getByRole('region', { name: '横向滚动费用明细', exact: true });
    const horizontalBox = await horizontal.boundingBox();
    assert.ok(horizontalBox.y >= viewport.y && horizontalBox.y + horizontalBox.height <= viewport.y + viewport.height, 'horizontal scrollbar stays in the visible viewport');
    await horizontal.evaluate(element => { element.scrollLeft = 140; element.dispatchEvent(new Event('scroll')); });
    await page.waitForFunction(() => document.querySelector('.expense-invoice-scroll').scrollLeft > 100);
    await screenshot(page, `existing-draft-sticky-${width}`);
    await table.getByRole('row').filter({ hasText: 'ISOLATED-RAIL-5' }).click();
    assert.ok(await page.getByRole('dialog', { name: '费用明细详情', exact: true }).isVisible());
    await context.close();
    console.log(`PASS existing draft ${width}: attribution display/filter, paging reset, edited-row identity, category intersection, empty results, keyboard reset, sticky heading and scrolling.`);
  }
  {
    const { page, context } = await fixture(390, 844);
    assert.ok(await page.getByRole('region', { name: '票据上传与费用明细', exact: true }).isVisible(), 'mobile retains its existing initial sections');
    await confirm(page);
    const boxes = await layout(page);
    assert.ok(boxes.invoices.y > boxes.base.y);
    assert.equal(boxes.overflow, false);
    await screenshot(page, 'mobile-390');
    await context.close();
    console.log('PASS 390: existing mobile form/sections retained, confirmation works, no horizontal page overflow.');
  }
  {
    const { page, context } = await fixture(390, 844, true);
    const table = page.getByRole('table', { name: '费用明细列表', exact: true });
    assert.equal(await table.locator('.expense-table-heading-row th').count(), 7);
    assert.equal(await page.getByRole('button', { name: '筛选费用归属', exact: true }).count(), 0);
    assert.equal(await table.locator('tbody tr').count(), 20);
    await context.close();
    console.log('PASS 390 existing draft: seven original columns, no attribution filter and all mobile rows retained.');
  }
  assert.deepEqual(errors, []);
  console.log('All business/session APIs are isolated fixtures; no production business data read or written.');
} finally { await browser.close(); }
