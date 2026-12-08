import assert from 'node:assert/strict';
import { createRequire } from 'node:module';
import { mkdir, readFile } from 'node:fs/promises';
import { EXPENSE_CATEGORY_DEFINITIONS, INVOICE_TITLES } from '../src/data/expenseSeed.js';
import accountingCatalog from '../src/data/expenseAccountingSubjects.json' with { type: 'json' };

const { chromium } = createRequire(import.meta.url)(process.env.PLAYWRIGHT_MODULE || 'playwright');
const origin = process.env.EXPENSE_TEST_ORIGIN || 'http://127.0.0.1:22871';
const artifacts = process.env.EXPENSE_TEST_ARTIFACT_DIR;
const fixture = process.env.EXPENSE_TEST_CATALOG_FIXTURE
  ? JSON.parse(await readFile(process.env.EXPENSE_TEST_CATALOG_FIXTURE, 'utf8')) : null;
const catalogFixture = fixture?.['expense-categories'];
const originalDefaults = fixture ? Object.fromEntries(catalogFixture.data.items.flatMap(row => {
  const subject = fixture['accounting-subjects'].data.items.find(subject => subject.id === row.accountingSubjectId);
  return subject ? [[row.name, subject.name]] : [];
})) : accountingCatalog.defaults;
const serverCategories = catalogFixture ? catalogFixture.data.items.map(row => ({ ...row,
  group: catalogFixture.data.groups.find(group => group.id === row.groupId).name })) : EXPENSE_CATEGORY_DEFINITIONS;
if (artifacts) await mkdir(artifacts, { recursive: true });
const session = { sessionId: 'categories-test', userId: 'admin', name: '隔离管理员', canUseSystemAdmin: true, canManageApp: true,
  expenseDateRangeVersion: 1, expenseRecipientsVersion: 1, expenseAccountingDepartmentVersion: 1, expenseCashSubjectVersion: 1,
  expenseAttributionVersion: 1, invoiceTaxRulesVersion: 3, expenseMatterGroupsVersion: 1, expenseAccountingSubjectVersion: 2,
  expenseItemFieldEditVersion: 2, expenseDraftValidationVersion: 2, expenseCategoryEditVersion: 1, expenseCategoryAmountVersion: 1, expenseAccountingAmountsVersion: 1 };
const department = { deptId: 'product', name: '产品中心', managerUserIds: ['admin'] };
const base = { id: 'category-claim', recordId: 991, revision: 1, claimNumber: 'CATEGORY-TEST', company: INVOICE_TITLES[0].name,
  companyId: String(INVOICE_TITLES[0].id), applicant: session.name, applicantId: session.userId, department: department.name, departmentId: 'product',
  bearer: session.name, bearerId: 'admin', bearerDepartment: department.name, bearerDepartmentId: 'product', recipients: [{ id: 'admin', name: session.name }], reason: '费用类型目录验证',
  expenseStartDate: '2026-11-18', expenseEndDate: '2026-11-18', travelDays: 1, date: '2026-11-18', amount: 10,
  currentNode: '财务初审', currentNodeId: 'finance', submissionRound: 1, comments: [], timeline: [], matterGroups: [],
  approvalItemEditSupported: true, expenseAccountingDepartmentVersion: 1, approvalFinanceEditVersion: 1,
  expenseItemFieldEditVersion: 2, expenseCategoryEditVersion: 1, expenseCategoryAmountVersion: 1,
  items: [{ id: '1', stableId: 'item-1', category: '办公费', requiresInvoice: true, description: '历史费用说明', date: '2026-11-18',
    amount: 10, invoiceAmount: 10, invoiceNo: 'TEST-INVOICE', buyerName: INVOICE_TITLES[0].name, invoiceType: '增值税电子普通发票',
    cashSubject: 'cash', receiptFiles: [], routeFiles: [], supplementFiles: [], reviewItemVersion: 'v1', review: { reviewed: false, version: 0 } }] };
