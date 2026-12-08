import assert from 'node:assert/strict';
import { createRequire } from 'node:module';
import { mkdir } from 'node:fs/promises';
import { resolve } from 'node:path';
import { EXPENSE_CATEGORY_DEFINITIONS, INVOICE_TITLES } from '../src/data/expenseSeed.js';

const require = createRequire(import.meta.url);
const { chromium } = require(process.env.PLAYWRIGHT_MODULE || 'playwright');
const origin = process.env.EXPENSE_TEST_ORIGIN || 'http://127.0.0.1:17912';
const artifacts = process.env.EXPENSE_TEST_ARTIFACT_DIR;
const session = { sessionId: 'isolated-required', userId: 'isolated-required-user', name: '必填验证员', canUseSystemAdmin: true, canManageApp: true };
const department = { deptId: 'isolated-required-dept', name: '隔离验证组' };
const fixture = {
  id: 'draft-required', recordId: 994, revision: 1, claimNumber: 'ISOLATED-REQUIRED', status: 'draft', canEdit: true,
  reason: '费用必填校验', company: INVOICE_TITLES[0].name, companyId: String(INVOICE_TITLES[0].id),
  applicant: session.name, applicantId: session.userId, bearer: session.name, bearerId: session.userId,
  department: department.name, bearerDepartment: department.name, bearerDepartmentId: department.deptId,
  recipient: session.name, recipientId: session.userId, travelDays: 1, date: '2026-11-12', amount: 4.5,
  items: [{ id: 'required-item', category: '', description: '', date: '2026-11-12', amount: 4.5,
    requiresInvoice: false, receiptFiles: [], origin: '杭州', destination: '余杭', distance: 10, mileageRate: 0.45 }],
};
const errors = [];
const browser = await chromium.launch({ headless: true, args: ['--no-proxy-server', '--host-resolver-rules=MAP * ~NOTFOUND, EXCLUDE 127.0.0.1'] });
try {
  if (artifacts) await mkdir(artifacts, { recursive: true });
  for (const width of [1440, 1024, 390]) {
    let claim = structuredClone(fixture);
    const saves = [];
    const context = await browser.newContext({ viewport: { width, height: width === 390 ? 844 : width === 1024 ? 768 : 960 } });
    await context.addInitScript(value => sessionStorage.setItem('mj_program_login_session', JSON.stringify(value)), session);
    await context.route('**/api/**', async route => {
      const url = new URL(route.request().url()), path = url.pathname;
      let data = { ok: true, items: [], data: [], count: 0, total: 0, unreadCount: 0 };
      if (['/api/auth/session/validate', '/api/maijie-expense/session/'].includes(path)) data = { ok: true, ...session };
      if (path.endsWith('/directory')) data = { ok: true, employees: [{ userId: session.userId, name: session.name, departments: [department] }], departments: [department], orgRevision: 1 };
      if (path.endsWith('/expense-categories')) data = { ok: true, data: EXPENSE_CATEGORY_DEFINITIONS, revision: 1 };
      if (path.endsWith('/invoice-titles')) data = { ok: true, data: INVOICE_TITLES, revision: 1 };
      if (path === '/api/maijie-expense/claims') data = { ok: true, items: [claim], count: 1, total: 1 };
      if (path === '/api/maijie-expense/claims/994') data = { ok: true, item: claim };
      if (path.endsWith('/claims/save')) {
        const payload = JSON.parse(route.request().postData().match(/name="payload"\r?\n\r?\n([\s\S]*?)\r?\n--/)[1]);
        const submit = url.searchParams.get('submit') === '1';
        saves.push({ payload, submit });
        claim = { ...claim, ...payload, revision: claim.revision + 1, status: submit ? 'approving' : 'draft', canEdit: !submit };
        data = { ok: true, item: claim };
      }
      await route.fulfill({ json: data });
    });
    const page = await context.newPage();
    page.setDefaultTimeout(10000);
    page.on('pageerror', error => errors.push(error.message));
    await page.goto(origin + '/maijie-expense/');
    await page.getByRole('button', { name: '确认申请信息，开始上传', exact: true }).waitFor();
    if (width < 768) await page.getByRole('button', { name: '打开导航菜单', exact: true }).click();
    await page.getByRole('navigation', { name: '主导航', exact: true }).getByRole('button', { name: /^我的单据/ }).filter({ visible: true }).click();
    await page.getByRole('button', { name: '打开ISOLATED-REQUIRED详情', exact: true }).click();
    const table = page.getByRole('table', { name: '费用明细列表', exact: true });
    await table.waitFor();
    assert.equal(await table.locator('thead tr').first().getByRole('columnheader', { name: /费用说明/ }).count(), width >= 768 ? 1 : 0);
    await page.getByRole('button', { name: '提交审批', exact: true }).click();
    const editor = page.getByRole('dialog', { name: '费用明细详情', exact: true });
    await editor.waitFor();
    await editor.getByRole('alert').filter({ hasText: '请选择费用类型' }).waitFor();
    await editor.getByRole('alert').filter({ hasText: '请填写费用说明' }).waitFor();
    assert.equal(saves.length, 0, 'missing required fields do not send a submit request');
    const category = editor.getByRole('button', { name: '费用类型', exact: true });
    const description = editor.getByRole('textbox', { name: /费用说明/ });
    assert.equal(await category.getAttribute('aria-invalid'), 'true');
    assert.equal(await description.getAttribute('aria-invalid'), 'true');
    assert.equal(await description.evaluate(el => el.required), true);
    if (artifacts) await page.screenshot({ path: resolve(artifacts, `required-errors-${width}.png`) });
    await page.getByRole('button', { name: '关闭费用明细详情', exact: true }).click();
    await editor.waitFor({ state: 'hidden' });
    const saved = page.waitForResponse(response => response.url().includes('/claims/save'));
    await page.getByRole('button', { name: '保存草稿', exact: true }).click();
    await saved;
    assert.equal(saves.length, 1);
    assert.equal(saves[0].submit, false);
    assert.equal(saves[0].payload.items[0].description, '');

    await page.getByRole('button', { name: '提交审批', exact: true }).click();
    await category.click();
    await page.getByRole('option', { name: '自驾油费补贴', exact: true }).click();
    await description.fill('   ');
    await page.getByRole('button', { name: '关闭费用明细详情', exact: true }).click();
    await editor.waitFor({ state: 'hidden' });
    await page.getByRole('button', { name: '提交审批', exact: true }).click();
    await editor.getByRole('alert').filter({ hasText: '请填写费用说明' }).waitFor();
    assert.equal(saves.length, 1, 'whitespace-only description cannot submit');
    assert.equal(await category.getAttribute('aria-invalid'), null);
    await description.fill('自驾拜访客户');
    assert.equal(await description.getAttribute('aria-invalid'), null);
    await page.getByRole('button', { name: '关闭费用明细详情', exact: true }).click();
    await editor.waitFor({ state: 'hidden' });
    if (width >= 768) {
      assert.equal(await table.locator('tbody tr').first().locator('td').nth(0).innerText(), '自驾油费补贴');
      assert.equal(await table.locator('tbody tr').first().locator('td').nth(1).innerText(), '自驾拜访客户');
    }
    if (artifacts) await page.screenshot({ path: resolve(artifacts, `required-filled-${width}.png`) });
    const submitted = page.waitForResponse(response => response.url().includes('/claims/save?submit=1'));
    await page.getByRole('button', { name: '提交审批', exact: true }).click();
    await submitted;
    assert.equal(saves.length, 2);
    assert.equal(saves[1].submit, true);
    assert.equal(saves[1].payload.items[0].category, '自驾油费补贴');
    assert.equal(saves[1].payload.items[0].description, '自驾拜访客户');
    await context.close();
    console.log(`PASS ${width}: required category/description, whitespace rejection, inline errors, incomplete draft save, completed submit, desktop columns/mobile layout.`);
  }
  assert.deepEqual(errors, []);
} finally { await browser.close(); }
console.log('All APIs mocked; no production records changed.');
