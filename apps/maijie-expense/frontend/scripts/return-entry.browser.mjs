import assert from 'node:assert/strict';
import { createRequire } from 'node:module';
import { mkdir } from 'node:fs/promises';
import { resolve } from 'node:path';
import { EXPENSE_CATEGORY_DEFINITIONS, INVOICE_TITLES } from '../src/data/expenseSeed.js';

const require = createRequire(import.meta.url);
const { chromium } = require(process.env.PLAYWRIGHT_MODULE || 'playwright');
const origin = process.env.EXPENSE_TEST_ORIGIN || 'http://127.0.0.1:17912';
const artifacts = process.env.EXPENSE_TEST_ARTIFACT_DIR;
const session = { sessionId: 'isolated-return-session', userId: 'isolated-finance', name: '隔离财务验证员', canUseSystemAdmin: true, canManageApp: true };
const department = { deptId: 'isolated-dept', name: '隔离验证部门' };
const items = Array.from({ length: 39 }, (_, i) => ({ id: `stable-expense-${i + 1}`, category: '交通费', description: `交通费用${i + 1}`, date: '2026-10-14', amount: 100, invoiceAmount: 100, deductibleTax: 0, invoiceType: '铁路电子客票', invoiceNo: `ISOLATED-${i + 1}`, receiptFiles: [] }));
items[0].invoiceAmount = 268.55;
items[1].invoiceAmount = 0;
items[2].invoiceAmount = null;
items[3].requiresInvoice = false;
const baseClaim = {
  id: 'isolated-return-claim', recordId: 994, claimNumber: 'ISOLATED-RETURN-ENTRY', revision: 7, submissionRound: 2,
  status: 'finance', currentNode: '财务初审', currentNodeId: 'finance-initial', canApprove: true,
  returnTarget: { nodeId: 'department', name: '部门负责人审批', type: 'approval', workflowIndex: 1 },
  reason: '退回入口验证', amount: 3900, company: INVOICE_TITLES[0].name, companyId: String(INVOICE_TITLES[0].id),
  applicant: '隔离申请人', applicantId: 'isolated-applicant', bearer: '隔离申请人', department: department.name,
  date: '2026-11-12', submittedAt: '2026-11-12T08:00:00Z', items, comments: [],
  returnIssueOptions: items.map((item, index) => ({ id: `item:${item.id}`, itemId: item.id, itemIndex: index + 1, kind: 'item', label: `第${index + 1}条费用明细 · 交通费`, description: `${item.date} · 100.00 元` })),
  timeline: [
    { id: 'apply', label: '报销申请', owner: '隔离申请人', state: 'done' },
    { id: 'department', label: '部门负责人审批', owner: '隔离主管', state: 'done' },
    { id: 'finance-initial', label: '财务初审', owner: session.name, state: 'current' },
    { id: 'finance-review', label: '财务复审', owner: '隔离复审员', state: 'waiting' },
    { id: 'payment', label: '付款确认', owner: '隔离付款员', state: 'waiting' },
  ],
};
const errors = [];
const browser = await chromium.launch({ executablePath: process.env.CHROMIUM_PATH, headless: true, args: ['--no-proxy-server', '--host-resolver-rules=MAP * ~NOTFOUND, EXCLUDE 127.0.0.1'] });

