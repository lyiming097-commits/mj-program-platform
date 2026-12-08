import assert from 'node:assert/strict';
import { createRequire } from 'node:module';
import { mkdir } from 'node:fs/promises';
import { EXPENSE_CATEGORY_DEFINITIONS, INVOICE_TITLES } from '../src/data/expenseSeed.js';

const { chromium } = createRequire(import.meta.url)(process.env.PLAYWRIGHT_MODULE || 'playwright');
const origin = process.env.EXPENSE_TEST_ORIGIN || 'http://127.0.0.1:17914';
const artifacts = process.env.EXPENSE_TEST_ARTIFACT_DIR;
const errors = [];
const browser = await chromium.launch({ executablePath: process.env.CHROMIUM_PATH, headless: true, args: ['--no-proxy-server', '--host-resolver-rules=MAP * ~NOTFOUND, EXCLUDE 127.0.0.1'] });
if (artifacts) await mkdir(artifacts, { recursive: true });

async function fixture(width, version = 1, saved) {
  const session = { sessionId: 'isolated-matter', userId: 'isolated-user', name: '验证员', canUseSystemAdmin: true, canManageApp: true, expenseDateRangeVersion: 1, expenseRecipientsVersion: 1, expenseAttributionVersion: 1, invoiceTaxRulesVersion: 3, expenseMatterGroupsVersion: version };
  const department = { deptId: 'isolated-dept', name: '验证部门', managerUserIds: [session.userId] };
  let claim = structuredClone(saved || {
    id: 'matter-draft', recordId: 991, revision: 1, claimNumber: 'ISOLATED-MATTER', status: 'draft', canEdit: true,
    reason: '多次出差归组验证', company: INVOICE_TITLES[0].name, companyId: INVOICE_TITLES[0].id,
    applicant: session.name, applicantId: session.userId, department: department.name,
    bearer: session.name, bearerId: session.userId, bearerDepartment: department.name, bearerDepartmentId: department.deptId,
    recipient: session.name, recipientId: session.userId, expenseStartDate: '2026-11-16', expenseEndDate: '2026-11-17', travelDays: 2,
    date: '2026-11-17', amount: 72, matterGroups: [{ id: 'trip-1', name: '杭州出差' }, { id: 'trip-2', name: '南京出差' }],
    items: Array.from({ length: 3 }, (_, index) => ({ id: `line-${index + 1}`, stableId: `line-${index + 1}`, category: '交通费',
      description: `费用 ${index + 1}`, matterGroupId: index === 2 ? '' : `trip-${index + 1}`, amount: 24, invoiceAmount: 24, invoiceType: '增值税电子普通发票', invoiceNo: `ISOLATED-${index + 1}`,
      date: '2026-11-16', invoiceDate: '2026-11-17', expenseAttribution: 'department', receiptFiles: [], supplementFiles: [], routeFiles: [],
      recognitionStatus: 'recognized', buyerName: INVOICE_TITLES[0].name, taxAmount: 0, amountWithoutTax: 24, deductibleTax: 0, requiresInvoice: true })),
  });
  const writes = [];
  const context = await browser.newContext({ viewport: { width, height: width < 768 ? 844 : width === 1024 ? 768 : 960 } });
  await context.addInitScript(value => sessionStorage.setItem('mj_program_login_session', JSON.stringify(value)), session);
  await context.route('**/api/**', async route => {
    const path = new URL(route.request().url()).pathname;
    let data = { ok: true, items: [], data: [], total: 0, count: 0, unreadCount: 0 };
    if (path === '/api/auth/session/validate' || path === '/api/maijie-expense/session/') data = { ok: true, ...session };
    if (path.endsWith('/directory')) data = { ok: true, employees: [{ userId: session.userId, name: session.name, departments: [department] }], departments: [department], orgRevision: 1 };
    if (path.endsWith('/expense-categories')) data = { ok: true, data: EXPENSE_CATEGORY_DEFINITIONS, revision: 1 };
    if (path === '/api/crm/opportunities') data = { items: [{ id: 'project-1', name: '事项测试项目' }], total: 1, hasNext: false };
    if (path.endsWith('/invoice-titles')) data = { ok: true, data: INVOICE_TITLES, revision: 1 };
    if (path.endsWith('/claims')) data = { ok: true, items: [claim], count: 1 };
    if (path.endsWith('/claims/991')) data = { ok: true, item: claim };
    if (route.request().method() !== 'GET' && path !== '/api/auth/session/validate') {
      if (path.endsWith('/ocr/recognize')) return route.fulfill({ json: { status: 'recognized', fields: { category: '办公费', description: '上传费用', amount: 10, invoiceAmount: 10, invoiceType: '增值税电子普通发票', invoiceNo: 'MOCK-OCR-UNIQUE', date: '2026-11-18', invoiceDate: '2026-11-18', buyerName: INVOICE_TITLES[0].name } } });
      assert.ok(path.endsWith('/claims/save'), `unexpected mutation: ${path}`);
      const payload = JSON.parse(route.request().postData().match(/name="payload"\r?\n\r?\n([\s\S]*?)\r?\n--/)[1]);
      writes.push(payload);
      claim = { ...claim, ...payload, revision: claim.revision + 1 };
      data = { ok: true, item: claim };
    }
    await route.fulfill({ json: data });
  });
  const page = await context.newPage();
  page.setDefaultTimeout(10000);
  page.on('pageerror', error => errors.push(error.message));
  page.on('dialog', dialog => dialog.accept());
  const open = async () => {
    await page.goto(origin + '/maijie-expense/documents/');
    await page.getByRole('button', { name: '打开ISOLATED-MATTER详情', exact: true }).click();
  };
  await open();
  return { context, page, writes, claim: () => structuredClone(claim), open };
}
function picker(scope, label) {
  return scope.getByRole('button', { name: label, exact: true }).or(scope.getByRole('combobox', { name: label, exact: true }));
}
async function choose(page, label, option) {
  await picker(page, label).click();
  await page.getByRole('option', { name: option, exact: true }).click();
  await page.getByRole('listbox', { name: label, exact: true }).waitFor({ state: 'hidden' });
}

