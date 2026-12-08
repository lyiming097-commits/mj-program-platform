import assert from 'node:assert/strict';
import { createRequire } from 'node:module';
import { mkdir } from 'node:fs/promises';
import { EXPENSE_CATEGORY_DEFINITIONS, INVOICE_TITLES } from '../src/data/expenseSeed.js';

const { chromium } = createRequire(import.meta.url)(process.env.PLAYWRIGHT_MODULE || 'playwright');
const origin = process.env.EXPENSE_TEST_ORIGIN || 'http://127.0.0.1:22002';
const artifacts = process.env.EXPENSE_TEST_ARTIFACT_DIR;
if (artifacts) await mkdir(artifacts, { recursive: true });
const browser = await chromium.launch({ headless: true, executablePath: process.env.CHROMIUM_PATH,
  args: ['--no-proxy-server', '--host-resolver-rules=MAP * ~NOTFOUND, EXCLUDE 127.0.0.1'] });
const session = { sessionId: 'return-notice-fixture', userId: 'notice-applicant', name: '申请人', canUseSystemAdmin: true, canManageApp: true,
  expenseDateRangeVersion: 1, expenseRecipientsVersion: 1, expenseAttributionVersion: 1, invoiceTaxRulesVersion: 3, expenseMatterGroupsVersion: 1 };
const department = { deptId: 'notice-dept', name: '业务二组', managerUserIds: [session.userId] };
const opinion = '请核对本次出差的实际出行日期，并补充完整的客户拜访说明。该条退回仅填写审批意见，没有标记费用明细问题。';
const errors = [];
let activePage;

function makeClaim(id, status = 'approving') {
  return { id: `notice-${id}`, recordId: id, revision: 1, claimNumber: `NOTICE-${id}`, status, canEdit: status === 'returned',
    reason: `客户拜访报销 ${id}`, company: INVOICE_TITLES[0].name, companyId: INVOICE_TITLES[0].id,
    applicant: session.name, applicantId: session.userId, department: department.name,
    bearer: session.name, bearerId: session.userId, bearerDepartment: department.name, bearerDepartmentId: department.deptId,
    recipient: session.name, recipientId: session.userId, recipients: [{ id: session.userId, name: session.name }],
    expenseStartDate: '2026-11-17', expenseEndDate: '2026-11-17', travelDays: 1,
    date: '2026-11-18', updatedAt: '2026-11-18T01:00:00Z', amount: 106, invoiceCount: 1, documentType: '普通报销单',
    currentNode: status === 'returned' ? '申请人补充材料' : '部门负责人', nodeHint: '',
    returnNote: status === 'returned' ? opinion : '', returnItems: [], returnFromNode: status === 'returned' ? '部门负责人' : '',
    comments: [], timeline: [], matterGroups: [], items: [{ id: `line-${id}`, stableId: `line-${id}`, category: '办公费', description: '办公用品',
      amount: 106, invoiceAmount: 106, date: '2026-11-17', expenseAttribution: 'department', requiresInvoice: false,
      receiptFiles: [], supplementFiles: [], routeFiles: [] }] };
}

