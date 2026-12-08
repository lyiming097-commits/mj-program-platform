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
  expenseDateRangeVersion: 1, expenseRecipientsVersion: 1, expenseAccountingDepartmentVersion: 3, expenseCashSubjectVersion: 1,
  expenseAttributionVersion: 1, invoiceTaxRulesVersion: 4, expenseMatterGroupsVersion: 1, expenseAccountingSubjectVersion: 2,
  expenseItemFieldEditVersion: 1, expenseOwnershipEditVersion: 1, expenseCategoryEditVersion: 1, expenseCategoryAmountVersion: 1, expenseAccountingAmountsVersion: 1 };
const departments = [{ deptId: 'own', name: '业务部', managerUserIds: ['tester'] }, { deptId: 'other', name: '研发部', managerUserIds: ['other-person'], pinyin: 'yanfabu', pinyinInitials: 'yfb' }];
const employees = [{ userId: 'tester', name: session.name, departments: [departments[0]] }, { userId: 'other-person', name: '研发承担人', departments: [departments[1]] }];
const project = { id: 'p1', name: '配置工程项目', bearers: [{ id: 'tester', name: session.name }, { id: 'other-person', name: '研发承担人' }] };
const makeClaim = () => ({ id: 'bulk-claim', recordId: 991, revision: 1, updatedAt: 'v1', claimNumber: 'BULK-TEST',
  company: INVOICE_TITLES[0].name, companyId: String(INVOICE_TITLES[0].id), applicant: session.name, applicantId: session.userId,
  department: '业务部', departmentId: 'own', bearer: session.name, bearerId: session.userId, bearerDepartment: '业务部', bearerDepartmentId: 'own',
  recipients: [{ id: session.userId, name: session.name }], reason: '费用批量设置隔离验证', cashSubject: 'cash',
  expenseStartDate: '2026-11-24', expenseEndDate: '2026-11-24', travelDays: 1, date: '2026-11-24', amount: 220,
  currentNode: '财务初审', currentNodeId: 'finance', submissionRound: 1, comments: [], timeline: [], matterGroups: [{ id: 'group-old', name: '原事项', color: 'blue' }, { id: 'group-other', name: '已有事项', color: 'teal' }],
  approvalItemEditSupported: true, approvalItemDeleteSupported: true, approvalItemMatterGroupCreateSupported: true, approvalFinanceEditVersion: 1, expenseAccountingDepartmentVersion: 3,
  expenseItemFieldEditVersion: 1, expenseOwnershipEditVersion: 1, expenseCategoryEditVersion: 1, expenseCategoryAmountVersion: 1, invoiceTaxRulesVersion: 4,
  items: Array.from({ length: 22 }, (_, i) => ({ id: String(i + 1), stableId: 'line-' + (i + 1), category: '办公用品', calculationCategory: '办公用品',
    matterGroupId: 'group-old', description: '原费用说明 ' + (i + 1), date: '2026-11-24', requiresInvoice: false, amount: 10, invoiceAmount: 0,
    amountWithoutTax: 10, deductibleTax: 0, expenseAttribution: 'department', accountingDepartment: { id: 'own', name: '业务部', managerId: 'tester', managerName: session.name,
      bearers: [{ id: 'tester', name: session.name, amount: 10 }] },
    receiptFiles: [], routeFiles: [], supplementFiles: [{ id: 1000 + i, name: '原附件.png', type: 'image/png' }],
    reviewItemVersion: 'v1-' + i, review: { reviewed: true, version: 1 } })) });