async function openScenario(width, canApprove = true, overrides = {}) {
  const context = await browser.newContext({ viewport: { width, height: width === 390 ? 844 : width === 1024 ? 768 : 960 } });
  await context.addInitScript(value => sessionStorage.setItem('mj_program_login_session', JSON.stringify(value)), session);
  let claim = structuredClone({ ...baseClaim, canApprove, ...overrides });
  let failure = false;
  let hold = false;
  let release;
  const requests = [];
  await context.route('**/api/**', async route => {
    const path = new URL(route.request().url()).pathname;
    const method = route.request().method();
    let data = { ok: true, items: [], data: [], total: 0, count: 0, unreadCount: 0 };
    if (path.includes('/session')) data = { ok: true, ...session };
    if (path.endsWith('/directory')) data = { ok: true, employees: [{ userId: session.userId, name: session.name, departments: [department] }], departments: [department], orgRevision: 1 };
    if (path.endsWith('/expense-categories')) data = { ok: true, data: EXPENSE_CATEGORY_DEFINITIONS, revision: 1 };
    if (path.endsWith('/invoice-titles')) data = { ok: true, data: INVOICE_TITLES, revision: 1 };
    if (['/api/maijie-expense/approvals', '/api/maijie-expense/claims'].includes(path)) data = { ok: true, items: [claim], count: 1, total: 1, pendingCount: 1 };
    if (path === '/api/maijie-expense/claims/994') data = { ok: true, item: claim };
    if (path === '/api/maijie-expense/approvals/994/decision' && method === 'POST') {
      const body = route.request().postDataJSON();
      requests.push(body);
      if (failure) {
        failure = false;
        await route.fulfill({ status: 400, json: { ok: false, error: '隔离测试：退回失败，请重试' } });
        return;
      }
      if (hold) { hold = false; await new Promise(resolve => { release = resolve; }); }
      const returning = body.decision === 'return';
      const currentIndex = returning ? 1 : 2;
      claim = { ...claim, revision: claim.revision + 1, status: returning ? 'approving' : 'finance', canApprove: true,
        currentNode: returning ? '部门负责人审批' : '财务初审', currentNodeId: returning ? 'department' : 'finance-initial', workflowIndex: currentIndex,
        returnNote: returning ? body.note : '', returnItems: returning ? body.returnItems : [], returnFromNode: returning ? '财务初审' : '',
        returnTarget: returning ? { nodeId: 'apply', name: '报销申请', type: 'start', workflowIndex: 0 } : baseClaim.returnTarget,
        comments: [...claim.comments, { role: claim.currentNode, nodeId: claim.currentNodeId, author: session.name, type: returning ? '退回' : '通过',
          submissionRound: claim.submissionRound, time: new Date().toISOString(), text: body.note, returnItems: body.returnItems || [], returnTarget: returning ? claim.returnTarget : null }],
        timeline: claim.timeline.map((node, index) => ({ ...node, state: index < currentIndex ? 'done' : index === currentIndex ? 'current' : 'waiting' })),
      };
      data = { ok: true, item: claim };
    } else if (path.startsWith('/api/maijie-expense/') && !['GET', 'HEAD'].includes(method) && !path.endsWith('/session/')) {
      throw new Error(`Unexpected mocked mutation: ${method} ${path}`);
    }
    await route.fulfill({ json: data });
  });
  const page = await context.newPage();
  page.setDefaultTimeout(10000);
  page.on('pageerror', error => errors.push(error.message));
  await page.goto(`${origin}/maijie-expense/`);
  await page.getByRole('button', { name: '确认申请信息，开始上传', exact: true }).waitFor({ timeout: 30000 });
  if (width < 768) await page.getByRole('button', { name: '打开导航菜单', exact: true }).click();
  await page.getByRole('navigation', { name: '主导航', exact: true }).getByRole('button', { name: /^待我审批/ }).filter({ visible: true }).click();
  await page.getByRole('button', { name: `打开${claim.claimNumber}审批详情`, exact: true }).click();
  await page.getByRole('table', { name: '费用与发票明细', exact: true }).waitFor();
  return { page, context, requests, failNext: () => { failure = true; }, holdNext: () => { hold = true; }, release: () => release() };
}

