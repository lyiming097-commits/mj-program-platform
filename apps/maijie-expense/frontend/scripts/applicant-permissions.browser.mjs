import assert from 'node:assert/strict';
import { createRequire } from 'node:module';
import { mkdir } from 'node:fs/promises';
const { chromium } = createRequire(import.meta.url)(process.env.PLAYWRIGHT_MODULE || 'playwright');
const origin = process.env.EXPENSE_TEST_ORIGIN || 'http://127.0.0.1:22007';
const artifacts = process.env.EXPENSE_TEST_ARTIFACT_DIR;
if (artifacts) await mkdir(artifacts, { recursive: true });
const roles = [
  { code: 'admin', name: '管理员', note: '维护报销配置并查看全部单据' },
  { code: 'applicant', name: '申报人', note: '新建、编辑和提交本人的报销单，默认向全体员工开启' },
  { code: 'approver', name: '审批人', note: '处理业务真实性与费用归属审核' },
  { code: 'finance', name: '财务', note: '处理票据、税额审核和付款确认' },
  { code: 'cc', name: '抄送人', note: '只读查看抄送到本人的报销单' },
];
const department = { deptId: 'product', name: '产品部' };
const employees = [{ userId: 'member', name: '成员甲', departments: [department] },
  { userId: 'other', name: '成员乙', departments: [] },
  ...Array.from({ length: 23 }, (_, i) => ({ userId: `employee-${i}`, name: `员工${String(i + 1).padStart(2, '0')}`, departments: [department] }))];
