import assert from 'node:assert/strict';
import { createRequire } from 'node:module';
import { mkdir } from 'node:fs/promises';
import { resolve } from 'node:path';
import { EXPENSE_CATEGORY_DEFINITIONS, INVOICE_TITLES } from '../src/data/expenseSeed.js';

const require = createRequire(import.meta.url);
const { chromium } = require(process.env.PLAYWRIGHT_MODULE || 'playwright');
const origin = process.env.EXPENSE_TEST_ORIGIN || 'http://127.0.0.1:17912';
const artifacts = process.env.EXPENSE_TEST_ARTIFACT_DIR;
const session = { sessionId: 'isolated-detail-sort', userId: 'isolated-reviewer', name: '明细验证员', canUseSystemAdmin: true, canManageApp: true };
const department = { deptId: 'isolated-detail-dept', name: '隔离验证组' };
const item = (index, category, date) => ({
  id: `detail-item-${index}`, description: `费用-${index}`, category, date, invoiceDate: '2026-12-31',
  amount: 100, invoiceAmount: 100, deductibleTax: 0, invoiceType: '增值税电子普通发票', invoiceNo: `INV-${index}`,
  receiptFiles: [{ id: `file-${index}`, name: `附件-${index}.txt`, available: false }],
});
const items = [
  ...Array.from({ length: 22 }, (_, i) => item(i + 1, '办公费', `2026-10-${String(22 - i).padStart(2, '0')}`)),
  item(23, '交通费', '2026-10-05'), item(24, '住宿费', '2026-10-05'),
  item(25, '', ''), item(26, '交通费', 'invalid-date'),
];
items.forEach((item, index) => { item.expenseAttribution = index < 22 ? 'department' : index === 22 ? 'project' : index === 23 ? 'after_sales' : ''; });
items[22].projectName = '隔离项目完整名称';
items[0].deductibleTax = 0.1;
items[1].deductibleTax = '0.20';
items[21].deductibleTax = 9;
items[22].deductibleTax = 5.67;
items[23].deductibleTax = null;
items[23].deductionStatusCode = 'pending';
items[24].deductibleTax = undefined;
const claim = {
  id: 'filter-sort-claim', recordId: 992, revision: 1, claimNumber: 'ISOLATED-FILTER-SORT', status: 'approving',
  reason: '费用明细筛选与排序验证', company: INVOICE_TITLES[0].name, companyId: String(INVOICE_TITLES[0].id),
  applicant: session.name, applicantId: session.userId, bearer: session.name, bearerId: session.userId,
  department: department.name, bearerDepartment: department.name, bearerDepartmentId: department.deptId,
  recipient: session.name, recipientId: session.userId, date: '2026-11-12', amount: 2600, items, deductibleTax: 999,
  canApprove: true, currentNode: '部门负责人审批', currentNodeId: 'test-node', submissionRound: 1,
  timeline: [
    { id: 'apply', label: '报销申请', state: 'done', owner: session.name },
    { id: 'test-node', label: '部门负责人审批', state: 'current', owner: session.name },
    { id: 'finance-first', label: '财务初审', state: 'waiting', owner: '隔离财务初审员' },
    { id: 'finance-second', label: '财务复审', state: 'waiting', owner: '隔离财务复审员' },
    { id: 'payment', label: '付款确认', state: 'waiting', owner: '隔离付款确认员' },
    { id: 'cc', label: '审批结果抄送', state: 'waiting', owner: '未设置抄送人' },
    { id: 'complete', label: '完成', state: 'waiting', owner: '系统' },
  ],
  comments: [
    { role: '报销申请', author: session.name, type: '提交', time: '2026-11-12T00:00:00Z', submissionRound: 1,
      text: '隔离测试记录：费用与附件已逐项核对。此段较长说明用于验证审批意见换行以及独立滚动时的布局。' },
    { role: '部门负责人审批', author: '隔离历史审批员', type: '退回', time: '2026-11-11T00:00:00Z', submissionRound: 0, text: '隔离历史审批记录' },
  ],
};
const secondClaim = { ...claim, id: 'filter-sort-second', recordId: 993, claimNumber: 'ISOLATED-SECOND',
  items: [{ ...item(27, '住宿费', '2026-10-01'), description: '' }], amount: 100 };