try {
  if (artifacts) await mkdir(artifacts, { recursive: true });
  for (const width of [1440, 1024, 390]) {
    const scenario = await openScenario(width);
    const { page, context, requests } = scenario;
    const returnButton = page.getByRole('button', { name: '退回', exact: true });
    const opinion = page.getByRole('textbox', { name: '审批意见', exact: true });
    assert.equal(await returnButton.isEnabled(), true, 'return does not require expense marks');
    for (const blank of ['', '   ']) {
      await opinion.fill(blank);
      await returnButton.click();
      await page.getByRole('alert').getByText('退回时必须填写审批意见。', { exact: true }).waitFor();
      assert.equal(await opinion.getAttribute('aria-invalid'), 'true');
      assert.equal(await opinion.evaluate(el => el === document.activeElement), true);
      assert.equal(await page.getByRole('dialog', { name: '请先标记问题', exact: true }).count(), 0);
      assert.equal(requests.length, 0);
    }
    if (artifacts) await page.screenshot({ animations: 'disabled', path: resolve(artifacts, `opinion-required-${width}.png`) });
    const issueReason = '第39条费用请补充票据';
    if (width === 1024) {
      await page.getByRole('navigation', { name: '单据费用明细分页', exact: true }).getByRole('button', { name: '下一页', exact: true }).click();
      await page.getByRole('button', { name: '标记第39条费用的问题', exact: true }).click();
      const problem = page.getByRole('dialog', { name: '标记费用问题', exact: true });
      await problem.getByRole('button', { name: '保存问题', exact: true }).click();
      await problem.getByRole('alert').filter({ hasText: '请填写这条费用需要修改的具体问题' }).waitFor();
      await problem.getByRole('textbox', { name: '问题说明', exact: true }).fill(issueReason);
      await problem.getByRole('button', { name: '保存问题', exact: true }).click();
      await problem.waitFor({ state: 'hidden' });
      assert.equal(requests.length, 0);
      await returnButton.click();
      assert.equal(requests.length, 0, 'a saved problem cannot replace the overall approval opinion');
      await page.getByRole('button', { name: '全部核对', exact: true }).click();
      assert.equal(await page.getByRole('button', { name: '通过', exact: true }).isDisabled(), true);
    }
    const note = '请核对本次报销事由和承担部门';
    await opinion.fill('  ' + note + '  ');
    assert.equal(await opinion.getAttribute('aria-invalid'), null);
    scenario.failNext();
    await returnButton.click();
    await page.getByRole('alert').filter({ hasText: '退回失败，请重试' }).waitFor();
    assert.equal(requests.length, 1);
    assert.equal(requests[0].note, note);
    assert.equal((await opinion.inputValue()).trim(), note, 'failure retains opinion');
    assert.equal(requests[0].decision, 'return');
    assert.equal(requests[0].revision, 7);
    assert.equal(requests[0].nodeId, 'finance-initial');
    assert.equal(requests[0].submissionRound, 2);
    assert.deepEqual(requests[0].checklist, width === 1024 ? ['invoice_truth', 'invoice_header', 'expense_standard'] : []);
    if (width === 1024) {
      assert.equal(requests[0].returnItems[0].id, 'item:stable-expense-39');
      assert.equal(requests[0].returnItems[0].note, issueReason);
    } else assert.deepEqual(requests[0].returnItems, []);
    scenario.holdNext();
    const pending = page.waitForRequest(request => request.url().endsWith('/approvals/994/decision') && request.method() === 'POST');
    await returnButton.click();
    await pending;
    assert.equal(await page.getByRole('button', { name: '处理中...', exact: true }).isDisabled(), true);
    assert.equal(await opinion.isDisabled(), true);
    await page.getByRole('button', { name: '关闭详情', exact: true }).evaluate(el => el.click());
    assert.equal(await opinion.isVisible(), true, 'pending submission retains the editor');
    assert.equal(requests.length, 2);
    assert.equal(requests[1].operationKey, requests[0].operationKey);
    scenario.release();
    await page.getByText('报销单已退回部门负责人审批', { exact: true }).waitFor();
    await page.getByRole('button', { name: `打开${baseClaim.claimNumber}审批详情`, exact: true }).click();
    await page.locator('.expense-detail-node-comments').getByText(note, { exact: true }).waitFor();
    const currentNode = page.locator('.expense-detail-approval-node.is-current');
    await currentNode.getByText('部门负责人审批', { exact: true }).waitFor();
    if (width >= 768) {
      const track = page.getByRole('region', { name: '单据状态流转', exact: true });
      assert.equal(await track.locator('[aria-current="step"]').getAttribute('data-node-id'), 'department');
      await currentNode.locator('.expense-detail-approval-node-head > em').getByText('待重新审批', { exact: true }).waitFor();
    }
    if (artifacts) await page.screenshot({ animations: 'disabled', path: resolve(artifacts, `opinion-returned-${width}.png`) });
    await page.getByRole('button', { name: '全部核对', exact: true }).click();
    await currentNode.getByRole('button', { name: '通过', exact: true }).click();
    await page.getByText('处理成功，当前财务初审', { exact: true }).waitFor();
    assert.equal(requests.at(-1).nodeId, 'department');
    assert.equal(requests.at(-1).decision, 'approve');
    assert.equal(requests.at(-1).revision, 8);
    await context.close();
    console.log(`PASS ${width}: required opinion, optional marks, field focus, failed retry retention, idempotency, previous-node return, history and reapproval.`);
  }
  const readOnly = await openScenario(1440, false);
  assert.equal(await readOnly.page.getByRole('button', { name: '退回', exact: true }).count(), 0);
  assert.equal(await readOnly.page.getByRole('button', { name: '通过', exact: true }).count(), 0);
  await readOnly.context.close();
  for (const width of [1440, 1024]) {
    const legacy = await openScenario(width, false, {
      status: 'returned', currentNode: '申请人补充材料', currentNodeId: 'department', returnTarget: null,
      timeline: baseClaim.timeline.map((node, index) => ({ ...node, state: index === 0 ? 'done' : index === 1 ? 'returned' : 'waiting' })),
      comments: [{ role: '部门负责人审批', nodeId: 'department', submissionRound: baseClaim.submissionRound, author: '隔离主管',
        type: '退回', text: '请补充票据', time: '2026-11-17T00:55:22Z' }],
    });
    const { page, context } = legacy;
    const track = page.getByRole('region', { name: '单据状态流转', exact: true });
    assert.equal(await track.locator('[aria-current="step"]').getAttribute('data-node-id'), 'apply');
    assert.equal(await track.locator('.is-done').count(), 0);
    assert.equal(await track.locator('.is-waiting').count(), 4);
    await track.getByText('隔离申请人 · 待修改', { exact: true }).waitFor();
    const receiver = page.locator('.expense-detail-approval-node[aria-current="step"]');
    assert.equal(await receiver.getAttribute('data-node-id'), 'apply');
    await receiver.locator('.expense-detail-approval-node-head > em').getByText('待修改', { exact: true }).waitFor();
    await page.locator('.expense-detail-node-comments').getByText('请补充票据', { exact: true }).waitFor();
    assert.equal(await page.getByRole('button', { name: '通过', exact: true }).count(), 0);
    assert.equal(legacy.requests.length, 0, 'viewing a legacy return never changes business data');
    if (artifacts) await page.screenshot({ animations: 'disabled', path: resolve(artifacts, `returned-applicant-${width}.png`) });
    await context.close();
    console.log(`PASS ${width}: legacy return moves both flow displays to applicant, later steps wait, history retained.`);
  }
  const mobile = await openScenario(390);
  assert.equal(await mobile.page.getByRole('button', { name: '退回', exact: true }).isEnabled(), true);
  assert.equal(await mobile.page.getByRole('table', { name: '费用与发票明细', exact: true }).locator('thead th').count(), 8);
  await mobile.context.close();
  assert.deepEqual(errors, []);
  console.log('PASS read-only authorization and mobile columns. All login/business APIs mocked; no production records read or written.');
} finally { await browser.close(); }
