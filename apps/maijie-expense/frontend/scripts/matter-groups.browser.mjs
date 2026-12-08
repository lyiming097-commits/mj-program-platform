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
    date: '2026-11-17', amount: 576, matterGroups: [],
    items: Array.from({ length: 24 }, (_, index) => ({ id: `line-${index + 1}`, stableId: `line-${index + 1}`, category: '交通费',
      description: `费用 ${index + 1}`, amount: 24, invoiceAmount: 24, invoiceType: '增值税电子普通发票', invoiceNo: `ISOLATED-${index + 1}`,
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
async function createGroup(page, name) {
  await picker(page, '筛选事项分组').or(page.getByRole('button', { name: '创建事项分组', exact: true })).first().waitFor();
  if (await picker(page, '筛选事项分组').count()) await choose(page, '筛选事项分组', '新建分组');
  else await page.getByRole('button', { name: '创建事项分组', exact: true }).click();
  const dialog = page.getByRole('dialog', { name: '创建事项分组', exact: true });
  assert.equal(await dialog.locator('form > p').first().innerText(), '创建后，新上传或新增的费用默认归入该事项。');
  const input = dialog.getByRole('textbox', { name: '事项名称', exact: true });
  assert.equal(await input.evaluate(element => element === document.activeElement), true);
  await input.fill(name);
  await dialog.getByRole('button', { name: '创建事项', exact: true }).click();
}
async function screenshot(page, name) { if (artifacts) await page.screenshot({ animations: 'disabled', path: `${artifacts}/${name}.png`, fullPage: true }); }

let saved;
try {
  for (const width of (process.env.EXPENSE_TEST_WIDTHS || '1920,1440,1024').split(',').map(Number)) {
    const f = await fixture(width);
    const { page, context, writes } = f;
    const table = page.getByRole('table', { name: '费用明细列表', exact: true });
    const pages = page.getByRole('navigation', { name: '申请费用明细分页', exact: true });
    assert.equal(await table.getByRole('checkbox').count(), 0);
    assert.equal(await table.getByRole('button', { name: /^为第.+条费用创建事项$/ }).count(), 20);
    assert.equal(await table.getByRole('button', { name: '创建事项分组', exact: true }).count(), 0);
    const headerCreate = picker(table, '筛选事项分组');
    assert.equal(await headerCreate.isEnabled(), true);
    if (width === 1440) {
      await headerCreate.click();
      assert.deepEqual(await page.getByRole('listbox', { name: '筛选事项分组', exact: true }).getByRole('option').allTextContents(), ['全部事项', '未分组', '新建分组']);
      await screenshot(page, 'header-create-menu');
      await page.keyboard.press('End'); await page.keyboard.press('Enter');
      const modal = page.getByRole('dialog', { name: '创建事项分组', exact: true });
      await modal.getByRole('button', { name: '创建事项', exact: true }).click();
      await modal.getByRole('alert').waitFor();
      const input = modal.getByRole('textbox', { name: '事项名称', exact: true });
      await input.fill('不应创建');
      const box = await input.boundingBox();
      await page.mouse.move(box.x + 20, box.y + 10); await page.mouse.down();
      await page.mouse.move(5, 5); await page.mouse.up();
      assert.equal(await modal.isVisible(), true);
      await page.keyboard.press('Escape');
      assert.equal(await modal.count(), 0);
      assert.equal(await headerCreate.evaluate(el => el === document.activeElement), true);
      assert.equal(await headerCreate.innerText(), '全部事项');
      await choose(page, '筛选事项分组', '新建分组');
      await modal.waitFor(); await page.mouse.click(5, 5);
      assert.equal(await modal.count(), 0);
    }
    await pages.getByRole('button', { name: '下一页', exact: true }).click();
    await table.getByRole('button', { name: '为第21条费用创建事项', exact: true }).click();
    let modal = page.getByRole('dialog', { name: '创建事项分组', exact: true });
    assert.equal(await modal.locator('form > p').first().innerText(), '创建后，新上传或新增的费用默认归入该事项。');
    await screenshot(page, `create-matter-dialog-${width}`);
    await modal.getByRole('textbox', { name: '事项名称', exact: true }).fill('杭州出差');
    await modal.getByRole('button', { name: '创建事项', exact: true }).click();
    assert.equal(await table.getByRole('button', { name: /^为第.+条费用创建事项$/ }).count(), 0);
    assert.equal(await table.getByRole('button', { name: '第21条费用的事项分组', exact: true }).evaluate(el => el === document.activeElement), true, 'focus follows the replaced row control');
    await page.getByRole('button', { name: '新增一行', exact: true }).click();
    assert.match(await table.getByRole('button', { name: '第25条费用的事项分组', exact: true }).innerText(), /杭州出差/);
    await createGroup(page, '南京出差');
    assert.match(await table.getByRole('button', { name: '第25条费用的事项分组', exact: true }).innerText(), /杭州出差/, 'new matters never move previously grouped expenses');
    await page.getByRole('button', { name: '保存草稿', exact: true }).click();
    await page.getByRole('button', { name: '保存草稿', exact: true }).waitFor();
    assert.equal(writes.length, 1);
    assert.equal(writes[0].matterGroups.length, 2);
    const [first, second] = writes[0].matterGroups.map(group => group.id);
    assert.ok(writes[0].items.every(item => item.matterGroupId === first));
    await f.open();
    await choose(page, '筛选事项分组', '杭州出差');
    await choose(page, '筛选事项分组', '新建分组');
    await page.getByRole('dialog', { name: '创建事项分组', exact: true }).getByRole('button', { name: '取消', exact: true }).click();
    assert.equal(await picker(page, '筛选事项分组').innerText(), '杭州出差');
    assert.ok(await picker(page, '筛选事项分组').evaluate(el => el === document.activeElement));
    await page.getByRole('button', { name: '新增一行', exact: true }).click();
    await choose(page, '第26条费用的费用类型', '里程补贴');
    assert.match(await table.getByRole('button', { name: '第26条费用的事项分组', exact: true }).innerText(), /南京出差/);
    assert.match(await page.getByRole('button', { name: '筛选事项分组', exact: true }).innerText(), /全部事项/, 'old group filter cannot hide newly added expenses');
    const upload = page.locator('input[type="file"]').filter({ visible: false }).first();
    await upload.setInputFiles({ name: 'isolated-receipt.png', mimeType: 'image/png', buffer: Buffer.from('iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+a9WQAAAAASUVORK5CYII=', 'base64') });
    await page.getByRole('button', { name: '保存草稿', exact: true }).waitFor();
    assert.match(await table.getByRole('button', { name: '第27条费用的事项分组', exact: true }).innerText(), /南京出差/, 'OCR additions keep their default group');
    await choose(page, '第26条费用的事项分组', '杭州出差');
    await page.getByRole('button', { name: '新增一行', exact: true }).click();
    assert.match(await table.getByRole('button', { name: '第28条费用的事项分组', exact: true }).innerText(), /南京出差/, 'changing one row does not switch the default');
    await createGroup(page, '南京出差');
    await page.getByRole('dialog', { name: '创建事项分组', exact: true }).getByRole('alert').waitFor();
    await page.getByRole('button', { name: '关闭事项分组窗口', exact: true }).click();
    await choose(page, '筛选事项分组', '杭州出差');
    await page.getByRole('button', { name: '重命名分组', exact: true }).click();
    modal = page.getByRole('dialog', { name: '重命名事项分组', exact: true });
    await modal.getByRole('textbox', { name: '事项名称', exact: true }).fill('杭州客户拜访');
    await modal.getByRole('button', { name: '确定', exact: true }).click();
    await choose(page, '筛选事项分组', '全部事项');
    await table.getByRole('button', { name: '编辑第1条费用', exact: true }).click();
    const editor = page.getByRole('dialog', { name: '费用明细详情', exact: true });
    await choose(page, '事项分组', '未分组');
    await editor.getByRole('button', { name: '关闭费用明细详情', exact: true }).click();
    await editor.waitFor({ state: 'hidden' });
    await pages.getByRole('button', { name: '下一页', exact: true }).click();
    await choose(page, '第1条费用的事项分组', '新建分组');
    modal = page.getByRole('dialog', { name: '创建事项分组', exact: true });
    assert.equal(await modal.locator('form > p').first().innerText(), '创建后，新上传或新增的费用默认归入该事项。');
    await modal.getByRole('textbox', { name: '事项名称', exact: true }).fill('上海出差');
    await modal.getByRole('button', { name: '创建事项', exact: true }).click();
    await page.getByRole('button', { name: '新增一行', exact: true }).click();
    assert.match(await table.getByRole('button', { name: '第29条费用的事项分组', exact: true }).innerText(), /上海出差/);
    await page.getByRole('button', { name: '保存草稿', exact: true }).click();
    await page.getByRole('button', { name: '保存草稿', exact: true }).waitFor();
    const payload = writes.at(-1), third = payload.matterGroups[2].id;
    assert.deepEqual(payload.items.slice(0, 24).map(item => item.id), Array.from({ length: 24 }, (_, i) => `line-${i + 1}`));
    assert.equal(payload.items[0].matterGroupId, third);
    assert.ok(payload.items.slice(1, 26).every(item => item.matterGroupId === first));
    assert.equal(payload.items[26].matterGroupId, second); assert.equal(payload.items[27].matterGroupId, second);
    assert.equal(payload.items[28].matterGroupId, third);
    await pages.getByRole('button', { name: '上一页', exact: true }).click();
    const groupedIds = () => table.locator('tbody tr').evaluateAll(rows => rows.map(row => row.querySelector('[aria-label^="编辑第"]').getAttribute('aria-label')));
    const firstPage = await groupedIds();
    await pages.getByRole('button', { name: '下一页', exact: true }).click();
    assert.deepEqual([...firstPage, ...await groupedIds()], [...Array.from({ length: 25 }, (_, i) => i + 2), 27, 28, 1, 29].map(i => `编辑第${i}条费用`), 'groups are adjacent across pagination without changing item identities');
    await screenshot(page, `default-group-${width}`);
    saved = f.claim(); await context.close();
    console.log(`PASS ${width}: row creation, cross-page grouping, automatic additions/OCR, empty latest group save/reopen, rename and stable identities.`);
  }
  for (const width of [1440, 1024]) {
    const seed = { ...saved, items: Array.from({ length: 25 }, (_, index) => ({ ...saved.items[0],
      id: `order-${index + 1}`, stableId: `order-${index + 1}`, description: `排序费用 ${index + 1}\n第二行说明`,
      amount: index + 1, matterGroupId: saved.matterGroups[index < 23 ? 0 : 1].id,
      date: `2026-11-${String(25 - index).padStart(2, '0')}`,
      receiptFiles: [{ id: 800 + index, name: `原件${index + 1}.pdf`, url: `/api/maijie-expense/attachments/${800 + index}/download` }],
    })) };
    const f = await fixture(width, 1, seed);
    const { page, writes } = f;
    const table = page.getByRole('table', { name: '费用明细列表', exact: true });
    const row = id => table.locator(`[data-expense-id="order-${id}"]`);
    const ids = () => table.locator('tbody tr[data-expense-id]').evaluateAll(rows => rows.map(row => row.dataset.expenseId));
    const handle = id => row(id).getByRole('button', { name: /^调整第/ });
    assert.equal(await page.getByText('新增费用默认归入：', { exact: true }).count(), 0);
    assert.equal(await table.locator('textarea.expense-inline-textarea').count(), 20);
    assert.equal(await row(1).getByRole('textbox', { name: /费用说明/ }).inputValue(), seed.items[0].description);
    const drag = async (source, target, after = true) => {
      await handle(source).scrollIntoViewIfNeeded();
      const from = await handle(source).boundingBox();
      await page.mouse.move(from.x + from.width / 2, from.y + from.height / 2); await page.mouse.down();
      await page.mouse.move(from.x + 8, from.y + from.height / 2 + 8, { steps: 5 });
      const to = await row(target).boundingBox();
      await page.mouse.move(to.x + 12, to.y + to.height * (after ? .8 : .2), { steps: 10 });
      await page.mouse.up();
    };
    await drag(1, 3);
    assert.deepEqual((await ids()).slice(0, 4), ['order-2', 'order-3', 'order-1', 'order-4']);
    await drag(1, 2, false);
    assert.deepEqual((await ids()).slice(0, 3), ['order-1', 'order-2', 'order-3']);
    assert.equal(await page.getByRole('dialog', { name: '费用明细详情', exact: true }).count(), 0);
    await handle(1).press('Enter');
    await page.getByRole('option', { name: '下移一行', exact: true }).click();
    assert.deepEqual((await ids()).slice(0, 3), ['order-2', 'order-1', 'order-3']);
    await table.getByRole('button', { name: /按升序排列/ }).click();
    await drag(23, 22);
    assert.deepEqual((await ids()).slice(0, 3), ['order-22', 'order-23', 'order-21']);
    assert.equal(await table.getByRole('button', { name: /按升序排列/ }).count(), 1, 'drag switches date sort to manual');
    const pages = page.getByRole('navigation', { name: '申请费用明细分页', exact: true });
    await pages.getByRole('button', { name: '下一页', exact: true }).click();
    const before = await ids();
    await drag(1, 24);
    assert.deepEqual(await ids(), before, 'cross-group drop is rejected');
    await handle(3).press('Enter');
    await page.keyboard.press('Enter');
    assert.ok((await ids()).includes('order-3'), 'moving across a page follows the expense');
    assert.equal((await ids()).at(-1), 'order-3');
    assert.match(await pages.innerText(), /1/);
    const beforeCancel = await ids();
    const start = await handle(3).boundingBox();
    await page.mouse.move(start.x + 8, start.y + 10); await page.mouse.down();
    await page.mouse.move(start.x + 12, start.y - 30, { steps: 5 });
    await page.keyboard.press('Escape'); await page.mouse.up();
    assert.deepEqual(await ids(), beforeCancel, 'Escape cancels dragging');
    await choose(page, '筛选事项分组', '南京出差');
    await drag(25, 24);
    assert.deepEqual(await ids(), ['order-24', 'order-25']);
    await page.getByRole('button', { name: '保存草稿', exact: true }).click();
    await page.getByRole('button', { name: '保存草稿', exact: true }).waitFor();
    const payload = writes.at(-1);
    assert.equal(payload.items.length, seed.items.length);
    for (const original of seed.items) {
      const item = payload.items.find(item => item.id === original.id);
      assert.equal(item.matterGroupId, original.matterGroupId);
      assert.equal(item.amount, original.amount);
      assert.equal(item.description, original.description);
      assert.equal(item.receiptFiles[0].id, original.receiptFiles[0].id);
    }
    await f.open();
    assert.deepEqual(await ids(), payload.items.slice(0, 20).map(item => item.id));
    await row(22).getByRole('button', { name: /^编辑第/ }).click();
    const editor = page.getByRole('dialog', { name: '费用明细详情', exact: true });
    assert.equal(await editor.getByRole('textbox', { name: '费用说明', exact: false }).inputValue(), seed.items[21].description);
    await editor.getByRole('button', { name: '关闭费用明细详情', exact: true }).click();
    await screenshot(page, `group-reorder-expanded-${width}`);
    await f.context.close();
    console.log(`PASS ${width}: real drag up/down, keyboard/menu, date sort, cross-group rejection, cancellation, pagination, filtering, saved identities and reopening.`);
  }
  {
    const { context, page, writes } = await fixture(1440, 0);
    await createGroup(page, '兼容性验证');
    await page.getByRole('button', { name: '保存草稿', exact: true }).click();
    await page.getByRole('alert').getByText(/事项分组正在预览/).waitFor();
    assert.equal(writes.length, 0); await context.close();
  }
  {
    const f = await fixture(1440, 1, { ...saved, matterGroups: [], items: [] });
    await createGroup(f.page, '先创建事项');
    await f.page.getByRole('button', { name: '新增一行', exact: true }).click();
    assert.match(await f.page.getByRole('button', { name: '第1条费用的事项分组', exact: true }).innerText(), /先创建事项/);
    await f.context.close();
  }
  {
    const { context, page, writes } = await fixture(390, 1, saved);
    assert.equal(await page.getByRole('button', { name: '创建事项分组', exact: true }).count(), 0);
    assert.equal(await page.getByRole('table', { name: '费用明细列表', exact: true }).locator('.expense-table-heading-row th').count(), 7);
    await page.getByRole('button', { name: '保存草稿', exact: true }).click();
    await page.getByRole('button', { name: '保存草稿', exact: true }).waitFor();
    assert.deepEqual(writes[0].matterGroups, saved.matterGroups);
    assert.deepEqual(writes[0].items.map(item => item.matterGroupId), saved.items.map(item => item.matterGroupId));
    await context.close(); console.log('PASS mobile: original layout and saved group metadata preserved.');
  }
  {
    const claim = { ...saved, status: 'finance', canEdit: false, canApprove: true, currentNode: '财务初审', currentNodeId: 'finance-first', comments: [] };
    const { context, page, writes } = await fixture(1440, 1, claim);
    const table = page.getByRole('table', { name: '费用与发票明细', exact: true }); await table.waitFor();
    await choose(page, '筛选事项分组', '上海出差');
    assert.equal(await table.locator('tbody tr').count(), 2);
    await page.evaluate(() => { window.print = () => {}; });
    await page.getByRole('button', { name: '打印 / PDF', exact: true }).click();
    assert.ok(await page.locator('.expense-claim-print-items').textContent().then(text => text.includes('事项：上海出差')));
    await table.getByRole('button', { name: '查看第1条费用详情', exact: true }).click();
    const editor = page.getByRole('dialog', { name: '费用明细详情', exact: true });
    assert.equal(await editor.getByRole('group', { name: '事项分组', exact: true }).innerText(), '上海出差');
    assert.equal(await editor.getByRole('button', { name: '事项分组', exact: true }).count(), 0);
    assert.equal(writes.length, 0); await context.close();
    console.log('PASS readonly approval, filter and print. All APIs mocked; no production writes.');
  }
  assert.deepEqual(errors, []);
} finally { await browser.close(); }