const original = Array.from({ length: 26 }, (_, i) => i + 1);
// Day 5 has three items; blank and invalid dates remain last in either direction.
const ascending = [22, 21, 20, 19, 18, 23, 24, 17, 16, 15, 14, 13, 12, 11, 10, 9, 8, 7, 6, 5, 4, 3, 2, 1, 25, 26];
const descending = [1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15, 16, 17, 18, 23, 24, 19, 20, 21, 22, 25, 26];
const errors = [];
const mutations = [];
const browser = await chromium.launch({ executablePath: process.env.CHROMIUM_PATH, headless: true, args: ['--no-proxy-server', '--host-resolver-rules=MAP * ~NOTFOUND, EXCLUDE 127.0.0.1'] });
try {
  if (artifacts) await mkdir(artifacts, { recursive: true });
  for (const width of (process.env.EXPENSE_TEST_WIDTHS || '1920,1440,1024,390').split(',').map(Number)) {
    const context = await browser.newContext({ viewport: { width, height: width === 390 ? 844 : width === 1024 ? 768 : 960 } });
    await context.addInitScript(value => sessionStorage.setItem('mj_program_login_session', JSON.stringify(value)), session);
    await context.route('**/api/**', async route => {
      const path = new URL(route.request().url()).pathname;
      let data = { ok: true, items: [], data: [], count: 0, total: 0, unreadCount: 0 };
      if (['/api/auth/session/validate', '/api/maijie-expense/session/'].includes(path)) data = { ok: true, ...session };
      if (path.endsWith('/directory')) data = { ok: true, employees: [{ userId: session.userId, name: session.name, departments: [department] }], departments: [department], orgRevision: 1 };
      if (path.endsWith('/expense-categories')) data = { ok: true, data: EXPENSE_CATEGORY_DEFINITIONS, revision: 1 };
      if (path.endsWith('/invoice-titles')) data = { ok: true, data: INVOICE_TITLES, revision: 1 };
      if (['/api/maijie-expense/claims', '/api/maijie-expense/approvals'].includes(path)) data = { ok: true, items: [claim, secondClaim], count: 2, total: 2, pendingCount: 2 };
      if (path === '/api/maijie-expense/claims/992') data = { ok: true, item: claim };
      if (path === '/api/maijie-expense/claims/993') data = { ok: true, item: secondClaim };
      if (path.startsWith('/api/maijie-expense/') && !['GET', 'HEAD'].includes(route.request().method()) && !path.endsWith('/session/')) mutations.push(path);
      await route.fulfill({ json: data });
    });
    const page = await context.newPage();
    page.setDefaultTimeout(10000);
    page.on('pageerror', error => errors.push(error.message));
    await page.goto(origin + '/maijie-expense/');
    await page.getByRole('button', { name: '确认申请信息，开始上传', exact: true }).waitFor({ timeout: 30000 });
    const navigate = async name => {
      if (page.viewportSize().width < 768) await page.getByRole('button', { name: '打开导航菜单', exact: true }).click();
      await page.getByRole('navigation', { name: '主导航', exact: true }).getByRole('button', { name: new RegExp(`^${name}`) }).filter({ visible: true }).click();
    };
    const open = async (number = claim.claimNumber, approval = true) => {
      await page.getByRole('button', { name: `打开${number}${approval ? '审批' : ''}详情`, exact: true }).click();
      await page.getByRole('table', { name: '费用与发票明细', exact: true }).waitFor();
    };
    const close = async () => {
      await page.getByRole('button', { name: '关闭详情', exact: true }).click();
      await page.getByRole('table', { name: '费用与发票明细', exact: true }).waitFor({ state: 'hidden' });
    };
    const table = page.getByRole('table', { name: '费用与发票明细', exact: true });
    const pagination = page.getByRole('navigation', { name: '单据费用明细分页', exact: true });
    const category = page.getByRole('combobox', { name: '筛选费用分类', exact: true });
    const attribution = page.getByRole('combobox', { name: '筛选费用归属', exact: true });
    const sort = page.getByRole('button', { name: /^费用发生日期：/ });
    const taxSummary = page.getByRole('group', { name: '可抵扣税额合计', exact: true });
    const expectTaxSummary = async (amount = '¥14.97', pending = true) => {
      assert.equal(await taxSummary.locator('strong').innerText(), amount, 'summary sums every original line, including off-page taxes, instead of the stored claim total');
      assert.equal(await taxSummary.getByText('1 笔待确认', { exact: true }).count(), pending ? 1 : 0);
    };
    const rowIds = () => table.locator('tbody tr td small[title^="INV-"]').allTextContents().then(values => values.map(text => Number(text.replace('INV-', ''))));
    const expectPage = async expected => {
      await page.waitForFunction(({ expected }) => {
        const table = [...document.querySelectorAll('table')].find(el => el.querySelector('caption')?.textContent === '费用与发票明细');
        const actual = [...(table?.querySelectorAll('tbody tr td small[title^="INV-"]') || [])].map(el => Number(el.textContent.replace('INV-', '')));
        return JSON.stringify(actual) === JSON.stringify(expected);
      }, { expected });
      assert.deepEqual(await rowIds(), expected);
      if (page.viewportSize().width >= 768) await expectTaxSummary(expected.length === 1 && expected[0] === 27 ? '¥0.00' : '¥14.97', expected[0] !== 27);
    };
    const expectOrder = async expected => {
      await expectPage(expected.slice(0, 20));
      if (expected.length > 20) {
        await pagination.getByRole('button', { name: '下一页', exact: true }).click();
        await expectPage(expected.slice(20));
      }
    };
    await navigate('待我审批');
    await open();
    await expectPage(original.slice(0, 20));
    assert.equal(await table.locator('thead th').count(), width < 768 ? 8 : 12);
    if (width >= 768) {
      assert.match(await table.locator('thead th').nth(1).innerText(), /费用归属/);
      assert.equal(await table.locator('tbody tr').first().locator('td').nth(1).innerText(), '部门费用');
      assert.match(await table.locator('thead th').nth(2).innerText(), /费用类型/);
      assert.match(await table.locator('thead th').nth(3).innerText(), /费用说明/);
      assert.equal(await table.locator('tbody tr').first().locator('td').nth(3).innerText(), '费用-1');
      assert.equal(await table.locator('tbody tr').first().locator('td').nth(2).innerText(), '办公费');
    }
    if (width < 768) {
      assert.equal(await taxSummary.count(), 0, 'mobile overview is unchanged');
      assert.equal(await category.count(), 0);
      assert.equal(await attribution.count(), 0);
      assert.equal(await sort.count(), 0);
      await expectOrder(original);
      assert.ok(await page.locator('.expense-detail-body').evaluate(el => el.scrollWidth <= el.clientWidth + 1), 'the mobile body is not stretched horizontally by the wide expense table');
      await page.locator('.expense-detail-body').evaluate(el => { el.scrollTop = 0; });
      await page.evaluate(() => Promise.all(document.getAnimations().filter(animation => animation.effect?.getTiming().iterations !== Infinity).map(animation => animation.finished.catch(() => {}))));
      await page.waitForFunction(() => {
        const summary = document.querySelector('.expense-detail-summary').getBoundingClientRect();
        const header = document.querySelector('.expense-detail-header').getBoundingClientRect();
        return summary.top >= header.bottom && summary.bottom <= window.innerHeight && summary.left >= 0 && summary.right <= window.innerWidth;
      });
      if (artifacts) await page.screenshot({ path: resolve(artifacts, `detail-${width}.png`) });
      await context.close();
      console.log(`PASS ${width}: mobile controls and original order unchanged.`);
      continue;
    }

    await page.evaluate(() => Promise.all(document.getAnimations().filter(animation => animation.effect?.getTiming().iterations !== Infinity).map(animation => animation.finished.catch(() => {}))));
    const workflow = page.getByRole('region', { name: '单据状态流转', exact: true });
    const overview = page.getByRole('region', { name: '报销概览', exact: true });
    const content = page.getByRole('region', { name: '单据明细内容', exact: true });
    const drawer = page.getByRole('dialog', { name: claim.reason, exact: true });
    const approvalColumn = page.locator('.expense-detail-approval-column');
    const expectSideBySide = async () => {
      const left = await overview.boundingBox(), right = await approvalColumn.boundingBox();
      assert.ok(right.x >= left.x + left.width && Math.abs(right.y - left.y) < 2, 'approval stays to the right of the overview');
      assert.ok(await page.locator('.expense-detail-body').evaluate(el => el.scrollWidth <= el.clientWidth + 1), 'only the expense table can overflow horizontally');
      assert.ok(await page.locator('.expense-detail-layout').evaluate(el => el.scrollHeight <= el.clientHeight + 1), 'desktop layout never pushes approval beneath the expenses');
    };
    assert.ok(Math.abs((await drawer.boundingBox()).width - width * 0.96) <= 1, 'details open at the wide default size');
    await expectSideBySide();
    const readingArea = content;
    const workflowY = (await workflow.boundingBox()).y;
    const overviewY = (await overview.boundingBox()).y;
    const amountBounds = await overview.getByText('¥2,600.00', { exact: true }).boundingBox();
    const taxBounds = await taxSummary.locator('strong').boundingBox();
    assert.ok(taxBounds.x > amountBounds.x && Math.abs(taxBounds.y - amountBounds.y) < 2, 'deductible tax sits beside the reimbursement total');
    assert.ok(await taxSummary.locator('strong').evaluate(el => el.scrollWidth <= el.clientWidth + 1), 'tax total is not clipped');
    if (artifacts) await page.screenshot({ animations: 'disabled', path: resolve(artifacts, `deductible-tax-summary-${width}.png`) });
    await readingArea.evaluate(el => { el.scrollTop = 600; });
    assert.ok(await readingArea.evaluate(el => el.scrollTop > 500), 'the expense reading area really scrolls');
    assert.ok(Math.abs((await workflow.boundingBox()).y - workflowY) < 2, 'workflow stays fixed while expenses scroll');
    assert.ok(Math.abs((await overview.boundingBox()).y - overviewY) < 2, 'claim overview stays fixed while expenses scroll');
    {
      const reviews = page.getByRole('region', { name: '审批记录与操作', exact: true });
      const heading = page.locator('.expense-detail-approval-flow-header');
      const headingY = (await heading.boundingBox()).y;
      await reviews.evaluate(el => { el.scrollTop = el.scrollHeight; });
      assert.ok(await reviews.evaluate(el => el.scrollTop > 0), 'long review history has its own scroll area');
      assert.equal(await readingArea.evaluate(el => el.scrollTop), 600, 'review scrolling does not move the expense list');
      assert.ok(Math.abs((await heading.boundingBox()).y - headingY) < 2, 'review heading stays fixed');
      await reviews.getByText('查看之前的审批记录', { exact: true }).click();
      await reviews.getByText(/隔离历史审批记录/).waitFor();
      assert.equal(await reviews.evaluate(el => el.scrollWidth > el.clientWidth + 1), false, 'review text wraps without horizontal overflow');
      await reviews.evaluate(el => { el.scrollTop = 0; });
      await page.getByRole('button', { name: '去完成核对', exact: true }).click();
      await page.waitForFunction(() => {
        const heading = [...document.querySelectorAll('summary h3')].find(el => el.textContent === '审批人信息核对');
        const area = document.querySelector('.expense-detail-main-scroll').getBoundingClientRect();
        const rect = heading.getBoundingClientRect();
        return rect.top >= area.top && rect.bottom <= area.bottom;
      });
      if (artifacts) await page.screenshot({ path: resolve(artifacts, `pinned-overview-${width}.png`) });
    }
    await readingArea.evaluate(el => { el.scrollTop = 0; });

    if (width >= 1200) {
      const handle = page.getByRole('separator', { name: '调整详情宽度', exact: true });
      const handleBox = await handle.boundingBox();
      const startX = handleBox.x + handleBox.width / 2;
      await page.mouse.move(startX, 400);
      await page.mouse.down();
      await page.mouse.move(width - 640, 400, { steps: 12 });
      await page.mouse.up();
      await expectSideBySide();
      assert.ok(Math.abs((await drawer.boundingBox()).width - 640) < 2, 'pointer resize reaches the minimum width');
      const reviews = page.getByRole('region', { name: '审批记录与操作', exact: true });
      const resizedOverviewY = (await overview.boundingBox()).y;
      await reviews.evaluate(el => { el.scrollTop = el.scrollHeight; });
      assert.ok(await reviews.evaluate(el => el.scrollTop > 0), 'narrow drawer can independently scroll to the final approval records');
      assert.ok(Math.abs((await overview.boundingBox()).y - resizedOverviewY) < 2, 'overview stays pinned after narrowing the drawer');
      const historyBounds = await page.getByText('查看之前的审批记录', { exact: true }).boundingBox();
      const reviewBounds = await reviews.boundingBox();
      assert.ok(historyBounds.y >= reviewBounds.y && historyBounds.y + historyBounds.height <= reviewBounds.y + reviewBounds.height, 'final history control is inside the right approval viewport');
      if (artifacts) await page.screenshot({ path: resolve(artifacts, 'resized-detail-640.png') });
      await reviews.evaluate(el => { el.scrollTop = 0; });
      const resizedBox = await handle.boundingBox();
      await page.mouse.move(resizedBox.x + resizedBox.width / 2, 400);
      await page.mouse.down();
      await page.mouse.move(startX, 400, { steps: 12 });
      await page.mouse.up();
      assert.equal(await page.getByRole('button', { name: '关闭详情', exact: true }).count(), 1, 'dragging keeps the detail open');
      await expectSideBySide();
      await handle.press('End');
      await page.setViewportSize({ width: 1024, height: 768 });
      await page.waitForFunction(() => Math.abs(document.querySelector('.expense-detail-drawer').getBoundingClientRect().width - innerWidth * 0.96) <= 1);
      await expectSideBySide();
      await page.setViewportSize({ width, height: 960 });
      await page.waitForFunction(() => Math.abs(document.querySelector('.expense-detail-drawer').getBoundingClientRect().width - innerWidth * 0.96) <= 1);
      await expectSideBySide();
    }

    await pagination.getByRole('button', { name: '下一页', exact: true }).click();
    await sort.focus();
    await page.keyboard.press('Enter');
    assert.equal(await table.locator('th[aria-sort]').getAttribute('aria-sort'), 'ascending');
    await expectOrder(ascending);
    await sort.click();
    assert.equal(await table.locator('th[aria-sort]').getAttribute('aria-sort'), 'descending');
    await expectOrder(descending);
    await sort.click();
    await expectOrder(original);

    // Attribution combines with classification and date ordering across all pages.
    await attribution.click();
    const attributionMenu = page.getByRole('listbox', { name: '筛选费用归属', exact: true });
    assert.deepEqual(await attributionMenu.getByRole('option').allTextContents().then(values => values.map(value => value.trim())), ['部门费用', '售后费用', '项目费用', '未填写']);
    await page.keyboard.press('Escape');
    assert.equal(await attribution.evaluate(el => el === document.activeElement), true);
    await attribution.press('ArrowDown');
    await page.keyboard.press('Home');
    await page.keyboard.press('Enter');
    await expectPage(original.slice(0, 20));
    await pagination.getByRole('button', { name: '下一页', exact: true }).click();
    await expectPage([21, 22]);
    await attribution.click();
    await attributionMenu.getByRole('option', { name: '项目费用', exact: true }).click();
    await expectPage([23]);
    assert.equal(await table.locator('tbody tr').first().locator('td').nth(1).innerText(), '项目费用 · 隔离项目完整名称');
    if (artifacts) await page.screenshot({ path: resolve(artifacts, `attribution-project-${width}.png`) });
    await category.click();
    await page.getByRole('listbox', { name: '筛选费用分类', exact: true }).getByRole('option', { name: '办公费', exact: true }).click();
    await expectPage([]);
    const emptyCell = table.getByRole('status');
    assert.equal(await emptyCell.innerText(), '没有符合筛选条件的费用');
    assert.equal(await emptyCell.getAttribute('colspan'), '12');
    await page.getByRole('button', { name: '清除费用分类筛选', exact: true }).click();
    await expectPage([23]);
    await attribution.click();
    await attributionMenu.getByRole('option', { name: '售后费用', exact: true }).click();
    await expectPage([24]);
    await attribution.click();
    await attributionMenu.getByRole('option', { name: '未填写', exact: true }).click();
    await expectPage([25, 26]);
    await sort.click();
    await expectPage([25, 26]);
    await sort.click();
    await expectPage([25, 26]);
    await sort.click();
    await page.getByRole('button', { name: '清除费用归属筛选', exact: true }).click();
    await expectPage(original.slice(0, 20));

    await category.click();
    assert.ok(await category.evaluate(el => el.getBoundingClientRect().top >= el.closest('.expense-detail-category-heading').firstElementChild.getBoundingClientRect().bottom), 'category label and filter occupy separate lines');
    const menu = page.getByRole('listbox', { name: '筛选费用分类', exact: true });
    assert.deepEqual(await menu.getByRole('option').allTextContents().then(values => values.map(value => value.trim())), ['办公费', '交通费', '住宿费', '未分类']);
    const bounds = await menu.boundingBox();
    assert.ok(bounds.x >= 0 && bounds.y >= 0 && bounds.x + bounds.width <= width && bounds.y + bounds.height <= page.viewportSize().height, 'menu stays inside viewport');
    if (artifacts) await page.screenshot({ path: resolve(artifacts, `category-menu-${width}.png`) });
    await page.keyboard.press('Escape');
    assert.equal(await category.evaluate(el => el === document.activeElement), true);
    await category.press('ArrowDown');
    await page.keyboard.press('Home');
    await page.keyboard.press('Enter');
    await expectPage(original.slice(0, 20));
    assert.ok((await pagination.locator('..').innerText()).includes('共 22 条'));
    await sort.click();
    await expectOrder([22, 21, 20, 19, 18, 17, 16, 15, 14, 13, 12, 11, 10, 9, 8, 7, 6, 5, 4, 3, 2, 1]);
    await pagination.getByRole('button', { name: '上一页', exact: true }).click();
    const first = table.locator('tbody tr').first();
    await first.getByRole('button', { name: '查看 1 个附件', exact: true }).click();
    await page.getByRole('dialog', { name: '办公费附件', exact: true }).getByText('附件-22.txt', { exact: true }).first().waitFor();
    await page.getByRole('button', { name: '关闭附件预览', exact: true }).click();
    await first.getByRole('button', { name: '标记第22条费用的问题', exact: true }).click();
    const issue = page.getByRole('dialog', { name: '标记费用问题', exact: true });
    await issue.getByText('第22条费用明细 · 办公费', { exact: true }).waitFor();
    await issue.getByRole('textbox').fill('核对第22条附件');
    await issue.getByRole('button', { name: '保存问题', exact: true }).click();
    await page.getByRole('button', { name: '清除费用分类筛选', exact: true }).click();
    await sort.click();
    await expectPage(descending.slice(0, 20));
    assert.equal(await table.getByText('问题：核对第22条附件', { exact: true }).count(), 0);
    await pagination.getByRole('button', { name: '下一页', exact: true }).click();
    const marked = table.locator('tbody tr').filter({ has: page.getByText('费用-22', { exact: true }) });
    await marked.getByText('问题：核对第22条附件', { exact: true }).waitFor();
    await marked.getByRole('button', { name: '修改第22条费用的问题', exact: true }).click();
    await page.getByRole('dialog', { name: '修改费用问题', exact: true }).getByRole('button', { name: '取消标记', exact: true }).click();

    await category.click();
    await menu.getByRole('option', { name: '交通费', exact: true }).click();
    await expectPage([23, 26]);
    await page.evaluate(() => { window.print = () => {}; });
    await page.getByRole('button', { name: '打印 / PDF', exact: true }).click();
    const printIds = await page.locator('.expense-claim-print-items tbody tr').allTextContents();
    assert.equal(printIds.length, 26, 'printing includes the whole original claim');
    assert.deepEqual(await page.locator('.expense-claim-print-items tbody tr td:nth-child(2)').allTextContents(), items.map(item => item.date || '未填写'), 'printing keeps original order');
    await page.evaluate(() => window.dispatchEvent(new Event('afterprint')));
    if (artifacts) await page.screenshot({ path: resolve(artifacts, `detail-filtered-${width}.png`) });
    await category.click();
    await menu.getByRole('option', { name: '未分类', exact: true }).click();
    await expectPage([25]);
    await page.setViewportSize({ width: 390, height: 844 });
    await expectPage(original.slice(0, 20));
    assert.equal(await category.count(), 0);
    assert.equal(await sort.count(), 0);
    assert.equal(await taxSummary.count(), 0);
    await page.setViewportSize({ width, height: width === 1024 ? 768 : 960 });
    await expectPage([25]);
    await attribution.click();
    await attributionMenu.getByRole('option', { name: '未填写', exact: true }).click();
    // Filtering/sorting alone do not cause an unsaved-review confirmation.
    await close();
    await open(secondClaim.claimNumber);
    await expectPage([27]);
    assert.equal(await table.locator('tbody tr').first().locator('td').nth(3).innerText(), '未填写', 'historical empty descriptions are not replaced with the claim reason');
    assert.equal(await table.locator('th[aria-sort]').getAttribute('aria-sort'), 'none');
    assert.equal((await category.innerText()).trim(), '全部');
    assert.equal((await attribution.innerText()).trim(), '全部');
    await close();
    await open();
    await expectPage(original.slice(0, 20));
    assert.equal(await table.locator('th[aria-sort]').getAttribute('aria-sort'), 'none');
    await close();
    await navigate('我的单据');
    await open(claim.claimNumber, false);
    await sort.click();
    await expectPage(ascending.slice(0, 20));
    await close();
    await context.close();
    console.log(`PASS ${width}: whole-claim deductible tax total and pending/zero states, pinned workflow/overview, review scrolling and checklist navigation, category/clear/keyboard, whole-claim sort and pagination, stable/missing dates, original attachment/problem identity, full print, reset and responsive behavior.`);
  }
  assert.deepEqual(errors, [], 'no browser runtime errors');
  assert.deepEqual(mutations, [], 'table interactions never send expense mutations');
} finally { await browser.close(); }
console.log('All session/business APIs mocked. No production data read or written.');
