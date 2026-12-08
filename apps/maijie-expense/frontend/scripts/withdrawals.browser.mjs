import assert from 'node:assert/strict';
import { createRequire } from 'node:module';
import { mkdir } from 'node:fs/promises';
import { EXPENSE_CATEGORY_DEFINITIONS, INVOICE_TITLES } from '../src/data/expenseSeed.js';

const { chromium } = createRequire(import.meta.url)(process.env.PLAYWRIGHT_MODULE || 'playwright');
const origin = process.env.EXPENSE_TEST_ORIGIN || 'http://127.0.0.1:22871';
const artifacts = process.env.EXPENSE_TEST_ARTIFACT_DIR;
if (artifacts) await mkdir(artifacts, { recursive: true });
const session = { sessionId: 'withdraw-test', userId: 'reviewer', name: '隔离审核员', canUseSystemAdmin: true, canManageApp: true };
const company = INVOICE_TITLES[0];
const department = { deptId: 'product', name: '产品部', managerUserIds: ['reviewer'] };
const employees = [{ userId: 'applicant', name: '申请人', departments: [department] }, { userId: 'reviewer', name: '隔离审核员', departments: [department] }];
const target = { key: 'approval:10', name: '部门审批', nodeId: 'department', type: 'approval', workflowIndex: 1 };
const base = { id: 'withdraw-test', recordId: 992, revision: 3, claimNumber: 'WITHDRAW-TEST', company: company.name, companyId: String(company.id),
  applicant: '申请人', applicantId: 'applicant', department: '产品部', departmentId: 'product', bearer: '隔离审核员', bearerDepartment: '产品部',
  recipients: [{ id: 'applicant', name: '申请人' }], expenseStartDate: '2026-11-16', expenseEndDate: '2026-11-18', travelDays: 3,
  reason: '撤回流程验证', note: '原始备注', date: '2026-11-18', amount: 10, status: 'finance', currentNode: '财务初审', currentNodeId: 'finance',
  submissionRound: 1, canApprove: false, canWithdraw: true, withdrawTargets: [target], withdrawalVersion: 1,
  comments: [{ role: '部门审批', author: '隔离审核员', time: '2026-11-20T06:00:00Z', type: '通过', action: 'approve', text: '通过', submissionRound: 1 }],
  timeline: [{ id: 'apply', label: '报销申请', type: 'start', owner: '申请人', state: 'done' },
    { id: 'department', label: '部门审批', type: 'approval', owner: '隔离审核员', state: 'done' },
    { id: 'finance', label: '财务初审', type: 'approval', owner: '财务', state: 'current' }], matterGroups: [], approvalBasicEditVersion: 1,
  approvalItemEditSupported: true, approvalFinanceEditVersion: 1, expenseAccountingDepartmentVersion: 1,
  itemReviewSupported: true, itemReviewBatchSupported: true,
  items: [{ id: '1', stableId: 'item-1', category: '其他', requiresInvoice: false, description: '隔离费用', date: '2026-11-18',
    amount: 10, invoiceAmount: 0, deductibleTax: 0, cashSubject: 'cash', receiptFiles: [], supplementFiles: [], routeFiles: [],
    reviewItemVersion: 'v1', review: { reviewed: true, version: 1 } }] };
const errors = [];
const browser = await chromium.launch({ headless: true, executablePath: process.env.CHROMIUM_PATH,
  args: ['--no-proxy-server', '--host-resolver-rules=MAP * ~NOTFOUND, EXCLUDE 127.0.0.1'] });
