import assert from 'node:assert/strict';
import { createRequire } from 'node:module';
import { mkdir } from 'node:fs/promises';
import { EXPENSE_CATEGORY_DEFINITIONS, INVOICE_TITLES } from '../src/data/expenseSeed.js';

const { chromium } = createRequire(import.meta.url)(process.env.PLAYWRIGHT_MODULE || 'playwright');
const origin = process.env.EXPENSE_TEST_ORIGIN || 'http://127.0.0.1:22871';
const artifacts = process.env.EXPENSE_TEST_ARTIFACT_DIR;
if (artifacts) await mkdir(artifacts, { recursive: true });
const session = { sessionId: 'department-test', userId: 'admin', name: '隔离管理员', canUseSystemAdmin: true, canManageApp: true,
  expenseDateRangeVersion: 1, expenseRecipientsVersion: 1, expenseAccountingDepartmentVersion: 1, expenseCashSubjectVersion: 1 };
const departments = [
  { deptId: 'company', name: '公司', managerUserIds: ['manager'] },
  { deptId: 'product', name: '产品中心', parentDeptId: 'company', pinyin: 'chanpinzhongxin', pinyinInitials: 'cpzx' },
  { deptId: 'child', name: '业务二组', parentDeptId: 'product', pinyin: 'yewuerzu', pinyinInitials: 'ywez' },
  { deptId: 'sales', name: '销售中心', parentDeptId: 'company' },
  { deptId: 'after', name: '售后部', parentDeptId: 'company' },
  { deptId: 'long', name: '用于检验长名称换行的区域业务发展部门', parentDeptId: 'child' },
];
const employees = [{ userId: 'manager', name: '部门承担人', departments: [departments[1]] }, { userId: 'admin', name: '隔离管理员', departments: [departments[1]] }];
const baseClaim = { id: 'department-claim', recordId: 991, revision: 1, claimNumber: 'DEPT-TEST', company: INVOICE_TITLES[0].name,
  companyId: String(INVOICE_TITLES[0].id), applicant: session.name, applicantId: session.userId, department: '产品中心', departmentId: 'product',
  bearer: '部门承担人', bearerDepartment: '产品中心', recipients: [{ id: 'admin', name: session.name }], reason: '停用部门历史单据验证',
  expenseStartDate: '2026-11-18', expenseEndDate: '2026-11-18', travelDays: 1, date: '2026-11-18', amount: 10,
  currentNode: '财务初审', currentNodeId: 'finance', submissionRound: 1, comments: [], timeline: [], matterGroups: [],
  approvalItemEditSupported: true, expenseAccountingDepartmentVersion: 1, approvalFinanceEditVersion: 1,
  items: [{ id: '1', stableId: 'item-1', category: '其他', requiresInvoice: false, description: '历史费用', date: '2026-11-18',
    amount: 10, invoiceAmount: 0, cashSubject: 'cash', expenseAttribution: 'department', accountingDepartment: { id: 'child', name: '业务二组', managerName: '部门承担人' },
    receiptFiles: [], routeFiles: [], supplementFiles: [], reviewItemVersion: 'v1', review: { reviewed: false, version: 0 } }] };
const initial = departments.map(row => {
  const names = [row.name]; let parent = row.parentDeptId;
  while (parent) { const dept = departments.find(row => row.deptId === parent); names.unshift(dept.name); parent = dept.parentDeptId; }
  return { id: row.deptId, name: row.name, parentId: row.parentDeptId || '', path: names.join(' / '), parentPath: names.slice(0, -1).join(' / '),
    managerNames: ['部门承担人'], pinyin: row.pinyin, pinyinInitials: row.pinyinInitials, enabled: row.deptId !== 'sales' };
});
const errors = [];
const browser = await chromium.launch({ headless: true, executablePath: process.env.CHROMIUM_PATH,
  args: ['--no-proxy-server', '--host-resolver-rules=MAP * ~NOTFOUND, EXCLUDE 127.0.0.1'] });
