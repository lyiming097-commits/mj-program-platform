import assert from 'node:assert/strict';
import { createRequire } from 'node:module';
import { mkdir, readFile } from 'node:fs/promises';
import { EXPENSE_CATEGORY_DEFINITIONS, INVOICE_TITLES } from '../src/data/expenseSeed.js';
import { seedInformationCatalog, previewCategorySubjectLinks, subjectLeafCategories } from '../src/utils/informationCatalogs.js';
const { chromium } = createRequire(import.meta.url)(process.env.PLAYWRIGHT_MODULE || 'playwright');
const origin = process.env.EXPENSE_TEST_ORIGIN || 'http://127.0.0.1:22871';
const artifacts = process.env.EXPENSE_TEST_ARTIFACT_DIR;
const catalogFixture = process.env.EXPENSE_TEST_CATALOG_FIXTURE
  ? JSON.parse(await readFile(process.env.EXPENSE_TEST_CATALOG_FIXTURE, 'utf8')) : null;
if (catalogFixture?.subjectLeaves) {
  assert.deepEqual(subjectLeafCategories(catalogFixture['accounting-subjects'].data, catalogFixture['expense-categories'].data),
    catalogFixture.subjectLeaves.map(row => ({ subjectId: row.accountingSubjectId, name: row.name })));
}
if (artifacts) await mkdir(artifacts, { recursive: true });
const session = { sessionId: 'information-test', userId: 'admin', name: '隔离管理员', canUseSystemAdmin: true, canManageApp: true,
  expenseDateRangeVersion: 1, expenseRecipientsVersion: 1, expenseAccountingDepartmentVersion: 1, expenseCashSubjectVersion: 1,
  expenseAttributionVersion: 1, invoiceTaxRulesVersion: 3, expenseMatterGroupsVersion: 1, expenseAccountingSubjectVersion: 2, expenseItemFieldEditVersion: 2, expenseDraftValidationVersion: 2, expenseCategoryEditVersion: 1, expenseCategoryAmountVersion: 1 };
const department = { deptId: 'product', name: '产品中心', managerUserIds: ['admin'] };
const base = { id: 'information-claim', recordId: 991, revision: 1, claimNumber: 'INFO-TEST', company: INVOICE_TITLES[0].name,
  companyId: String(INVOICE_TITLES[0].id), applicant: session.name, applicantId: session.userId, department: department.name, departmentId: 'product',
  bearer: session.name, bearerId: 'admin', bearerDepartment: department.name, bearerDepartmentId: 'product', recipients: [{ id: 'admin', name: session.name }], reason: '目录维护回归',
  expenseStartDate: '2026-11-18', expenseEndDate: '2026-11-18', travelDays: 1, date: '2026-11-18', amount: 10,
  currentNode: '财务初审', currentNodeId: 'finance', submissionRound: 1, comments: [], timeline: [], matterGroups: [],
  approvalItemEditSupported: true, expenseAccountingDepartmentVersion: 1, approvalFinanceEditVersion: 1, expenseItemFieldEditVersion: 2, expenseCategoryEditVersion: 1,
  items: [{ id: '1', stableId: 'item-1', category: '飞机', accountingSubject: '差旅费-跨区交通费', requiresInvoice: true, description: '历史费用说明', date: '2026-11-18',
    amount: 10, invoiceAmount: 10, invoiceNo: 'TEST-INVOICE', buyerName: INVOICE_TITLES[0].name, invoiceType: '增值税电子普通发票',
    cashSubject: 'cash', receiptFiles: [], routeFiles: [], supplementFiles: [], reviewItemVersion: 'v1', review: { reviewed: false, version: 0 } }] };
const browser = await chromium.launch({ headless: true, executablePath: process.env.CHROMIUM_PATH,
  args: ['--no-proxy-server', '--host-resolver-rules=MAP * ~NOTFOUND, EXCLUDE 127.0.0.1'] });
