import assert from 'node:assert/strict';
import { createRequire } from 'node:module';
import { mkdir, writeFile } from 'node:fs/promises';
import { EXPENSE_CATEGORY_DEFINITIONS, INVOICE_TITLES } from '../src/data/expenseSeed.js';

const { chromium } = createRequire(import.meta.url)(process.env.PLAYWRIGHT_MODULE || 'playwright');
const origin = process.env.EXPENSE_TEST_ORIGIN;
assert.ok(/^http:\/\/127\.0\.0\.1:\d+$/.test(origin || ''), 'Use a local build with all APIs mocked');
const artifacts = process.env.EXPENSE_TEST_ARTIFACT_DIR;
if (artifacts) await mkdir(artifacts, { recursive: true });
const session = { sessionId: 'project-settings-isolated', userId: 'admin', name: '隔离管理员', canUseSystemAdmin: true, canManageApp: true,
  expenseDateRangeVersion: 1, expenseRecipientsVersion: 1, expenseAccountingDepartmentVersion: 1, expenseCashSubjectVersion: 1,
  expenseAttributionVersion: 1, invoiceTaxRulesVersion: 4, expenseMatterGroupsVersion: 1, expenseAccountingSubjectVersion: 2,
  expenseCategoryEditVersion: 1, expenseCategoryAmountVersion: 1, expenseAccountingAmountsVersion: 1 };
const dept = { deptId: 'test', name: '隔离部门' };
const employees = [{ userId: 'admin', name: session.name, pinyin: 'geliguanliyuan', pinyinInitials: 'glgly', departments: [dept] },
  { userId: 'bearer', name: '费用承担人', pinyin: 'feiyongchengdanren', pinyinInitials: 'fycd r', departments: [dept] }];
const initial = { id: 'P0', crmProjectId: 'P0', crmProjectName: '原 CRM 项目', name: '已有工程项目', bearerId: 'bearer', bearerName: '费用承担人',
  year: 2026, converterId: 'admin', converterName: session.name, convertedAt: '2026-11-20T02:30:00Z' };
const baseClaim = { id: 'project-claim', recordId: 991, revision: 1, updatedAt: 'v1', claimNumber: 'PROJECT-TEST',
  company: INVOICE_TITLES[0].name, companyId: String(INVOICE_TITLES[0].id), applicant: session.name, applicantId: session.userId,
  department: dept.name, departmentId: dept.deptId, bearer: '费用承担人', bearerId: 'bearer', bearerDepartment: dept.name,
  recipients: [{ id: 'admin', name: session.name }], reason: '工程项目目录隔离验证', cashSubject: 'cash',
  expenseStartDate: '2026-11-23', expenseEndDate: '2026-11-23', travelDays: 1, date: '2026-11-23', amount: 10,
  currentNode: '财务初审', currentNodeId: 'finance', submissionRound: 1, comments: [], timeline: [], matterGroups: [],
  approvalItemEditSupported: true, approvalFinanceEditVersion: 1, expenseAccountingDepartmentVersion: 1,
  expenseCategoryEditVersion: 1, expenseCategoryAmountVersion: 1, invoiceTaxRulesVersion: 4,
  items: [{ id: '1', stableId: 'project-item', category: '其他', requiresInvoice: false, expenseAttribution: 'project', projectId: 'legacy', projectName: '历史项目快照',
    projectBearers: [{ id: 'bearer', name: '费用承担人' }, { id: 'admin', name: session.name }], description: '历史工程费用', date: '2026-11-23', amount: 10, invoiceAmount: 0, amountWithoutTax: 0, deductibleTax: 0,
    receiptFiles: [], routeFiles: [], supplementFiles: [], reviewItemVersion: 'v1', review: { reviewed: false, version: 0 } }] };