let lastPage;
try {
  for (const width of [1440, 1024, 390]) {
    let items = structuredClone(initial), revision = 0, mode = 'normal', fail = 0, held, hold = false, writes = 0, approvalView = false;
    const context = await browser.newContext({ viewport: { width, height: width === 390 ? 844 : 960 }, locale: 'zh-CN' });
    await context.addInitScript(value => sessionStorage.setItem('mj_program_login_session', JSON.stringify(value)), session);
    await context.route('**/api/**', async route => {
      const request = route.request(), path = new URL(request.url()).pathname;
      let data = { ok: true, items: [], data: [], count: 0 };
      if (path.endsWith('/settings/departments')) {
        if (request.method() === 'PUT') {
          writes += 1;
          if (hold) { await new Promise(resolve => { held = resolve; }); hold = false; }
          if (fail) return route.fulfill({ status: fail, json: { error: fail === 409 ? '部门配置已被其他管理员修改，请重新加载后核对' : '模拟保存失败，修改已保留' } });
          const body = request.postDataJSON();
          assert.equal(body.revision, revision); assert.equal(body.orgRevision, 7);
          for (const change of body.changes) items.find(row => row.id === change.id).enabled = change.enabled;
          revision += 1;
        } else if (mode !== 'normal') {
          if (mode !== 'empty') return route.fulfill({ status: Number(mode), json: { error: mode === '403' ? '只有报销管理员可以管理部门' : '组织目录读取失败' } });
          return route.fulfill({ json: { ok: true, items: [], revision, orgRevision: 7, departmentStatusVersion: 1 } });
        }
        return route.fulfill({ json: { ok: true, items, revision, orgRevision: 7, departmentStatusVersion: 1 } });
      }
      assert.ok(['GET', 'HEAD'].includes(request.method()) || path.includes('/session'), 'all other writes forbidden');
      if (path.includes('/session')) data = { ok: true, ...session };
      else if (path.endsWith('/directory')) data = { ok: true, departments: departments.map(row => ({ ...row, expenseEnabled: items.find(item => item.id === row.deptId).enabled })), employees, orgRevision: 7 };
      else if (path.endsWith('/expense-categories')) data = { ok: true, data: EXPENSE_CATEGORY_DEFINITIONS };
      else if (path.endsWith('/invoice-titles')) data = { ok: true, data: INVOICE_TITLES };
      else if (path.endsWith('/claims') || path.endsWith('/approvals') || path.endsWith('/claims/991')) {
        const claim = { ...baseClaim, status: approvalView ? 'finance' : 'draft', canEdit: !approvalView, canApprove: approvalView };
        data = { ok: true, items: [claim], item: claim, count: 1 };
      }
      await route.fulfill({ json: data });
    });
    const page = await context.newPage(); lastPage = page; page.setDefaultTimeout(12000);
    page.on('pageerror', error => errors.push(error.message));
    const open = () => page.goto(origin + '/maijie-expense/settings/?settingsTab=departments');
    await open();
    const tab = page.getByRole('tab', { name: '部门管理', exact: true });
    if (width === 390) {
      await page.getByRole('tab', { name: '管理员权限', exact: true }).waitFor();
      assert.equal(await tab.isVisible(), false);
      assert.equal(await page.getByRole('tab').count(), 4);
      if (artifacts) await page.screenshot({ path: `${artifacts}/departments-mobile-${width}.png`, animations: 'disabled' });
      await context.close(); continue;
    }
    const panel = page.getByRole('region', { name: '部门管理', exact: true });
    const product = page.getByRole('switch', { name: '产品中心（product）启用状态', exact: true });
    const child = page.getByRole('switch', { name: '业务二组（child）启用状态', exact: true });
    const save = panel.getByRole('button', { name: '保存设置', exact: true });
    const saved = () => panel.getByRole('status').filter({ hasText: '部门启停设置已保存' }).waitFor();
    await product.waitFor();
    assert.equal(await panel.getByRole('switch').count(), departments.length);
    assert.equal(await save.isDisabled(), true);
    const search = page.getByRole('searchbox', { name: '搜索部门', exact: true });
    for (const term of ['产品中心', 'product', 'chanpinzhongxin', 'cpzx']) {
      await search.fill(term); await page.waitForTimeout(50);
      assert.equal(await product.count(), 1); assert.match(page.url(), /departmentSearch=/);
    }
    await search.fill('不存在的部门'); assert.match(await panel.innerText(), /没有符合条件的部门/);
    await search.clear();
    await page.getByRole('button', { name: '筛选部门状态', exact: true }).click();
    await page.getByRole('option', { name: '已停用', exact: true }).click();
    assert.equal(await panel.getByRole('switch').count(), 1);
    await page.getByRole('button', { name: '筛选部门状态', exact: true }).click();
    await page.getByRole('option', { name: '全部状态', exact: true }).click();
    await product.press('Space'); assert.equal(await child.isChecked(), true, 'parent toggle does not affect child');
    assert.equal(await save.isDisabled(), false);
    assert.equal(await page.evaluate(() => !window.dispatchEvent(new Event('beforeunload', { cancelable: true }))), true);
    await page.getByRole('tab', { name: '信息管理', exact: true }).click();
    await page.getByRole('button', { name: '继续编辑', exact: true }).waitFor();
    await page.keyboard.press('Escape');
    assert.equal(await product.isChecked(), false);
    await panel.getByRole('button', { name: '放弃修改', exact: true }).click();
    await page.getByRole('button', { name: '确认放弃', exact: true }).click();
    assert.equal(await product.isChecked(), true);
    await product.press('Space'); await child.press('Space');
    fail = 500; await save.click();
    await panel.getByRole('alert').filter({ hasText: '模拟保存失败' }).waitFor();
    assert.equal(await product.isChecked(), false);
    fail = 0; hold = true; await save.click();
    await panel.getByRole('button', { name: '保存中…' }).waitFor();
    assert.equal(await child.isDisabled(), true); assert.equal(await tab.isDisabled(), true);
    held(); await saved();
    await page.reload(); await product.waitFor();
    assert.equal(await product.isChecked(), false); assert.equal(await child.isChecked(), false);
    await product.press('Space'); await save.click(); await saved();
    assert.equal(items.find(row => row.id === 'product').enabled, true);
    await child.press('Space'); fail = 409; await save.click();
    await panel.getByRole('alert').filter({ hasText: '其他管理员修改' }).waitFor();
    assert.equal(await save.isDisabled(), true);
    await panel.getByRole('button', { name: '重新加载', exact: true }).click();
    await page.getByRole('button', { name: '继续编辑', exact: true }).click();
    assert.equal(await child.isChecked(), true);
    await panel.getByRole('button', { name: '重新加载', exact: true }).click();
    await page.getByRole('button', { name: '确认放弃', exact: true }).click();
    await page.waitForFunction(() => !document.querySelector('section[aria-label="部门管理"]').getAttribute('aria-busy').includes('true'));
    assert.equal(await child.isChecked(), false);
    assert.equal(await panel.getByRole('alert').count(), 0);
    const dimensions = await panel.evaluate(el => ({ width: el.clientWidth, scroll: el.scrollWidth, page: document.documentElement.scrollWidth, viewport: innerWidth }));
    assert.ok(dimensions.scroll <= dimensions.width + 1 && dimensions.page <= dimensions.viewport + 1, JSON.stringify(dimensions));
    if (artifacts) await page.screenshot({ path: `${artifacts}/departments-${width}.png`, animations: 'disabled' });
    // Re-enter both editors using the freshly saved directory: disabled rows are
    // excluded from new choices while the historical association stays visible.
    items.find(row => row.id === 'after').enabled = false;
    for (const approval of [false, true]) {
      approvalView = approval;
      await page.goto(origin + '/maijie-expense/' + (approval ? 'approvals/' : 'documents/'));
      await page.getByRole('button', { name: approval ? '打开DEPT-TEST审批详情' : '打开DEPT-TEST详情', exact: true }).click();
      const picker = page.getByRole('combobox', { name: '第1条费用的财务核算部门', exact: true });
      await picker.waitFor(); assert.match(await picker.inputValue(), /业务二组/);
      await picker.click();
      const list = page.getByRole('listbox');
      await list.getByRole('option', { name: '部门费用', exact: true }).click();
      await list.getByRole('option', { name: /产品中心/ }).waitFor();
      assert.equal(await list.getByRole('option', { name: /业务二组 ·/ }).count(), 0);
      assert.equal(await list.getByRole('option', { name: /销售中心 ·/ }).count(), 0);
      await page.getByRole('button', { name: '返回分类', exact: true }).click();
      assert.equal(await list.getByRole('option', { name: '售后费用', exact: true }).getAttribute('aria-disabled'), 'true');
      await page.keyboard.press('Escape');
      assert.match(await picker.inputValue(), /业务二组/);
    }
    await open(); await product.waitFor();
    const previousWrites = writes;
    for (const failureMode of ['404', '403', '503', 'empty']) {
      mode = failureMode; await page.reload();
      if (mode === '404') {
        await product.waitFor(); assert.match(await panel.innerText(), /配套后端发布后可保存/);
        await product.press('Space'); assert.equal(await save.isDisabled(), true);
        await panel.getByRole('button', { name: '放弃修改', exact: true }).click();
        await page.getByRole('button', { name: '确认放弃', exact: true }).click();
      } else if (mode === 'empty') {
        await panel.getByText('当前组织目录暂无部门', { exact: true }).waitFor();
      } else {
        await panel.getByRole('alert').waitFor(); assert.equal(await panel.getByRole('switch').count(), 0);
        assert.equal(await save.isDisabled(), true);
      }
    }
    assert.equal(writes, previousWrites);
    await context.close();
  }
  assert.deepEqual(errors, []);
  console.log('Department management passed: desktop 1440/1024, mobile 390, search/filter, enable/disable, save/reopen, retry/conflicts, dirty guards, old backend and error states.');
} catch (error) {
  if (artifacts && lastPage && !lastPage.isClosed()) await lastPage.screenshot({ path: `${artifacts}/departments-failure.png`, fullPage: true });
  throw error;
} finally { await browser.close(); }