let lastPage;
try {
  for (const scenario of [{ width: 1440 }, { width: 1024 }, { width: 390 }, { width: 1440, applicant: true }]) {
    const { width, applicant = false } = scenario;
    let stored = structuredClone(base), fail = true, held, holdNext = false;
    if (applicant) stored.withdrawTargets = [{ key: 'applicant', name: '申请人（草稿）', nodeId: 'apply', type: 'start', workflowIndex: 0 }];
    const writes = [];
    const context = await browser.newContext({ viewport: { width, height: width === 390 ? 844 : 960 }, locale: 'zh-CN' });
    await context.addInitScript(value => sessionStorage.setItem('mj_program_login_session', JSON.stringify(value)), session);
    await context.route('**/api/**', async route => {
      const req = route.request(), path = new URL(req.url()).pathname;
      let data = { ok: true, items: [], data: [], count: 0 };
      if (!['GET', 'HEAD'].includes(req.method()) && !path.includes('/session')) {
        assert.equal(path, '/api/maijie-expense/claims/992/withdraw', 'only mocked withdrawal may write');
        const body = req.postDataJSON(); writes.push(body);
        if (holdNext) { await new Promise(resolve => { held = resolve; }); holdNext = false; }
        if (fail) return route.fulfill({ status: 500, json: { error: '模拟撤回失败，理由已保留' } });
        assert.equal(body.revision, stored.revision); assert.equal(body.nodeId, stored.currentNodeId); assert.equal(body.submissionRound, 1);
        assert.equal(body.targetKey, stored.withdrawTargets[0].key); assert.equal(body.note, '核对费用后重新审核');
        stored = { ...stored, revision: stored.revision + 1, status: applicant ? 'draft' : 'approving', currentNode: applicant ? '等待申请人提交' : '部门审批',
          currentNodeId: applicant ? 'apply' : 'department', canWithdraw: false, withdrawTargets: [], canApprove: !applicant, canAmend: !applicant,
          timeline: stored.timeline.map(node => ({ ...node, state: node.id === 'department' ? 'current' : node.id === 'finance' ? 'waiting' : 'done' })),
          comments: [...stored.comments, { role: '部门审批', nodeId: 'department', author: '隔离审核员', time: '2026-11-20T06:30:00Z', type: '撤回', action: 'withdraw',
            text: body.note, submissionRound: 1, returnTarget: applicant ? { name: '申请人（草稿）', type: 'start' } : target }],
          items: stored.items.map(row => ({ ...row, review: { reviewed: false, version: 0 } })) };
        return route.fulfill({ json: { ok: true, item: stored } });
      }
      if (path.includes('/session')) data = { ok: true, ...session };
      else if (path.endsWith('/directory')) data = { ok: true, departments: [department], employees, orgRevision: 1 };
      else if (path.endsWith('/expense-categories')) data = { ok: true, data: EXPENSE_CATEGORY_DEFINITIONS };
      else if (path.endsWith('/invoice-titles')) data = { ok: true, data: INVOICE_TITLES };
      else if (path.endsWith('/claims') && new URL(req.url()).searchParams.get('status') === 'returned') data = { ok: true, items: [], count: 0 };
      else if (path.endsWith('/approvals') || path.endsWith('/claims')) data = { ok: true, items: [stored], count: 1 };
      else if (path.endsWith('/claims/992')) data = { ok: true, item: stored };
      await route.fulfill({ json: data });
    });
    const page = await context.newPage(); lastPage = page; page.setDefaultTimeout(12000);
    page.on('pageerror', error => errors.push(error.message));
    const open = async () => {
      await page.goto(origin + `/maijie-expense/${applicant ? 'documents' : 'approvals'}/`);
      if (!applicant) {
        const table = page.getByRole('table', { name: '审批任务', exact: true });
        await table.getByRole('button', { name: '打开WITHDRAW-TEST审批详情', exact: true }).waitFor();
        const headings = await table.locator('thead tr').first().locator('th').allTextContents();
        assert.deepEqual(headings, width < 768
          ? ['报销单', '当前节点', '申报人', '金额', '核对摘要', '处理时间', '审核状态']
          : ['报销单', '申报人', '金额', '核对摘要', '处理时间', '审核状态']);
        assert.equal(await page.getByRole('button', { name: '筛选节点', exact: true }).count(), width < 768 ? 1 : 0);
        assert.match(await table.locator('tbody tr').first().locator('td').last().innerText(), /财务初审|财务复审|部门审批/);
        const scroll = page.getByRole('region', { name: '横向滚动审批任务', exact: true });
        await scroll.evaluate(el => { el.scrollLeft = el.scrollWidth; el.dispatchEvent(new Event('scroll')); });
        await page.waitForFunction(() => {
          const viewport = document.querySelector('.expense-table-scroll');
          return viewport.scrollLeft >= viewport.scrollWidth - viewport.clientWidth - 1;
        });
        assert.equal(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth), true);
        if (artifacts) await page.screenshot({ path: `${artifacts}/approval-list-${width}.png`, animations: 'disabled' });
        await scroll.evaluate(el => { el.scrollLeft = 0; el.dispatchEvent(new Event('scroll')); });
      }
      await page.getByRole('button', { name: applicant ? '打开WITHDRAW-TEST详情' : '打开WITHDRAW-TEST审批详情', exact: true }).click();
      await page.getByRole('button', { name: '撤回单据', exact: true }).waitFor();
    };
    await open();
    const button = page.getByRole('button', { name: '撤回单据', exact: true });
    if (width >= 768) {
      await page.getByText('已提交内容为只读，如需修改，请先撤回。', { exact: true }).waitFor();
      assert.equal(await page.getByRole('form', { name: '编辑报销基本信息', exact: true }).count(), 0);
      assert.equal(await page.getByRole('textbox', { name: '第1条费用的费用说明', exact: true }).count(), 0);
    }
    if (width !== 390 && !applicant) await page.getByRole('button', { name: '撤回到此节点', exact: true }).click();
    else await button.click();
    const dialog = page.getByRole('dialog', { name: '撤回单据', exact: true }); await dialog.waitFor();
    const reason = dialog.getByRole('textbox', { name: /撤回理由/ });
    assert.equal(await reason.evaluate(el => el === document.activeElement), true);
    await dialog.getByRole('button', { name: '确认撤回', exact: true }).focus();
    await page.keyboard.press('Tab');
    assert.equal(await dialog.getByRole('button', { name: '关闭撤回窗口', exact: true }).evaluate(el => el === document.activeElement), true);
    await page.keyboard.press('Shift+Tab');
    assert.equal(await dialog.getByRole('button', { name: '确认撤回', exact: true }).evaluate(el => el === document.activeElement), true);
    await dialog.getByRole('button', { name: '确认撤回', exact: true }).click();
    await dialog.getByRole('alert').filter({ hasText: '请填写撤回理由' }).waitFor();
    assert.equal(writes.length, 0);
    await reason.fill('先核对');
    assert.equal(await page.evaluate(() => !window.dispatchEvent(new Event('beforeunload', { cancelable: true }))), true);
    await page.keyboard.press('Escape');
    const discard = page.getByRole('dialog', { name: '放弃撤回', exact: true }); await discard.waitFor();
    await discard.getByRole('button', { name: '继续填写', exact: true }).click();
    assert.equal(await reason.inputValue(), '先核对');
    await page.mouse.click(5, 5);
    await discard.waitFor();
    await discard.getByRole('button', { name: '放弃撤回', exact: true }).click();
    await dialog.waitFor({ state: 'detached' });
    assert.equal(await page.evaluate(() => document.activeElement?.textContent?.includes('撤回')), true, 'focus returns to trigger');
    await button.click(); await dialog.waitFor();
    await reason.fill('核对费用后重新审核');
    await dialog.getByRole('button', { name: '确认撤回', exact: true }).click();
    await dialog.getByRole('alert').filter({ hasText: '模拟撤回失败' }).waitFor();
    assert.equal(await reason.inputValue(), '核对费用后重新审核');
    const key = writes[0].operationKey;
    assert.ok(key);
    if (artifacts) await page.screenshot({ path: `${artifacts}/withdraw-${applicant ? 'applicant' : 'reviewer'}-${width}.png`, animations: 'disabled' });
    fail = false; holdNext = true;
    await dialog.getByRole('button', { name: '确认撤回', exact: true }).click();
    await dialog.getByRole('button', { name: '撤回中…', exact: true }).waitFor();
    await page.waitForFunction(() => document.querySelector('.expense-withdraw-dialog textarea')?.disabled);
    assert.equal(await dialog.getByRole('button', { name: '关闭撤回窗口', exact: true }).isDisabled(), true);
    await page.keyboard.press('Escape'); assert.equal(await dialog.isVisible(), true);
    assert.equal(writes[1].operationKey, key);
    held(); await dialog.waitFor({ state: 'detached' });
    assert.equal(writes.length, 2); await button.waitFor({ state: 'detached' });
    if (!applicant) {
      if (width >= 768) await page.getByRole('button', { name: '修改备注说明', exact: true }).waitFor();
      assert.match(await page.locator('.expense-detail-drawer').innerText(), /核对费用后重新审核/);
      assert.match(await page.locator('.expense-detail-drawer').innerText(), /撤回至：部门审批/);
      assert.equal(stored.items[0].review.reviewed, false);
      await page.getByRole('button', { name: '关闭详情', exact: true }).click();
      // The backend only exposes the latest effective approval; earlier nodes
      // disappear from both the inline actions and the withdrawal dialog.
      stored = { ...structuredClone(base), canApprove: true, canAmend: true,
        currentNode: '财务复审', currentNodeId: 'finance-review',
        timeline: [...base.timeline.map(node => ({ ...node, state: 'done' })),
          { id: 'finance-review', label: '财务复审', type: 'approval', owner: '复审人员', state: 'current' }],
        withdrawTargets: [{ ...target, key: 'approval:11', name: '财务初审', nodeId: 'finance', workflowIndex: 2 }] };
      await open();
      assert.equal(await page.locator('[data-node-id="department"]').getByRole('button', { name: '撤回到此节点', exact: true }).count(), 0);
      await button.click();
      await dialog.getByText('撤回至：财务初审', { exact: true }).waitFor();
      assert.equal(await dialog.getByRole('option', { name: '部门审批', exact: true }).count(), 0);
      assert.equal(await dialog.getByRole('button', { name: '撤回至', exact: true }).count(), 0);
      await dialog.getByRole('button', { name: '取消', exact: true }).click();
      // Unsaved edits disable withdrawal; desktop editor remains isolated from mobile.
      if (width !== 390) {
        await page.getByRole('button', { name: '修改备注说明', exact: true }).click();
        const field = page.getByRole('dialog', { name: '修改备注说明', exact: true });
        await field.getByLabel('备注说明', { exact: true }).fill('未保存修改');
        const hiddenWithdraw = page.locator('.expense-detail-drawer button').filter({ hasText: /^撤回单据$/ });
        assert.equal(await hiddenWithdraw.isDisabled(), true);
        assert.equal(await page.locator('.expense-detail-drawer').getAttribute('inert'), '');
        await field.getByRole('button', { name: '不保存', exact: true }).click();
        await field.waitFor({ state: 'detached' });
        await page.getByRole('button', { name: '修改第1条费用的费用说明', exact: true }).click();
        const expenseField = page.getByRole('dialog', { name: '修改费用说明', exact: true });
        await expenseField.getByRole('textbox', { name: '费用说明', exact: true }).fill('未保存费用');
        assert.equal(await hiddenWithdraw.isDisabled(), true);
        await expenseField.getByRole('button', { name: '不保存', exact: true }).click();
        await expenseField.waitFor({ state: 'detached' });
        assert.equal(await button.isDisabled(), false);
      }
      await page.getByRole('button', { name: '关闭详情', exact: true }).click();
      if (width >= 768) {
        for (const permission of [{ canAmend: false }, { alreadyHandledByMe: true }, {}]) {
          stored = { ...structuredClone(base), canApprove: true, ...permission };
          await open();
          await page.getByText('已提交内容为只读，如需修改，请先撤回。', { exact: true }).waitFor();
          assert.equal(await page.getByRole('form', { name: '编辑报销基本信息', exact: true }).count(), 0);
          assert.equal(await page.getByRole('button', { name: '修改备注说明', exact: true }).count(), 0);
          assert.equal(await page.getByRole('button', { name: '修改第1条费用的费用说明', exact: true }).count(), 0);
          assert.equal(await page.getByRole('textbox', { name: '第1条费用的费用说明', exact: true }).count(), 0);
          await page.getByRole('button', { name: '查看第1条费用详情', exact: true }).click();
          assert.equal(await page.getByRole('textbox', { name: '费用说明', exact: true }).count(), 0);
          await page.getByRole('button', { name: '关闭费用明细详情', exact: true }).click();
          if (artifacts) await page.screenshot({ path: `${artifacts}/submitted-readonly-${width}.png`, animations: 'disabled' });
          await page.getByRole('button', { name: '关闭详情', exact: true }).click();
        }
      }
      stored = { ...structuredClone(base), withdrawalVersion: 0 };
      await open(); await button.click(); await dialog.waitFor();
      assert.equal(await dialog.getByRole('button', { name: '确认撤回', exact: true }).isDisabled(), true);
      assert.match(await dialog.innerText(), /配套后端发布后可使用/);
      await dialog.getByRole('button', { name: '取消', exact: true }).click();
      await page.getByRole('button', { name: '关闭详情', exact: true }).click();
      for (const status of ['completed', 'paid', 'finance']) {
        stored = { ...structuredClone(base), status, canWithdraw: false, withdrawTargets: [],
          currentNode: '财务复审', currentNodeId: 'finance-review',
          timeline: [...base.timeline.map(node => ({ ...node, state: 'done' })),
            { id: 'finance-review', label: '财务复审', type: 'approval', owner: '复审人员', state: 'current' }] };
        await page.goto(origin + '/maijie-expense/approvals/');
        await page.getByRole('button', { name: '打开WITHDRAW-TEST审批详情', exact: true }).click();
        await page.getByRole('heading', { name: width < 768 ? '报销基本信息' : '报销基础信息', exact: true }).waitFor();
        assert.equal(await button.count(), 0);
        assert.equal(await page.getByRole('button', { name: '撤回到此节点', exact: true }).count(), 0);
        if (status === 'finance' && artifacts) await page.screenshot({ path: `${artifacts}/downstream-approved-${width}.png`, animations: 'disabled' });
      }
    }
    await context.close();
  }
  assert.deepEqual(errors, []);
  console.log('Withdrawal browser passed: downstream approval blocks prior targets and entry points, latest approval remains selectable; applicant/reviewer, 1440/1024/390, reason/target, audit, failure retry, busy/dirty/keyboard/backdrop guards, authorization, legacy backend.');
} catch (error) {
  console.error({ browserErrors: errors });
  if (artifacts && lastPage && !lastPage.isClosed()) await lastPage.screenshot({ path: `${artifacts}/withdraw-failure.png`, fullPage: true });
  throw error;
} finally { await browser.close(); }