let lastPage; const errors = [], diagnostics = [];
try {
  for (const width of [1440, 1024, 390]) {
    const state = Object.fromEntries(['expense-categories', 'accounting-subjects'].map(kind => [kind,
      catalogFixture ? structuredClone(catalogFixture[kind]) : { data: seedInformationCatalog(kind), revision: 0 }]));
    state['expense-categories'].data = previewCategorySubjectLinks(state['expense-categories'].data, state['accounting-subjects'].data);
    let linkVersion = 1, reverseLinkVersion = 1, createVersion = 1;
    let mode = 200, failure = 0, writes = 0, approval = false, hold = false, release;
    const context = await browser.newContext({ viewport: { width, height: width === 390 ? 844 : width === 1024 ? 768 : 960 }, locale: 'zh-CN' });
    await context.routeWebSocket('**', socket => socket.send(JSON.stringify({ type: 'connected' })));
    await context.addInitScript(value => sessionStorage.setItem('mj_program_login_session', JSON.stringify(value)), session);
    function flattened(kind) { const data = state[kind].data; return data.items.map(row => { const group = data.groups.find(group => group.id === row.groupId); return { ...row, group: group.name, enabled: row.enabled && group.enabled }; }); }
    function leaves() { return subjectLeafCategories(state['accounting-subjects'].data, state['expense-categories'].data).map(leaf => {
      const subject = flattened('accounting-subjects').find(row => row.id === leaf.subjectId);
      return { ...subject, id: 'leaf-' + subject.id, name: leaf.name, accountingSubjectId: subject.id, catalogVersion: 1, subjectLeaf: true, requiresInvoice: true };
    }); }
    function subjects() { const rows = flattened('accounting-subjects').filter(row => row.enabled); return { expenseAccountingSubjects: rows.map(row => row.name),
      expenseAccountingSubjectOptions: rows.map(row => ({ value: row.name, label: row.name, category: row.group })), expenseCategorySubjectVersion: linkVersion, expenseAccountingSubjectDefaults: Object.fromEntries([...flattened('expense-categories'), ...leaves()].filter(row => row.enabled).flatMap(row => { const subject = rows.find(subject => subject.id === row.accountingSubjectId); return subject ? [[row.name, subject.name]] : []; })) }; }
    const stored = structuredClone(base);
    const claim = () => ({ ...stored, status: approval ? 'finance' : 'draft', canEdit: !approval, canAmend: approval, canApprove: approval });
    await context.route('**/api/**', async route => {
      const request = route.request(), path = new URL(request.url()).pathname;
      if (path.includes('/settings/information-catalogs/')) {
        const kind = path.split('/').at(-1);
        let categoryCatalog;
        if (request.method() === 'PUT') {
          writes += 1;
          if (hold) { await new Promise(resolve => release = resolve); hold = false; }
          if (failure) return route.fulfill({ status: failure, json: { error: failure === 409 ? '配置已被其他管理员修改，请重新加载后核对' : '模拟保存失败，修改仍保留' } });
          const body = request.postDataJSON(); assert.equal(body.revision, state[kind].revision);
          if (body.categoryCatalog) {
            assert.equal(kind, 'accounting-subjects'); assert.equal(createVersion, 1);
            assert.equal(body.categoryCatalog.revision, state['expense-categories'].revision);
            state['expense-categories'].data = body.categoryCatalog.data;
            state['expense-categories'].revision += 1;
            categoryCatalog = structuredClone(state['expense-categories']);
          }
          if (body.categoryLinks) {
            assert.equal(kind, 'accounting-subjects'); assert.equal(reverseLinkVersion, 1);
            assert.equal(body.categoryLinks.revision, state['expense-categories'].revision);
            for (const link of body.categoryLinks.items) {
              const category = state['expense-categories'].data.items.find(row => row.id === link.id);
              assert.ok(category); category.accountingSubjectId = link.accountingSubjectId;
            }
            state['expense-categories'].revision += 1;
            categoryCatalog = structuredClone(state['expense-categories']);
          }
          state[kind].data = body.data; state[kind].revision += 1;
        } else if (mode !== 200) return route.fulfill({ status: mode, json: { error: mode === 403 ? '没有权限读取配置' : '配置暂时无法加载' } });
        return route.fulfill({ json: { ...state[kind], informationCatalogVersion: 1, expenseCategorySubjectVersion: linkVersion, subjectCategoryEditVersion: reverseLinkVersion, subjectCategoryCreateVersion: createVersion, ...(categoryCatalog ? { categoryCatalog } : {}) } });
      }
      if (path.endsWith('/claims/save') || /items\/[^/]+\/amend$/.test(path)) {
        const form = await new Response(request.postDataBuffer(), { headers: { 'content-type': request.headers()['content-type'] } }).formData();
        const body = JSON.parse(form.get('payload'));
        if (body.editField) {
          assert.equal(body.editField, 'category');
          assert.deepEqual(Object.keys(body.items[0]), ['category']);
          Object.assign(stored.items[0], body.items[0], { accountingSubject: subjects().expenseAccountingSubjectDefaults[body.items[0].category] });
        } else stored.items = body.items;
        stored.revision += 1;
        return route.fulfill({ json: { ok: true, item: claim() } });
      }
      assert.ok(['GET', 'HEAD'].includes(request.method()) || path.includes('/session'), `Unexpected write: ${path}`);
      let data = { ok: true, items: [], data: [], count: 0 };
      if (path.includes('/session')) data = { ok: true, ...session };
      else if (path.endsWith('/directory')) data = { departments: [department], employees: [{ userId: 'admin', name: session.name, departments: [department] }], orgRevision: 1 };
      else if (path.endsWith('/expense-categories')) data = { data: [...flattened('expense-categories'), ...leaves()], revision: 1, expenseCategoryCatalogVersion: 1, ...subjects() };
      else if (path.endsWith('/invoice-titles')) data = { data: INVOICE_TITLES };
      else if (path.endsWith('/claims') || path.endsWith('/approvals') || path.endsWith('/claims/991')) data = { items: [claim()], item: claim(), count: 1 };
      await route.fulfill({ json: data });
    });
    const page = await context.newPage(); lastPage = page; page.setDefaultTimeout(15000); page.on('pageerror', error => errors.push(error.message));
    page.on('console', message => { if (message.type() === 'error') diagnostics.push(message.text()); });
    page.on('requestfailed', request => diagnostics.push(`${request.url()} ${request.failure()?.errorText}`));
    page.on('dialog', dialog => dialog.accept());
    const openSettings = () => page.goto(origin + '/maijie-expense/settings/?settingsTab=info&catalog=expense-categories');
    await openSettings();
    if (width === 390) {
      await page.getByRole('heading', { name: '费用分类', exact: true }).waitFor();
      assert.equal(await page.getByRole('region', { name: '信息分类管理' }).count(), 0);
      await page.getByRole('button', { name: '添加分类', exact: true }).waitFor();
      if (artifacts) await page.screenshot({ animations: 'disabled', path: `${artifacts}/information-mobile.png` });
      await context.close(); continue;
    }
    const panel = page.getByRole('region', { name: '信息分类管理' });
    const dialog = page.getByRole('dialog', { name: '信息分类编辑', exact: true });
    const save = () => panel.getByRole('button', { name: '保存财务核算科目', exact: true });
    await panel.getByRole('table').waitFor();
    assert.equal(await panel.getByRole('navigation', { name: '信息分类目录' }).count(), 0);
    assert.match(page.url(), /catalog=accounting-subjects/);
    const groups = panel.getByRole('complementary', { name: '一级科目' });
    assert.equal(await groups.locator('button[aria-pressed]').count(), 18);
    const phone = panel.getByRole('row').filter({ has: page.getByRole('button', { name: '编辑差旅费-电话费', exact: true }) });
    assert.equal(await phone.locator('td').nth(1).innerText(), '电话费');
    const travel = panel.getByRole('row').filter({ has: page.getByRole('button', { name: '编辑差旅费-跨区交通费', exact: true }) });
    assert.match(await travel.locator('td').nth(1).innerText(), /飞机/);
    assert.equal(await save().isDisabled(), true);
    const search = panel.getByRole('textbox', { name: '搜索二级科目', exact: true });
    await search.fill('不存在的项目'); await panel.getByText('没有匹配的二级科目，请调整搜索或筛选。', { exact: true }).waitFor();
    await search.clear();
    const layout = await panel.evaluate(el => ({ width: el.clientWidth, scroll: el.scrollWidth, pageWidth: document.documentElement.clientWidth, pageScroll: document.documentElement.scrollWidth }));
    assert.ok(layout.scroll <= layout.width + 1 && layout.pageScroll <= layout.pageWidth + 1, JSON.stringify(layout));
    if (artifacts) await page.screenshot({ animations: 'disabled', path: `${artifacts}/subjects-${width}.png` });
    const addGroup = panel.getByRole('button', { name: '新增一级科目', exact: true });
    const discard = page.getByRole('alertdialog', { name: '是否放弃修改' });
    await addGroup.click(); await dialog.getByLabel('一级科目名称', { exact: true }).fill('临时分组');
    const formBox = await dialog.locator('form').boundingBox();
    await page.mouse.move(formBox.x + 15, formBox.y + 15); await page.mouse.down(); await page.mouse.move(4, 4); await page.mouse.up();
    assert.equal(await dialog.isVisible(), true);
    await page.keyboard.press('Escape'); await discard.waitFor();
    await discard.getByRole('button', { name: '继续编辑' }).click(); await dialog.waitFor();
    assert.equal(await dialog.getByLabel('一级科目名称', { exact: true }).inputValue(), '临时分组');
    await dialog.getByRole('button', { name: '取消', exact: true }).click(); await discard.getByRole('button', { name: '确认放弃' }).click();
    await dialog.waitFor({ state: 'hidden' }); assert.equal(await addGroup.evaluate(el => el === document.activeElement), true);
    await panel.getByRole('button', { name: '新增科目', exact: true }).click();
    await dialog.getByLabel('二级科目名称', { exact: true }).fill('测试通信费');
    if (artifacts) await page.screenshot({ animations: 'disabled', path: `${artifacts}/new-subject-${width}.png` });
    await dialog.getByRole('button', { name: '确定', exact: true }).click();
    const added = panel.getByRole('row').filter({ has: page.getByRole('button', { name: '编辑测试通信费', exact: true }) });
    assert.equal(await added.locator('td').nth(1).innerText(), '测试通信费');
    failure = 500; await save().click(); await panel.getByRole('alert').filter({ hasText: '模拟保存失败' }).waitFor();
    assert.equal(await added.count(), 1);
    failure = 0; hold = true; await save().click();
    await page.waitForFunction(() => [...document.querySelectorAll('button')].some(el => el.textContent.includes('保存财务核算科目') && el.disabled));
    release(); await panel.getByLabel('未保存', { exact: true }).waitFor({ state: 'hidden' });
    const picker = page.getByRole('dialog', { name: '费用分类选择', exact: true });
    const edit = () => panel.getByRole('button', { name: '编辑测试通信费', exact: true }).click();
    await edit(); await dialog.getByRole('button', { name: '费用分类', exact: true }).click();
    const input = picker.getByRole('combobox', { name: '搜索费用分类' });
    const options = picker.getByRole('option');
    const categoryCount = state['expense-categories'].data.items.length;
    assert.equal(await input.evaluate(el => el === document.activeElement), true);
    assert.equal(await picker.getByRole('navigation').count(), 0);
    assert.equal(await picker.getByRole('group').count(), 0);
    assert.equal(await options.count(), categoryCount);
    if (artifacts) await page.screenshot({ animations: 'disabled', path: `${artifacts}/category-picker-${width}.png` });
    await input.fill('不存在的费用分类');
    assert.equal(await options.count(), 0);
    await picker.getByRole('status').filter({ hasText: '没有匹配的费用分类' }).waitFor();
    await input.clear();
    assert.equal(await options.count(), categoryCount);
    await input.fill('飞机'); await picker.getByRole('option', { name: /^飞机/ }).click();
    await input.fill('火车'); await input.press('ArrowDown'); await input.press('Enter');
    await input.clear();
    assert.equal(await picker.getByRole('option', { selected: true }).count(), 3);
    assert.equal(await picker.getByRole('listbox').getAttribute('aria-multiselectable'), 'true');
    await page.keyboard.press('Escape'); await picker.waitFor({ state: 'hidden' });
    assert.equal(await dialog.getByRole('button', { name: '费用分类', exact: true }).evaluate(el => el === document.activeElement), true);
    await dialog.getByRole('button', { name: '确定', exact: true }).click(); await save().click();
    await panel.getByLabel('未保存', { exact: true }).waitFor({ state: 'hidden' });
    assert.equal(subjects().expenseAccountingSubjectDefaults['飞机'], '测试通信费');
    assert.equal(subjects().expenseAccountingSubjectDefaults['测试通信费'], '测试通信费');
    await edit(); await dialog.getByRole('button', { name: '费用分类', exact: true }).click();
    await picker.getByRole('button', { name: '清空关联', exact: true }).click();
    await picker.getByRole('button', { name: '完成选择', exact: true }).click(); await dialog.getByRole('button', { name: '确定', exact: true }).click();
    await dialog.getByRole('alert').filter({ hasText: '至少需要一个费用分类' }).waitFor();
    await dialog.getByRole('button', { name: '费用分类', exact: true }).click();
    await picker.getByRole('combobox').fill('测试通信费');
    await picker.getByRole('option', { name: /^测试通信费/ }).click();
    await picker.getByRole('button', { name: '完成选择', exact: true }).click();
    await dialog.getByRole('button', { name: '确定', exact: true }).click();
    failure = 409; await save().click(); await panel.getByRole('alert').filter({ hasText: '其他管理员' }).waitFor();
    assert.equal(await save().isDisabled(), true);
    await panel.getByRole('button', { name: '重新加载', exact: true }).click(); await discard.getByRole('button', { name: '继续编辑' }).click();
    assert.equal(await added.locator('td').nth(1).innerText(), '测试通信费');
    failure = 0;
    await panel.getByRole('button', { name: '重新加载', exact: true }).click(); await discard.getByRole('button', { name: '确认放弃' }).click();
    await panel.getByRole('table').waitFor();
    assert.match(await added.locator('td').nth(1).innerText(), /飞机/);
    const beforeAddCount = state['accounting-subjects'].data.items.length;
    await panel.getByRole('button', { name: '新增分类', exact: true }).click();
    await dialog.getByLabel('费用分类名称', { exact: true }).fill('补充通信费');
    await dialog.getByRole('button', { name: '所属二级科目', exact: true }).click();
    const subjectPicker = page.getByRole('dialog', { name: '所属二级科目选择', exact: true });
    await subjectPicker.getByRole('combobox').fill('测试通信费');
    await subjectPicker.getByRole('option', { name: '测试通信费', exact: true }).click();
    if (artifacts) await page.screenshot({ animations: 'disabled', path: `${artifacts}/new-category-${width}.png` });
    await dialog.getByRole('button', { name: '确定', exact: true }).click();
    assert.match(await added.locator('td').nth(1).innerText(), /补充通信费/);
    await save().click(); await panel.getByLabel('未保存', { exact: true }).waitFor({ state: 'hidden' });
    assert.equal(state['accounting-subjects'].data.items.length, beforeAddCount);
    assert.equal(subjects().expenseAccountingSubjectDefaults['补充通信费'], '测试通信费');
    assert.equal(subjects().expenseAccountingSubjectDefaults['测试通信费'], '测试通信费');
    await panel.getByRole('button', { name: '删除测试通信费', exact: true }).click();
    await page.getByRole('button', { name: '确认删除', exact: true }).click(); await save().click();
    await panel.getByLabel('未保存', { exact: true }).waitFor({ state: 'hidden' });
    assert.equal(await added.count(), 0);
    // The new API's leaf is usable in application and review and keeps amounts intact.
    await page.goto(origin + '/maijie-expense/documents/');
    await page.getByRole('button', { name: '打开INFO-TEST详情', exact: true }).click();
    const category = page.getByRole('button', { name: '第1条费用的费用类型', exact: true });
    await category.click();
    const menu = page.getByRole('dialog', { name: '第1条费用的费用类型选择', exact: true });
    await menu.getByRole('combobox').fill('电话费');
    await menu.getByRole('combobox').press('ArrowDown'); await menu.getByRole('combobox').press('Enter');
    assert.match(await category.innerText(), /电话费/);
    assert.match(await page.getByRole('button', { name: '第1条费用的财务核算科目', exact: true }).innerText(), /差旅费-电话费/);
    await page.getByRole('button', { name: '保存草稿', exact: true }).click();
    await page.waitForFunction(() => [...document.querySelectorAll('button')].some(el => el.textContent.includes('保存草稿') && !el.disabled));
    assert.equal(stored.items[0].category, '电话费'); assert.equal(Number(stored.items[0].amount), 10);
    approval = true; stored.items[0].category = '飞机'; stored.items[0].accountingSubject = '差旅费-跨区交通费';
    await page.goto(origin + '/maijie-expense/approvals/');
    await page.getByRole('button', { name: '打开INFO-TEST审批详情', exact: true }).click();
    await page.getByRole('button', { name: '查看飞机费用详情', exact: true }).click();
    await page.getByRole('button', { name: '修改第1条费用的财务核算科目', exact: true }).click();
    const subjectEditor = page.getByRole('dialog', { name: '修改财务核算科目', exact: true });
    await subjectEditor.getByRole('button', { name: '财务核算科目', exact: true }).click();
    const subjectMenu = page.getByRole('dialog', { name: '财务核算科目选择', exact: true });
    await subjectMenu.getByRole('combobox').fill('电话费');
    if (artifacts) await page.screenshot({ animations: 'disabled', path: `${artifacts}/phone-review-${width}.png` });
    await subjectMenu.getByRole('option', { name: '电话费', exact: true }).click();
    await subjectEditor.getByRole('button', { name: '保存此项', exact: true }).click(); await subjectEditor.waitFor({ state: 'detached' });
    assert.equal(stored.items[0].category, '电话费'); assert.equal(stored.items[0].accountingSubject, '差旅费-电话费');
    assert.equal(Number(stored.items[0].amount), 10);
    // Missing capabilities cannot fake persistence; access errors stay visible.
    createVersion = 0; await openSettings();
    await panel.getByRole('button', { name: '新增科目', exact: true }).click();
    await dialog.getByLabel('二级科目名称', { exact: true }).fill('待发布科目');
    await dialog.getByRole('button', { name: '确定', exact: true }).click();
    await panel.getByRole('status').filter({ hasText: '新增科目及费用分类已保留' }).waitFor();
    assert.equal(await save().isDisabled(), true);
    createVersion = 1;
    mode = 404; await openSettings(); await panel.getByRole('status').filter({ hasText: '配套后端发布后可保存' }).waitFor();
    await addGroup.click(); await dialog.getByLabel('一级科目名称', { exact: true }).fill('预览组'); await dialog.getByRole('button', { name: '确定', exact: true }).click();
    assert.equal(await save().isDisabled(), true);
    for (mode of [403, 503]) { await openSettings(); await panel.getByRole('alert').waitFor(); assert.equal(await panel.getByRole('table').count(), 0); }
    assert.ok(writes >= 5);
    await context.close();
  }
  assert.deepEqual(errors, []);
  console.log('Information catalogs passed: subject-only settings, default creation, supplementary categories, required classification, existing links, save/retry/conflict/delete, keyboard and modal guards, application/review phone leaf saves, desktop 1440/1024 and mobile preservation.');
} catch (error) { console.error('Browser page errors:', errors, 'Diagnostics:', diagnostics, 'URL:', lastPage?.url()); if (artifacts && lastPage && !lastPage.isClosed()) await lastPage.screenshot({ path: `${artifacts}/information-failure.png`, fullPage: true }); throw error; }
finally { await browser.close(); }