const browser = await chromium.launch({ headless: true, executablePath: process.env.CHROMIUM_PATH,
  args: ['--no-proxy-server', '--host-resolver-rules=MAP * ~NOTFOUND, EXCLUDE 127.0.0.1'] });
let lastPage; const errors = [], diagnostics = [];
try {
  for (const width of [1440, 1024, 390]) {
    let lastPayload = null;
    let stored = structuredClone(base), approval = false, oldBackend = false, failSave = true, writes = 0, expandedLinks = !fixture;
    const serverDefaults = () => expandedLinks ? accountingCatalog.defaults : originalDefaults;
    const context = await browser.newContext({ viewport: { width, height: width === 390 ? 844 : width === 1024 ? 768 : 960 }, locale: 'zh-CN' });
    await context.routeWebSocket('**', socket => socket.send(JSON.stringify({ type: 'connected' })));
    await context.addInitScript(value => sessionStorage.setItem('mj_program_login_session', JSON.stringify(value)), session);
    const claim = () => ({ ...stored, status: approval ? 'finance' : 'draft', canEdit: !approval, canAmend: approval, canApprove: approval });
    await context.route('**/api/**', async route => {
      const request = route.request(), path = new URL(request.url()).pathname;
      let data = { ok: true, items: [], data: [], count: 0 };
      if (!['GET', 'HEAD'].includes(request.method()) && !path.includes('/session')) {
        assert.ok(path.endsWith('/claims/save') || /items\/[^/]+\/amend$/.test(path), path); writes += 1;
        if (failSave) return route.fulfill({ status: 500, json: { error: '模拟保存失败，修改仍保留' } });
        const form = await new Response(request.postDataBuffer(), { headers: { 'content-type': request.headers()['content-type'] } }).formData();
        const body = JSON.parse(form.get('payload')); lastPayload = body;
        const target = path.match(/items\/([^/]+)\/amend$/)?.[1];
        stored.items = body.editField ? stored.items.map(item => {
          if (String(item.id) !== target) return item;
          const updated = { ...item, ...body.items[0] };
          if (body.editField === 'category' && item.category !== updated.category && serverDefaults()[updated.category]) updated.accountingSubject = serverDefaults()[updated.category];
          return updated;
        }) : body.items;
        stored.revision += 1;
        return route.fulfill({ json: { ok: true, item: claim() } });
      }
      if (path.includes('/session')) data = { ok: true, ...session };
      else if (path.endsWith('/directory')) data = { departments: [department], employees: [{ userId: 'admin', name: session.name, departments: [department] }], orgRevision: 1 };
      else if (path.endsWith('/expense-categories')) data = { data: oldBackend ? [{ id: 'old-office', name: '办公费', code: 'OFFICE_EXPENSE', requiresInvoice: true, enabled: true }] : serverCategories,
        revision: catalogFixture?.revision ?? 1, expenseCategoryCatalogVersion: oldBackend ? 0 : 1,
        expenseCategorySubjectVersion: 1, expenseAccountingSubjects: accountingCatalog.subjects, expenseAccountingSubjectDefaults: serverDefaults() };
      else if (path.endsWith('/invoice-titles')) data = { data: INVOICE_TITLES };
      else if (path.endsWith('/claims') || path.endsWith('/approvals') || path.endsWith('/claims/991')) data = { items: [claim()], item: claim(), count: 1 };
      await route.fulfill({ json: data });
    });
    const page = await context.newPage(); lastPage = page; page.setDefaultTimeout(15000);
    page.on('pageerror', error => errors.push(error.message));
    page.on('console', message => { if (message.type() === 'error') diagnostics.push(message.text()); });
    page.on('requestfailed', request => diagnostics.push(`${request.url()} ${request.failure()?.errorText}`)); page.on('dialog', dialog => dialog.accept());
    async function open() {
      await page.goto(origin + '/maijie-expense/' + (approval ? 'approvals/' : 'documents/'));
      await page.getByRole('button', { name: approval ? '打开CATEGORY-TEST审批详情' : '打开CATEGORY-TEST详情', exact: true }).click();
    }
    await open();
    if (width === 390) {
      assert.equal(await page.getByRole('navigation', { name: '费用类型分组' }).count(), 0);
      assert.equal(await page.locator('.expense-grouped-menu').count(), 0);
      if (artifacts) await page.screenshot({ path: `${artifacts}/categories-mobile.png` });
      await context.close(); continue;
    }
    const trigger = page.getByRole('button', { name: '第1条费用的费用类型', exact: true });
    await trigger.waitFor(); assert.match(await trigger.innerText(), /办公费/);
    // A new API accepts unchanged historical types even if absent from new choices.
    failSave = false;
    await page.getByRole('button', { name: '保存草稿', exact: true }).click();
    await page.waitForFunction(() => [...document.querySelectorAll('button')].some(el => el.textContent.includes('保存草稿') && !el.disabled));
    assert.equal(writes, 1); assert.equal(stored.items[0].category, '办公费');
    failSave = true;
    await trigger.click();
    const menu = page.getByRole('dialog', { name: '第1条费用的费用类型选择', exact: true });
    await menu.waitFor();
    assert.equal(await menu.getByRole('navigation').getByRole('button').count(), 17);
    assert.equal(await menu.getByRole('option').count(), 82);
    assert.equal(await menu.getByRole('group', { name: '认证费', exact: true }).getByRole('heading', { level: 4 }).innerText(), '认证费');
    assert.equal(await menu.getByRole('group', { name: '认证费', exact: true }).getByRole('option').innerText(), '认证费');
    const categoryLayout = {
      groups: await menu.getByRole('navigation').getByRole('button').allTextContents(),
      headings: await menu.getByRole('heading', { level: 4 }).allTextContents(),
      options: await menu.getByRole('option').allTextContents(),
    };
    assert.equal(await menu.getByRole('group', { name: '差旅费-跨区交通费', exact: true }).getByRole('option').count(), 4);
    assert.equal(await menu.getByRole('option', { name: '高铁票', exact: true }).count(), 0);
    assert.equal(await menu.getByRole('option', { name: '办公费', exact: true }).count(), 0);
    const search = menu.getByRole('combobox');
    assert.equal(await search.evaluate(el => el === document.activeElement), true);
    if (artifacts) await page.screenshot({ path: `${artifacts}/categories-overview-${width}.png` });
    await search.press('Escape'); await menu.waitFor({ state: 'hidden' });
    assert.equal(await trigger.evaluate(el => el === document.activeElement), true);
    await trigger.click();
    await menu.getByRole('navigation').getByRole('button', { name: '集成项目', exact: true }).click();
    await menu.getByRole('option', { name: '集成项目-自营工程款-现场费用-其他人工费', exact: true }).scrollIntoViewIfNeeded();
    const dimensions = await menu.evaluate(el => ({ width: el.clientWidth, scroll: el.scrollWidth, left: el.getBoundingClientRect().left, right: el.getBoundingClientRect().right, bottom: el.getBoundingClientRect().bottom, height: innerHeight }));
    assert.ok(dimensions.scroll <= dimensions.width + 1 && dimensions.left >= 0 && dimensions.right <= width && dimensions.bottom <= dimensions.height, JSON.stringify(dimensions));
    if (artifacts) await menu.screenshot({ path: `${artifacts}/categories-groups-${width}.png` });
    await search.fill('生产'); assert.equal(await menu.getByRole('option').count(), 4);
    await menu.getByRole('option', { name: '生产设备维修费', exact: true }).focus();
    await page.keyboard.press('Tab'); await page.keyboard.press('Enter');
    await menu.waitFor({ state: 'hidden' }); assert.match(await trigger.innerText(), /车间工具/);
    assert.match(await page.getByRole('button', { name: '第1条费用的财务核算科目', exact: true }).innerText(), /车间工具/);
    await trigger.click();
    await search.fill('没有这种类型'); await menu.getByRole('status').filter({ hasText: '没有匹配' }).waitFor();
    await search.fill('火车'); await search.press('ArrowDown'); await search.press('Enter');
    await menu.waitFor({ state: 'hidden' }); assert.match(await trigger.innerText(), /火车/);
    assert.equal(await trigger.evaluate(el => el === document.activeElement), true);
    await page.getByRole('button', { name: '保存草稿', exact: true }).click();
    await page.getByText('模拟保存失败，修改仍保留', { exact: true }).first().waitFor();
    assert.match(await trigger.innerText(), /火车/);
    failSave = false; await page.getByRole('button', { name: '保存草稿', exact: true }).click();
    await page.waitForFunction(() => [...document.querySelectorAll('button')].some(el => el.textContent.includes('保存草稿') && !el.disabled));
    assert.equal(stored.items[0].category, '火车');
    await open(); assert.match(await trigger.innerText(), /火车/);
    const subjectTrigger = page.getByRole('button', { name: '第1条费用的财务核算科目', exact: true });
    await subjectTrigger.click();
    const subjectMenu = page.getByRole('dialog', { name: '第1条费用的财务核算科目选择', exact: true });
    assert.deepEqual({
      groups: await subjectMenu.getByRole('navigation').getByRole('button').allTextContents(),
      headings: await subjectMenu.getByRole('heading', { level: 4 }).allTextContents(),
      options: await subjectMenu.getByRole('option').allTextContents(),
    }, categoryLayout);
    assert.equal(await subjectMenu.getByRole('option', { name: '差旅费-跨区交通费', exact: true }).count(), 0);
    assert.equal(await subjectMenu.getByRole('option', { name: '火车', exact: true }).getAttribute('aria-selected'), 'true');
    assert.equal(await subjectMenu.getByRole('option', { name: '飞机', exact: true }).getAttribute('aria-selected'), 'false');
    if (artifacts) await subjectMenu.screenshot({ path: `${artifacts}/subject-hierarchy-${width}.png` });
    // Same-name headings remain visible; only the leaf is keyboard-selectable.
    await subjectMenu.getByRole('combobox').fill('认证费');
    assert.equal(await subjectMenu.getByRole('option').count(), 1);
    assert.equal(await subjectMenu.getByRole('group', { name: '认证费', exact: true }).getByRole('heading', { level: 4 }).innerText(), '认证费');
    const activeId = await subjectMenu.getByRole('combobox').getAttribute('aria-activedescendant');
    assert.equal(activeId, await subjectMenu.getByRole('option').getAttribute('id'));
    await subjectMenu.getByRole('combobox').press('Enter');
    assert.match(await trigger.innerText(), /认证费/);
    assert.match(await subjectTrigger.innerText(), /认证费/);
    await subjectTrigger.click();
    assert.equal(await subjectMenu.getByRole('option', { name: '认证费', exact: true }).getAttribute('aria-selected'), 'true');
    if (artifacts) await subjectMenu.screenshot({ path: `${artifacts}/subject-same-name-${width}.png` });
    await subjectMenu.getByRole('combobox').fill('住宿');
    await subjectMenu.getByRole('option', { name: '住宿', exact: true }).click();
    assert.match(await trigger.innerText(), /住宿/);
    assert.match(await subjectTrigger.innerText(), /差旅费-住宿费/);
    await subjectTrigger.click(); await subjectMenu.getByRole('combobox').fill('认证费');
    await subjectMenu.getByRole('option', { name: '认证费', exact: true }).click();
    assert.match(await trigger.innerText(), /认证费/);
    await subjectTrigger.click(); await subjectMenu.getByRole('combobox').fill('住宿');
    await subjectMenu.getByRole('option', { name: '住宿', exact: true }).click();
    assert.match(await subjectTrigger.innerText(), /差旅费-住宿费/);
    await subjectTrigger.click(); await subjectMenu.getByRole('button', { name: '清除所选科目', exact: true }).click();
    await subjectTrigger.click(); assert.equal(await subjectMenu.getByRole('button', { name: '清除所选科目', exact: true }).count(), 0);
    await subjectMenu.getByRole('combobox').fill('火车'); await subjectMenu.getByRole('combobox').press('Enter');
    assert.match(await trigger.innerText(), /火车/);
    await page.getByRole('button', { name: '保存草稿', exact: true }).click();
    await page.waitForFunction(() => [...document.querySelectorAll('button')].some(el => el.textContent.includes('保存草稿') && !el.disabled));
    assert.equal(stored.items[0].category, '火车');
    approval = true; await open();
    const approvalTrigger = page.getByRole('button', { name: '修改第1条费用的费用类型', exact: true });
    await approvalTrigger.click();
    const editor = page.getByRole('dialog', { name: '修改费用类型', exact: true });
    await editor.getByRole('button', { name: '费用类型', exact: true }).click();
    const approvalMenu = page.getByRole('dialog', { name: '费用类型选择', exact: true });
    assert.equal(await approvalMenu.getByRole('navigation').getByRole('button').count(), 17);
    assert.equal(await approvalMenu.getByRole('option').count(), 82);
    await approvalMenu.getByRole('combobox').fill('认证费');
    await approvalMenu.getByRole('option', { name: '认证费', exact: true }).click();
    if (fixture) {
      const previousWrites = writes;
      await editor.getByRole('button', { name: '保存此项', exact: true }).click();
      await page.getByText('费用类型关联科目需发布配套后端后保存，当前修改已保留。', { exact: true }).first().waitFor();
      assert.equal(writes, previousWrites);
      expandedLinks = true; await open();
      await approvalTrigger.click(); await editor.getByRole('button', { name: '费用类型', exact: true }).click();
      await approvalMenu.getByRole('combobox').fill('认证费');
      await approvalMenu.getByRole('option', { name: '认证费', exact: true }).click();
    }
    await editor.getByRole('button', { name: '保存此项', exact: true }).click();
    await editor.waitFor({ state: 'detached' });
    assert.equal(stored.items[0].category, '认证费');
    assert.equal(stored.items[0].accountingSubject, '认证费');
    assert.match(await approvalTrigger.innerText(), /认证费/);
    await page.getByRole('button', { name: '查看第1条费用详情', exact: true }).click();
    const detail = page.getByRole('dialog', { name: '费用明细详情', exact: true });
    assert.match(await detail.getByRole('button', { name: '修改费用类型', exact: true }).innerText(), /认证费/);
    await detail.getByRole('button', { name: '关闭费用明细详情', exact: true }).click();
    // Subject popup leaf selections save both fields through the scoped category API.
    const subjectEditTrigger = page.getByRole('button', { name: '修改第1条费用的财务核算科目', exact: true });
    await subjectEditTrigger.click();
    const subjectEditor = page.getByRole('dialog', { name: '修改财务核算科目', exact: true });
    await subjectEditor.getByRole('button', { name: '财务核算科目', exact: true }).click();
    const reviewSubjectMenu = page.getByRole('dialog', { name: '财务核算科目选择', exact: true });
    assert.equal(await reviewSubjectMenu.getByRole('option', { name: '认证费', exact: true }).getAttribute('aria-selected'), 'true');
    await reviewSubjectMenu.getByRole('combobox').fill('住宿');
    await reviewSubjectMenu.getByRole('option', { name: '住宿', exact: true }).click();
    await subjectEditor.getByRole('button', { name: '保存此项', exact: true }).click();
    await subjectEditor.waitFor({ state: 'detached' });
    assert.equal(lastPayload.editField, 'category'); assert.deepEqual(lastPayload.items, [{ category: '住宿' }]);
    assert.equal(stored.items[0].accountingSubject, '差旅费-住宿费');
    const originalAmount = stored.items[0].amount;
    // Changing between leaves sharing one subject keeps the final leaf and amount.
    await subjectEditTrigger.click(); await subjectEditor.getByRole('button', { name: '财务核算科目', exact: true }).click();
    await reviewSubjectMenu.getByRole('combobox').fill('火车'); await reviewSubjectMenu.getByRole('option', { name: '火车', exact: true }).click();
    await subjectEditor.getByRole('button', { name: '财务核算科目', exact: true }).click();
    assert.equal(await reviewSubjectMenu.getByRole('option', { name: '火车', exact: true }).getAttribute('aria-selected'), 'true');
    await reviewSubjectMenu.getByRole('combobox').fill('飞机'); await reviewSubjectMenu.getByRole('option', { name: '飞机', exact: true }).click();
    await subjectEditor.getByRole('button', { name: '保存此项', exact: true }).click(); await subjectEditor.waitFor({ state: 'detached' });
    assert.equal(lastPayload.editField, 'category'); assert.equal(stored.items[0].category, '飞机');
    assert.equal(stored.items[0].accountingSubject, '差旅费-跨区交通费');
    assert.equal(stored.items[0].amount, originalAmount);
    // Historical independent subjects remain displayed; reselecting restores the link.
    stored.items[0].category = '住宿'; stored.items[0].accountingSubject = '招待费'; await open();
    assert.match(await subjectEditTrigger.innerText(), /招待费/);
    await approvalTrigger.click(); await editor.getByRole('button', { name: '费用类型', exact: true }).click();
    await approvalMenu.getByRole('combobox').fill('住宿'); await approvalMenu.getByRole('option', { name: '住宿', exact: true }).click();
    await editor.getByRole('button', { name: '保存此项', exact: true }).click(); await editor.waitFor({ state: 'detached' });
    assert.equal(lastPayload.editField, 'accountingSubject'); assert.equal(stored.items[0].accountingSubject, '差旅费-住宿费');
    assert.equal(stored.items[0].amount, originalAmount);
    // Bulk subject selection handles mixed existing categories and preserves all amounts.
    stored.items.push({ ...structuredClone(stored.items[0]), id: '2', stableId: 'item-2', category: '火车', accountingSubject: '招待费', amount: 20 });
    await open(); await page.getByRole('button', { name: '批量操作', exact: true }).click();
    await page.getByRole('checkbox', { name: '选择第1条费用', exact: true }).check();
    await page.getByRole('checkbox', { name: '选择第2条费用', exact: true }).check();
    await page.getByRole('button', { name: '设置财务核算科目', exact: true }).click();
    const bulkEditor = page.getByRole('dialog', { name: '批量设置财务核算科目', exact: true });
    await bulkEditor.getByRole('button', { name: '批量财务核算科目', exact: true }).click();
    const bulkMenu = page.getByRole('dialog', { name: '批量财务核算科目选择', exact: true });
    await bulkMenu.getByRole('combobox').fill('火车'); await bulkMenu.getByRole('option', { name: '火车', exact: true }).click();
    await bulkEditor.getByRole('button', { name: '确认并保存', exact: true }).click(); await bulkEditor.waitFor({ state: 'detached' });
    assert.deepEqual(stored.items.map(item => [item.category, item.accountingSubject, item.amount]), [['火车','差旅费-跨区交通费',originalAmount], ['火车','差旅费-跨区交通费',20]]);
    // Old API still displays the complete preview catalog but cannot persist a new name.
    oldBackend = true; approval = false; stored = structuredClone(base); await open();
    await trigger.click(); await menu.getByRole('combobox').fill('产品安装');
    await menu.getByRole('option', { name: '产品安装', exact: true }).click();
    const previousWrites = writes;
    await page.getByRole('button', { name: '保存草稿', exact: true }).click();
    await page.getByText(/新费用类型正在预览，配套后端发布后可保存/).first().waitFor();
    assert.equal(writes, previousWrites);
    assert.match(await trigger.innerText(), /产品安装/);
    await context.close();
  }
  assert.deepEqual(errors, []);
  console.log('Expense categories passed: identical 17-group / 82-type menus with same-name headings, leaf-only selection and accurate selected type, search and keyboard, desktop 1440/1024, mobile 390, application/approval/detail/bulk paired saves, legacy display, save/retry and old backend protection.');
} catch (error) { console.error('Browser page errors:', errors, 'Diagnostics:', diagnostics, 'URL:', lastPage?.url());
  if (artifacts && lastPage && !lastPage.isClosed()) await lastPage.screenshot({ path: `${artifacts}/categories-failure.png`, fullPage: true });
  throw error;
} finally { await browser.close(); }