try {
  for (const width of [1440, 1024, 390]) {
    // No returned claim is present on the unfiltered first page.
    const claims = [...Array.from({ length: 20 }, (_, i) => makeClaim(i + 1)),
      ...Array.from({ length: 22 }, (_, i) => makeClaim(i + 21, 'returned'))];
    claims[21].returnItems = [{ id: 'item:line-22', label: '第1条费用', note: '票据有误' }];
    claims[22].returnNote = ''; claims[22].nodeHint = '历史退回意见：请补全行程';
    claims.push({ ...makeClaim(43, 'finance'), returnNote: '请上一位财务复核金额', currentNode: '财务初审' });
    claims.push({ ...makeClaim(44, 'completed'), returnNote: '历史退回意见不应继续提醒' });
    const context = await browser.newContext({ viewport: { width, height: width < 768 ? 844 : 960 } });
    await context.addInitScript(value => sessionStorage.setItem('mj_program_login_session', JSON.stringify(value)), session);
    let countError = false;
    let saves = 0;
    const requests = [];
    await context.route('**/api/**', async route => {
      const request = route.request(), url = new URL(request.url()), path = url.pathname;
      let data = { ok: true, items: [], data: [], count: 0, total: 0, page: 1, pages: 1 };
      if (path === '/api/auth/session/validate' || path === '/api/maijie-expense/session/') data = { ok: true, ...session };
      if (path.endsWith('/directory')) data = { ok: true, employees: [{ userId: session.userId, name: session.name, departments: [department] }], departments: [department], orgRevision: 1 };
      if (path.endsWith('/expense-categories')) data = { ok: true, data: EXPENSE_CATEGORY_DEFINITIONS, revision: 1 };
      if (path.endsWith('/invoice-titles')) data = { ok: true, data: INVOICE_TITLES, revision: 1 };
      if (path === '/api/maijie-expense/claims' || path.endsWith('/cc')) {
        requests.push(url.searchParams);
        if (countError && url.search === '?status=returned&page=1') return route.fulfill({ status: 503, json: { message: '模拟统计暂时不可用' } });
        const status = url.searchParams.get('status'), query = url.searchParams.get('query');
        const filtered = claims.filter(claim => (!status || claim.status === status) && (!query || claim.claimNumber.includes(query)));
        const pages = Math.max(1, Math.ceil(filtered.length / 20));
        const page = Math.min(pages, Number(url.searchParams.get('page') || 1));
        data = { ok: true, items: filtered.slice((page - 1) * 20, page * 20), count: filtered.length, pages, page,
          canView: true, unreadCount: 0, filterOptions: { nodes: ['部门负责人', '申请人补充材料', '财务初审'] } };
      }
      if (/\/claims\/\d+$/.test(path)) data = { ok: true, item: claims.find(claim => claim.recordId === Number(path.split('/').at(-1))) };
      if (path.endsWith('/claims/save')) {
        const payload = JSON.parse(request.postData().match(/name="payload"\r?\n\r?\n([\s\S]*?)\r?\n--/)[1]);
        const index = claims.findIndex(claim => claim.id === payload.id || claim.recordId === payload.recordId);
        assert.ok(index >= 0);
        claims[index] = { ...claims[index], ...payload, status: 'returned', returnNote: opinion, returnItems: [],
          revision: claims[index].revision + 1, updatedAt: '2026-11-18T02:00:00Z' };
        data = { ok: true, item: claims[index] }; saves++;
      } else if (request.method() !== 'GET' && path !== '/api/auth/session/validate') {
        throw new Error(`Unexpected write: ${request.method()} ${path}`);
      }
      await route.fulfill({ json: data });
    });
    const page = await context.newPage(); activePage = page;
    page.setDefaultTimeout(12000); page.on('pageerror', error => errors.push(error.message));
    await page.goto(origin + '/maijie-expense/documents/');
    const table = page.getByRole('table', { name: '我的报销单', exact: true });
    await table.getByRole('button', { name: '打开NOTICE-1详情', exact: true }).waitFor();
    const navigation = page.getByRole('navigation', { name: '主导航', exact: true }).filter({ visible: true });
    const notice = page.getByRole('status').filter({ hasText: '笔报销单被退回' });
    if (width < 768) {
      assert.equal(await notice.count(), 0);
      await page.getByRole('button', { name: '打开导航菜单', exact: true }).click();
      assert.equal((await navigation.getByRole('button', { name: '我的单据', exact: true }).innerText()).trim(), '我的单据');
      await navigation.getByRole('button', { name: '我的单据', exact: true }).click();
      await page.getByRole('button', { name: '筛选状态', exact: true }).click();
      await page.getByRole('option', { name: '已退回', exact: true }).click();
      await table.getByRole('button', { name: '打开NOTICE-21详情', exact: true }).waitFor();
      assert.equal(await table.getByText('退回意见：' + opinion, { exact: true }).count(), 0);
      await table.getByRole('button', { name: '打开NOTICE-21详情', exact: true }).click();
      await page.getByRole('heading', { name: '报销基础信息', exact: true }).waitFor();
      assert.equal(await page.getByRole('status', { name: '退回意见', exact: true }).count(), 0);
      console.log('PASS 390: original mobile menu, list and editing layout preserved');
      await context.close(); continue;
    }
    await navigation.getByRole('button', { name: '我的单据 待修改 22', exact: true }).waitFor();
    assert.match(await notice.innerText(), /22/);
    assert.equal(await table.getByText('退回待修改', { exact: true }).count(), 0);
    await page.getByRole('searchbox', { name: '搜索我的报销单', exact: true }).fill('NOTICE-1');
    await page.waitForResponse(response => response.url().includes('query=NOTICE-1'));
    assert.match(await notice.innerText(), /22/);
    await page.getByRole('button', { name: '查看待修改', exact: true }).click();
    await table.getByRole('button', { name: '打开NOTICE-21详情', exact: true }).waitFor();
    assert.equal(await page.getByRole('searchbox', { name: '搜索我的报销单', exact: true }).inputValue(), '');
    assert.equal(await table.getByText('退回待修改', { exact: true }).filter({ visible: true }).count(), 20);
    const returnedRow = table.getByRole('row').filter({ hasText: 'NOTICE-21' });
    assert.equal(await returnedRow.getByText('退回意见：' + opinion, { exact: true }).getAttribute('title'), '退回意见：' + opinion);
    assert.equal(await returnedRow.getByText('需修改', { exact: true }).count(), 0);
    assert.match(await table.getByRole('row').filter({ hasText: 'NOTICE-22' }).innerText(), /需修改 1 项/);
    assert.match(await table.getByRole('row').filter({ hasText: 'NOTICE-23' }).innerText(), /历史退回意见：请补全行程/);
    if (artifacts) await page.screenshot({ path: `${artifacts}/returned-list-${width}.png` });
    await returnedRow.getByRole('button', { name: '打开NOTICE-21详情', exact: true }).focus();
    await page.keyboard.press('Enter');
    const editorNotice = page.getByRole('status', { name: '退回意见', exact: true });
    await editorNotice.waitFor();
    assert.ok((await editorNotice.innerText()).includes(opinion));
    if (artifacts) await page.screenshot({ path: `${artifacts}/returned-edit-${width}.png` });
    await page.getByRole('button', { name: '保存草稿', exact: true }).click();
    await page.getByText('草稿已保存', { exact: true }).first().waitFor();
    assert.equal(saves, 1);
    await navigation.getByRole('button', { name: '我的单据 待修改 22', exact: true }).waitFor();
    await navigation.getByRole('button', { name: '我的单据 待修改 22', exact: true }).click();
    await page.getByRole('searchbox', { name: '搜索我的报销单', exact: true }).fill('NOTICE-43');
    await table.getByText('退回重审中', { exact: true }).waitFor();
    assert.match(await table.innerText(), /请上一位财务复核金额/);
    await page.getByRole('searchbox', { name: '搜索我的报销单', exact: true }).fill('NOTICE-44');
    await table.getByRole('button', { name: '打开NOTICE-44详情', exact: true }).waitFor();
    assert.equal(await table.getByText('退回重审中', { exact: true }).count(), 0);
    assert.equal(await table.getByText(/历史退回意见不应继续提醒/).count(), 0);
    console.log(`PASS ${width}: global paginated count, clear filters, unmarked opinion, keyboard editing, draft retention and previous-node return`);

    countError = true;
    await page.evaluate(() => window.dispatchEvent(new Event('focus')));
    await page.getByRole('button', { name: '重试退回提醒', exact: true }).waitFor();
    assert.match(await notice.innerText(), /22/);
    countError = false;
    // Simulate the server after resubmission; no real approval or submit is sent.
    for (const claim of claims) if (claim.status === 'returned') { claim.status = 'approving'; claim.canEdit = false; claim.returnNote = ''; claim.returnItems = []; }
    await page.getByRole('button', { name: '重试退回提醒', exact: true }).click();
    await navigation.getByRole('button', { name: '我的单据', exact: true }).waitFor();
    assert.equal(await notice.count(), 0);
    assert.equal(await page.getByRole('button', { name: '重试退回提醒', exact: true }).count(), 0);
    await navigation.getByRole('button', { name: '抄送给我', exact: true }).click();
    await page.getByRole('heading', { name: '抄送给我', exact: true }).waitFor();
    assert.equal(await notice.count(), 0);
    assert.equal(await page.getByRole('button', { name: '查看待修改', exact: true }).count(), 0);
    assert.ok(requests.some(params => params.get('status') === 'returned' && !params.has('query')));
    console.log(`PASS ${width}: count failure remains explicit, retry clears resolved notices, CC layout unchanged`);
    await context.close();
  }
  assert.deepEqual(errors, []);
} catch (error) {
  console.error(error);
  if (activePage && !activePage.isClosed() && artifacts) await activePage.screenshot({ path: `${artifacts}/failure.png` }).catch(() => {});
  throw error;
} finally { await browser.close(); }
console.log('All APIs mocked; no production records read or changed.');