const allSource = { roleCode: 'applicant', scopeType: 'allEmployees', targetId: '*', targetName: '全体员工', sortOrder: 0 };
const adminSource = { roleCode: 'admin', scopeType: 'employee', targetId: 'member', targetName: '成员甲', sortOrder: 0 };
const browser = await chromium.launch({ headless: true, executablePath: process.env.CHROMIUM_PATH });
const errors = [];
async function fixture(width, { legacy = false, canApply = true, admin = true } = {}) {
  const session = { sessionId: 'applicant-isolated', userId: 'member', name: '成员甲',
    canUseSystemAdmin: admin, canManageApp: admin, canApplyExpense: canApply };
  const context = await browser.newContext({ viewport: { width, height: width === 390 ? 844 : 960 }, locale: 'zh-CN' });
  await context.addInitScript(value => sessionStorage.setItem('mj_program_login_session', JSON.stringify(value)), session);
  await context.routeWebSocket('**', socket => socket.send(JSON.stringify({ type: 'connected' })));
  const state = { items: legacy ? [adminSource] : [adminSource, allSource], revision: 3, writes: [], conflict: false };
  await context.route('**/api/**', async route => {
    const request = route.request(), path = new URL(request.url()).pathname;
    let data = { ok: true, items: [], data: [], count: 0 };
    if (path.endsWith('/settings/roles')) {
      if (request.method() === 'PUT') {
        const body = request.postDataJSON();
        assert.equal(body.applicantPermissionVersion, 1);
        assert.equal(body.orgRevision, 7);
        assert.equal(body.revision, state.revision);
        state.writes.push(body);
        if (state.conflict) return route.fulfill({ status: 409, json: { error: '角色配置已被其他管理员修改，请刷新后重试', code: 'ROLE_REVISION_CONFLICT' } });
        state.items = body.items; state.revision += 1;
      }
      data = { roles: legacy ? roles.filter(role => role.code !== 'applicant') : roles,
        items: state.items, revision: state.revision, orgRevision: 7, ...(legacy ? {} : { applicantPermissionVersion: 1 }) };
    } else if (path.includes('/session')) data = { ok: true, ...session };
    else if (path.endsWith('/directory')) data = { departments: [department], employees, orgRevision: 7 };
    else assert.equal(request.method(), 'GET', `Unexpected write ${path}`);
    await route.fulfill({ json: data });
  });
  const page = await context.newPage();
  page.on('pageerror', error => errors.push(error.message));
  await page.goto(`${origin}/maijie-expense/${admin ? 'settings/' : ''}`);
  return { context, page, state };
}
try {
  for (const width of [1440, 1024, 390]) {
    const { context, page, state } = await fixture(width);
    await page.getByRole('button', { name: /^申报人/ }).click();
    const all = page.getByRole('checkbox', { name: '全体员工申报权限' });
    assert.equal(await all.isChecked(), true);
    await page.getByText('25 人有效 · 0 人已排除', { exact: true }).waitFor();
    const table = page.getByRole('table', { name: '申报人权限成员' });
    const member = () => table.getByRole('row').filter({ has: page.getByText('成员甲', { exact: true }) });
    await member().getByRole('button', { name: '踢掉' }).click();
    await page.getByRole('dialog', { name: '确认移除权限' }).getByRole('button', { name: '取消', exact: true }).click();
    assert.equal(state.writes.length, 0);
    await member().getByRole('button', { name: '踢掉' }).click();
    await page.getByRole('dialog', { name: '确认移除权限' }).getByRole('button', { name: '确认移除' }).click();
    await page.getByText('24 人有效 · 1 人已排除', { exact: true }).waitFor();
    await page.getByRole('button', { name: '保存', exact: true }).click();
    await page.getByRole('button', { name: '已保存', exact: true }).waitFor();
    assert.ok(state.items.some(row => row.scopeType === 'allEmployees'));
    assert.ok(state.items.some(row => row.scopeType === 'excludedEmployee' && row.targetId === 'member'));
    assert.deepEqual(state.items.find(row => row.roleCode === 'admin'), adminSource);
    await page.getByRole('button', { name: /下一页/ }).click();
    await member().getByRole('button', { name: '恢复', exact: true }).click();
    await page.getByText('25 人有效 · 0 人已排除', { exact: true }).waitFor();
    await page.getByRole('button', { name: '保存', exact: true }).click();
    await page.getByRole('button', { name: '已保存', exact: true }).waitFor();
    await page.getByRole('button', { name: '刷新', exact: true }).click();
    await page.getByText('25 人有效 · 0 人已排除', { exact: true }).waitFor();
    assert.equal(state.items.some(row => row.scopeType === 'excludedEmployee'), false);
    assert.equal(await page.evaluate(() => document.documentElement.scrollWidth > window.innerWidth), false);
    if (artifacts) await page.screenshot({ path: `${artifacts}/applicant-${width}.png`, fullPage: true });
    if (width === 1440) {
      await all.focus(); await page.keyboard.press('Space');
      await page.getByRole('dialog', { name: '确认移除权限' }).getByRole('button', { name: '取消', exact: true }).click();
      assert.equal(await all.isChecked(), true);
      await all.click();
      await page.getByRole('dialog', { name: '确认移除权限' }).getByRole('button', { name: '确认移除' }).click();
      await page.getByText('0 人有效 · 0 人已排除', { exact: true }).waitFor();
      state.conflict = true;
      await page.getByRole('button', { name: '保存', exact: true }).click();
      await page.getByRole('alert').getByText('角色配置已被其他管理员修改，请刷新后重试').waitFor();
      assert.equal(await all.isChecked(), false);
      assert.ok(state.items.some(row => row.scopeType === 'allEmployees'));
      state.conflict = false;
      await page.getByRole('button', { name: '保存', exact: true }).click();
      await page.getByRole('button', { name: '已保存', exact: true }).waitFor();
      await page.getByRole('button', { name: '刷新', exact: true }).click();
      await page.getByText('0 人有效 · 0 人已排除', { exact: true }).waitFor();
      assert.equal(await all.isChecked(), false);
      await all.click();
      await page.getByText('25 人有效 · 0 人已排除', { exact: true }).waitFor();
      await page.getByRole('button', { name: '保存', exact: true }).click();
      await page.getByRole('button', { name: '已保存', exact: true }).waitFor();
    }
    await context.close();
    console.log(`PASS ${width}: default, exclusion/restore, pagination, save and refresh`);
  }
  {
    const { context, page, state } = await fixture(1440, { legacy: true });
    await page.getByRole('button', { name: /^申报人/ }).click();
    await page.getByRole('status').getByText('申报人权限待配套服务发布后启用，届时默认向全体员工开启。').waitFor();
    assert.equal(await page.getByRole('checkbox', { name: '全体员工申报权限' }).count(), 0);
    assert.equal(state.writes.length, 0);
    if (artifacts) await page.screenshot({ path: `${artifacts}/applicant-pending-backend.png`, fullPage: true });
    await context.close();
    console.log('PASS old backend explicitly shows unavailable without simulated grants');
  }
  {
    const { context, page } = await fixture(1440, { canApply: false, admin: false });
    await page.getByRole('status').getByText(/没有申报权限/).waitFor();
    assert.equal(await page.getByRole('button', { name: '我要报销', exact: true }).count(), 0);
    await page.getByRole('button', { name: '我的单据', exact: true }).click();
    await page.waitForURL('**/documents/');
    assert.equal(await page.getByText(/没有申报权限，请联系报销管理员/).count(), 0);
    await context.close();
    console.log('PASS revoked applicant cannot open editor and retains document access');
  }
  assert.deepEqual(errors, []);
} finally { await browser.close(); }
