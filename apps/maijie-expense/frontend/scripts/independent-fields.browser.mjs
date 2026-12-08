import assert from 'node:assert/strict';
import { createRequire } from 'node:module';
import { mkdir, writeFile } from 'node:fs/promises';
import { EXPENSE_CATEGORY_DEFINITIONS, INVOICE_TITLES } from '../src/data/expenseSeed.js';

const { chromium } = createRequire(import.meta.url)(process.env.PLAYWRIGHT_MODULE || 'playwright');
const origin = process.env.EXPENSE_TEST_ORIGIN || 'http://127.0.0.1:22005';
assert.ok(/^http:\/\/127\.0\.0\.1:\d+$/.test(origin), 'Use a local preview/build with all APIs mocked');
const artifacts = process.env.EXPENSE_TEST_ARTIFACT_DIR;
if (artifacts) await mkdir(artifacts, { recursive: true });
const session = { sessionId: 'independent-fields-isolated', userId: 'tester', name: '隔离验证员', canUseSystemAdmin: true, canManageApp: true,
  expenseDateRangeVersion: 1, expenseRecipientsVersion: 1, expenseAccountingDepartmentVersion: 3, expenseCashSubjectVersion: 1,
  expenseAttributionVersion: 1, invoiceTaxRulesVersion: 4, expenseMatterGroupsVersion: 1, expenseAccountingSubjectVersion: 2,
  expenseItemFieldEditVersion: 1, expenseOwnershipEditVersion: 1, expenseCategoryEditVersion: 1, expenseCategoryAmountVersion: 1, expenseAccountingAmountsVersion: 1 };
const departments = [{ deptId: 'own', name: '业务部', managerUserIds: ['tester'] }, { deptId: 'other', name: '研发部', managerUserIds: ['other-person'], pinyin: 'yanfabu', pinyinInitials: 'yfb' }];
const employees = [{ userId: 'tester', name: session.name, departments: [departments[0]] }, { userId: 'other-person', name: '研发承担人', departments: [departments[1]] }];
const project = { id: 'p1', name: '配置工程项目', bearers: [{ id: 'tester', name: session.name }, { id: 'other-person', name: '研发承担人' }] };
const makeClaim = () => ({ id: 'bulk-claim', recordId: 991, revision: 1, updatedAt: 'v1', claimNumber: 'FIELDS-TEST',
  company: INVOICE_TITLES[0].name, companyId: String(INVOICE_TITLES[0].id), applicant: session.name, applicantId: session.userId,
  department: '业务部', departmentId: 'own', bearer: session.name, bearerId: session.userId, bearerDepartment: '业务部', bearerDepartmentId: 'own',
  recipients: [{ id: session.userId, name: session.name }], reason: '费用批量设置隔离验证', cashSubject: 'cash',
  expenseStartDate: '2026-11-24', expenseEndDate: '2026-11-24', travelDays: 1, date: '2026-11-24', amount: 246.9,
  currentNode: '财务初审', currentNodeId: 'finance', submissionRound: 1, comments: [], timeline: [], matterGroups: [{ id: 'group-old', name: '原事项', color: 'blue' }, { id: 'group-other', name: '已有事项', color: 'teal' }],
  approvalItemEditSupported: true, approvalItemDeleteSupported: true, approvalItemMatterGroupCreateSupported: true, approvalFinanceEditVersion: 1, expenseAccountingDepartmentVersion: 3,
  expenseItemFieldEditVersion: 1, expenseOwnershipEditVersion: 1, expenseCategoryEditVersion: 1, expenseCategoryAmountVersion: 1, invoiceTaxRulesVersion: 4,
  items: Array.from({ length: 17 }, (_, i) => ({ id: String(i + 1), stableId: 'line-' + (i + 1), category: '办公用品', calculationCategory: '办公用品',
    matterGroupId: 'group-old', description: '原费用说明 ' + (i + 1), date: '2026-11-24', requiresInvoice: false, amount: 123.45, invoiceAmount: 0,
    amountWithoutTax: 123.45, deductibleTax: 0, expenseAttribution: 'department', accountingDepartment: { id: 'own', name: '业务部', managerId: 'tester', managerName: session.name,
      bearers: [{ id: 'tester', name: session.name, amount: 10 }] },
    receiptFiles: [], routeFiles: [], supplementFiles: [{ id: 1000 + i, name: '原附件.png', type: 'image/png' }],
    reviewItemVersion: 'v1-' + i, review: { reviewed: true, version: 1 } })) });