let lastPage;
async function menuOrder(page, label, expected) {
  const trigger = picker(page, label);
  await trigger.click();
  const options = (await page.getByRole('listbox', { name: label, exact: true }).getByRole('option').allTextContents()).map(text => text.trim());
  assert.deepEqual(options, expected);
  await page.keyboard.press('Escape');
  assert.equal(await trigger.evaluate(el => el === document.activeElement), true);
}
try {
  for (const width of [1920, 1440, 1024]) {
    const f = await fixture(width); const { page, context, writes } = f; lastPage = page;
    await menuOrder(page, '第1条费用的事项分组', ['新建分组', '杭州出差', '南京出差', '未分组']);
    await picker(page, '第1条费用的事项分组').click();
    await page.keyboard.press('End'); await page.keyboard.press('Enter');
    assert.equal((await picker(page, '第1条费用的事项分组').innerText()).trim(), '未分组');
    await picker(page, '第1条费用的事项分组').click();
    await page.keyboard.press('Home'); await page.keyboard.press('Enter');
    const dialog = page.getByRole('dialog', { name: '创建事项分组', exact: true });
    await dialog.waitFor();
    await dialog.getByRole('textbox', { name: '事项名称', exact: true }).fill('上海出差');
    await dialog.getByRole('button', { name: '创建事项', exact: true }).click();
    await dialog.waitFor({ state: 'detached' });
    await menuOrder(page, '第1条费用的事项分组', ['新建分组', '杭州出差', '南京出差', '上海出差', '未分组']);
    await picker(page, '第1条费用的事项分组').click();
    if (artifacts) await page.screenshot({ path: `${artifacts}/matter-menu-${width}.png` });
    assert.equal(writes.length, 0, 'menu selection makes no business request');
    assert.equal(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth), true);
    await context.close();
    console.log(`PASS ${width}: application menu order; keyboard first/last options and group creation.`);
  }
  assert.deepEqual(errors, []);
} catch (error) {
  if (artifacts && lastPage && !lastPage.isClosed()) await lastPage.screenshot({ path: `${artifacts}/matter-failure.png`, fullPage: true });
  throw error;
} finally { await browser.close(); }
