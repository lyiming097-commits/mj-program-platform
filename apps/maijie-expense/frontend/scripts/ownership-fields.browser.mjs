import assert from 'node:assert/strict';
import { createRequire } from 'node:module';
import { mkdir, writeFile } from 'node:fs/promises';
import { EXPENSE_CATEGORY_DEFINITIONS, INVOICE_TITLES } from '../src/data/expenseSeed.js';

const { chromium } = createRequire(import.meta.url)(process.env.PLAYWRIGHT_MODULE || 'playwright');
const origin = process.env.EXPENSE_TEST_ORIGIN || 'http://127.0.0.1:22005';
assert.ok(/^http:\/\/127\.0\.0\.1:\d+$/.test(origin), 'Use a local preview/build with all APIs mocked');
const artifacts = process.env.EXPENSE_TEST_ARTIFACT_DIR;
if (artifacts) await mkdir(artifacts, { recursive: true });
const session = { sessionId: 'bulk-edit-isolated', userId: 'tester', name: '隔离验证员', canUseSystemAdmin: true, canManageApp: true,
  expenseDateRangeVersion: 1, expenseRecipientsVersion: 1, expenseAccountingDepartmentVersion: 3, expenseCashSubjectVersion: 1, expenseDraftValidationVersion: 2,
  expenseAttributionVersion: 1, invoiceTaxRulesVersion: 4, expenseMatterGroupsVersion: 1, expenseAccountingSubjectVersion: 2,
  expenseOwnershipEditVersion: 2, expenseItemFieldEditVersion: 2, expenseCategoryEditVersion: 1, expenseCategoryAmountVersion: 1, expenseAccountingAmountsVersion: 1 };
const departments = [{ deptId: 'own', name: '业务部', managerUserIds: ['tester'] }, { deptId: 'other', name: '研发部', managerUserIds: ['other-person'], pinyin: 'yanfabu', pinyinInitials: 'yfb' },
  { deptId: 'disabled', name: '停用部门', expenseEnabled: false }];
const employees = [{ userId: 'tester', name: session.name, departments: [departments[0]] }, { userId: 'other-person', name: '研发承担人', departments: [departments[1]], pinyin: 'yanfachengdanren', pinyinInitials: 'yf cdr' },
  { userId: 'disabled-person', name: '停用部门员工', departments: [departments[2]] }, { userId: 'unassigned-person', name: '无部门员工', departments: [] }];
const project = { id: 'p1', name: '配置工程项目', bearers: [{ id: 'tester', name: session.name }, { id: 'other-person', name: '研发承担人' }] };
const makeClaim = () => ({ id: 'bulk-claim', recordId: 991, revision: 1, updatedAt: 'v1', claimNumber: 'OWNERSHIP-TEST',
  company: INVOICE_TITLES[0].name, companyId: String(INVOICE_TITLES[0].id), applicant: session.name, applicantId: session.userId,
  department: '业务部', departmentId: 'own', bearer: session.name, bearerId: session.userId, bearerDepartment: '业务部', bearerDepartmentId: 'own',
  recipients: [{ id: session.userId, name: session.name }], reason: '费用批量设置隔离验证', cashSubject: 'cash',
  expenseStartDate: '2026-11-24', expenseEndDate: '2026-11-24', travelDays: 1, date: '2026-11-24', amount: 246.9,
  currentNode: '财务初审', currentNodeId: 'finance', submissionRound: 1, comments: [], timeline: [], matterGroups: [{ id: 'group-old', name: '原事项', color: 'blue' }, { id: 'group-other', name: '已有事项', color: 'teal' }],
  approvalItemEditSupported: true, approvalItemDeleteSupported: true, approvalItemMatterGroupCreateSupported: true, approvalFinanceEditVersion: 1, expenseAccountingDepartmentVersion: 3,
  expenseOwnershipEditVersion: 2, expenseItemFieldEditVersion: 2, expenseCategoryEditVersion: 1, expenseCategoryAmountVersion: 1, invoiceTaxRulesVersion: 4,
  items: Array.from({ length: 2 }, (_, i) => ({ id: String(i + 1), stableId: 'line-' + (i + 1), category: '办公用品', calculationCategory: '办公用品',
    matterGroupId: 'group-old', description: '原费用说明 ' + (i + 1), date: '2026-11-24', requiresInvoice: false, amount: 123.45, invoiceAmount: 0,
    amountWithoutTax: 123.45, deductibleTax: 0, expenseAttribution: 'department', accountingDepartment: i === 0 ? null : { id: 'own', name: '业务部', managerId: 'tester', managerName: session.name,
      bearers: [{ id: 'tester', name: session.name, amount: 10 }] },
    receiptFiles: [], routeFiles: [], supplementFiles: [{ id: 1000 + i, name: '原附件.png', type: 'image/png' }],
    reviewItemVersion: 'v1-' + i, review: { reviewed: true, version: 1 } })) });