async function chooseBearers(page, picker, ids, searchLabel) {
  await picker.click();
  const menu = page.locator('#' + await picker.getAttribute('aria-controls'));
  const search = page.getByRole('searchbox', { name: searchLabel, exact: true });
  for (const person of employees) {
    await search.fill(person.pinyin);
    const option = menu.getByRole('option', { name: new RegExp(person.name) });
    await option.waitFor();
    if ((await option.getAttribute('aria-selected') === 'true') !== ids.includes(person.userId)) await option.click();
  }
  await menu.getByRole('button', { name: '完成', exact: true }).click();
}
const normalizeBearers = row => ({ ...row, bearers: row.bearerIds.map(id => ({ id, name: employees.find(person => person.userId === id).name })),
  bearerId: row.bearerIds[0], bearerName: row.bearerIds.map(id => employees.find(person => person.userId === id).name).join('、') });
const browser = await chromium.launch({ headless: true, args: ['--no-proxy-server', '--host-resolver-rules=MAP * ~NOTFOUND, EXCLUDE 127.0.0.1'] });
let lastPage;
const results = [];
try {
  for (const scenario of [{ width: 1440 }, { width: 1024 }, { width: 1440, unsupported: true }, { width: 1440, forbidden: true }, { width: 390 }]) {
    const { width } = scenario;
    let items = [structuredClone(initial)], revision = 0, crmFail = true, fail = 0, loseResponse = false, hold = false, release, approval = false, optionsReads = 0;
    const writes = [], committed = new Map(), errors = [], claimWrites = [];
    let savedApproval = null;
    const context = await browser.newContext({ viewport: { width, height: width < 768 ? 844 : 960 }, locale: 'zh-CN', reducedMotion: 'reduce' });
    // Direct preview-source checks isolate Vite's public HMR connection along with business APIs.
    if (process.env.EXPENSE_TEST_PREVIEW === '1') await context.routeWebSocket('**', socket => socket.send(JSON.stringify({ type: 'connected' })));
    await context.addInitScript(value => sessionStorage.setItem('mj_program_login_session', JSON.stringify(value)), session);
    await context.route('**/api/**', async route => {
      const request = route.request(), url = new URL(request.url()), path = url.pathname;
      let data = { ok: true, items: [], data: [], count: 0, total: 0 };
      if (path.endsWith('/settings/projects')) {
        if (scenario.unsupported) return route.fulfill({ status: 404, json: { error: '旧服务' } });
        if (scenario.forbidden) return route.fulfill({ status: 403, json: { error: '只有报销管理员可以管理项目' } });
        if (request.method() === 'POST') {
          const body = request.postDataJSON(); writes.push(body);
          if (hold) await new Promise(resolve => { release = resolve; });
          if (fail) return route.fulfill({ status: fail, json: { error: '项目设置已被其他管理员修改，修改已保留' } });
          if (!committed.has(body.operationKey)) {
            assert.equal(body.revision, revision); assert.equal(body.orgRevision, 7);
            if (body.action === 'convert') {
              assert.equal(body.confirmed, true);
              for (const row of body.items) items.push({ ...normalizeBearers(row), id: row.crmProjectId, crmProjectName: row.name,
                converterId: session.userId, converterName: session.name, convertedAt: '2026-11-24T05:00:00Z' });
            } else if (body.action === 'delete') { assert.equal(body.confirmed, true); items = items.filter(row => row.id !== body.item.id); }
            else items = items.map(row => row.id === body.item.id ? { ...row, ...normalizeBearers(body.item),
              converterName: employees.find(person => person.userId === body.item.converterId).name } : row);
            revision++; committed.set(body.operationKey, structuredClone(body));
            if (loseResponse) { loseResponse = false; return route.fulfill({ status: 503, json: { error: '隔离响应丢失，请重试' } }); }
          } else assert.deepEqual(body, committed.get(body.operationKey));
        }
        return route.fulfill({ json: { ok: true, projectSettingsVersion: 1, projectBearerVersion: 1, projectDeleteVersion: 1, items, revision, orgRevision: 7 } });
      }
      if (path === '/api/maijie-expense/approvals/991/items/1/amend' && request.method() === 'POST') {
        const form = await new Response(request.postDataBuffer(), { headers: { 'content-type': request.headers()['content-type'] } }).formData();
        const body = JSON.parse(form.get('payload')), project = items.find(row => row.id === body.items[0].projectId);
        assert.ok(project); assert.deepEqual(body.items[0].projectBearers, project.bearers); claimWrites.push(body);
        savedApproval = { ...structuredClone(baseClaim), revision: body.revision + 1, status: 'finance', canEdit: false, canApprove: true, canAmend: true,
          items: [{ ...body.items[0], projectName: project.name, projectBearers: project.bearers, reviewItemVersion: 'v2' }] };
        return route.fulfill({ json: { ok: true, item: savedApproval } });
      }
      assert.ok(['GET', 'HEAD'].includes(request.method()) || path.includes('/session'), 'Unexpected write ' + path);
      if (path.includes('/session')) data = { ok: true, ...session };
      else if (path.endsWith('/directory')) data = { departments: [dept], employees, orgRevision: 7 };
      else if (path.endsWith('/expense-categories')) data = { data: EXPENSE_CATEGORY_DEFINITIONS, expenseCategoryCatalogVersion: 1 };
      else if (path.endsWith('/invoice-titles')) data = { data: INVOICE_TITLES };
      else if (path === '/api/crm/opportunities') {
        assert.equal(url.searchParams.get('view'), 'list-lite');
        if (crmFail) return route.fulfill({ status: 403, json: { error: 'CRM 项目访问失败' } });
        const q = url.searchParams.get('q'), page = Number(url.searchParams.get('page'));
        if (q === '慢请求') await new Promise(resolve => setTimeout(resolve, 700));
        const all = Array.from({ length: 25 }, (_, i) => ({ id: 'P' + i, name: q === '慢请求' ? '过期结果' : 'CRM 项目 ' + i }));
        const rows = q === '无匹配' ? [] : q ? all.slice(1, 2) : all;
        data = { items: rows.slice((page - 1) * 20, page * 20), total: rows.length, hasNext: rows.length > page * 20 };
      } else if (path === '/api/maijie-expense/projects') {
        optionsReads++;
        data = { projectSettingsVersion: 1, items: items.map(({ id, name, year, bearerId, bearerName, bearers }) => ({ id, name, year, bearerId, bearerName, bearers })), total: items.length, hasNext: false };
      } else if (path.endsWith('/claims') || path.endsWith('/approvals') || path.endsWith('/claims/991')) {
        const claim = approval && savedApproval || { ...structuredClone(baseClaim), status: approval ? 'finance' : 'draft', canEdit: !approval, canApprove: approval, canAmend: approval };
        data = { items: [claim], item: claim, count: 1, page: 1, pages: 1 };
      }
      await route.fulfill({ json: data });
    });
    const page = await context.newPage(); lastPage = page; page.setDefaultTimeout(10000); page.on('pageerror', error => errors.push(error.message));
    page.on('dialog', dialog => dialog.accept());
    await page.goto(origin + '/maijie-expense/settings/?settingsTab=projects');
    if (width < 768) {
      await page.getByRole('tab', { name: '管理员权限', exact: true }).waitFor();
      assert.equal(await page.getByRole('tab', { name: '项目设置', exact: true }).isVisible(), false);
      assert.equal(await page.getByRole('tab', { name: '部门管理', exact: true }).isVisible(), false);
      results.push(scenario); await context.close(); continue;
    }
    const panel = page.getByRole('region', { name: '项目设置', exact: true });
    await panel.waitFor();
    assert.equal(await panel.getByRole('heading', { name: '项目设置', exact: true }).count(), 0);
    if (scenario.unsupported || scenario.forbidden) {
      await panel.getByText(scenario.unsupported ? /项目设置正在预览/ : /只有报销管理员可以管理项目/).waitFor();
      assert.equal(await panel.getByRole('button', { name: '转为工程项目', exact: true }).isDisabled(), true);
      assert.equal(writes.length, 0); results.push(scenario); await context.close(); continue;
    }
    await panel.getByRole('alert').filter({ hasText: 'CRM 项目访问失败' }).waitFor(); crmFail = false;
    await panel.getByRole('alert').filter({ hasText: 'CRM 项目访问失败' }).getByRole('button', { name: '重试', exact: true }).click();
    await page.getByRole('checkbox', { name: '选择 CRM 项目 CRM 项目 1', exact: true }).waitFor();
    assert.equal(await page.getByRole('checkbox', { name: '选择 CRM 项目 CRM 项目 0', exact: true }).isDisabled(), true);
    const left = await page.getByRole('heading', { name: 'CRM 项目', exact: true }).boundingBox(), right = await page.getByRole('heading', { name: '工程项目', exact: true }).boundingBox();
    assert.ok(right.x > left.x && Math.abs(right.y - left.y) < 2, 'Two project columns');
    await page.getByRole('checkbox', { name: '选择 CRM 项目 CRM 项目 1', exact: true }).check();
    await page.getByRole('navigation', { name: 'CRM 项目分页' }).getByRole('button', { name: '下一页', exact: true }).click();
    await page.getByRole('checkbox', { name: '选择 CRM 项目 CRM 项目 20', exact: true }).check();
    await page.getByRole('tab', { name: '抬头类型', exact: true }).click();
    await page.getByRole('button', { name: '继续编辑', exact: true }).click();
    assert.equal(await page.evaluate(() => !window.dispatchEvent(new Event('beforeunload', { cancelable: true }))), true);
    await panel.getByRole('button', { name: '转为工程项目', exact: true }).click();
    const dialog = page.getByRole('dialog', { name: '确认转换工程项目', exact: true });
    await dialog.waitFor();
    assert.equal(writes.length, 0, 'Opening confirmation never writes');
    await dialog.getByRole('button', { name: '取消', exact: true }).click();
    await dialog.waitFor({ state: 'hidden' });
    assert.equal(await panel.getByRole('button', { name: '转为工程项目', exact: true }).evaluate(el => el === document.activeElement), true);
    await panel.getByRole('button', { name: '转为工程项目', exact: true }).click();
    await dialog.getByRole('button', { name: '确认转换（2）', exact: true }).click();
    await dialog.getByRole('alert').filter({ hasText: '请为每个项目填写' }).waitFor();
    assert.equal(await dialog.getByRole('combobox', { name: '费用承担人', exact: true }).first().getAttribute('aria-invalid'), 'true');
    const bulk = dialog.getByRole('combobox', { name: '统一费用承担人', exact: true });
    await chooseBearers(page, bulk, ['bearer', 'admin'], '搜索统一费用承担人');
    await dialog.getByRole('spinbutton', { name: '统一年份', exact: true }).fill('2027');
    await dialog.getByRole('button', { name: '应用到全部项目', exact: true }).click();
    assert.match(await dialog.getByRole('combobox', { name: '费用承担人', exact: true }).first().textContent(), /已选 2 项/);
    assert.equal(await dialog.locator('#project-0-bearer-names').innerText(), '隔离部门 · 隔离管理员、隔离部门 · 费用承担人');
    await dialog.getByRole('button', { name: '取消', exact: true }).click();
    await page.getByRole('button', { name: '继续编辑', exact: true }).click();
    if (artifacts) await page.screenshot({ path: `${artifacts}/project-confirm-${width}.png` });
    loseResponse = true; hold = true;
    await dialog.getByRole('button', { name: '确认转换（2）', exact: true }).click();
    await page.waitForFunction(() => document.querySelector('#engineering-project-form input')?.disabled);
    assert.equal(await page.getByRole('tab', { name: '项目设置', exact: true }).isDisabled(), true);
    await page.keyboard.press('Escape'); assert.equal(await dialog.isVisible(), true);
    while (!release) await page.waitForTimeout(20);
    hold = false; release();
    await dialog.getByRole('alert').filter({ hasText: '隔离响应丢失' }).waitFor();
    await dialog.getByRole('button', { name: '确认转换（2）', exact: true }).click();
    await dialog.waitFor({ state: 'hidden' });
    assert.equal(items.length, 3); assert.deepEqual(writes[0], writes[1]);
    await page.waitForFunction(() => document.activeElement?.id === 'engineering-project-heading');
    await panel.getByRole('button', { name: '编辑工程项目 CRM 项目 20', exact: true }).click();
    const edit = page.getByRole('dialog', { name: '编辑工程项目', exact: true });
    await edit.getByRole('textbox', { name: '项目名称', exact: false }).fill('修改后的工程项目');
    await edit.getByRole('spinbutton', { name: '年份', exact: false }).fill('2028');
    await chooseBearers(page, edit.getByRole('combobox', { name: '费用承担人', exact: true }), ['bearer', 'admin'], '搜索费用承担人');
    await edit.getByRole('combobox', { name: '转换人员', exact: true }).fill('feiyongchengdanren');
    await page.getByRole('option', { name: /费用承担人/ }).click();
    await edit.getByLabel(/转换时间/).fill('2026-11-21T10:15');
    fail = 409;
    await edit.getByRole('button', { name: '保存修改', exact: true }).click();
    await edit.getByRole('alert').filter({ hasText: '其他管理员修改' }).waitFor();
    assert.equal(await edit.getByRole('textbox', { name: /项目名称/ }).inputValue(), '修改后的工程项目');
    assert.equal(await edit.getByRole('button', { name: '保存修改', exact: true }).isDisabled(), true);
    await edit.getByRole('button', { name: '重新加载', exact: true }).click();
    await page.getByRole('button', { name: '确认放弃', exact: true }).click();
    await edit.waitFor({ state: 'hidden' }); fail = 0;
    await panel.getByRole('button', { name: '编辑工程项目 CRM 项目 20', exact: true }).click();
    await edit.getByRole('textbox', { name: /项目名称/ }).fill('修改后的工程项目');
    await edit.getByRole('spinbutton', { name: /年份/ }).fill('2028');
    await chooseBearers(page, edit.getByRole('combobox', { name: '费用承担人', exact: true }), ['bearer', 'admin'], '搜索费用承担人');
    await edit.getByRole('combobox', { name: '转换人员', exact: true }).fill('feiyongchengdanren');
    await page.getByRole('option', { name: /费用承担人/ }).click();
    await edit.getByLabel(/转换时间/).fill('2026-11-21T10:15');
    await edit.getByRole('button', { name: '保存修改', exact: true }).click();
    await edit.waitFor({ state: 'hidden' });
    await page.reload(); await panel.getByRole('button', { name: '编辑工程项目 修改后的工程项目', exact: true }).waitFor();
    const pageWidth = await page.evaluate(() => ({ width: document.documentElement.scrollWidth, viewport: innerWidth }));
    assert.ok(pageWidth.width <= pageWidth.viewport + 1, JSON.stringify(pageWidth));
    if (artifacts) await page.screenshot({ path: `${artifacts}/projects-${width}.png` });
    // Both application and approval fields use the engineering catalog, preserving old snapshots until changed.
    for (const approvalMode of [false, true]) {
      approval = approvalMode;
      await page.goto(origin + '/maijie-expense/' + (approval ? 'approvals/' : 'documents/'));
      await page.getByRole('button', { name: approval ? '打开PROJECT-TEST审批详情' : '打开PROJECT-TEST详情', exact: true }).click();
      let picker;
      if (approval) {
        await page.getByRole('button', { name: '查看第1条费用详情', exact: true }).click();
        await page.getByRole('button', { name: '修改工程项目', exact: true }).click();
        picker = page.getByRole('dialog', { name: '修改工程项目', exact: true }).getByRole('combobox', { name: '工程项目', exact: true });
      } else picker = page.getByRole('combobox', { name: '第1条费用的工程项目', exact: true });
      assert.match(await picker.getAttribute('title'), /历史项目快照/);
      await picker.click();
      await page.getByRole('option', { name: /修改后的工程项目/ }).waitFor();
      assert.equal(await page.getByRole('option', { name: /CRM 项目 2(?!0)/ }).count(), 0);
      await page.getByRole('option', { name: /修改后的工程项目/ }).click();
      const expenseTable = page.locator(approval ? '.expense-detail-items-table' : '.expense-application-items-table');
      await expenseTable.locator('td').filter({ hasText: /^隔离部门 · 隔离管理员、隔离部门 · 费用承担人$/ }).waitFor();
      if (approval) {
        const projectEditor = page.getByRole('dialog', { name: '修改工程项目', exact: true });
        await projectEditor.getByRole('button', { name: '保存此项', exact: true }).click();
        await projectEditor.waitFor({ state: 'hidden' });
        assert.equal(claimWrites.length, 1);
        await page.reload();
        await page.getByRole('button', { name: '打开PROJECT-TEST审批详情', exact: true }).click();
        await expenseTable.getByRole('cell', { name: '隔离部门 · 隔离管理员、隔离部门 · 费用承担人', exact: true }).waitFor();
      }
    }
    assert.ok(optionsReads >= 2);
    await page.goto(origin + '/maijie-expense/settings/?settingsTab=projects');
    await panel.getByRole('button', { name: '编辑工程项目 已有工程项目', exact: true }).click();
    assert.match(await edit.getByRole('combobox', { name: '费用承担人', exact: true }).textContent(), /已选 1 项/);
    await edit.getByRole('textbox', { name: /项目名称/ }).fill('未保存的名称');
    await edit.getByRole('button', { name: '删除工程项目', exact: true }).click();
    const deletion = page.getByRole('alertdialog', { name: '删除工程项目？', exact: true });
    await deletion.getByText(/当前未保存/).waitFor();
    if (artifacts) await page.screenshot({ path: `${artifacts}/project-delete-${width}.png` });
    const beforeDeleteWrites = writes.length;
    await deletion.getByRole('button', { name: '取消', exact: true }).click();
    assert.equal(writes.length, beforeDeleteWrites);
    assert.equal(await edit.getByRole('textbox', { name: /项目名称/ }).inputValue(), '未保存的名称');
    await edit.getByRole('button', { name: '删除工程项目', exact: true }).click();
    loseResponse = true;
    await deletion.getByRole('button', { name: '确认删除', exact: true }).click();
    await deletion.getByRole('alert').filter({ hasText: '隔离响应丢失' }).waitFor();
    await deletion.getByRole('button', { name: '确认删除', exact: true }).click();
    await edit.waitFor({ state: 'hidden' });
    assert.deepEqual(writes.at(-1), writes.at(-2));
    assert.equal(items.some(row => row.id === 'P0'), false);
    await page.reload();
    await page.getByRole('checkbox', { name: '选择 CRM 项目 CRM 项目 0', exact: true }).waitFor();
    assert.equal(await page.getByRole('checkbox', { name: '选择 CRM 项目 CRM 项目 0', exact: true }).isDisabled(), false);

    assert.deepEqual(errors, []);
    results.push(scenario); await context.close();
  }
  console.log(JSON.stringify({ ok: true, scenarios: results }, null, 2));
} catch (error) {
  if (lastPage && artifacts) { await lastPage.screenshot({ path: `${artifacts}/failure.png` }); await writeFile(`${artifacts}/failure.html`, await lastPage.content()); }
  throw error;
} finally { await browser.close(); }
