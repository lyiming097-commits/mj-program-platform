import assert from 'node:assert/strict';
import { createRequire } from 'node:module';
const require = createRequire(import.meta.url);
const { chromium } = require(process.env.PLAYWRIGHT_MODULE || 'playwright');
const origin = process.env.EXPENSE_TEST_ORIGIN || 'http://127.0.0.1:5667';
const session = { sessionId: 'routing-fixture', userId: 'test-admin', name: '验证员', canUseSystemAdmin: true };
const workflow = [
  { id: 'apply', name: '报销申请', type: 'start', required: true },
  { id: 'department', name: '部门负责人审批', type: 'approval', owner: '审批人', assignmentRule: 'departmentManager' },
  { id: 'finance', name: '财务初审', type: 'approval', owner: '财务', assigneeIds: ['jin'], assigneeNames: ['金丽丽'], required: true },
  { id: 'finance-review', name: '财务复审', type: 'approval', owner: '财务', assigneeIds: ['zou'], assigneeNames: ['邹彦'], required: true },
  { id: 'payment', name: '付款确认', type: 'approval', owner: '财务', assignmentRule: 'company', companyAssignees: { '杭州迈杰教育科技有限公司': 'li', '浙江优学时代教育装备有限公司': 'you', '杭州宝诺智能科技有限公司': 'you' }, description: '迈杰：李四灵；优学、宝诺：尤吉敏', required: true },
  { id: 'archive', name: '完成', type: 'end', required: true },
];
const browser = await chromium.launch({ headless: true });
try {
  const context = await browser.newContext({ viewport: { width: 1440, height: 960 } });
  await context.addInitScript(data => sessionStorage.setItem('mj_program_login_session', JSON.stringify(data)), session);
  let saved;
  await context.route('**/api/**', async route => {
    const path = new URL(route.request().url()).pathname;
    let data = { ok: true, items: [], data: [], total: 0 };
    if (path.includes('/session')) data = { ok: true, ...session };
    if (path.endsWith('/directory')) data = { ok: true, departments: [], employees: [{ userId: 'jin', name: '金丽丽' }, { userId: 'zou', name: '邹彦' }], orgRevision: 1 };
    if (path.endsWith('/workflow')) {
      if (route.request().method() === 'PUT') saved = route.request().postDataJSON();
      data = { ok: true, data: saved?.data || workflow, revision: saved ? 2 : 1 };
    }
    await route.fulfill({ json: data });
  });
  const page = await context.newPage();
  await page.goto(`${origin}/maijie-expense/`);
  await page.getByRole('button', { name: '审批设置', exact: true }).click();
  await page.getByRole('tab', { name: '审批流程', exact: true }).click();
  await page.getByText('对应部门主管 · 子组未配置时沿上级查找', { exact: true }).waitFor();
  await page.getByText('迈杰：李四灵；优学、宝诺：尤吉敏', { exact: false }).first().waitFor();
  await page.getByRole('button', { name: '编辑部门负责人审批', exact: true }).click();
  const dialog = page.getByRole('dialog', { name: '编辑流程节点', exact: true });
  await dialog.getByText('按报销人所在部门主管分配；子组未设置主管时沿组织上级查找。').waitFor();
  await dialog.getByRole('button', { name: '保存节点', exact: true }).click();
  await page.getByRole('button', { name: '保存流程', exact: true }).click();
  await page.waitForTimeout(200);
  assert.ok(saved);
  const payment = saved.data.find(node => node.id === 'payment');
  assert.deepEqual(payment.companyAssignees, workflow[4].companyAssignees);
  assert.equal(payment.assignmentRule, 'company');
  assert.equal(payment.required, true);
  await context.close();
  console.log('PASS routing labels and editing retain company mapping, required flag and stable user IDs; all APIs mocked.');
} finally { await browser.close(); }