const browser = await chromium.launch({ headless: true, args: ['--no-proxy-server', '--host-resolver-rules=MAP * ~NOTFOUND, EXCLUDE 127.0.0.1'] });
const results = []; let lastPage;
try {
  for (const scenario of [{ width: 1440 }, { width: 1024 }, { width: 1440, unsupported: true }, { width: 390 }]) {
    const { width } = scenario;
    let stored = makeClaim(), approval = false, readonly = false, failId = '', failStatus = 503, loseResponse = false, hold = false, release;
    const writes = [], committed = new Map(), errors = [];
    const claim = () => ({ ...stored, status: approval ? 'finance' : 'draft', canEdit: !approval, canApprove: approval && !readonly, canAmend: approval && !readonly, expenseOwnershipEditVersion: scenario.unsupported ? 0 : 2 });
    const context = await browser.newContext({ viewport: { width, height: width < 768 ? 844 : 960 }, locale: 'zh-CN', reducedMotion: 'reduce' });
    await context.routeWebSocket('**', socket => socket.send(JSON.stringify({ type: 'connected' })));
    await context.addInitScript(value => sessionStorage.setItem('mj_program_login_session', JSON.stringify(value)), session);
    await context.route('**/api/**', async route => {
      const request = route.request(), path = new URL(request.url()).pathname;
      let data = { ok: true, items: [], data: [], count: 0, total: 0 };
      if (!['GET', 'HEAD'].includes(request.method()) && !path.includes('/session')) {
        assert.ok(path.endsWith('/claims/save') || /\/items\/\d+\/(amend|delete)$/.test(path), 'Unexpected production write ' + path);
        const form = path.endsWith('/delete') ? null : await new Response(request.postDataBuffer(), { headers: { 'content-type': request.headers()['content-type'] } }).formData();
        const body = form ? JSON.parse(form.get('payload')) : request.postDataJSON(); writes.push({ path, body });
        if (path.endsWith('/claims/save')) {
          stored = { ...stored, ...body, recordId: 991, revision: stored.revision + 1, updatedAt: 'v' + (stored.revision + 1) };
          stored.amount = stored.items.reduce((sum, item) => sum + item.amount, 0);
        } else {
          const id = path.match(/items\/(\d+)/)[1];
          if (hold) await new Promise(resolve => { release = resolve; });
          if (id === failId) return route.fulfill({ status: failStatus, json: { error: failStatus === 409 ? '隔离版本冲突，请重新打开单据' : '隔离保存中断，请重试' } });
          if (!committed.has(body.operationKey)) {
            assert.equal(body.revision, stored.revision);
            const previous = stored.items.find(item => item.id === id);
            assert.equal(body.itemVersion, previous.reviewItemVersion);
            assert.equal(body.nodeId, stored.currentNodeId);
            if (body.newMatterGroup) stored.matterGroups.push(body.newMatterGroup);
            if (path.endsWith('/delete')) stored.items = stored.items.filter(item => item.id !== id);
            else {
              if (body.editField === 'accountingDepartment' && previous.expenseAttribution !== body.items[0].expenseAttribution) {
                previous.accountingDepartment = body.items[0].expenseAttribution === 'department' ? {
                  bearers: [{ id: session.userId, name: session.name, departmentId: 'own', departmentName: '业务部', amount: previous.amount }],
                } : null;
                previous.projectId = ''; previous.projectName = ''; previous.projectBearers = [];
              }
              if (body.editField === 'project') {
                previous.projectName = project.name;
                previous.projectBearers = project.bearers;
              }
              stored.items = stored.items.map(item => item.id === id ? { ...item, ...body.items[0], review: { reviewed: false, version: 2 }, reviewItemVersion: 'v' + (stored.revision + 1) } : item);
            }
            stored.amount = stored.items.reduce((sum, item) => sum + item.amount, 0);
            stored.revision++; committed.set(body.operationKey, structuredClone(body));
            if (loseResponse) { loseResponse = false; return route.fulfill({ status: 503, json: { error: '隔离响应丢失，请重试' } }); }
          } else assert.deepEqual(body, committed.get(body.operationKey));
        }
        return route.fulfill({ json: { ok: true, item: claim() } });
      }
      if (path.includes('/session')) data = { ok: true, ...session };
      else if (path.endsWith('/directory')) data = { departments, employees, orgRevision: 1 };
      else if (path.endsWith('/expense-categories')) data = { data: EXPENSE_CATEGORY_DEFINITIONS, expenseCategoryCatalogVersion: 1 };
      else if (path.endsWith('/invoice-titles')) data = { data: INVOICE_TITLES };
      else if (path.endsWith('/projects')) data = { items: [project], total: 1, hasNext: false };
      else if (path.endsWith('/claims') || path.endsWith('/approvals') || path.endsWith('/claims/991')) data = { items: [claim()], item: claim(), count: 1, page: 1, pages: 1 };
      await route.fulfill({ json: data });
    });
    const page = await context.newPage(); lastPage = page; page.setDefaultTimeout(10000);
    page.on('pageerror', error => errors.push(error.message)); page.on('dialog', dialog => dialog.accept());
    async function open() {
      await page.goto(origin + '/maijie-expense/' + (approval ? 'approvals/' : 'documents/'));
      await page.getByRole('button', { name: approval ? '打开OWNERSHIP-TEST审批详情' : '打开OWNERSHIP-TEST详情', exact: true }).click();
    }

    async function choose(picker, option) {
      await picker.click();
      await page.getByRole('option', { name: option, exact: true }).click();
    }
    async function chooseDepartment(dialog, option = /^研发部/) {
      const department = dialog.getByRole('combobox', { name: '选择费用承担人或部门', exact: true });
      const employee = dialog.getByRole('combobox', { name: '选择费用承担人', exact: true });
      await department.waitFor();
      assert.equal(await employee.count(), 0);
      if (await department.getAttribute('aria-expanded') !== 'true') await department.click();
      const list = page.locator('#' + await department.getAttribute('aria-controls'));
      await list.getByRole('option', { name: option }).click();
      const employees = page.locator('#' + await employee.getAttribute('aria-controls'));
      await employees.waitFor();
      assert.equal(await department.count(), 0);
      return employees;
    }
    async function field(name) {
      await page.getByRole('button', { name: `修改第1条费用的${name}`, exact: true }).click();
      return page.getByRole('dialog', { name: `修改${name}`, exact: true });
    }
    async function save(dialog) {
      await dialog.getByRole('button', { name: '保存此项', exact: true }).click();
      await dialog.waitFor({ state: 'hidden' });
    }
    await open();
    if (width < 768) {
      assert.equal(await page.getByLabel('本条报销金额').count(), 0);
      assert.equal(await page.getByRole('group', { name: '费用明细批量操作', exact: true }).count(), 0);
      results.push({ width, mobileUnchanged: true }); await context.close(); continue;
    }
    // Application table owns three independent fields; amount remains visible during allocation.
    await page.getByRole('button', { name: '第1条费用的费用承担人', exact: true }).click();
    let dialog = page.getByRole('dialog', { name: '修改费用承担人', exact: true });
    await dialog.getByLabel('本条报销金额').waitFor();
    assert.match(await dialog.getByLabel('本条报销金额').innerText(), /123\.45/);
    const defaultPerson = dialog.getByRole('button', { name: '更换承担人' + session.name, exact: true });
    const personStyle = await defaultPerson.evaluate(node => { const css = getComputedStyle(node); return { border: css.borderTopWidth, height: node.getBoundingClientRect().height }; });
    assert.equal(personStyle.border, '1px');
    assert.ok(personStyle.height >= 40);
    assert.equal(await dialog.getByRole('button', { name: '添加新的费用承担人', exact: true }).evaluate(node => getComputedStyle(node).fontSize), '12px');
    const managerAmount = dialog.getByRole('spinbutton', { name: session.name + '的承担金额', exact: true });
    assert.equal(await managerAmount.inputValue(), '123.45');
    await managerAmount.fill('80.25');
    assert.equal(await dialog.getByRole('combobox').count(), 0);
    await dialog.getByRole('button', { name: '添加新的费用承担人', exact: true }).click();
    const search = dialog.getByRole('combobox', { name: '选择费用承担人或部门', exact: true });
    const searchMenu = page.locator('#' + await search.getAttribute('aria-controls'));
    await search.fill('不存在的人员');
    await searchMenu.getByText('未找到匹配的人员或部门', { exact: true }).waitFor();
    for (const keyword of ['研发承担人', 'YAN-FA-CHENG-DAN-REN', 'yf cdr', 'other-person']) {
      await search.fill(keyword);
      await searchMenu.getByRole('option', { name: /^研发部 · 研发承担人/ }).waitFor();
    }
    await search.fill('停用部门');
    await searchMenu.getByText('未找到匹配的人员或部门', { exact: true }).waitFor();
    await search.fill('无部门员工');
    await searchMenu.getByText('未找到匹配的人员或部门', { exact: true }).waitFor();
    await search.fill('yfb');
    await searchMenu.getByRole('option', { name: /^研发部 部门/ }).waitFor();
    await searchMenu.getByRole('option', { name: /^研发部 · 研发承担人/ }).waitFor();
    if (artifacts) await page.screenshot({ path: `${artifacts}/bearer-search-${width}.png` });
    await search.fill('');
    await searchMenu.getByRole('option', { name: /^研发部 · 研发承担人/ }).waitFor({ state: 'hidden' });
    const menu = await chooseDepartment(dialog);
    assert.equal(await menu.getByRole('option').count(), 1);
    await menu.getByRole('button', { name: '返回部门', exact: true }).click();
    const otherMenu = await chooseDepartment(dialog, /^业务部/);
    assert.equal(await otherMenu.getByRole('option', { name: /研发承担人/ }).count(), 0);
    assert.equal(await otherMenu.getByRole('option', { name: /隔离验证员/ }).getAttribute('aria-disabled'), 'true');
    await otherMenu.getByRole('button', { name: '返回部门', exact: true }).click();
    const devMenu = await chooseDepartment(dialog);
    await devMenu.getByRole('option', { name: /^研发部 · 研发承担人/ }).click();
    await dialog.getByRole('spinbutton', { name: '研发承担人的承担金额', exact: true }).fill('43.20');
    assert.match(await dialog.innerText(), /承担金额合计\s*[¥￥]123\.45/);
    if (artifacts) await page.screenshot({ path: `${artifacts}/bearer-application-${width}.png` });
    await save(dialog);
    await page.getByRole('button', { name: '第1条费用的费用承担人', exact: true }).click();
    dialog = page.getByRole('dialog', { name: '修改费用承担人', exact: true });
    assert.equal(await dialog.getByRole('spinbutton', { name: session.name + '的承担金额', exact: true }).inputValue(), '80.25');
    await dialog.getByRole('button', { name: '取消', exact: true }).click();
    await choose(page.getByRole('combobox', { name: '第1条费用的费用归属', exact: true }), '项目费用');
    await choose(page.getByRole('combobox', { name: '第1条费用的工程项目', exact: true }), '配置工程项目');
    await choose(page.getByRole('combobox', { name: '第1条费用的费用归属', exact: true }), '部门费用');
    const defaultBearer = page.getByRole('button', { name: '第1条费用的费用承担人', exact: true });
    assert.match(await defaultBearer.innerText(), /业务部.*隔离验证员.*123\.45/);
    await choose(page.getByRole('combobox', { name: '第1条费用的费用归属', exact: true }), '项目费用');
    await choose(page.getByRole('combobox', { name: '第1条费用的工程项目', exact: true }), '配置工程项目');
    const savedResponse = page.waitForResponse(response => response.url().endsWith('/claims/save'));
    await page.getByRole('button', { name: '保存草稿', exact: true }).click(); await savedResponse;
    assert.equal(stored.items[0].projectId, 'p1');
    assert.deepEqual(stored.items[0].projectBearers, project.bearers);
    approval = true; stored = makeClaim(); await open();
    dialog = await field('费用归属');
    assert.equal(await dialog.getByRole('combobox').count(), 1);
    await choose(dialog.getByRole('combobox', { name: '费用归属', exact: true }), '项目费用');
    assert.equal(await dialog.getByRole('combobox').count(), 1);
    assert.equal(await dialog.getByRole('combobox', { name: '工程项目', exact: true }).count(), 0);
    if (artifacts) await page.screenshot({ path: `${artifacts}/ownership-approval-${width}${scenario.unsupported ? '-old-api' : ''}.png` });
    if (scenario.unsupported) {
      const count = writes.length;
      await dialog.getByRole('button', { name: '保存此项', exact: true }).click();
      await dialog.getByRole('alert').filter({ hasText: '费用归属独立保存需发布配套后端' }).waitFor();
      assert.equal(writes.length, count);
      assert.match(await dialog.getByRole('combobox').innerText(), /项目费用/);
      results.push({ ...scenario, preservesUnsavedSelection: true, noUnsupportedWrites: true });
      await context.close(); continue;
    }
    await save(dialog);
    assert.deepEqual(writes.at(-1).body.items, [{ expenseAttribution: 'project' }]);
    assert.equal(writes.at(-1).body.editField, 'accountingDepartment');
    assert.equal(stored.items[0].projectId, '');
    await page.reload(); await page.getByRole('button', { name: '打开OWNERSHIP-TEST审批详情', exact: true }).click();
    dialog = await field('工程项目');
    await choose(dialog.getByRole('combobox', { name: '工程项目', exact: true }), '配置工程项目');
    await save(dialog);
    assert.equal(stored.items[0].projectId, 'p1');
    assert.deepEqual(stored.items[0].projectBearers, project.bearers);
    dialog = await field('费用归属');
    await choose(dialog.getByRole('combobox', { name: '费用归属', exact: true }), '部门费用');
    assert.equal(await dialog.getByRole('combobox').count(), 1);
    await save(dialog);
    assert.equal(stored.items[0].projectId, '');
    assert.equal(stored.items[0].accountingDepartment.bearers[0].id, session.userId);
    assert.equal(stored.items[0].accountingDepartment.bearers[0].amount, 123.45);
    dialog = await field('费用承担人');
    assert.match(await dialog.getByLabel('本条报销金额').innerText(), /123\.45/);
    await dialog.getByRole('button', { name: '更换承担人' + session.name, exact: true }).click();
    const people = await chooseDepartment(dialog);
    await people.getByRole('option', { name: /^研发部 · 研发承担人/ }).click();
    assert.equal(await dialog.getByRole('spinbutton', { name: '研发承担人的承担金额', exact: true }).inputValue(), '123.45');
    if (artifacts) await page.screenshot({ path: `${artifacts}/bearer-approval-${width}.png` });
    await save(dialog);
    assert.equal(stored.items[0].accountingDepartment.bearers[0].amount, 123.45);
    assert.equal(stored.items[0].amount, 123.45);
    assert.equal(stored.items[0].supplementFiles[0].id, 1000);
    dialog = await field('费用承担人');
    await dialog.getByRole('button', { name: '更换承担人研发承担人', exact: true }).click();
    const directSearch = dialog.getByRole('combobox', { name: '选择费用承担人或部门', exact: true });
    await directSearch.fill(session.name);
    const directMenu = page.locator('#' + await directSearch.getAttribute('aria-controls'));
    await directMenu.getByRole('option', { name: /^业务部 · 隔离验证员/ }).waitFor();
    await directSearch.press('ArrowDown');
    await directSearch.press('Enter');
    assert.equal(await dialog.getByRole('spinbutton', { name: session.name + '的承担金额', exact: true }).inputValue(), '123.45');
    await save(dialog);
    assert.equal(stored.items[0].accountingDepartment.bearers[0].id, session.userId);
    assert.equal(stored.items[0].accountingDepartment.bearers[0].departmentName, '业务部');
    await page.reload(); await page.getByRole('button', { name: '打开OWNERSHIP-TEST审批详情', exact: true }).click();
    dialog = await field('费用承担人');
    assert.equal(await dialog.getByRole('spinbutton', { name: session.name + '的承担金额', exact: true }).inputValue(), '123.45');
    await dialog.getByRole('button', { name: '取消', exact: true }).click();
    assert.deepEqual(errors, []);
    assert.ok(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth + 1));
    results.push({ width, independentOwnership: true, applicationAllocation: true, approvalProjectThenBearers: true, reloadPersists: true });
    await context.close();
  }
  console.log(JSON.stringify({ ok: true, scenarios: results }, null, 2));
} catch (error) {
  if (lastPage && artifacts) { await lastPage.screenshot({ path: `${artifacts}/failure.png` }); await writeFile(`${artifacts}/failure.html`, await lastPage.content()); }
  throw error;
} finally { await browser.close(); }