const browser = await chromium.launch({ headless: true, args: ['--no-proxy-server', '--host-resolver-rules=MAP * ~NOTFOUND, EXCLUDE 127.0.0.1'] });
const results = []; let lastPage;
try {
  for (const width of [1440, 1024, 390]) {
    let stored = makeClaim(), approval = false, readonly = false, failId = '', failStatus = 503, loseResponse = false, hold = false, release;
    const writes = [], committed = new Map(), errors = [];
    const claim = () => ({ ...stored, status: approval ? 'finance' : 'draft', canEdit: !approval, canApprove: approval && !readonly, canAmend: approval && !readonly });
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
                previous.accountingDepartment = null; previous.projectId = ''; previous.projectName = ''; previous.projectBearers = [];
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
      await page.getByRole('button', { name: approval ? '打开BULK-TEST审批详情' : '打开BULK-TEST详情', exact: true }).click();
    }
    const toolbar = page.getByRole('group', { name: '费用明细批量操作', exact: true });
    async function choose(field, option) {
      await toolbar.getByRole('button', { name: '设置' + field, exact: true }).click();
      const modal = page.getByRole('dialog', { name: '批量设置' + field, exact: true });
      assert.equal(await modal.getByRole('button', { name: approval ? '确认并保存' : '应用到所选费用', exact: true }).isDisabled(), true);
      await modal.getByRole(field === '费用归属' ? 'combobox' : 'button', { name: field === '费用归属' ? '批量费用归属' : '批量' + field, exact: true }).click();
      await page.getByRole('option', { name: field === '费用类型' ? new RegExp('^' + option) : option, exact: field !== '费用类型' }).click();
      return modal;
    }
    async function confirm(modal) {
      await modal.getByRole('button', { name: approval ? '确认并保存' : '应用到所选费用', exact: true }).click();
      await modal.waitFor({ state: 'hidden' });
    }
    await open();
    if (width < 768) {
      assert.equal(await toolbar.count(), 0);
      approval = true; await open(); assert.equal(await toolbar.count(), 0);
      results.push({ width, mobileUnchanged: true }); await context.close(); continue;
    }
    await toolbar.getByRole('button', { name: '批量操作', exact: true }).click();
    assert.deepEqual(await toolbar.getByRole('button').allTextContents(), ['结束批量操作', '设置事项分组', '设置费用类型', '设置财务核算科目', '设置费用归属', '删除']);
    assert.equal(await toolbar.getByRole('button', { name: '设置费用类型', exact: true }).isDisabled(), true);
    await page.getByRole('checkbox', { name: '选择第1条费用', exact: true }).check();
    assert.equal(await page.getByRole('checkbox', { name: '选择本页费用', exact: true }).evaluate(el => el.indeterminate), true);
    await page.getByRole('navigation', { name: '申请费用明细分页' }).getByRole('button', { name: '下一页', exact: true }).click();
    await page.getByRole('checkbox', { name: '选择第21条费用', exact: true }).check();
    await toolbar.getByText('已选 2 条', { exact: false }).waitFor();
    // Selecting and clearing this page retains the first page's selected line.
    const all = page.getByRole('checkbox', { name: '选择本页费用', exact: true });
    await all.check(); await all.uncheck();
    assert.equal(await page.getByRole('checkbox', { name: '选择第21条费用', exact: true }).isChecked(), false);
    await page.getByRole('checkbox', { name: '选择第21条费用', exact: true }).check();
    let modal = await choose('事项分组', '已有事项');
    if (artifacts) await page.screenshot({ path: `${artifacts}/application-matter-group-${width}.png` });
    await confirm(modal);
    modal = await choose('事项分组', '未分组'); await confirm(modal);
    modal = await choose('事项分组', '新建分组');
    let create = page.getByRole('dialog', { name: '创建事项分组', exact: true });
    await create.getByRole('textbox', { name: '事项名称', exact: true }).fill('申报批量事项');
    await create.getByRole('button', { name: '创建事项', exact: true }).click();
    await confirm(modal);
    modal = await choose('费用类型', '住宿');
    await modal.getByRole('button', { name: '不保存', exact: true }).click();
    await modal.waitFor({ state: 'hidden' });
    assert.equal(writes.length, 0, 'Cancelling a batch selection never writes');
    modal = await choose('费用类型', '住宿');
    assert.equal(await page.evaluate(() => !window.dispatchEvent(new Event('beforeunload', { cancelable: true }))), true);
    await modal.getByRole('button', { name: '关闭费用类型编辑', exact: true }).click();
    await page.getByRole('button', { name: '继续编辑', exact: true }).click();
    assert.match(await modal.getByRole('button', { name: '批量费用类型', exact: true }).textContent(), /住宿/);
    await confirm(modal);
    modal = await choose('财务核算科目', '差旅费-住宿费'); await confirm(modal);
    modal = await choose('费用归属', '部门费用');
    assert.equal(await modal.getByRole('combobox', { name: '选择费用承担人', exact: true }).count(), 0);
    assert.equal(await modal.getByRole('button', { name: '应用到所选费用', exact: true }).isDisabled(), false);
    await confirm(modal);
    if (artifacts) await page.screenshot({ path: `${artifacts}/application-bulk-${width}.png` });
    const savedResponse = page.waitForResponse(response => response.url().endsWith('/claims/save'));
    await page.getByRole('button', { name: '保存草稿', exact: true }).click();
    await savedResponse;
    await toolbar.getByRole('button', { name: '结束批量操作', exact: true }).waitFor();
    await page.waitForFunction(() => !document.querySelector('.expense-application-actions button:last-child')?.disabled);
    const saved = writes.find(entry => entry.path.endsWith('/claims/save')).body;
    for (const id of ['1', '21']) {
      const item = saved.items.find(item => item.id === id);
      assert.equal(saved.matterGroups.find(group => group.id === item.matterGroupId)?.name, '申报批量事项');
      assert.equal(item.category, '住宿'); assert.equal(item.accountingSubject, '差旅费-住宿费'); assert.equal(item.accountingDepartment.id, 'own');
      assert.deepEqual(item.accountingDepartment.bearers.map(person => person.id), ['tester']);
      assert.equal(item.amount, 10); assert.equal(item.invoiceAmount, 0); assert.equal(item.supplementFiles[0].id, 1000 + Number(id) - 1);
    }
    assert.equal(saved.items[1].matterGroupId, 'group-old');
    assert.equal(saved.items[1].category, '办公用品');
    assert.equal(saved.items[1].accountingDepartment.id, 'own');
    await toolbar.getByRole('button', { name: '删除', exact: true }).click();
    let deletion = page.getByRole('alertdialog', { name: '删除所选费用？', exact: true });
    let previousWrites = writes.length;
    await deletion.getByRole('button', { name: '取消', exact: true }).click();
    assert.equal(writes.length, previousWrites);
    await toolbar.getByRole('button', { name: '删除', exact: true }).click();
    await deletion.getByRole('button', { name: '确认删除', exact: true }).click();
    let saveResponse = page.waitForResponse(response => response.url().endsWith('/claims/save'));
    await page.getByRole('button', { name: '保存草稿', exact: true }).click(); await saveResponse;
    assert.equal(stored.items.length, 20); assert.equal(stored.amount, 200);
    assert.equal(stored.items.some(item => ['1', '21'].includes(item.id)), false);
    approval = true; stored = makeClaim(); await open();
    await toolbar.getByRole('button', { name: '批量操作', exact: true }).click();
    await page.getByRole('checkbox', { name: '选择第1条费用', exact: true }).check();
    await page.getByRole('checkbox', { name: '选择第2条费用', exact: true }).check();
    modal = await choose('费用类型', '住宿');
    failId = '2'; hold = true;
    await modal.getByRole('button', { name: '确认并保存', exact: true }).click();
    while (!release) await page.waitForTimeout(20);
    await page.keyboard.press('Escape'); assert.equal(await modal.isVisible(), true);
    assert.equal(await modal.getByRole('button', { name: '批量费用类型', exact: true }).isDisabled(), true);
    hold = false; release();
    await modal.getByRole('alert').filter({ hasText: /已保存 1 条，仍有 1 条未保存/ }).waitFor();
    assert.equal(stored.items[0].category, '住宿'); assert.equal(stored.items[1].category, '办公用品');
    failId = ''; const firstFailed = writes.at(-1).body;
    await confirm(modal); assert.deepEqual(writes.at(-1).body, firstFailed);
    assert.equal(stored.items[1].category, '住宿'); assert.equal(stored.items[2].category, '办公用品');
    // A lost successful response retries the same key without repeating already acknowledged lines.
    modal = await choose('财务核算科目', '差旅费-住宿费'); loseResponse = true;
    await modal.getByRole('button', { name: '确认并保存', exact: true }).click();
    await modal.getByRole('alert').filter({ hasText: '隔离响应丢失' }).waitFor();
    const lost = writes.at(-1).body; await confirm(modal);
    const retry = writes.findLast(entry => entry.body.operationKey === lost.operationKey);
    assert.deepEqual(retry.body, lost);
    modal = await choose('费用归属', '项目费用');
    assert.equal(await modal.getByRole('combobox', { name: '批量工程项目', exact: true }).count(), 0);
    if (artifacts) await page.screenshot({ path: `${artifacts}/approval-bulk-dialog-${width}.png` });
    await confirm(modal);
    for (const item of stored.items.slice(0, 2)) {
      assert.equal(item.expenseAttribution, 'project'); assert.equal(item.projectId, ''); assert.deepEqual(item.projectBearers, []);
      assert.equal(item.amount, 10); assert.equal(item.supplementFiles.length, 1); assert.equal(item.review.reviewed, false);
    }
    assert.equal(stored.items[2].expenseAttribution, 'department');
    // Complete each project through its own field before other full-row changes.
    await toolbar.getByRole('button', { name: '结束批量操作', exact: true }).click();
    for (const index of [1, 2]) {
      await page.getByRole('button', { name: `修改第${index}条费用的工程项目`, exact: true }).click();
      const field = page.getByRole('dialog', { name: '修改工程项目', exact: true });
      await field.getByRole('combobox', { name: '工程项目', exact: true }).click();
      await page.getByRole('option', { name: /配置工程项目/ }).click();
      await field.getByRole('button', { name: '保存此项', exact: true }).click();
      await field.waitFor({ state: 'hidden' });
    }
    await toolbar.getByRole('button', { name: '批量操作', exact: true }).click();
    await page.getByRole('checkbox', { name: '选择第1条费用', exact: true }).check();
    await page.getByRole('checkbox', { name: '选择第2条费用', exact: true }).check();
    modal = await choose('事项分组', '已有事项'); await confirm(modal);
    assert.equal(stored.items[0].matterGroupId, 'group-other');
    modal = await choose('事项分组', '未分组'); await confirm(modal);
    assert.equal(stored.items[1].matterGroupId, '');
    modal = await choose('事项分组', '新建分组');
    create = page.getByRole('dialog', { name: '创建事项分组', exact: true });
    await create.getByRole('textbox', { name: '事项名称', exact: true }).fill('审核批量事项');
    await create.getByRole('button', { name: '创建事项', exact: true }).click();
    await confirm(modal);
    assert.equal(stored.matterGroups.filter(group => group.name === '审核批量事项').length, 1);
    assert.equal(stored.items[0].matterGroupId, stored.items[1].matterGroupId);
    assert.equal(stored.items[2].matterGroupId, 'group-old');
    await page.reload(); await page.getByRole('button', { name: '打开BULK-TEST审批详情', exact: true }).click();
    await page.getByRole('navigation', { name: '单据费用明细分页', exact: true }).getByRole('button', { name: '下一页', exact: true }).click();
    await page.getByRole('cell', { name: '业务部 · 隔离验证员、研发部 · 研发承担人', exact: true }).first().waitFor();
    await toolbar.getByRole('button', { name: '批量操作', exact: true }).click();
    await page.getByRole('checkbox', { name: '选择第1条费用', exact: true }).check();
    await page.getByRole('checkbox', { name: '选择第2条费用', exact: true }).check();
    await toolbar.getByRole('button', { name: '删除', exact: true }).click();
    previousWrites = writes.length;
    await deletion.getByRole('button', { name: '取消', exact: true }).click();
    assert.equal(writes.length, previousWrites);
    await toolbar.getByRole('button', { name: '删除', exact: true }).click();
    failId = '2'; hold = true; release = null;
    if (artifacts) await page.screenshot({ path: `${artifacts}/approval-delete-confirm-${width}.png` });
    await deletion.getByRole('button', { name: '确认删除', exact: true }).click();
    while (!release) await page.waitForTimeout(20);
    await page.keyboard.press('Escape'); assert.equal(await deletion.isVisible(), true);
    hold = false; release();
    await deletion.getByRole('alert').filter({ hasText: /已确认删除 1 条，另有 1 条待确认/ }).waitFor();
    assert.equal(stored.items.length, 21); assert.equal(stored.items[0].id, '2');
    const failedDeletion = writes.at(-1).body;
    failId = ''; loseResponse = true;
    await deletion.getByRole('button', { name: '确认删除', exact: true }).click();
    await deletion.getByRole('alert').filter({ hasText: '隔离响应丢失' }).waitFor();
    assert.equal(stored.items.length, 20); assert.deepEqual(writes.at(-1).body, failedDeletion);
    await deletion.getByRole('button', { name: '确认删除', exact: true }).click();
    await deletion.waitFor({ state: 'hidden' });
    assert.deepEqual(writes.at(-1).body, failedDeletion);
    assert.equal(writes.filter(entry => entry.path.endsWith('/items/1/delete')).length, 1);
    assert.equal(stored.amount, 200); assert.equal(stored.items[0].review.reviewed, true);
    if (artifacts) await page.screenshot({ path: `${artifacts}/approval-after-delete-${width}.png` });
    readonly = true; await open(); assert.equal(await toolbar.count(), 0);
    readonly = false; stored.approvalItemDeleteSupported = false; await open();
    await toolbar.getByRole('button', { name: '批量操作', exact: true }).click();
    await page.getByRole('checkbox', { name: '选择第1条费用', exact: true }).check();
    await toolbar.getByRole('button', { name: '删除', exact: true }).click();
    previousWrites = writes.length;
    await deletion.getByRole('button', { name: '确认删除', exact: true }).click();
    await deletion.getByRole('alert').filter({ hasText: /尚未启用/ }).waitFor();
    assert.equal(writes.length, previousWrites);
    await deletion.getByRole('button', { name: '取消', exact: true }).click();
    stored.approvalItemDeleteSupported = true; await open();
    await toolbar.getByRole('button', { name: '批量操作', exact: true }).click();
    await page.getByRole('checkbox', { name: '选择本页费用', exact: true }).check();
    await toolbar.getByRole('button', { name: '删除', exact: true }).click();
    await deletion.getByRole('button', { name: '确认删除', exact: true }).click();
    await deletion.getByRole('alert').filter({ hasText: /至少需要保留一条/ }).waitFor();
    assert.equal(writes.length, previousWrites);
    await deletion.getByRole('button', { name: '取消', exact: true }).click();
    await open();
    await toolbar.getByRole('button', { name: '批量操作', exact: true }).click();
    await page.getByRole('checkbox', { name: '选择第1条费用', exact: true }).check();
    await toolbar.getByRole('button', { name: '删除', exact: true }).click();
    failId = '3'; failStatus = 409;
    await deletion.getByRole('button', { name: '确认删除', exact: true }).click();
    await deletion.getByRole('alert').filter({ hasText: /隔离版本冲突/ }).waitFor();
    previousWrites = writes.length;
    await deletion.getByRole('button', { name: '确认删除', exact: true }).click();
    await deletion.getByRole('alert').filter({ hasText: /单据或编辑权限已变化/ }).waitFor();
    assert.equal(writes.length, previousWrites, 'A conflict blocks further deletion requests');
    assert.equal(stored.items.length, 20);
    await deletion.getByRole('button', { name: '取消', exact: true }).click();
    assert.deepEqual(errors, []);
    assert.ok(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth + 1));
    results.push({ width, crossPage: true, applicationSave: true, approvalPartialRetry: true, responseLossRetry: true, readonly: true, matterGroups: true, batchDeletion: true, deletionResponseLossRetry: true, deletionLastItemGuard: true, deletionConflictGuard: true });
    await context.close();
  }
  console.log(JSON.stringify({ ok: true, scenarios: results }, null, 2));
} catch (error) {
  if (lastPage && artifacts) { await lastPage.screenshot({ path: `${artifacts}/failure.png` }); await writeFile(`${artifacts}/failure.html`, await lastPage.content()); }
  throw error;
} finally { await browser.close(); }