const browser = await chromium.launch({ headless: true, args: ['--no-proxy-server', '--host-resolver-rules=MAP * ~NOTFOUND, EXCLUDE 127.0.0.1'] });
const results = []; let lastPage;
try {
  for (const scenario of [{ width: 1440 }, { width: 1024 }, { width: 1440, unsupported: true }, { width: 390 }]) {
    const { width } = scenario;
    let stored = makeClaim(), mode = 'success';
    // Row 17 reproduces the reported missing-bearer failure. Row 16 has no project.
    stored.items[16].accountingDepartment = null;
    stored.items[15].expenseAttribution = 'project';
    stored.items[15].projectId = ''; stored.items[15].projectBearers = [];
    // Also include a selected retired category and unrelated older financial capability.
    stored.items[16].category = '历史费用分类';
    stored.expenseCategoryAmountVersion = 0; stored.invoiceTaxRulesVersion = 0;
    stored.expenseAccountingDepartmentVersion = 0; stored.approvalFinanceEditVersion = 0;
    const claim = () => ({ ...stored, status: 'finance', canAmend: true, canApprove: true,
      expenseItemFieldEditVersion: scenario.unsupported ? 0 : 1 });
    const writes = [], errors = [], committed = new Map();
    const context = await browser.newContext({ viewport: { width, height: width < 768 ? 844 : 960 }, locale: 'zh-CN', reducedMotion: 'reduce' });
    await context.routeWebSocket('**', socket => socket.send(JSON.stringify({ type: 'connected' })));
    await context.addInitScript(value => sessionStorage.setItem('mj_program_login_session', JSON.stringify(value)), session);
    await context.route('**/api/**', async route => {
      const request = route.request(), path = new URL(request.url()).pathname;
      let data = { ok: true, items: [], data: [], count: 0, total: 0 };
      if (!['GET', 'HEAD'].includes(request.method()) && !path.includes('/session')) {
        assert.match(path, /\/items\/\d+\/amend$/);
        const id = path.match(/items\/(\d+)/)[1];
        const form = await new Response(request.postDataBuffer(), { headers: { 'content-type': request.headers()['content-type'] } }).formData();
        const body = JSON.parse(form.get('payload')); writes.push(body);
        const key = body.editField === 'matterGroup' ? 'matterGroupId' : body.editField;
        assert.deepEqual(Object.keys(body.items[0]), [key]);
        assert.deepEqual([...form.keys()], ['payload', 'attachments']);
        assert.equal(form.get('attachments'), '[]');
        if (mode === 'conflict') return route.fulfill({ status: 409, json: { error: '隔离版本冲突，修改内容已保留' } });
        if (mode === 'fail') return route.fulfill({ status: 503, json: { error: '隔离保存失败，请重试' } });
        if (!committed.has(body.operationKey)) {
          const previous = stored.items.find(row => row.id === id);
          assert.equal(body.revision, stored.revision);
          assert.equal(body.itemVersion, previous.reviewItemVersion);
          assert.equal(body.nodeId, stored.currentNodeId);
          if (body.newMatterGroup) stored.matterGroups.push(body.newMatterGroup);
          stored.items = stored.items.map(row => row.id === id ? { ...row, ...body.items[0],
            reviewItemVersion: 'v' + (stored.revision + 1), review: { reviewed: false, version: 2 } } : row);
          stored.revision++; committed.set(body.operationKey, structuredClone(body));
          if (mode === 'lost') { mode = 'success'; return route.fulfill({ status: 503, json: { error: '隔离响应丢失，请重试' } }); }
        } else assert.deepEqual(body, committed.get(body.operationKey));
        return route.fulfill({ json: { ok: true, item: claim() } });
      }
      if (path.includes('/session')) data = { ok: true, ...session };
      else if (path.endsWith('/directory')) data = { departments, employees, orgRevision: 1 };
      else if (path.endsWith('/expense-categories')) data = { data: EXPENSE_CATEGORY_DEFINITIONS, expenseCategoryCatalogVersion: 1 };
      else if (path.endsWith('/invoice-titles')) data = { data: INVOICE_TITLES };
      else if (path.endsWith('/claims') || path.endsWith('/approvals') || path.endsWith('/claims/991')) data = { items: [claim()], item: claim(), count: 1, page: 1, pages: 1 };
      await route.fulfill({ json: data });
    });
    const page = await context.newPage(); lastPage = page; page.setDefaultTimeout(12000);
    page.on('pageerror', error => { errors.push(error.message); console.error('PAGEERROR', error.message); });
    page.on('dialog', dialog => dialog.accept());
    await page.goto(origin + '/maijie-expense/approvals/');
    await page.getByRole('button', { name: '打开FIELDS-TEST审批详情', exact: true }).click();
    if (width < 768) {
      assert.equal(await page.getByRole('button', { name: /修改第17条费用/ }).count(), 0);
      assert.equal(writes.length, 0);
      results.push({ width, mobileUnchanged: true }); await context.close(); continue;
    }
    async function field(label, index = 17) {
      await page.getByRole('button', { name: `修改第${index}条费用的${label}`, exact: true }).click();
      return page.getByRole('dialog', { name: `修改${label}`, exact: true });
    }
    async function choose(dialog, label, option) {
      await dialog.getByRole('button', { name: label, exact: true }).click();
      await page.getByRole('option', { name: option, exact: true }).click();
    }
    async function save(dialog) {
      await dialog.getByRole('button', { name: '保存此项', exact: true }).click();
      await dialog.waitFor({ state: 'hidden' });
    }
    const initial = structuredClone(stored.items);
    let dialog = await field('财务核算科目');
    await choose(dialog, '财务核算科目', '差旅费-跨区交通费');
    if (scenario.unsupported) {
      await dialog.getByText('单项修改需发布配套后端后保存，当前修改已保留。', { exact: true }).waitFor();
      assert.equal(await dialog.getByRole('button', { name: '保存此项', exact: true }).isDisabled(), true);
      assert.match(await dialog.getByRole('button', { name: '财务核算科目', exact: true }).innerText(), /差旅费-跨区交通费/);
      assert.equal(writes.length, 0);
      if (artifacts) await page.screenshot({ path: `${artifacts}/subject-backend-required.png` });
      results.push({ ...scenario, oldBackendGuard: true, selectionRetained: true });
      await context.close(); continue;
    }
    mode = 'fail';
    await dialog.getByRole('button', { name: '保存此项', exact: true }).click();
    await dialog.getByRole('alert').filter({ hasText: '隔离保存失败' }).waitFor();
    assert.match(await dialog.getByRole('button', { name: '财务核算科目', exact: true }).innerText(), /差旅费-跨区交通费/);
    const failed = writes.at(-1); mode = 'success'; await save(dialog);
    assert.deepEqual(writes.at(-1), failed);
    assert.deepEqual(writes.at(-1).items, [{ accountingSubject: '差旅费-跨区交通费' }]);
    assert.deepEqual(stored.items.slice(0, 16), initial.slice(0, 16));
    const { accountingSubject, reviewItemVersion, review, ...remaining } = stored.items[16];
    const { reviewItemVersion: oldVersion, review: oldReview, ...oldRemaining } = initial[16];
    assert.deepEqual(remaining, oldRemaining);
    dialog = await field('财务核算科目');
    assert.match(await dialog.getByRole('button', { name: '财务核算科目', exact: true }).innerText(), /差旅费-跨区交通费/);
    if (artifacts) await page.screenshot({ path: `${artifacts}/subject-row17-${width}.png` });
    await dialog.getByRole('button', { name: '取消', exact: true }).click();
    // Missing project/other required values cannot block a different field.
    dialog = await field('费用说明', 16);
    await dialog.getByRole('textbox', { name: '费用说明', exact: true }).fill('独立保存说明');
    await save(dialog);
    dialog = await field('费用发生日期', 16);
    await dialog.getByLabel('费用发生日期', { exact: true }).fill('2026-11-25'); await save(dialog);
    dialog = await field('事项分组', 16);
    await choose(dialog, '事项分组', '已有事项'); await save(dialog);
    assert.equal(stored.items[15].projectId, '');
    assert.equal(stored.items[15].amount, initial[15].amount);
    assert.deepEqual(stored.items[15].supplementFiles, initial[15].supplementFiles);
    // Bulk subject edits use the same narrow protocol and survive a lost response.
    const toolbar = page.getByRole('group', { name: '费用明细批量操作', exact: true });
    await toolbar.getByRole('button', { name: '批量操作', exact: true }).click();
    for (const i of [16, 17]) await page.getByRole('checkbox', { name: `选择第${i}条费用`, exact: true }).check();
    await toolbar.getByRole('button', { name: '设置财务核算科目', exact: true }).click();
    dialog = page.getByRole('dialog', { name: '批量设置财务核算科目', exact: true });
    await choose(dialog, '批量财务核算科目', '差旅费-住宿费');
    mode = 'lost'; await dialog.getByRole('button', { name: '确认并保存', exact: true }).click();
    await dialog.getByRole('alert').filter({ hasText: '隔离响应丢失' }).waitFor();
    const lost = writes.at(-1);
    await dialog.getByRole('button', { name: '确认并保存', exact: true }).click(); await dialog.waitFor({ state: 'hidden' });
    assert.equal(writes.filter(body => body.operationKey === lost.operationKey).length, 2);
    assert.deepEqual(stored.items.slice(15).map(row => row.accountingSubject), ['差旅费-住宿费', '差旅费-住宿费']);
    await toolbar.getByRole('button', { name: '结束批量操作', exact: true }).click();
    dialog = await field('财务核算科目');
    await choose(dialog, '财务核算科目', '差旅费-跨区交通费');
    mode = 'conflict'; await dialog.getByRole('button', { name: '保存此项', exact: true }).click();
    await dialog.getByRole('alert').filter({ hasText: '隔离版本冲突' }).waitFor();
    assert.match(await dialog.getByRole('button', { name: '财务核算科目', exact: true }).innerText(), /差旅费-跨区交通费/);
    assert.equal(stored.items[16].accountingSubject, '差旅费-住宿费');
    assert.deepEqual(errors, []);
    results.push({ width, row17WithoutBearer: true, missingProject: true, unrelatedCapabilities: true,
      otherFieldsPreserved: true, independentDescriptionDateGroup: true, failedSelectionRetained: true,
      bulkSubject: true, responseLossRetry: true, conflictSelectionRetained: true });
    await context.close();
  }
  if (artifacts) await writeFile(`${artifacts}/results.json`, JSON.stringify(results, null, 2));
  console.log(JSON.stringify(results, null, 2));
} catch (error) {
  if (artifacts && lastPage && !lastPage.isClosed()) {
    await lastPage.screenshot({ path: `${artifacts}/failure.png` });
    await writeFile(`${artifacts}/failure.html`, await lastPage.content());
  }
  throw error;
} finally { await browser.close(); }
